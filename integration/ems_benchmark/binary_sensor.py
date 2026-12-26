"""Binary-Sensor: Kalibrier-Status des Speichers (v0.23.0).

'Speicher kalibriert' = True, sobald die 14-Tage-Aggregation gueltig ist
(>=5 Lade- UND >=5 Entladesegmente, η_rt im Plausibilitaetsband) — dasselbe
Kriterium wie die Dashboard-Kachel 'Speicher-Wirkungsgrad'. Ohne jegliche
Kalibrierungsdaten: unknown statt falsch.
"""
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import EXTRA_BINARY
from .coordinator import EMSBConfigEntry, EMSBenchmarkCoordinator
from .sensor import DEVICE_INFO, _path_value


class EMSBBinarySensor(CoordinatorEntity[EMSBenchmarkCoordinator],
                       BinarySensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: EMSBenchmarkCoordinator,
                 key: str, label: str, path: tuple[str, ...]) -> None:
        super().__init__(coordinator)
        self._path = path
        self._attr_translation_key = key
        self._attr_unique_id = f"ems_benchmark_{key}"
        self._attr_device_info = DEVICE_INFO

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        if not data:
            return None
        v = _path_value(data, self._path)
        return None if v is None else bool(v)


async def async_setup_entry(hass: HomeAssistant, entry: EMSBConfigEntry,
                            async_add_entities) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        EMSBBinarySensor(coordinator, key, label, path)
        for key, label, path in EXTRA_BINARY)
