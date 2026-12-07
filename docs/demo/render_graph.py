#!/usr/bin/env python3
"""Regenerate the dependency-graph assets used in the README.

    python docs/demo/render_graph.py          # writes dependency-graph.html (+ .png if Playwright and Chrome are available)
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
SCRIPT = ROOT / "skills" / "sql-change-guardian" / "scripts" / "dependency_graph.py"

subprocess.run([sys.executable, str(SCRIPT), "--repo", str(ROOT / "tests" / "fixtures" / "app"),
                "--changed-sql", str(OUT / "db" / "V2026_12_10__invoice_branch.sql"),
                "-o", str(OUT / "dependency-graph.html")], check=True)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Playwright not installed: skipped dependency-graph.png")
with sync_playwright() as p:
    chrome = next((c for c in ("/usr/bin/google-chrome", "/usr/bin/chromium") if Path(c).exists()), None)
    browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"]) if chrome else p.chromium.launch()
    page = browser.new_page(viewport={"width": 1560, "height": 540}, color_scheme="dark", device_scale_factor=1.5)
    page.goto((OUT / "dependency-graph.html").as_uri())
    page.click('g.n[data-id="db:usp_getinvoices"]')   # show the traced impact of the changed procedure
    page.mouse.move(0, 0)
    page.screenshot(path=str(OUT / "dependency-graph.png"))
    browser.close()
print("wrote dependency-graph.html and dependency-graph.png")
