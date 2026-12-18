"""Axios Registro Elettronico: voti dal portale famiglie Axios, letti ogni ora.

A ogni voto nuovo viene lanciato l'evento 'axios_registro_nuovo_voto' (dati: studente, data, materia, tipo,
voto, numero, commento, docente), da usare nelle automazioni. I voti gia' visti sono salvati in .storage,
cosi' un riavvio non rimanda gli avvisi; alla prima lettura in assoluto non parte nessun evento.
"""
from __future__ import annotations

import logging
from collections import Counter

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import AxiosAuthError, AxiosClient, AxiosError, AxiosSessionExpired
from .const import (CONF_CUSTOMER_ID, CONF_DASHBOARD_URL, CONF_SESSION_COOKIE, CONF_STUDENT_ID, CONF_STUDENT_NAME, DOMAIN,
                    EVENT_NEW_GRADE, EVENT_SESSION_EXPIRED, SPID_UPDATE_INTERVAL, UPDATE_INTERVAL)

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]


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
        return data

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
        await self.store.async_save({"seen": dict(self._seen)})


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
