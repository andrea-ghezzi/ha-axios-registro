"""Sensori: ultimo voto (con materia, tipo e data), media generale (con medie per materia), numero di voti, insufficienze, ultima lettura."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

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
    _unrecorded_attributes = frozenset({"voti", "medie", "commento", "comment"})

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
