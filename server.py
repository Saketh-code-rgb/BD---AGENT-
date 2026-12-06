"""Human Archive BD Agent - web app backend (FastAPI).

Start:  start_app.bat   (or: python server.py)  ->  http://127.0.0.1:8000
Local only (binds 127.0.0.1). The UI sends in TEST MODE only:
emails go to TEST_EMAIL, LinkedIn DMs to TEST_LINKEDIN_URL.
"""

import contextlib
import datetime as dt
import io
import os
import random
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from ha_agent import config, utils as u  # noqa: E402
from ha_agent.sheets import SHEET_COLUMNS, sheet_rows, write_outputs, first_channel, export_google_sheet  # noqa: E402
from ha_agent.sending import SEND_LOG  # noqa: E402
from ha_agent.linkedin import LI_LOG  # noqa: E402
from ha_agent.verification import CHECKS  # noqa: E402

DEFAULT_INDUSTRY = os.getenv("UI_INDUSTRY", "Repair and Servicing")
app = FastAPI(title="Human Archive BD Agent")
LOCK = threading.Lock()
JOB = {"running": False, "industry": "", "city": "", "count": 0, "log": "", "error": "",
       "started": "", "finished": "", "cancelling": False}


def path_for(city, industry=None):
    key, _ = config.resolve_industry(industry or DEFAULT_INDUSTRY)
    return config.run_dir(key, city)


def _safe(fn):
    try:
        return fn()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))


# ------------------------------------------------------------------ meta / health
@app.get("/api/meta")
def meta():
    mk = config.markets()
    return {
        "industries": [{"key": k, "label": c.get("label", k), "targets": c.get("targets", "")}
                       for k, c in config.industries().items()],
        "default_industry": config.resolve_industry(DEFAULT_INDUSTRY)[1]["label"],
        "markets": [{"label": m.get("label", k), "cities": m.get("cities", [])} for k, m in mk.items()],
        "test_email": config.env("TEST_EMAIL"), "test_linkedin": bool(config.env("TEST_LINKEDIN_URL")),
        "live": config.is_live_allowed(), "sender": config.env("SENDER_NAME"),
        "followup_days": config.env("FOLLOWUP_DAYS", "3,7"), "checks": CHECKS,
    }


def _today_counts():
    today = dt.date.today().isoformat()
    sends, dms = u.load(SEND_LOG, {}), u.load(LI_LOG, {})
    emails = sum(1 for r in sends.values() for t in r.get("times", [r.get("last", "")]) if str(t).startswith(today))
    li = sum(1 for r in dms.values() if str(r.get("time", "")).startswith(today))
    return emails, li


@app.get("/api/health")
def health(deep: bool = False):
    from ha_agent import search
    e = config.env
    try:
        import playwright  # noqa: F401
        pw = True
    except ImportError:
        pw = False
    items = [
        {"name": "Gemini (LLM)", "ok": bool(e("GEMINI_API_KEY")), "detail": e("GEMINI_MODEL", "gemini"),
         "unlocks": "assessment, ranking reasons, email/DM drafts", "required": True},
        {"name": "Gmail SMTP / IMAP", "ok": bool(e("SMTP_USER") and e("SMTP_PASS")), "detail": e("SMTP_USER"),
         "unlocks": "test emails, follow-ups, reply & bounce detection", "required": True},
        {"name": "Google Maps (Places API)", "ok": bool(e("GOOGLE_MAPS_API_KEY")), "detail": "",
         "unlocks": "more businesses + live-listing verification", "required": False},
        {"name": "Serper web search", "ok": search.available() and search.provider() in ("serper", "brave"),
         "detail": search.provider(), "unlocks": "decision-makers on LinkedIn", "required": False},
        {"name": "Hunter.io", "ok": bool(e("HUNTER_API_KEY")), "detail": "",
         "unlocks": "named contacts + emails from company domains", "required": False},
        {"name": "LinkedIn (Playwright)", "ok": pw and bool(e("TEST_LINKEDIN_URL")), "detail": "your browser session",
         "unlocks": "test DMs (you click Send)", "required": False},
        {"name": "Google Sheets", "ok": bool(os.path.isfile(config.env_path("GOOGLE_SERVICE_ACCOUNT_FILE", "keys/google-service-account.json")) and e("GOOGLE_SHEET_ID")), "detail": "",
         "unlocks": "one-click sheet upload (CSV always available)", "required": False},
    ]
    if deep:
        from ha_agent import sending, llm
        try:
            sending.check_login()
            items[1]["detail"] += " · login OK"
        except Exception as ex:
            items[1]["ok"], items[1]["detail"] = False, f"login failed: {str(ex)[:80]}"
        try:
            ok = e("GEMINI_MODEL", llm.DEFAULT_MODEL) in llm.list_models()
            items[0]["ok"] = items[0]["ok"] and ok
            items[0]["detail"] += " · available" if ok else " · model NOT available"
        except Exception as ex:
            items[0]["ok"], items[0]["detail"] = False, str(ex)[:80]
    emails, li = _today_counts()
    return {"items": items, "safety": {
        "mode": "LIVE enabled" if config.is_live_allowed() else "Test mode",
        "test_email": e("TEST_EMAIL"), "daily_email_cap": config.env_int("DAILY_EMAIL_CAP", 25),
        "emails_today": emails, "linkedin_cap": config.env_int("LINKEDIN_DAILY_CAP", 20), "dms_today": li,
        "linkedin_auto_send": config.env_bool("LINKEDIN_AUTO_SEND", False),
        "followup_days": e("FOLLOWUP_DAYS", "3,7"), "verify_policy": e("VERIFY_POLICY", "standard"),
        "llm_pause": e("LLM_PAUSE", "6")}}


# ------------------------------------------------------------------ runs
@app.get("/api/runs")
def runs():
    out = []
    labels = {k: c.get("label", k) for k, c in config.industries().items()}
    for p in config.RUNS.glob("*__*"):
        log = u.load(p / "run_log.json", {})
        if not log:
            continue
        key = p.name.split("__")[0]
        review = u.load(p / "review.json", {})
        out.append({"industry": labels.get(key, log.get("industry")), "city": log.get("location"),
                    "time": log.get("time"), "leads": log.get("final_leads"), "verified": log.get("verified"),
                    "dropped": log.get("dropped"), "raw": log.get("raw_places"),
                    "seconds": log.get("seconds_total"), "cost": (log.get("estimated_cost_usd") or {}).get("total_usd"),
                    "reused": log.get("reused_from_cache", 0), "errors": log.get("errors", 0),
                    "checked": sum(1 for r in review.values() if r.get("checked")),
                    "history": len(list((p / "history").glob("*"))) if (p / "history").exists() else 0})
    out.sort(key=lambda r: r["time"] or "", reverse=True)
    hist = config.DATA / "runs_history.csv"
    history = pd.read_csv(hist).fillna("").to_dict("records")[::-1] if hist.exists() else []
    return {"runs": out, "history": history[:40]}


# ------------------------------------------------------------------ leads
def lead_view(c, sends, dms, review):
    a, k = c.get("assessment") or {}, c.get("contact") or {}
    s, d, r = sends.get(c["lead_id"]), dms.get(c["lead_id"]), review.get(c["lead_id"], {})
    return {
        "id": c["lead_id"], "rank": c.get("rank"), "priority": c.get("priority"), "name": c["name"],
        "type": a.get("business_type", c.get("category", "")), "city": c["city"], "sites": c.get("sites", 1),
        "branch_cities": c.get("branch_cities", []),
        "lat": c.get("latitude"), "lon": c.get("longitude"),
        "address": c.get("address", ""), "website": c.get("website", ""), "maps": c.get("maps_link", ""),
        "phone": u.pretty_phone(c.get("phones_all") or c.get("phone")), "emails": c.get("emails", []),
        "workers": a.get("workers_estimate", 0), "workers_basis": a.get("workers_basis", ""),
        "tasks": a.get("tasks", []), "why": a.get("why", ""), "fit": a.get("fit_score", 0),
        "decision": a.get("decision_speed", ""), "score": c.get("lead_score", 0),
        "breakdown": c.get("score_breakdown", {}), "qualification": c.get("qualification", ""),
        "contact": k, "backup": c.get("backup"), "channel": first_channel(c),
        "source": c.get("source", ""), "source_url": c.get("source_url", ""),
        "verification": c.get("verification_status", ""), "confidence": c.get("verification_confidence", ""),
        "notes": c.get("verification_notes", ""), "checks": c.get("checks", {}),
        "messages": c.get("messages") or {},
        "email_status": ({"status": s["status"], "to": s["to"], "test": s.get("test"), "touches": s["touches"],
                          "last": s["last"]} if s else None),
        "dm_status": ({"status": d["status"], "to": d["to"], "test": d.get("test"), "time": d["time"]} if d else None),
        "checked": bool(r.get("checked")), "edited": r.get("edited", ""),
    }


@app.get("/api/leads")
def leads(city: str, industry: str = ""):
    p = path_for(city, industry)
    comp = u.load(p / "companies.json", [])
    sends, dms, review = u.load(SEND_LOG, {}), u.load(LI_LOG, {}), u.load(p / "review.json", {})
    return {"summary": u.load(p / "run_log.json", {}),
            "leads": [lead_view(c, sends, dms, review) for c in comp],
            "has_verification": (p / "verification_report.csv").exists()}


@app.get("/api/verification")
def verification(city: str, industry: str = ""):
    f = path_for(city, industry) / "verification_report.csv"
    if not f.exists():
        return {"rows": []}
    return {"rows": pd.read_csv(f, dtype=str).fillna("").to_dict("records")}


def _load(city, lead_id, industry=""):
    p = path_for(city, industry)
    comp = u.load(p / "companies.json", [])
    c = next((x for x in comp if x["lead_id"] == lead_id), None)
    if not c:
        raise HTTPException(404, "Lead not found")
    return p, comp, c


class Draft(BaseModel):
    city: str
    lead_id: str
    subject: str
    email: str
    linkedin: str
    industry: str = ""


@app.post("/api/draft")
def save_draft(d: Draft):
    p, comp, c = _load(d.city, d.lead_id, d.industry)
    m = c.get("messages") or {}
    new = {"subject": u.strip_links(d.subject), "email": u.strip_links(d.email),
           "linkedin": u.strip_links(d.linkedin)[:600]}
    changed = [lbl for key, lbl in (("subject", "subject"), ("email", "email"), ("linkedin", "LinkedIn DM"))
               if (m.get(key) or "") != new[key]]
    if changed:
        c["messages"] = {**m, **new}
        u.save(p / "companies.json", comp)
        review = u.load(p / "review.json", {})
        prev = set(filter(None, str(review.get(d.lead_id, {}).get("edited", "")).replace("rewrote ", "").split(", ")))
        review.setdefault(d.lead_id, {})["edited"] = "rewrote " + ", ".join(sorted(prev | set(changed)))
        u.save(p / "review.json", review)
        write_outputs(p, comp, [])
    return {"changed": changed}


class Check(BaseModel):
    city: str
    lead_id: str
    checked: bool
    industry: str = ""


@app.post("/api/check")
def set_checked(b: Check):
    p, comp, _ = _load(b.city, b.lead_id, b.industry)
    review = u.load(p / "review.json", {})
    review.setdefault(b.lead_id, {})["checked"] = b.checked
    u.save(p / "review.json", review)
    write_outputs(p, comp, [])
    return {"ok": True}


class Lead(BaseModel):
    city: str
    lead_id: str
    industry: str = ""


@app.post("/api/send_email")
def send_email(b: Lead):
    from ha_agent.sending import send_one
    p, _, _ = _load(b.city, b.lead_id, b.industry)
    return {"to": _safe(lambda: send_one(p, b.lead_id, live=False))}  # UI = test mode only


class Bulk(BaseModel):
    city: str
    lead_ids: list[str]
    industry: str = ""


@app.post("/api/send_bulk")
def send_bulk(b: Bulk):
    from ha_agent.sending import send_one
    p = path_for(b.city, b.industry)
    results = []
    for i, lid in enumerate(b.lead_ids[:30]):
        try:
            results.append({"id": lid, "ok": True, "to": send_one(p, lid, live=False)})
        except Exception as e:
            results.append({"id": lid, "ok": False, "error": str(e)})
            if "cap" in str(e):
                break
        if i < len(b.lead_ids) - 1:
            time.sleep(random.uniform(1.5, 3.5))
    return {"results": results}


@app.post("/api/send_dm")
def send_dm(b: Lead):
    from ha_agent.linkedin import send_dm as dm
    p, _, _ = _load(b.city, b.lead_id, b.industry)
    target, status = _safe(lambda: dm(p, b.lead_id, live=False))
    return {"to": target, "status": status}


@app.post("/api/followups")
def followups():
    from ha_agent.followups import process_followups
    out = _safe(lambda: process_followups(live=False))
    return {"actions": [{"name": n, "what": w} for n, w in out]}


@app.get("/api/outreach")
def outreach():
    sends, dms = u.load(SEND_LOG, {}), u.load(LI_LOG, {})
    days = [int(x) for x in config.env("FOLLOWUP_DAYS", "3,7").split(",")]
    emails = []
    for lid, s in sends.items():
        nxt = ""
        if s.get("status") == "active" and s.get("touches", 1) < 3:
            wait = days[min(s["touches"] - 1, len(days) - 1)]
            nxt = (dt.datetime.fromisoformat(s["last"]) + dt.timedelta(days=wait)).isoformat(timespec="minutes")
        emails.append({"id": lid, "name": s.get("name"), "run": s.get("run"), "to": s.get("to"),
                       "intended": s.get("intended_to"), "test": s.get("test"), "subject": s.get("subject"),
                       "touches": s.get("touches"), "status": s.get("status"), "first": s.get("first"),
                       "last": s.get("last"), "next": nxt})
    emails.sort(key=lambda r: r["last"] or "", reverse=True)
    li = [{"id": k, **v} for k, v in dms.items()]
    li.sort(key=lambda r: r.get("time", ""), reverse=True)
    e_today, d_today = _today_counts()
    return {"emails": emails, "dms": li, "emails_today": e_today, "dms_today": d_today,
            "email_cap": config.env_int("DAILY_EMAIL_CAP", 25), "dm_cap": config.env_int("LINKEDIN_DAILY_CAP", 20),
            "followup_days": days}


@app.get("/api/download")
def download(city: str, kind: str = "sheet", industry: str = ""):
    p = path_for(city, industry)
    if kind == "sheet":
        comp = u.load(p / "companies.json", [])
        csv = u.df(sheet_rows(comp, u.load(p / "review.json", {}))).reindex(columns=SHEET_COLUMNS).to_csv(index=False)
        return Response(csv.encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="leads_{config.slug(city)}.csv"'})
    files = {"verification": "verification_report.csv", "tracker": "tracker_full.csv", "report": "report.md"}
    f = p / files.get(kind, "_none_")
    if kind not in files or not f.exists():
        raise HTTPException(404, "Not available yet")
    return FileResponse(f, filename=f"{kind}_{config.slug(city)}{f.suffix}")


class SheetReq(BaseModel):
    city: str
    industry: str = ""


@app.post("/api/google_sheet")
def google_sheet(b: SheetReq):
    p = path_for(b.city, b.industry)
    comp = u.load(p / "companies.json", [])
    _, cfg = config.resolve_industry(b.industry or DEFAULT_INDUSTRY)
    url = _safe(lambda: export_google_sheet(p, comp, f"{cfg['label']} - {b.city}"))
    if not url:
        configured = os.path.isfile(config.env_path("GOOGLE_SERVICE_ACCOUNT_FILE", "keys/google-service-account.json")) and config.env("GOOGLE_SHEET_ID")
        raise HTTPException(400, ("Google Sheets refused the upload - share the sheet with the service-account email as Editor. "
                                  if configured else "Google Sheets is not configured (keys/google-service-account.json + GOOGLE_SHEET_ID). ")
                                 + "You can always download the CSV and use File > Import in Google Sheets.")
    return {"url": url}


# ------------------------------------------------------------------ run jobs
class RunReq(BaseModel):
    city: str
    count: int = 10
    industry: str = ""
    use_web: bool = True      # web-search discovery
    use_places: bool = True   # Google Maps discovery/verification


class _Tee(io.TextIOBase):
    def write(self, s):
        JOB["log"] = (JOB["log"] + s)[-20000:]
        try:
            sys.__stdout__.write(s)
        except Exception:
            pass
        return len(s)


def _worker(industry, city, count, use_web=True, use_places=True):
    from ha_agent.pipeline import run
    try:
        with contextlib.redirect_stdout(_Tee()):
            run(industry, city, count, use_web=use_web, use_places=use_places, log=print)
    except Exception as e:
        JOB["error"] = str(e)
        if "Stopped by user" not in str(e):
            JOB["log"] += "\n" + traceback.format_exc()[-1500:]
    finally:
        JOB.update(running=False, cancelling=False, finished=u.now())


@app.post("/api/run")
def start_run(r: RunReq):
    industry = r.industry or DEFAULT_INDUSTRY
    with LOCK:
        if JOB["running"]:
            raise HTTPException(409, f"A search for {JOB['city']} is already running.")
        if not 1 <= r.count <= 50 or not r.city.strip():
            raise HTTPException(400, "Choose a city and 1-50 leads.")
        config.resolve_industry(industry)
        JOB.update(running=True, industry=industry, city=r.city.strip(), count=r.count, log="", error="",
                   started=u.now(), finished="", cancelling=False)
        threading.Thread(target=_worker, args=(industry, r.city.strip(), r.count, r.use_web, r.use_places), daemon=True).start()
    return {"ok": True}


@app.post("/api/run/cancel")
def cancel_run():
    from ha_agent.pipeline import CANCEL
    if not JOB["running"]:
        raise HTTPException(400, "Nothing is running.")
    CANCEL.set()
    JOB["cancelling"] = True
    return {"ok": True}


@app.get("/api/run/status")
def run_status():
    partial = u.load(path_for(JOB["city"], JOB["industry"]) / "partial.json", {}) if JOB["city"] else {}
    return {**{k: JOB[k] for k in ("running", "industry", "city", "count", "error", "started", "finished", "cancelling")},
            "log": JOB["log"][-6000:], "partial": partial}


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")

if __name__ == "__main__":
    import uvicorn
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:8000")).start()
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
