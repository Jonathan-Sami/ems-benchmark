"""Lokales Dashboard des EMS-Benchmark-Add-ons (Port 8091, auch via Ingress).

Zeigt die bewerteten Tage: KPIs, Säulendiagramm und Tabelle.
Konfiguration passiert ausschliesslich im nativen HA-Konfigurationsreiter —
dieses Dashboard ist reine Anzeige. Helles Design im Stil der Community-
Website (Ink #0F172A, Akzent #10B981), mit Animationen.
"""
import datetime as dtm
import json
import os
import sqlite3
import subprocess
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from benchmark import userconfig
from benchmark import ha as _ha

_LOCK = threading.Lock()
_RUN_STATE = {"running": False, "log": [], "started": None}
_DATA_DIR = os.environ.get("BENCH_DATA", "/data")
_OPTIONS_FILE = os.environ.get("BENCH_OPTIONS", "/data/options.json")
SITE_URL = os.environ.get("BENCH_API_URL", "https://www.ems-benchmark.de")

LOGO = ('<svg viewBox="0 0 512 512" fill="none" stroke-linecap="round" '
        'stroke-linejoin="round"><path d="M84 208 L256 72 L428 208" stroke="currentColor" '
        'stroke-width="30"/><rect x="132" y="336" width="66" height="96" rx="16" '
        'fill="currentColor"/><rect x="223" y="288" width="66" height="144" rx="16" '
        'fill="currentColor"/><rect x="314" y="240" width="66" height="192" rx="16" '
        'fill="#10B981"/></svg>')

CSS = """
:root{--ink:#0f172a;--mut:#64748b;--line:#e2e8f0;--bg:#f4f6f9;--card:#ffffff;
--green:#10b981;--orange:#f97316;--red:#ef4444;--amber:#f59e0b;
--c-price:#94a3b8;--c-soc:#86efac;--c-pv:#f59e0b;--c-base:#ef4444;--c-hp:#ec4899;
--c-wb:#8b5cf6;--c-bc:#65a30d;--c-bd:#22c55e;--c-imp:#0ea5e9;--c-exp:#14b8a6;
--seg:#eef1f6;--seg-on:#ffffff;--hover:#f8fafc;--kpi1:#ffffff;--kpi2:#fbfcfe;
--btn-bg:var(--ink);--btn-fg:#fff;--btn-bd:transparent;--input-bg:#fff;--grid:#eef1f6;--tip-bg:#0f172a;--tip-fg:#fff;
--shadow:0 1px 2px rgba(15,23,42,.05),0 8px 24px -12px rgba(15,23,42,.12)}
@media (prefers-color-scheme: dark){:root:not(.light){--ink:#dce3ea;--mut:#94a1b0;--line:#2a333f;--bg:#0f141a;--card:#171e27;
--c-price:#5b6675;--c-soc:#5ecf92;--c-pv:#d9a441;--c-base:#d97b7b;--c-hp:#e07aa8;
--c-wb:#a78bda;--c-bc:#84a95c;--c-bd:#5fbf7a;--c-imp:#5aa9d6;--c-exp:#4fb3a5;
--seg:#1d2530;--seg-on:#2a3441;--hover:#1d2530;--kpi1:#1a222c;--kpi2:#141b23;
--btn-bg:#1d2530;--btn-fg:#dce3ea;--btn-bd:#33404f;--input-bg:#121922;--grid:#232d39;--tip-bg:#2a3441;--tip-fg:#dce3ea;
--shadow:0 1px 2px rgba(0,0,0,.4),0 10px 26px -12px rgba(0,0,0,.6)}
:root:not(.light) .idx.good{background:#0d3323;color:#4ade80}
:root:not(.light) .idx.mid{background:#3a2b0d;color:#fbbf24}
:root:not(.light) .idx.bad{background:#3a1214;color:#f87171}}
html.dark{--ink:#dce3ea;--mut:#94a1b0;--line:#2a333f;--bg:#0f141a;--card:#171e27;
--c-price:#5b6675;--c-soc:#5ecf92;--c-pv:#d9a441;--c-base:#d97b7b;--c-hp:#e07aa8;
--c-wb:#a78bda;--c-bc:#84a95c;--c-bd:#5fbf7a;--c-imp:#5aa9d6;--c-exp:#4fb3a5;
--seg:#1d2530;--seg-on:#2a3441;--hover:#1d2530;--kpi1:#1a222c;--kpi2:#141b23;
--btn-bg:#1d2530;--btn-fg:#dce3ea;--btn-bd:#33404f;--input-bg:#121922;--grid:#232d39;--tip-bg:#2a3441;--tip-fg:#dce3ea;
--shadow:0 1px 2px rgba(0,0,0,.4),0 10px 26px -12px rgba(0,0,0,.6)}
html.dark .idx.good{background:#0d3323;color:#4ade80}
html.dark .idx.mid{background:#3a2b0d;color:#fbbf24}
html.dark .idx.bad{background:#3a1214;color:#f87171}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
background-image:radial-gradient(1200px 500px at 85% -160px,rgba(16,185,129,.10),transparent 60%),
radial-gradient(900px 420px at -10% -140px,rgba(249,115,22,.08),transparent 60%)}
.wrap{max-width:1360px;margin:0 auto;padding:26px 28px 60px}
header{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:22px}
.brand{display:flex;align-items:center;gap:10px;font-weight:800;font-size:19px;letter-spacing:-.3px}
.brand svg{width:30px;height:30px}
.verchip{font-size:11.5px;font-weight:700;color:var(--mut);background:var(--card);border:1px solid var(--line);
border-radius:99px;padding:2px 10px;margin-left:2px;vertical-align:2px}
.sitebtn{display:inline-flex;align-items:center;gap:9px;background:var(--btn-bg);color:var(--btn-fg);text-decoration:none;
border:1px solid var(--btn-bd);
font-weight:700;font-size:14.5px;padding:11px 20px;border-radius:99px;
transition:transform .25s cubic-bezier(.16,1,.3,1),box-shadow .25s;box-shadow:0 10px 26px -12px rgba(15,23,42,.5)}
.sitebtn:hover{transform:translateY(-3px);box-shadow:0 18px 34px -14px rgba(15,23,42,.55)}
.sitebtn svg{width:16px;height:16px;transition:transform .25s}
.sitebtn:hover svg{transform:translate(3px,-3px)}
.themebtn{width:42px;height:42px;border-radius:50%;border:1px solid var(--line);background:var(--card);
color:var(--ink);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;
transition:transform .25s cubic-bezier(.16,1,.3,1),box-shadow .25s;box-shadow:var(--shadow);flex:none}
.themebtn:hover{transform:translateY(-3px)}
.themebtn svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
.headbtns{display:flex;align-items:center;gap:12px}
.sub{color:var(--mut);font-size:13px;margin:-14px 0 22px}
.card{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:20px 22px;
box-shadow:var(--shadow);margin-bottom:18px;animation:rise .5s cubic-bezier(.16,1,.3,1) both}
.card:nth-of-type(2){animation-delay:.06s}.card:nth-of-type(3){animation-delay:.12s}.card:nth-of-type(4){animation-delay:.18s}
@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
.controls{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:16px}
.seg,.dseg{display:inline-flex;background:var(--seg);border-radius:99px;padding:3px}
.seg button,.dseg button{border:0;background:transparent;font:inherit;font-weight:600;font-size:13.5px;color:var(--mut);
padding:7px 16px;border-radius:99px;cursor:pointer;transition:all .2s}
.seg button.on,.dseg button.on{background:var(--seg-on);color:var(--ink);box-shadow:0 1px 6px rgba(15,23,42,.14)}
.seg button:not(.on):hover,.dseg button:not(.on):hover{color:var(--ink)}
select.dsel{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:9px;
padding:7px 10px;font:inherit;font-size:13.5px;cursor:pointer}
.dhead{margin-left:auto;display:flex;gap:18px;align-items:center;flex-wrap:wrap}
.dstat{font-weight:700;font-size:13.5px;color:var(--ink);white-space:nowrap}
.dstat span{color:var(--mut);font-weight:600;margin-right:6px}
.dsave{font-weight:700;font-size:13.5px;color:var(--green);border:1px solid var(--green); border-radius:99px;padding:5px 14px;white-space:nowrap}
.dpills{display:inline-flex;gap:8px;flex:none}
.warnbar{display:none;border:1px solid var(--red);color:var(--red);border-radius:12px;
 padding:9px 14px;margin:12px 0 0;font-size:13px;font-weight:600}
.dwrap{position:relative;height:400px;touch-action:pan-y;
 -webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
.dgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(142px,1fr));gap:7px;margin-top:12px;
 -webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
.rc{border:1px solid var(--line);border-radius:11px;padding:6px 10px;background:var(--bg);
 display:flex;flex-direction:column;gap:1px;transition:transform .15s,border-color .15s,box-shadow .15s,opacity .2s}
.rc .t{display:flex;align-items:center;gap:5px;font-size:10px;color:var(--mut);
 text-transform:uppercase;letter-spacing:.05em;white-space:nowrap;overflow:hidden}
.rc .t i{width:8px;height:8px;border-radius:3px;flex:none}
.rc .vb{font-size:14px;font-weight:700;color:var(--fg);font-variant-numeric:tabular-nums;white-space:nowrap;
 background:none;border:0;padding:4px 6px;margin:-4px -6px;border-radius:7px;cursor:pointer;
 -webkit-appearance:none;appearance:none;text-align:left;font-family:inherit;
 -webkit-tap-highlight-color:transparent;transition:background .15s;
 align-self:flex-start;touch-action:manipulation}
.rc .vb:hover{background:color-mix(in srgb,var(--accent) 14%,transparent)}
.rc .vb:focus{outline:none}
.rc.time b{font-size:14px;font-weight:700;font-variant-numeric:tabular-nums}
.rc .sub{font-size:10.5px;color:var(--mut);font-style:normal}
.rc.click{cursor:pointer;transition:transform .15s,border-color .15s,box-shadow .15s,opacity .2s}
.rc.click:hover{border-color:var(--accent);transform:translateY(-2px);box-shadow:0 3px 10px rgba(15,23,42,.12)}
.rc.click:active{transform:translateY(0) scale(.97)}
.rc.off{opacity:.32}
.rc.off .vb{text-decoration:line-through}
.rc.time{grid-row:span 2;border:0;background:transparent;padding-left:0}
.rc.time b{font-size:15px}
.rc.na b{font-size:11px;color:var(--mut)}
.rc.time b{color:var(--ink)}
input[type=date]{font:inherit;font-size:13.5px;border:1px solid var(--line);border-radius:10px;padding:7px 10px;background:var(--input-bg);color:var(--ink)}
.note{color:var(--mut);font-size:12.5px}
.bad{color:var(--red)}
.kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:7px;margin-bottom:18px}
.kpi{transition:transform .15s,border-color .15s,box-shadow .15s}
.kpi:hover{border-color:var(--accent);transform:translateY(-2px);box-shadow:0 3px 10px rgba(15,23,42,.12)}
.kpi b{font-size:16px;font-weight:700;font-variant-numeric:tabular-nums}
.kpi b.good{color:var(--green)}.kpi b.mid{color:var(--amber)}.kpi b.bad{color:var(--red)}
#chart.hl-r .bar[fill="var(--green)"],#chart.hl-o .bar[fill="var(--orange)"]{opacity:.2}
#chart.hl-r .bar[fill="var(--orange)"],#chart.hl-o .bar[fill="var(--green)"]{filter:brightness(1.12)}
h3{margin:0 0 12px;font-size:15.5px}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th{text-align:left;color:var(--mut);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.4px;
padding:8px 10px;border-bottom:1px solid var(--line)}
td{padding:9px 10px;border-bottom:1px solid var(--grid);font-variant-numeric:tabular-nums}
tbody tr{transition:background .15s}
tbody tr:hover{background:var(--hover)}
tbody tr:last-child td{border-bottom:0}
.tscroll{overflow-x:auto}
.idx{display:inline-block;min-width:56px;text-align:center;font-weight:700;border-radius:99px;padding:2px 9px;font-size:12.5px}
.idx.good{background:#d1fae5;color:#065f46}.idx.mid{background:#fef3c7;color:#92400e}.idx.bad{background:#fee2e2;color:#991b1b}
.legend{display:flex;gap:18px;font-size:12.5px;color:var(--mut);margin:4px 2px 8px}
.legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.bar{transform-box:fill-box;transform-origin:bottom;animation:grow .7s cubic-bezier(.16,1,.3,1) both}
@keyframes grow{from{transform:scaleY(0)}to{transform:scaleY(1)}}
.bar:hover{opacity:1!important;filter:brightness(1.12)}
svg text{font-size:10.5px;fill:var(--mut)}
.gridline{stroke:var(--grid);stroke-width:1}
.tip{position:fixed;z-index:9;background:var(--tip-bg);color:var(--tip-fg);font-size:12px;line-height:1.45;border-radius:9px;
padding:7px 11px;pointer-events:none;opacity:0;transition:opacity .15s;white-space:nowrap;box-shadow:0 8px 24px -8px rgba(15,23,42,.5)}
.foot{color:var(--mut);font-size:12.5px;text-align:center;margin-top:26px}
"""

HTML = """<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EMS-Benchmark</title><script>(function(){var s=null;try{s=localStorage.getItem('emsbench-theme')}catch(e){}var q=new URLSearchParams(location.search),d=null;if(s==='dark'||s==='light')d=s==='dark';else if(q.get('dark')!==null)d=q.get('dark')==='1';else if(q.get('theme'))d=/dark/i.test(q.get('theme'));if(d===true)document.documentElement.classList.add('dark');else if(d===false)document.documentElement.classList.add('light');})();</script><style>__CSS__</style></head><body><div class="wrap">
<header>
 <div class="brand">__LOGO__EMS-Benchmark<span class="verchip">v__VER__</span></div>
 <span class="headbtns">
 <a class="sitebtn" href="__SITE__" target="_blank" rel="noopener">Alle Benchmarks sehen
  <svg viewBox="0 0 16 16" fill="currentColor"><path d="M3.75 2h3.5a.75.75 0 0 1 0 1.5H5.06l6.97 6.97a.75.75 0 1 1-1.06 1.06L4 4.56v2.19a.75.75 0 0 1-1.5 0v-4.5a.75.75 0 0 1 .75-.75Z"/><path d="M2 12.25A.75.75 0 0 1 2.75 11.5h10.5a.75.75 0 0 1 0 1.5H2.75a.75.75 0 0 1-.75-.75Z"/></svg></a>
 <button class="themebtn" id="tbtn" title="Hell/Dunkel" onclick="window.__themeToggle&&__themeToggle()"></button></span>
</header>
<div class="sub">__SUB__</div>
<div class="warnbar" id="entwarn"></div>
<div class="seg" style="margin:10px 0 14px">
 <button id="tab-main" class="on" onclick="showTab('main')">Übersicht</button>
 <button id="tab-doc" onclick="showTab('doc')">Doku</button>
</div>
<div id="v-main">
<div class="card">
 <div class="controls">
  <h3 style="margin:0">Tagesverlauf</h3>
  <select class="dsel" id="dsel"></select>
  <span class="dseg"><button id="mreal" class="on">Real</button><button id="mopt">Optimum</button></span>
  <span class="note" id="dnote"></span>
  <span class="dhead" id="dhead"></span>
  <span class="dpills"><span class="dsave" id="dsave"></span><span class="dsave didx" id="didx"></span></span>
 </div>
 <div class="dwrap"><canvas id="dayc"></canvas></div>
 <div class="dgrid" id="dgrid"></div>
</div>

<div class="card">
 <div class="controls">
  <span class="seg">
   <button data-p="tag">Tag</button><button data-p="woche" class="on">Woche</button><button data-p="monat">Monat</button><button data-p="jahr">Jahr</button>
  </span>
  <input type="date" id="anchor">
  <span class="note" id="range"></span>
 </div>
 <div class="kpis" id="kpis"></div>
 <div class="legend"><span><i style="background:var(--orange)"></i>Real</span><span><i style="background:var(--green)"></i>Optimum (theoretisch)</span></div>
 <div id="chart"></div>
</div>

<div class="card">
 <h3>Gewertete Tage im Zeitraum</h3>
 <div class="tscroll"><table><tr><th>Datum</th><th>Real</th><th>Optimum</th><th>Sparpotential</th><th>Index</th><th>Speicher-kWh</th><th>Abdeckung</th></tr>
 <tbody id="tb"></tbody></table></div>
</div>
</div>
<div id="v-doc" style="display:none">
<div class="card"><h3>Wie der Index zustande kommt</h3>
<p style="margin:6px 0">Jede Nacht wird der Vortag als <b>Experiment wiederholt</b>: Die gemessene Umgebung
(PV, Last, Preise, Wärmepump-/Ladeenergie) wird aufgezeichnet und ein Rechenverfahren (MILP) plant
kostenoptimal, <i>unter denselben Geräte-Grenzen</i> wie dein EMS und mit dem real gemessenen
Speicher-Ladezustand am Tagesanfang und -ende.</p>
<p style="margin:6px 0"><b>Index = Optimum-Kosten ÷ Real-Kosten.</b> Nahe 100 % = dein EMS hat fast
optimal geschaltet. Der Verschleiß κ (0,05 €/kWh Batteriedurchfluss) verhindert, dass das Optimum durch
sinnloses Zyklieren schummelt.</p>
<p style="margin:6px 0">Ampel: <b style="color:var(--green)">≥ 85 %</b> sehr gut ·
<b style="color:var(--orange)">60–85 %</b> Potential erkennbar ·
<b style="color:#c92a2a">&lt; 60 %</b> deutlich Potential. Gewinn-Tage (PV-Überschuss, negative Kosten)
sind legitim und zählen mit.</p></div>
<div class="card"><h3>Sensor-Zuordnung — Kurzleitfaden</h3>
<ul style="margin:6px 0;padding-left:20px;line-height:1.7">
<li><b>Netz gesamt:</b> Bezug positiv, Einspeisung negativ. Falsches Vorzeichen = schlechtester denkbarer Tag.</li>
<li><b>PV Leistung:</b> Erzeugung am Wechselrichter, nicht Einspeisung.</li>
<li><b>WP Leistung:</b> Stromsensor der Wärmepumpe; grobe Sensoren (z. B. Luxtronik) sind okay —
die Bilanzprüfung verzeiht ~8 % Rest.</li>
<li><b>Ladezustand (SOC):</b> Pflicht. Ohne SOC-Sensor wird der Tag verworfen.</li>
<li><b>Preis:</b> Bezugspreis je kWh (dynamisch oder fest — beides funktioniert).</li>
<li><b>Geräte-Grenzen:</b> echte Mindest-/Höchstleistungen eintragen (z. B. WP 0,5–2 kW, Wallbox 1–11 kW).
Zu hoch eingestellte Mindestleistung ist die häufigste Ursache für verworfene Tage.</li>
</ul></div>
<div class="card"><h3>Warum Tage verworfen werden</h3>
<ul style="margin:6px 0;padding-left:20px;line-height:1.7">
<li><b>Sensorabdeckung &lt; 90 %</b> — Lücken in der Historie; Tag nicht vergleichbar.</li>
<li><b>Ladezustand fehlt</b> — SOC-Sensor zugeordnet aber ohne Daten.</li>
<li><b>Index &gt; 100 %</b> — die reale Bahn liegt außerhalb deiner eingestellten Geräte-Grenzen;
fast immer Konfigurationsfehler (Mindestleistung, Batteriegrenzen, Sensorzuordnung). Solche Tage
erreichen das Community-Leaderboard nie.</li>
</ul></div>
<div class="card"><h3>Datenschutz</h3>
<p style="margin:6px 0">Mit „Daten teilen“ verlässt pro gewertetem Tag genau ein Aggregat das Haus:
zufälliger Haushalts-Hash, Datum, Index und Herstellerangaben. <b>Keine Kosten, Preise, Zeitreihen
oder Sensorwerte.</b> Ohne Opt-in bleibt alles lokal. Löschung formlos per E-Mail mit dem
Haushalts-Identifier aus diesem Dashboard.</p>
<p style="margin:6px 0">Details: <a href="__SITE__" target="_blank" rel="noopener">www.ems-benchmark.de</a>
(Tabs Datenschutz/Impressum) · <a href="https://github.com/Jonathan-Sami/ems-benchmark"
target="_blank" rel="noopener">GitHub</a></p></div>
</div>
</div>
<div class="tip" id="tip"></div>
<script src="chart.js"></script>
<script>
const MOON='<svg viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>';
const SUN='<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4.4"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M4.9 4.9 6.7 6.7M17.3 17.3l1.8 1.8M19.1 4.9l-1.8 1.8M6.7 17.3l-1.8 1.8"/></svg>';
(function(){const p=new URLSearchParams(location.search);let saved=null;
 try{saved=localStorage.getItem('emsbench-theme')}catch(e){}
 let d=null;
 if(saved==='dark'||saved==='light')d=saved==='dark';
 else if(p.get('dark')!==null)d=p.get('dark')==='1';
 else if(p.get('theme'))d=/dark/i.test(p.get('theme'));
 const mq=matchMedia('(prefers-color-scheme: dark)');
 function isDark(){return d===null?mq.matches:d}
 function paint(){const dk=isDark();
  document.documentElement.classList.toggle('dark',dk);
  document.documentElement.classList.toggle('light',d===false);
  const b=document.getElementById('tbtn');if(b){b.innerHTML=isDark()?SUN:MOON;
   b.title=d===null?'Hell/Dunkel ( folgt dem System — klicken zum Festlegen )':(isDark()?'Zu Hell wechseln':'Zu Dunkel wechseln')}}
 window.__themeToggle=function(){try{localStorage.setItem('emsbench-theme',isDark()?'light':'dark')}catch(e){}
  d=isDark()?false:true;paint()};
 mq.addEventListener('change',()=>{if(d===null)paint()});
 addEventListener('DOMContentLoaded',paint);paint()})();
const DAYS=__DATA__;
function esc(s){return String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;')}
function qclass(q){return q==null?'':(q>=0.85?'good':(q>=0.6?'mid':'bad'))}
function showTab(t){document.getElementById('v-main').style.display=t==='main'?'':'none';
document.getElementById('v-doc').style.display=t==='doc'?'':'none';
document.getElementById('tab-main').classList.toggle('on',t==='main');
document.getElementById('tab-doc').classList.toggle('on',t==='doc');
if(t==='main'){try{render()}catch(e){}}}
function money(v){return v==null?'–':v.toFixed(2).replace('.',',')+' €'}
function pct(v){return v==null?'–':(100*v).toFixed(1).replace('.',',')+' %'}
let period='woche';
const dates=DAYS.map(d=>d.d).sort();
const anchorEl=document.getElementById('anchor');
if(dates.length){anchorEl.value=dates[dates.length-1];anchorEl.min=dates[0];anchorEl.max=dates[dates.length-1];}
function isoAdd(iso,n){const d=new Date(iso+'T12:00:00');d.setDate(d.getDate()+n);return d.toISOString().slice(0,10)}
function win(){const a=anchorEl.value||dates[dates.length-1];
 if(period==='tag')return DAYS.filter(d=>d.d===a);
 if(period==='woche'){const d0=new Date(a+'T12:00:00');const dow=(d0.getDay()+6)%7;
  const mo=isoAdd(a,-dow),so=isoAdd(mo,6);
  return DAYS.filter(d=>d.d>=mo&&d.d<=so)}
 if(period==='monat')return DAYS.filter(d=>d.d.slice(0,7)===a.slice(0,7));
 return DAYS.filter(d=>d.d.slice(0,4)===a.slice(0,4))}
function kwnum(iso){const d=new Date(iso+'T12:00:00');const t=new Date(d.getFullYear(),0,1);
 return Math.ceil(((d-t)/864e5+t.getDay()+1)/7)}
function kpi(v,l,c,hl){return `<div class="rc kpi"${hl?` data-hl="${hl}"`:''}><span class="t">${l}</span><b class="${c||''}">${v}</b></div>`}
// KPI-Zahlen animiert hochzaehlen lassen
function countUp(){document.querySelectorAll('.kpi b').forEach(el=>{
 const m=el.textContent.match(/^([\\d.,]+)(.*)$/);if(!m)return;
 const target=parseFloat(m[1].replace(',','.'));if(isNaN(target))return;
 const suf=m[2],dec=(m[1].split(',')[1]||'').length,t0=performance.now(),D=650;
 (function step(t){const p=Math.min((t-t0)/D,1),e=1-Math.pow(1-p,3),val=(target*e).toFixed(dec).replace('.',',');
  el.textContent=val+suf;if(p<1)requestAnimationFrame(step)})(t0)})}
function render(){
 const w=win();const qd=w.filter(d=>d.q!=null);
 const sk=w.filter(d=>d.q==null&&d.o==null);
 let rl='';
 if(w.length){rl=`${w[0].d} bis ${w[w.length-1].d} · ${qd.length} gewertete Tage`;
  if(sk.length){const cfg=sk.filter(d=>d.reason==='config').length,cov=sk.length-cfg;const parts=[];if(cov)parts.push(cov+'× Sensorabdeckung unter 90 %');if(cfg)parts.push(cfg+'× Konfigurationsproblem (Index > 100 %)');rl+=` · <span class="bad">⚠ ${sk.length} Tag(e) verworfen: ${parts.join(' · ')}, nicht gewertet und nicht übertragen</span>`;}
  if(period==='woche')rl=`KW ${kwnum(anchorEl.value)} · `+rl;
  else if(period==='monat')rl=anchorEl.value.slice(0,7)+' · '+rl;
  else if(period==='jahr')rl=anchorEl.value.slice(0,4)+' · '+rl;}
 document.getElementById('range').innerHTML=rl;
 let k='';
 if(period==='tag'){const d=w[0];
  k=kpi(pct(d?d.q:null),'Index',d?qclass(d.q):'')+kpi(money(d?d.r:null),'Real','',
   'r')+kpi(money(d?d.o:null),'Optimum','','o')+kpi(money(d?(d.r-d.o):null),'Sparpotential');
 }else{
  const avg=qd.length?qd.reduce((s,d)=>s+d.q,0)/qd.length:null;
  const sr=w.reduce((s,d)=>s+(d.r||0),0),so=w.reduce((s,d)=>s+(d.o||0),0);
  k=kpi(pct(avg),`Ø Index (${qd.length} Tage)`,qclass(avg))+kpi(money(sr),'Real Σ','',
   'r')+kpi(money(so),'Optimum Σ','','o')+kpi(money(sr-so),'Sparpotential Σ');
 }
 document.getElementById('kpis').innerHTML=k;countUp();
 chart(w);
 document.getElementById('tb').innerHTML=w.slice().reverse().map(d=>
  (d.q==null&&d.o==null)
  ?`<tr><td>${d.d}</td><td colspan="6" class="bad" style="text-align:left">verworfen — ${d.rtext||(d.reason==='config'?'Konfigurationsproblem: Index > 100 %, Geräte-Konfiguration prüfen (Mindest-/Höchstleistung WP/Wallbox, Batterie, Sensoren)':'Sensorabdeckung unter 90 %')} (nicht gewertet, nicht übertragen)</td></tr>`
  :`<tr><td>${d.d}</td><td>${money(d.r)}</td><td>${money(d.o)}</td><td>${money((d.r!=null&&d.o!=null)?d.r-d.o:null)}</td><td><span class="idx ${qclass(d.q)}">${pct(d.q)}</span></td><td>${d.th==null?'–':d.th.toFixed(2).replace('.',',')}</td><td>${typeof d.cov==='number'?(100*d.cov).toFixed(0).replace('.',',')+' %':(d.cov??'')}</td></tr>`).join('')
  ||'<tr><td colspan="7">Keine gewerteten Tage im Zeitraum.</td></tr>';
}
const tip=document.getElementById('tip');
function showTip(ev,html){tip.innerHTML=html;tip.style.opacity=1;
 const r=tip.getBoundingClientRect();
 tip.style.left=Math.min(ev.clientX+14,innerWidth-r.width-8)+'px';
 tip.style.top=Math.max(ev.clientY-r.height-10,8)+'px'}
function hideTip(){tip.style.opacity=0}
function chart(rows){
 let bars=rows;let monthly=false;
 if(rows.length>31){monthly=true;const m={};
  rows.forEach(d=>{const k=d.d.slice(0,7);(m[k]=m[k]||{d:k,r:0,o:0,n:0,q:0,nq:0});m[k].r+=d.r||0;m[k].o+=d.o||0;m[k].n++;if(d.q!=null){m[k].q+=d.q;m[k].nq++}});
  bars=Object.values(m).map(b=>({...b,q:b.nq?b.q/b.nq:null}))}
 if(!bars.length){document.getElementById('chart').innerHTML='<p class="note">Noch keine Daten — erster Lauf automatisch um 00:05 oder mit „Gestern bewerten“.</p>';return}
 const maxc=Math.max(...bars.map(b=>Math.max(b.r||0,b.o||0)),1);
 const n=bars.length;const bw=Math.min(Math.max(Math.floor(700/(2*n+8)),14),30);
 const gap=6,W=n*(2*bw+gap)+46,H=190,PB=26;let s='';
 for(let g=1;g<=3;g++){const y=PB+(H-PB-24)*g/4;s+=`<line class="gridline" x1="36" x2="${W-6}" y1="${y}" y2="${y}"/>`}
 s+=`<text x="30" y="${PB+6}" text-anchor="end">${maxc.toFixed(1)} €</text>`;
 s+=`<text x="30" y="${H-20}" text-anchor="end">0</text>`;
 bars.forEach((b,i)=>{const x=40+i*(2*bw+gap);
  const hr=Math.max((b.r||0)/maxc,0.004)*(H-PB-26),ho=Math.max((b.o||0)/maxc,0.004)*(H-PB-26);
  const tt=`${b.d}<br>real: <b>${money(b.r)}</b><br>Optimum: <b>${money(b.o)}</b>`+(b.q!=null?`<br>Index: <b>${pct(b.q)}</b>`:'');
  s+=`<rect class="bar" style="animation-delay:${i*40}ms" x="${x}" y="${H-PB-hr}" width="${bw}" height="${hr}" rx="4" fill="var(--orange)" opacity=".88" data-tip="${esc(tt)}" data-d="${b.d}"/>`;
  s+=`<rect class="bar" style="animation-delay:${i*40+20}ms" x="${x+bw}" y="${H-PB-ho}" width="${bw}" height="${ho}" rx="4" fill="var(--green)" opacity=".88" data-tip="${esc(tt)}" data-d="${b.d}"/>`;
  const lab=monthly?b.d.slice(5)+'.'+b.d.slice(2,4):b.d.slice(5);
  s+=`<text x="${x+bw}" y="${H-8}" text-anchor="middle">${lab}</text>`});
 document.getElementById('chart').innerHTML=
  `<div style="overflow-x:auto"><svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px">${s}</svg></div>`+
  (monthly?'<p class="note">Zeiträume über 31 Tage werden pro Kalendermonat summarisiert.</p>':'');
 document.querySelectorAll('.bar').forEach(r=>{
  r.addEventListener('mousemove',e=>showTip(e,r.dataset.tip));
  r.addEventListener('mouseleave',hideTip);
  if(r.dataset.d){
   r.style.cursor='pointer';
   // Kein scrollIntoView: ein Tipp zum Ablesen durfte nie springen (Jonathan, iPad)
   r.addEventListener('click',()=>{
    const s=document.getElementById('dsel');
    if([...s.options].some(o=>o.value===r.dataset.d)){s.value=r.dataset.d;loadDay(r.dataset.d)}
   });
  }
 });
}
// Hover über Real/Optimum-Kachel hebt die passende Säule im Säulendiagramm hervor
{const kp=document.getElementById('kpis');
 const set=(t,on)=>{const c=document.getElementById('chart');if(!c||!t)return;
  c.classList.toggle('hl-r',on&&t.dataset.hl==='r');
  c.classList.toggle('hl-o',on&&t.dataset.hl==='o')};
 kp.addEventListener('mouseover',e=>{const t=e.target.closest('.kpi[data-hl]');if(t)set(t,true)});
 kp.addEventListener('mouseout',e=>{const t=e.target.closest('.kpi[data-hl]');if(t)set(t,false)});}
document.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>{
 document.querySelectorAll('.seg button').forEach(x=>x.classList.remove('on'));
 b.classList.add('on');period=b.dataset.p;render()});
anchorEl.onchange=render;
// ---- Tagesverlauf: Real vs. Optimum ----
let SER=null,DMODE='real',DAYCH=null;
function dfmt(m){const h=Math.floor(m/60),mi=m%60;return (h<10?'0':'')+h+':'+(mi<10?'0':'')+mi}
function p1(v){return v==null?'–':String(v.toFixed(1)).replace('.',',')+' %'}
function kfmt(v){return v.toFixed(2).replace('.',',')+' kWh'}
async function loadDay(d){
 const note=document.getElementById('dnote');
 try{const r=await fetch('api/day-series?date='+encodeURIComponent(d));SER=await r.json()}
 catch(e){SER=null}
 if(SER&&SER.error)SER.error='Für '+d+' liegen keine Zeitreihen vor (Tag wurde vor v0.9.0 bewertet).';
 drawDay()}
let DAYIDX=null,LEGTOT=[];
const HP_ON=__HP_ON__,WB_ON=__WB_ON__;
const cssv=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const DEFS=[
 {k:'price',lab:'Strompreis',v:'--c-price',axis:'yP',fill:1,step:1,sub:'Ø Preis'},
 {k:'soc',lab:'Ladezustand',v:'--c-soc',axis:'y1',fill:1,soft:1,sub:'Endstand'},
 {k:'pv',lab:'PV-Leistung',v:'--c-pv',axis:'y'},
 {k:'base',lab:'Hausverbrauch',v:'--c-base',axis:'y'},
 {k:'hp',lab:'Wärmepumpe',v:'--c-hp',axis:'y'},
 {k:'wb',lab:'Wallbox',v:'--c-wb',axis:'y'},
 {k:'bc',lab:'Speicher laden',v:'--c-bc',axis:'y'},
 {k:'bd',lab:'Speicher entladen',v:'--c-bd',axis:'y'},
 {k:'imp',lab:'Netzbezug',v:'--c-imp',axis:'y'},
 {k:'exp',lab:'Netzeinspeisung',v:'--c-exp',axis:'y'}];
const isNA=k=>(k==='hp'&&!HP_ON)||(k==='wb'&&!WB_ON);
function vfmt(k,v){if(v==null)return'–';const d=k==='price'?3:(k==='soc'?1:2);
 return v.toFixed(d).replace('.',',')+(k==='price'?' €/kWh':(k==='soc'?' %':' kW'))}
const crosshair={id:'crosshair',afterDatasetsDraw(c){if(DAYIDX==null)return;
 const x=c.scales.x.getPixelForValue(DAYIDX),a=c.chartArea,g=c.ctx;
 g.save();g.beginPath();g.moveTo(x,a.top);g.lineTo(x,a.bottom);g.lineWidth=1;g.setLineDash([4,4]);
 g.strokeStyle=cssv('--mut')||'#888';g.stroke();g.restore()}};
function arrOf(k){return k==='price'?SER.price:SER[DMODE][k]}
function defVal(i){const d=DEFS[i];
 if(d.k==='price')return vfmt('price',SER.price.reduce((a,b)=>a+b,0)/SER.price.length);
 if(d.k==='soc'){const a=arrOf('soc');return vfmt('soc',a[a.length-1])}
 return kfmt(LEGTOT[i])}
function valAt(i){return DAYIDX==null?defVal(i):vfmt(DEFS[i].k,arrOf(DEFS[i].k)[DAYIDX])}
let HILITE=null;
function hilite(i){ // Kachel-Hover: Serie hervorheben, Rest zuruecktreten lassen
 if(!DAYCH||(i!=null&&HILITE===i))return;
 HILITE=i;
 DAYCH.data.datasets.forEach((s,k)=>{
  if(i==null){s.borderColor=s._c;s.borderWidth=s._bw;s.backgroundColor=s._bg;s.order=0}
  else if(k===i){s.borderColor=s._c;s.borderWidth=3.4;s.backgroundColor=s._c+(s.fill?'66':'');s.order=-1}
  else{s.borderColor=s._c+'2e';s.borderWidth=1;s.backgroundColor=s._c+'12';s.order=0}});
 DAYCH.update('none')}
function buildGrid(){const el=document.getElementById('dgrid');if(!el||!SER||SER.error)return;
 let h=`<div class="rc time"><b>${DAYIDX==null?'Tagessummen':dfmt(SER.t[DAYIDX])}</b></div>`;
 h+=DEFS.map((d,di)=>{
  if(isNA(d.k))return `<div class="rc na"><span class="t"><i style="background:var(--line)"></i>${d.lab}</span><b>nicht konfiguriert</b></div>`;
  const off=(DAYCH&&!DAYCH.isDatasetVisible(di))?' off':'';
  return `<div class="rc click${off}" data-i="${di}"><span class="t"><i style="background:${cssv(d.v)}"></i>${d.lab}</span><button type="button" class="vb">${valAt(di)}</button></div>`}).join('');
 el.innerHTML=h;
 el.querySelectorAll('.rc[data-i]').forEach(s=>{const di=+s.dataset.i;
  const vb=s.querySelector('.vb');
  s.onmouseenter=()=>hilite(di);
  const toggle=()=>{DAYCH.setDatasetVisibility(di,!DAYCH.isDatasetVisible(di));
   DAYCH.update('none');s.classList.toggle('off')};
  const inVal=(x,y)=>{const r=vb.getBoundingClientRect();
   return x>=r.left&&x<=r.right&&y>=r.top&&y<=r.bottom};
  // Kein click-Ereignis: manche Browser unterdrücken es auf Text (zB. bei 1-2 px
  // Bewegung zwischen Drücken und Loslassen). pointerup mit Koordinaten-Check
  // funktioniert überall — es zählt nur, WO losgelassen wurde.
  let px=-1e4,py=-1e4;
  s.addEventListener('pointerdown',e=>{px=e.clientX;py=e.clientY},{passive:true});
  s.addEventListener('pointerup',e=>{
   if(e.button&&e.button!==0)return;
   if(Math.abs(e.clientX-px)>12||Math.abs(e.clientY-py)>12)return; // Scroll-Wisch ignorieren
   if(inVal(e.clientX,e.clientY))toggle(); else hilite(di);
  });
  // Tastatur-Aktivierung (Enter/Leer) hat kein pointerup — detail 0 erkennt sie
  vb.onclick=(e)=>{if(e.detail===0)toggle()};
 });
 // Hervorhebung bleibt, solange man sich innerhalb des Feldbereichs bewegt (keine Zwischenframes in den Lücken)
 el.onmouseleave=()=>hilite(null);
 updateVals()}
function updateVals(){const el=document.getElementById('dgrid');if(!el||!SER||SER.error)return;
 const tm=el.querySelector('.rc.time b');if(tm)tm.textContent=DAYIDX==null?'Tagessummen':dfmt(SER.t[DAYIDX]);
 el.querySelectorAll('.rc[data-i]').forEach(s=>{const i=+s.dataset.i;
  s.querySelector('.vb').textContent=valAt(i)});
 const M=SER.kpi[DMODE],hd=document.getElementById('dhead');
 if(hd)hd.innerHTML=[['Kosten',money(M.cost)],['Autarkie',p1(M.autarky)],
  ['Eigenverbrauch',p1(M.eigen)]]
  .map(x=>`<span class="dstat"><span>${x[0]}</span>${x[1]}</span>`).join('')}
function drawDay(rebuild){
 const note=document.getElementById('dnote'),save=document.getElementById('dsave'),
  didx=document.getElementById('didx');
 if(!SER||SER.error){if(DAYCH){DAYCH.destroy();DAYCH=null}
  note.textContent=SER&&SER.error?SER.error:'Keine Zeitreihen.';save.textContent='';
  if(didx)didx.textContent='';
 const hd=document.getElementById('dhead');if(hd)hd.innerHTML='';
 const el=document.getElementById('dgrid');if(el)el.innerHTML='';return}
 note.textContent='';
 const dtH=SER.res_sec/3600;
 const kwh=a=>a.reduce((x,y)=>x+y,0)*dtH;
 const ds=DEFS.map(d=>{const col=cssv(d.v)||'#888',arr=arrOf(d.k);return{
  label:d.lab,data:arr,borderColor:col,hidden:isNA(d.k),
  yAxisID:d.axis,fill:!!d.fill,stepped:!!d.step,pointRadius:0,borderWidth:d.step?1.2:1.7,
  borderDash:d.dash?[6,3]:[],backgroundColor:col+(d.soft?'26':(d.fill?'40':'')),tension:.25,
  _c:col,_bw:(d.step?1.2:1.7),_bg:col+(d.soft?'26':(d.fill?'40':''))}});
 LEGTOT=DEFS.map(d=>(d.k==='price'||d.k==='soc')?null:kwh(arrOf(d.k)));
 DAYIDX=null;HILITE=null;
 const R=SER.kpi.real,O=SER.kpi.opt;
 save.textContent='Sparpotential '+((R.cost!=null&&O.cost!=null)?money(Math.max(0,R.cost-O.cost)):'–');
 if(didx)didx.textContent='Index '+((R.cost!=null&&O.cost!=null&&R.cost>0.005)?pct(O.cost/R.cost):'–');
 if(DAYCH&&!rebuild&&DAYCH.data.datasets.length===ds.length){
  DAYCH.data.datasets.forEach((s,i)=>{s.data=ds[i].data});
  DAYCH.update();buildGrid();return}
 const grid=cssv('--grid')||'#e2e8f0',tick=cssv('--mut')||'#64748b';
 if(DAYCH)DAYCH.destroy();
 DAYCH=new Chart(document.getElementById('dayc'),{type:'line',plugins:[crosshair],
  data:{labels:SER.t.map(dfmt),datasets:ds},
  options:{responsive:true,maintainAspectRatio:false,
   animation:{duration:900,easing:'easeOutQuart',
    delay:ctx=>ctx.type==='data'&&ctx.mode==='default'?ctx.datasetIndex*60:0},
   interaction:{mode:'index',intersect:false},
   onHover:(e,els,ch)=>{const i=els.length?els[0].index:null;
    if(i!==DAYIDX){DAYIDX=i;updateVals();ch.draw()}},
   plugins:{legend:{display:false},tooltip:{enabled:false}},
   scales:{x:{ticks:{color:tick,autoSkip:false,maxTicksLimit:13,
      callback:(v,i)=>{const m=SER.t[i];return m%120===0?dfmt(m):''}},
      grid:{color:c=>SER.t[c.index]%120===0?grid:'transparent'}},
    y:{position:'left',title:{display:true,text:'kW',color:tick},grid:{color:grid},ticks:{color:tick}},
    y1:{position:'right',min:0,max:100,title:{display:true,text:'%',color:tick},
        grid:{drawOnChartArea:false},ticks:{color:tick}},
    yP:{display:false,min:0,max:(Math.max(...SER.price)||0.01)*3.2}}}});
 buildGrid()}
function clearHover(){DAYIDX=null;
 if(DAYCH){DAYCH.setActiveElements([]);DAYCH.tooltip.setActiveElements([],{x:0,y:0});DAYCH.update('none')}
 updateVals()}
document.getElementById('dayc').addEventListener('mouseleave',clearHover);
// Touch: Tipp outside the chart ends the hover readout immediately
// (bei Touch feuert kein mouseleave — ohne hilite(null) bliebe die Serien-Hervorhebung stehen)
document.addEventListener('pointerdown',e=>{
 if(!(e.target&&e.target.closest&&e.target.closest('.dwrap'))){clearHover();hilite(null)}},true);
function setMode(m){DMODE=m;document.getElementById('mreal').classList.toggle('on',m==='real');
 document.getElementById('mopt').classList.toggle('on',m==='opt');drawDay()}
document.getElementById('mreal').onclick=()=>setMode('real');
document.getElementById('mopt').onclick=()=>setMode('opt');
const dsel=document.getElementById('dsel');
const ddays=DAYS.filter(d=>d.q!=null).map(d=>d.d).reverse();
dsel.innerHTML=ddays.map(d=>`<option value="${d}">${d}</option>`).join('');
if(ddays.length){dsel.value=ddays[0];loadDay(ddays[0])}
else document.getElementById('dnote').textContent='Noch keine bewerteten Tage.';
dsel.onchange=()=>loadDay(dsel.value);
new MutationObserver(()=>{if(SER&&!SER.error)drawDay(true)})
 .observe(document.documentElement,{attributes:true,attributeFilter:['class']});
fetch('api/entity-check').then(r=>r.json()).then(d=>{
 const bad=(d.items||[]).filter(i=>!i.ok);
 if(bad.length){const el=document.getElementById('entwarn');
  el.style.display='block';
  el.textContent='In HA nicht gefunden: '+bad.map(b=>b.label+' ('+b.entity+')').join(' · ')
   +' — bitte Sensornamen im Konfigurationsreiter prüfen.'}}).catch(()=>{});
render();
</script></body></html>"""


def _esc_json(obj):
    return json.dumps(obj, ensure_ascii=True).replace("</", "<\\/")


def _days(db_path):
    con = sqlite3.connect(db_path)
    rows = con.execute("SELECT date,real_cost,optimum_cost,quotient,"
                       "battery_throughput_kwh,quality_flags FROM days ORDER BY date").fetchall()
    con.close()
    out = []
    for d, r, o, q, th, fl in rows:
        try:
            flj = json.loads(fl or "{}")
            cov = flj.get("coverage", "")
            reason = flj.get("reason", "")
            rtext = flj.get("reason_text", "")
        except Exception:
            cov, reason, rtext = "", "", ""
        out.append({"d": d, "r": r, "o": o, "q": q, "th": th, "cov": cov,
                    "reason": reason, "rtext": rtext})
    return out


_ENT_CACHE = {"t": 0.0, "res": []}


def entity_check():
    """Konfigurierte Sensoren gegen die reale HA-Instanz pruefen.

    Gibt [{label, entity, ok}] zurueck; 60 s gecacht, damit jeder
    Seitenaufruf nicht die ganze HA-States-Liste zieht.
    """
    import time as _time
    now = _time.time()
    if now - _ENT_CACHE["t"] < 60:
        return _ENT_CACHE["res"]
    opts = userconfig.load(_DATA_DIR, _OPTIONS_FILE)

    def s(v):
        return str(v or "").strip()

    h = opts.get("HEMS") or {}
    zh = opts.get("Zähler") or opts.get("Zaehler") or {}
    wr = opts.get("Wechselrichter") or {}
    sp = opts.get("Speicher") or {}
    wp = opts.get("Wärmepumpe") or opts.get("Waermepumpe") or {}
    wb = opts.get("Wallbox") or {}
    tf = opts.get("Tarif") or {}
    want = [
        ("PV-Leistung", s(wr.get("PV Leistung") or h.get("PV Leistung"))),
        ("Netz gesamt", s(zh.get("Netz gesamt (negativ = Einspeisung)")
                          or h.get("Netz gesamt (negativ = Einspeisung)"))),
        ("Netz Bezug", s(zh.get("Netz Bezug (nur bei getrennten Sensoren)"))),
        ("Netz Einspeisung", s(zh.get("Netz Einspeisung (nur bei getrennten Sensoren)"))),
        ("Hausverbrauch", s(zh.get("Hausverbrauch") or h.get("Hausverbrauch"))),
        ("Ladezustand", s(sp.get("Ladezustand in % (Sensor)"))),
        ("Wärmepumpe", s(wp.get("Sensor"))),
        ("Wallbox", s(wb.get("Sensor"))),
        ("Wallbox verbunden", s(wb.get("Auto anwesend (Binärsensor)"))),
        ("Preis Bezug", s(tf.get("Preis Bezug (Sensor)"))),
        ("Preis Einspeisung", s(tf.get("Sensor Einspeisung (nur bei Direktvermarktung)"))),
    ]
    want = [(lab, ent) for lab, ent in want if ent]
    res = []
    try:
        token = os.environ.get("SUPERVISOR_TOKEN", "")
        states = _ha.fetch_states(
            os.environ.get("BENCH_HA_URL", "http://supervisor/core/api"), token)
        res = [{"label": lab, "entity": ent, "ok": ent in states}
               for lab, ent in want]
    except Exception:
        res = []  # HA nicht erreichbar: keine Meldung statt Fehlalarm
    _ENT_CACHE["t"] = now
    _ENT_CACHE["res"] = res
    return res


def render(db_path, version):
    opts = userconfig.load(_DATA_DIR, _OPTIONS_FILE)
    days = _days(db_path)
    # v0.7-Menüformat bevorzugen, flache Altbestände weiterhin verstehen
    hems = opts.get("HEMS") or {}
    sp = opts.get("Speicher") or {}
    dev = (opts.get("Geräte") or opts.get("geraete") or opts.get("devices") or {})
    hems_name = (hems.get("Hersteller") or dev.get("HEMS")
                 or dev.get("hersteller_hems") or dev.get("ems_product") or "–")
    batt_name = (sp.get("Hersteller") or dev.get("Speicher")
                 or dev.get("hersteller_speicher") or dev.get("battery_brand") or "–")
    raw_res = (opts.get("Auflösung") or opts.get("Auflösung_in_Sekunden")
               or opts.get("aufloesung_minuten") or opts.get("resolution_min") or 60)
    RES = {"10 Sekunden": 10, "10 Sekunden (rechenintensiv)": 10,
           "1 Minute": 60, "5 Minuten": 300}
    raw_res = RES.get(str(raw_res), raw_res)
    try:
        raw_res = int(raw_res)
    except Exception:
        raw_res = 60
    res_txt = {10: "10 s", 60: "1 min", 300: "5 min"}.get(raw_res, f"{raw_res} s")
    hhid = ""
    try:
        with open(os.path.join(_DATA_DIR, "household_id")) as f:
            hhid = f.read().strip()
    except Exception:
        hhid = str(opts.get("household_id", ""))
    sub = (f"HEMS: {hems_name} · Speicher: {batt_name} · Auflösung {res_txt}"
           f" · Haushalt {hhid[:8] or '–'}")
    hp_on = bool(((opts.get("Wärmepumpe") or {}).get("Sensor") or "").strip())
    wb_on = bool(((opts.get("Wallbox") or {}).get("Sensor") or "").strip())
    html = (HTML
            .replace("__CSS__", CSS)
            .replace("__LOGO__", LOGO)
            .replace("__SITE__", SITE_URL)
            .replace("__VER__", version)
            .replace("__SUB__", sub)
            .replace("__HP_ON__", "true" if hp_on else "false")
            .replace("__WB_ON__", "true" if wb_on else "false")
            .replace("__DATA__", _esc_json(days)))
    return html.encode("utf-8")


def _run_job(dates):
    with _LOCK:
        _RUN_STATE.update(running=True, log=[], started=dtm.datetime.now().isoformat())
    for d in dates:
        try:
            p = subprocess.run(
                [sys.executable, os.path.join(os.path.dirname(__file__), "daemon.py"), d],
                capture_output=True, text=True, timeout=900)
            out = (p.stdout + p.stderr).strip()
            with _LOCK:
                _RUN_STATE["log"].append(f"[{d}] {out or ('ok' if p.returncode == 0 else 'fehler')}")
        except Exception as e:
            with _LOCK:
                _RUN_STATE["log"].append(f"[{d}] EXCEPTION {e}")
    with _LOCK:
        _RUN_STATE["running"] = False


def start_server(port, db_path, version, tz):
    class H(BaseHTTPRequestHandler):
        def _send(self, code, data, ctype="application/json"):
            if isinstance(data, (dict, list)):
                data = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            p = urllib.parse.urlparse(self.path).path.rstrip("/") or "/"
            if p in ("/", "/index.html"):
                return self._send(200, render(db_path, version), "text/html; charset=utf-8")
            if p == "/chart.js":
                fp = os.path.join(os.path.dirname(__file__), "chart.umd.min.js")
                with open(fp, "rb") as f:
                    return self._send(200, f.read(), "application/javascript")
            if p == "/api/day-series":
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                d = (q.get("date") or [""])[0]
                con = sqlite3.connect(db_path)
                try:
                    row = con.execute(
                        "SELECT payload FROM day_series WHERE date=?", (d,)).fetchone()
                finally:
                    con.close()
                if not row:
                    return self._send(200, {"error": "keine Zeitreihen"})
                return self._send(200, json.loads(row[0]))
            if p == "/api/run-status":
                with _LOCK:
                    return self._send(200, {"running": _RUN_STATE["running"],
                                            "log": _RUN_STATE["log"][-10:]})
            if p == "/api/days":
                return self._send(200, {"days": _days(db_path)})
            if p == "/api/entity-check":
                return self._send(200, {"items": entity_check()})
            if p == "/run":
                if _RUN_STATE["running"]:
                    return self._send(409, {"msg": "Lauf bereits aktiv"})
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                what = (q.get("what") or ["yesterday"])[0]
                today = dtm.datetime.now(tz).date()
                if what == "backfill7":
                    dates = [(today - dtm.timedelta(days=i)).isoformat() for i in range(7, 0, -1)]
                else:
                    dates = [(today - dtm.timedelta(days=1)).isoformat()]
                threading.Thread(target=_run_job, args=(dates,), daemon=True).start()
                return self._send(200, {"msg": f"Starte {len(dates)} Tag(e)…"})
            return self._send(404, {"error": "not found"})

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"[web] Dashboard auf 0.0.0.0:{port}")
    return srv
