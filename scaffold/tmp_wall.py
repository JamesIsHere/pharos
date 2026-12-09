"""Mock (temporary): the Appendix as a wall of cards, two sections only (James, 2026-11-29).

Each card: a screenshot of the page (headless Chrome, scrolled to its first chart), title, one finding, a colored
edge for what the page reads, and the command that rebuilds it. Faint cards are possible next steps, not built.
Screenshots go to data/tmp/scaffold/wall/ (gitignored). Writes tmp-wall.html. Not in the nav or rebuild.py.
Run: uv run --with playwright python scaffold/tmp_wall.py  (uses the installed Chrome; no browser download)"""
from playwright.sync_api import sync_playwright
from pathlib import Path

from common import esc, page

HERE = Path(__file__).parent
SHOTS = HERE.parent / "data" / "tmp" / "scaffold" / "wall"
READS = {"served": ("#16a34a", "Served data: stored and checked"),
         "download": ("#d97706", "Downloaded files: not stored or checked"),
         "frozen": ("#94a3b8", "Frozen snapshot")}

SECTIONS = (
    ("World cities", "active", (
        ("The world's largest cities, 1975 to 2050", "cities-top.html", "map", "served", "cities_top.py",
         "Tokyo led until Jakarta passed it around 2010; in the UN projection Dhaka leads by 2050."),
        ("The UN model against official counts", "cities_spike.html", "gap", "download", "cities_spike.py",
         "The UN counts more than the country in 11 of 12 cities: from 1.1x (Karachi) to 13x (Manila); Mexico City is the exception."),
        ("The UN release", "wup_profile.html", "map", "download", "wup_profile.py",
         "16,828 cities, 1975 to 2050; the size-class table mixes persons and thousands."),
        ("UN release explorer (temporary)", "tmp-wup-explorer.html", None, "download", "tmp_wup_explorer.py",
         "122 of 51,669 size bands don't tie to the city table; cause not found."),
    ), ("Density over time: real growth or bigger boundaries", "US cities on their own",
        "Each country's largest city against its second", "A map with a time slider")),
    ("Public health", "paused", (
        ("Measles cases: state reports and CDC", "measles.html", "m2026", "served", "measles.py",
         "CDC weekly file: 5,294 cases in 2026 to week 45, against 2,026 in all of 2025."),
    ), ("A deaths series, from state releases", "State history before 2019", "Cases per person")),
)


def shot(html, anchor):
    """Screenshot of the page's chart element (or the top of the page), taken in the installed Chrome."""
    out = SHOTS / f"{Path(html).stem}.png"
    pg = BROWSER.new_page(viewport={"width": 1200, "height": 720})
    pg.goto((HERE / html).resolve().as_uri(), wait_until="networkidle")
    pg.wait_for_timeout(1500)
    (pg.locator(f"#{anchor}") if anchor else pg).screenshot(path=str(out))
    pg.close()
    return f"../{out.relative_to(HERE.parent).as_posix()}"


SHOTS.mkdir(parents=True, exist_ok=True)
PW = sync_playwright().start()
BROWSER = PW.chromium.launch(channel="chrome")
parts = []
for title, status, cards, nexts in SECTIONS:
    items = []
    for name, html, anchor, reads, script, finding in cards:
        color, tip = READS[reads]
        items.append(f"""<a class=card href="{html}" style="border-top-color:{color}" title="{esc(tip)}">
{f'<img src="{shot(html, anchor)}" alt="">' if anchor is not None else '<div class=noimg>Tables only</div>'}<div class=t>{esc(name)}</div><div class=f>{esc(finding)}</div>
<code>uv run python scaffold/{script}</code></a>""")
    items += [f'<div class="card next"><div class=t>{esc(n)}</div><div class=f>Possible next step, not built</div></div>' for n in nexts]
    parts.append(f'<h2>{esc(title)} <span class="st {status}">{status}</span></h2><div class=wall>{"".join(items)}</div>')

BROWSER.close()
PW.stop()
key = "".join(f'<span><i style="background:{c}"></i>{esc(t)}</span>' for c, t in READS.values())
css = """<style>
.wall{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;margin:8px 0 28px}
.card{display:flex;flex-direction:column;border:1px solid #e2e8f0;border-top:6px solid;border-radius:8px;overflow:hidden;
 text-decoration:none;color:inherit;background:#fff;transition:box-shadow .15s}
.card:hover{box-shadow:0 4px 16px rgba(0,0,0,.12)}
.card img{width:100%;aspect-ratio:5/3;object-fit:contain;background:#fff;border-bottom:1px solid #e2e8f0}
.card .noimg{aspect-ratio:5/3;display:flex;align-items:center;justify-content:center;background:#f1f5f9;color:#94a3b8;font-size:14px;border-bottom:1px solid #e2e8f0}
.card .t{font-weight:600;padding:10px 12px 2px}.card .f{padding:2px 12px 8px;color:#334155;font-size:14px;flex:1}
.card code{font-size:11px;color:#64748b;padding:6px 12px 10px}
.card.next{align-self:start;border:2px dashed #cbd5e1;background:#f8fafc;justify-content:center;min-height:120px}
.card.next .t{color:#64748b;font-weight:500}.card.next .f{color:#94a3b8;font-size:12px;flex:0}
.st{font-size:12px;font-weight:500;padding:2px 8px;border-radius:10px;vertical-align:middle;margin-left:6px}
.st.active{background:#dcfce7;color:#166534}.st.paused{background:#fef3c7;color:#92400e}
.key{display:flex;gap:20px;flex-wrap:wrap;font-size:13px;color:#475569}.key i{display:inline-block;width:14px;height:6px;margin-right:6px;vertical-align:middle}
</style>"""
body = f"""<h1>Explorations (mock)</h1><p class=sub>Two sections as a wall of cards. Click a card to open the page.</p>
<div class=key>{key}</div>{"".join(parts)}"""
out = HERE / "tmp-wall.html"
out.write_text(page("Explorations mock", "Appendix", body, crumb="Explorations mock", head=css), encoding="utf-8")
print(f"wrote {out}")
