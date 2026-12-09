"""Put the Explorer online: upload scaffold/explorer.html to Cloudflare as a static Worker (pharos-explorer).

Run after a rebuild: uv run python scripts/deploy_explorer.py
The page is copied to <data>/tmp/explorer-site/index.html (gitignored) and that folder is uploaded as the Worker's
static assets with Wrangler, Cloudflare's command-line tool (npx fetches it; the login lives in Wrangler's own config).
Each run replaces the live page; Wrangler prints its workers.dev address
(Wrangler 4.172 routes new Pages projects through Workers and failed to create one, 2026-12-09).
The data never enters git.
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pharos.paths import data_root  # noqa: E402

PROJECT = "pharos-explorer"
page = ROOT / "scaffold" / "explorer.html"
if not page.exists():
    raise SystemExit(f"{page} not found: run uv run python scaffold/explorer.py first")

site = data_root() / "tmp" / "explorer-site"
site.mkdir(parents=True, exist_ok=True)
shutil.copyfile(page, site / "index.html")
print(f"uploading {page.stat().st_size / 1e6:.1f} MB from {site}")
# shell=True so Windows finds npx.cmd; check=True so a failed upload fails loudly
subprocess.run(f'npx -y wrangler@4 deploy --assets "{site}" --name {PROJECT} --compatibility-date 2026-12-01',
               shell=True, check=True, cwd=site.parent)
