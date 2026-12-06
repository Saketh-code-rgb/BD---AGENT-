"""Clip 2: open a lead, review the drafts, send the TEST email (goes to TEST_EMAIL only)."""
import shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from playwright.sync_api import sync_playwright
from rec_common import OUT, CAP, get, scroll_to

lead_id = sys.argv[1]
tmp = Path(OUT) / "_rec2"
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, record_video_dir=str(tmp),
                        record_video_size={"width": 1440, "height": 900})
    ctx.add_init_script("localStorage.setItem('ha_city', 'Delhi NCR')")
    pg = ctx.new_page(); w = pg.wait_for_timeout; cap = lambda t: pg.evaluate(CAP, t)
    pg.goto("http://127.0.0.1:8000"); w(3500)
    cap("The full list: 50 verified Delhi NCR leads, ranked"); scroll_to(pg, "#rows"); w(3000)
    pg.locator(f'#rows tr[data-id="{lead_id}"]').first.click(); w(1500)
    cap("Open a lead: why it fits, verification, contact with source"); w(3500)
    pg.click("#tabs button[data-t=contact]"); w(3500)
    cap("Outreach: personalised email + LinkedIn DM drafted by the agent")
    pg.click("#tabs button[data-t=outreach]"); w(4000)
    cap("Test mode: the email goes to MY inbox, tagged with the intended recipient - never to the business")
    pg.hover("#bMail"); w(3000)
    pg.click("#bMail"); w(500)
    t = time.time()
    while time.time() - t < 60:
        if pg.locator(".toast").count(): break
        w(500)
    w(2500)
    cap("Email sent - logged with the follow-up schedule (day 3 and day 7)"); w(3500)
    pg.click("#dClose"); w(600)
    pg.click("#nav button[data-v=outreach]"); w(1200)
    cap("Outreach tracker: the sent email, its intended recipient and next follow-up"); w(5000)
    cap(""); w(300)
    vid = pg.video.path(); ctx.close(); b.close()
shutil.move(vid, Path(OUT) / "2_email.webm"); shutil.rmtree(tmp, ignore_errors=True)
print("ok")
