#!/usr/bin/env python3
"""Erzeugt demo.html für www.ems-benchmark.de (Mitmachen-Reiter).

Zieht das Live-Dashboard des Add-ons auf 192.168.2.144:8091 (damit die Demo
immer exakt dem aktuellen Add-on-Stand entspricht), bettet Chart.js und die
Daten der letzten 14 Tage inline ein und überschreibt fetch(), sodass die
Seite vollständig statisch und ohne Live-Anbindung ans Heimnetz läuft.
Ziel: VPS /opt/ems-benchmark/demo.html (scp, Key id_ed25519_hostinger).
"""
import json
import re
import subprocess
import urllib.request

DASH = "http://192.168.2.144:8091"
VPS = "root@201.58.227.150"
KEY = "/home/kai/.ssh/id_ed25519_hostinger"
CHARTJS = "/home/kai/energy-universe/ems-benchmark/addons/ems-benchmark/benchmark/chart.umd.min.js"
N_TAGE = 14


def get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read()


def main():
    html = get(DASH + "/").decode()
    days = json.loads(get(DASH + "/api/days").decode())["days"]
    bewertet = [d for d in days if d.get("q")]
    if not bewertet:
        raise SystemExit("keine bewerteten Tage — Abbruch")
    letzter = max(d["d"] for d in bewertet)
    serien = {}
    for d in sorted(bewertet, key=lambda x: x["d"])[-N_TAGE:]:
        serien[d["d"]] = json.loads(
            get(f"{DASH}/api/day-series?date={d['d']}").decode())
    chartjs = open(CHARTJS).read()

    demo = {"generated": letzter, "days": {"days": days}, "series": serien}
    shim = """<script>window.DEMO=%s;
(function(){const J={'Content-Type':'application/json'};const R=(s)=>Promise.resolve(new Response(s,{headers:J}));
const f=window.fetch;window.fetch=function(u){const s=String(u);
if(s.includes('api/day-series')){const m=s.match(/date=([^&]+)/);const d=m?decodeURIComponent(m[1]):'';
return R(JSON.stringify(DEMO.series[d]||{error:'Demo: Zeitreihen nur für die letzten 14 Tage'}))}
if(s.includes('api/days'))return R(JSON.stringify(DEMO.days));
if(s.includes('api/run-status'))return R('{"running":false,"log":["Demo-Schnappschuss — Berechnung deaktiviert"]}');
if(s.includes('api/entity-check'))return R('{"items":[]}');
if(/(^|\\/)run(\\?|$)/.test(s.split(location.origin)[1]||s))return R('{"msg":"Demo: Berechnung ist deaktiviert"}');
return f.apply(this,arguments)}})();</script>
<div style="background:#ecfdf5;border:1px solid #a7f3d0;color:#065f46;border-radius:12px;padding:10px 14px;margin:14px auto;max-width:1080px;box-sizing:border-box;font-size:13.5px;text-align:center">Echte Messdaten aus dem Haushalt des Autors · Stand: <b>%s</b> · täglich aktualisierter Schnappschuss · Berechnung deaktiviert</div>""" % (
        json.dumps(demo, separators=(",", ":")), letzter.replace("-", "."))

    html = html.replace('<script src="chart.js"></script>',
                        "<script>" + chartjs + "</script>")
    html = re.sub(r"<body([^>]*)>", lambda m: "<body" + m.group(1) + ">" + shim,
                  html, count=1)
    out = "/tmp/ems-demo.html"
    open(out, "w").write(html)
    print(f"demo.html: {len(html)//1024} KB, Stand {letzter}, "
          f"{len(serien)} Tag/Serien")
    subprocess.run(["scp", "-i", KEY, "-o", "StrictHostKeyChecking=accept-new",
                    out, f"{VPS}:/opt/ems-benchmark/demo.html"], check=True)
    print("auf VPS übertragen")


if __name__ == "__main__":
    main()
