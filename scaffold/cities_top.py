"""Exploration page: the world's largest cities, 1975 to 2050 (James, 2026-11-29).

Reads the served table wup_cities (UN World Urbanization Prospects 2025, `uv run pharos wup`, D179).
Population is in thousands as the UN sends it; shown here in millions. Years after 2025 are UN projections.
Not in the nav or rebuild.py. Writes cities-top.html.
Run: uv run python scaffold/cities_top.py"""
import json
from pathlib import Path

import duckdb
from common import esc, page
from imf import served

HERE = Path(__file__).parent
PLOTLY = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"
T = served("wup_cities", "wup")
LAST_EST = 2025
STEPS = list(range(1975, 2051, 5))
PROJ = dict(type="rect", xref="x", yref="paper", x0=LAST_EST, x1=2050, y0=0, y1=1, fillcolor="#94a3b8", opacity=0.12, line_width=0)
PROJ_NOTE = dict(x=2037.5, y=1.02, xref="x", yref="paper", text="UN projection", showarrow=False, font=dict(color="#64748b"))
con = duckdb.connect()
con.execute(f"""CREATE TABLE c AS SELECT city_code, city_name, location, year, pop / 1000.0 AS m,
    rank() OVER (PARTITION BY year ORDER BY pop DESC) AS rk FROM {T}""")


def rows(sql):
    return con.execute(sql).fetchall()


def label(name):
    """'Tōkyō (Tokyo)' -> 'Tokyo': the English name in brackets when the UN gives one."""
    return name[name.index("(") + 1:name.rindex(")")] if "(" in name and name.endswith(")") else name


charts = []

# 0. Map: every city of 1 million or more in 2025, sized by population, colored by growth since 1975.
pts = rows(f"""SELECT b.city_name, b.location, b.m, w.pwcent_latitude, w.pwcent_longitude,
    100 * (power(b.m / a.m, 1.0 / ({LAST_EST} - 1975)) - 1) AS g, b.rk
    FROM c b JOIN c a ON a.city_code = b.city_code AND a.year = 1975
    JOIN {T} w ON w.city_code = b.city_code AND w.year = b.year
    WHERE b.year = {LAST_EST} AND b.m >= 1 ORDER BY b.m""")
charts.append(("map", [dict(type="scattergeo", lat=[p[3] for p in pts], lon=[p[4] for p in pts],
    marker=dict(size=[3 + 2.2 * p[2] ** 0.5 * 3 for p in pts], sizemode="diameter", color=[min(p[5], 8) for p in pts], cmin=0, cmax=8,
                colorscale=[[0, "#e0f2fe"], [0.35, "#38bdf8"], [0.7, "#f97316"], [1, "#b91c1c"]], line=dict(width=0.4, color="#ffffff"),
                colorbar=dict(title=dict(text="growth since<br>1975, % a year"), thickness=12, len=0.6)),
    mode="markers+text", text=[label(p[0]) if p[6] <= 10 else "" for p in pts], textposition="top center", textfont=dict(size=12),
    hovertext=[f"{label(p[0])}, {p[1]}: {p[2]:.1f}m, {p[5]:.1f}% a year" for p in pts], hoverinfo="text")],
    dict(geo=dict(projection=dict(type="natural earth"), showcountries=True, countrycolor="#e2e8f0", landcolor="#f8fafc",
                  showocean=True, oceancolor="#ffffff", showframe=False), margin=dict(l=0, r=0, t=0, b=0))))

# 1. Rank of every city that was ever in the top 10 at a five-year step.
ever = [r[0] for r in rows(f"SELECT DISTINCT city_code FROM c WHERE rk <= 10 AND year IN ({','.join(map(str, STEPS))})")]
tr = []
for code in ever:
    pts = rows(f"SELECT year, rk, city_name, m FROM c WHERE city_code = {code} AND year IN ({','.join(map(str, STEPS))}) ORDER BY year")
    nm = label(pts[0][2])
    tr.append(dict(x=[p[0] for p in pts], y=[min(p[1], 16) for p in pts], name=nm, mode="lines+markers", line=dict(width=2),
                   text=[f"{nm}: #{p[1]}, {p[3]:.1f}m" for p in pts], hoverinfo="text"))
charts.append(("bump", tr, dict(yaxis=dict(autorange="reversed", title="rank (16 = below 15)", dtick=1, range=[16.5, 0.5]),
                                 shapes=[PROJ], annotations=[PROJ_NOTE], margin=dict(t=30), legend=dict(font=dict(size=11)))))

# 2. Population of the top 10 of 2025, every year.
top25 = rows(f"SELECT city_code, city_name FROM c WHERE year = {LAST_EST} AND rk <= 10 ORDER BY rk")
tr = []
for code, nm in top25:
    pts = rows(f"SELECT year, m FROM c WHERE city_code = {code} ORDER BY year")
    tr.append(dict(x=[p[0] for p in pts], y=[round(p[1], 2) for p in pts], name=label(nm), mode="lines"))
charts.append(("lines", tr, dict(yaxis=dict(title="millions"), shapes=[PROJ], annotations=[PROJ_NOTE], margin=dict(t=30))))

# 3. Top 10 side by side: 1975, 2025, 2050. Long UN country names shortened so each panel's labels fit its gap.
SHORT = {"United States of America": "US", "Republic of Korea": "South Korea", "Russian Federation": "Russia"}
tr = []
for y in (1975, 2025, 2050):
    pts = rows(f"SELECT city_name, location, m FROM c WHERE year = {y} AND rk <= 10 ORDER BY rk DESC")
    tr.append(dict(type="bar", orientation="h", x=[round(p[2], 1) for p in pts], y=[f"{label(p[0])} ({SHORT.get(p[1], p[1])})" for p in pts],
                   name=str(y), xaxis=f"x{'' if y == 1975 else 2 if y == 2025 else 3}", yaxis=f"y{'' if y == 1975 else 2 if y == 2025 else 3}",
                   text=[f"{p[2]:.1f}" for p in pts], textposition="outside", cliponaxis=False))
# explicit domains leave a gap wide enough for the next panel's city names (a plain grid let them overlap the values)
charts.append(("bars", tr, dict(xaxis=dict(domain=[0, 0.2]), yaxis=dict(anchor="x"), xaxis2=dict(domain=[0.4, 0.6]), yaxis2=dict(anchor="x2"),
                                 xaxis3=dict(domain=[0.8, 1]), yaxis3=dict(anchor="x3"), showlegend=False, margin=dict(l=190, t=40, r=60),
                                 annotations=[dict(text=f"<b>{y}</b>", x=x, y=1.07, xref="paper", yref="paper", showarrow=False)
                                              for y, x in ((1975, 0.1), (2025, 0.5), (2050, 0.9))])))

# 4. How many cities pass 5, 10 and 20 million, by year.
tr = []
for cut in (5, 10, 20):
    pts = rows(f"SELECT year, count(*) FILTER (WHERE m >= {cut}) FROM c GROUP BY year ORDER BY year")
    tr.append(dict(x=[p[0] for p in pts], y=[p[1] for p in pts], name=f"{cut}m or more", mode="lines"))
charts.append(("count", tr, dict(yaxis=dict(title="cities"), shapes=[PROJ], annotations=[PROJ_NOTE], margin=dict(t=30))))

# 5. Biggest gainers in people, 1975 to 2025.
pts = rows(f"""SELECT a.city_name, a.location, b.m - a.m AS gain, a.m, b.m FROM c a JOIN c b USING (city_code)
    WHERE a.year = 1975 AND b.year = {LAST_EST} ORDER BY gain DESC LIMIT 20""")[::-1]
charts.append(("gain", [dict(type="bar", orientation="h", x=[round(p[2], 1) for p in pts], y=[f"{label(p[0])} ({p[1][:22]})" for p in pts],
                             text=[f"{p[3]:.1f} -> {p[4]:.1f}" for p in pts], textposition="outside", cliponaxis=False, marker=dict(color="#0f766e"))],
               dict(xaxis=dict(title="millions added"), margin=dict(l=230, t=20, r=110))))

# 6. Fastest growth rate, 1975 to 2025, among cities of 5 million or more in 2025.
pts = rows(f"""SELECT a.city_name, a.location, power(b.m / a.m, 1.0 / ({LAST_EST} - 1975)) - 1 AS g, a.m, b.m FROM c a JOIN c b USING (city_code)
    WHERE a.year = 1975 AND b.year = {LAST_EST} AND b.m >= 5 ORDER BY g DESC LIMIT 20""")[::-1]
charts.append(("fast", [dict(type="bar", orientation="h", x=[round(p[2] * 100, 2) for p in pts], y=[f"{label(p[0])} ({p[1][:22]})" for p in pts],
                             text=[f"{p[3]:.2f} -> {p[4]:.1f}m" for p in pts], textposition="outside", cliponaxis=False, marker=dict(color="#c2410c"))],
               dict(xaxis=dict(title="% a year"), margin=dict(l=230, t=20, r=130))))

# 7. Shrinking or stalled: biggest 2025 cities that lost people, 2000 to 2025.
pts = rows(f"""SELECT a.city_name, a.location, b.m - a.m AS chg, a.m, b.m FROM c a JOIN c b USING (city_code)
    WHERE a.year = 2000 AND b.year = {LAST_EST} AND b.m < a.m ORDER BY a.m DESC LIMIT 20""")[::-1]
charts.append(("shrink", [dict(type="bar", orientation="h", x=[round(p[2], 2) for p in pts], y=[f"{label(p[0])} ({p[1][:22]})" for p in pts],
                               text=[f"{p[3]:.1f} -> {p[4]:.1f}m" for p in pts], textposition="outside", cliponaxis=False, marker=dict(color="#7c3aed"))],
               dict(xaxis=dict(title="millions, 2000 to 2025"), margin=dict(l=230, t=20, r=130))))

# 8. Where the top 30 are: count by country, five-year steps.
pts = rows(f"SELECT year, location, count(*) FROM c WHERE rk <= 30 AND year IN ({','.join(map(str, STEPS))}) GROUP BY ALL")
countries = [r[0] for r in rows(f"SELECT location FROM c WHERE rk <= 30 AND year IN ({','.join(map(str, STEPS))}) GROUP BY 1 ORDER BY count(*) DESC")]
d = {(y, l): n for y, l, n in pts}
charts.append(("where", [dict(type="bar", x=STEPS, y=[d.get((y, l), 0) for y in STEPS], name=l[:24]) for l in countries],
               dict(barmode="stack", yaxis=dict(title="cities in the top 30"), shapes=[PROJ], annotations=[PROJ_NOTE], margin=dict(t=30),
                    legend=dict(font=dict(size=11)))))

div = "<div id={} style='height:{}px'></div>"
cell = "<div style='flex:1 1 560px;min-width:0'><h3>{}</h3>" + div + "</div>"
n_cities, = rows("SELECT count(DISTINCT city_code) FROM c")[0]
body = f"""<h1>The world's largest cities, 1975 to 2050</h1>
<p class=sub>UN World Urbanization Prospects 2025, served table <code>wup_cities</code>: {n_cities:,} cities, one figure a year.
Years after {LAST_EST} (shaded) are UN projections. A city here is the UN's urban area, wider than the city proper: Tokyo is the whole metro region.</p>
<h3>Every city of 1 million or more in {LAST_EST}: size is population, color is growth since 1975; the top 10 are named</h3>{div.format('map', 560)}
<h2>The top 10</h2>
<h3>Rank every five years, every city that made the top 10 at least once</h3>{div.format('bump', 560)}
<h3>Top 10 of 1975, {LAST_EST} and 2050, millions</h3>{div.format('bars', 420)}
<h3>The top 10 of {LAST_EST}, population every year, millions</h3>{div.format('lines', 440)}
<h2>Growth</h2>
<div class=cols>{cell.format('Most people added, 1975 to ' + str(LAST_EST), 'gain', 560)}{cell.format(f'Fastest growth, 1975 to {LAST_EST}, cities of 5m+ in {LAST_EST}', 'fast', 560)}</div>
<div class=cols>{cell.format(f'Largest cities that lost people, 2000 to {LAST_EST}', 'shrink', 560)}{cell.format('Cities of 5, 10 and 20 million or more', 'count', 560)}</div>
<h2>Where</h2>
<h3>Countries holding the top 30, five-year steps</h3>{div.format('where', 480)}"""

script = "".join(f"Plotly.newPlot('{cid}', {json.dumps(tr)}, {json.dumps(lay)}, {{responsive:true}});" for cid, tr, lay in charts)
out = HERE / "cities-top.html"
out.write_text(page("Largest cities", "Appendix", body, crumb="Largest cities", head=f'<script src="{PLOTLY}"></script>')
               .replace("</main></body>", f"</main><script>{script}</script></body>"), encoding="utf-8")
print(f"wrote {out}: {len(charts)} charts, {len(ever)} cities ever in the top 10")
