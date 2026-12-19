"""Prove offline del client con risposte finte nel formato del portale (nessuna connessione)."""
import json
from datetime import date

import pytest
import requests

HOST = "https://registrofamiglie.axioscloud.it/"
ROWS = [
    {"id": "A|1", "giorno": "14/12/2026", "materia": "FRANCESE", "tipo": "Scritto",
     "voto": "<span class='label bg-green' title='Voto: 8 <small>(scritto)</small><br>Valore: 8'>8</span>",
     "commento": "Lexique et grammaire ", "docente": "Prof A", "comandi": "<small>Genitore</small>"},
    {"id": "B|1", "giorno": "14/12/2026", "materia": "FRANCESE", "tipo": "Scritto",
     "voto": "<span title='Voto: 9<br>Valore: 9'>9</span>",
     "commento": "Test de fran&#231;ais: compr&#233;hension &#233;crite", "docente": "Prof A"},
    {"id": "C|1", "giorno": "30/11/2026", "materia": "Italiano", "tipo": "Scritto",
     "voto": "<span class='label label-danger' title='Valore: 5'>5</span>", "commento": "Verifica", "docente": "Prof B"},
    {"id": "D|1", "giorno": "27/11/2026", "materia": "Religione", "tipo": "Altro",
     "voto": "<span title='Voto: B<br>Valore: 8'>B</span>", "commento": "", "docente": "Prof C"},
    {"id": "E|1", "giorno": "20/11/2026", "materia": "STORIA", "tipo": "Orale",
     "voto": "<span title='Voto: 7+<br>Valore: 7,25'>7+</span>", "commento": "", "docente": "Prof B"},
]
LOGIN = ('<html><body><form class="login-form" action="SD_Login.aspx"><input name="customerid"/><input name="username"/>'
         '<input type="password" name="password"/><input id="customeridSpid"/></form></body></html>')
SHELL = ('<html><body><input type="hidden" id="csrfToken" value="TOK"/>'
         '<div class="page-header navbar" data-action="HeaderLoad" data-href="SD_Ajax_Get.aspx"></div>'
         '<div id="page-content" class="page-content" data-action="DashboardLoad" data-href="../APP/APP_Ajax_Get.aspx"></div>'
         '<div class="page-footer" data-action="FooterLoad" data-href="SD_Ajax_Get.aspx"></div></body></html>')
STUDENTS = ('<a class="change-alunno dashboard-stat active" href="APP_Ajax_Get.aspx" data-action="FAMILY_CHANGE_ALUNNO" '
            'data-others="enc1/"><h6><b>ANNA</b></h6></a>'
            '<a class="change-alunno dashboard-stat" href="APP_Ajax_Get.aspx" data-action="FAMILY_CHANGE_ALUNNO" '
            'data-others="enc2/"><h6><b>LUCA</b></h6></a>')
TILES = ('<a class="family-tile" href="APP_Ajax_Get.aspx" data-action="FAMILY_COMUNICAZIONI">x</a>'
         '<a class="family-tile" href="APP_Ajax_Get.aspx" data-action="FAMILY_VOTI_SCRUTINIO">x</a>'
         '<a class="family-tile" href="APP_Ajax_Get.aspx" data-action="FAMILY_VOTI">x</a>')
PERIODS = ('<input type="hidden" id="frazione" value="ENC_P1"/>'
           '<select id="fiFrazId" href="APP_Ajax_Get.aspx" data-action="FAMILY_CAMBIA_FRAZIONE">'
           '<option value="1" selected>Primo periodo</option><option value="2">Secondo periodo</option></select>')

RCLA_HEAD = ("<thead><tr><th>Data</th><th>Argomenti<br>delle lezioni</th><th>Compiti</th><th>Verifiche</th><th>Assenze</th>"
             "<th>Annotazioni<br>del giorno</th><th>Note Disciplinari</th></tr></thead>")
# righe inventate: (data, giorno, argomenti, compiti, verifiche, assenze, annotazioni, note)
WEEK_PREV = [("07/12/2026", "lunedì", "<b>STORIA:</b> La riforma", "", "", "<span title='Assenza giustificata'></span>",
              "<b>Italiano:</b> Dimentica il libro", "<b>INGLESE:</b> Disturba la lezione<br>")]
WEEK_CUR = [("14/12/2026", "lunedì", "<b>FRANCESE:</b> Test de fran&#231;ais<br><b>INGLESE:</b> Past simple<br>",
             "<b>Italiano:</b> Antologia p. 442<br><b>GEOGRAFIA:</b> Studiare pag 88<br>", "<b>FRANCESE:</b> Test Unit&#233; 5<br>",
             "", "", ""),
            ("15/12/2026", "martedì", "<b>Religione:</b> Tradizioni<br>", "", "", "", "", "")]
WEEK_NEXT = [("21/12/2026", "lunedì", "", "", "<b>SCIENZE MATEMATICHE:</b> Verifica di geometria<br>", "", "", "")]

WEEK_FAR = [("08/01/2027", "venerd\u00ec", "", "<b>STORIA:</b> Ricerca sui Comuni<br>", "", "", "", "")]
WEEKS = {"07/12/2026": WEEK_PREV, "14/12/2026": WEEK_CUR, "21/12/2026": WEEK_NEXT, "04/01/2027": WEEK_FAR}


def rcla(monday, rows):
    body = "".join(f"<tr><td class='text-center'>{d}<br><small>{g}</small></td>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
                   for d, g, *cells in rows)
    return (f"<div class='tab-content'><input type='text' id='fdData' value='{monday}' readonly>"
            f"<table id='table-rcla'>{RCLA_HEAD}<tbody>{body}</tbody></table></div>")


class R:
    def __init__(self, url, text):
        self.url, self.text, self.status_code = url, text, 200

    def json(self):
        return json.loads(self.text)


class Portal:
    """portale finto: password 'pw' oppure cookie ASP.NET_SessionId=SESS"""

    def __init__(self, students=False, periods=True, spid_only=False, registro=True):
        self.students, self.periods, self.spid_only, self.registro = students, periods, spid_only, registro
        self.week = "14/12/2026"     # il portale ricorda nella sessione l'ultima settimana chiesta
        self.alive = True
        self.calls = []

    def __call__(self, session, method, url, timeout=None, data=None, headers=None, **kw):
        assert timeout and url.startswith(HOST), url
        self.calls.append((method, url, data))
        if "SD_Login.aspx" in url:
            if method == "GET":
                return R(url, LOGIN)
            if self.spid_only:
                return R(url, LOGIN.replace("</form>", '<div id="ServerMessage">[0011] Accesso non consentito. '
                                                       'La scuola ha definito come obbligatorio il login solo mediante SpID/CIE</div></form>'))
            ok = data and data.get("password") == "pw"
            return R(HOST + "Pages/SD/SD_Dashboard.aspx" if ok else url,
                     SHELL if ok else LOGIN.replace("<form", '<div class="alert alert-danger">Credenziali non valide</div><form'))
        if "SD_Dashboard.aspx" in url:
            ok = self.alive and session.cookies.get("ASP.NET_SessionId", domain="registrofamiglie.axioscloud.it") == "SESS"
            return R(url if ok else HOST + "Pages/SD/SD_Login.aspx", SHELL if ok else LOGIN)
        if "Action=HeaderLoad" in url:
            return R(url, '<span class="username">Rossi Mario</span>')
        if "Action=FooterLoad" in url:
            return R(url, "<p></p>")
        if "Action=DashboardLoad" in url:
            return R(url, (STUDENTS if self.students else "") + TILES)
        assert headers.get("X-Requested-With") == "XMLHttpRequest"
        if "Action=FAMILY_CHANGE_ALUNNO" in url:
            return R(url, json.dumps({"errorcode": "0", "html": (STUDENTS.replace(" active", "") + TILES)}))
        if "Action=FAMILY_VOTI_ELENCO_LISTA" in url:
            body = json.loads(data)
            rows = ROWS[:3] if body["frazione"] == "ENC_P1" else ROWS[3:]
            page = rows[body["start"]: body["start"] + 2]          # paginazione a 2 righe
            return R(url, json.dumps({"draw": body["draw"], "recordsTotal": len(rows), "recordsFiltered": len(rows), "data": page}))
        if url.endswith("Action=FAMILY_VOTI"):
            return R(url, json.dumps({"errorcode": "0", "html": PERIODS if self.periods else '<input id="frazione" value="ENC_P1"/>'}))
        if "Action=FAMILY_CAMBIA_FRAZIONE" in url:
            v = json.loads(data)["iFrazId"]
            return R(url, json.dumps({"errorcode": "0", "html": PERIODS.replace("ENC_P1", "ENC_P" + v)}))
        if url.endswith("Action=FAMILY_REGISTRO_CLASSE"):
            if not self.registro:
                return R(url, json.dumps({"errorcode": "-1", "errormsg": "Funzione non abilitata", "html": ""}))
            return R(url, json.dumps({"errorcode": "0", "html": rcla(self.week, WEEKS.get(self.week, []))}))
        if "Action=FAMILY_REGISTRO_CLASSE_SETTIMANA" in url:
            self.week = json.loads(data)["fdData"]
            return R(url, json.dumps({"errorcode": "0", "html": rcla(self.week, WEEKS.get(self.week, []))}))
        raise AssertionError(f"richiesta inattesa {url}")


@pytest.fixture
def portal(monkeypatch):
    def make(**kw):
        p = Portal(**kw)
        monkeypatch.setattr(requests.Session, "request", lambda s, m, u, **k: p(s, m, u, **k))
        return p
    return make


TODAY = date(2026, 12, 18)


@pytest.mark.parametrize("value,number", [("7,5", 7.5), ("7+", 7.25), ("7-", 6.75), ("7/8", 7.5), ("6½", 6.5),
                                          ("10", 10.0), ("ottimo", None), ("", None)])
def test_grade_number(api, value, number):
    assert api.grade_number(value) == number


def test_parse_grade(api):
    g = api.parse_grade(ROWS[1], "P1")
    assert (g.date, g.subject, g.value, g.number, g.uid) == ("2026-12-14", "FRANCESE", "9", 9.0, "B|1")
    assert g.comment == "Test de français: compréhension écrite"
    assert api.parse_grade(ROWS[3], "P").value == "B" and api.parse_grade(ROWS[3], "P").number == 8.0
    assert api.parse_grade(ROWS[4], "P").number == 7.25
    assert api.parse_grade({"giorno": "?"}, "P") is None


def test_parse_cookie(api):
    assert api.parse_cookie("Cookie: ASP.NET_SessionId=abc; _ga=1; x=y=z") == {"ASP.NET_SessionId": "abc", "_ga": "1", "x": "y=z"}
    assert api.parse_cookie(" abc ") == {"ASP.NET_SessionId": "abc"}
    assert api.parse_cookie("") == {}


def test_password_all_periods(api, portal):
    p = portal()
    d = api.AxiosClient("80000000000", "u", "pw").fetch(TODAY)
    assert [g.uid for g in d["grades"]] == ["B|1", "A|1", "C|1", "D|1", "E|1"]
    assert {g.period for g in d["grades"]} == {"Primo periodo", "Secondo periodo"}
    assert d["profile"]["user"] == "Rossi Mario"
    assert not any("SCRUTINIO" in u for _, u, _ in p.calls)


def test_password_single_period(api, portal):
    portal(periods=False)
    assert len(api.AxiosClient("80000000000", "u", "pw").fetch(TODAY)["grades"]) == 3


def test_wrong_password(api, portal):
    portal()
    with pytest.raises(api.AxiosAuthError, match="Credenziali non valide"):
        api.AxiosClient("80000000000", "u", "bad").fetch(TODAY)


def test_spid_only_school_hint(api, portal):
    portal(spid_only=True)
    with pytest.raises(api.AxiosAuthError, match="SPID/CIE"):
        api.AxiosClient("80000000000", "u", "pw").fetch(TODAY)


def test_student_by_name(api, portal):
    p = portal(students=True)
    d = api.AxiosClient("80000000000", "u", "pw", "", "Luca").fetch(TODAY)
    assert d["student_id"] == "enc2/"
    assert ("POST", HOST + "Pages/APP/APP_Ajax_Get.aspx?Action=FAMILY_CHANGE_ALUNNO", '{"alunnoId": "enc2/"}') in p.calls


def test_student_already_active(api, portal):
    p = portal(students=True)
    api.AxiosClient("80000000000", "u", "pw", "", "Anna").fetch(TODAY)
    assert not any("CHANGE_ALUNNO" in u for _, u, _ in p.calls)


def test_student_unknown(api, portal):
    portal(students=True)
    with pytest.raises(api.AxiosStudentError, match="ANNA, LUCA"):
        api.AxiosClient("80000000000", "u", "pw", "", "Marco").fetch(TODAY)


def test_spid_session(api, portal):
    p = portal()
    c = api.AxiosClient("80000000000", "", "", "", "Luca", "ASP.NET_SessionId=SESS; _ga=1")
    assert c.spid
    assert len(c.fetch(TODAY)["grades"]) == 5
    assert len(c.fetch(TODAY)["grades"]) == 5                       # stessa sessione riusata
    assert not any(m == "POST" and "SD_Login" in u for m, u, _ in p.calls)
    p.alive = False
    with pytest.raises(api.AxiosSessionExpired):
        c.fetch(TODAY)


def test_spid_bad_cookie(api, portal):
    portal()
    with pytest.raises(api.AxiosSessionExpired):
        api.AxiosClient("80000000000", "", "", "", "Luca", "WRONG").fetch(TODAY)


def test_spid_dashboard_url(api, portal):
    p = portal()
    url = HOST + "Pages/SD/SD_Dashboard.aspx?s=ABC%3d"
    api.AxiosClient("80000000000", "", "", "", "Luca", "SESS", url).fetch(TODAY)
    assert ("GET", url, None) in p.calls
    # un indirizzo di un altro sito viene ignorato
    assert api.AxiosClient("1", "", "", "", "L", "SESS", "https://example.com/x").dashboard_url == api.DASHBOARD_URL


def test_parse_registro(api):
    from lxml import html
    days = api.parse_registro(html.fromstring(f"<div>{rcla('14/12/2026', WEEK_CUR + WEEK_PREV)}</div>"))
    assert [d["data"] for d in days] == ["2026-12-14", "2026-12-15", "2026-12-07"]
    first = days[0]
    assert first["giorno"] == "lunedì"
    assert first["argomenti"] == [{"materia": "FRANCESE", "testo": "Test de français"}, {"materia": "INGLESE", "testo": "Past simple"}]
    assert first["verifiche"] == [{"materia": "FRANCESE", "testo": "Test Unité 5"}]
    assert first["assenze"] == first["note"] == []
    prev = days[2]
    assert prev["assenze"] == [{"materia": "", "testo": "Assenza giustificata"}]
    assert prev["note"] == [{"materia": "INGLESE", "testo": "Disturba la lezione"}]
    assert prev["annotazioni"][0]["materia"] == "Italiano"


def test_registro_three_weeks(api, portal):
    p = portal()
    d = api.AxiosClient("80000000000", "u", "pw").fetch(TODAY)
    assert [x["data"] for x in d["registro"]] == ["2026-12-07", "2026-12-14", "2026-12-15", "2026-12-21", "2027-01-08"]
    assert d["registro"][3]["verifiche"][0]["materia"] == "SCIENZE MATEMATICHE"
    assert d["registro"][-1]["compiti"] == [{"materia": "STORIA", "testo": "Ricerca sui Comuni"}]   # compito a 3 settimane
    weeks = [json.loads(b)["fdData"] for m, u, b in p.calls if "REGISTRO_CLASSE_SETTIMANA" in u]
    # settimane lontane (fino a un mese), poi precedente e successiva, la corrente per ultima: il portale resta li'
    assert weeks == ["28/12/2026", "04/01/2027", "11/01/2027", "07/12/2026", "21/12/2026", "14/12/2026"]
    assert p.week == "14/12/2026"


def test_registro_same_session_no_drift(api, portal):
    """con la sessione SPID (sempre la stessa) il portale ricorda la settimana: le letture non devono scivolare"""
    p = portal()
    c = api.AxiosClient("80000000000", "", "", student_name="Anna", session_cookie="SESS")
    first = c.fetch(TODAY)["registro"]
    p.week = "28/12/2026"          # es. l'utente ha sfogliato il registro nel browser
    again = c.fetch(TODAY)["registro"]
    assert [d["data"] for d in again] == [d["data"] for d in first] == ["2026-12-07", "2026-12-14", "2026-12-15",
                                                                         "2026-12-21", "2027-01-08"]
    # alla seconda lettura le settimane lontane vengono dalla cache: solo precedente, successiva e corrente
    weeks = [json.loads(b)["fdData"] for m, u, b in p.calls if "REGISTRO_CLASSE_SETTIMANA" in u]
    assert weeks[6:] == ["07/12/2026", "21/12/2026", "14/12/2026"]


def test_registro_not_available(api, portal):
    portal(registro=False)
    d = api.AxiosClient("80000000000", "u", "pw").fetch(TODAY)
    assert d["registro"] is None and len(d["grades"]) == 5   # i voti restano leggibili


@pytest.mark.parametrize("value,mark", [("+", True), ("-", True), ("++", True), ("+/-", True), (" + ", True),
                                        ("7+", False), ("6-", False), ("B", False), ("", False)])
def test_mark_only(api, value, mark):
    assert api.is_mark_only(value) is mark


def test_plus_minus_not_in_average(api):
    """'+' e '-' arrivano con 'Valore: 0': sono indicazioni, non voti (fuori da medie e insufficienze)"""
    plus = api.parse_grade({"id": "P|1", "giorno": "09/11/2026", "materia": "SC.MOTORIE", "tipo": "Unico",
                            "voto": "<span title='Voto: +<br>Valore: 0'>+</span>"}, "P1")
    minus = api.parse_grade({"id": "M|1", "giorno": "10/11/2026", "materia": "STORIA", "tipo": "Orale",
                             "voto": "<span title='Voto: -<br>Valore: 0'>-</span>"}, "P1")
    assert (plus.value, plus.valore, plus.number) == ("+", "0", None)
    assert minus.number is None and minus.as_dict()["numero"] is None
    assert api.parse_grade({"giorno": "11/11/2026", "voto": "<span title='Valore: 6,75'>7-</span>"}, "P").number == 6.75
