"""Spike, quick lane: twelve large cities, the UN model against the official counts, 2010-2025.

Model: UN World Urbanization Prospects 2025, the cities file (one row per city per year; a city is a cluster of
1 km grid squares with at least 1,500 people per km2 and 50,000 people in all). Official: UN Demographic Yearbook
city table (UNdata table 240), the figures national statistical offices send the UN, as city proper or urban
agglomeration in each country's own lines.

Reads two downloads in data/tmp/scaffold/cities/ (not stored, not landed):
  WUP2025-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz  from population.un.org/wup/assets/Download/Cities/
  official.csv  the UNdata export (legacy handler, tableCode:240, sexCode:0) with its footnote table cut off
Writes scaffold/cities_spike.html. Not in the nav or rebuild.py.
Run: uv run python scaffold/cities_spike.py
"""
import json
from pathlib import Path

import duckdb
from common import esc, now_et, page

PLOTLY = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"
HERE = Path(__file__).parent
SRC = HERE.parent / "data" / "tmp" / "scaffold" / "cities"
MODEL = (SRC / "WUP2025-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz").as_posix()
OFFICIAL = (SRC / "official.csv").as_posix()
Y0, Y1 = 2010, 2025

# label, UN City_Code, official country, official city names
CITIES = [
    ("Jakarta", 5590, "Indonesia", ["JAKARTA"]),
    ("Dhaka", 6249, "Bangladesh", ["DHAKA", "Dhaka North City Corporation", "Dhaka South City Corporation"]),
    ("Tokyo", 6030, "Japan", ["TOKYO"]),
    ("Delhi", 8364, "India", ["Delhi Municipal Corporation (DMC)", "New Delhi Municipal Council (NDMC)", "Delhi Cantonment"]),
    ("Cairo", 4435, "Egypt", ["CAIRO"]),
    ("Manila", 2369, "Philippines", ["MANILA"]),
    ("Seoul", 332, "Republic of Korea", ["SEOUL"]),
    ("Karachi", 2578, "Pakistan", ["Karachi"]),
    ("Mexico City", 5439, "Mexico", ["MEXICO, CIUDAD DE"]),
    ("Bangkok", 2286, "Thailand", ["BANGKOK"]),
    ("New York", 8354, "United States of America", ["New York (NY)"]),
    ("Hajipur", 11027, "India", ["Hajipur"]),
]

con = duckdb.connect()
con.sql(f"CREATE TABLE m AS SELECT City_Code, City_Name, Year, Pop * 1000 AS pop, AREA_km2, Pop_plausibility "
        f"FROM read_csv('{MODEL}', quote='\"', sample_size=-1, header=true) WHERE Year BETWEEN {Y0} AND {Y1}")
con.sql(f"""CREATE TABLE o AS SELECT "Country or Area" AS country, City AS city, "City type" AS ctype,
    Year::INT AS year, "Record Type" AS rtype, Reliability AS rel, "Source Year"::INT AS syear, Value::DOUBLE AS v
    FROM read_csv('{OFFICIAL}', header=true, all_varchar=true) WHERE Year::INT BETWEEN {Y0} AND {Y1}""")

charts, rows, panels, gap = [], [], [], []
for i, (label, code, country, names) in enumerate(CITIES):
    mod = con.execute("SELECT Year, pop, AREA_km2, Pop_plausibility, City_Name FROM m WHERE City_Code = ? ORDER BY Year",
                      [code]).fetchall()
    if len(mod) != Y1 - Y0 + 1:
        raise SystemExit(f"{label}: model has {len(mod)} years, expected {Y1 - Y0 + 1}")
    # one official figure per city, type and year: the latest source year, final figures first
    off = con.execute("""SELECT city, ctype, year, v, rtype, rel, syear FROM o
        WHERE country = ? AND city IN (SELECT unnest(?))
        QUALIFY row_number() OVER (PARTITION BY city, ctype, year
                                   ORDER BY (rel LIKE 'Final%') DESC, syear DESC) = 1
        ORDER BY city, ctype, year""", [country, names]).fetchall()
    found = {r[0] for r in off}
    missing = [n for n in names if n not in found]
    if missing:
        raise SystemExit(f"{label}: no official rows for {missing}")
    traces = [dict(x=[r[0] for r in mod], y=[r[1] for r in mod], name="UN model", mode="lines",
                   line=dict(color="#2563eb", width=2.5),
                   hovertemplate="UN model %{x}: %{y:,.0f}<extra></extra>")]
    series = {}
    for city, ctype, year, v, rtype, rel, syear in off:
        series.setdefault((city, ctype), []).append((year, v, rtype, rel, syear))
    marks = ["circle", "diamond", "square", "triangle-up"]
    for j, ((city, ctype), pts) in enumerate(series.items()):
        color = "#c2410c" if ctype == "City proper" else "#15803d"
        traces.append(dict(x=[p[0] for p in pts], y=[p[1] for p in pts], mode="markers+lines",
                           name=f"{city} ({ctype.lower()})", line=dict(color=color, width=1, dash="dot"),
                           marker=dict(color=color, size=9, symbol=marks[j % len(marks)]),
                           text=[f"{p[2]}, {p[3]}, source year {p[4]}" for p in pts],
                           hovertemplate=f"{esc(city)} %{{x}}: %{{y:,.0f}}<br>%{{text}}<extra></extra>"))
    lay = dict(title=dict(text=label, x=0.02, font=dict(size=15)), height=340, margin=dict(l=60, r=10, t=36, b=90),
               xaxis=dict(range=[Y0 - 0.5, Y1 + 0.5], dtick=5), yaxis=dict(rangemode="tozero", tickformat=",.2s"),
               legend=dict(orientation="h", yanchor="top", y=-0.12, font=dict(size=11)), showlegend=True)
    cid = f"c{i}"
    charts.append((cid, traces, lay))
    panels.append(f'<div class="panel"><div id="{cid}"></div></div>')
    # table: model against each official series at its latest official year
    mby = {r[0]: r for r in mod}
    for (city, ctype), pts in series.items():
        year, v = pts[-1][0], pts[-1][1]
        mv = mby[year][1]
        rows.append(f"<tr><td>{esc(label)}</td><td>{esc(city)}</td><td>{esc(ctype)}</td><td class=num>{len(pts)}</td>"
                    f"<td class=num>{year}</td><td class=num>{v:,.0f}</td><td class=num>{mv:,.0f}</td>"
                    f"<td class=num>{mv / v:,.2f}</td><td class=num>{mby[year][2]:,.0f}</td><td>{esc(mby[year][3])}</td></tr>")
    # overview: the largest official series at its latest year, against the model that year
    year, v = max((pts[-1][:2] for pts in series.values()), key=lambda t: t[1])
    gap.append((label, year, v, mby[year][1]))

gap.sort(key=lambda g: g[3] / g[2])
names = [f"{g[0]} ({g[1]})" for g in gap]
charts.insert(0, ("gap", [
    dict(type="scatter", mode="lines", x=sum(([g[2] / 1e6, g[3] / 1e6, None] for g in gap), []), y=sum(([n, n, None] for n in names), []),
         line=dict(color="#cbd5e1", width=6), hoverinfo="skip", showlegend=False),
    dict(type="scatter", mode="markers", x=[g[2] / 1e6 for g in gap], y=names, name="Official (country's own count)",
         marker=dict(color="#c2410c", size=16)),
    dict(type="scatter", mode="markers+text", x=[g[3] / 1e6 for g in gap], y=names, name="UN model",
         marker=dict(color="#2563eb", size=16), text=[f"  {g[3] / g[2]:.1f}x" for g in gap], textposition="middle right",
         textfont=dict(size=15))],
    dict(height=520, margin=dict(l=150, r=60, t=10, b=50), font=dict(size=15), xaxis=dict(title="millions of people", rangemode="tozero"),
         legend=dict(orientation="h", y=-0.12))))
script = "".join(f"Plotly.newPlot('{c}', {json.dumps(t)}, {json.dumps(l)}, {{responsive:true}});" for c, t, l in charts)
body = f"""<div class="head"><div><h1>Large cities: UN model against official counts</h1>
<p class="sub">Twelve large cities, {Y0} to {Y1}. Blue line: the UN model, one figure a year. Dots: the figures each
country's statistics office sent the UN, orange for city proper (inside city limits), green for urban agglomeration
(the wider built-up area, as the country defines it). Spike page, built {now_et()}.</p></div></div>
<style>.grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(420px, 1fr)); gap:14px; }}
.panel {{ border:1px solid var(--line); border-radius:6px; padding:4px; }}</style>
<h2>Overview: the UN counts more people than the country does in 11 of 12 cities</h2>
<p class="sub">Each city's largest official figure at its latest year, against the UN model the same year. The label is the ratio.</p>
<div id="gap"></div>
<h2>Each city, {Y0} to {Y1}</h2>
<div class="grid">{''.join(panels)}</div>
<h2>Model against the latest official figure</h2>
<p class="sub">Ratio = UN model divided by the official figure, in the official figure's year. Above 1, the model
counts more people than the country does. Area and grade are the model's for that year.</p>
<div class="wrap"><table><tr><th>City</th><th>Official name</th><th>Official type</th><th>Official years</th>
<th>Year</th><th>Official</th><th>UN model</th><th>Ratio</th><th>Model area km2</th><th>Model grade</th></tr>
{''.join(rows)}</table></div>
<h2>Sources</h2><ul>
<li>UN model: World Urbanization Prospects 2025, cities file WUP2025-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz
(population.un.org/wup), mid-year population.</li>
<li>Official: UN Demographic Yearbook city table, UNdata table 240, both sexes, downloaded 2026-11-29. Where a city
has more than one figure for a year, the page keeps the final figure from the latest source year.</li></ul>"""
head = f'<script src="{PLOTLY}"></script><script>document.addEventListener("DOMContentLoaded", () => {{{script}}});</script>'
out = HERE / "cities_spike.html"
out.write_text(page("Large cities spike", "Appendix", body, crumb="Large cities spike", head=head), encoding="utf-8")
print(f"wrote {out} ({len(rows)} official series)")
