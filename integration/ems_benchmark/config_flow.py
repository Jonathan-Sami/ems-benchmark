"""Schritt-fuer-Schritt-Config-Flow der EMS-Benchmark-Integration.

Wege: Begruessung (Add-on-URL, Aufloesung) -> Zaehler -> PV -> Speicher ->
Waermepumpe -> Wallbox -> Tarif -> Teilen + Fertig. Jedes Sensorfeld nutzt
einen Entity-Selector mit device_class-Filter (power/temperature/battery),
damit nur sinnvolle Entitaeten erscheinen. Beim Anlegen und bei jeder
Aenderung schreibt der Flow die Bridge-Datei settings.json ins
config-Verzeichnis; das Add-on (v0.19.0+) ueberlagert damit seine Optionen.
"""
import json
import logging
import os

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (CONF_BASE_URL, CONF_OPTIONS, DEFAULT_BASE_URL, DOMAIN,
                    VERSION)
from .helpers import build_options, flow_prefill, write_settings

_LOGGER = logging.getLogger(__name__)

with open(os.path.join(os.path.dirname(__file__), "wp_modelle.json"),
          encoding="utf-8") as _f:
    WP_MODELLE = json.load(_f)

AUFLSUNGEN = ["10 Sekunden (rechenintensiv)", "1 Minute", "5 Minuten"]


def _ent(**kw):
    return selector.EntitySelector(selector.EntitySelectorConfig(**kw))


def _num(lo, hi, step, unit=None):
    kw = {"min": lo, "max": hi, "step": step, "mode": "box"}
    if unit:
        kw["unit_of_measurement"] = unit
    return selector.NumberSelector(selector.NumberSelectorConfig(**kw))


def _sel(options):
    return selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode="dropdown"))


def _req(key, p):
    v = p.get(key)
    return vol.Required(key, default=v) if v not in (None, "") else vol.Required(key)


def _opt(key, p, default=None):
    v = p.get(key)
    if v is None:
        v = default
    return vol.Optional(key, default=v) if v is not None else vol.Optional(key)


def schema_intro(p):
    return vol.Schema({
        vol.Required(CONF_BASE_URL,
                     default=p.get(CONF_BASE_URL) or DEFAULT_BASE_URL):
            selector.TextSelector(),
        vol.Required("Auflösung", default=p.get("Auflösung") or "1 Minute"):
            _sel(AUFLSUNGEN),
    })


def schema_zaehler(p):
    return vol.Schema({
        _req("Netz gesamt (negativ = Einspeisung)", p): _ent(device_class="power"),
        _opt("Netz Bezug (nur bei getrennten Sensoren)", p): _ent(device_class="power"),
        _opt("Netz Einspeisung (nur bei getrennten Sensoren)", p): _ent(device_class="power"),
        _opt("Hausverbrauch", p): _ent(device_class="power"),
    })


def schema_pv(p):
    return vol.Schema({
        _req("PV Leistung", p): _ent(device_class="power"),
    })


def schema_speicher(p):
    return vol.Schema({
        _req("Kapazität in kWh", p): _num(0.1, 10000, 0.1, "kWh"),
        _req("Ladeleistung in kW", p): _num(0, 1000, 0.1, "kW"),
        _req("Entladeleistung in kW", p): _num(0, 1000, 0.1, "kW"),
        _req("Wirkungsgrad in %", p): _num(1, 100, 1, "%"),
        _req("Ladezustand in % (Sensor)", p): _ent(device_class="battery"),
    })


def schema_waermepumpe(p):
    return vol.Schema({
        _opt("WP-Modell (Kennfeld)", p): _sel(WP_MODELLE),
        _opt("Sensor (Wärmepumpe)", p): _ent(device_class="power"),
        _opt("Außentemperatur (Sensor)", p): _ent(device_class="temperature"),
        _opt("Vorlauf-Soll (Sensor)", p): _ent(device_class="temperature"),
        _opt("Raumtemperatur (Sensor)", p): _ent(device_class="temperature"),
    })


def schema_wallbox(p):
    return vol.Schema({
        _opt("Sensor (Wallbox)", p): _ent(device_class="power"),
        _opt("Auto anwesend (Binärsensor)", p): _ent(domain="binary_sensor"),
        _opt("Mindestleistung in kW", p, default=1.0): _num(0, 100, 0.1, "kW"),
        _opt("Höchstleistung in kW", p, default=11.0): _num(0, 100, 0.1, "kW"),
    })


def schema_tarif(p):
    return vol.Schema({
        _req("Preis Bezug (Sensor)", p): _ent(domain="sensor"),
        _req("Einspeisung", p): _sel(["Direktvermarktung", "Einspeisevergütung"]),
        _opt("Sensor Einspeisung (nur bei Direktvermarktung)", p): _ent(domain="sensor"),
        _opt("Feste Vergütung in €/kWh (nur bei Einspeisevergütung)", p,
             default=0.124): _num(0, 5, 0.001, "€/kWh"),
    })


def schema_teilen(p):
    from .helpers import SHARE_KEY
    return vol.Schema({
        vol.Required("Teile einen Index pro Tag, mach den Vergleich für alle genauer",
                     default=bool(p.get(SHARE_KEY, False))): selector.BooleanSelector(),
        vol.Required("MQTT Sensoren",
                     default=bool(p.get("MQTT Sensoren", False))): selector.BooleanSelector(),
    })


async def _probe_addon(hass, base_url: str) -> bool:
    """Kurz gegen das Add-on-Dashboard telefonieren (Erreichbarkeits-Check)."""
    url = base_url.rstrip("/") + "/api/days"
    try:
        async with async_get_clientsession(hass).get(
                url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            return resp.status == 200
    except Exception:
        return False


class _Schritte:
    """Die sieben Folgeschritte — von Config- und Options-Flow identisch genutzt.

    Der Flow sammelt alle Eingaben flach in self._collected; die deutschen
    Schluessel sind bewusst identisch zu den Add-on-Optionen.
    """

    _collected: dict

    def _prefill(self) -> dict:
        return dict(self._collected)

    async def _step(self, step_id, schema_fn, user_input, next_fn) -> FlowResult:
        if user_input is not None:
            self._collected.update(user_input)
            return await next_fn()
        return self.async_show_form(
            step_id=step_id, data_schema=schema_fn(self._prefill()))

    async def async_step_zaehler(self, user_input=None):
        return await self._step("zaehler", schema_zaehler, user_input,
                                self.async_step_pv)

    async def async_step_pv(self, user_input=None):
        return await self._step("pv", schema_pv, user_input,
                                self.async_step_speicher)

    async def async_step_speicher(self, user_input=None):
        return await self._step("speicher", schema_speicher, user_input,
                                self.async_step_waermepumpe)

    async def async_step_waermepumpe(self, user_input=None):
        return await self._step("waermepumpe", schema_waermepumpe, user_input,
                                self.async_step_wallbox)

    async def async_step_wallbox(self, user_input=None):
        return await self._step("wallbox", schema_wallbox, user_input,
                                self.async_step_tarif)

    async def async_step_tarif(self, user_input=None):
        return await self._step("tarif", schema_tarif, user_input,
                                self.async_step_teilen)


class EMSBenchmarkConfigFlow(_Schritte, ConfigFlow, domain=DOMAIN):
    """Einrichtung: ein Eintrag pro HA-Instanz."""

    VERSION = 1

    def __init__(self) -> None:
        self._collected: dict = {}

    @staticmethod
    @callback
    def async_get_options_flow(
            config_entry: ConfigEntry) -> "EMSBenchmarkOptionsFlow":
        return EMSBenchmarkOptionsFlow()

    async def async_step_user(self, user_input=None) -> FlowResult:
        errors = {}
        if user_input is not None:
            base = user_input[CONF_BASE_URL].strip()
            if not await _probe_addon(self.hass, base):
                errors[CONF_BASE_URL] = "addon_unreachable"
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                self._collected.update(user_input)
                return await self.async_step_zaehler()
        return self.async_show_form(
            step_id="user", data_schema=schema_intro(self._prefill()),
            errors=errors or None)

    async def async_step_teilen(self, user_input=None) -> FlowResult:
        if user_input is None:
            return self.async_show_form(
                step_id="teilen", data_schema=schema_teilen(self._prefill()))
        self._collected.update(user_input)
        options = build_options(self._collected)
        path = write_settings(self.hass.config.path(), options,
                              f"custom_components.ems_benchmark {VERSION}")
        _LOGGER.info("settings.json geschrieben: %s", path)
        return self.async_create_entry(
            title="EMS Benchmark",
            data={CONF_BASE_URL: self._collected[CONF_BASE_URL],
                  CONF_OPTIONS: options})


class EMSBenchmarkOptionsFlow(_Schritte, OptionsFlow):
    """Nachbearbeiten: gleiche Schritte, vorbefüllt mit dem aktuellen Stand."""

    def _prefill(self) -> dict:
        base = flow_prefill(self.config_entry.data.get(CONF_OPTIONS) or {})
        base[CONF_BASE_URL] = self.config_entry.data.get(CONF_BASE_URL)
        base.update(self._collected)
        return base

    async def async_step_init(self, user_input=None) -> FlowResult:
        self._collected = {}
        errors = {}
        if user_input is not None:
            base = user_input[CONF_BASE_URL].strip()
            if not await _probe_addon(self.hass, base):
                errors[CONF_BASE_URL] = "addon_unreachable"
            else:
                self._collected.update(user_input)
                return await self.async_step_zaehler()
        return self.async_show_form(
            step_id="init", data_schema=schema_intro(self._prefill()),
            errors=errors or None)

    async def async_step_teilen(self, user_input=None) -> FlowResult:
        if user_input is None:
            return self.async_show_form(
                step_id="teilen", data_schema=schema_teilen(self._prefill()))
        self._collected.update(user_input)
        options = build_options(self._collected)
        path = write_settings(self.hass.config.path(), options,
                              f"custom_components.ems_benchmark {VERSION}")
        _LOGGER.info("settings.json aktualisiert: %s", path)
        # Wichtig: NICHT self.async_create_entry(data=...) — das wuerde die
        # Entry-Optionen ersetzen. Der neue Stand gehoert in entry.data.
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            data={CONF_BASE_URL: self._collected[CONF_BASE_URL],
                  CONF_OPTIONS: options})
        return self.async_create_entry(title="", data={})
