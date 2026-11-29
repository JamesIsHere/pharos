"""Temporary explorer: the whole UN World Urbanization Prospects 2025 release, its tables, columns and types, how the
files link, and a city explorer. Quick lane: reads the full download in data/tmp/scaffold/wup2025/ (UN folder layout,
pulled 2026-11-29), stores nothing.
Writes scaffold/tmp-wup-explorer.html (temporary, gitignored).
Run: uv run --with openpyxl python scaffold/tmp_wup_explorer.py   (openpyxl only to read the Excel files; not a pharos dependency)
"""
import json
import re
from pathlib import Path

import duckdb
import openpyxl
from common import MERMAID, esc, now_et, page

PLOTLY = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"
HERE = Path(__file__).parent
ROOT = HERE.parent / "data" / "tmp" / "scaffold" / "wup2025"
CIT, CTY = ROOT / "Cities", ROOT / "Countries and Aggregates"
TICKS = list(range(1975, 2051, 5))

# ---------- the seven long tables ----------
TABLES = {  # short name: (file, key columns, what one row is)
    "city": (CIT / "WUP2025-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz", ["City_Code", "Year"],
             "one city, one year"),
    "size": (CIT / "WUP2025-DB-DEGURBA-Population-by-size-class-of-cities.csv.gz", ["LocID", "Category_order", "Year"],
             "one place, one city-size band, one year"),
    "level1": (CTY / "WUP2025-DB-DEGURBA-Level1-Population-Surface-Data.csv.gz", ["LocID", "Category_order", "Year"],
               "one place, one class (cities, towns, rural, total), one year"),
    "level2": (CTY / "WUP2025-DB-DEGURBA-Level2-Population-Surface-Data.csv.gz", ["LocID", "Category_order", "Year"],
               "one place, one finer class (city, dense town, suburb, village...), one year"),
    "sa_level1": (CTY / "WUP2025-DB-SA-DEGURBA-Level1-Population-Surface-Data.csv.gz",
                  ["GroupID", "LocID", "Category_order", "Year"], "one country group, one class, one year"),
    "sa_level2": (CTY / "WUP2025-DB-SA-DEGURBA-Level2-Population-Surface-Data.csv.gz",
                  ["GroupID", "LocID", "Category_order", "Year"], "one country group, one finer class, one year"),
    "national": (CTY / "WUP2025-DB-National-Definitions-Population-Data.csv.gz", ["LocID", "Category_order", "Year"],
                 "one place, urban or rural by its own national definition, one year"),
}
con = duckdb.connect()
for t, (f, _, _) in TABLES.items():
    con.sql(f"CREATE TABLE {t} AS SELECT * FROM read_csv('{f.as_posix()}', quote='\"', sample_size=-1, header=true)")
# F00: the location list (two sheets) as tables
wb = openpyxl.load_workbook(ROOT / "WUP2025-F00-LOCATIONS.xlsx", read_only=True)
for sheet, name in (("DB", "locations"), ("Aggregation_Lists", "groups")):
    rows = list(wb[sheet].iter_rows(values_only=True))
    hdr = [str(h) for h in rows[0]]
    con.execute(f"CREATE TABLE {name} ({', '.join(f'\"{h}\" VARCHAR' for h in hdr)})")
    con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(hdr))})",
                    [[None if v is None else str(v) for v in r] for r in rows[1:] if any(v is not None for v in r)])
for name in ("locations", "groups"):   # retype the columns whose every value is a whole number
    for (c,) in con.execute(f"SELECT column_name FROM (DESCRIBE {name})").fetchall():
        if con.execute(f"SELECT count(*) FILTER (WHERE \"{c}\" IS NOT NULL AND NOT regexp_matches(\"{c}\", '^-?[0-9]+$')) "
                       f"FROM {name}").fetchone()[0] == 0:
            con.execute(f"ALTER TABLE {name} ALTER \"{c}\" TYPE BIGINT")

# column meanings from the UN's two indicator lists (their names carry a leading space)
meaning = {}
for f in (CIT / "WUP2025_Cities_Indicators.csv", CTY / "WUP2025_Countries_Indicators.csv"):
    for ind, name, unit in con.execute(f"SELECT trim(Indicator), IndicatorName, Unit FROM read_csv('{f.as_posix()}', header=true)").fetchall():
        meaning.setdefault(ind, f"{name} ({unit})")
meaning.update({
    "LocID": "UN location code (M49); joins to the location list", "Location": "place name", "Notes": "footnote number",
    "ISO3_Code": "ISO country code, 3 letters", "ISO2_Code": "ISO country code, 2 letters", "SDMX_Code": "SDMX area code",
    "LocType": "location type code", "LocTypeName": "location type (Country/Area, Subregion, World...)",
    "ParentID": "LocID of the parent place", "Index": "row order in the UN file", "City_Code": "UN city code",
    "City_Name": "city name", "Capital": "1 = national capital", "Year": "year", "TimeMid": "mid-year as Year + 0.5",
    "PWCent_Latitude": "population-weighted centre, latitude", "PWCent_Longitude": "population-weighted centre, longitude",
    "Pop_plausibility": "UN grade of the city's figure: High, Moderate, Low", "Category_order": "class code",
    "Category": "class name", "Cities": "number of cities in the band", "percCities": "share of the place's cities (%)",
    "GroupID": "country-group list code; joins to the group lists", "ListName": "country-group list name",
    "Pop1Jan": "population on 1 January (thousands)", "Perc1Jan": "share on 1 January (%)",
})

# ---------- schemas ----------
schema_html, table_rows = [], []
for t, (f, key, grain) in list(TABLES.items()) + [("locations", (ROOT / "WUP2025-F00-LOCATIONS.xlsx", ["LocID"], "one place")),
                                                   ("groups", (ROOT / "WUP2025-F00-LOCATIONS.xlsx", ["GroupID", "ParentID", "LocID"], "one country's membership in one country group"))]:
    n = con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
    dup = con.execute(f"SELECT count(*) - count(DISTINCT ({', '.join(key)})) FROM {t}").fetchone()[0]
    blank = con.execute(f"SELECT count(*) FROM {t} WHERE {key[-1]} IS NULL").fetchone()[0]
    summ = con.execute(f"SUMMARIZE {t}").fetchall()   # column_name, column_type, min, max, approx_unique, avg, std, q25, q50, q75, count, null_percentage
    cols = "".join(
        f"<tr><td>{esc(r[0])}{' <b>key</b>' if r[0] in key else ''}</td><td>{esc(r[1])}</td>"
        f"<td>{esc(meaning.get(r[0], ''))}</td><td class=num>{r[4]:,}</td><td>{esc(str(r[2])[:28])}</td>"
        f"<td>{esc(str(r[3])[:28])}</td><td class=num>{float(r[11]):.1f}%</td></tr>" for r in summ)
    yrs = con.execute(f"SELECT min(Year), max(Year) FROM {t}").fetchone() if "Year" in [r[0] for r in summ] else ("", "")
    file_label = f.name if f.parent == ROOT else f"{f.parent.name}/{f.name}"
    table_rows.append(f"<tr><td><b>{t}</b></td><td>{esc(grain)}</td><td class=num>{n:,}</td><td class=num>{len(summ)}</td>"
                      f"<td>{esc(' + '.join(key))}</td><td class={'ok' if dup == 0 else 'bad'}>{'unique' if dup == 0 else f'{dup:,} repeats'}</td>"
                      f"<td class=num>{blank or ''}</td><td class=nw>{yrs[0]}-{yrs[1]}</td><td>{esc(file_label)}</td></tr>")
    schema_html.append(f"<details><summary><b>{t}</b>: {n:,} rows, {len(summ)} columns</summary><div class=wrap><table>"
                       "<tr><th>Column</th><th>Type</th><th>Meaning</th><th>Distinct (approx.)</th><th>Min</th><th>Max</th><th>Empty</th></tr>"
                       f"{cols}</table></div></details>")

# ---------- Excel files: what each one is a cut of, checked on one cell ----------
LONG = {k: v for k, v in TABLES.items()}
col_sets = {t: {r[0] for r in con.execute(f"DESCRIBE {t}").fetchall()} for t in TABLES}
xl_rows = []
for f in sorted(ROOT.rglob("*.xlsx")):
    if f.name.startswith(("WUP2025-F00", "WUP2025-M")):
        continue
    w = openpyxl.load_workbook(f, read_only=True)
    sheets = w.sheetnames
    data = w["Data"] if "Data" in sheets else w[sheets[1]]
    cat = None if "Data" in sheets else sheets[1]   # one sheet per class: the sheet name is the Category value
    it = data.iter_rows(values_only=True)
    hdr = [None if h is None else str(h) for h in next(it)]
    ycols = [i for i, h in enumerate(hdr) if h and re.fullmatch(r"\d{4}", h)]
    shape = f"{data.max_row - 1:,} rows x {len(hdr)} columns"
    # the measure is the part of the file name the table's columns recognise
    stem = re.sub(r"^WUP2025-F\d+-", "", f.stem)
    stem = re.sub(r"^(DEGURBA[-_]|Degree-of-Urbanization_|National-Definitions_)", "", stem)
    stem = re.sub(r"^Cities_", "", stem) if not stem.startswith("Cities_by") else stem
    stem = re.sub(r"(_by_City_Size_Class|_by_category)$", "", stem)
    measure = {"Cities_by": "Cities", "BU_AREA_km2": "BU_km2"}.get(stem.split("_City")[0] if stem.startswith("Cities_by") else stem, stem)
    keys = [k for k in ("City_Code", "GroupID", "LocID", "Category_order") if k in hdr]
    verdict, source = "", ""
    if ycols and keys:
        y = "2025" if "2025" in hdr else hdr[ycols[-1]]
        yi = hdr.index(y)
        sample = None
        for r in it:
            if r[yi] is not None and all(r[hdr.index(k)] is not None for k in keys):
                sample = r
                break
        hits = []
        for t, cs in col_sets.items():
            if measure in cs and all(k in cs for k in keys) and (not cat or "Category" in cs):
                where = " AND ".join(f"{k} = ?" for k in keys) + (" AND Category = ?" if cat else "")
                got = con.execute(f"SELECT {measure} FROM {t} WHERE {where} AND Year = ?",
                                  [int(sample[hdr.index(k)]) for k in keys] + ([cat] if cat else []) + [int(y)]).fetchall()
                got = got[0] if len(got) == 1 else None   # exactly one row, or no verdict
                if got and got[0] is not None and abs(float(got[0]) - float(sample[yi])) <= 1e-6 * max(1, abs(float(got[0]))):
                    hits.append(t)
        source = f"{', '.join(hits)}.{measure}" if hits else ""
        verdict = (f'<span class=ok>matches</span> ({", ".join(f"{k} {sample[hdr.index(k)]}" for k in keys)}{f", {cat}" if cat else ""}, {y}: {sample[yi]:,})'
                   if hits else f'<span class=bad>no table matched</span> (measure guessed as {esc(measure)})')
    elif not ycols:
        verdict = "not a year-by-column sheet: " + esc(", ".join(h for h in hdr[:10] if h))
    rel = f.relative_to(ROOT).as_posix()
    xl_rows.append(f"<tr><td>{esc(rel.split('/')[0] if '/' in rel else '')}</td><td>{esc(f.name)}</td><td>{esc(', '.join(sheets))}</td>"
                   f"<td class=nw>{shape}</td><td>{f'{hdr[ycols[0]]}-{hdr[ycols[-1]]} across' if ycols else ''}</td>"
                   f"<td>{esc(source)}</td><td>{verdict}</td></tr>")

# ---------- how the tables link, checked ----------
def orphan(sql):
    return con.execute(sql).fetchone()[0]


links = [
    ("city.LocID", "locations.LocID", orphan("SELECT count(DISTINCT LocID) FROM city WHERE LocID NOT IN (SELECT LocID FROM locations)")),
    ("size.LocID", "locations.LocID", orphan("SELECT count(DISTINCT LocID) FROM size WHERE LocID IS NOT NULL AND LocID NOT IN (SELECT LocID FROM locations)")),
    ("level1.LocID", "locations.LocID", orphan("SELECT count(DISTINCT LocID) FROM level1 WHERE LocID NOT IN (SELECT LocID FROM locations)")),
    ("level2.LocID", "locations.LocID", orphan("SELECT count(DISTINCT LocID) FROM level2 WHERE LocID NOT IN (SELECT LocID FROM locations)")),
    ("national.LocID", "locations.LocID", orphan("SELECT count(DISTINCT LocID) FROM national WHERE LocID IS NOT NULL AND LocID NOT IN (SELECT LocID FROM locations)")),
    ("sa_level1.LocID (a country group)", "groups.ParentID or groups.LocID", orphan("SELECT count(DISTINCT LocID) FROM sa_level1 WHERE LocID NOT IN (SELECT ParentID FROM groups) AND LocID NOT IN (SELECT LocID FROM groups)")),
    ("sa_level2.LocID (a country group)", "groups.ParentID or groups.LocID", orphan("SELECT count(DISTINCT LocID) FROM sa_level2 WHERE LocID NOT IN (SELECT ParentID FROM groups) AND LocID NOT IN (SELECT LocID FROM groups)")),
    ("sa_level1.GroupID", "groups.GroupID", orphan("SELECT count(DISTINCT GroupID) FROM sa_level1 WHERE GroupID NOT IN (SELECT GroupID FROM groups)")),
    ("locations.ParentID", "locations.LocID", orphan("SELECT count(DISTINCT ParentID) FROM locations WHERE ParentID <> 0 AND ParentID NOT IN (SELECT LocID FROM locations)")),
]
# the size table's country rows are a GROUP BY of the city table: count the bands that do not tie, every country and year 1975-2050
untied = con.execute("""WITH b AS (SELECT LocID, Year, CASE WHEN Pop >= 10000 THEN 9 WHEN Pop >= 5000 THEN 8 WHEN Pop >= 2500 THEN 7
    WHEN Pop >= 1000 THEN 6 WHEN Pop >= 500 THEN 5 WHEN Pop >= 250 THEN 4 WHEN Pop >= 100 THEN 3 ELSE 2 END cat,
    count(*) n, sum(Pop) pop FROM city GROUP BY ALL)
    SELECT count(*), count(*) FILTER (WHERE coalesce(b.n, 0) <> s.Cities) FROM size s LEFT JOIN b
    ON b.LocID = s.LocID AND b.Year = s.Year AND b.cat = s.Category_order
    WHERE s.LocTypeName = 'Country/Area' AND s.Year >= 1975""").fetchone()
link_rows = "".join(f"<tr><td>{a}</td><td>{b}</td><td class={'ok' if o == 0 else 'bad'}>{'all found' if o == 0 else f'{o:,} codes not found'}</td></tr>"
                    for a, b, o in links)

ERD = """erDiagram
  locations ||--o{ locations : "ParentID"
  locations ||--o{ city : "LocID"
  locations ||--o{ size : "LocID"
  locations ||--o{ level1 : "LocID"
  locations ||--o{ level2 : "LocID"
  locations ||--o{ national : "LocID"
  groups ||--o{ sa_level1 : "GroupID, ParentID = LocID"
  groups ||--o{ sa_level2 : "GroupID, ParentID = LocID"
  groups }o--|| locations : "LocID (member country)"
  city }o--|| size : "GROUP BY country, band, year"
  locations { BIGINT LocID PK
    VARCHAR Location
    VARCHAR LocTypeName
    BIGINT ParentID FK }
  groups { BIGINT GroupID PK
    VARCHAR ListName
    BIGINT LocID
    BIGINT ParentID }
  city { BIGINT City_Code PK
    BIGINT Year PK
    BIGINT LocID FK
    VARCHAR City_Name
    DOUBLE Pop
    DOUBLE AREA_km2 }
  size { BIGINT LocID PK
    BIGINT Category_order PK
    BIGINT Year PK
    BIGINT Cities
    DOUBLE Pop }
  level1 { BIGINT LocID PK
    BIGINT Category_order PK
    BIGINT Year PK
    DOUBLE Pop }
  level2 { BIGINT LocID PK
    BIGINT Category_order PK
    BIGINT Year PK
    DOUBLE Pop }
  national { BIGINT LocID PK
    BIGINT Category_order PK
    BIGINT Year PK
    DOUBLE Pop }
  sa_level1 { BIGINT GroupID PK
    BIGINT LocID PK
    BIGINT Category_order PK
    BIGINT Year PK }
  sa_level2 { BIGINT GroupID PK
    BIGINT LocID PK
    BIGINT Category_order PK
    BIGINT Year PK }"""

# ---------- explorer data: every city, population and area every 5 years ----------
recs = con.execute(f"""SELECT City_Code, any_value(City_Name), any_value(Location), max(Pop_plausibility) FILTER (WHERE Year = 2025),
    list(Pop ORDER BY Year), list(AREA_km2 ORDER BY Year), list(Year ORDER BY Year)
    FROM city WHERE Year IN ({','.join(map(str, TICKS))}) GROUP BY City_Code""").fetchall()
cities = []
for code, name, loc, grade, pops, areas, years in recs:
    p = dict(zip(years, pops))
    a = dict(zip(years, areas))
    cities.append([code, name, loc, grade or "", [None if p.get(y) is None else round(p[y], 1) for y in TICKS],
                   [None if a.get(y) is None else round(a[y]) for y in TICKS]])
explorer_js = f"""
const T = {json.dumps(TICKS)}, C = {json.dumps(cities, ensure_ascii=False, separators=(',', ':'))};
const byLabel = new Map(C.map(c => [c[1] + ', ' + c[2], c]));
const dl = document.getElementById('citylist');
dl.innerHTML = [...byLabel.keys()].sort().map(k => '<option value="' + k.replace(/"/g, '&quot;') + '">').join('');
const picked = ['Jakarta, Indonesia', 'Tōkyō (Tokyo), Japan', 'New York City, United States of America'];
function draw() {{
  const tr = [];
  picked.forEach(k => {{ const c = byLabel.get(k); if (!c) return;
    tr.push({{x: T, y: c[4].map(v => v == null ? null : v * 1000), name: c[1] + ' (' + c[3] + ')', mode: 'lines+markers'}}); }});
  Plotly.react('ex', tr, {{height: 420, margin: {{l: 70, r: 20, t: 20, b: 40}}, yaxis: {{rangemode: 'tozero', tickformat: ',.2s', title: 'people'}},
    xaxis: {{title: 'every 5 years; right of the dotted line (2025) is projection'}}, shapes: [{{type: 'line', x0: 2025, x1: 2025, y0: 0, y1: 1, yref: 'paper', line: {{dash: 'dot', color: '#999'}}}}],
    legend: {{orientation: 'h', y: -0.2}}}}, {{responsive: true}});
  document.getElementById('chips').innerHTML = picked.map((k, i) => '<span class=chip>' + k + ' <a href="#" onclick="picked.splice(' + i + ',1);draw();return false">x</a></span>').join(' ');
}}
document.getElementById('add').onclick = () => {{ const v = document.getElementById('city').value; if (byLabel.has(v) && !picked.includes(v)) {{ picked.push(v); draw(); }} document.getElementById('city').value = ''; }};
function top() {{
  const y = +document.getElementById('year').value, i = T.indexOf(y), n = +document.getElementById('n').value;
  const rows = C.filter(c => c[4][i] != null).sort((a, b) => b[4][i] - a[4][i]).slice(0, n);
  document.getElementById('top').innerHTML = '<tr><th>Rank</th><th>City</th><th>Country</th><th>People</th><th>Area km2</th><th>Grade 2025</th></tr>' +
    rows.map((c, r) => '<tr><td class=num>' + (r + 1) + '</td><td>' + c[1] + '</td><td>' + c[2] + '</td><td class=num>' + Math.round(c[4][i] * 1000).toLocaleString() +
    '</td><td class=num>' + (c[5][i] ?? '').toLocaleString() + '</td><td>' + c[3] + '</td></tr>').join('');
}}
document.getElementById('year').innerHTML = T.map(y => '<option' + (y == 2025 ? ' selected' : '') + '>' + y + '</option>').join('');
document.getElementById('year').onchange = top; document.getElementById('n').onchange = top;
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => {{
  document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('on', x === b));
  document.querySelectorAll('.tab').forEach(t => t.style.display = t.id === b.dataset.t ? '' : 'none');
  if (b.dataset.t === 'tab-ex') {{ Plotly.purge('ex'); draw(); }} }});
draw(); top();
"""

got = [f for f in ROOT.rglob("*") if f.is_file() and not f.name.endswith(".404.html")]
n_files, mb = len(got), sum(f.stat().st_size for f in got) / 1e6
body = f"""<h1>UN city data explorer (temporary)</h1>
<p class="sub">The whole World Urbanization Prospects 2025 release, {n_files} files, {mb:,.0f} MB, in
data/tmp/scaffold/wup2025/ (pulled 2026-11-29). One link on the UN page is dead: F29, built-up area by city (HTTP 404).
Built {now_et()}.</p>
<style>.tabs {{ display:flex; gap:4px; border-bottom:1px solid var(--line); margin:10px 0 14px; }}
.tabs button {{ border:0; background:none; padding:8px 12px; font:inherit; color:var(--muted); cursor:pointer; border-bottom:3px solid transparent; }}
.tabs button.on {{ color:var(--fg); font-weight:600; border-bottom-color:#2563eb; }}
.chip {{ background:var(--box); border:1px solid var(--line); border-radius:12px; padding:2px 8px; margin-right:4px; }}
input, select {{ font:inherit; padding:3px 6px; }}</style>
<div class="tabs"><button class="on" data-t="tab-map">How it fits together</button><button data-t="tab-schema">Columns and types</button>
<button data-t="tab-xl">Excel files</button><button data-t="tab-ex">Explorer</button></div>

<div class="tab" id="tab-map">
<h2>The tables</h2>
<p class="sub">Seven long tables (one row per key, years down the rows) plus the location list and its group lists. Key test: whether any
key value appears on more than one row.</p>
<div class=wrap><table><tr><th>Table</th><th>One row is</th><th>Rows</th><th>Columns</th><th>Key</th><th>Key test</th><th>Blank rows</th><th>Years</th><th>File</th></tr>
{''.join(table_rows)}</table></div>
<h2>How they link</h2>
<pre class="mermaid">{ERD}</pre>
<p class="sub">Every link below was tested: each code in the left column was looked up in the right one.</p>
<table><tr><th>From</th><th>To</th><th>Test</th></tr>{link_rows}
<tr><td>size (country rows)</td><td>city, grouped by country, size band and year</td><td class={'ok' if untied[1] == 0 else 'bad'}>
{untied[0] - untied[1]:,} of {untied[0]:,} band-years have the same city count</td></tr></table>
<h3>Things to know before using them</h3><ul>
<li>Population is in thousands, except world and region rows of the size table (and its Excel files), which are in persons.</li>
<li>The UN's own gaps: the location list has no row for code 918 (Northern America), the parent of Canada, the US,
Bermuda, Greenland and Saint Pierre and Miquelon; the group lists repeat Åland, Svalbard and Pitcairn; the 122 size bands
that do not tie all fall on 5-year marks, mostly 50k-100k cities in 1975 and 2015, where the size table counts more
cities than the city table lists (cause not found).</li>
<li>Places overlap: a country also sits inside its region, income group and the world, so never add rows across place types.</li>
<li>The city table starts in 1975; every other table starts in 1950. Years after 2025 are projections; no column says so.</li>
<li>level1 and level2 split each place's whole population into classes (city, town, rural); the city table lists the
cities themselves. sa_ tables are the same split for lists of country groups (landlocked, small islands, trade blocs).</li></ul>
</div>

<div class="tab" id="tab-schema" style="display:none">
<h2>Columns and types</h2>
<p class="sub">Types as DuckDB reads each file with every row scanned. Click a table to open it.</p>
{''.join(schema_html)}
</div>

<div class="tab" id="tab-xl" style="display:none">
<h2>Excel files</h2>
<p class="sub">F18 to F20 are ready-made lists (100 largest cities, capitals). Every other Excel file is one column of a
long table, turned so the years run across; files with a sheet per class hold one class per sheet. The last column checks
this on one cell: the same city or place and year looked up in the long tables.</p>
<div class=wrap><table><tr><th>Folder</th><th>File</th><th>Sheets</th><th>Data sheet</th><th>Years</th><th>Cut of</th><th>Check</th></tr>
{''.join(xl_rows)}</table></div>
</div>

<div class="tab" id="tab-ex" style="display:none">
<h2>Explorer</h2>
<p class="sub">Any of the {len(cities):,} cities, every 5 years from 1975 to 2050. Grade is the UN's for 2025.</p>
<p><input id="city" list="citylist" size="40" placeholder="type a city"><datalist id="citylist"></datalist>
<button id="add">Add</button> <span id="chips"></span></p>
<div id="ex"></div>
<h3>Largest cities in <select id="year"></select>, top <select id="n"><option>25</option><option selected>100</option><option>500</option></select></h3>
<div class=wrap><table id="top"></table></div>
</div>"""
head = (f'<script src="{PLOTLY}"></script><script src="{MERMAID}"></script>'
        f'<script>document.addEventListener("DOMContentLoaded", () => {{ mermaid.initialize({{startOnLoad: true}}); {explorer_js} }});</script>')
out = HERE / "tmp-wup-explorer.html"
out.write_text(page("UN city data explorer", "Appendix", body, crumb="UN city data explorer (temporary)", head=head), encoding="utf-8")
print(f"wrote {out}: {len(cities):,} cities, {len(xl_rows)} Excel files, ties {untied[0] - untied[1]:,}/{untied[0]:,}")
