"""Step 8b - LinkedIn DMs via your own logged-in browser (Playwright).

Safe method:
  * Uses YOUR LinkedIn account in a real, visible Chrome window; you log in
    by hand once (session kept in .li_session/, never in the repo).
  * TEST MODE IS THE DEFAULT: the DM goes to TEST_LINKEDIN_URL (a friend's
    profile, or your own second account) - never to the business.
  * LINKEDIN_AUTO_SEND=false (default): the agent opens the chat and types
    the message; YOU click Send. The agent waits until the box is empty.
  * Max LINKEDIN_DAILY_CAP (20) DMs a day, random 60-180 s gaps between DMs.
LinkedIn does not offer a messaging API to individuals, and automated
messaging is against its User Agreement - so keep a human in the loop.
"""

import random
import time
import datetime as dt

from .config import DATA, ROOT, env, env_bool, env_int, is_live_allowed
from . import utils as u

LI_LOG = DATA / "linkedin_log.json"
SESSION = ROOT / ".li_session"


def sent_today(log):
    today = dt.date.today().isoformat()
    return sum(1 for r in log.values() if str(r.get("time", "")).startswith(today))


def _logged_in(page):
    """LinkedIn sets the 'li_at' session cookie once you are signed in (more
    reliable than the page address, which varies after verification steps)."""
    try:
        if any(c["name"] == "li_at" for c in page.context.cookies("https://www.linkedin.com")):
            return True
    except Exception:
        pass
    return any(k in page.url for k in ("/feed", "/in/", "/mynetwork", "/messaging"))


def _wait_for_login(page, minutes=5):
    if _logged_in(page):
        return True
    print(f"   Please log in to LinkedIn in the browser window (waiting up to {minutes} minutes)...", flush=True)
    end = time.time() + minutes * 60
    while time.time() < end:
        if _logged_in(page):
            page.wait_for_timeout(1500)
            return True
        time.sleep(2)
    return False


def open_and_type(profile_url, text, auto_send=None, wait_minutes=5):
    """-> 'sent', 'typed - not sent', or raises with a clear reason."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError("Playwright not installed: run  pip install playwright  then  "
                           "python -m playwright install chromium")
    auto_send = env_bool("LINKEDIN_AUTO_SEND", False) if auto_send is None else auto_send
    rec = env("LI_RECORD_DIR")  # optional: record the browser window (demo videos)
    with sync_playwright() as p:
        if rec and not (SESSION / "Default").exists():
            # log in once WITHOUT recording, so the password screen never ends up in a video
            first = p.chromium.launch_persistent_context(str(SESSION), headless=False, viewport={"width": 1280, "height": 860})
            pg0 = first.pages[0] if first.pages else first.new_page()
            pg0.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
            ok = _wait_for_login(pg0, minutes=10)
            first.close()
            if not ok:
                raise RuntimeError("Not logged in to LinkedIn.")
        extra = {"record_video_dir": rec, "record_video_size": {"width": 1280, "height": 860}} if rec else {}
        ctx = p.chromium.launch_persistent_context(str(SESSION), headless=False,
                                                   viewport={"width": 1280, "height": 860}, **extra)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
            if not _wait_for_login(page):
                raise RuntimeError("Not logged in to LinkedIn.")
            page.goto(profile_url, wait_until="domcontentloaded")
            page.wait_for_timeout(random.randint(2500, 4500))
            btn = page.locator("main").get_by_role("button", name="Message").first
            if not btn.count():
                btn = page.locator("main a[href*='/messaging/compose'], main button:has-text('Message')").first
            if not btn.count():
                raise RuntimeError("No 'Message' button on that profile (not connected yet, or it is "
                                   "your own profile). Use a connected friend's profile for the test.")
            btn.click()
            box = page.locator("div.msg-form__contenteditable").last
            box.wait_for(timeout=15000)
            box.click()
            for line_no, line in enumerate(text.splitlines()):
                if line_no:
                    page.keyboard.press("Shift+Enter")
                page.keyboard.type(line, delay=random.randint(15, 40))
            if auto_send:
                page.wait_for_timeout(random.randint(1000, 2500))
                page.locator("button.msg-form__send-button").last.click()
                page.wait_for_timeout(2500)
                return "sent"
            print("   Message typed. Review it and click Send in the browser.")
            end = time.time() + wait_minutes * 60
            snippet = text.strip().splitlines()[0][:40]
            while time.time() < end:
                try:
                    # After Send, LinkedIn empties the box or swaps the compose view for the thread.
                    still_typed = box.count() and box.inner_text(timeout=2000).strip()
                except Exception:
                    still_typed = False
                if not still_typed:
                    page.wait_for_timeout(1500)
                    try:
                        in_thread = page.locator(".msg-s-event-listitem, li.msg-s-message-list__event").filter(has_text=snippet).count()
                        retyped = box.count() and box.inner_text(timeout=2000).strip()
                    except Exception:
                        in_thread, retyped = 0, False
                    if in_thread or not retyped:
                        return "sent"
                time.sleep(1.5)
            return "typed - not sent"
        finally:
            ctx.close()


def send_dm(run_path, lead_id, live=False):
    if live and not is_live_allowed():
        raise RuntimeError("Live sending is off. Set LIVE_SENDING_ENABLED=true in .env.")
    companies = {c["lead_id"]: c for c in u.load(run_path / "companies.json", [])}
    c = companies.get(lead_id)
    if not c:
        raise ValueError("Lead not found in this run.")
    log = u.load(LI_LOG, {})
    if lead_id in log and log[lead_id]["status"] == "sent":
        raise RuntimeError("LinkedIn DM already sent for this lead.")
    if sent_today(log) >= env_int("LINKEDIN_DAILY_CAP", 20):
        raise RuntimeError("LinkedIn daily cap reached (protects your account).")
    text = (c.get("messages") or {}).get("linkedin", "")
    if not text:
        raise RuntimeError("No LinkedIn draft for this lead.")
    intended = c["contact"].get("linkedin", "")
    if live:
        if not intended:
            raise RuntimeError("No LinkedIn profile found for this contact.")
        target = intended
    else:
        target = env("TEST_LINKEDIN_URL")
        if not target:
            raise RuntimeError("TEST_LINKEDIN_URL missing in .env (a friend's profile).")
    status = open_and_type(target, text)
    log[lead_id] = {"name": c["name"], "run": run_path.name, "to": target,
                    "intended_to": intended, "test": not live, "status": status, "time": u.now()}
    u.save(LI_LOG, log)
    return target, status


def send_dms(run_path, live=False, limit=1):
    companies = u.load(run_path / "companies.json", [])
    log = u.load(LI_LOG, {})
    done = 0
    for c in companies:
        if done >= limit:
            break
        if log.get(c["lead_id"], {}).get("status") == "sent":
            continue
        if live and not c["contact"].get("linkedin"):
            continue
        try:
            target, status = send_dm(run_path, c["lead_id"], live)
            print(f"   LinkedIn: {c['name']} -> {target}: {status}")
            done += 1
        except RuntimeError as e:
            print(f"   stopped: {e}")
            break
        if done < limit:
            time.sleep(random.uniform(60, 180))
    return done
