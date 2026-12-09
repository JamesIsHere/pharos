"""Exploration page: phone makers' share of phones in use, US and worldwide, monthly (James, 2026-12-01).

Quick lane: fetches StatCounter's mobile vendor market share CSVs at build time; nothing is stored.
StatCounter counts page views from phones across its network of sites, so this is share of phones in use
(weighted by browsing), not share of phones sold. Tablets are excluded (StatCounter's "Mobile" device).
Not in the nav or rebuild.py. Writes phones.html.
Run: uv run python scaffold/phones.py"""
import csv
import io
import json
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from common import esc, now_et, page

HERE = Path(__file__).parent
PLOTLY = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"
TO = date.today().replace(day=1)
TO = date(TO.year - (TO.month == 1), 12 if TO.month == 1 else TO.month - 1, 1)   # last complete month
REGIONS = {  # page key -> (StatCounter path, region_hidden, region label, makers shown by name)
    "us": ("united-states-of-america", "US", "United States of America", ["Apple", "Samsung", "Google", "Motorola", "LG"]),
    "ww": ("worldwide", "ww", "Worldwide", ["Apple", "Samsung", "Xiaomi", "Oppo", "Vivo", "Huawei", "Google", "Unknown"]),
}
COLORS = {"Apple": "#334155", "Samsung": "#2563eb", "Google": "#16a34a", "Motorola": "#c2410c", "LG": "#a855f7",
          "Xiaomi": "#f97316", "Oppo": "#0d9488", "Vivo": "#db2777", "Huawei": "#dc2626", "Unknown": "#94a3b8", "All others": "#cbd5e1"}


def fetch(key):
    path, hidden, label, _ = REGIONS[key]
    q = dict(device="Mobile", device_hidden="mobile", statType_hidden="vendor", region_hidden=hidden, granularity="monthly",
             statType="Mobile Vendor", region=label, fromInt="200901", toInt=TO.strftime("%Y%m"),
             fromMonthYear="2009-01", toMonthYear=TO.strftime("%Y-%m"), csv="1")
    url = f"https://gs.statcounter.com/vendor-market-share/mobile/{path}/chart.php?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    rows = list(csv.DictReader(io.StringIO(urllib.request.urlopen(req, timeout=60).read().decode("utf-8"))))
    if not rows or "Date" not in rows[0] or "Apple" not in rows[0]:
        raise SystemExit(f"StatCounter {key}: unexpected CSV header {list(rows[0])[:5] if rows else 'empty'}")
    rows = [r for r in rows if sum(float(v) for k, v in r.items() if k != "Date") > 0]   # months before coverage are all zero
    rows.sort(key=lambda r: r["Date"])
    return rows


def series(rows, named):
    out = {m: [float(r[m]) for r in rows] for m in named}
    out["All others"] = [round(sum(float(v) for k, v in r.items() if k != "Date" and k not in named), 2) for r in rows]
    return [r["Date"] for r in rows], out


charts, tables, meta = [], {}, {}
for key in REGIONS:
    rows = fetch(key)
    named = REGIONS[key][3]
    months, s = series(rows, named)
    meta[key] = (months[0], months[-1], len(months))
    charts.append((key, [dict(x=months, y=v, name=m, mode="lines", line=dict(width=1.6, color=COLORS[m])) for m, v in s.items()],
                   dict(yaxis=dict(title="% of phones in use", rangemode="tozero"), hovermode="x unified", margin=dict(t=20),
                        legend=dict(orientation="h", y=-0.12))))
    marks = [months[-1]] + [f"{int(months[-1][:4]) - n}{months[-1][4:]}" for n in (1, 5, 10)]
    marks = [m for m in marks if m in months]
    head = "".join(f"<th>{esc(m)}</th>" for m in marks)
    body = "".join("<tr><td>" + esc(m) + "</td>" + "".join(f"<td class=num>{v[months.index(d)]:.1f}</td>" for d in marks) + "</tr>"
                   for m, v in sorted(s.items(), key=lambda kv: (kv[0] == "All others", -kv[1][-1])))
    tables[key] = f"<table><tr><th>Maker, %</th>{head}</tr>{body}</table>"

div = "<div id={} style='height:{}px'></div>"
body = f"""<h1>Phone makers' share of phones in use</h1>
<p class=sub>StatCounter, mobile vendor market share, monthly, fetched when this page was built ({now_et()}); nothing is stored in Pharos.
This is the share of web page views from phones on StatCounter's network of sites, so it measures phones in use, weighted by how much they browse,
not phones sold. Tablets are not included. "All others" is every other maker StatCounter lists.</p>
<h2>United States</h2>
<p class=sub>{meta['us'][2]} months, {meta['us'][0]} to {meta['us'][1]}.</p>
{tables['us']}
{div.format('us', 480)}
<h2>Worldwide</h2>
<p class=sub>{meta['ww'][2]} months, {meta['ww'][0]} to {meta['ww'][1]}. "Unknown" is page views StatCounter could not tie to a maker.</p>
{tables['ww']}
{div.format('ww', 480)}"""

script = "".join(f"Plotly.newPlot('{cid}', {json.dumps(tr)}, {json.dumps(lay)}, {{responsive:true}});" for cid, tr, lay in charts)
out = HERE / "phones.html"
out.write_text(page("Phone makers", "Appendix", body, crumb="Phone makers", head=f'<script src="{PLOTLY}"></script>')
               .replace("</main></body>", f"</main><script>{script}</script></body>"), encoding="utf-8")
print(f"wrote {out}: US {meta['us']}, worldwide {meta['ww']}")
