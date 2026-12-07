"""Clip 1: the agent running a real search from the web app (5 leads, Delhi NCR).
Writes demo/parts/1_run.webm and 1_run.json (timestamps used to speed up the waiting part)."""
import json, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from playwright.sync_api import sync_playwright
from rec_common import OUT, CAP, get, scroll_to

Path(OUT).mkdir(parents=True, exist_ok=True)
tmp = Path(OUT) / "_rec1"
marks = {}
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, record_video_dir=str(tmp),
                        record_video_size={"width": 1440, "height": 900})
    ctx.add_init_script("localStorage.setItem('ha_city', 'Delhi NCR')")
    pg = ctx.new_page(); w = pg.wait_for_timeout; cap = lambda t: pg.evaluate(CAP, t)
    t0 = time.time()

    # Live Google Places + Gemini + Hunter; the slow open-web discovery step is skipped to keep the clip short
    def add_flags(route):
        body = json.loads(route.request.post_data or "{}"); body.update(use_web=False, use_places=True)
        route.continue_(post_data=json.dumps(body))
    pg.route("**/api/run", add_flags)

    pg.goto("http://127.0.0.1:8000"); w(3000)
    cap("Human Archive BD Agent - finds real businesses, verifies them, finds the decision-maker, drafts outreach"); w(4500)
    cap("Running the agent: Repair and Servicing · Delhi NCR (5 cities) · 5 leads");
    pg.fill("#count", "5"); pg.dispatch_event("#count", "input"); w(1500)
    pg.hover("#findBtn"); w(800)
    pg.click("#findBtn"); marks["start"] = time.time() - t0
    cap("Live: Google Maps + OpenStreetMap discovery → verify each business → Gemini reads the site → rank → draft"); w(6000)
    cap("Live feed of businesses assessed + the agent's own log"); w(6000)
    cap("")
    marks["wait_from"] = time.time() - t0
    end = time.time() + 1800
    while time.time() < end:
        st = get("/api/run/status")
        if not st.get("running"): break
        time.sleep(2)
    marks["done"] = time.time() - t0
    marks["error"] = st.get("error", "")
    w(3500)
    cap("Done - ranked, verified leads with contacts and drafted outreach"); w(1500)
    scroll_to(pg, "#kpis"); w(4000)
    scroll_to(pg, "#rows"); w(3500)
    cap(""); w(400)
    vid = pg.video.path(); ctx.close(); b.close()
shutil.move(vid, Path(OUT) / "1_run.webm"); shutil.rmtree(tmp, ignore_errors=True)
(Path(OUT) / "1_run.json").write_text(json.dumps(marks))
print(marks)
