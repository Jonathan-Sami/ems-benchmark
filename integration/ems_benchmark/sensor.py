"""Native Sensoren: 24 Kennzahlen (6 x 4 Perioden) plus die Extras von v0.23.0.

Namen und Einheiten der 24 Basis-Sensoren entsprechen benchmark/mqtt.py des
Add-ons, damit bestehende Dashboards ohne Aenderung migrieren koennen
(sensor.ems_benchmark_index_tag, sensor.ems_benchmark_sparpotential_woche, ...).

Namen-Leitung (v0.19.1): HA haengt die entity_id aus Geraetename
("EMS Benchmark") + Uebersetzungsname ("Index Tag") zusammen — die
Uebersetzungen in translations/*.json duerfen den Geraetenamen daher NICHT
enthalten, sonst entsteht ein Doppel-Prefix (sensor.ems_benchmark_ems_benchmark_*).
Die unique_id (ems_benchmark_<key>) bleibt davon stabil; nur die entity_id
wird abgeleitet. Guard: tests/integration_naming_test.py.

v0.23.0: EXTRAS aus const.py haengen direkt an den Sektionen phi/eta/rc/meta
des /api/summary — jedes Dashboard-Ergebnis wird eine native Entitaet. Die
Band-Tabelle (v0.21) liegt als Attribut am Sensor 'Wirkungsgrad gemessen'.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from homeassistant.components.sensor import (SensorDeviceClass, SensorEntity,
                                             SensorEntityDescription)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, EXTRAS, METRICS, PERIODS, VERSION
from .coordinator import EMSBConfigEntry, EMSBenchmarkCoordinator

DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, "ems_benchmark")},
    name="EMS Benchmark",
    manufacturer="Community EMS-Benchmark",
    model="EMS-Benchmark Add-on",
    sw_version=VERSION,
)


@dataclass(frozen=True, kw_only=True)
class EMSBSensorDescription(SensorEntityDescription):
    metric: str = ""
    period: str = ""
    path: tuple[str, ...] | None = None
    attrs_fn: Callable[[dict], dict] | None = None
    value_fn: Callable[[dict, str, str], float | None] = \
        lambda data, m, p: None


def _value(data: dict, metric: str, period: str) -> float | None:
    vals = data.get(period) or {}
    v = vals.get(metric)
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _path_value(data: dict, path: tuple[str, ...]):
    """Wert aus den Sektionen des /api/summary (phi/eta/rc/meta)."""
    cur: Any = data
    for part in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


# ---- Attribute (v0.23.0): Kontext, der keinen eigenen Sensor braucht -------

def _eta_attrs(data: dict) -> dict:
    eta = data.get("eta") or {}
    bands = eta.get("bands") or {}
    tab = [{"richtung": lab, "band": r["band"], "n": r["n"], "eta": r["eta"]}
           for dr, lab in (("c", "Laden"), ("d", "Entladen"))
           for r in (bands.get(dr) or [])]
    return {"band_tabelle": tab, "modus": eta.get("status"),
            "kalibriert": eta.get("kalibriert"),
            "n_lade": eta.get("n_lade"), "n_entlade": eta.get("n_entlade"),
            "milp": eta.get("milp")}


def _rc_status_attrs(data: dict) -> dict:
    rc = data.get("rc") or {}
    return {"begruendung": rc.get("reason") or None,
            "heizstunden": rc.get("heat_hours"),
            "n_blocks": rc.get("n_blocks")}


def _vorheiz_attrs(data: dict) -> dict:
    rc = data.get("rc") or {}
    return {"tage": rc.get("potential_detail") or {},
            "anzahl_tage": rc.get("potential_tage")}


def _phi_attrs(key: str) -> Callable[[dict], dict]:
    """Shapley-%-Sensoren fuehren den Euro-Wert mit (nur lokal, nie im Push)."""
    dev = key.split("_")[1]  # warmeumpe/speicher/wallbox
    src = {"warmeumpe": "hp", "speicher": "batt", "wallbox": "wb"}.get(dev, "hp")
    period = "monat" if key.endswith("monat") else "tag"

    def fn(data: dict) -> dict:
        block = (data.get("phi") or {}).get(period) or {}
        return {"wert_eur": block.get(src + "_eur"),
                "luecke_eur": block.get("luecke_eur")}
    return fn


def _abdeckung_attrs(data: dict) -> dict:
    meta = data.get("meta") or {}
    return {"tag": meta.get("abdeckung_tag")}


_EXTRA_ATTRS: dict[str, Callable[[dict], dict]] = {
    "wirkungsgrad_gemessen": _eta_attrs,
    "rc_status": _rc_status_attrs,
    "vorheiz_potential": _vorheiz_attrs,
    "qualitaetsabdeckung": _abdeckung_attrs,
}
for _k, *_rest in EXTRAS:
    if _k.startswith("shapley_") and _k not in ("shapley_luecke_tag",
                                               "shapley_luecke_monat"):
        _EXTRA_ATTRS[_k] = _phi_attrs(_k)


def _build_descriptions() -> tuple[EMSBSensorDescription, ...]:
    descs: list[EMSBSensorDescription] = [
        EMSBSensorDescription(
            key=f"{metric}_{period}",
            translation_key=f"{metric}_{period}",
            metric=metric,
            period=period,
            native_unit_of_measurement=unit,
            device_class=device_class,
            state_class=state_class,
            suggested_display_precision=precision,
            value_fn=_value,
        )
        for metric, _label, unit, device_class, state_class, precision in METRICS
        for period, _plabel in PERIODS
    ]
    for key, _label, unit, device_class, state_class, precision, path, cat in EXTRAS:
        descs.append(EMSBSensorDescription(
            key=key,
            translation_key=key,
            path=path,
            native_unit_of_measurement=unit,
            device_class=device_class,
            state_class=state_class,
            suggested_display_precision=precision,
            entity_category=(EntityCategory.DIAGNOSTIC if cat == "diagnostic"
                             else None),
            attrs_fn=_EXTRA_ATTRS.get(key),
        ))
    return tuple(descs)


SENSORS: tuple[EMSBSensorDescription, ...] = _build_descriptions()


class EMSBSensor(CoordinatorEntity[EMSBenchmarkCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: EMSBenchmarkCoordinator,
                 description: EMSBSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"ems_benchmark_{description.key}"
        self._attr_device_info = DEVICE_INFO

    @property
    def native_value(self):
        data = self.coordinator.data
        if not data:
            return None
        d: EMSBSensorDescription = self.entity_description
        if d.path is not None:
            v = _path_value(data, d.path)
            if d.device_class == SensorDeviceClass.TIMESTAMP and isinstance(v, str):
                try:
                    return datetime.fromisoformat(v)
                except ValueError:
                    return None
            if d.device_class == SensorDeviceClass.TIMESTAMP:
                return v  # datetime oder None
            if v is None or isinstance(v, (str, bool)):
                return v
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
        return d.value_fn(data, d.metric, d.period)

    @property
    def extra_state_attributes(self) -> dict | None:
        d: EMSBSensorDescription = self.entity_description
        if d.attrs_fn is None or not self.coordinator.data:
            return None
        try:
            return d.attrs_fn(self.coordinator.data)
        except Exception:
            return None


async def async_setup_entry(hass: HomeAssistant, entry: EMSBConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    async_add_entities(EMSBSensor(coordinator, d) for d in SENSORS)
