"""Clip 3: proof of delivery - fetch the test email from the TEST_EMAIL inbox over IMAP and show it."""
import email, html, imaplib, os, shutil, sys, time
from email.header import decode_header, make_header
from pathlib import Path
os.chdir("C:/Users/Salim/Downloads/Human_Archive_BD_Agent"); sys.path.insert(0, os.getcwd())
sys.path.insert(0, str(Path(__file__).parent))
from ha_agent.config import env
from playwright.sync_api import sync_playwright
from rec_common import OUT

want = sys.argv[1] if len(sys.argv) > 1 else "[TEST"
msg = None
for attempt in range(12):
    im = imaplib.IMAP4_SSL(env("IMAP_HOST", "imap.gmail.com")); im.login(env("SMTP_USER"), env("SMTP_PASS"))
    im.select('"[Gmail]/All Mail"', readonly=True)
    _, ids = im.search(None, "SUBJECT", f'"{want}"')
    ids = ids[0].split()
    if ids:
        _, data = im.fetch(ids[-1], "(RFC822)"); msg = email.message_from_bytes(data[0][1]); im.logout(); break
    im.logout(); time.sleep(5)
if not msg:
    sys.exit("test email not found in inbox")
H = lambda k: str(make_header(decode_header(msg.get(k, ""))))
body = ""
for part in msg.walk():
    if part.get_content_type() == "text/plain":
        body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace"); break
to_addr = H("To")
masked = to_addr.split("@")[0][:4] + "•••@" + to_addr.split("@")[-1] if "@" in to_addr else to_addr
page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{{margin:0;background:radial-gradient(ellipse at 50% -10%,#14111c,#06060a 60%);color:#e6e8f0;font:15px/1.55 Segoe UI,Inter,sans-serif;height:100vh;display:grid;place-items:center}}
.card{{width:980px;background:#f7f7fb;color:#1d2030;border-radius:16px;box-shadow:0 40px 120px rgba(0,0,0,.7);overflow:hidden}}
.bar{{background:#1f2233;color:#e6e8f0;padding:14px 22px;display:flex;justify-content:space-between;font-size:13px}}
.bar b{{color:#5ef2b8}} .h{{padding:20px 26px 6px}} .h h2{{margin:0 0 10px;font-size:21px}}
.meta{{color:#5b6075;font-size:13.5px}} .meta span{{display:block}}
.b{{padding:14px 26px 24px;white-space:pre-wrap;font-size:14.5px;max-height:470px;overflow:hidden;border-top:1px solid #e3e4ea;margin-top:12px}}
.cap{{position:fixed;bottom:28px;left:50%;transform:translateX(-50%);background:rgba(8,10,20,.9);color:#fff;font:600 19px Segoe UI;padding:12px 22px;border-radius:14px;border:1px solid rgba(255,150,110,.45)}}
</style></head><body><div class="card">
<div class="bar"><span>GMAIL · {html.escape(masked)} · fetched live over IMAP</span><b>✓ Sent via Gmail SMTP</b></div>
<div class="h"><h2>{html.escape(H("Subject"))}</h2><div class="meta">
<span><b>From:</b> {html.escape(H("From"))}</span><span><b>To:</b> {html.escape(masked)}</span><span><b>Date:</b> {html.escape(H("Date"))}</span></div></div>
<div class="b">{html.escape(body.replace(chr(13), "").strip())}</div></div>
<div class="cap">The real test email in my own Gmail - subject tagged with the intended recipient, never sent to the business</div></body></html>"""
f = Path(OUT) / "_inbox.html"; f.write_text(page, encoding="utf-8")
tmp = Path(OUT) / "_rec3"
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, record_video_dir=str(tmp), record_video_size={"width": 1440, "height": 900})
    pg = ctx.new_page(); pg.goto(f.resolve().as_uri()); pg.wait_for_timeout(8000)
    vid = pg.video.path(); ctx.close(); b.close()
shutil.move(vid, Path(OUT) / "3_inbox.webm"); shutil.rmtree(tmp, ignore_errors=True); f.unlink()
print("ok", H("Subject"))
