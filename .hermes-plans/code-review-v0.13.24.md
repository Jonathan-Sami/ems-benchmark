# Code-Review addons/ems-benchmark/benchmark/*.py (v0.13.24, 2026-12-13)

Statische Analyse + gezielte Reproduktionen (ohne scipy lokal: model.py nur statisch geprüft).
JS in web.py per `node --check` syntaxgeprüft; render()-Smoke-Test mit Temp-DB: alle Platzhalter ersetzt, /api/days roundted OK.

## Schwere Bugs

### 1. Wand-Box Anwesenheits-Fenster tot: Binärsensor "on"/"off" → alles NaN — ha.py:52-57 + 159-165
`fetch_history` wandelt States mit `float(s["state"])`; binäre HA-Sensoren liefern "on"/"off" →
ValueError → val=None → `resample` ergibt für den kompletten Tag NaN (reproduziert).
In `build_day_traces`: `window = conn > 0.5` → alles False → Fallback `wb0 > 0.1`.
Konsequenz: Die Option „Auto anwesend (Binärsensor)“ ist wirkungslos; das Optimum darf nur in
den Slots laden, in denen real geladen wurde → Sparpotential systematisch unterschätzt.
Fix: `val = 1.0 if state in ("on","true","1") else 0.0 ...` bevor float() scheitert.

### 2. MQTT-Index ist reziprok — mqtt.py:108
`"index": r[0] / r[1]` = SUM(real)/SUM(optimum). Überall sonst (model.py:245, web.py:445) ist
Index = optimum/real. Reproduziert: real 10 €/opt 5 € → MQTT 2.000, Dashboard 50 %.
Semantik invertiert (1.0 = perfekt, >1 = schlecht statt ≤1). Fix: `r[1] / r[0] if r[0] else None`.

### 3. fester UTC-Offset: Tag verschiebt sich nach DST-Wechsel um 1 h — daemon.py:53-55, 439
`datetime.now().astimezone().tzinfo` liefert einen fixen `datetime.timezone` (reproduziert: „CET“),
der künftige DST-Wechsel NICHT mitmacht. `tz` wird einmal in `main()` (Zeile 439) für die
gesamte Laufzeit (Wochen/Monate) eingefroren. Nach der Zeitumrechnung liegt die „Mitternacht“
(Zeilen 264-266) für den History-Call 1 h daneben → benchmarkter Tag = 01:00–01:00 (bzw. 23–23).
Betrifft auch web.start_server(…, tz) und die Push-/Sleep-Planung (Zeilen 523-545).
Fix: `zoneinfo.ZoneInfo(os.environ.get("TZ","Europe/Berlin"))` oder tz pro Tag neu bestimmen.

### 4. `or`-Fallback frisst bewusste 0-Werte — daemon.py:132-135
`float(wp.get("Mindestleistung in kW", 0.5) or 0.5)`: Nutzer-Wert 0.0 (Schema erlaubt float,
Default 0.0 existiert) wird als „fehlend“ behandelt → WP: 0→0.5/2.0 kW, Wallbox: 0→1.0/11.0 kW.
Reproduziert. Wer z. B. Wallbox-Höchstleistung 0 setzt (Gerät deaktiv), bekommt 11 kW ins Modell.
Fix: `v = wp.get(...); v = 0.5 if v is None else float(v)`.

## Mittlere Bugs

### 5. Lücken im Netz-Sensor sind für das Coverage-Gate unsichtbar — ha.py:136-137 + 172-173
`imp = np.where(net > 0, net, 0.0)` vernichtet NaN (reproduziert: isnan(imp).any()==False),
bevor `nan_mask` (Zeile 172) sie erfassen könnte. Fällt der Netz-Sensor stundenweise aus,
bleibt coverage=1.0 und der Tag passiert das Gate; die Lücke taucht nur als Restfehler auf
(nachts evtl. gar nicht). Analog `rs()`-Pfad für getrennte Sensoren: dort bleibt NaN erhalten —
inkonsistent. Fix: NaN-Maske von `net` vor dem np.where ziehen.

### 6. Negative Tageskosten werden als „Konfigurationsfehler“ verworfen — daemon.py:373 + model.py:245
Bei negativen Preisen (Direktvermarktung, negative Spotpreise) kann real_cost < 0 werden.
Dann ist quotient = opt/real ≥ 1 (reproduziert: opt=-12, real=-5 → q=2.4) → Tag mit
irreführendem „Index > 100 %, Geräte-Konfiguration prüfen“-Hint verworfen. real_cost==0 → NaN →
gleicher Pfad, Hint passt hier sogar nicht („Index undefiniert“ wäre korrekt). Edge-Case, aber
real mit Tibber-Co.-Tarifen.

### 7. resample ist O(n_slots × n_points) — ha.py:80-94
Reproduziert: 50k State-Changes (Wallbox ~2 s Updates) × 8640 Slots (10 s-Auflösung) = 31 s pro
Sensor; mit 10 Sensoren Minuten. Der Dashboard-Job „Gestern bewerten“ (web.py:625, timeout=900)
kann bei 10 s-Auflösung und vielen schnell ändernden Sensoren kippen. Sortierung + binäre Suche
/ np.searchsorted-Vectorisierung statt verschachtelter Schleife.

## Leichte Bugs / toter Code

- **web.py:604-605**: `hp_on`/`wb_on` lesen nur das v6-Menüformat; Alt-Installationen
  (flache „Sensoren“-Liste) zeigen „nicht konfiguriert“-Kacheln, obwohl Sensor konfiguriert.
- **web.py:550-551**: `entity_check` prüft „Netz Bezug/Einspeisung“ nur aus `Zähler`,
  daemon.py:113-116 nutzt zusätzlich den HEMS-Alt-Fallback → Alt-Setups werden nie gewarnt.
- **web.py:659**: `/api/day-series` öffnet SQLite ohne timeout (Default 5 s) → bei Schreiblock
  (Backfill) 500 → JS zeigt „Keine Zeitreihen“ statt „Datenbank beschäftigt“.
- **web.py:349**: überschreibt jeden Fetch-Fehler mit „Tag wurde vor v0.9.0 bewertet“.
- **web.py:677**: `/run` prüft `_RUN_STATE["running"]` ohne Lock → Doppelstart möglich.
- **web.py:602-611**: `sub` (Hersteller-/Haushalts-Strings aus Optionen/Overlay) wird
  unescaped in HTML interpoliert (Self-XSS nur, lokales Dashboard).
- **mqtt.py:48-49**: `self.s.recv(4)` kann Short-Read liefern → falscher „kein CONNACK“-Fehler.
- **mqtt.py:7 vs 22-29**: Doku sagt 20 Sensoren (5×4), real 6 Metriken × 4 = 24.
- **quality.py:46**: `np.any(price_imp != 0)` — fehlt der Preis-Sensor, scheitert das Gate mit
  Coverage-1.0-Tags, Dashboard labelt das als „Sensorabdeckung unter 90 %“ (falscher Text).
- **daemon.py:386**: `index_raw: result.quotient` kann NaN sein → nicht-strict-JSON in
  quality_flags (Python-Reader verzeigert's, externe Konsumenten nicht).
- **daemon.py:268**: ohne konfigurierte Sensoren wird `filter_entity_id=` (leer) gesendet →
  HA liefert ggf. die Historie ALLER Entitäten (Erstinstall-Lauf, großer Payload).
- **store.py:9**: Spalte `resolution_min` enthält Sekunden (daemon.py:388) — Namens-/Wert-
  Diskrepanz, aktuell nur kosmetisch, da niemand die Spalte liest.
- **Toter Code**: model.py:94 `E_mid` ungenutzt; model.py:26 `sieye`, `diags` importiert aber
  nie verwendet; quality.py:18 `n` ungenutzt.
- **model.py:249**: `round(q,4)` vor daemon.py:373-Grenze → q=1.00004 wird zu 1.0 und als
  gültig durchgewinkt (Bagatelle).

## Verifiziert in Ordnung
- series.py: Resampling/Step (10s→30er-Mittel, t-Minuten, E[:n], cap==0→1.0, cons/pv==0-Guards) ✓
- model.py: Bilanz-/SOC-Dynamik, Komplementarität z (auch Relaxation), E[0]/E[N]-Klemmung ✓
- store.py: Transaktionen/Commits ok, save_skipped pushed=1 ✓; daemon push_pending 9-Spalten-Unpack ✓
- web.py JS: Syntax ok (node --check), render()/win()/kwnum()/countUp()-Pfade inkl. Null-Tags ✓
- mqtt.py: MQTT-Paket-Encoding (Remaining Length, CONNECT/PUBLISH/DISCONNECT) ✓
