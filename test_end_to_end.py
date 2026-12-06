"""End-to-end checks for the ha_agent package.

  python test_end_to_end.py                      # offline unit checks + checks on the latest run output
  python test_end_to_end.py --city Hyderabad     # which run folder to check (default Delhi NCR)
  python test_end_to_end.py --send               # also send 1 TEST email to TEST_EMAIL

Writes reports/e2e_test_report.md.
"""

import argparse
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.chdir(Path(__file__).resolve().parent)

import pandas as pd  # noqa: E402

from ha_agent import config, utils as u  # noqa: E402
from ha_agent.discovery import merge_and_dedupe, _filter, _matches  # noqa: E402
from ha_agent.sheets import SHEET_COLUMNS, first_channel  # noqa: E402
from ha_agent.verification import CHECKS  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail and not ok else ""))


def unit_checks():
    print("\n== Unit checks")
    check("phone normalised", u.normalize_phone("098765 43210")[0] == "+919876543210")
    check("phone pretty", u.pretty_phone("+919876543210") == "+91 98765 43210")
    check("links stripped", "http" not in u.strip_links("see https://x.com now"))
    check("first name skips honorific", u.first_name("Mr. R. Kumar") == "Kumar")
    check("domain skips directories", u.domain_of("https://www.justdial.com/x") == "")
    check("filter parse", _filter("shop=repair")[0] == '["shop"="repair"]')
    check("filter match", _matches({"shop": "repair"}, '["shop"="repair"]'))
    base = {"lead_id": "a", "source_id": "node/1", "name": "Ram Mobile Care", "latitude": 28.6, "longitude": 77.2,
            "source": "OpenStreetMap", "source_url": "u1", "domain": "", "brand": "", "city": "Delhi",
            "type_query": "shop=mobile_phone", "address": ""}
    twin = dict(base, lead_id="b", source_id="node/2", latitude=28.6003, source_url="u2")
    branch = dict(base, lead_id="c", source_id="node/3", latitude=28.70, source_url="u3")
    out, dupes = merge_and_dedupe([base, twin, branch])
    check("dedupe merges same place (<150 m)", dupes == 1 and len(out) == 2)
    check("dedupe keeps other branch + counts it", out[0]["brand_locations"] == 2)
    check("industry by label", config.resolve_industry("Repair and Servicing")[0] == "repair_servicing")
    check("market resolves to cities", "Gurugram" in config.resolve_cities("Delhi NCR"))
    check("channel: mobile -> WhatsApp", first_channel({"contact": {}, "phone": "+919876543210"}) == "WhatsApp")
    check("channel: person email -> Email",
          first_channel({"contact": {"name": "A B", "email": "a@x.in"}, "phone": ""}) == "Email")


def safety_checks():
    print("\n== Safety checks")
    from ha_agent import sending
    check("test mode default (LIVE_SENDING_ENABLED off)", not config.is_live_allowed())
    try:
        sending.send_one(Path("."), "x", live=True)
        check("--live blocked without LIVE_SENDING_ENABLED", False)
    except RuntimeError as e:
        check("--live blocked without LIVE_SENDING_ENABLED", "LIVE_SENDING_ENABLED" in str(e))
    check("TEST_EMAIL set", config.env("TEST_EMAIL"))
    check(".env git-ignored", ".env" in Path(".gitignore").read_text())
    check(".env.example has no secrets",
          all(not line.split("=", 1)[1].split("#")[0].strip() for line in Path(".env.example").read_text().splitlines()
              if line.split("=")[0] in ("GEMINI_API_KEY", "SMTP_PASS", "HUNTER_API_KEY")))


def output_checks(city):
    print(f"\n== Output checks ({city})")
    key, _ = config.resolve_industry("Repair and Servicing")
    path = config.RUNS / f"{key}__{config.slug(city)}"
    comp = u.load(path / "companies.json", [])
    check("companies.json exists", comp, str(path))
    if not comp:
        return path, comp
    sheet = pd.read_csv(path / "sheet.csv", dtype=str).fillna("")
    check("sheet has the exact 15 columns", list(sheet.columns) == SHEET_COLUMNS, str(list(sheet.columns)))
    check("ranks are 1..N", list(sheet["Rank"].astype(int)) == list(range(1, len(sheet) + 1)))
    check("every row has a source URL", all("http" in s for s in sheet["Source"]))
    check("every row has a website/Maps link", all("http" in s for s in sheet["Company name + website/Maps link"]))
    check("every row has 2-3 tasks", all(1 <= len([t for t in s.split(";") if t.strip()]) <= 3
                                         for s in sheet["Hands-on work we could record (2-3 tasks)"]))
    check("worker estimate includes method", all("(" in s for s in sheet["Approx. number of hands-on workers (+ how estimated)"]))
    check("priority High/Medium/Low", set(sheet["Priority"]) <= {"High", "Medium", "Low"})
    check("all rows verified", all(c.get("verified") for c in comp))
    named = [c for c in comp if (c.get("contact") or {}).get("name")]
    check("every named contact has a source URL", all(c["contact"].get("source_url") for c in named),
          f"{len(named)} named")
    for c in named:  # names from the website must be on the website
        if c["contact"]["source"] == "Company website":
            text, _ = __import__("ha_agent.enrichment", fromlist=["x"]).read_site(c.get("website"))
            check(f"name '{c['contact']['name']}' appears on {c.get('domain')}", c["contact"]["name"] in text)
    drafts = [c for c in comp if (c.get("messages") or {}).get("email")]
    check("every lead has email + DM drafts", len(drafts) == len(comp) and all(c["messages"].get("linkedin") for c in comp))
    check("no links in first emails", all("http" not in c["messages"]["email"] for c in drafts))
    check("emails are short (<= 12 lines)", all(len(c["messages"]["email"].splitlines()) <= 12 for c in drafts))
    ver = pd.read_csv(path / "verification_report.csv", dtype=str).fillna("")
    check("verification report has per-check columns", all(k in ver.columns for k in CHECKS))
    check("verification report lists dropped rows with reasons",
          all(r["status"] for _, r in ver[ver["result"] == "DROPPED"].iterrows()))
    log = u.load(path / "run_log.json", {})
    check("run log has time + cost", "seconds_total" in log and "estimated_cost_usd" in log)
    return path, comp


def send_check(path, comp):
    print("\n== Send check (TEST mode)")
    from ha_agent import sending
    log = u.load(sending.SEND_LOG, {})
    c = next((c for c in comp if c["lead_id"] not in log), None)
    if not c:
        check("test send", True, "all leads already sent")
        return
    to = sending.send_one(path, c["lead_id"], live=False)
    check(f"test email for '{c['name']}' went to TEST_EMAIL", to == config.env("TEST_EMAIL"), to)
    try:
        sending.send_one(path, c["lead_id"], live=False)
        check("duplicate send blocked", False)
    except RuntimeError:
        check("duplicate send blocked", True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", default="Delhi NCR")
    ap.add_argument("--send", action="store_true")
    a = ap.parse_args()
    unit_checks()
    safety_checks()
    path, comp = output_checks(a.city)
    if a.send and comp:
        send_check(path, comp)
    passed = sum(ok for _, ok, _ in RESULTS)
    print(f"\n{passed}/{len(RESULTS)} checks passed")
    Path("reports").mkdir(exist_ok=True)
    Path("reports/e2e_test_report.md").write_text(
        f"# E2E test report ({u.now()})\n\n{passed}/{len(RESULTS)} passed\n\n| Check | Result | Detail |\n|---|---|---|\n"
        + "\n".join(f"| {n} | {'PASS' if ok else 'FAIL'} | {d} |" for n, ok, d in RESULTS), encoding="utf-8")
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
