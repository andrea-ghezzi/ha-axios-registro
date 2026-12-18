"""Configurazione da interfaccia.

Due modi di accesso:
  - password: codice scuola, utente e password del portale famiglie;
  - spid:     per le scuole che consentono solo SPID/CIE. L'accesso SPID/CIE richiede la conferma della persona
              (app SPID o carta CIE) e non si puo' automatizzare: si fa nel browser e si incolla qui il cookie
              della sessione. Quando il portale la chiude, HA chiede di rinnovarla (reauth).
"""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import AxiosAuthError, AxiosClient, AxiosError, AxiosSessionExpired, AxiosStudentError
from .const import CONF_CUSTOMER_ID, CONF_DASHBOARD_URL, CONF_SESSION_COOKIE, CONF_STUDENT_ID, CONF_STUDENT_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)
SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _password_schema(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_STUDENT_NAME, default=d.get(CONF_STUDENT_NAME, "")): str,
        vol.Required(CONF_CUSTOMER_ID, default=d.get(CONF_CUSTOMER_ID, "")): str,
        vol.Required(CONF_USERNAME, default=d.get(CONF_USERNAME, "")): str,
        vol.Required(CONF_PASSWORD): SECRET,
        vol.Optional(CONF_STUDENT_ID, default=d.get(CONF_STUDENT_ID, "")): str,
    })


def _spid_schema(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_STUDENT_NAME, default=d.get(CONF_STUDENT_NAME, "")): str,
        vol.Required(CONF_CUSTOMER_ID, default=d.get(CONF_CUSTOMER_ID, "")): str,
        vol.Required(CONF_SESSION_COOKIE): SECRET,
        vol.Optional(CONF_DASHBOARD_URL, default=d.get(CONF_DASHBOARD_URL, "")): str,
    })


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.strip().lower()).strip("_")


class AxiosConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _try(self, client: AxiosClient) -> tuple[dict | None, dict[str, str], str]:
        errors: dict[str, str] = {}
        detail, data = "", None
        try:
            data = await self.hass.async_add_executor_job(client.fetch)
        except AxiosSessionExpired as err:
            errors["base"], detail = "session_invalid", str(err)
        except AxiosAuthError as err:
            errors["base"], detail = "invalid_auth", str(err)
        except AxiosStudentError as err:
            errors["base"], detail = "student_not_found", str(err)
        except AxiosError as err:
            errors["base"], detail = "cannot_connect", str(err)
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Errore inatteso durante la prova di accesso ad Axios")
            errors["base"], detail = "unknown", f"{type(err).__name__}: {err}"[:300]
        if errors:
            _LOGGER.warning("Axios, prova di accesso non riuscita: %s", detail)
        return data, errors, detail

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["password", "spid"])

    async def async_step_password(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        detail = ""
        if user_input is not None:
            client = AxiosClient(user_input[CONF_CUSTOMER_ID], user_input[CONF_USERNAME], user_input[CONF_PASSWORD],
                                 user_input.get(CONF_STUDENT_ID, ""), user_input[CONF_STUDENT_NAME])
            data, errors, detail = await self._try(client)
            if not errors:
                user_input[CONF_STUDENT_ID] = data["student_id"]
                await self.async_set_unique_id(f"{user_input[CONF_CUSTOMER_ID].strip()}_{data['student_id']}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input[CONF_STUDENT_NAME].strip(), data=user_input)
        return self.async_show_form(step_id="password", data_schema=_password_schema(user_input or {}), errors=errors,
                                    description_placeholders={"detail": detail})

    async def async_step_spid(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        detail = ""
        if user_input is not None:
            client = AxiosClient(user_input[CONF_CUSTOMER_ID], "", "", "", user_input[CONF_STUDENT_NAME],
                                 user_input[CONF_SESSION_COOKIE], user_input.get(CONF_DASHBOARD_URL, ""))
            data, errors, detail = await self._try(client)
            if not errors:
                # gli id studente del portale sono cifrati: identita' stabile = scuola + nome
                await self.async_set_unique_id(f"{user_input[CONF_CUSTOMER_ID].strip()}_{_slug(user_input[CONF_STUDENT_NAME])}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input[CONF_STUDENT_NAME].strip(), data=user_input)
        return self.async_show_form(step_id="spid", data_schema=_spid_schema(user_input or {}), errors=errors,
                                    description_placeholders={"detail": detail})

    # ------------------------------------------------------------ rinnovo della sessione SPID/CIE
    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        d = entry.data
        spid = bool(d.get(CONF_SESSION_COOKIE))
        errors: dict[str, str] = {}
        detail = ""
        if user_input is not None:
            if spid:
                client = AxiosClient(d[CONF_CUSTOMER_ID], "", "", "", d.get(CONF_STUDENT_NAME) or entry.title,
                                     user_input[CONF_SESSION_COOKIE], user_input.get(CONF_DASHBOARD_URL, ""))
                updates = {CONF_SESSION_COOKIE: user_input[CONF_SESSION_COOKIE],
                           CONF_DASHBOARD_URL: user_input.get(CONF_DASHBOARD_URL, "")}
            else:
                client = AxiosClient(d[CONF_CUSTOMER_ID], d[CONF_USERNAME], user_input[CONF_PASSWORD],
                                     d.get(CONF_STUDENT_ID, ""), d.get(CONF_STUDENT_NAME) or entry.title)
                updates = {CONF_PASSWORD: user_input[CONF_PASSWORD]}
            _, errors, detail = await self._try(client)
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates=updates)
        schema = ({vol.Required(CONF_SESSION_COOKIE): SECRET, vol.Optional(CONF_DASHBOARD_URL, default=""): str}
                  if spid else {vol.Required(CONF_PASSWORD): SECRET})
        return self.async_show_form(step_id="reauth_confirm", data_schema=vol.Schema(schema),
                                    errors=errors, description_placeholders={"detail": detail, "name": entry.title})
