# Changelog

## 0.5.1
- Pronta per il catalogo del Marketplace/HACS: categoria `productivity_information` nel manifest, validazione HACS
  senza controlli disattivati e eseguita ogni notte. Nessuna modifica al funzionamento.

## 0.5.0
- Registro di classe letto fino a circa un mese avanti: il sensore Compiti elenca tutti i compiti gia' assegnati
  nei prossimi 30 giorni (nuovo attributo `da_fare`), e le verifiche in programma arrivano fino allo stesso orizzonte.
  Le settimane oltre la prossima si rileggono al massimo una volta l'ora, per non pesare sul portale.

## 0.4.2
- I voti mostrati solo come `+` o `-` (indicazioni, il portale li dichiara con valore 0) non entrano piu' in medie
  e insufficienze. Restano visibili nell'elenco dei voti e come ultimo voto.

## 0.4.1
- Registro di classe: con l'accesso SPID/CIE la settimana letta avanzava a ogni aggiornamento (il portale ricorda
  nella sessione l'ultima settimana chiesta). Ora il lunedi' si calcola dalla data di oggi e la settimana corrente
  si chiede per ultima.

## 0.4.0
- Registro di classe: nuovi sensori per argomenti delle lezioni, compiti, verifiche (con prossima verifica), assenze,
  annotazioni e note disciplinari, letti dalla vista settimanale (settimana precedente, corrente e successiva).
- Nuovi eventi `axios_registro_nuova_nota`, `axios_registro_nuova_assenza`, `axios_registro_nuova_verifica`.

## 0.3.2
- Icona dell'integrazione inclusa (`brand/icon.png`), mostrata da Home Assistant 2026.3 in poi.

## 0.3.1
- Accesso SPID/CIE: campo facoltativo per l'indirizzo della pagina del registro (`SD_Dashboard.aspx?s=…`).
- Istruzioni più precise per copiare il cookie della sessione.

## 0.3.0
- Nuova modalità **Solo SPID/CIE** per le scuole che vietano utente e password: riusa la sessione aperta nel browser.
- Lettura ogni 10 minuti in modalità SPID per tenere viva la sessione.
- Rinnovo della sessione da *Riconfigura* (reauth) ed evento `axios_registro_sessione_scaduta`.

## 0.2.3
- Sensori *Materia*, *Tipo* e *Data* dell'ultimo voto.

## 0.2.2
- Scelta dello studente per nome (gli id del nuovo portale sono cifrati).

## 0.2.0 – 0.2.1
- Passaggio al nuovo portale `registrofamiglie.axioscloud.it` (il vecchio `family.axioscloud.it` non serve più l'anno 2026/27).
- Valore numerico ufficiale del portale ("Valore: N"), anche per i giudizi (es. B = 8).

## 0.1.x
- Prima versione per il vecchio portale famiglie.
