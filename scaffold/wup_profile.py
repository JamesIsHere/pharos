"""Profile, quick lane: what the UN World Urbanization Prospects 2025 offers for cities, and the shape of it.

Reads downloads in data/tmp/scaffold/cities/ (not stored, not landed):
  WUP2025-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz      the city table
  WUP2025-DB-DEGURBA-Population-by-size-class-of-cities.csv.gz  cities grouped by size, per country and region
  wup_download_sizes.txt   size|path of every file on population.un.org/wup/downloads (HTTP HEAD, 2026-11-29)
Writes scaffold/wup_profile.html. Not in the nav or rebuild.py.
Run: uv run python scaffold/wup_profile.py
"""
import json
from pathlib import Path

import duckdb
from common import esc, now_et, page

PLOTLY = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"
HERE = Path(__file__).parent
SRC = HERE.parent / "data" / "tmp" / "scaffold" / "cities"
CITY = (SRC / "WUP2025-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz").as_posix()
SIZE = (SRC / "WUP2025-DB-DEGURBA-Population-by-size-class-of-cities.csv.gz").as_posix()
SIZES = SRC / "wup_download_sizes.txt"
LAST_EST = 2025   # years after this are projections (the UN release is 2025; the file carries no flag)

con = duckdb.connect()
con.sql(f"CREATE TABLE c AS SELECT * FROM read_csv('{CITY}', quote='\"', sample_size=-1, header=true)")
con.sql(f"CREATE TABLE s AS SELECT * FROM read_csv('{SIZE}', quote='\"', sample_size=-1, header=true)")
q = lambda sql: con.execute(sql).fetchall()
one = lambda sql: con.execute(sql).fetchone()

n_rows, n_cities, y0, y1, n_cols = one("SELECT count(*), count(DISTINCT City_Code), min(Year), max(Year), "
                                        "(SELECT count(*) FROM (DESCRIBE c)) FROM c")
dupes = one("SELECT count(*) - count(DISTINCT (City_Code, Year)) FROM c")[0]
if dupes:
    raise SystemExit(f"city table has {dupes} repeated city-year rows")
n_countries = one("SELECT count(DISTINCT ISO3_Code) FROM c")[0]
cities25, pop25 = one(f"SELECT count(*), sum(Pop) FROM c WHERE Year = {LAST_EST}")
size25_cities, size25_pop = one(f"SELECT sum(Cities), sum(Pop) FROM s WHERE LocID = 900 AND Year = {LAST_EST}")
s_y0, s_y1, s_locs = one("SELECT min(Year), max(Year), count(DISTINCT LocID) FROM s")

# ---------- inventory ----------
files = []
for line in SIZES.read_text(encoding="utf-8").splitlines():
    size, path = line.split("|", 1)
    files.append((int(size) if size else None, path.rsplit("/", 1)[1], path.split("/")[2]))


def group(name):
    if name.startswith("WUP2025-DB-DEGURBA-Cities"):
        return "1 The city table"
    if "City_Size" in name or name.startswith("WUP2025-DB-DEGURBA-Population-by-size"):
        return "3 Cities grouped by size (one table, plus its Excel views)"
    if name.startswith("WUP2025-F") and ("Cities" in name or "Capital" in name):
        return "2 Excel views of the city table"
    if name.endswith("Indicators.csv") or name.startswith("WUP2025-M") or name.startswith("WUP2025-F00"):
        return "5 Dictionaries and sources"
    return "4 Country and region level (urban, towns, rural)"


inv = {}
for size, name, _ in files:
    g = group(name)
    inv.setdefault(g, []).append((name, size))
inv_rows = []
for g in sorted(inv):
    fs = inv[g]
    mb = sum(s or 0 for _, s in fs) / 1e6
    unknown = sum(1 for _, s in fs if s is None)
    names = "".join(f"<li>{esc(n)} <span class=muted>{'' if s is None else f'{s / 1e6:,.1f} MB'}</span></li>" for n, s in fs)
    inv_rows.append(f"<tr><td class=nw>{esc(g[2:])}</td><td class=num>{len(fs)}</td><td class=num>{mb:,.0f} MB"
                    f"{f' (+{unknown} size not given)' if unknown else ''}</td>"
                    f"<td><details><summary>files</summary><ul>{names}</ul></details></td></tr>")

# ---------- charts ----------
charts = []


def chart(cid, traces, layout):
    base = dict(margin=dict(l=60, r=20, t=30, b=40), height=320, font=dict(size=12))
    base.update(layout)
    charts.append((cid, traces, base))
    return f'<div class="panel"><div id="{cid}"></div></div>'


# map: every city in 2025, sized by population, coloured by the UN's plausibility grade
grade_color = {"High": "#15803d", "Moderate": "#ca8a04", "Low": "#b91c1c"}
map_traces = []
for g, col in grade_color.items():
    r = q(f"SELECT PWCent_Latitude, PWCent_Longitude, Pop, City_Name, Location FROM c "
          f"WHERE Year = {LAST_EST} AND Pop_plausibility = '{g}'")
    map_traces.append(dict(type="scattergeo", name=f"{g} ({len(r):,})", lat=[x[0] for x in r], lon=[x[1] for x in r],
                           text=[f"{x[3]}, {x[4]}: {x[2] * 1000:,.0f}" for x in r], hoverinfo="text",
                           marker=dict(size=[max(2, (x[2] ** 0.5) / 6) for x in r], color=col, opacity=0.55,
                                       line=dict(width=0))))
map_div = chart("map", map_traces, dict(height=520, margin=dict(l=0, r=0, t=10, b=0),
                                         geo=dict(projection=dict(type="natural earth"), showcountries=True,
                                                  countrycolor="#d6d3cc", showland=True, landcolor="#f6f5f1"),
                                         legend=dict(title=dict(text="UN grade"), x=0.01, y=0.05, itemsizing="constant")))

# cities in the file each year
r = q("SELECT Year, count(*) FROM c GROUP BY 1 ORDER BY 1")
count_div = chart("count", [
    dict(x=[x[0] for x in r if x[0] <= LAST_EST], y=[x[1] for x in r if x[0] <= LAST_EST], name="estimate",
         mode="lines", line=dict(color="#2563eb", width=2.5)),
    dict(x=[x[0] for x in r if x[0] >= LAST_EST], y=[x[1] for x in r if x[0] >= LAST_EST], name="projection",
         mode="lines", line=dict(color="#2563eb", width=2.5, dash="dot"))],
    dict(title=dict(text="Cities in the table each year (new ones enter only every 5th year)", x=0.02), yaxis=dict(rangemode="tozero", tickformat=","),
         legend=dict(orientation="h", y=-0.15)))

# size classes, 2025
r = q(f"SELECT Category, Cities, Pop FROM s WHERE LocID = 900 AND Year = {LAST_EST} ORDER BY Category_order")
size_div = chart("size", [
    dict(type="bar", x=[x[0] for x in r], y=[x[1] for x in r], name="cities", marker=dict(color="#2563eb"), offsetgroup=1,
         hovertemplate="%{x}: %{y:,} cities<extra></extra>"),
    dict(type="bar", x=[x[0] for x in r], y=[x[2] / 1e6 for x in r], name="people (millions)", yaxis="y2", offsetgroup=2,
         marker=dict(color="#c2410c"), hovertemplate="%{x}: %{y:,.0f} million people<extra></extra>")],
    dict(title=dict(text=f"Cities and people by city size, {LAST_EST}", x=0.02), barmode="group",
         yaxis=dict(title="cities", tickformat=","), yaxis2=dict(title="people (millions)", overlaying="y", side="right"),
         legend=dict(orientation="h", y=-0.2), margin=dict(l=60, r=60, t=30, b=60)))

# grade by size: how much of each size band is graded Low
r = q(f"""SELECT CASE WHEN Pop >= 10000 THEN '10M+' WHEN Pop >= 1000 THEN '1-10M' WHEN Pop >= 250 THEN '250k-1M'
          WHEN Pop >= 100 THEN '100-250k' ELSE '50-100k' END band, Pop_plausibility, count(*)
          FROM c WHERE Year = {LAST_EST} GROUP BY ALL""")
bands = ["50-100k", "100-250k", "250k-1M", "1-10M", "10M+"]
tot = {b: sum(x[2] for x in r if x[0] == b) for b in bands}
grade_div = chart("grade", [dict(type="bar", name=g, x=bands, marker=dict(color=col),
                                 y=[100 * sum(x[2] for x in r if x[0] == b and x[1] == g) / tot[b] for b in bands],
                                 hovertemplate="%{x}: %{y:.0f}%<extra>" + g + "</extra>")
                            for g, col in grade_color.items()],
                  dict(title=dict(text=f"UN grade by city size, {LAST_EST} (% of cities)", x=0.02), barmode="stack",
                       yaxis=dict(range=[0, 100], ticksuffix="%"), legend=dict(orientation="h", y=-0.15)))

# countries with the most cities
r = q(f"SELECT Location, count(*) n FROM c WHERE Year = {LAST_EST} GROUP BY 1 ORDER BY n DESC LIMIT 15")
ctry_div = chart("ctry", [dict(type="bar", orientation="h", y=[x[0] for x in r][::-1], x=[x[1] for x in r][::-1],
                               marker=dict(color="#2563eb"), hovertemplate="%{y}: %{x:,} cities<extra></extra>")],
                 dict(title=dict(text=f"Countries with the most cities, {LAST_EST}", x=0.02), height=420,
                      margin=dict(l=230, r=20, t=30, b=30), xaxis=dict(tickformat=",")))

# ---------- dictionary and sample rows ----------
cols = q("DESCRIBE c")
meaning = {
    "LocID": "UN country code", "Location": "country", "Notes": "footnote number", "ISO3_Code": "country, 3 letters",
    "ISO2_Code": "country, 2 letters", "City_Code": "UN city code (the key, with Year)", "City_Name": "city name",
    "Capital": "1 = national capital", "Year": "year", "PWCent_Latitude": "population-weighted centre, latitude",
    "PWCent_Longitude": "population-weighted centre, longitude", "Pop_plausibility": "UN grade: High, Moderate, Low",
    "TimeMid": "mid-year as a decimal (Year + 0.5)", "Pop": "people at mid-year, thousands",
    "AREA_km2": "land area at mid-year, km2", "Pop_density": "people per km2",
    "BU_km2": "built-up area, km2", "BU_m2_per_capita": "built-up m2 per person",
}
groups = [("Who and where", ["LocID", "Location", "Notes", "ISO3_Code", "ISO2_Code", "City_Code", "City_Name", "Capital",
                             "Year", "PWCent_Latitude", "PWCent_Longitude", "Pop_plausibility"]),
          ("Mid-year (the figures to use)", ["TimeMid", "Pop", "AREA_km2", "Pop_density", "BU_km2", "BU_m2_per_capita"]),
          ("1 January (same measures, start of year)", [c[0] for c in cols if c[0].endswith("_1Jan")]),
          ("Shares of the country (%)", [c[0] for c in cols if c[0].startswith("perc") and not c[0].endswith(("_1Jan", "_rate"))]),
          ("Yearly growth rates (%)", [c[0] for c in cols if c[0].endswith("_rate")])]
seen = {n for _, ns in groups for n in ns}
missing = [c[0] for c in cols if c[0] not in seen]
if missing:
    raise SystemExit(f"columns not placed in a group: {missing}")
dict_rows = "".join(f"<tr><td class=nw><b>{esc(g)}</b></td><td>{len(ns)}</td><td>{esc(', '.join(ns))}</td></tr>"
                    for g, ns in groups)
show = ["City_Code", "City_Name", "Location", "Year", "Pop", "AREA_km2", "Pop_density", "BU_km2", "Pop_rate", "Pop_plausibility"]
sample = q(f"SELECT {', '.join(show)} FROM c WHERE City_Code IN (5590, 8354, 11027) AND Year IN (2000, 2025, 2050) "
           "ORDER BY City_Code, Year")
fmt = lambda v: f"{v:,.1f}" if isinstance(v, float) else esc(v)
sample_rows = "".join("<tr>" + "".join(f"<td{' class=num' if isinstance(v, (int, float)) else ''}>{fmt(v)}</td>"
                                       for v in row) + "</tr>" for row in sample)

tile = lambda big, small: f'<div class="tile"><div class="big">{big}</div><div class="small">{small}</div></div>'
tiles = "".join([tile(f"{n_cities:,}", "cities, ever"), tile(f"{cities25:,}", f"cities in {LAST_EST}"),
                 tile(f"{n_countries}", "countries with a city"), tile(f"{y0}-{y1}", f"one row a year ({LAST_EST + 1} on projected)"),
                 tile(f"{n_rows:,}", "rows, one per city per year"), tile(f"{n_cols}", "columns"),
                 tile("59 MB", "download (174 MB unzipped)")])

body = f"""<h1>UN city data: what there is</h1>
<p class="sub">World Urbanization Prospects 2025. A city is a cluster of 1 km squares with at least 1,500 people per km2
and 50,000 people in all. Built {now_et()} from files downloaded 2026-11-29.</p>
<style>.grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(440px, 1fr)); gap:14px; }}
.panel {{ border:1px solid var(--line); border-radius:6px; padding:4px; }}
.tiles {{ display:flex; flex-wrap:wrap; gap:10px; margin:10px 0 4px; }}
.tile {{ border:1px solid var(--line); border-radius:6px; padding:8px 14px; min-width:120px; }}
.tile .big {{ font-size:22px; font-weight:700; }} .tile .small {{ color:var(--muted); font-size:13px; }}</style>

<h2>Everything on the download page</h2>
<p class="sub">The Excel files (F01 to F47) are cuts of the .csv.gz table in their group: one measure per file, or a list such as the 100 largest cities. The .csv.gz tables hold everything.</p>
<div class="wrap"><table><tr><th>Group</th><th>Files</th><th>Size</th><th></th></tr>{''.join(inv_rows)}</table></div>

<h2>The city table</h2>
<div class="tiles">{tiles}</div>
<p class="sub">Key: City_Code and Year, no repeats. Population is in thousands. Nothing in the file marks which years are
projections; {LAST_EST + 1} to {y1} are, by the release date.</p>
<div class="panel">{map_div}</div>
<div class="grid">{count_div}{size_div}{grade_div}{ctry_div}</div>

<h2>Columns</h2>
<div class="wrap"><table><tr><th>Group</th><th>Count</th><th>Columns</th></tr>{dict_rows}</table></div>
<h3>Sample rows</h3>
<div class="wrap"><table><tr>{''.join(f'<th>{esc(h)}</th>' for h in show)}</tr>{sample_rows}</table></div>

<h2>Cities grouped by size</h2>
<p class="sub">A second table: for every country and region (and the world), how many cities fall in each of 8 size bands,
and their people, area and built-up area; {s_y0} to {s_y1}, {s_locs} places. It starts 25 years before the city table.
Ties to the city table in {LAST_EST}: {size25_cities:,} cities against {cities25:,}, {size25_pop / 1e6:,.1f} million
people against {pop25 / 1e3:,.1f} million. Population units change by row: country rows are in thousands (as the
city table), world and region rows are in persons; the dictionary says thousands for all. 49 rows are blank headings.</p>"""
head = (f'<script src="{PLOTLY}"></script><script>document.addEventListener("DOMContentLoaded", () => {{'
        + "".join(f"Plotly.newPlot('{c}', {json.dumps(t)}, {json.dumps(l)}, {{responsive:true}});" for c, t, l in charts)
        + "});</script>")
out = HERE / "wup_profile.html"
out.write_text(page("UN city data", "Appendix", body, crumb="UN city data", head=head), encoding="utf-8")
print(f"wrote {out}; {n_rows:,} rows, {n_cities:,} cities; size table {size25_cities:,} cities vs {cities25:,}")
