"""Join the recorded demo parts into one polished MP4 (max ~2 min).

Parts (in demo/parts/, any missing part is skipped):
  1_run.webm (+1_run.json)  the agent running a search in the web app
  2_email.webm              open a lead, send the test email
  3_inbox.webm              the test email in Gmail (fetched over IMAP)
  4_linkedin_edit.mp4       the LinkedIn DM being typed and sent (trimmed, other chats blurred)
                            (falls back to 4_linkedin.webm)
Adds animated title cards, a step badge on each clip, crossfades and a progress bar.
Output: demo/Human_Archive_BD_Agent_demo.mp4
"""
import json, re, shutil, subprocess
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

FF = imageio_ffmpeg.get_ffmpeg_exe()
DEMO = Path(__file__).resolve().parent.parent
PARTS, TMP = DEMO / "parts", DEMO / "parts" / "_build"
shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir(parents=True, exist_ok=True)
W, H, FPS, XF = 1440, 900, 25, 0.45          # size, frame rate, crossfade seconds
NORM = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x06060a,fps={FPS},format=yuv420p,setsar=1"
ENC = ["-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium"]


def ff(*args):
    subprocess.run([FF, "-v", "error", "-y", *args], check=True)


def duration(path):
    err = subprocess.run([FF, "-i", str(path)], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


# ------------------------------------------------------------------ animated cards
CARD_CSS = """
*{box-sizing:border-box} html,body{margin:0;width:%(W)spx;height:%(H)spx;overflow:hidden;background:#050509;
  font-family:'Segoe UI',Inter,system-ui,sans-serif;color:#eceef4}
canvas{position:absolute;inset:0}
.glow{position:absolute;inset:-20%%;background:radial-gradient(ellipse 50%% 40%% at 50%% 30%%,rgba(255,91,74,.20),transparent 60%%),
  radial-gradient(ellipse 40%% 35%% at 75%% 75%%,rgba(167,139,250,.16),transparent 60%%);animation:drift 8s ease-in-out infinite alternate}
@keyframes drift{to{transform:translate(-3%%,2%%) scale(1.05)}}
.wrap{position:absolute;inset:0;display:grid;place-items:center;text-align:center}
.in{opacity:0;transform:translateY(26px);filter:blur(8px);animation:rise .9s cubic-bezier(.2,.8,.2,1) forwards}
@keyframes rise{to{opacity:1;transform:none;filter:none}}
.kick{display:inline-flex;gap:10px;align-items:center;padding:8px 18px;border-radius:99px;border:1px solid rgba(255,150,110,.45);
  color:#ffc1ad;font-size:16px;letter-spacing:.18em;text-transform:uppercase;background:rgba(255,91,74,.08)}
.kick i{width:8px;height:8px;border-radius:50%%;background:#ff8a5c;box-shadow:0 0 12px #ff8a5c}
h1{font-size:76px;line-height:1.04;margin:28px 0 18px;letter-spacing:-.035em;font-weight:750}
h1 em{font-style:normal;background:linear-gradient(110deg,#ff5b4a,#ff8a5c 45%%,#ffc857);-webkit-background-clip:text;color:transparent}
p.sub{font-size:24px;color:#a3a8ba;margin:0 auto;max-width:1050px;line-height:1.45}
.line{margin:34px auto 0;height:2px;width:0;background:linear-gradient(90deg,transparent,#ff8a5c,#a78bfa,transparent);animation:grow 1.2s .5s ease forwards}
@keyframes grow{to{width:520px}}
.stats{display:flex;gap:16px;justify-content:center;margin-top:38px}
.stat{min-width:190px;padding:18px 22px;border-radius:18px;border:1px solid rgba(255,255,255,.12);
  background:linear-gradient(180deg,rgba(255,255,255,.06),rgba(255,255,255,.015))}
.stat b{display:block;font-size:40px;font-weight:750;letter-spacing:-.02em} .stat span{color:#9aa0b4;font-size:15px}
.stat.hot b{color:#ff8a5c}
.links{margin-top:30px;display:flex;gap:12px;justify-content:center;flex-wrap:wrap;font-size:18px;color:#d9dcea}
.links span{padding:10px 16px;border-radius:12px;border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.04)}
.num{font-size:150px;font-weight:800;line-height:1;letter-spacing:-.05em;
  background:linear-gradient(180deg,rgba(255,138,92,.9),rgba(255,138,92,.05));-webkit-background-clip:text;color:transparent}
"""
CARD_JS = """
const c=document.querySelector('canvas'),x=c.getContext('2d');c.width=%(W)s;c.height=%(H)s;
const P=[...Array(90)].map(()=>({x:Math.random()*c.width,y:Math.random()*c.height,vx:(Math.random()-.5)*.6,vy:(Math.random()-.5)*.6}));
(function f(){x.clearRect(0,0,c.width,c.height);
 for(const p of P){p.x+=p.vx;p.y+=p.vy;if(p.x<0||p.x>c.width)p.vx*=-1;if(p.y<0||p.y>c.height)p.vy*=-1;}
 for(let i=0;i<P.length;i++)for(let j=i+1;j<P.length;j++){const a=P[i],b=P[j],d=Math.hypot(a.x-b.x,a.y-b.y);
  if(d<150){x.strokeStyle=`rgba(255,150,110,${(1-d/150)*.22})`;x.beginPath();x.moveTo(a.x,a.y);x.lineTo(b.x,b.y);x.stroke();}}
 for(const p of P){x.fillStyle='rgba(255,190,170,.75)';x.beginPath();x.arc(p.x,p.y,1.6,0,7);x.fill();}
 requestAnimationFrame(f);})();
document.querySelectorAll('[data-count]').forEach(e=>{const n=+e.dataset.count,pre=e.dataset.pre||'',dec=+(e.dataset.dec||0),t0=performance.now()+600;
 (function g(t){const k=Math.min(1,Math.max(0,(t-t0)/1300)),v=n*(1-Math.pow(1-k,3));
  e.textContent=pre+(dec?v.toFixed(dec):Math.round(v).toLocaleString('en-IN'));if(k<1)requestAnimationFrame(g);})(performance.now());});
"""


def card(name, inner, secs):
    """Record an animated HTML card as video (particles, rise-in text, counters)."""
    html = (f"<html><head><style>{CARD_CSS % {'W': W, 'H': H}}</style></head><body><canvas></canvas><div class='glow'></div>"
            f"<div class='wrap'><div>{inner}</div></div><script>{CARD_JS % {'W': W, 'H': H}}</script></body></html>")
    rec = TMP / f"_{name}"
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": W, "height": H}, record_video_dir=str(rec), record_video_size={"width": W, "height": H})
        pg = ctx.new_page(); pg.set_content(html); pg.wait_for_timeout(int((secs + 0.6) * 1000))
        src = pg.video.path(); ctx.close(); b.close()
    out = TMP / f"{name}.mp4"
    ff("-ss", "0.45", "-i", str(src), "-t", str(secs), "-vf", NORM, *ENC, str(out))
    return out


def step_card(name, n, kicker, title, sub, secs=2.8):
    return card(name, f"<div class='num in'>{n}</div><div class='kick in' style='animation-delay:.1s'><i></i>{kicker}</div>"
                      f"<h1 class='in' style='animation-delay:.2s'>{title}</h1><p class='sub in' style='animation-delay:.35s'>{sub}</p>"
                      f"<div class='line'></div>", secs)


# ------------------------------------------------------------------ clips with a step badge
def badge(name, text):
    png = TMP / f"{name}.png"
    html = f"""<html><body style="margin:0;background:transparent"><div id=b style="display:inline-flex;align-items:center;gap:10px;
      padding:9px 16px 9px 12px;border-radius:12px;background:rgba(8,9,16,.82);border:1px solid rgba(255,150,110,.45);
      font:600 17px 'Segoe UI',Inter,sans-serif;color:#fff;box-shadow:0 8px 30px rgba(0,0,0,.5)">
      <span style="width:9px;height:9px;border-radius:50%;background:#ff5b4a;box-shadow:0 0 10px #ff5b4a"></span>{text}</div></body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 700, "height": 80})
        pg.set_content(html); pg.locator("#b").screenshot(path=str(png), omit_background=True); b.close()
    return png


def clip(src, name, label, segments=None, speed=1.0):
    """Re-encode a part with a step badge. segments = [(start, end, speed), ...] (end None = to the end)."""
    png = badge(f"b_{name}", label)
    if segments:
        parts = "".join(f"[0:v]trim={a}{f':{b}' if b else ''},setpts=(PTS-STARTPTS)/{s},{NORM}[s{i}];" for i, (a, b, s) in enumerate(segments))
        f = parts + "".join(f"[s{i}]" for i in range(len(segments))) + f"concat=n={len(segments)}:v=1[v0];"
    else:
        f = f"[0:v]setpts=PTS/{speed},{NORM}[v0];"
    f += "[v0][1:v]overlay=24:92[v]"   # below the app header
    out = TMP / f"{name}.mp4"
    ff("-i", str(src), "-i", str(png), "-filter_complex", f, "-map", "[v]", *ENC, str(out))
    return out


# ------------------------------------------------------------------ sequence
seq = [card("c0", """<div class='kick in'><i></i>Human Archive · BD Agent</div>
  <h1 class='in' style='animation-delay:.15s'>From a city name to a<br><em>ranked, verified</em> lead list</h1>
  <p class='sub in' style='animation-delay:.3s'>Repair and Servicing · Delhi NCR · every business and person checked, with a source</p>
  <div class='stats in' style='animation-delay:.45s'>
    <div class='stat'><b data-count='1768'>0</b><span>places found</span></div>
    <div class='stat'><b data-count='79'>0</b><span>checked</span></div>
    <div class='stat'><b data-count='65'>0</b><span>verified</span></div>
    <div class='stat hot'><b data-count='50'>0</b><span>ranked leads</span></div>
  </div>""", 5.2)]

if (PARTS / "1_run.webm").exists():
    m = json.loads((PARTS / "1_run.json").read_text()) if (PARTS / "1_run.json").exists() else {}
    a, b, total = m.get("wait_from"), m.get("done"), duration(PARTS / "1_run.webm")
    span = (b - a) if a and b else 0
    sp = max(2, round(span / 9)) if span > 20 else 1           # the wait becomes ~9 s
    segs = [(0, a, 1.6), (a, b, sp), (b, None, 1.4)] if sp > 1 else None
    seq += [step_card("c1", "01", "Step 1 · live run", "The agent <em>runs</em>",
                      "Google Maps + OpenStreetMap → verify each business → Gemini reads the site → find the owner → rank → draft"
                      + (f" · waiting shown {sp}× faster" if sp > 1 else "")),
            clip(PARTS / "1_run.webm", "p1", "1 · Agent running · live APIs", segs)]
if (PARTS / "2_email.webm").exists():
    seq += [step_card("c2", "02", "Step 2 · email", "Send the <em>first email</em>",
                      "test mode: it goes to my own inbox, tagged with the intended recipient"),
            clip(PARTS / "2_email.webm", "p2", "2 · Sending the test email", speed=1.5)]
if (PARTS / "3_inbox.webm").exists():
    seq += [clip(PARTS / "3_inbox.webm", "p3", "2 · Arrived in Gmail", speed=1.2)]
LI = PARTS / "4_linkedin_edit.mp4" if (PARTS / "4_linkedin_edit.mp4").exists() else PARTS / "4_linkedin.webm"
if LI.exists():
    seq += [step_card("c4", "03", "Step 3 · LinkedIn", "Send the <em>LinkedIn DM</em>",
                      "the agent opens the profile and types the drafted DM · I press Send"),
            clip(LI, "p4", "3 · LinkedIn DM · other chats blurred", [(4.0, None, 1.45)])]
seq += [card("c9", """<div class='kick in'><i></i>Safe by default</div>
  <h1 class='in' style='animation-delay:.15s'>Test mode unless <em>--live</em></h1>
  <p class='sub in' style='animation-delay:.3s'>Every email and DM goes to my own accounts · daily caps · follow-ups on day 3 and 7 · stops on reply</p>
  <div class='stats in' style='animation-delay:.45s'>
    <div class='stat'><b data-count='34'>0</b><span>minutes per run</span></div>
    <div class='stat'><b data-count='2.92' data-pre='$' data-dec='2'>0</b><span>cost per run</span></div>
    <div class='stat hot'><b data-count='11'>0</b><span>named decision-makers</span></div>
  </div>
  <div class='links in' style='animation-delay:.6s'><span>github.com/Saketh-code-rgb/BD---AGENT-</span><span>bd-agent.netlify.app</span></div>""", 5.0)]

# ------------------------------------------------------------------ crossfades + progress bar
durs = [duration(p) for p in seq]
total = sum(durs) - XF * (len(seq) - 1)
inputs = sum((["-i", str(p)] for p in seq), [])
f, prev, off = "", "[0:v]", 0.0
for i in range(1, len(seq)):
    off += durs[i - 1] - XF
    f += f"{prev}[{i}:v]xfade=transition=fade:duration={XF}:offset={off:.3f}[x{i}];"
    prev = f"[x{i}]"
f += (f"color=c=0xff8a5c:s={W}x4:r={FPS}[bar];color=c=0x1a1b24:s={W}x4:r={FPS}[track];"
      f"{prev}[track]overlay=0:{H - 4}:shortest=1[t];[t][bar]overlay=x='-w+w*t/{total:.3f}':y={H - 4}:shortest=1,format=yuv420p[v]")
final = DEMO / "Human_Archive_BD_Agent_demo.mp4"
ff(*inputs, "-filter_complex", f, "-map", "[v]", "-t", f"{total:.3f}", *ENC[:-4], "-crf", "20", "-preset", "medium",
   "-movflags", "+faststart", str(final))
print(final, f"{duration(final):.1f}s", [f"{d:.1f}" for d in durs])
