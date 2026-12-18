"""Axios Registro Elettronico: voti dal portale famiglie Axios, letti ogni ora.

A ogni voto nuovo viene lanciato l'evento 'axios_registro_nuovo_voto' (dati: studente, data, materia, tipo,
voto, numero, commento, docente), da usare nelle automazioni. I voti gia' visti sono salvati in .storage,
cosi' un riavvio non rimanda gli avvisi; alla prima lettura in assoluto non parte nessun evento.
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import AxiosAuthError, AxiosClient, AxiosError, AxiosSessionExpired
from .const import (CONF_CUSTOMER_ID, CONF_DASHBOARD_URL, CONF_SESSION_COOKIE, CONF_STUDENT_ID, CONF_STUDENT_NAME, DOMAIN,
                    EVENT_NEW_ABSENCE, EVENT_NEW_GRADE, EVENT_NEW_NOTE, EVENT_NEW_TEST, EVENT_SESSION_EXPIRED,
                    SPID_UPDATE_INTERVAL, UPDATE_INTERVAL)

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]
# colonne del registro di classe che generano un evento quando compare una riga nuova
RCLA_EVENTS = {"note": (EVENT_NEW_NOTE, "nota_disciplinare"), "annotazioni": (EVENT_NEW_NOTE, "annotazione"),
               "assenze": (EVENT_NEW_ABSENCE, "assenza"), "verifiche": (EVENT_NEW_TEST, "verifica")}


class AxiosCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        d = entry.data
        self.spid = bool(d.get(CONF_SESSION_COOKIE))
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {entry.title}",
                         update_interval=SPID_UPDATE_INTERVAL if self.spid else UPDATE_INTERVAL)
        self.student = d.get(CONF_STUDENT_NAME) or entry.title
        self.client = AxiosClient(d[CONF_CUSTOMER_ID], d.get(CONF_USERNAME, ""), d.get(CONF_PASSWORD, ""),
                                  d.get(CONF_STUDENT_ID, ""), d.get(CONF_STUDENT_NAME) or entry.title,
                                  d.get(CONF_SESSION_COOKIE, ""), d.get(CONF_DASHBOARD_URL, ""))
        self.store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._seen: Counter | None = None
        self._seen_rcla: set[str] | None = None

    async def _async_update_data(self) -> dict:
        try:
            data = await self.hass.async_add_executor_job(self.client.fetch)
        except AxiosSessionExpired as err:
            if self.spid:
                # HA apre la richiesta di nuovo accesso (Impostazioni > Integrazioni); l'evento serve per gli avvisi
                self.hass.bus.async_fire(EVENT_SESSION_EXPIRED, {"studente": self.student,
                                                                 "entry_id": self.config_entry.entry_id, "motivo": str(err)})
                raise ConfigEntryAuthFailed(f"Sessione SPID/CIE di {self.student} scaduta: {err}") from err
            raise UpdateFailed(f"Accesso ad Axios rifiutato: {err}") from err
        except AxiosAuthError as err:
            raise UpdateFailed(f"Accesso ad Axios rifiutato: {err}") from err
        except AxiosError as err:
            raise UpdateFailed(f"Axios non raggiungibile: {err}") from err
        data["updated"] = dt_util.utcnow()
        await self._notify_new(data["grades"])
        if data.get("registro") is not None:
            await self._notify_registro(data["registro"])
        return data

    async def _notify_registro(self, days: list[dict]) -> None:
        """eventi per note, annotazioni, assenze e verifiche comparse dopo la lettura precedente"""
        if self._seen_rcla is None:
            stored = await self.store.async_load() or {}
            self._seen_rcla = set(stored["registro"]) if "registro" in stored else None
        now: dict[str, tuple] = {}
        for day in days:
            for col, (event, tipo) in RCLA_EVENTS.items():
                for e in day.get(col, []):
                    # un'assenza vale una volta al giorno (il testo cambia quando viene giustificata)
                    key = f"{col}|{day['data']}" if col == "assenze" else f"{col}|{day['data']}|{e['materia']}|{e['testo']}"
                    now.setdefault(key, (event, {"studente": self.student, "entry_id": self.config_entry.entry_id,
                                                 "data": day["data"], "tipo": tipo, "materia": e["materia"], "testo": e["testo"]}))
        if self._seen_rcla is None:      # prima lettura: solo memorizzo, nessun avviso
            _LOGGER.debug("Axios %s: registro di classe, %d righe memorizzate", self.student, len(now))
        else:
            for key, (event, payload) in now.items():
                if key not in self._seen_rcla:
                    self.hass.bus.async_fire(event, payload)
        self._seen_rcla = (self._seen_rcla or set()) | set(now)
        # si tengono solo le chiavi recenti (le settimane lette sono 3): l'archivio non cresce all'infinito
        cutoff = (dt_util.now().date() - timedelta(days=60)).isoformat()
        self._seen_rcla = {k for k in self._seen_rcla if k.split("|")[1] >= cutoff}
        await self._save()

    async def _save(self) -> None:
        await self.store.async_save({"seen": dict(self._seen or {}),
                                     **({"registro": sorted(self._seen_rcla)} if self._seen_rcla is not None else {})})

    async def _notify_new(self, grades) -> None:
        if self._seen is None:
            stored = await self.store.async_load()
            # un elenco vuoto (es. letture fallite o inizio anno) vale come prima lettura: niente raffica di avvisi
            self._seen = Counter(stored["seen"]) if stored and stored.get("seen") else None
        now = Counter(g.key for g in grades)
        if self._seen is None or not self._seen:     # prima lettura utile: solo memorizzo
            _LOGGER.debug("Axios %s: prima lettura, %d voti memorizzati", self.student, len(grades))
        else:
            extra = now - self._seen
            for g in sorted(grades, key=lambda g: g.date):
                if extra[g.key] > 0:
                    extra[g.key] -= 1
                    self.hass.bus.async_fire(EVENT_NEW_GRADE, {"studente": self.student, "entry_id": self.config_entry.entry_id,
                                                              "data": g.date, "materia": g.subject, "tipo": g.kind, "voto": g.value,
                                                              "numero": g.number, "commento": g.comment, "docente": g.teacher})
        # unione: un voto che sparisce (es. cambio anno) non deve far ripartire avvisi se ricompare
        self._seen = (self._seen or Counter()) | now
        if self._seen_rcla is None:      # non perdere le righe del registro gia' salvate
            stored = await self.store.async_load() or {}
            self._seen_rcla = set(stored["registro"]) if "registro" in stored else None
        await self._save()


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = AxiosCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
