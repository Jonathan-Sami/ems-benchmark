"""EMS Benchmark: Konfiguration + native Sensoren, der Solver bleibt im Add-on.

Die Integration pollt alle 15 Minuten die Kennzahlen des Add-on-Dashboards
(/api/summary) und stellt sie als native Sensoren bereit (24 Kennzahlen plus Extras seit v0.23.0). Der Service
ems_benchmark.run proxyt die Bewertungslauf-Endpunkte des Add-ons und
loescht damit den SSH-Notweg.
"""
import asyncio
import logging

import aiohttp
import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_BASE_URL, DOMAIN
from .coordinator import EMSBConfigEntry, EMSBenchmarkCoordinator
from .helpers import remove_settings

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor", "binary_sensor"]

SERVICE_RUN_SCHEMA = vol.Schema({
    vol.Required("ziel"): vol.In(["yesterday", "backfill7"]),
})


async def async_setup_entry(hass: HomeAssistant, entry: EMSBConfigEntry) -> bool:
    coordinator = EMSBenchmarkCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _register_run_service(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EMSBConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: EMSBConfigEntry) -> None:
    # Entry wurde endgueltig entfernt (HA ruft diesen Haken nach dem Unload
    # auf — ConfigEntryState.REMOVING existiert in 2026.12 nicht und darf in
    # async_unload_entry nicht angefasst werden, sonst failed_unload):
    # Bridge-Datei mitnehmen, sonst wuerde das Add-on weiter von einer
    # verwaisten settings.json ueberlagert.
    if remove_settings(hass.config.path()):
        _LOGGER.info("settings.json entfernt (Eintrag geloescht)")


def _register_run_service(hass: HomeAssistant) -> None:
    # replace=True existiert nicht; has_service-Guard macht die Registrierung
    # mehrinstanzsicher (es gibt ohnehin nur einen Entry pro HA-Instanz).
    if hass.services.has_service(DOMAIN, "run"):
        return

    async def _wait_and_refresh(base: str) -> None:
        """Nach dem Start des Bewertungslaufs warten, bis das Add-on fertig
        ist — dann einmal neu pollt, ohne den Service-Call selbst blockieren
        zu muessen (backfill7 dauert Minuten)."""
        session = async_get_clientsession(hass)
        for _ in range(180):  # Hochstgrenze 30 Minuten
            await asyncio.sleep(10)
            try:
                async with session.get(
                        f"{base}/api/run-status",
                        timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    status = await resp.json(content_type=None)
                if not status.get("running"):
                    break
            except Exception:
                break
        entries = hass.config_entries.async_entries(DOMAIN)
        if entries:
            coord = getattr(entries[0], "runtime_data", None)
            if coord is not None:
                await coord.async_request_refresh()

    async def _handle_run(call: ServiceCall) -> None:
        entries = hass.config_entries.async_entries(DOMAIN)
        if not entries:
            raise HomeAssistantError("EMS Benchmark ist nicht eingerichtet")
        entry: EMSBConfigEntry = entries[0]
        base = (entry.data.get(CONF_BASE_URL) or "http://localhost:8091").rstrip("/")
        url = f"{base}/run?what={call.data['ziel']}"
        try:
            async with async_get_clientsession(hass).get(
                    url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                body = await resp.text()
                status = resp.status
        except Exception as err:
            raise HomeAssistantError(f"Add-on nicht erreichbar: {err}") from err
        if status not in (200, 409):
            raise HomeAssistantError(f"Add-on antwortet {status}: {body[:200]}")
        _LOGGER.info("ems_benchmark.run(%s): %s", call.data["ziel"], body[:200])
        # Frischdaten nach Laufende, ohne den Service-Call zu blockieren.
        hass.async_create_task(_wait_and_refresh(base))

    hass.services.async_register(DOMAIN, "run", _handle_run,
                                 schema=SERVICE_RUN_SCHEMA)
