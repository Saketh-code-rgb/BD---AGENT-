"""Build the hosted demo: the real web app as static files with one run's output baked in.

    python tools/build_site.py [--city "Delhi NCR"] [--industry "Repair and Servicing"]

Needs the local app running (start_app.bat). Writes site/ - upload that folder to
Netlify Drop, Vercel or GitHub Pages. No API keys are included, and your own test
inbox / LinkedIn URL are replaced with neutral text.
"""
import argparse, json, shutil, sys, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ha_agent import config  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--city", default="Delhi NCR")
ap.add_argument("--industry", default="Repair and Servicing")
ap.add_argument("--base", default="http://127.0.0.1:8000")
ap.add_argument("--github", default="https://github.com/Saketh-code-rgb/BD---AGENT-", help="code link shown on the site")
ap.add_argument("--video", default="", help="demo video link shown on the site (optional)")
a = ap.parse_args()

SITE = ROOT / "site"
if SITE.exists():
    shutil.rmtree(SITE)
shutil.copytree(ROOT / "web", SITE)
(SITE / "data").mkdir()

private = {v for v in (config.env("TEST_EMAIL"), config.env("SMTP_USER"), config.env("TEST_LINKEDIN_URL")) if v}


def scrub(o):
    if isinstance(o, dict):
        return {k: scrub(v) for k, v in o.items()}
    if isinstance(o, list):
        return [scrub(v) for v in o]
    if isinstance(o, str):
        for p in private:
            o = o.replace(p, "my test LinkedIn profile" if "linkedin.com" in p else "my test inbox")
    return o


q = urllib.parse.urlencode({"city": a.city, "industry": a.industry})
for name, path in {"meta": "/api/meta", "health": "/api/health", "runs": "/api/runs", "outreach": "/api/outreach",
                   "leads": f"/api/leads?{q}", "verification": f"/api/verification?{q}"}.items():
    with urllib.request.urlopen(a.base + path, timeout=60) as r:
        data = scrub(json.loads(r.read()))
    if name == "meta":
        data["live"] = False
    (SITE / "data" / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
for kind, ext in (("sheet", "csv"), ("verification", "csv"), ("tracker", "csv"), ("report", "md")):
    with urllib.request.urlopen(f"{a.base}/api/download?{q}&kind={kind}", timeout=60) as r:
        (SITE / "data" / f"{kind}.{ext}").write_bytes(r.read())

sheet = f"https://docs.google.com/spreadsheets/d/{config.env('GOOGLE_SHEET_ID')}" if config.env("GOOGLE_SHEET_ID") else ""
cfg = {"city": a.city, "industry": a.industry, "sheet_url": sheet, "github": a.github, "video": a.video}
html = (SITE / "index.html").read_text(encoding="utf-8")
video = f'<span class="db-sep"></span><a href="{a.video}" target="_blank" rel="noopener">Watch the demo video</a>' if a.video else ""
banner = f"""
<div id="demoBanner">
  <span class="db-tag">READ-ONLY DEMO</span>
  <span>Real output of one agent run: 50 verified {a.industry} leads in {a.city}.</span>
  <span class="db-sep"></span>
  <span>No API keys on this site, and Netlify can't run the Python agent, so search and sending are off.</span>
  <a href="#demoInfo" onclick="document.getElementById('demoInfo').scrollIntoView({{behavior:'smooth'}});return false">Why?</a>
  {video}
</div>"""
html = html.replace("<header class=\"top\">", banner + "\n<header class=\"top\">", 1)
html = html.replace('<script src="fx.js"></script>', f"<script>window.STATIC = {json.dumps(cfg)}; localStorage.setItem('ha_city', {json.dumps(a.city)}); localStorage.setItem('ha_ind', {json.dumps(a.industry)});</script>\n<script src=\"fx.js\"></script>", 1)
html = html.replace("<title>Human Archive · BD Agent</title>", "<title>BD Agent · Hosted demo</title>")
(SITE / "index.html").write_text(html, encoding="utf-8")
(SITE / "netlify.toml").write_text('[[headers]]\n  for = "/*"\n  [headers.values]\n    X-Robots-Tag = "noindex"\n', encoding="utf-8")
(SITE / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")

leftover = [p for p in private if p in "".join(f.read_text(encoding="utf-8", errors="ignore") for f in SITE.rglob("*") if f.is_file())]
print("site/ built:", sum(1 for f in SITE.rglob("*") if f.is_file()), "files", "| private strings left:", len(leftover))
