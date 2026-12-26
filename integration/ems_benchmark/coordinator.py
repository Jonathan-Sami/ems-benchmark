"""DataUpdateCoordinator: holt die aggregierten Kennzahlen vom Add-on (Port 8091)."""
import logging

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (CONF_BASE_URL, DEFAULT_BASE_URL, DOMAIN, UPDATE_INTERVAL)

_LOGGER = logging.getLogger(__name__)

type EMSBConfigEntry = ConfigEntry[EMSBenchmarkCoordinator]


class EMSBenchmarkCoordinator(DataUpdateCoordinator[dict]):
    """Eine HTTP-Abfrage pro Intervall fuellt alle 24 Sensoren.

    Die Basis-URL wird bei jedem Update live aus entry.data gelesen — nach
    einer Aenderung im Options-Flow wirkt sie ohne Reload.
    """

    def __init__(self, hass: HomeAssistant, entry: EMSBConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} Kennzahlen",
            update_interval=UPDATE_INTERVAL,
            always_update=False,
        )

    @property
    def base_url(self) -> str:
        return (self.config_entry.data.get(CONF_BASE_URL)
                or DEFAULT_BASE_URL).rstrip("/")

    async def _async_update_data(self) -> dict:
        url = f"{self.base_url}/api/summary"
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status == 404:
                    raise UpdateFailed("Add-on hat noch keine bewerteten Tage")
                if resp.status != 200:
                    raise UpdateFailed(f"Add-on antwortet {resp.status}")
                data = await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise UpdateFailed(f"Add-on nicht erreichbar: {err}") from err
        except Exception as err:  # Timeout, JSON-Fehler
            raise UpdateFailed(f"Addon-Antwort unbrauchbar: {err}") from err
        if not isinstance(data, dict) or "tag" not in data:
            raise UpdateFailed("Unerwartete Antwort vom Add-on (/api/summary)")
        return data
