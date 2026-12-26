"""24 native Sensoren: 6 Kennzahlen x 4 Perioden, analog zu den MQTT-Sensoren.

Namen und Einheiten entsprechen benchmark/mqtt.py des Add-ons, damit
bestehende Dashboards ohne Aenderung migrieren koennen
(sensor.ems_benchmark_index_tag, sensor.ems_benchmark_sparpotential_woche, ...).

Namen-Leitung (v0.19.1): HA haengt die entity_id aus Geraetename
("EMS Benchmark") + Uebersetzungsname ("Index Tag") zusammen — die
Uebersetzungen in translations/*.json duerfen den Geraetenamen daher NICHT
enthalten, sonst entsteht ein Doppel-Prefix (sensor.ems_benchmark_ems_benchmark_*).
Die unique_id (ems_benchmark_<metric>_<period>) bleibt davon stabil; nur die
entity_id wird abgeleitet. Guard: tests/integration_naming_test.py.
"""
from dataclasses import dataclass
from typing import Callable

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, METRICS, PERIODS, VERSION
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
    value_fn: Callable[[dict, str, str], float | None] = \
        lambda data, m, p: None


def _value(data: dict, metric: str, period: str) -> float | None:
    vals = data.get(period) or {}
    v = vals.get(metric)
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


SENSORS: tuple[EMSBSensorDescription, ...] = tuple(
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
)


class EMSBSensor(CoordinatorEntity[EMSBenchmarkCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: EMSBenchmarkCoordinator,
                 description: EMSBSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"ems_benchmark_{description.metric}_{description.period}"
        self._attr_device_info = DEVICE_INFO

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data
        if not data:
            return None
        d: EMSBSensorDescription = self.entity_description
        return d.value_fn(data, d.metric, d.period)


async def async_setup_entry(hass: HomeAssistant, entry: EMSBConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    async_add_entities(EMSBSensor(coordinator, d) for d in SENSORS)
