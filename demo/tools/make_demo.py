"""Join the recorded demo parts into one MP4 with title cards.

Parts (in demo/parts/, any missing part is skipped):
  1_run.webm (+1_run.json)  the agent running a search in the web app
  2_email.webm              open a lead, send the test email
  3_inbox.webm              the test email in Gmail (fetched over IMAP)
  4_linkedin.webm           the LinkedIn DM being typed and sent
Output: demo/Human_Archive_BD_Agent_demo.mp4
"""
import json, subprocess, sys
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

FF = imageio_ffmpeg.get_ffmpeg_exe()
DEMO = Path(__file__).resolve().parent.parent
PARTS, TMP = DEMO / "parts", DEMO / "parts" / "_build"
TMP.mkdir(parents=True, exist_ok=True)
W, H, FPS = 1440, 900, 25
NORM = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x06060a,fps={FPS},format=yuv420p"


def ff(*args):
    subprocess.run([FF, "-v", "error", "-y", *args], check=True)


def card(name, kicker, title, sub, secs=3.2):
    html = f"""<html><body style="margin:0;width:{W}px;height:{H}px;display:grid;place-items:center;
      background:radial-gradient(ellipse 90% 70% at 50% 0%,#1a1424,#07070b 55%,#040507);font-family:Segoe UI,Inter,sans-serif;color:#eceef4">
      <div style="text-align:center;max-width:1100px">
        <div style="display:inline-block;padding:6px 14px;border-radius:999px;border:1px solid rgba(255,150,110,.4);color:#ffb39b;
          font-size:15px;letter-spacing:.14em;text-transform:uppercase">{kicker}</div>
        <h1 style="font-size:64px;line-height:1.05;margin:26px 0 18px;letter-spacing:-.03em;
          background:linear-gradient(180deg,#fff 30%,#a9adbd);-webkit-background-clip:text;color:transparent">{title}</h1>
        <p style="font-size:22px;color:#9a9fb2;margin:0">{sub}</p>
        <div style="margin:36px auto 0;width:420px;height:2px;background:linear-gradient(90deg,transparent,#ff8a5c,transparent)"></div>
      </div></body></html>"""
    png = TMP / f"{name}.png"
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": W, "height": H})
        pg.set_content(html); pg.screenshot(path=str(png)); b.close()
    out = TMP / f"{name}.mp4"
    ff("-loop", "1", "-t", str(secs), "-i", str(png), "-vf", f"{NORM},fade=t=in:st=0:d=0.4,fade=t=out:st={secs - 0.4}:d=0.4",
       "-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out))
    return out


def clip(src, name, speed_from=None, speed_to=None, speed=1.0):
    """Re-encode a part; optionally speed up [speed_from, speed_to] seconds."""
    out = TMP / f"{name}.mp4"
    if speed_from is None or speed_to is None or speed_to - speed_from < 5:
        ff("-i", str(src), "-vf", NORM, "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out))
        return out
    f = (f"[0:v]trim=0:{speed_from},setpts=PTS-STARTPTS,{NORM}[a];"
         f"[0:v]trim={speed_from}:{speed_to},setpts=(PTS-STARTPTS)/{speed},{NORM}[b];"
         f"[0:v]trim={speed_to},setpts=PTS-STARTPTS,{NORM}[c];[a][b][c]concat=n=3:v=1[v]")
    ff("-i", str(src), "-filter_complex", f, "-map", "[v]", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out))
    return out


seq = [card("c0", "Human Archive · BD Agent", "From a city name to a ranked, verified lead list",
            "Repair and Servicing · Delhi NCR · real businesses, real contacts, outreach in test mode", 4.0)]
if (PARTS / "1_run.webm").exists():
    m = json.loads((PARTS / "1_run.json").read_text()) if (PARTS / "1_run.json").exists() else {}
    a, b = m.get("wait_from"), m.get("done")
    span = (b - a) if a and b else 0
    seq += [card("c1", "Step 1", "The agent runs", "discover → verify → read sites → find contacts → rank → draft"
                 + (f"  ·  waiting sped up {max(2, round(span / 20))}×" if span > 25 else "")),
            clip(PARTS / "1_run.webm", "p1", a, b - 1 if b else None, max(2, round(span / 20)) if span > 25 else 1)]
if (PARTS / "2_email.webm").exists():
    seq += [card("c2", "Step 2", "Send a test email", "goes to my own inbox, tagged with the intended recipient"), clip(PARTS / "2_email.webm", "p2")]
if (PARTS / "3_inbox.webm").exists():
    seq += [clip(PARTS / "3_inbox.webm", "p3")]
LI = PARTS / "4_linkedin_edit.mp4" if (PARTS / "4_linkedin_edit.mp4").exists() else PARTS / "4_linkedin.webm"
if LI.exists():  # 4_linkedin_edit.mp4 = trimmed, other conversations blurred
    seq += [card("c4", "Step 3", "Send a LinkedIn DM", "the agent types the drafted DM to my test profile · I click Send"), clip(LI, "p4")]
seq += [card("c9", "Safe by default", "Test mode unless --live", "every email and DM goes to my own accounts · daily caps · follow-ups on day 3 and 7", 3.5)]

lst = TMP / "list.txt"
lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in seq))
final = DEMO / "Human_Archive_BD_Agent_demo.mp4"
ff("-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-crf", "23", str(final))
dur = subprocess.run([FF, "-i", str(final)], capture_output=True, text=True).stderr
print(final, [l.strip() for l in dur.splitlines() if "Duration" in l])
