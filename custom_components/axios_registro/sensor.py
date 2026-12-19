"""Sensori: ultimo voto (con materia, tipo e data), media generale (con medie per materia), numero di voti, insufficienze,
registro di classe (argomenti, compiti, verifiche, assenze, annotazioni, note disciplinari), ultima lettura."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Callable

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN, INSUFFICIENTE


def _numbers(data):
    return [g.number for g in data["grades"] if g.number is not None]


def _avg(v):
    return round(sum(v) / len(v), 2) if v else None


def _by_subject(data) -> dict:
    s = defaultdict(list)
    for g in data["grades"]:
        if g.number is not None:
            s[g.subject].append(g.number)
    return {k: {"media": _avg(v), "voti": len(v)} for k, v in sorted(s.items())}


def _last(data):
    return data["grades"][0] if data["grades"] else None


# ---------------------------------------------------------------- registro di classe
# il portale fornisce le settimane dalla precedente fino a circa un mese avanti: i sensori lavorano su queste
def _today() -> str:
    return dt_util.now().date().isoformat()


def _days(d) -> list[dict]:
    return d.get("registro") or []


def _rows(d, col: str, since: str = "", until: str = "") -> list[dict]:
    """righe di una colonna con la loro data, in ordine di data"""
    return [{"data": day["data"], **e} for day in _days(d) if (not since or day["data"] >= since)
            and (not until or day["data"] <= until) for e in day.get(col, [])]


def _lesson_day(d) -> dict | None:
    """ultimo giorno (fino a oggi) con qualcosa scritto nel registro"""
    t = _today()
    past = [day for day in _days(d) if day["data"] <= t and any(day.get(c) for c in RCLA_LISTS)]
    return past[-1] if past else None


def _ago(n: int) -> str:
    return (dt_util.now().date() - timedelta(days=n)).isoformat()


def _registro_ok(d) -> bool:
    return d.get("registro") is not None


def _date_or_none(iso: str | None):
    return date.fromisoformat(iso) if iso else None


def _next_test(d):
    up = _rows(d, "verifiche", since=_today())
    return up[0] if up else None


def _newest(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: r["data"], reverse=True)


RCLA_LISTS = ("argomenti", "compiti", "verifiche", "assenze", "annotazioni", "note")
HORIZON = 30   # giorni in avanti per compiti e verifiche gia' assegnati


@dataclass(frozen=True, kw_only=True)
class AxiosSensorDescription(SensorEntityDescription):
    value: Callable[[dict], Any]
    attrs: Callable[[dict], dict] = lambda d: {}


SENSORS = (
    AxiosSensorDescription(key="ultimo_voto", name="Ultimo voto", icon="mdi:school",
                           value=lambda d: _last(d).value if _last(d) else None,
                           attrs=lambda d: _last(d).as_dict() if _last(d) else {}),
    AxiosSensorDescription(key="ultimo_voto_materia", name="Materia ultimo voto", icon="mdi:book-open-variant",
                           value=lambda d: _last(d).subject if _last(d) else None),
    AxiosSensorDescription(key="ultimo_voto_tipo", name="Tipo ultimo voto", icon="mdi:format-list-bulleted-type",
                           value=lambda d: _last(d).kind if _last(d) else None),
    AxiosSensorDescription(key="ultimo_voto_data", name="Data ultimo voto", icon="mdi:calendar",
                           device_class=SensorDeviceClass.DATE,
                           value=lambda d: date.fromisoformat(_last(d).date) if _last(d) else None),
    AxiosSensorDescription(key="media_generale", name="Media generale", icon="mdi:chart-line",
                           state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2,
                           value=lambda d: _avg(_numbers(d)), attrs=lambda d: {"medie": _by_subject(d)}),
    AxiosSensorDescription(key="numero_voti", name="Voti dell'anno", icon="mdi:counter", native_unit_of_measurement="voti",
                           state_class=SensorStateClass.MEASUREMENT, value=lambda d: len(d["grades"]),
                           attrs=lambda d: {"voti": [g.as_dict() for g in d["grades"][:100]],
                                            "anno_scolastico": f"{d['year']}/{d['year'] + 1}",
                                            "periodo": "primo" if d["period"] == "FT01" else "secondo"}),
    AxiosSensorDescription(key="insufficienze", name="Insufficienze", icon="mdi:alert-circle-outline",
                           native_unit_of_measurement="voti", state_class=SensorStateClass.MEASUREMENT,
                           value=lambda d: sum(1 for n in _numbers(d) if n < INSUFFICIENTE),
                           attrs=lambda d: {"materie": sorted({g.subject for g in d["grades"]
                                                               if g.number is not None and g.number < INSUFFICIENTE})}),
    # --- registro di classe
    AxiosSensorDescription(key="registro_classe", name="Registro di classe", icon="mdi:book-open-page-variant",
                           device_class=SensorDeviceClass.DATE,
                           value=lambda d: _date_or_none((_lesson_day(d) or {}).get("data")),
                           attrs=lambda d: {**({k: v for k, v in (_lesson_day(d) or {}).items() if k != "data"}),
                                            "giorni": [x for x in _days(d) if _ago(13) <= x["data"] <= _ago(-13)]}
                           if _registro_ok(d) else {}),
    AxiosSensorDescription(key="argomenti", name="Argomenti delle lezioni", icon="mdi:bookshelf",
                           native_unit_of_measurement="argomenti",
                           value=lambda d: len((_lesson_day(d) or {}).get("argomenti", [])) if _registro_ok(d) else None,
                           attrs=lambda d: {"data": (_lesson_day(d) or {}).get("data"),
                                            "elenco": (_lesson_day(d) or {}).get("argomenti", [])} if _registro_ok(d) else {}),
    AxiosSensorDescription(key="compiti", name="Compiti", icon="mdi:notebook-edit-outline",
                           native_unit_of_measurement="compiti",
                           value=lambda d: len(_rows(d, "compiti", since=_ago(6), until=_ago(-HORIZON))) if _registro_ok(d) else None,
                           attrs=lambda d: {"dal": _ago(6), "al": _ago(-HORIZON),
                                            "da_fare": len(_rows(d, "compiti", since=_today(), until=_ago(-HORIZON))),
                                            "elenco": _rows(d, "compiti", since=_ago(6), until=_ago(-HORIZON))}
                           if _registro_ok(d) else {}),
    AxiosSensorDescription(key="verifiche", name="Verifiche in programma", icon="mdi:clipboard-text-clock-outline",
                           native_unit_of_measurement="verifiche",
                           value=lambda d: len(_rows(d, "verifiche", since=_today())) if _registro_ok(d) else None,
                           attrs=lambda d: {"elenco": _rows(d, "verifiche", since=_today()),
                                            "recenti": _newest(_rows(d, "verifiche", since=_ago(6), until=_ago(1)))}
                           if _registro_ok(d) else {}),
    AxiosSensorDescription(key="prossima_verifica", name="Prossima verifica", icon="mdi:calendar-alert",
                           device_class=SensorDeviceClass.DATE,
                           value=lambda d: _date_or_none((_next_test(d) or {}).get("data")),
                           attrs=lambda d: {k: v for k, v in (_next_test(d) or {}).items() if k != "data"}),
    AxiosSensorDescription(key="assenze", name="Assenze recenti", icon="mdi:account-off-outline",
                           native_unit_of_measurement="giorni",
                           value=lambda d: len({r["data"] for r in _rows(d, "assenze", until=_today())}) if _registro_ok(d) else None,
                           attrs=lambda d: {"dal": _days(d)[0]["data"] if _days(d) else None,
                                            "elenco": _newest(_rows(d, "assenze", until=_today()))} if _registro_ok(d) else {}),
    AxiosSensorDescription(key="annotazioni", name="Annotazioni", icon="mdi:comment-text-outline",
                           native_unit_of_measurement="annotazioni",
                           value=lambda d: len(_rows(d, "annotazioni")) if _registro_ok(d) else None,
                           attrs=lambda d: {"elenco": _newest(_rows(d, "annotazioni"))} if _registro_ok(d) else {}),
    AxiosSensorDescription(key="note_disciplinari", name="Note disciplinari", icon="mdi:alert-octagon-outline",
                           native_unit_of_measurement="note",
                           value=lambda d: len(_rows(d, "note")) if _registro_ok(d) else None,
                           attrs=lambda d: {"elenco": _newest(_rows(d, "note"))} if _registro_ok(d) else {}),
    AxiosSensorDescription(key="ultima_lettura", name="Ultima lettura", device_class=SensorDeviceClass.TIMESTAMP,
                           entity_category=EntityCategory.DIAGNOSTIC, value=lambda d: d["updated"],
                           attrs=lambda d: {"scuola": " ".join(x for x in (d["profile"].get("school_title"),
                                                                           d["profile"].get("school")) if x)}),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    async_add_entities(AxiosSensor(coordinator, entry, d) for d in SENSORS)


class AxiosSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    # elenchi lunghi: visibili nello stato ma non salvati nello storico
    _unrecorded_attributes = frozenset({"voti", "medie", "commento", "comment", "giorni", "elenco", "recenti", "testo",
                                        "argomenti", "compiti", "verifiche", "assenze", "annotazioni", "note"})

    def __init__(self, coordinator, entry: ConfigEntry, description: AxiosSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.unique_id or entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
                                            name=f"Registro {entry.title}", manufacturer="Axios Italia",
                                            model="Registro elettronico famiglie", entry_type=DeviceEntryType.SERVICE,
                                            configuration_url="https://registrofamiglie.axioscloud.it")

    @property
    def native_value(self):
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict:
        return self.entity_description.attrs(self.coordinator.data)
