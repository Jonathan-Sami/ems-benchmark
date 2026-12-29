"""Schritt-fuer-Schritt-Config-Flow der EMS-Benchmark-Integration.

Wege: Auto-Erkennung des Add-ons -> Aufloesung -> Zaehler -> PV -> Speicher ->
Waermepumpe -> Wallbox -> Tarif -> Teilen + Fertig. Seit v1.1.0 wird die
Basis-URL NICHT mehr abgefragt: Kandidaten (localhost, LAN-Adressen,
Supervisor-Bruecke; Port 8091) werden per /api/version abgeklopft. Bei Erfolg
faellt das Thema ganz weg; nur wenn kein Kandidat antwortet, erscheint ein
ausgeklapptes Fortgeschrittenen-Feld 'Add-on-Adresse' — die Fehlermeldung
verweist auf den Port im Netzwerk-Tab des Add-ons. Jedes Sensorfeld nutzt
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

from .const import (ADDON_PORT, CONF_BASE_URL, CONF_OPTIONS, DEFAULT_BASE_URL,
                    DOMAIN, VERSION)
from .helpers import (EIGENE_ANGABE, addon_candidates, build_options,
                      flow_prefill, write_settings)

_LOGGER = logging.getLogger(__name__)

with open(os.path.join(os.path.dirname(__file__), "wp_modelle.json"),
          encoding="utf-8") as _f:
    WP_MODELLE = json.load(_f)

# v0.25.0: kuratierte Kennfeld-Datenbanken (scripts/gen_kennfelder_db.py).
# Nur A/B-Einträge ohne Ausreißer-Markierung (auto-tauglich); C und Markiertes
# bleiben im Add-on-Datensatz, erscheinen hier aber nicht zur Auto-Übernahme.
with open(os.path.join(os.path.dirname(__file__), "speicher_modelle.json"),
          encoding="utf-8") as _f:
    SPEICHER_MODELLE = json.load(_f)
with open(os.path.join(os.path.dirname(__file__), "wallbox_modelle.json"),
          encoding="utf-8") as _f:
    WALLBOX_MODELLE = json.load(_f)

SPEICHER_INDEX = {m["wert"]: m for m in SPEICHER_MODELLE}
WALLBOX_INDEX = {m["wert"]: m for m in WALLBOX_MODELLE}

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


def _sel_modelle(modelle, eigene_label):
    """Dropdown, nach Hersteller sortiert ('Hersteller — Modell · Kurzdaten').

    SelectSelector kennt keine Optgroups; die Hersteller-Präfixe sortieren die
    Liste wie Gruppen und machen jeden Eintrag im Suchfeld eindeutig auffindbar.
    """
    optionen = [{"value": EIGENE_ANGABE, "label": eigene_label}]
    for m in sorted(modelle, key=lambda m: (m["hersteller"].lower(),
                                            m["modell"].lower())):
        prefix = "☀ " if m.get("kategorie") == "balkon" else ""
        optionen.append({"value": m["wert"],
                         "label": f'{prefix}{m["hersteller"]} — {m["modell"]} · {_kurz(m)}'})
    return selector.SelectSelector(
        selector.SelectSelectorConfig(options=optionen, mode="dropdown"))


def _kurz(m):
    if "kapazitaet_kwh" in m:
        stuecke = [f'{_de(m["kapazitaet_kwh"])} kWh']
        if m.get("leistung_kw"):
            stuecke.append(f'{_de(m["leistung_kw"])} kW')
        eta = m.get("eta_gemessen") or m.get("eta_rt")
        if eta:
            stuecke.append(f"η {_de(eta, 2)}")
        return " · ".join(stuecke)
    return f'{_de(m["leistung_kw"])} kW'


def _de(x, nd=1):
    if x is None:
        return "?"
    return f"{x:.{nd}f}".rstrip("0").rstrip(".").replace(".", ",")


def _req(key, p):
    v = p.get(key)
    return vol.Required(key, default=v) if v not in (None, "") else vol.Required(key)


def _opt(key, p, default=None):
    v = p.get(key)
    if v is None:
        v = default
    return vol.Optional(key, default=v) if v is not None else vol.Optional(key)


def schema_grundeinstellung(p, show_address: bool):
    """Erstes Formular: nur die Aufloesung — die Add-on-Adresse ist seit
    v1.1.0 Auto-Erkennung. Nur wenn keine Kandidatin erreichbar war, erscheint
    sie als ausgeklapptes Fortgeschrittenen-Feld (step *_adresse)."""
    schema = {
        vol.Required("Auflösung", default=p.get("Auflösung") or "1 Minute"):
            _sel(AUFLSUNGEN),
    }
    if show_address:
        schema[vol.Optional(CONF_BASE_URL,
                            default=p.get(CONF_BASE_URL) or DEFAULT_BASE_URL)] = \
            selector.TextSelector()
    return vol.Schema(schema)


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
        _req("Speichermodell (Hersteller/Modell)", p):
            _sel_modelle(SPEICHER_MODELLE, "Anderer Speicher (Standard: 1 C)"),
        # v1.3.0: Kapazität ist optional — der Benchmark misst sie aus dem
        # Betrieb (capcalib, v0.24.0). Ein getragener Wert ist Startschätzung
        # und Anker, bis die Messung gueltig ist.
        # v1.6.0: Lade-/Entladeleistung kommen aus dem Kennfeld; ohne Kennfeld
        # gilt die Standardannahme 1 C (Leistung = Kapazität).
        _opt("Kapazität in kWh", p): _num(0.1, 10000, 0.1, "kWh"),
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
    # v1.6.0: Leistungs-Grenzen kommen immer aus dem Kennfeld (Mindeststrom ×
    # Phasenfaktor, Höchstleistung); ohne Kennfeld Standard 6 A einphasig / 11 kW.
    return vol.Schema({
        _req("Wallboxmodell (Hersteller/Modell)", p):
            _sel_modelle(WALLBOX_MODELLE, "Andere Wallbox (Standard: 6 A / 11 kW)"),
        _opt("Sensor (Wallbox)", p): _ent(device_class="power"),
        _opt("Auto anwesend (Binärsensor)", p): _ent(domain="binary_sensor"),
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
    })


async def _probe_addon(hass, base_url: str) -> bool:
    """Ist hier das EMS-Benchmark-Add-on? /api/version (seit Add-on v0.22.0)
    identifiziert den Dienst; aeltere Add-ons kennen den Endpunkt nicht —
    Rueckfall auf /api/days."""
    session = async_get_clientsession(hass)
    url = base_url.rstrip("/")
    try:
        async with session.get(url + "/api/version",
                               timeout=aiohttp.ClientTimeout(total=5)) as resp:
            if resp.status == 200:
                try:
                    data = await resp.json(content_type=None)
                except Exception:
                    data = {}
                if isinstance(data, dict) and "ems" in str(data.get("name", "")).lower().replace(" ", ""):
                    return True
    except Exception:
        return False
    # 200 ohne Treffer oder 404 (Add-on < 0.22.0): /api/days als Fallback
    try:
        async with session.get(url + "/api/days",
                               timeout=aiohttp.ClientTimeout(total=5)) as resp:
            return resp.status == 200
    except Exception:
        return False


async def _lan_ips(hass) -> list:
    """Nicht-Loopback-IPv4-Adressen des Hosts, Standard-Route zuerst."""
    ips = []
    try:
        from homeassistant.components import network
        adapters = await network.async_get_adapters(hass)
    except Exception:
        return ips
    ordered = sorted(adapters, key=lambda a: not a.get("default"))
    for adapter in ordered:
        for v4 in adapter.get("ipv4", []) or []:
            ip = str(v4.get("address") or "")
            if (ip and not ip.startswith("127.") and ip != "172.30.32.1"
                    and ip not in ips):
                ips.append(ip)
    return ips


async def _autodetect(hass):
    """Add-on-URL finden oder None (dann greift das Fortgeschrittenen-Feld)."""
    for url in addon_candidates(await _lan_ips(hass), ADDON_PORT):
        if await _probe_addon(hass, url):
            _LOGGER.info("EMS-Benchmark-Add-on automatisch erkannt: %s", url)
            return url
    _LOGGER.warning("EMS-Benchmark-Add-on auf keinem Kandidaten gefunden "
                    "(Port %d im Netzwerk-Tab geaendert?)", ADDON_PORT)
    return None


class _Schritte:
    """Die Folgeschritte — von Config- und Options-Flow identisch genutzt.

    Der Flow sammelt alle Eingaben flach in self._collected; die deutschen
    Schluessel sind bewusst identisch zu den (ehemaligen) Add-on-Optionen.

    v0.25.0 Kennfeld-Übernahme: Waehlt der Nutzer im Speicher- bzw.
    Wallbox-Schritt ein Modell aus dem Kuratkatalog, setzt der Flow die
    Datenblattwerte in die gesammelten Eingaben und zeigt denselben Schritt
    erneut — mit den Werten als Feld-Defaults und der Quellenzeile als
    Beschreibung ('uebernommen'-Schritte). Der Nutzer prueft und bestaetigt;
    eigene Korrekturen in diesem Formular sind explizit und gewinnen damit.
    """

    _collected: dict
    _detected: str | None = None
    _detect_tried: bool = False
    _speicher_adopted: str | None = None
    _wallbox_adopted: str | None = None
    _speicher_note: str = ""
    _wallbox_note: str = ""

    def _prefill(self) -> dict:
        return dict(self._collected)

    async def _step(self, step_id, schema_fn, user_input, next_fn) -> FlowResult:
        if user_input is not None:
            self._collected.update(user_input)
            return await next_fn()
        return self.async_show_form(
            step_id=step_id, data_schema=schema_fn(self._prefill()))

    # ---------------- Kennfeld-Übernahme (v0.25.0) ----------------

    def _uebernahme_speicher(self, user_input) -> "bool":
        """True wenn ein Modell neu übernommen wurde (Formular erneut zeigen)."""
        model = str(user_input.get("Speichermodell (Hersteller/Modell)") or "")
        rec = SPEICHER_INDEX.get(model)
        if not rec:
            # v1.6.0: "Anderer Speicher" — Standardannahme 1 C statt Abfrage.
            if model != self._speicher_adopted:
                self._speicher_adopted = model
                kap = float(self._collected.get("Kapazität in kWh") or 0) or 5.0
                self._collected["Ladeleistung in kW"] = round(kap, 1)
                self._collected["Entladeleistung in kW"] = round(kap, 1)
                self._speicher_note = ("Anderer Speicher: Lade-/Entladeleistung "
                                       "mit 1 C angenommen.")
                return True
            return False
        if model == self._speicher_adopted:
            return False
        self._speicher_adopted = model
        if rec.get("kapazitaet_kwh"):
            self._collected["Kapazität in kWh"] = rec["kapazitaet_kwh"]
        kap = rec.get("kapazitaet_kwh") or float(self._collected.get("Kapazität in kWh") or 0) or 5.0
        self._collected["Entladeleistung in kW"] = rec.get("leistung_kw") or round(float(kap), 1)
        self._collected["Ladeleistung in kW"] = rec.get("ladeleistung_kw") or round(float(kap), 1)
        eta = rec.get("eta_gemessen") or rec.get("eta_rt")
        if eta:
            self._collected["Wirkungsgrad in %"] = round(eta * 100)
        self._speicher_note = rec["hinweis"]
        return True

    def _uebernahme_wallbox(self, user_input) -> "bool":
        model = str(user_input.get("Wallboxmodell (Hersteller/Modell)") or "")
        if model == self._wallbox_adopted:
            return False
        self._wallbox_adopted = model
        rec = WALLBOX_INDEX.get(model)
        if not rec:
            # v1.6.0: "Andere Wallbox" — IEC-Standard statt Abfrage.
            self._collected["Mindestleistung in kW"] = 1.4
            self._collected["Höchstleistung in kW"] = 11.0
            self._wallbox_note = ("Andere Wallbox: 6 A einphasig bis 11 kW "
                                  "als Standard angenommen.")
            return True
        self._collected["Höchstleistung in kW"] = rec.get("leistung_kw") or 11.0
        a = rec.get("strom_min_a")
        # Phasenfaktor: nur echte 3-Phasig-Festlegung (auch "3 (400 V)" u. ä.)
        # hebt den Mindeststrom auf 4,1 kW; alles mit 1-Phasig-Option bleibt 1,4 kW.
        faktor = 0.69 if str(rec.get("phasen") or "").strip().startswith("3") else 0.23
        self._wallbox_note = rec["hinweis"]
        if not a:
            a = 6
            self._wallbox_note += " (Mindeststrom nicht dokumentiert — IEC-Minimum 6 A angenommen)"
        self._collected["Mindestleistung in kW"] = round(float(a) * faktor, 1)
        return True

    async def async_step_speicher(self, user_input=None):
        if user_input is None:
            return self.async_show_form(
                step_id="speicher", data_schema=schema_speicher(self._prefill()))
        self._collected.update(user_input)
        if self._uebernahme_speicher(user_input):
            return self.async_show_form(
                step_id="speicher_uebernommen",
                data_schema=schema_speicher(self._prefill()),
                description_placeholders={"uebernommen": self._speicher_note})
        return await self.async_step_waermepumpe()

    async def async_step_speicher_uebernommen(self, user_input=None):
        if user_input is None:
            return self.async_show_form(
                step_id="speicher_uebernommen",
                data_schema=schema_speicher(self._prefill()),
                description_placeholders={"uebernommen": self._speicher_note})
        self._collected.update(user_input)
        if self._uebernahme_speicher(user_input):
            return self.async_show_form(
                step_id="speicher_uebernommen",
                data_schema=schema_speicher(self._prefill()),
                description_placeholders={"uebernommen": self._speicher_note})
        return await self.async_step_waermepumpe()

    async def async_step_wallbox(self, user_input=None):
        if user_input is None:
            return self.async_show_form(
                step_id="wallbox", data_schema=schema_wallbox(self._prefill()))
        self._collected.update(user_input)
        if self._uebernahme_wallbox(user_input):
            return self.async_show_form(
                step_id="wallbox_uebernommen",
                data_schema=schema_wallbox(self._prefill()),
                description_placeholders={"uebernommen": self._wallbox_note})
        return await self.async_step_tarif()

    async def async_step_wallbox_uebernommen(self, user_input=None):
        # v1.6.0: Grenzen kommen immer aus dem Kennfeld bzw. Standard —
        # das Formular zeigt nur die Übernahme-Bestätigung.
        if user_input is None:
            return self.async_show_form(
                step_id="wallbox_uebernommen",
                data_schema=schema_wallbox(self._prefill()),
                description_placeholders={"uebernommen": self._wallbox_note})
        self._collected.update(user_input)
        if self._uebernahme_wallbox(user_input):
            return self.async_show_form(
                step_id="wallbox_uebernommen",
                data_schema=schema_wallbox(self._prefill()),
                description_placeholders={"uebernommen": self._wallbox_note})
        return await self.async_step_tarif()

    async def _step_grundeinstellung(self, step_id, show_address, user_input,
                                     on_accepted) -> FlowResult:
        """Auto-Erkennung abgeschlossen — Adresse steht (oder kommt aus dem
        Fortgeschrittenen-Feld). Fehler verweisen auf den Port im Netzwerk-Tab."""
        errors = {}
        if user_input is not None:
            base = (str(user_input.get(CONF_BASE_URL) or "")).strip() or self._detected
            if not base or not await _probe_addon(self.hass, base):
                errors["base"] = "addon_unreachable"
            else:
                self._detected = base
                self._collected.update(user_input)
                self._collected[CONF_BASE_URL] = base
                return await on_accepted()
        return self.async_show_form(
            step_id=step_id,
            data_schema=schema_grundeinstellung(self._prefill(), show_address),
            errors=errors or None)

    async def async_step_zaehler(self, user_input=None):
        return await self._step("zaehler", schema_zaehler, user_input,
                                self.async_step_pv)

    async def async_step_pv(self, user_input=None):
        return await self._step("pv", schema_pv, user_input,
                                self.async_step_speicher)

    async def async_step_waermepumpe(self, user_input=None):
        return await self._step("waermepumpe", schema_waermepumpe, user_input,
                                self.async_step_wallbox)

    async def async_step_tarif(self, user_input=None):
        return await self._step("tarif", schema_tarif, user_input,
                                self.async_step_teilen)


class EMSBenchmarkConfigFlow(_Schritte, ConfigFlow, domain=DOMAIN):
    """Einrichtung: ein Eintrag pro HA-Instanz."""

    VERSION = 1

    def __init__(self) -> None:
        self._collected: dict = {}
        self._detected = None
        self._detect_tried = False

    @staticmethod
    @callback
    def async_get_options_flow(
            config_entry: ConfigEntry) -> "EMSBenchmarkOptionsFlow":
        return EMSBenchmarkOptionsFlow()

    async def async_step_user(self, user_input=None) -> FlowResult:
        if not self._detect_tried:
            self._detect_tried = True
            self._detected = await _autodetect(self.hass)
        if self._detected is None:
            # Kein Kandidat erreichbar: ausgeklapptes Fortgeschrittenen-Feld.
            return await self._step_grundeinstellung(
                "user_adresse", True, user_input, self._after_base)
        return await self._step_grundeinstellung(
            "user", False, user_input, self._after_base)

    async def async_step_user_adresse(self, user_input=None) -> FlowResult:
        return await self._step_grundeinstellung(
            "user_adresse", True, user_input, self._after_base)

    async def _after_base(self) -> FlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await self.async_step_zaehler()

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
            data={CONF_BASE_URL: self._detected, CONF_OPTIONS: options})


class EMSBenchmarkOptionsFlow(_Schritte, OptionsFlow):
    """Nachbearbeiten: gleiche Schritte, vorbefüllt mit dem aktuellen Stand."""

    def __init__(self) -> None:
        self._collected: dict = {}
        self._detected = None
        self._detect_tried = False

    def _prefill(self) -> dict:
        base = flow_prefill(self.config_entry.data.get(CONF_OPTIONS) or {})
        base[CONF_BASE_URL] = self.config_entry.data.get(CONF_BASE_URL)
        base.update(self._collected)
        # Freitext-Modelle aus handgeschriebener settings.json, die nicht im
        # Katalog sind, kann das Dropdown nicht zeigen — Felder bleiben dann
        # auf 'Eigene Angabe' stehen und die Zahlenwerte gelten.
        if base.get("Speichermodell (Hersteller/Modell)") not in SPEICHER_INDEX:
            base["Speichermodell (Hersteller/Modell)"] = EIGENE_ANGABE
        if base.get("Wallboxmodell (Hersteller/Modell)") not in WALLBOX_INDEX:
            base["Wallboxmodell (Hersteller/Modell)"] = EIGENE_ANGABE
        return base

    async def async_step_init(self, user_input=None) -> FlowResult:
        self._collected = {}
        saved_opts = self.config_entry.data.get(CONF_OPTIONS) or {}
        sm = (saved_opts.get("Speicher") or {}).get("Speicher-Modell")
        self._speicher_adopted = sm if sm in SPEICHER_INDEX else None
        wm = (saved_opts.get("Wallbox") or {}).get("Wallbox-Modell")
        self._wallbox_adopted = wm if wm in WALLBOX_INDEX else None
        if not self._detect_tried:
            self._detect_tried = True
            saved = self.config_entry.data.get(CONF_BASE_URL)
            if saved and await _probe_addon(self.hass, saved):
                self._detected = saved
            else:
                self._detected = await _autodetect(self.hass)
        if self._detected is None:
            return await self._step_grundeinstellung(
                "init_adresse", True, user_input, self._after_base)
        return await self._step_grundeinstellung(
            "init", False, user_input, self._after_base)

    async def async_step_init_adresse(self, user_input=None) -> FlowResult:
        return await self._step_grundeinstellung(
            "init_adresse", True, user_input, self._after_base)

    async def _after_base(self) -> FlowResult:
        return await self.async_step_zaehler()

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
            data={CONF_BASE_URL: self._detected, CONF_OPTIONS: options})
        return self.async_create_entry(title="", data={})
