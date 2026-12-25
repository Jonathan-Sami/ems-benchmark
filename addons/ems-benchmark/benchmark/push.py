"""Push daily benchmark results to the community API.

Privacy contract: ONLY aggregate numbers + product metadata leave the house.
No raw sensor data, no addresses. household_id is a locally generated random
hash stored in /data/household_id (never derived from anything real).
"""
import json
import urllib.request


def push_day(api_url, payload, timeout=30):
    req = urllib.request.Request(
        api_url.rstrip("/") + "/api/v1/daily",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def build_payload(date, version, resolution_min, result, flags,
                  household_id, devices):
    # Datenschutz: es verlassen NUR Index + Geräte-Metadaten das Haus.
    # Kosten, Durchsatz und Qualitäts-Flags bleiben lokal.
    return {
        "benchmark_version": version,
        "household_id": household_id,
        "date": date,
        "resolution_min": resolution_min,
        "quotient": result.quotient,
        "devices": devices,   # manufacturer/model selections from options
    }


def device_shares(phi_hp, phi_batt, phi_wb, gap):
    """Prozent-Anteile für den Push (v0.17.0): nur Prozent, NIE Euro.

    Negative φ (Gerät besser als das Optimum) werden auf 0 geklemmt, die
    übrigen auf Summe 100 % normalisiert — die Website zeigt so immer eine
    saubere 100-%-Aufteilung. None, wenn kein verwertbarer Anteil existiert.
    """
    if phi_hp is None or phi_batt is None or phi_wb is None:
        return None
    if gap is None or gap <= 0:
        return None
    pos = [max(v, 0.0) for v in (phi_hp, phi_batt, phi_wb)]
    s = sum(pos)
    if s <= 0:
        return None
    return {"hp": round(100.0 * pos[0] / s, 1),
            "batt": round(100.0 * pos[1] / s, 1),
            "wb": round(100.0 * pos[2] / s, 1)}
