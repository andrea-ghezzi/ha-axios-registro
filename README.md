# Axios Registro Elettronico per Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/andrea-ghezzi/ha-axios-registro/actions/workflows/validate.yml/badge.svg)](https://github.com/andrea-ghezzi/ha-axios-registro/actions/workflows/validate.yml)
[![Tests](https://github.com/andrea-ghezzi/ha-axios-registro/actions/workflows/tests.yml/badge.svg)](https://github.com/andrea-ghezzi/ha-axios-registro/actions/workflows/tests.yml)

Integrazione personalizzata che legge i **voti** dal **Registro Elettronico Famiglie di Axios**
(`registrofamiglie.axioscloud.it`) e li porta in Home Assistant come sensori ed eventi,
per creare dashboard e avvisi (es. un messaggio Telegram a ogni voto nuovo).

> *English summary at the end of this page.*

> ⚠️ Progetto indipendente, non affiliato ad Axios Italia. Usa le stesse pagine del portale famiglie che usa il
> browser: se Axios le cambia, l'integrazione può smettere di funzionare finché non viene aggiornata.

## Funzionalità

- Tutti i voti dell'anno scolastico in corso, di tutti i periodi (quadrimestri/trimestri).
- Valore numerico ufficiale del portale, anche per i giudizi (es. *B* = 8) e i voti come *7+* o *6½*.
- Medie generale e per materia, conteggio delle insufficienze.
- Evento `axios_registro_nuovo_voto` a ogni voto nuovo (nessuna raffica alla prima lettura né dopo un riavvio).
- **Registro di classe** (dalla settimana precedente fino a circa un mese avanti): argomenti delle lezioni, compiti, verifiche,
  assenze, annotazioni e note disciplinari, con eventi per note, assenze e verifiche nuove.
- Più studenti: una voce per ogni figlio, anche di scuole diverse; con più figli sullo stesso account lo
  studente si sceglie per nome.
- Due modi di accesso:
  - **utente e password** Axios;
  - **solo SPID/CIE**, per le scuole che lo rendono obbligatorio (vedi sotto).

## Installazione

### Marketplace / HACS (consigliata)
<!-- ha-marketplace:exclude-start -->
1. HACS › menu ⋮ › **Repository personalizzati** › aggiungi `https://github.com/andrea-ghezzi/ha-axios-registro`,
   categoria **Integrazione**.
<!-- ha-marketplace:exclude-end -->
2. Cerca **Axios Registro Elettronico**, installa e **riavvia** Home Assistant.

### Manuale
Copia la cartella `custom_components/axios_registro` nella cartella `custom_components` della configurazione di
Home Assistant e riavvia.

Richiede Home Assistant **2024.11** o successivo (l'icona dell'integrazione compare da Home Assistant 2026.3).

## Configurazione

**Impostazioni › Dispositivi e servizi › Aggiungi integrazione › Axios Registro Elettronico**, poi scegli il modo di accesso.

| Campo | Descrizione |
|---|---|
| Nome dello studente | Come appare sul portale (es. *Luca*). Serve a scegliere lo studente e a dare il nome a dispositivo e sensori. |
| Codice scuola | Il codice fiscale della scuola (11 cifre), lo stesso che si inserisce nel login del portale. |
| Utente / Password | Solo per l'accesso con credenziali Axios. |

Aggiungi una voce per ogni studente.

### Accesso solo SPID/CIE

Alcune scuole consentono l'accesso al portale **solo con SPID o CIE** (errore *"[0011] Accesso non consentito.
La scuola ha definito come obbligatorio il login solo mediante SpID/CIE"*). L'accesso SPID/CIE richiede la conferma
della persona (app SPID o carta CIE) e **non può essere automatizzato**: l'integrazione riusa la sessione aperta nel
browser.

1. Dal PC apri `registrofamiglie.axioscloud.it`, scegli **Accesso con SPID/CIE** ed entra fino alla pagina con le piastrelle.
2. *(consigliato)* Copia l'indirizzo completo dalla barra del browser (`…/SD_Dashboard.aspx?s=…`).
3. Premi **F12** › **Rete/Network** › ricarica (F5) › clicca **`SD_Ajax_Get.aspx?Action=HeaderLoad`** (non un file `.js`)
   › **Intestazioni richiesta** › copia il valore della riga **Cookie**.
   In alternativa: **Applicazione/Application › Cookie** › copia il valore di `ASP.NET_SessionId`.
4. In Home Assistant scegli **Solo SPID/CIE** e incolla cookie e indirizzo.
5. Chiudi la scheda del registro **senza premere Esci** (uscire chiude anche la sessione usata da Home Assistant).

In questa modalità il registro viene letto **ogni 10 minuti** per tenere viva la sessione. Quando il portale la
chiude, Home Assistant mostra **Riconfigura** sulla voce e lancia l'evento `axios_registro_sessione_scaduta`:
rifai l'accesso nel browser e incolla il nuovo cookie. La durata della sessione dipende dal portale.

> 🔒 Il cookie di sessione vale come il tuo accesso al registro: incollalo solo in Home Assistant e non condividerlo.
> Viene salvato nella configurazione di Home Assistant come le password delle altre integrazioni.

## Entità

Per ogni studente (es. *Luca*) viene creato il dispositivo **Registro Luca** con:

| Entità | Stato | Attributi principali |
|---|---|---|
| `sensor.registro_luca_ultimo_voto` | voto come mostrato (es. `7+`) | data, materia, tipo, commento, docente, periodo, numero |
| `sensor.registro_luca_materia_ultimo_voto` | materia dell'ultimo voto | |
| `sensor.registro_luca_tipo_ultimo_voto` | Scritto / Orale / Pratico… | |
| `sensor.registro_luca_data_ultimo_voto` | data (device class *date*) | |
| `sensor.registro_luca_media_generale` | media di tutti i voti numerici | `medie`: media e numero di voti per materia |
| `sensor.registro_luca_voti_dell_anno` | numero di voti | `voti`: elenco (max 100), `anno_scolastico`, `periodo` |
| `sensor.registro_luca_insufficienze` | voti sotto il 6 | `materie` |
| `sensor.registro_luca_ultima_lettura` | ora dell'ultima lettura riuscita (diagnostica) | |

Dal **Registro di classe** (vista settimanale del portale, dalla settimana precedente fino a circa un mese avanti;
le settimane oltre la prossima si rileggono al massimo una volta l'ora):

| Entità | Stato | Attributi principali |
|---|---|---|
| `sensor.registro_luca_registro_di_classe` | ultimo giorno (fino a oggi) con qualcosa scritto | `giorno`, `argomenti`, `compiti`, `verifiche`, `assenze`, `annotazioni`, `note` di quel giorno; `giorni`: le righe di ±2 settimane |
| `sensor.registro_luca_argomenti_delle_lezioni` | numero di argomenti dell'ultimo giorno di lezione | `data`, `elenco` (materia, testo) |
| `sensor.registro_luca_compiti` | compiti dagli ultimi 7 giorni fino a 30 giorni avanti | `dal`, `al`, `da_fare` (da oggi in poi), `elenco` (data, materia, testo) |
| `sensor.registro_luca_verifiche_in_programma` | verifiche da oggi in poi | `elenco`, `recenti` (ultimi 7 giorni) |
| `sensor.registro_luca_prossima_verifica` | data della prossima verifica | `materia`, `testo` |
| `sensor.registro_luca_assenze_recenti` | giorni con assenze/ritardi/uscite nelle settimane lette | `dal`, `elenco` |
| `sensor.registro_luca_annotazioni` | annotazioni del giorno nelle settimane lette | `elenco` |
| `sensor.registro_luca_note_disciplinari` | note disciplinari nelle settimane lette | `elenco` |

Ogni riga ha la forma `{data, materia, testo}`; la data è quella sotto cui il portale mostra la riga.
Se la scuola non mostra il registro di classe questi sensori restano *sconosciuti* e i voti funzionano comunque.

Gli elenchi lunghi (`voti`, `medie`, commenti, righe del registro) non vengono salvati nello storico, per non appesantire il database.
Con utente e password i dati si aggiornano ogni ora.

## Eventi

### `axios_registro_nuovo_voto`
```yaml
studente: Luca
entry_id: 0123abcd…
data: "2026-12-14"        # ISO
materia: Italiano
tipo: Scritto
voto: "7+"                # come mostrato
numero: 7.25              # valore numerico (null per giudizi senza valore)
commento: Verifica di grammatica
docente: Rossi Maria
```

### `axios_registro_nuova_nota`, `axios_registro_nuova_assenza`, `axios_registro_nuova_verifica`
Una riga nuova nel registro di classe (note disciplinari e annotazioni, assenze, verifiche). Come per i voti, alla
prima lettura non parte nessun evento; un'assenza vale una volta per giorno anche quando viene giustificata.
```yaml
studente: Luca
entry_id: 0123abcd…
data: "2026-12-14"
tipo: nota_disciplinare   # annotazione | assenza | verifica
materia: Inglese
testo: …
```

### `axios_registro_sessione_scaduta` (solo SPID/CIE)
```yaml
studente: Luca
entry_id: 0123abcd…
motivo: sessione SPID/CIE scaduta o non valida…
```

## Esempi

- [`examples/automation_nuovo_voto.yaml`](examples/automation_nuovo_voto.yaml): Telegram a ogni voto nuovo, con media della materia.
- [`examples/automation_sessione_scaduta.yaml`](examples/automation_sessione_scaduta.yaml): avviso quando la sessione SPID va rinnovata.
- [`examples/automation_registro_classe.yaml`](examples/automation_registro_classe.yaml): Telegram per note, annotazioni, assenze e verifiche nuove.
- [`examples/dashboard_scuola.yaml`](examples/dashboard_scuola.yaml): sezione di dashboard con ultimo voto, tabelle e grafico
  (usa le card [Mushroom](https://github.com/piitaya/lovelace-mushroom); le altre sono native).

## Risoluzione dei problemi

- **Accesso rifiutato** con il messaggio *[0011]…SpID/CIE*: la scuola consente solo SPID/CIE, usa quella modalità.
- **Studente non riconosciuto**: l'errore elenca i nomi presenti sull'account; scrivi il nome come appare lì.
- **Nessun voto / errori dal portale**: nel registro di Home Assistant compaiono righe *"Axios struttura …"* con la
  struttura delle pagine attraversate, **mascherata** (lettere → `a`, cifre → `9`, valori dei campi omessi).
  Allegale a una segnalazione: servono a capire cosa è cambiato sul portale senza esporre dati personali.
- Log di debug:
  ```yaml
  logger:
    logs:
      custom_components.axios_registro: debug
  ```

## Privacy

Le credenziali (o il cookie di sessione) vengono inviate **solo** a `registrofamiglie.axioscloud.it`.
L'integrazione legge soltanto i voti; non invia nulla a servizi terzi.

## Sviluppo

```bash
pip install -r requirements_test.txt
pytest
```
I test usano risposte finte nel formato del portale e non si collegano a internet.

## Licenza

[Apache License 2.0](LICENSE). Vedi anche [NOTICE](NOTICE).

---

## English summary

Custom integration that reads **grades** from the Italian **Axios family school register**
(`registrofamiglie.axioscloud.it`). It creates sensors (last grade with subject/type/date, overall and per-subject
averages, grade count, failing grades) and fires `axios_registro_nuovo_voto` for every new grade.
It supports Axios username/password and, for schools that only allow **SPID/CIE** (Italian digital identity, which
requires interactive confirmation and cannot be automated), reuse of a browser session cookie: the register is polled
every 10 minutes to keep the session alive, and Home Assistant asks for re-authentication when it expires.
Install through HACS as a custom repository (category *Integration*). Not affiliated with Axios Italia.
