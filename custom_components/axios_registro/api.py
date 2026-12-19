"""Client per il nuovo Registro Famiglie Axios (https://registrofamiglie.axioscloud.it).

Dal 2026/27 le scuole Axios usano il nuovo registro: il vecchio portale family.axioscloud.it rimanda qui.
Percorso (ricavato dagli script pubblici dell'app, appjs.min.js):
  1. login:  POST Pages/SD/SD_Login.aspx  (customerid, username, password)
  2. studente (se piu' figli): POST <href>?Action=<data-action> {"alunnoId": ...}  dagli elementi .change-alunno
  3. sezione voti: GET <href>?Action=<data-action> della piastrella .family-tile dei voti -> {"html": ...} con #frazione
     (altri periodi: menu #fiFrazId -> POST {"iFrazId": ...})
  4. elenco: POST Pages/APP/APP_Ajax_Get.aspx?Action=FAMILY_VOTI_ELENCO_LISTA  (JSON come corpo, formato DataTables)
Le credenziali vanno solo a registrofamiglie.axioscloud.it.
"""
from __future__ import annotations

import html as htmllib
import json
import logging
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlsplit

import requests
from lxml import html

ROOT = "https://registrofamiglie.axioscloud.it/"
LOGIN_URL = ROOT + "Pages/SD/SD_Login.aspx"
AJAX_GET = ROOT + "Pages/APP/APP_Ajax_Get.aspx"
TIMEOUT = 45
PAGE_LEN = 500
FAR_WEEKS = 4                         # registro di classe: settimane lette in avanti (circa un mese)
FAR_REFRESH = timedelta(minutes=55)   # le settimane oltre la prossima si rileggono al massimo ogni ora
_LOGGER = logging.getLogger(__package__)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")
FORM_CT = "application/x-www-form-urlencoded; charset=UTF-8"


class AxiosError(Exception):
    """Portale non raggiungibile o risposta inattesa."""


class AxiosAuthError(AxiosError):
    """Credenziali rifiutate."""


class AxiosStudentError(AxiosError):
    """Studente non trovato."""


class AxiosPortalMessage(AxiosError):
    """Il portale risponde con un messaggio di errore invece dei dati."""


@dataclass
class Grade:
    date: str          # ISO yyyy-mm-dd
    subject: str
    kind: str
    value: str         # come mostrato (8, 7+, B...)
    comment: str
    teacher: str
    period: str
    uid: str = ""      # id del portale, univoco per voto
    valore: str = ""   # valore numerico dichiarato dal portale ("Valore: 8")

    @property
    def key(self) -> str:
        return self.uid or "|".join((self.date, self.subject, self.kind, self.value, self.comment))

    @property
    def number(self) -> float | None:
        """valore per le medie. I voti mostrati solo come '+' o '-' sono indicazioni (il portale dichiara 'Valore: 0'):
        non sono voti e restano fuori da medie e insufficienze."""
        if is_mark_only(self.value):
            return None
        return grade_number(self.valore) if grade_number(self.valore) is not None else grade_number(self.value)

    def as_dict(self) -> dict:
        d = asdict(self)
        d.pop("uid", None)
        d["numero"] = self.number
        return d


def is_mark_only(value: str) -> bool:
    """'+', '-', '++', '+/-'...: indicazione positiva/negativa senza voto"""
    return bool(re.fullmatch(r"[+\-−±/\s]+", value or ""))


def grade_number(value: str) -> float | None:
    """'7,5' 7.5 · '7+' 7.25 · '7-' 6.75 · '7/8' 7.5 · '6½' 6.5 · giudizi testuali -> None."""
    s = (value or "").strip().replace(",", ".").replace("½", ".5").replace(" ", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)", s)
    if m:
        n = (float(m[1]) + float(m[2])) / 2
    else:
        m = re.fullmatch(r"(\d+(?:\.\d+)?)([+-]*)", s)
        if not m:
            return None
        n = float(m[1]) + 0.25 * m[2].count("+") - 0.25 * m[2].count("-")
    return n if 0 <= n <= 10 else None


def school_year(today: date) -> int:
    """anno di inizio dell'anno scolastico (da settembre)"""
    return today.year if today.month >= 9 else today.year - 1


def current_period(today: date) -> str:
    """FT01 = primo periodo (set-gen), FT02 = secondo (feb-ago)"""
    return "FT01" if today.month in (9, 10, 11, 12, 1) else "FT02"


def _first(seq, default=""):
    return seq[0] if seq else default


def _text(seq) -> str:
    return " ".join(t.strip() for t in seq if t and t.strip())


def _plain(fragment: str) -> str:
    """testo semplice da un frammento HTML del portale (tag tolti, entita' decodificate)"""
    if not fragment:
        return ""
    try:
        return re.sub(r"\s+", " ", html.fromstring(f"<div>{fragment}</div>").text_content()).strip()
    except Exception:  # noqa: BLE001
        return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_grade(row: dict, period: str) -> Grade | None:
    m = re.search(r"\d{1,2}/\d{1,2}/\d{4}", row.get("giorno") or "")
    if not m:
        return None
    try:
        d = datetime.strptime(m[0], "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None
    voto = row.get("voto") or ""
    val = re.search(r"Valore:\s*([0-9]+(?:[.,][0-9]+)?)", htmllib.unescape(voto))
    return Grade(date=d, subject=_plain(row.get("materia")), kind=_plain(row.get("tipo")), value=_plain(voto),
                 comment=_plain(row.get("commento")), teacher=_plain(row.get("docente")), period=period,
                 uid=str(row.get("id") or ""), valore=val[1] if val else "")


# ------------------------------------------------------------------ registro di classe (vista settimanale)
# colonne della tabella #table-rcla, riconosciute dall'intestazione
RCLA_COLUMNS = (("data", r"^data"), ("argomenti", r"argoment"), ("compiti", r"compit"), ("verifiche", r"verific"),
                ("assenze", r"assenz"), ("annotazioni", r"annotaz"), ("note", r"disciplin|^note"))
RCLA_LISTS = ("argomenti", "compiti", "verifiche", "assenze", "annotazioni", "note")


def cell_entries(td) -> list[dict]:
    """celle del registro: righe separate da <br>, ognuna '<b>MATERIA:</b> testo' -> [{materia, testo}]"""
    raw = html.tostring(td, encoding="unicode", with_tail=False)
    inner = re.sub(r"^<t[dh][^>]*>|</t[dh]>\s*$", "", raw.strip())
    out = []
    for part in re.split(r"<br\s*/?>", inner, flags=re.I):
        m = re.match(r"\s*<(b|strong)>(.*?)</\1>(.*)$", part, re.S | re.I)
        materia, testo = (_plain(m[2]).rstrip(": ").strip(), _plain(m[3])) if m else ("", _plain(part))
        if not testo:   # icone senza testo (es. assenze): si usa il loro titolo
            testo = " ".join(t.strip() for t in html.fromstring(f"<div>{part}</div>").xpath("//@title") if t.strip()) if part.strip() else ""
        if materia or testo:
            out.append({"materia": materia, "testo": testo})
    return out


def parse_registro(tree: html.HtmlElement) -> list[dict]:
    """tabella settimanale (#table-rcla) -> un elemento per giorno:
    {data (ISO), giorno, argomenti, compiti, verifiche, assenze, annotazioni, note} (liste di {materia, testo})"""
    table = _first(tree.xpath('//table[@id="table-rcla"]'), None)
    if table is None:
        return []
    heads = [re.sub(r"\s+", " ", th.text_content()).strip().casefold() for th in table.xpath("./thead//th")]
    cols: dict[str, int] = {}
    for key, pat in RCLA_COLUMNS:
        idx = next((i for i, h in enumerate(heads) if re.search(pat, h)), None)
        if idx is not None and idx not in cols.values():
            cols[key] = idx
    if len(cols) < 2:   # intestazione diversa dal previsto: ordine standard del portale
        cols = {k: i for i, (k, _) in enumerate(RCLA_COLUMNS)}
    days = []
    for tr in table.xpath("./tbody/tr"):
        tds = tr.xpath("./td")
        if not tds or cols.get("data", 0) >= len(tds):
            continue
        cell = tds[cols.get("data", 0)]
        m = re.search(r"\d{1,2}/\d{1,2}/\d{4}", cell.text_content())
        if not m:
            continue
        try:
            d = datetime.strptime(m[0], "%d/%m/%Y").date().isoformat()
        except ValueError:
            continue
        day = {"data": d, "giorno": _text(cell.xpath(".//small//text()"))}
        for key in RCLA_LISTS:
            i = cols.get(key)
            day[key] = cell_entries(tds[i]) if i is not None and i < len(tds) else []
        days.append(day)
    return days


# ------------------------------------------------------------------ diagnosi (nessun dato leggibile)
def _mask(t: str) -> str:
    """forma del testo senza contenuto: lettere -> a, cifre -> 9"""
    return re.sub(r"\d", "9", re.sub(r"[^\W\d_]", "a", t))[:24]


SKIP_TAGS = {"script", "style", "link", "meta", "noscript", "svg", "path"}
KEEP_ATTRS = ("id", "name", "class", "href", "onclick", "data-action", "data-href", "data-others", "data-toggle",
              "data-app-name", "type")


def skeleton(tree: html.HtmlElement, max_len: int = 10000) -> str:
    """struttura della pagina (tag, id, classi, azioni) con testi mascherati e valori dei campi omessi"""
    body = _first(tree.xpath("//body"), tree)
    out: list[str] = []

    def walk(el, depth):
        if not isinstance(el.tag, str) or el.tag in SKIP_TAGS or depth > 16:
            return
        attrs = [f"{a}={el.get(a)[:100]}" for a in KEEP_ATTRS if el.get(a)]
        if el.tag in ("input", "select", "textarea") and el.get("type") != "hidden":
            attrs.append("[campo]")
        own = _mask((el.text or "").strip())
        if attrs or own or el.tag in ("table", "form", "a", "button"):
            out.append("  " * depth + el.tag + (" " + " ".join(attrs) if attrs else "") + (f' "{own}"' if own else ""))
        kids = [k for k in el if isinstance(k.tag, str)]
        for k in kids[:50]:
            walk(k, depth + 1)

    walk(body, 0)
    txt = "\n".join(out)
    return txt[:max_len] + (" ...[tagliato]" if len(txt) > max_len else "")


class AxiosSessionExpired(AxiosAuthError):
    """La sessione SPID/CIE del browser non e' piu' valida: serve un nuovo accesso."""


SESSION_COOKIE = "ASP.NET_SessionId"


def parse_cookie(raw: str | None) -> dict[str, str]:
    """accetta l'intestazione Cookie copiata dal browser ('a=1; b=2', anche con 'Cookie:' davanti)
    oppure il solo valore di ASP.NET_SessionId"""
    raw = (raw or "").strip()
    if not raw:
        return {}
    raw = re.sub(r"^\s*cookie\s*:?\s*(?=\S*=)", "", raw, flags=re.I)   # 'Cookie:' o 'Cookie' copiato col nome
    if "=" not in raw:
        return {SESSION_COOKIE: raw.strip().strip(";")}
    out = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                out[k.strip()] = v.strip()
    return out


DASHBOARD_URL = ROOT + "Pages/SD/SD_Dashboard.aspx"


class AxiosClient:
    def __init__(self, customer_id: str, username: str, password: str, student_id: str = "",
                 student_name: str = "", session_cookie: str = "", dashboard_url: str = "") -> None:
        self.customer_id = customer_id.strip()
        self.username = (username or "").strip()
        self.password = password or ""
        # scuole con accesso solo SPID/CIE: si riusa la sessione aperta nel browser (cookie incollato dall'utente)
        self.cookies = parse_cookie(session_cookie)
        u = (dashboard_url or "").strip()
        self.dashboard_url = u if u.startswith(ROOT) else DASHBOARD_URL
        self.student_id = (student_id or "").strip()
        self.student_name = (student_name or "").strip()
        self.students: list[str] = []
        self.session: requests.Session | None = None   # creata nel thread di lavoro, non nel loop di HA
        self.profile: dict[str, str] = {}
        self.snapshots: list = []
        self._far: dict[str, dict] = {}          # settimane lontane del registro di classe (cache)
        self._far_monday: date | None = None
        self._far_at: datetime | None = None

    # ---------------------------------------------------------------- http
    def _req(self, method: str, url: str, step: str, **kw) -> requests.Response:
        try:
            r = self.session.request(method, url, timeout=TIMEOUT, **kw)
        except requests.RequestException as err:
            raise AxiosError(f"{step}: {type(err).__name__} {err}"[:300]) from err
        if r.status_code >= 400:
            raise AxiosError(f"{step}: HTTP {r.status_code} su {urlsplit(r.url).path}")
        return r

    def _page(self, r: requests.Response, step: str) -> html.HtmlElement:
        tree = html.fromstring(r.text or "<html/>")
        tree.make_links_absolute(r.url)
        token = _first(tree.xpath('//input[@id="csrfToken"]/@value'))
        if token:   # il portale lo manda come intestazione RequestVerificationToken nelle chiamate AJAX
            self.session.headers["RequestVerificationToken"] = token
        self.snapshots.append((step, urlsplit(r.url).path, tree))
        return tree

    def _ajax(self, url: str, step: str, payload: dict | None = None) -> dict:
        """chiamata AJAX dell'app: risposta JSON; se contiene html lo restituisce gia' interpretato in 'tree'"""
        headers = {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json, text/javascript, */*; q=0.01"}
        if payload is None:
            r = self._req("GET", url, step, headers=headers)
        else:
            r = self._req("POST", url, step, data=json.dumps(payload), headers={**headers, "Content-Type": FORM_CT})
        try:
            data = r.json()
        except ValueError as err:
            if "SD_Login" in r.url or 'name="password"' in r.text:
                raise AxiosSessionExpired(f"{step}: sessione scaduta, rimandato al login") from err
            raise AxiosError(f"{step}: risposta non JSON ({r.text[:80]!r})") from err
        if isinstance(data, dict) and str(data.get("errorcode", "0")) not in ("0", ""):
            raise AxiosPortalMessage(f"{step}: il portale segnala: {_plain(str(data.get('errormsg')))[:200]}")
        if isinstance(data, dict) and data.get("html"):
            tree = html.fromstring(f"<div>{data['html']}</div>")
            tree.make_links_absolute(r.url)
            data["tree"] = tree
            self.snapshots.append((step, "ajax", tree))
        return data

    # ---------------------------------------------------------------- login e studente
    @property
    def spid(self) -> bool:
        return bool(self.cookies)

    def _login_spid(self) -> html.HtmlElement:
        """riusa la sessione del browser: la prima volta imposta i cookie, poi tiene quelli aggiornati dal portale"""
        if self.session is None:
            self.session = requests.Session()
            self.session.headers["User-Agent"] = UA
            for k, v in self.cookies.items():
                self.session.cookies.set(k, v, domain="registrofamiglie.axioscloud.it", path="/")
        r = self._req("GET", self.dashboard_url, "apertura sessione SPID", headers={"Referer": ROOT})
        tree = self._page(r, "sessione SPID")
        if "SD_Login" in r.url or tree.xpath('//input[@name="password"] | //*[@id="customeridSpid"]'):
            raise AxiosSessionExpired("sessione SPID/CIE scaduta o non valida: rifai l'accesso nel browser "
                                      "e incolla il nuovo cookie")
        home = self._load_dashboard(tree, r.url)
        self.profile = {"user": _text(home.xpath('//*[contains(@class,"username")]//text()'))[:80], "school": ""}
        if not home.xpath('//*[contains(concat(" ",@class," ")," family-tile ")] | //*[contains(concat(" ",@class," ")," change-alunno ")]'):
            raise AxiosSessionExpired("la sessione SPID/CIE non mostra il registro: rifai l'accesso e incolla il nuovo cookie")
        return self._choose_student(home)

    def login(self) -> html.HtmlElement:
        if self.spid:
            return self._login_spid()
        if self.session is None:
            self.session = requests.Session()
            self.session.headers["User-Agent"] = UA
        self.session.cookies.clear()
        self.session.headers.pop("RequestVerificationToken", None)
        self._page(self._req("GET", LOGIN_URL, "apertura login"), "apertura login")
        r = self._req("POST", LOGIN_URL, "login",
                      data={"customerid": self.customer_id, "username": self.username, "password": self.password},
                      headers={"Origin": ROOT.rstrip("/"), "Referer": LOGIN_URL, "Content-Type": "application/x-www-form-urlencoded"})
        tree = self._page(r, "login")
        if tree.xpath('//form[contains(@class,"login-form")]//input[@name="password"]'):
            msg = _text(tree.xpath('//*[contains(@class,"alert")]//text()'))
            js = " ".join(tree.xpath("//script[not(@src)]/text()"))
            m = re.search(r"SweetMessage\.\w+\(\s*['\"]([^'\"]{3,200})", js)
            if not msg and not m:
                msg = _text(tree.xpath('//*[@id="ServerMessage"]//text()'))
            text = msg or (m[1] if m else "")
            if re.search(r"spid|cie", text, re.I):
                text += " → scegli la configurazione 'Accesso SPID/CIE'"
            raise AxiosAuthError("accesso rifiutato" + (f": {text}" if text else " (codice scuola, utente o password)"))
        home = self._load_dashboard(tree, r.url)
        name = _text(home.xpath('//*[contains(@class,"username")]//text()'))
        self.profile = {"user": name[:80], "school": _text(home.xpath('//*[contains(@class,"page-logo") or contains(@class,"customer")]//text()'))[:120]}
        return self._choose_student(home)

    def _load_dashboard(self, tree: html.HtmlElement, base: str) -> html.HtmlElement:
        """la dashboard (SD_Dashboard.aspx) e' vuota: come il browser carica intestazione, piede e contenuto
        (data-href?Action=data-action, risposta HTML). Restituisce un albero unico con tutte le parti."""
        parts = []
        for cls in ("page-header", "page-footer", "page-content"):
            el = _first(tree.xpath(f'//*[contains(concat(" ",@class," ")," {cls} ") and @data-href and @data-action]'), None)
            if el is None:
                continue
            url = f"{urljoin(base, el.get('data-href'))}?Action={el.get('data-action')}"
            r = self._req("GET", url, f"caricamento {el.get('data-action')}",
                          headers={"X-Requested-With": "XMLHttpRequest", "Accept": "text/html, */*; q=0.01"})
            parts.append((r.url, r.text or ""))
        if not parts:
            return tree
        root = html.fromstring("<div></div>")
        for url, text in parts:
            frag = html.fromstring(f"<div>{text}</div>")
            frag.make_links_absolute(url)
            root.append(frag)
        self.snapshots.append(("dashboard", "ajax", root))
        return root

    def _choose_student(self, tree: html.HtmlElement) -> html.HtmlElement:
        """con piu' figli la dashboard ha i pulsanti .change-alunno (data-others = id cifrato, testo = nome).
        Scelta: id salvato se coincide, altrimenti per nome (quello inserito nella configurazione)."""
        opts = tree.xpath('//*[contains(concat(" ",@class," ")," change-alunno ")]')
        opts = [o for o in opts if o.get("data-others")]
        if not opts:
            return tree
        names = [re.sub(r"\s+", " ", o.text_content()).strip() for o in opts]
        self.students = names
        ids = [o.get("data-others") for o in opts]
        if self.student_id in ids:
            idx = ids.index(self.student_id)
        else:
            want = self.student_name.casefold().split()
            hits = [i for i, n in enumerate(names) if want and all(w in n.casefold().split() or w in n.casefold() for w in want)]
            if len(hits) == 1:
                idx = hits[0]
            elif len(opts) == 1:
                idx = 0
            else:
                raise AxiosStudentError(
                    f"studente '{self.student_name}' non riconosciuto tra: {', '.join(names)} (usare uno di questi nomi)")
        self.student_id = ids[idx]
        el = opts[idx]
        if "active" in (el.get("class") or "").split():
            return tree           # gia' selezionato
        data = self._ajax(f"{el.get('href')}?Action={el.get('data-action')}", "scelta studente", {"alunnoId": self.student_id})
        return data.get("tree", tree)

    # ---------------------------------------------------------------- voti
    def _voti_section(self, tree: html.HtmlElement) -> html.HtmlElement:
        """apre la piastrella dei voti e restituisce il suo contenuto (con #frazione)"""
        if tree.xpath('//*[@id="frazione"]'):
            return tree
        tiles = tree.xpath('//*[contains(concat(" ",@class," ")," family-tile ")]')
        actions = [(t.get("data-action") or "") for t in tiles]

        def rank(t):
            a = (t.get("data-action") or "").upper()
            if a in ("FAMILY_VOTI", "FAMILY_VOTI_ELENCO"):
                return 0
            if "VOTI" in a and not re.search(r"SCRUT|PAGEL|FINAL", a):
                return 1
            if "VOTI" in a:
                return 3
            return 2 if re.search(r"\bvoti\b", t.text_content(), re.I) else 9

        cands = sorted((t for t in tiles if rank(t) < 9), key=rank)
        if not cands:
            raise AxiosError(f"sezione voti non trovata tra le piastrelle: {', '.join(actions)}")
        for tile in cands:
            data = self._ajax(f"{tile.get('href')}?Action={tile.get('data-action')}", f"apertura {tile.get('data-action')}")
            if "tree" in data and data["tree"].xpath('//*[@id="frazione"]'):
                return data["tree"]
        raise AxiosError(f"nessuna piastrella voti con il periodo (frazione): provate "
                         f"{', '.join(t.get('data-action') or '?' for t in cands)}")

    def _list(self, frazione: str, label: str) -> list[Grade]:
        out: list[Grade] = []
        start, draw = 0, 1
        while True:
            body = {"draw": draw, "columns": {}, "order": [], "start": start, "length": PAGE_LEN,
                    "search": {"value": "", "regex": False}, "iMatId": "", "frazione": frazione}
            data = self._ajax(f"{AJAX_GET}?Action=FAMILY_VOTI_ELENCO_LISTA", f"elenco voti {label}", body)
            rows = data.get("data") or []
            out += [g for g in (parse_grade(r, label) for r in rows) if g]
            total = int(data.get("recordsFiltered") or data.get("recordsTotal") or 0)
            start += len(rows)
            draw += 1
            if not rows or start >= total or draw > 20:
                return out

    def _registro(self, today: date) -> list[dict] | None:
        """registro di classe: dalla settimana precedente fino a FAR_WEEKS settimane avanti (circa un mese, per compiti e
        verifiche gia' assegnati), con FAMILY_REGISTRO_CLASSE_SETTIMANA e la data del lunedi'. None se la scuola non lo mostra.
        Il portale ricorda nella sessione l'ultima settimana chiesta e la piastrella FAMILY_REGISTRO_CLASSE riparte da
        quella: con la sessione SPID (sempre la stessa) la settimana 'corrente' scivolerebbe in avanti a ogni lettura.
        Per questo il lunedi' si calcola da oggi e la settimana corrente si chiede per ultima (il portale resta li')."""
        try:
            data = self._ajax(f"{AJAX_GET}?Action=FAMILY_REGISTRO_CLASSE", "apertura registro di classe")
        except AxiosAuthError:
            raise
        except AxiosError as err:
            _LOGGER.warning("Axios: registro di classe non disponibile (%s)", err)
            return None
        tree = data.get("tree")
        if tree is None or not tree.xpath('//table[@id="table-rcla"]'):
            _LOGGER.warning("Axios: registro di classe senza tabella settimanale")
            return None
        monday = today - timedelta(days=today.weekday())
        days: dict[str, dict] = {}
        current_ok = False
        # settimane lontane (compiti e verifiche fino a un mese): cambiano poco, si rileggono al massimo ogni ora
        far_fresh = (self._far_monday == monday and self._far_at is not None
                     and datetime.now() - self._far_at < FAR_REFRESH)
        deltas = ((7 * w for w in range(2, FAR_WEEKS + 1)) if not far_fresh else ())
        far: dict[str, dict] = {}
        for delta in (*deltas, -7, 7, 0):     # la settimana corrente per ultima: il portale resta li'
            when = (monday + timedelta(days=delta)).strftime("%d/%m/%Y")
            try:
                part = self._ajax(f"{AJAX_GET}?Action=FAMILY_REGISTRO_CLASSE_SETTIMANA", f"registro settimana {when}",
                                  {"fdData": when}).get("tree")
            except AxiosAuthError:
                raise
            except AxiosError as err:   # es. fuori dall'anno scolastico
                _LOGGER.debug("Axios: settimana %s non letta: %s", when, err)
                continue
            if part is not None:
                week = parse_registro(part)
                current_ok |= delta == 0 and bool(week)
                for d in week:
                    (far if delta > 7 else days)[d["data"]] = d
        if not far_fresh:
            self._far, self._far_monday, self._far_at = far, monday, datetime.now()
        for k, d in self._far.items():
            days.setdefault(k, d)
        if not current_ok:   # settimana corrente non leggibile (es. vacanze fuori calendario): quella mostrata all'apertura
            for d in parse_registro(tree):
                days.setdefault(d["data"], d)
        lo, hi = (monday - timedelta(days=7)).isoformat(), (monday + timedelta(days=7 * FAR_WEEKS + 6)).isoformat()
        return [days[k] for k in sorted(days) if lo <= k <= hi] or None

    def fetch(self, today: date | None = None) -> dict:
        """login + voti di tutti i periodi disponibili dell'anno in corso"""
        today = today or date.today()
        self.snapshots = []
        try:
            home = self.login()
            sec = self._voti_section(home)
            current = _first(sec.xpath('//*[@id="frazione"]/@value'))
            if not current:
                raise AxiosError("periodo (frazione) non trovato nella sezione voti")
            grades: dict[str, Grade] = {}
            sel = _first(sec.xpath('//select[@id="fiFrazId"]'), None)
            periods = [(o.get("value"), _text(o.xpath(".//text()"))) for o in sel.xpath("option") if o.get("value")] if sel is not None else []
            if sel is not None and len(periods) > 1:
                url = f"{sel.get('href')}?Action={sel.get('data-action')}"
                for value, label in periods:
                    part = self._ajax(url, f"cambio periodo {label}", {"iFrazId": value}).get("tree")
                    fr = _first(part.xpath('//*[@id="frazione"]/@value')) if part is not None else ""
                    for g in self._list(fr or current, label or value):
                        grades.setdefault(g.key, g)
            else:
                label = _text(sel.xpath("option[@selected]//text()")) if sel is not None else "corrente"
                for g in self._list(current, label or "corrente"):
                    grades.setdefault(g.key, g)
            registro = self._registro(today)
        except AxiosAuthError:
            raise
        except AxiosError as err:
            _LOGGER.warning("Axios: %s", err)
            self.log_skeletons()
            raise
        out = sorted(grades.values(), key=lambda g: (g.date, g.uid), reverse=True)
        return {"profile": dict(self.profile), "student_id": self.student_id, "year": school_year(today),
                "period": current_period(today), "grades": out, "registro": registro}

    _skeletons_logged = False

    def log_skeletons(self) -> None:
        """una volta per avvio: struttura mascherata delle pagine attraversate (per correggere il percorso)"""
        if AxiosClient._skeletons_logged:
            return
        AxiosClient._skeletons_logged = True
        for i, (step, page, tree) in enumerate(self.snapshots):
            if step == "apertura login":
                continue
            sk = skeleton(tree)
            chunks = [sk[j:j + 3500] for j in range(0, len(sk), 3500)] or [""]
            for n, c in enumerate(chunks, 1):
                _LOGGER.warning("Axios struttura %d [%s -> %s] parte %d/%d:\n%s", i, step, page, n, len(chunks), c)
