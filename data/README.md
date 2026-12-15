# Wärmepumpen-Kennfelder (`wp_kennfelder.json`)

Datensatz für die Realitätschärfe des EMS-Benchmarks: Die Wärmepumpe wird im MILP nicht
nichtlinear — stattdessen wird das Kennfeld **exogen vorgerechnet**. Pro Zeitslot entsteht
aus gemessener Außentemperatur + Heizkurz (Vorlauftemperatur-Funktion) ein COP(t) sowie
Leistungsgrenzen P_min(t)/P_max(t). Diese Datei liefert die Kurvenbibliothek.

Erhoben ab 14.12.2026. Modelliste mit Marktbegründung: `wp_modelle.md`.
Fortschritt/Lücken: `wp_kennfelder_progress.md`.

## Dateien

| Datei | Inhalt |
|---|---|
| `wp_kennfelder.json` | Der Datensatz (wächst aus `data/_shards/`, Merge: `scripts/wp_kennfeld_merge.py`) |
| `wp_kennfelder.schema.json` | JSON-Schema (draft 2020-12), verbindlich |
| `wp_kennfelder.csv` | Export zur Durchsicht (eine Zeile je Testpunkt; neu generieren: `scripts/wp_kennfeld_check.py`) |
| `wp_kennfelder_progress.md` | erledigt / offen / problematisch |
| `_shards/` | Rohergebnis je Recherche-Gruppe (Audit-Spur) |
| `EMS-Benchmark_Herstellerlisten.md`, `hersteller_hems_finder_roh.json` | ältere HEMS-Herstellerlisten (anderer Zweck) |

## Schema (Kurzfassung)

```jsonc
{
  "schema_version": "1.0",
  "generated": "2026-12-14",
  "modelle": [
    {
      "id": "viessmann-vitocal-250-a-12",   // kleingeschrieben, stabil
      "hersteller": "Viessmann",
      "modell": "Vitocal 250-A AWM-A 250.A.12",
      "baureihe": "Vitocal 250-A",
      "typ": "luft/wasser",                 // | "sole/wasser"
      "bauform": "monoblock",               // | "split" | "innen" | null
      "kaeltemittel": "R290",
      "leistungsklasse_kW": 11.6,           // Nennwärmeleistung der Klasse
      "bezugspunkt": "A-7/W35",             // Worauf sich die Klasse bezieht!
      "testpunkte": [
        { "bezeichnung": "A7/W35",          // EN-14511-Punkt
          "T_amb_C": 7.0,                   // Sole: Sole-Eintritt (B0 -> 0.0)
          "T_flow_C": 35.0,
          "P_th_kW": 11.6, "cop": 5.2,
          "P_el_kW": 2.23,                  // abgedruckt ODER abgeleitet
          "P_el_abgeleitet": false,         // true = P_th/cop gerechnet
          "flags": [] }
      ],
      "modulation": { "p_min_kW": 2.5, "p_max_kW": 11.6, "quelle": "Datenblatt S.2" },
      "max_vorlauftemperatur_C": 58.0,
      "quelle": { "url": "https://…", "dokumenttyp": "datenblatt",
                  "abrufdatum": "2026-12-14", "hinweis": "Tabelle S.3" },
      "quality": "datenblatt",              // | "prüfbericht" | "community" | "interpoliert"
      "flags": ["punkt_fehlt:A-7/W50"],
      "kommentar": null
    }
  ]
}
```

**Pflicht-Testpunkte** luft/wasser: A7/W35, A7/W55, A2/W35, A2/W50, A-7/W35, A-7/W50;
sole/wasser: B0/W35, B0/W50. Fehlt ein Punkt belegt: Eintrag mit `null`-Werten +
Flag `punkt_fehlt:<name>`. **Nichts wird geschätzt** — `null` ist eine Aussage.

**Plausibilitäts-Bänder** (Check `scripts/wp_kennfeld_check.py`, markiert nur):
COP A7/W35 3.5–5.5 · A2/W35 3.0–4.5 · A-7/W35 2.5–4.0 · A7/W55 2.4–3.5 ·
P_th(A7) > P_th(A-7) · COP fällt mit (T_flow − T_amb)-Abstand.
Sole-Richtwerte B0/W35 3.5–5.5, B0/W50 2.8–4.2 sind **eigene Leitplanken**, keine Norm.

**quality-Grammatik:** `datenblatt` = Hersteller-PDF; `prüfbericht` = TÜV/Stirling-Test/
wärmepumpen-test.com/EHPA; `community` = Akkudoktor-Wiki o. ä.; `interpoliert` = Wert aus
Diagramm abgelesen oder zwischen Punkten interpoliert (immer mit Herleitung in `kommentar`).

## Offene Fragen

1. **Modulationsgrenzen:** Manche Hersteller nennen min/max nur in App/Installations-
   unterlagen (z. B. teils Panasonic, Mitsubishi). Bisher: `null` + Flag. Alternative:
   Community-Belege (App-Screenshots) mit quality `community` zulassen — Entscheidung offen.
2. **Split-Altgeräte** (Vitocal 200-S, aroTHERM VWL 5/6, WPLS2): Archiv-Datenblätter oft
   nur als Scan; Kennwerte dann ggf. `community`. Fürs Benchmark-Training problematisch?
3. **Leistungsklassen-Referenz:** Viessmann benennt nach A-7/W35, die Mehrzahl nach A7/W35.
   Über `bezugspunkt` dokumentiert — Auswerter müssen das respektieren.
4. **Hydrobox-Kombinationen** (Split): Kennwerte gelten für Außengerät + Hydrobox gemischt;
   Hydrobox-Pumpenanteil steckt nicht in `P_el`. Für Slot-Simulation ggf. Korrektur nötig.
5. **Warmwasser-Punkte** (B0/W48, A7/W48 …) sind nicht aufgenommen — Benchmark heizt nur.
6. **Zyklentakt/Mindestlaufzeit** ist nicht im Datensatz (kommt aus Anlagendynamik, nicht
   Kennfeld) — gehört ggf. in eine zweite Datei.

## Nutzung im Modell (geplanter Zuschnitt)

Exogene Vorrechnung pro Slot: T_amb(t) messen → T_flow(t) aus Heizkurz → bilinear über
(T_amb, T_flow) im Kennfeld interpolieren → COP(t), P_th_max(t); P_min aus `modulation`.
Modelle mit `quality: interpoliert` oder vielen `flags` nur mit Abschlag verwenden.
