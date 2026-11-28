"""Exploration page: household debt and credit, mortgages first (James, 2026-11-28).

Quick lane, nothing stored. Reads the New York Fed's Household Debt and Credit workbook (HHD_C_Report_<YYYYQn>.xlsx,
from the NY Fed Consumer Credit Panel / Equifax, quarterly). On each build it looks for a release newer than the newest
file in <data root>/tmp/scaffold/hhdc/ and downloads it there; with no network it uses the newest file already there.
Every figure is computed here from that one workbook. Writes hhdc.html, and hhdc-phone.html: the same page for a phone
and either theme, written so it can be published as a claude.ai artifact unchanged.  Run: uv run python scaffold/hhdc.py"""
import json
import re
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

import openpyxl
from common import esc, keep_dates, now_et, page

from pharos.paths import data_root

HERE = Path(__file__).parent
DIR = data_root() / "tmp" / "scaffold" / "hhdc"
URL = "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/xls/HHD_C_Report_{}.xlsx"
SOURCE_PAGE = "https://www.newyorkfed.org/microeconomics/hhdc"
PLOTLY = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"
# categorical slots in fixed order (dataviz default palette, validated on white: CVD and normal-vision pass;
# slots 2-5 are under 3:1 contrast, so every chart carries a table)
C = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"]
INK, GRID = "#5f5e58", "#e3e1da"
BLUES = ["#08306b", "#2171b5", "#4292c6", "#9ecae1", "#c6dbef"]   # credit-score bands, lowest score darkest
# NBER business-cycle recessions (peak month to trough month)
RECESSIONS = [("2007-12-01", "2009-06-30"), ("2020-02-01", "2020-04-30")]
CARES = ("2020-03-27", "CARES Act")
SCORE_BREAK = ("2026-01-01", "score model change")
ANCHORS = [(2007, 1), (2009, 4), (2019, 4), (2021, 4)]


# ---------- fetch ----------
def quarters_back(n):
    t = date.today()
    y, q = t.year, (t.month - 1) // 3 + 1
    for _ in range(n):
        yield f"{y}Q{q}"
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)


def fetch():
    DIR.mkdir(parents=True, exist_ok=True)
    log = DIR / "retrieved.json"
    seen = json.loads(log.read_text()) if log.exists() else {}
    for tag in quarters_back(6):
        f = DIR / f"HHD_C_Report_{tag}.xlsx"
        if f.exists():
            break
        try:
            req = urllib.request.Request(URL.format(tag), headers={"User-Agent": "pharos-scaffold"})
            body = urllib.request.urlopen(req, timeout=60).read()
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"{tag}: not fetched ({e})")
            continue
        if body[:2] != b"PK":   # a missing release answers 200 with the site's 404 page
            continue
        f.write_bytes(body)
        seen[f.name] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        log.write_text(json.dumps(seen, indent=1))
        print(f"downloaded {f.name} ({len(body):,} bytes)")
        break
    files = sorted(DIR.glob("HHD_C_Report_*.xlsx"))
    if not files:
        raise SystemExit(f"no workbook in {DIR} and none could be downloaded")
    return files[-1], seen.get(files[-1].name, "before this build")


# ---------- parse ----------
def qkey(x):
    """'03:Q1' or an Excel date -> (2003, 1); anything else -> None."""
    if isinstance(x, datetime):
        return x.year, (x.month - 1) // 3 + 1
    if isinstance(x, str) and len(x.strip()) == 5 and x.strip()[2:4] == ":Q":
        yy, q = int(x.strip()[:2]), int(x.strip()[4])
        return (2000 + yy if yy < 50 else 1900 + yy), q
    return None


def qend(k):
    y, q = k
    return f"{y}-{3 * q:02d}-{[31, 30, 30, 31][q - 1]}"


def qlab(k):
    return f"{k[0]}Q{k[1]}"


def read_series(rows):
    """A sheet with quarters down the first column -> {column name: {(y, q): value}}."""
    first = next(i for i, r in enumerate(rows) if r and qkey(r[0]))
    names = {}
    for r in rows[:first]:   # the last row above the data that names columns wins
        cand = {j: c.strip() for j, c in enumerate(r) if j > 0 and isinstance(c, str) and len(c.strip()) < 40
                and not c.startswith(("Source", "Return", "*"))}
        if cand:
            names = cand
    out = {n: {} for n in names.values()}
    for r in rows[first:]:
        k = r and qkey(r[0])
        if k:
            for j, n in names.items():
                if j < len(r) and isinstance(r[j], (int, float)):
                    out[n][k] = float(r[j])
    return {n: v for n, v in out.items() if v}


def read_states(rows):
    """A sheet with quarters across and two-letter states down -> {state: {(y, q): value}}."""
    h = next(r for r in rows if sum(1 for c in r if qkey(c)) > 3)
    cols = {j: qkey(c) for j, c in enumerate(h) if qkey(c)}
    return {r[0].strip(): {k: float(r[j]) for j, k in cols.items() if isinstance(r[j], (int, float))}
            for r in rows if r and isinstance(r[0], str) and len(r[0].strip()) == 2}


path, retrieved = fetch()
wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
S = {ws.title: [tuple(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
toc = [str(c) for r in S["TABLE OF CONTENTS"][:4] for c in r if c]
release = next((t for t in toc if any(m in t for m in ("January", "February", "March", "April", "May", "June", "July",
                                                         "August", "September", "October", "November", "December"))), "")


def sheet(n):
    return read_series(S[f"Page {n} Data"])


PRODUCTS = ["Mortgage", "HE revolving", "Auto", "Credit card", "Student", "Other"]
ALIAS = {"Mortgage": "Mortgage", "MORTGAGE": "Mortgage", "HE Revolving": "HE revolving", "HELOC": "HE revolving",
         "Auto Loan": "Auto", "AUTO": "Auto", "Credit Card": "Credit card", "CC": "Credit card", "Student Loan": "Student",
         "STUDENT LOAN": "Student", "Other": "Other", "OTHER": "Other", "Total": "All", "ALL": "All"}


def by_product(n):
    return {ALIAS[k]: v for k, v in sheet(n).items() if k in ALIAS}


bal, d90, f30, f90 = by_product(3), by_product(12), by_product(13), by_product(14)
orig, score = sheet(6), sheet(7)
tr_cur, tr_late, fb = sheet(15), sheet(16), sheet(17)
orig_age, m90_age = sheet(23), sheet(25)
states = read_states(S["Page 36 Data"])
LAST = max(bal["Mortgage"])
YAGO = (LAST[0] - 1, LAST[1])


# ---------- charts ----------
charts, tables = [], {}


def marks(vlines):
    shapes = [dict(type="rect", xref="x", yref="paper", x0=a, x1=b, y0=0, y1=1, fillcolor="#000", opacity=.06, line_width=0)
              for a, b in RECESSIONS]
    notes = []
    for x, t in vlines:
        shapes.append(dict(type="line", xref="x", yref="paper", x0=x, x1=x, y0=0, y1=1, line=dict(color=INK, width=1, dash="dot")))
        notes.append(dict(x=x, y=1, xref="x", yref="paper", text=t, showarrow=False, xanchor="center", yanchor="bottom",
                          font=dict(size=11, color=INK)))
    return shapes, notes


def chart(cid, series, ytitle, vlines=(), kind="line", fmt=".2f", ysuffix="", stack=False, legend=True):
    """series: [(name, color, {(y, q): value})]. One axis always."""
    traces = []
    for name, col, d in series:
        ks = sorted(d)
        t = dict(x=[qend(k) for k in ks], y=[d[k] for k in ks], text=[qlab(k) for k in ks], name=name,
                 hovertemplate=f"%{{text}} {esc(name)}: %{{y:{fmt}}}{ysuffix}<extra></extra>")
        if kind == "bar":
            t.update(type="bar", textposition="none", marker=dict(color=col, line=dict(color="#fff", width=1)))
        else:
            t.update(type="scatter", mode="lines", line=dict(color=col, width=2), **({"stackgroup": "a"} if stack else {}))
        traces.append(t)
    shapes, notes = marks(vlines)
    lay = dict(height=360, margin=dict(l=60, r=20, t=24, b=40), barmode="stack" if kind == "bar" else None,
               hovermode="x unified", showlegend=legend and len(series) > 1, legend=dict(orientation="h", y=-0.15),
               yaxis=dict(title=dict(text=ytitle, font=dict(size=12, color=INK)), gridcolor=GRID, zeroline=False,
                          rangemode="tozero"),
               xaxis=dict(type="date", gridcolor=GRID), shapes=shapes, annotations=notes, font=dict(family="system-ui", size=12),
               plot_bgcolor="#fff", paper_bgcolor="#fff", bargap=0.1)
    charts.append((cid, traces, lay))
    tables[cid] = series


def table_view(cid, fmt="{:,.2f}"):
    series = tables[cid]
    allk = sorted(set().union(*[d for _, _, d in series]))
    pick = [k for k in [allk[0]] + ANCHORS if k in allk] + allk[-5:]
    pick = sorted(set(pick))
    head = "".join(f"<th>{esc(n)}</th>" for n, _, _ in series)
    body = "".join(f"<tr><td>{qlab(k)}</td>" + "".join(f"<td class=num>{fmt.format(d[k]) if k in d else ''}</td>" for _, _, d in series)
                   + "</tr>" for k in pick)
    return f"<details><summary>Table: first quarter, reference quarters, last five</summary><div class=wrap><table><tr><th>Quarter</th>{head}</tr>{body}</table></div></details>"


def block(cid, title, note, fmt="{:,.2f}"):
    return f"<h3>{title}</h3><p class=sub>{note}</p><div id={cid}></div>{table_view(cid, fmt)}"


# all products
chart("p_bal", [(p, C[i], bal[p]) for i, p in enumerate(PRODUCTS)], "$ trillions", stack=True, fmt=".3f", ysuffix="T")
chart("p_d90", [(p, C[i], d90[p]) for i, p in enumerate(PRODUCTS)], "% of balance 90+ days late", [CARES], ysuffix="%")
chart("p_f90", [(p, C[i], f90[p]) for i, p in enumerate(PRODUCTS) if p in f90], "% of balance newly 90+ days late", [CARES], ysuffix="%")
chart("p_f30", [(p, C[i], f30[p]) for i, p in enumerate(PRODUCTS) if p in f30], "% of balance newly 30+ days late", [CARES], ysuffix="%")

# mortgages
bands = ["<620", "620-659", "660-719", "720-759", "760+"]
chart("m_bal", [("Mortgage", C[0], bal["Mortgage"])], "$ trillions", fmt=".3f", ysuffix="T")
chart("m_orig", [(b, BLUES[i], orig[b]) for i, b in enumerate(bands)], "$ billions per quarter", [SCORE_BREAK], kind="bar", fmt=",.1f", ysuffix="B")
low = {k: 100 * (orig["<620"][k] + orig["620-659"][k]) / orig["TOTAL"][k] for k in orig["TOTAL"] if orig["TOTAL"][k]}
sub = {k: 100 * orig["<620"][k] / orig["TOTAL"][k] for k in orig["TOTAL"] if orig["TOTAL"][k]}
chart("m_low", [("Under 620", BLUES[0], sub), ("Under 660", BLUES[2], low)], "% of origination dollars", [SCORE_BREAK], fmt=".1f", ysuffix="%")
chart("m_score", [("Median", C[0], score["Median"]), ("25th percentile", C[1], score["25th percentile"]),
                  ("10th percentile", C[2], score["10th percentile"])], "credit score at origination", [SCORE_BREAK], fmt=".0f")
chart("m_d90", [("Mortgage", C[0], d90["Mortgage"]), ("HE revolving", C[1], d90["HE revolving"])], "% of balance 90+ days late", [CARES], ysuffix="%")
chart("m_flow", [("Newly 30+ days late", C[0], f30["Mortgage"]), ("Newly 90+ days late", C[1], f90["Mortgage"])],
      "% of mortgage balance", [CARES], ysuffix="%")
chart("m_cur", [("Current → 30-60 days late", C[0], tr_cur["To 30-60 days late"]), ("Current → 90+ days late", C[1], tr_cur["To 90+ days late"])],
      "% of current accounts, per quarter", [CARES], ysuffix="%")
chart("m_late", [("30-60 late → current", C[0], tr_late["To current"]), ("30-60 late → 90+ late", C[1], tr_late["To 90+ days late"])],
      "% of 30-60 day late accounts, per quarter", [CARES], fmt=".1f", ysuffix="%")
chart("m_fc", [("New foreclosures", C[0], fb["foreclosure"]), ("New bankruptcies", C[1], fb["bankruptcy"])], "thousand consumers per quarter",
      [CARES], fmt=",.1f", ysuffix="k")
AGES = ["18-29", "30-39", "40-49", "50-59", "60-69", "70+"]
chart("m_age_o", [(a, C[i], orig_age[a]) for i, a in enumerate(AGES)], "$ billions per quarter", fmt=",.1f", ysuffix="B")
chart("m_age_d", [(a, C[i], m90_age[a]) for i, a in enumerate(AGES)] + [("All ages", "#1d1d1b", m90_age["all"])],
      "% of mortgage balance, four-quarter sum", [CARES], ysuffix="%")


# ---------- readings ----------
def v(d, k, f="{:,.2f}"):
    return f.format(d[k]) if k in d else ""


READ = [("Balance, $ trillions", bal["Mortgage"], "{:,.2f}"),
        ("Originations, $ billions in the quarter", orig["TOTAL"], "{:,.0f}"),
        ("…share with credit score under 620", sub, "{:.1f}%"),
        ("Median credit score at origination", score["Median"], "{:.0f}"),
        ("Share of balance 90+ days late", d90["Mortgage"], "{:.2f}%"),
        ("Newly 30+ days late, % of balance", f30["Mortgage"], "{:.2f}"),
        ("Newly 90+ days late, % of balance", f90["Mortgage"], "{:.2f}"),
        ("30-60 days late → 90+ next quarter", tr_late["To 90+ days late"], "{:.1f}%"),
        ("30-60 days late → current next quarter", tr_late["To current"], "{:.1f}%"),
        ("New foreclosures, thousand consumers", fb["foreclosure"], "{:,.0f}")]
cols = ANCHORS + [YAGO, LAST]
readings = ("<table><tr><th>Mortgages</th>" + "".join(f"<th>{qlab(k)}</th>" for k in cols) + "</tr>"
            + "".join(f"<tr><td>{esc(n)}</td>" + "".join(f"<td class=num>{'<b>' if k == LAST else ''}{v(d, k, f)}{'</b>' if k == LAST else ''}</td>"
                                                          for k in cols) + "</tr>" for n, d, f in READ) + "</table>")

tot = bal["All"][LAST]
prod_rows = "".join(
    f"<tr><td>{p}</td><td class=num>{bal[p][LAST]:,.3f}</td><td class=num>{100 * bal[p][LAST] / tot:.1f}%</td>"
    f"<td class=num>{100 * (bal[p][LAST] / bal[p][YAGO] - 1):+.1f}%</td>"
    f"<td class=num>{v(d90[p], (2019, 4))}</td><td class=num><b>{v(d90[p], LAST)}</b></td>"
    f"<td class=num>{v(f90.get(p, {}), (2019, 4))}</td><td class=num><b>{v(f90.get(p, {}), LAST)}</b></td></tr>" for p in PRODUCTS)
products = (f"<table><tr><th>Product</th><th>Balance, $T {qlab(LAST)}</th><th>Share</th><th>vs {qlab(YAGO)}</th>"
            f"<th>90+ late, % 2019Q4</th><th>90+ late, % {qlab(LAST)}</th><th>Newly 90+, % 2019Q4</th><th>Newly 90+, % {qlab(LAST)}</th></tr>"
            f"{prod_rows}<tr><td><b>All</b></td><td class=num><b>{tot:,.3f}</b></td><td></td><td class=num>{100 * (tot / bal['All'][YAGO] - 1):+.1f}%</td>"
            f"<td class=num>{v(d90['All'], (2019, 4))}</td><td class=num><b>{v(d90['All'], LAST)}</b></td>"
            f"<td class=num>{v(f90['All'], (2019, 4))}</td><td class=num><b>{v(f90['All'], LAST)}</b></td></tr></table>")

# states: mortgage debt 90+ days late, the states the NY Fed publishes
nat = d90["Mortgage"]
st_rows = []
for s, d in sorted(states.items(), key=lambda kv: -kv[1].get(LAST, 0)):
    pk = max(d, key=d.get)
    st_rows.append(f"<tr><td>{s}</td><td class=num>{v(d, (2019, 4))}</td><td class=num>{v(d, YAGO)}</td><td class=num><b>{v(d, LAST)}</b></td>"
                   f"<td class=num>{d[pk]:.2f}</td><td>{qlab(pk)}</td></tr>")
st_rows.append(f"<tr><td><b>US</b></td><td class=num>{v(nat, (2019, 4))}</td><td class=num>{v(nat, YAGO)}</td><td class=num><b>{v(nat, LAST)}</b></td>"
               f"<td class=num>{max(nat.values()):.2f}</td><td>{qlab(max(nat, key=nat.get))}</td></tr>")
st_table = (f"<table><tr><th>State</th><th>2019Q4</th><th>{qlab(YAGO)}</th><th>{qlab(LAST)}</th><th>Peak</th><th>Peak quarter</th></tr>"
            + "".join(st_rows) + "</table>")
first_state = sorted(states, key=lambda s: -states[s].get(LAST, 0))[0]
chart("m_state", [(first_state, C[0], states[first_state]), ("US", "#1d1d1b", nat)], "% of mortgage balance 90+ days late", [CARES], ysuffix="%")
state_js = json.dumps({s: {"x": [qend(k) for k in sorted(d)], "y": [d[k] for k in sorted(d)], "text": [qlab(k) for k in sorted(d)]}
                       for s, d in states.items()})
picker = "<select id=stpick>" + "".join(f"<option{' selected' if s == first_state else ''}>{s}</option>" for s in sorted(states)) + "</select>"

# every sheet, for exploring
inv = []
for name, rows in S.items():
    if not name.startswith("Page"):
        continue
    title = next((str(c).strip() for r in rows[:3] for c in r if isinstance(c, str)), "")
    ks = [qkey(r[0]) for r in rows if r and qkey(r[0])] or [qkey(c) for r in rows[:6] for c in r if qkey(c)]
    span = f"{qlab(min(ks))} to {qlab(max(ks))}" if ks else "one quarter"
    used = name in {f"Page {n} Data" for n in (3, 6, 7, 12, 13, 14, 15, 16, 17, 23, 25, 36)}
    inv.append(f"<tr><td>{esc(name)}</td><td>{esc(title)}</td><td>{span}</td><td>{'on this page' if used else ''}</td></tr>")
inventory = "<table><tr><th>Sheet</th><th>Title</th><th>Quarters</th><th></th></tr>" + "".join(inv) + "</table>"

# ---------- page ----------
OPEN_QUESTIONS = [
    "<b>Definitions.</b> Do the labels match what you would defend? Especially \"Newly 30+/90+ late\" (the sheet says Percent of "
    "balance; four-quarter sum is an inference) and the reference quarters in the glance table.",
    "<b>The 2026Q1 score break.</b> VantageScore 4.0 replaces Equifax Riskscore 3.0. Charts mark it; nothing adjusts for it. "
    "Accept as a marked break, or drop score charts after 2025Q4?",
    "<b>The 2026Q2 mortgage dip</b> (13.191 to 13.117 trillion). Cause not found. Chase it before trusting balances, or note and move on?",
    "<b>Forbearance years.</b> 2020-2021 delinquency is understated by law; the page marks the CARES Act date only. Enough?",
    "<b>What is missing for the four questions.</b> Volume and delinquency are here. Rates and collateral values are not in this source.",
    "<b>Scope.</b> All products, then mortgages in depth; or mortgages only until reviewed?",
]
body = f"""<div class=head><div><h1>Household debt and credit: mortgages first</h1>
<p class=sub>New York Fed Household Debt and Credit Report, {esc(release)} release, data through {qlab(LAST)}. Quick lane: read at build from
<span class=mono>{esc(path.name)}</span>, nothing stored. Retrieved {esc(retrieved)}. Built {now_et()}.</p></div></div>

<section class=review><h2>Open questions</h2>
<p class=sub>Decisions for James before more data is added. Delete an item here once it is settled.</p>
<ol>{"".join(f"<li>{q}</li>" for q in OPEN_QUESTIONS)}</ol></section>

<h2>What this source is</h2>
<table class=facts>
<tr><td>Publisher</td><td>Federal Reserve Bank of New York, Center for Microeconomic Data (<a href="{SOURCE_PAGE}">report page</a>)</td></tr>
<tr><td>Underlying data</td><td>NY Fed Consumer Credit Panel / Equifax: a sample of individual credit reports. It counts consumers' reported debts, not loans on lenders' books.</td></tr>
<tr><td>Frequency</td><td>Quarterly; most national series from 2003Q1, score at origination from 1999, age splits from 2000.</td></tr>
<tr><td>Has</td><td>Balances, accounts, originations by credit score (mortgage, auto), share of balance by days late, flows into 30+ and 90+, mortgage transition rates, foreclosures, bankruptcies, splits by age, and a few states.</td></tr>
<tr><td>Does not have</td><td>Interest rates, house values or loan-to-value, loan type (FHA, VA, conventional), lender, anything loan-level. Rates and collateral need other sources.</td></tr>
<tr><td>Revisions</td><td>Checked 2026-11-28 on the files for 2019Q4, 2025Q2, 2025Q4, 2026Q1, 2026Q2 and 2026Q3: past quarters on the sheets used here are unchanged, except the 30+ flow sheet was re-rounded (largest change 0.005) and the 2026Q1 card balance went 1.252 to 1.242 one release later.</td></tr>
</table>

<h2>Mortgages at a glance</h2>
<p class=sub>Reference quarters: 2007Q1 (before the housing bust), 2009Q4 (its worst), 2019Q4 (before the pandemic), 2021Q4 (the low, with forbearance reported as current). Bold is the latest quarter.</p>
{readings}

<h2>Read before trusting a chart</h2>
<ul>
<li><b>2020 to 2021 delinquency is understated by law.</b> The CARES Act (signed 2020-03-27, section 4021) had lenders report a loan in forbearance as current. The dotted line marks the date; when its effect fades is not in this file.</li>
<li><b>The credit-score model changes in 2026Q1:</b> VantageScore 4.0 from then on, Equifax Riskscore 3.0 before (note on Page 7). Score bands and the median before and after are not the same scale; how much of any move across the line is the model is unknown.</li>
<li><b>Mortgage balance fell in 2026Q2</b> (13.191 to 13.117 trillion) and rose in 2026Q3. Not a revision; the cause is not in the workbook.</li>
<li><b>Three different denominators.</b> 90+ late is a share of the balance outstanding. "Newly late" is a share of balance; its size against the quarterly transition rates suggests a four-quarter sum, but the sheet does not say so (inferred). Transition rates are a share of accounts, per quarter.</li>
<li><b>Shading</b> is NBER recessions (2007-12 to 2009-06, 2020-02 to 2020-04).</li>
</ul>

<h2>All products</h2>
{products}
{block("p_bal", "Balance by product", "Stacked; $ trillions. Total = top edge.", "{:,.3f}")}
{block("p_d90", "Share of balance 90+ days late, by product", "Stock: how much of what is owed is seriously late. Student loans: federal loans were reported current during the payment pause and its grace period (from memory; the file does not say).")}
{block("p_f90", "Newly 90+ days late, by product", "Flow: share of balance that moved into serious delinquency.")}
{block("p_f30", "Newly 30+ days late, by product", "Flow into early delinquency; turns before the stock does.")}

<h2>Mortgages</h2>
<h3>Volume</h3>
{block("m_bal", "Mortgage balance", "$ trillions.", "{:,.3f}")}
{block("m_orig", "Originations by credit score", "$ billions in the quarter; darkest is lowest score. Bands across 2026Q1 use a different score model.", "{:,.1f}")}
<h3>Who gets the loans</h3>
{block("m_low", "Share of origination dollars to lower scores", "Computed here from the bands above.", "{:.1f}")}
{block("m_score", "Credit score at origination", "Median, 25th and 10th percentile of new mortgages.", "{:.0f}")}
<h3>Performance</h3>
{block("m_d90", "Share of balance 90+ days late", "Mortgage and home-equity revolving lines.")}
{block("m_flow", "Newly late, mortgages", "Share of mortgage balance moving into 30+ and 90+ days late.")}
{block("m_cur", "Current accounts going late", "Quarterly transition rates, share of current mortgage accounts.")}
{block("m_late", "What happens to a 30-60 day late account next quarter", "Cures (back to current) or rolls (to 90+). The rest stay 30-60 late or leave.", "{:.1f}")}
{block("m_fc", "New foreclosures and bankruptcies", "Thousand consumers with a new notation in the quarter; bankruptcy covers all debt, not only mortgages.", "{:,.1f}")}
<h3>By age</h3>
{block("m_age_o", "Mortgage originations by borrower age", "$ billions in the quarter.", "{:,.1f}")}
{block("m_age_d", "Mortgages newly 90+ days late, by age", "Four-quarter sum (note on Page 25), share of balance.")}
<h3>By state</h3>
<p class=sub>The NY Fed publishes only these states. Share of mortgage debt 90+ days late.</p>
{st_table}
<p>State: {picker} against the US.</p><div id=m_state></div>

<h2>Every sheet in the workbook</h2>
<p class=sub>The ones not on this page yet are the next things to look at (autos, cards and student loans are in the same file).</p>
{inventory}
"""

script = "".join(f"Plotly.newPlot('{cid}', {json.dumps(tr)}, {json.dumps(lay)}, {{responsive:true}});" for cid, tr, lay in charts)
script += f"""const ST={state_js};
document.getElementById('stpick').addEventListener('change', e => {{
  const s = e.target.value, d = ST[s];
  Plotly.restyle('m_state', {{x:[d.x], y:[d.y], text:[d.text], name:[s], hovertemplate:[`%{{text}} ${{s}}: %{{y:.2f}}%<extra></extra>`]}}, [0]);
}});"""
out = HERE / "hhdc.html"
out.write_text(page("Household debt and credit", "Appendix", body, crumb="Household debt and credit", parent=("Appendix", "appendix.html"),
                    head=f'<script src="{PLOTLY}"></script>')
               .replace("</main></body>", f"</main><script>{script}</script></body>"), encoding="utf-8")
print(f"wrote {out} (data through {qlab(LAST)}, {len(charts)} charts)")


# ---------- phone page ----------
# Same body and charts in a shell that reads at phone width and follows the viewer's light or dark theme. Written as a
# page fragment (no html/head/body tags) so it can be published as a claude.ai artifact as it is; republish it to the
# same link after each build to keep that copy current. Plotly is loaded from jsDelivr, the host that artifact pages allow.
PHONE_CSS = """
/* layout: one reading column; charts full width; every table scrolls inside its own box */
:root { --bg:#fbfbf9; --fg:#1d1d1b; --muted:#5f5e58; --line:#e3e1da; --box:#f1f0ea; --accent:#257de0;
  --font: Inter, system-ui, "Segoe UI", sans-serif; --head: "Space Grotesk", Inter, system-ui, sans-serif; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg:#17181a; --fg:#ecebe6; --muted:#a3a29b; --line:#33342f; --box:#212220; --accent:#4d9bf0; color-scheme: dark; } }
:root[data-theme="dark"] { --bg:#17181a; --fg:#ecebe6; --muted:#a3a29b; --line:#33342f; --box:#212220; --accent:#4d9bf0; color-scheme: dark; }
body { background:var(--bg); color:var(--fg); font:15px/1.5 var(--font); margin:0;
  padding-left:max(16px, env(safe-area-inset-left, 0px)); padding-right:max(16px, env(safe-area-inset-right, 0px)); padding-block:8px 48px; }
main { max-width:1100px; margin:0 auto; }
h1 { font:600 1.45rem/1.2 var(--head); margin:12px 0 6px; text-wrap:balance; }
h2 { font:600 1.15rem/1.3 var(--head); margin:32px 0 6px; padding-bottom:4px; border-bottom:2px solid var(--fg); text-wrap:balance; }
h3 { font:600 1rem/1.3 var(--head); margin:22px 0 2px; }
p, li { max-width:68ch; }
a { color:var(--accent); }
.sub, .muted { color:var(--muted); font-size:.92rem; }
.mono { font-variant-numeric:tabular-nums; }
.wrap { overflow-x:auto; -webkit-overflow-scrolling:touch; margin:4px 0; }
table { border-collapse:collapse; font-size:.9rem; }
th, td { border-bottom:1px solid var(--line); padding:5px 10px; text-align:left; vertical-align:top; }
th { font-size:.78rem; color:var(--muted); font-weight:600; white-space:nowrap; }
td.num { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
.facts td:first-child { color:var(--muted); white-space:nowrap; }
details { margin:2px 0 8px; } summary { cursor:pointer; color:var(--muted); font-size:.88rem; padding:4px 0; }
summary:focus-visible, select:focus-visible, a:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
ul, ol { padding-left:20px; } li { margin:4px 0; }
.review { background:var(--box); border:1px solid var(--line); border-radius:8px; padding:4px 16px 10px; margin-top:16px; }
.review h2 { border:0; margin-top:10px; }
select { font:inherit; padding:4px 8px; background:var(--bg); color:var(--fg); border:1px solid var(--line); border-radius:6px; }
.nw { white-space:nowrap; }
"""
# chart colors come from the page's theme tokens; smaller charts and tap-for-value hover on a narrow screen
PHONE_JS = """
const css = getComputedStyle(document.documentElement), tok = n => css.getPropertyValue(n).trim();
const _np = Plotly.newPlot;
Plotly.newPlot = (id, tr, lay, cfg) => {
  lay.paper_bgcolor = 'rgba(0,0,0,0)'; lay.plot_bgcolor = 'rgba(0,0,0,0)';
  lay.font = Object.assign({}, lay.font, {color: tok('--fg'), family: tok('--font')});
  lay.xaxis.gridcolor = tok('--line'); lay.yaxis.gridcolor = tok('--line');
  if (lay.yaxis.title) lay.yaxis.title.font = {size: 11, color: tok('--muted')};
  (lay.annotations || []).forEach(a => a.font = {size: 11, color: tok('--muted')});
  (lay.shapes || []).forEach(s => { if (s.type === 'rect') s.fillcolor = tok('--fg'); else s.line.color = tok('--muted'); });
  tr.forEach(t => { if (t.line && t.line.color === '#1d1d1b') t.line.color = tok('--fg'); if (t.marker && t.marker.line) t.marker.line.color = tok('--bg'); });
  const narrow = window.innerWidth < 600;
  lay.height = narrow ? 300 : 360; lay.margin = {l: narrow ? 44 : 60, r: 8, t: 24, b: 40};
  lay.hovermode = narrow ? 'closest' : 'x unified';
  return _np(id, tr, lay, Object.assign({}, cfg, {displayModeBar: false}));
};
"""
phone_body = keep_dates(re.sub(r"</table>(?!</div>)", "</table></div>", re.sub(r"(?<!<div class=wrap>)<table", "<div class=wrap><table", body)))
phone = HERE / "hhdc-phone.html"
phone.write_text(f"""<title>Household Debt and Credit</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>{PHONE_CSS}</style>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Space+Grotesk:wght@600&display=swap">
<main>{phone_body}</main>
<script src="{PLOTLY}"></script>
<script>{PHONE_JS}{script}</script>
""", encoding="utf-8")
print(f"wrote {phone}")
