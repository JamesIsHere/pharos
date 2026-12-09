"""Explorer: pick any served series, overlay them on one chart at a common frequency (James, 2026-12-09).

One self-contained page, meant to be shared by link. Every series is baked in at build time from the served version:
  observations          FRED macro (monthly, quarterly) and yfinance daily closes; newest vintage of each date.
  weo_observations      IMF World Economic Outlook, every country and indicator, newest edition. Years after a series'
                        latest actual (imf.latest_actual) are IMF estimates or forecasts and draw dashed; a series
                        with no latest actual (commodities, country groups) dashes from the edition's year.
  measles_onset_weekly  Johns Hopkins weekly measles cases by rash onset, six states; newest vintage of each week.
In the page: a series aggregates to a coarser frequency (average, sum or last); a series coarser than the chosen
frequency keeps its own points and draws as steps. Chart state lives in the URL hash (#c- plus the hex of the settings), so a link reopens the same chart.
Writes explorer.html. Run: uv run python scaffold/explorer.py"""
import csv
import json
from datetime import date
from pathlib import Path

import duckdb
from common import esc, now_et
from imf import VERSION, edition, fetch, latest_actual, served

HERE = Path(__file__).parent
ROOT = HERE.parent
PLOTLY = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"
EPOCH = date(1970, 1, 1)

FRED_GROUPS = (  # (category, series-id test); first match wins
    ("US rates", lambda s: s in ("FEDFUNDS",) or s.startswith("GS")),
    ("US prices", lambda s: s.startswith(("CPI", "WP"))),
    ("US labor and population", lambda s: s in ("CE16OV", "CLF16OV", "CNP16OV", "POPTHM", "COE")),
    ("US output", lambda s: s in ("GDP", "GDPC1")),
    ("US housing", lambda s: s.startswith(("HOUST", "PERMIT", "COMPU", "UNDCONT", "AUTHNOT", "MSPUS", "PRFI", "PRRES",
                                           "RHVR", "RRVR", "EOCC", "ETOTAL"))),
    ("US manufacturing", lambda s: s.startswith(("AM", "QFR")) or s in ("DGORDER", "NEWORDER")
                                   or (len(s) == 6 and s[0] == "A" and s.endswith("SVS"))),
    ("US other", lambda s: True),  # a newly promoted series lands here until it gets a group above
)


def days(d):
    return (d - EPOCH).days


def fred_category(sid):
    return next(c for c, test in FRED_GROUPS if test(sid))


def build():
    con = duckdb.connect()
    obs = served("observations", "refresh")
    cat = served("series_catalog", "refresh")
    series = []

    rows = con.execute(f"""
        WITH latest AS (
            SELECT series_id, obs_date, arg_max(value, (vintage, loaded_at)) AS value
            FROM {obs} GROUP BY ALL)
        SELECT c.series_id, c.name, c.source, c.units, c.frequency, list(l.obs_date ORDER BY l.obs_date),
               list(l.value ORDER BY l.obs_date)
        FROM {cat} c JOIN latest l USING (series_id)
        WHERE l.value IS NOT NULL
        GROUP BY ALL ORDER BY c.series_id""").fetchall()
    for sid, name, source, units, freq, ds, vs in rows:
        if source == "fred":
            category, src = fred_category(sid.split(":", 1)[1]), f"FRED {sid.split(':', 1)[1]}"
        else:
            category, src = "Stocks (daily close)", "Yahoo Finance"
        series.append({"id": sid, "n": name, "c": category, "f": freq, "u": units, "src": src,
                       "d": [days(d) for d in ds], "v": [round(v, 6) for v in vs]})

    names = {r["code"]: r["name"] for r in csv.DictReader(open(ROOT / "config" / "countries.csv", encoding="utf-8"))}
    ed = edition()
    inds = {r[0]: (r[1], r[2]) for r in con.execute(
        f"SELECT indicator, any_value(series_name), any_value(unit) FROM {served('weo_series', 'imf')} "
        "WHERE vintage = ? GROUP BY 1", [ed]).fetchall()}
    data, meta = fetch(list(inds))
    for ind, by_country in data.items():
        label, unit = inds[ind]
        commodity = list(by_country) == ["G001"] and ind.startswith("P")
        for c, years in by_country.items():
            ys = sorted(y for y, v in years.items() if v is not None)
            if not ys:
                continue
            la = meta[ind].get(c, {}).get("LATEST_ACTUAL_ANNUAL_DATA")
            last = None if la == "Not applicable" else latest_actual(meta, ind, c)  # one series, LP GIN
            where = "World" if c == "G001" else names.get(c, c)
            series.append({
                "id": f"weo:{c}:{ind}", "n": label if commodity else f"{label} | {where}",
                "c": "Commodities (IMF, annual)" if commodity else "World (IMF WEO, annual)",
                "g": None if commodity else label, "f": "A", "u": unit or "", "src": f"IMF WEO {ed:%b %Y} {ind} {c}",
                "d": [days(date(y, 1, 1)) for y in ys], "v": [round(years[y], 6) for y in ys],
                "p": days(date(last + 1 if last else ed.year, 1, 1))})  # no label: the edition year on is estimate

    weekly = served("measles_onset_weekly", "measles")
    for st in ("PA", "SC", "TX", "UT", "WI", "OH"):
        ds, vs = zip(*con.execute(f"""
            SELECT week_start, arg_max({st.lower()}_cases, (vintage, loaded_at)) v FROM {weekly}
            GROUP BY 1 HAVING v IS NOT NULL ORDER BY 1""").fetchall())
        series.append({"id": f"measles:{st}", "n": f"Measles cases by rash onset, {st}", "c": "Health", "f": "W",
                       "u": "Cases", "src": "Johns Hopkins measles_data", "d": [days(d) for d in ds], "v": list(vs)})
    return series


def main():
    series = build()
    blob = json.dumps(series, separators=(",", ":"))
    out = HERE / "explorer.html"
    out.write_text(PAGE.replace("__DATA__", blob).replace("__PLOTLY__", PLOTLY)
                   .replace("__STAMP__", esc(f"Pharos served version {VERSION}, built {now_et()}")), encoding="utf-8")
    print(f"{out}  {len(series)} series  {out.stat().st_size / 1e6:.1f} MB")


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Pharos Explorer</title>
<meta name="claude:search" content="An interactive chart builder over public economic data: US macro series, daily stock closes, IMF World Economic Outlook indicators for every country, commodity prices and weekly measles cases. Pick or drag series onto one chart, align them to a common frequency, switch to index, year-on-year or z-score views, and read pairwise correlations. Like a small FRED-style overlay tool.">
<meta name="viewport" content="width=device-width,initial-scale=1">
<script src="__PLOTLY__"></script>
<style>
*{box-sizing:border-box}
body{margin:0;font:13px/1.4 system-ui,Segoe UI,sans-serif;color:#1f2937;display:flex;height:100vh}
#side{width:340px;border-right:1px solid #e5e7eb;display:flex;flex-direction:column}
#side input{margin:10px;padding:7px 9px;border:1px solid #d1d5db;border-radius:6px;font:inherit}
#tree{overflow:auto;flex:1;padding:0 6px 10px}
details>summary{cursor:pointer;padding:4px 6px;font-weight:600;border-radius:4px}
details details>summary{font-weight:400;color:#374151}
details details{margin-left:10px}
.item{padding:3px 6px 3px 18px;cursor:grab;border-radius:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.item:hover{background:#eff6ff}
.item .fq{color:#6b7280;font-size:11px;margin-left:4px}
#main{flex:1;display:flex;flex-direction:column;min-width:0;overflow-y:auto}
#bar{display:flex;gap:14px;align-items:center;padding:10px 14px;border-bottom:1px solid #e5e7eb;flex-wrap:wrap}
#bar label{color:#6b7280}
#bar select{font:inherit;padding:3px}
#chips{display:flex;gap:6px;flex-wrap:wrap;padding:8px 14px}
.chip{display:flex;align-items:center;gap:6px;border:1px solid #d1d5db;border-radius:14px;padding:2px 4px 2px 10px;max-width:420px}
.chip span.t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.chip button{white-space:nowrap;border:0;background:#f3f4f6;border-radius:10px;cursor:pointer;font:inherit;padding:0 7px}
#chart{flex:1 0 420px;position:relative}
#corr,#chips,#bar{flex:none}
#chart.over{outline:3px dashed #2563eb;outline-offset:-6px}
#empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#9ca3af;font-size:15px;pointer-events:none}
#corr{padding:6px 14px 12px;color:#374151}
#corr table{border-collapse:collapse}
#corr td,#corr th{padding:2px 10px;text-align:right;border-bottom:1px solid #f3f4f6}
#corr th{color:#6b7280;font-weight:400}
#stamp{color:#9ca3af;margin-left:auto}
</style></head><body>
<div id="side"><input id="q" placeholder="Search series, country, ticker"><div id="tree"></div></div>
<div id="main">
 <div id="bar">
  <label>Frequency <select id="freq"><option value="D">Daily</option><option value="W">Weekly</option>
   <option value="M" selected>Monthly</option><option value="Q">Quarterly</option><option value="A">Annual</option></select></label>
  <label>Combine within period <select id="agg"><option value="mean">Average</option><option value="sum">Sum</option>
   <option value="last">Last</option></select></label>
  <label>Show <select id="tf"><option value="level">Level</option><option value="index">Index, common start = 100</option>
   <option value="yoy">Change on a year earlier, %</option><option value="z">Standardized (z-score)</option></select></label>
  <label>From <select id="from"></select></label>
  <button id="clear">Clear</button>
  <span id="stamp">__STAMP__</span>
 </div>
 <div id="chips"></div>
 <div id="chart"><div id="empty">Drag a series here, or click one</div></div>
 <div id="corr"></div>
</div>
<script>
const S = __DATA__;
const BY = Object.fromEntries(S.map(s => [s.id, s]));
const RANK = {D:0, W:1, M:2, Q:3, A:4};
const COLORS = ["#2563eb","#c2410c","#0f766e","#7c3aed","#a16207","#be185d","#4b5563","#0891b2"];
let state = {s: [], r: [], f: "M", a: "mean", t: "level", from: ""};

/* ---------- sidebar ---------- */
const tree = document.getElementById("tree");
function itemEl(s) {
  const d = document.createElement("div");
  d.className = "item"; d.draggable = true; d.title = s.n + "\n" + s.u + " | " + s.src;
  d.innerHTML = `${esc(s.g ? s.n.split(" | ").pop() : s.n)}<span class="fq">${s.f}</span>`;
  d.onclick = () => add(s.id);
  d.ondragstart = e => e.dataTransfer.setData("text/plain", s.id);
  return d;
}
function esc(x) { return String(x).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }
function group(list, key) { const m = new Map(); for (const s of list) { const k = key(s); if (!m.has(k)) m.set(k, []); m.get(k).push(s); } return m; }
function lazyDetails(title, fill) {
  const det = document.createElement("details");
  det.innerHTML = `<summary>${esc(title)}</summary>`;
  det.addEventListener("toggle", () => { if (det.open && !det.dataset.done) { det.dataset.done = 1; fill(det); } });
  return det;
}
function renderTree() {
  tree.innerHTML = "";
  for (const [cat, list] of group(S, s => s.c)) {
    tree.append(lazyDetails(`${cat} (${list.length})`, det => {
      if (list[0].g) {
        for (const [g, sub] of [...group(list, s => s.g)].sort((a, b) => a[0].localeCompare(b[0])))
          det.append(lazyDetails(`${g} (${sub.length})`, d2 => sub.slice().sort((a, b) => a.n.localeCompare(b.n)).forEach(s => d2.append(itemEl(s)))));
      } else list.forEach(s => det.append(itemEl(s)));
    }));
  }
}
document.getElementById("q").oninput = e => {
  const words = e.target.value.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return renderTree();
  const hits = S.filter(s => { const h = (s.n + " " + s.id + " " + s.c).toLowerCase(); return words.every(w => h.includes(w)); });
  tree.innerHTML = `<div style="padding:4px 6px;color:#6b7280">${hits.length} match${hits.length == 1 ? "" : "es"}${hits.length > 300 ? ", first 300 shown" : ""}</div>`;
  hits.slice(0, 300).forEach(s => { const el = itemEl(s); el.innerHTML = `${esc(s.n)}<span class="fq">${s.f}</span>`; tree.append(el); });
};

/* ---------- chart state ---------- */
function add(id) { if (!state.s.includes(id)) { state.s.push(id); save(); draw(); } }
function remove(id) { state.s = state.s.filter(x => x != id); state.r = state.r.filter(x => x != id); save(); draw(); }
function flip(id) { state.r = state.r.includes(id) ? state.r.filter(x => x != id) : [...state.r, id]; save(); draw(); }
function save() {
  const p = new URLSearchParams({s: state.s.join(","), r: state.r.join(","), f: state.f, a: state.a, t: state.t, from: state.from});
  const hex = [...new TextEncoder().encode(p.toString())].map(b => b.toString(16).padStart(2, "0")).join("");
  history.replaceState(null, "", "#c-" + hex);   // the artifact host passes only letters, digits and hyphens in a hash
}
function load() {
  const h = location.hash.match(/^#c-([0-9a-f]*)$/);
  const p = new URLSearchParams(h ? new TextDecoder().decode(new Uint8Array((h[1].match(/../g) || []).map(x => parseInt(x, 16)))) : "");
  state.s = (p.get("s") || "").split(",").filter(id => BY[id]);
  state.r = (p.get("r") || "").split(",").filter(id => BY[id]);
  for (const k of ["f", "a", "t", "from"]) if (p.get(k) != null) state[k] = p.get(k);
  for (const k of ["freq:f", "agg:a", "tf:t", "from:from"]) { const [el, key] = k.split(":"); document.getElementById(el).value = state[key]; }
}
for (const k of ["freq:f", "agg:a", "tf:t", "from:from"]) {
  const [el, key] = k.split(":");
  document.getElementById(el).onchange = e => { state[key] = e.target.value; save(); draw(); };
}
document.getElementById("clear").onclick = () => { state.s = []; state.r = []; save(); draw(); };
const fromSel = document.getElementById("from");
fromSel.innerHTML = `<option value="">All</option>` + Array.from({length: 2027 - 1950}, (_, i) => 2026 - i).map(y => `<option>${y}</option>`).join("");
const chartEl = document.getElementById("chart");
chartEl.ondragover = e => { e.preventDefault(); chartEl.classList.add("over"); };
chartEl.ondragleave = () => chartEl.classList.remove("over");
chartEl.ondrop = e => { e.preventDefault(); chartEl.classList.remove("over"); add(e.dataTransfer.getData("text/plain")); };

/* ---------- time math: every period is keyed by its first day (days since 1970-01-01, UTC) ---------- */
const DAY = 864e5;
function periodStart(d, f) {
  const t = new Date(d * DAY), y = t.getUTCFullYear(), m = t.getUTCMonth();
  if (f == "D") return d;
  if (f == "W") return d - ((t.getUTCDay() + 6) % 7);              // Monday
  if (f == "M") return Date.UTC(y, m, 1) / DAY;
  if (f == "Q") return Date.UTC(y, m - m % 3, 1) / DAY;
  return Date.UTC(y, 0, 1) / DAY;
}
function resample(s, f, agg) {
  if (RANK[s.f] >= RANK[f]) return {d: s.d, v: s.v, f: s.f};       // native is as coarse or coarser: keep its points
  const keys = [], vals = [], acc = new Map();
  s.d.forEach((d, i) => { const k = periodStart(d, f); if (!acc.has(k)) { acc.set(k, []); keys.push(k); } acc.get(k).push(s.v[i]); });
  for (const k of keys) {
    const a = acc.get(k);
    vals.push(agg == "sum" ? a.reduce((x, y) => x + y, 0) : agg == "last" ? a[a.length - 1] : a.reduce((x, y) => x + y, 0) / a.length);
  }
  return {d: keys, v: vals, f};
}
function yearAgo(d) { const t = new Date(d * DAY); return Date.UTC(t.getUTCFullYear() - 1, t.getUTCMonth(), t.getUTCDate()) / DAY; }
function lastAtOrBefore(arr, x) { let lo = 0, hi = arr.length - 1, r = -1; while (lo <= hi) { const m = (lo + hi) >> 1; if (arr[m] <= x) { r = m; lo = m + 1; } else hi = m - 1; } return r; }
function transform(list, how) {
  if (how == "yoy") return list.map(r => {
    const d = [], v = [], tol = r.f == "D" ? 5 : r.f == "W" ? 4 : 0;
    r.d.forEach((x, i) => { const j = lastAtOrBefore(r.d, yearAgo(x)); if (j >= 0 && yearAgo(x) - r.d[j] <= tol && r.v[j]) { d.push(x); v.push((r.v[i] / r.v[j] - 1) * 100); } });
    return {...r, d, v};
  });
  if (how == "index") {
    const start = Math.max(...list.map(r => r.d[0]));
    return list.map(r => { const j = Math.max(0, lastAtOrBefore(r.d, start)); const b = r.v[j]; return {...r, v: r.v.map(x => b ? x / b * 100 : null)}; });
  }
  if (how == "z") return list.map(r => {
    const n = r.v.length, m = r.v.reduce((a, b) => a + b, 0) / n, sd = Math.sqrt(r.v.reduce((a, b) => a + (b - m) ** 2, 0) / (n - 1));
    return {...r, v: r.v.map(x => (x - m) / sd)};
  });
  return list;
}
function iso(d) { return new Date(d * DAY).toISOString().slice(0, 10); }

/* ---------- draw ---------- */
function draw() {
  const chips = document.getElementById("chips");
  chips.innerHTML = "";
  state.s.forEach((id, i) => {
    const s = BY[id], c = document.createElement("div");
    c.className = "chip"; c.style.borderColor = COLORS[i % COLORS.length]; c.title = s.n + "\n" + s.u + " | " + s.src;
    c.innerHTML = `<span class="t" style="color:${COLORS[i % COLORS.length]}">${esc(s.n)}</span>`;
    const ax = document.createElement("button"); ax.textContent = state.r.includes(id) ? "right axis" : "left axis"; ax.onclick = () => flip(id);
    const x = document.createElement("button"); x.textContent = "x"; x.onclick = () => remove(id);
    c.append(ax, x); chips.append(c);
  });
  document.getElementById("empty").style.display = state.s.length ? "none" : "flex";
  const from = state.from ? Date.UTC(+state.from, 0, 1) / DAY : -Infinity;
  let rows = state.s.map(id => ({id, s: BY[id], ...resample(BY[id], state.f, state.a)}));
  rows = transform(rows, state.t).map(r => {
    const keep = r.d.map((d, i) => d >= from && r.v[i] != null && isFinite(r.v[i]));
    return {...r, d: r.d.filter((_, i) => keep[i]), v: r.v.filter((_, i) => keep[i])};
  });
  if (state.t == "index") rows = transform(rows.map(r => ({...r})), "index");   // re-base at the visible common start
  const traces = [];
  rows.forEach((r, i) => {
    const color = COLORS[i % COLORS.length], yaxis = state.r.includes(r.id) ? "y2" : "y";
    const shape = RANK[r.f] > RANK[state.f] ? "hv" : "linear";
    const cut = r.s.p != null ? r.d.findIndex(d => d >= r.s.p) : -1;
    const seg = (a, b, dash, suffix) => traces.push({x: r.d.slice(a, b).map(iso), y: r.v.slice(a, b), name: r.s.n + suffix, yaxis,
      mode: "lines", line: {color, width: 1.8, dash, shape}, legendgroup: r.id, showlegend: !suffix,
      hovertemplate: "%{x}<br>%{y:,.4~g}<extra>" + esc(r.s.n.slice(0, 50)) + suffix + "</extra>"});
    if (cut > 0 && shape == "hv") { seg(0, cut + 1, "solid", ""); seg(cut, r.d.length, "dash", " (IMF estimate/forecast)"); }   // a step holds its value through its own period
    else if (cut > 0) { seg(0, cut, "solid", ""); seg(cut - 1, r.d.length, "dash", " (IMF estimate/forecast)"); }
    else seg(0, r.d.length, "solid", "");
  });
  const units = side => [...new Set(state.s.filter(id => state.r.includes(id) == side).map(id => BY[id].u))].filter(Boolean).join(" / ");
  const tTitle = {level: null, index: "Index", yoy: "% change on a year earlier", z: "Standard deviations"}[state.t];
  Plotly.react(chartEl, traces, {
    margin: {l: 64, r: 64, t: 10, b: 40}, showlegend: false, hovermode: "x unified",
    xaxis: {type: "date"},
    yaxis: {title: {text: tTitle || units(false)}, zeroline: state.t != "level"},
    yaxis2: {title: {text: tTitle || units(true)}, overlaying: "y", side: "right", showgrid: false, visible: state.r.length > 0},
  }, {responsive: true, displaylogo: false});
  corr(rows);
}

/* ---------- pairwise correlation on shared periods ---------- */
function corr(rows) {
  const el = document.getElementById("corr");
  if (rows.length < 2) { el.innerHTML = ""; return; }
  const coarse = Object.keys(RANK).find(f => RANK[f] == Math.max(RANK[state.f], ...rows.map(r => RANK[r.f])));
  const maps = rows.map(r => {   // a finer series averages its shown values within each shared period
    const acc = new Map(); r.d.forEach((d, i) => { if (r.s.p != null && d >= r.s.p) return; const k = periodStart(d, coarse); if (!acc.has(k)) acc.set(k, []); acc.get(k).push(r.v[i]); });
    return new Map([...acc].map(([k, a]) => [k, a.reduce((x, y) => x + y, 0) / a.length]));
  });
  let html = `<table><tr><th style="text-align:left">Correlation, actuals only, shared ${({D:"days",W:"weeks",M:"months",Q:"quarters",A:"years"})[coarse]}, as shown</th>` +
    rows.map((_, j) => `<th>${j + 1}</th>`).join("") + "</tr>";
  rows.forEach((a, i) => {
    html += `<tr><td style="text-align:left;color:${COLORS[i % COLORS.length]}">${i + 1}. ${esc(a.s.n.slice(0, 70))}</td>`;
    rows.forEach((b, j) => {
      if (j <= i) { html += "<td></td>"; return; }
      const xs = [], ys = [];
      for (const [k, v] of maps[i]) if (maps[j].has(k)) { xs.push(v); ys.push(maps[j].get(k)); }
      const n = xs.length;
      if (n < 3) { html += `<td>n=${n}</td>`; return; }
      const mx = xs.reduce((p, q) => p + q, 0) / n, my = ys.reduce((p, q) => p + q, 0) / n;
      let sxy = 0, sxx = 0, syy = 0;
      for (let k = 0; k < n; k++) { sxy += (xs[k] - mx) * (ys[k] - my); sxx += (xs[k] - mx) ** 2; syy += (ys[k] - my) ** 2; }
      html += `<td title="n = ${n}">${(sxy / Math.sqrt(sxx * syy)).toFixed(2)} <span style="color:#9ca3af">n=${n}</span></td>`;
    });
    html += "</tr>";
  });
  el.innerHTML = html + "</table>";
}

renderTree(); load(); draw();
window.addEventListener("hashchange", () => { load(); draw(); });
</script></body></html>"""

if __name__ == "__main__":
    main()
