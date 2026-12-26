# Akkudoktor EOS — Batteriehandling (Recherche)

Quelle: `github.com/Akkudoktor-EOS/EOS`, Stand `9cdf2b3` (2026-12-26), Clone unter
`/home/kai/.hermes/cache/scratch/eos-clone`. Alle Pfadangaben relativ zu `src/akkudoktoreos/`.

Kurzfazit: EOS trennt sauber zwischen **Konfiguration** (Nennkapazität, Profile, Kennfelder) und
**Messung** (SoC, Temperatur, Leistung). Es hat einen manuellen, messbasierten
Kapazitätsschätzer (`measurement/batterycapacity.py`), der mathematisch fast genau unserem
Segment-Ansatz entspricht — aber mit DC-Pflicht, festen Wirkungsgraden und ohne
Gemeinsamschätzung. **Degradation/SOH wird von EOS nirgends modelliert** (kein capacity fade,
kein Zyklenzähler). Das ist genau unsere Lücke und Chance.

---

## 1. Wie EOS die Batterie modelliert

### 1.1 Architekturebenen

| Ebene | Datei | Inhalt |
|---|---|---|
| Runtime-Simulationsmodell (numba-jit) | `devices/models/storage.py` | `StorageParams`, flache numpy-Arrays, `charge()`/`discharge()` |
| Wechselrichter-Modell | `devices/models/inverter.py` | AC-Grenzen, η-Kurven über Lastgrad, Standby |
| Geräte-Profil (Kennfelder, JSON) | `devices/profile/batteryprofile.py`, `data/profile/battery/*.json` | 2D-Limit-Maps (Temp×SoC), η-Kurven über C-Rate |
| Kurvenkern | `devices/profile/profilecurve.py` | `PrecomputedCurve` (Interpolation, Clamping, Loss-Scaling) |
| Nutzer-Konfiguration | `devices/settings/batterysettings.py` | `BatteriesCommonSettings`, `profile_adjustment`, SOC-Grenzen, Reserve, Voll-Lade-Policy |
| Auflösung Konfiguration→Betriebsparameter | `devices/settings/batteryresolution.py` | `resolve_nominal_capacity_wh`, `resolve_battery_parameters` |
| Messung → Betriebspunkt | `devices/settings/batterymeasurement.py` | `measure_operating_point` (SoC, Temp, Lade-/Entladeleistung) |
| **Kapazitätsschätzung aus Messung** | `measurement/batterycapacity.py` | `estimate_capacity()` |
| Messung-Zugriff + Endpoint | `measurement/measurement.py` (`estimate_battery_capacity`), `server/rest/measurement.py` | `POST /v1/measurement/battery-capacity/{battery_id}` |

### 1.2 Kapazität: Konfiguration, nicht Messung

- Effektive Kapazität = `profile_adjustment.nominal_capacity_wh`, sonst `nominal_capacity_wh`
  des Batteriemodell-Profils (`batteryresolution.py::resolve_nominal_capacity_wh`, Z. 364–390).
  Rein **Nennwert**, kein SOH-Begriff im Modell.
- Es gibt **keine automatische Anpassung** der aktiven Kapazität. Der Schätzer schreibt sein
  Ergebnis nur in ein separates Config-Feld `capacity_estimate` (in memory, REST-Flag
  `store_estimate`); Warnung im Ergebnis: „The active capacity_wh is unchanged."
  (`measurement/measurement.py::estimate_battery_capacity`, `server/rest/measurement.py` Z. 20–46)

### 1.3 Der messbasierte Kapazitätsschätzer (unser Kern-Vergleich)

`measurement/batterycapacity.py` — Mathematik (Docstring Z. 87–91, Kern Z. 169–170):

```
C · ΔSOC  =  η_c · E_Ladung  −  E_Entladung / η_d
C = (η_c · E_charge − E_discharge / η_d) / ΔSOC
```

- **Integration:** Trapez über vorzeichenbehaftete **DC-Batterieklemmen-Leistung**
  (`measurement_boundary: "battery_dc"` — AC am Wechselrichter wird explizit nicht unterstützt,
  Z. 17–21). Bei Vorzeichenwechsel wird das lineare Segment exakt bei Null geteilt, erst dann
  werden Lade-/Entlade-η getrennt angewendet (Z. 151–161: `parts`, `p*first/7200` =
  Trapez in Wh).
- **η ist Eingang, nicht geschätzt** — kommt aus Profil/Konfiguration
  (`resolve_operating_parameters`). Explizite Warnung (Z. 183):
  *„A single interval cannot independently identify both capacity and efficiencies."*
- **SOC-Anker:** Nutzer liefert `start_soc_percentage` / `end_soc_percentage` mit Attest
  `soc_reference ∈ {bms, external_calibration, voltage_current_anchor}` — der Aufrufer
  bestätigt, dass die Anker unabhängig von der zu fittenden Kapazität sind (Z. 30–42).
- **Qualitätsgates** (das ist Gold für uns):
  - `min_soc_change_percentage = 20` (zu kleines ΔSOC identifiziert C nicht),
  - `max_duration_hours = 168`,
  - lückenlose Abdeckung: Lücke > `max_gap_seconds` ⇒ Abbruch, keine Extrapolation zu den Ankern (Z. 167–168),
  - nur Samples mit `quality.status == "measured"`, endlich, keine Duplikate,
  - Sensor-Reset / „generation change" ⇒ Abbruch (Z. 142–143),
  - Plausibilität: der gefittete SoC-Verlauf darf 0..100 % nicht verlassen (Z. 173–179) —
    impliziter Test gegen falsche Anker/Polarität,
  - Ergebnis enthält `model_end_soc_error_percentage_points` als Validierungsgröße
    (Modell-SoC am Ende vs. Anker) und `capacity_change_percentage` ggü. Konfiguration.

### 1.4 SOC-Grenzen

- Nutzer: `min_soc_percentage` / `max_soc_percentage` (`batterysettings.py` Z. 444–457),
  validiert gegen technische Grenzen des Profils (`technical_min/max_soc_percent`).
- Pro Slot: `discharge_floor_pct` (Reserve, hebt min-SOC je Slot an, `storage.py::pack_discharge_floors`).
- Reserve-Policy: `reserve_soc_percentage` + Zeitfenster, Modi `window` / `load_margin`
  (Betriebsstrategie, nicht Physik).
- **Periodische Voll-Ladung** (`full_charge_*`, `batterysettings.py` Z. 1217–1307): Intervall in
  Tagen, Ziel-SoC, Erkennung wahlweise per SoC-Schwelle oder Messzähler
  (`…-full-charge-completed`) — praktisch ein Anker-Generator für Kapazitäts-/SoC-Kalibrierung.
- Start-SoC der Planung kommt aus Messung (`<device>-soc-factor`), sonst Warnung
  `battery_soc_missing` und Planung ab 0 % (`docs/akkudoktoreos/optimohmrakel42.md`).

### 1.5 Lade-/Entladeleistung

- Nennleistung `max_charge_power_w` / `max_discharge_power_w` plus **SoC- und
  temperaturabhängige C-Rate-Limit-Maps**: Profil-JSON enthält 2D-Felder
  `charge_limit_crate` / `discharge_limit_crate` (Achsen: Temperatur × SoC %, bilinear,
  clamp; `batteryprofile.py::ChargeDischargeLimitMap`, Beispiel `data/profile/battery/generic-lfp.json`).
- **Harte Temperatur-Cutoffs** (`hard_cutoffs`): LFP laden < 0 °C verboten usw.
- Ladestufen `charge_rates` (Faktoren der Nennleistung); passt eine Stufe nicht (z. B. nahe voll),
  fällt die Simulation auf die nächstniedrigere zurück (`storage.py::charge`, Z. 459–472).
- Runtime: dichte 101-Punkt-Tabellen pro Speicher (`T_CHARGE_LIMIT_WH`, `T_DISCHARGE_LIMIT_WH`,
  Index = SoC-Prozent bzw. Prozent der Nennleistung), numba-freundlich, `storage.py` Z. 25–66.

### 1.6 Wirkungsgrad

- **Batterie (DC-Seite):** Konstante `charging_efficiency`/`discharging_efficiency`
  (Default 0.88, `storage.py::StorageParams`) **oder** 1D-Kurve η(C-Rate)
  (`charging_efficiency_curve` als `(power_fraction, efficiency)`-Punkte).
  Beispiel `generic-lfp.json`: Lade-η 0.975 @ 0.05 C → 0.94 @ 1 C (Begründung I²R);
  AC/DC-Verluste gehören explizit **nicht** ins Batterieprofil, sondern in das
  Wechselrichter-Profil.
- **Wechselrichter (AC↔DC):** `devices/models/inverter.py` — getrennte Kurven
  `dc_to_ac_efficiency_curve` / `ac_to_dc_efficiency_curve` über **Lastgrad**
  (`load_fraction`), plus `standby_power_w`, `max_ac_charge_power_w`.
- **Betriebspunkt-Auflösung:** η wird pro Lauf am gemessenen Betriebspunkt abgelesen:
  `batteryresolution.py::_efficiency_at_power` (Z. 335–356) nutzt gemessene Lade-/Entladeleistung
  → C-Rate → Kurve; ohne Messung die Nennleistung. Gemessen wird der Betriebspunkt in
  `batterymeasurement.py::measure_operating_point` (Keys `…-soc-factor`, `…-temperature-degc`,
  `…-charge-power-w`, `…-discharge-power-w`).
- **Loss-Scaling:** `profilecurve.py::PrecomputedCurve.with_efficiency_at` (Z. 178–196):
  Ein einzelner bekannter η-Wert skaliert eine generische Kurve formtreu:
  `Faktor = (1−η) / (1−η_base)`, dann `η'(y) = 1 − Faktor·(1−y)`.
  Damit passt man ein generisches Kennfeld mit einer einzigen Mess-/Herstellerangabe an.
- **Kein Lernen von η aus Messdaten.** (Für Wärmepumpen/Räume existiert dagegen
  `thermal/thermallearning.py` — RC2-Parameter-Fitting aus Messungen; ein Pendant für
  Batterie-η gibt es nicht.)

### 1.7 Degradation / Alterung

**Fehlanzeige.** Kein SOH, kein capacity fade, kein Zyklenzähler, kein Kalender-Fading im
Code (Suche über `state of health|SOH|capacity fade|aging|degradation`: nur PV-Modul-Degradation
in `prediction/pvforecastakkudoktorlocal.py` und „degraded planning"-Warnungen in
`optimization/solutionmodel.py`). Alterung wird höchstens indirekt adressiert:
periodische Voll-Ladung (BMS-Kalibrierung) und der manuelle Kapazitätsschätzer, mit dem der
Nutzer Restkapazität selbst nachmessen kann.

### 1.8 Prognose-Ansätze (Kontext)

Die Batterie wird im OHMRAKEL42-Optimizer pro Slot mit Start-SoC aus Messung geplant
(`optimization/objective.py`, `solution.py`); Speichergesamtwert am Horizont nutzt
Wechselrichter-η bei Referenzlast (`inverter.py::reference_dc_to_ac_efficiency`,
`optimization/terminalvalue.py`). Ein messbasierter Kalibrierungs-Ansatz existiert nur auf
PV-Seite (Prognose-Kalibrierung `pvforecastakkudoktorlocal.py`) — Muster: Modellparameter aus
Messhistorie nachziehen.

---

## 2. Übernehmbare Ideen

1. **Segment-Qualitätsgates 1:1 übernehmen** (batterycapacity.py): lückenlose Abdeckung,
   nur `measured`-Qualität, Sensor-Reset-Check, Polarisitäts-Check, Mindest-ΔSOC,
   Verbot von Extrapolation an den Ankern. Das ist ein erprobter Katalog an Ausschlussgründen.
2. **Trapez-Integration mit Nullstellen-Aufteilung** vor getrennter η_c/η_d-Anwendung
   (Z. 151–161) — verhindert, dass Mischsegmente mit falschem η gerechnet werden.
3. **Getrennte Lade-/Entlade-Wirkungsgrade** als Modellnorm (`net = E_c·η_c − E_d/η_d`).
4. **Validierungsgröße „Modell-SoC-Fehler am Segmentende"** und
   `capacity_change_percentage` ggü. Nennwert — gute Kennzahlen für unser UI/Protokoll.
5. **Identifizierbarkeits-Warnung als Designprinzip:** EOS dokumentiert offen, dass ein
   Einzelintervall C und η nicht trennt. Genau diese Warnung rechtfertigt unseren
   Joint-Ansatz über mehrere Segmente.
6. **`with_efficiency_at` (Loss-Scaling):** generisches Kennfeld + ein Messpunkt =
   formtreu skalierte Kurve. Nützlich, wenn wir später η(P)-Abhängigkeit aus wenigen
   Segment-Bins aufbauen.
7. **Dichte 101-Punkt-Tabellen** (Index = SoC-% bzw. Leistungs-%) statt Kurven-Interpolation im
   Hot Path — einfach, numba-/numpy-tauglich.
8. **Trennung Profil (Typ) vs. profile_adjustment (Einheit)** mit Auflösungsreihenfolge
   Adjustment > Profil > Fallback — passt zu unserer Kapazität-frage: Nennwert aus Typ,
   Ist-Wert aus Messung als eigene Schicht.
9. **Schätzung nie automatisch die aktive Konfiguration überschreiben lässt** (separates
   `capacity_estimate`-Feld + Warnung) — Governance-Vorbild: Vorschlag ja, Auto-Apply nein.
10. **Voll-Lade-Erkennung per Messzähler** (`full_charge_completion: measurement`) — bei uns
    der natürliche Trigger für „Voll-Ladesegment abgeschlossen → Kapazitäts-Update".
11. **SoC-Anker-Attest (`soc_reference`)** — bei uns analog dokumentieren, dass ΔSOC aus
    BMS-SoC kommt und damit selbst kapazitätsunabhängig sein muss (Problem: BMS-SoC ist oft
    *auf die konfigurierte Kapazität gerechnet* → zirkulär; EOS adressiert das nur per
    Nutzer-Attest).

## 3. Wo wir messbasierter sein können (Abgrenzung / unser Mehrwert)

| Thema | EOS | Unser Segment-Ansatz |
|---|---|---|
| Messgrenze | nur DC an Batterieklemmen Pflicht | **AC-Leistung** × ΔSOC — bei uns real vorhanden; η_eff erfasst dann die ganze Kette (Wechselrichter + Batterie + BMS-Verbrauch) |
| η | Eingang aus Konfiguration/Profil, wird nie geschätzt | **aus Messung**: η ≈ E_ac·… je Segment; Joint-Schätzung von C und η über mehrere Segmente löst genau die Identifizierbarkeit, die EOS im Einzelintervall ablehnt (verschiedene ΔSOC/Punkte ⇒ überbestimmtes LSQ-System in (C, η_c, η_d)) |
| Kapazität | Nennwert; Schätzung manuell per REST, Einzelintervall, ΔSOC ≥ 20 % | automatisch bei jedem qualifizierenden Voll-Ladesegment: `C = E_ac·η / ΔSOC`; Pooling vieler (auch kleiner) Segmente per gewichteter Kleinste-Quadrate |
| Alterung | gar nicht | **SOH-Drift**: Zeitreihe C_est(t)/C_nom mit Change-Point/EWMA; η-Drift als Frühindikator |
| η-Abhängigkeit | Kurve über C-Rate aus Hersteller-Profil (statisch) | aus Messdaten nach C-Rate- (und ggf. Temperatur-)Bins, initial mit EOS-artigem Loss-Scaling aus einem Global-η |
| Trigger | Nutzer startet Schätzung manuell | Hintergrund-Job: Segment-Erkennung (Voll-Ladung, Anker über BMS-SoC 0/100 % oder Voll-Lade-Melder), Gates aus EOS übernehmen |

Konkrete Formel-Notiz für unser Dokument: pro Segment i mit gemessener AC-Energie E_i und
SoC-Ankern Δsoc_i gilt linear in den Unbekannten
`E_i = (C/η_c)·Δsoc_i⁺ + η_d·C·Δsoc_i⁻` (Lade-/Entladeteil getrennt, Vorzeichen wie EOS Z. 169);
bei n ≥ 2 Segmenten mit unterschiedlichem ΔSOC-Verhältnis sind C, η_c, η_d jointly
identifizierbar — EOS' Ein-Intervall-Unmöglichkeit (Warnung Z. 183) gilt für unser Pooling nicht.

Caveats, die wir von EOS erben: BMS-SoC ist häufig kapazitätszirkulär (Anker-Problem),
Standby-/Messfehler der AC-Leistung schlagen direkt auf η, und Temperaturabhängigkeit von η
sollte mindestens als Bin-Variable mitlaufen (EOS bildet sie in Limit-Maps, nicht in η-Kurven ab).
