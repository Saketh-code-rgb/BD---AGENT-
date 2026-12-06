"""Shared helpers for demo recordings."""
import json, time, urllib.request

BASE = "http://127.0.0.1:8000"
OUT = "C:/Users/Salim/Downloads/Human_Archive_BD_Agent/demo/parts"
CAP = """
(t) => {
  let d = document.getElementById('__cap');
  if (!d) { d = document.createElement('div'); d.id='__cap';
    d.style.cssText='position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:99999;'+
    'background:rgba(8,10,20,.9);color:#fff;font:600 19px/1.35 Segoe UI,Inter,system-ui,sans-serif;padding:12px 22px;'+
    'border-radius:14px;border:1px solid rgba(255,150,110,.45);box-shadow:0 10px 40px rgba(0,0,0,.6);'+
    'max-width:82%;text-align:center;transition:opacity .3s;pointer-events:none';
    document.body.appendChild(d); }
  d.style.opacity = t ? 1 : 0; if (t) d.textContent = t;
}"""


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read())


def scroll_to(pg, target, steps=30):
    y = target if isinstance(target, (int, float)) else pg.evaluate(
        f"(() => {{ const e = document.querySelector('{target}'); return e ? e.getBoundingClientRect().top + window.scrollY - 90 : window.scrollY; }})()")
    cur = pg.evaluate("window.scrollY")
    for i in range(1, steps + 1):
        pg.evaluate(f"window.scrollTo(0, {cur + (y - cur) * i / steps})"); pg.wait_for_timeout(30)
