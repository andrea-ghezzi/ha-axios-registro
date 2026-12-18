"""Costanti dell'integrazione Axios Registro Elettronico."""
from datetime import timedelta

DOMAIN = "axios_registro"
CONF_CUSTOMER_ID = "customer_id"
CONF_STUDENT_ID = "student_id"
CONF_STUDENT_NAME = "student_name"
CONF_SESSION_COOKIE = "session_cookie"   # accesso SPID/CIE: cookie della sessione aperta nel browser
CONF_DASHBOARD_URL = "dashboard_url"     # accesso SPID/CIE: indirizzo della pagina dopo l'accesso (contiene ?s=...)

UPDATE_INTERVAL = timedelta(minutes=60)
# con SPID/CIE la sessione del portale scade se resta inattiva: si legge piu' spesso per tenerla viva
SPID_UPDATE_INTERVAL = timedelta(minutes=10)

EVENT_NEW_GRADE = "axios_registro_nuovo_voto"
EVENT_SESSION_EXPIRED = "axios_registro_sessione_scaduta"
# registro di classe: nuove righe comparse (dati: studente, data, tipo, materia, testo)
EVENT_NEW_NOTE = "axios_registro_nuova_nota"            # tipo: nota_disciplinare | annotazione
EVENT_NEW_ABSENCE = "axios_registro_nuova_assenza"
EVENT_NEW_TEST = "axios_registro_nuova_verifica"
INSUFFICIENTE = 6.0
