"""The whole pipeline for one industry + location.

discover (per city) -> cheap pre-rank -> verify -> assess (LLM) -> contacts
-> score, round-robin across cities until enough good leads, then global
rank, keep the top N, draft outreach, write the sheet + reports.
Nothing is sent here - sending is a separate, human-triggered step.
"""

import math
import threading
import time

from . import config, utils as u
from .costs import STATS
from .discovery import discover, merge_and_dedupe, city_bbox
from .verification import verify
from .enrichment import assess
from .contacts import find_contacts
from .ranking import score, rank_all, priority_key
from .outreach import draft
from .sheets import write_outputs, export_google_sheet, first_channel


# PIN-code prefixes for the Indian markets in industries.yaml (address check).
PIN_PREFIX = {"110": "Delhi", "122": "Gurugram", "121": "Faridabad", "2013": "Noida",
              "2010": "Ghaziabad", "2012": "Ghaziabad", "500": "Hyderabad", "501": "Hyderabad"}
CITY_WORDS = {"gurgaon": "Gurugram", "new delhi": "Delhi"}


def _assign_city(c, cities, centres):
    """Which market city is this place really in? Address words, then PIN
    code, then nearest city centre."""
    addr = f" {c.get('address', '')} ".lower()
    for city in cities:
        if city.lower() in addr:
            return city
    for word, city in CITY_WORDS.items():
        if word in addr and city in cities:
            return city
    import re
    for pin in re.findall(r"(?<!\d)(\d{6})(?!\d)", addr):
        for pre in sorted(PIN_PREFIX, key=len, reverse=True):
            if pin.startswith(pre) and PIN_PREFIX[pre] in cities:
                return PIN_PREFIX[pre]
    if c.get("latitude") and centres:
        return min(centres, key=lambda k: u.distance_m(c["latitude"], c["longitude"],
                                                        centres[k]["lat"], centres[k]["lon"]))
    return c["city"]


def _progress(run_path, stage, done, target, found, note=""):
    u.save(run_path / "partial.json", {
        "time": u.now(), "stage": stage, "done": done, "target": target, "note": note,
        "rows": [{"company": c["name"], "city": c["city"], "fit": c["assessment"]["fit_score"],
                  "score": c.get("lead_score", ""), "type": c["assessment"].get("business_type", ""),
                  "verification": c["verification_status"]} for c in found[-200:]]})


CANCEL = threading.Event()  # set by the UI's Stop button


class Cancelled(RuntimeError):
    pass


def _check_cancel():
    if CANCEL.is_set():
        raise Cancelled("Stopped by user - checked leads are cached, re-run to continue.")


def run(industry, location, count=50, use_web=True, use_places=True, to_sheets=False,
        country="India", fresh=False, log=print):
    CANCEL.clear()
    STATS.reset()
    u.ERRORS.clear()
    key, cfg = config.resolve_industry(industry)
    cities = config.resolve_cities(location)
    run_path = config.run_dir(key, location)
    cache = {} if fresh else u.load(run_path / "cache.json", {})
    min_fit = u.as_int(cfg["scoring"].get("min_fit", 30), 30)
    log(f"== {cfg['label']} | {location} ({', '.join(cities)}) | target {count} leads ==")
    log(f"   output folder: {run_path}")

    # 1) discovery, per city
    pools, raw_all, cand_all, dupes_all = {}, [], [], 0
    tag_order = [str(t) for t in cfg.get("osm_tags") or []]
    with STATS.stage("discovery"):
        for city in cities:
            _check_cancel()
            log(f"-- Discovering in {city}")
            _progress(run_path, f"discovering {city}", 0, count, [])
            try:
                raw, cands, dupes = discover(cfg, city, country, use_web, use_places)
            except Exception as e:
                u.log_error("discovery", city, e)
                log(f"   {city} skipped: {e}")
                continue
            raw_all += raw
            cand_all += cands
            dupes_all += dupes
    # City search areas overlap (Delhi's box covers parts of Noida/Faridabad):
    # de-duplicate across ALL cities, then give each place its nearest city.
    if len(cities) > 1 and cand_all:
        before = len(cand_all)
        seen, uniq = set(), []
        for c in cand_all:
            if c["source_id"] not in seen:
                seen.add(c["source_id"])
                uniq.append(c)
        cand_all, extra = merge_and_dedupe(uniq)
        dupes_all += before - len(cand_all)
        centres = {}
        for city in cities:
            try:
                centres[city] = city_bbox(city, country)
            except Exception:
                pass
        for c in cand_all:
            c["city"] = _assign_city(c, cities, centres)
        log(f"   {before} candidates across cities -> {len(cand_all)} unique")
    for c in cand_all:
        pools.setdefault(c["city"], []).append(c)
    for city in pools:
        pools[city].sort(key=lambda c: priority_key(c, tag_order), reverse=True)
    u.write_csv(u.df(raw_all), run_path / "raw_discovery.csv")
    u.write_csv(u.df([{k: v for k, v in c.items() if k != "phones_all"} for c in cand_all]),
                run_path / "candidates.csv")
    if not cand_all:
        raise RuntimeError("No businesses found - check the city name / internet (see logs/errors.log).")

    # 2) verify -> assess -> contacts -> score, round-robin over cities
    want_good = math.ceil(count * 1.2)
    max_assess = count * 3
    checked, good, assessed, reused = [], [], 0, 0
    queues = {c: list(p) for c, p in pools.items()}
    # One row per COMPANY: branches of the same business (same distinctive
    # name) are counted in "sites", not listed as separate leads.
    company_key = lambda c: c["lead_id"] if u.is_generic_name(c["name"]) else u.norm_name(c["name"])
    branch_cities = {}
    for c in cand_all:
        branch_cities.setdefault(company_key(c), set()).add(c["city"])
    done_companies = set()
    log(f"-- Verifying and assessing (stop at {want_good} good leads or {max_assess} LLM checks)")
    while queues and len(good) < want_good and assessed < max_assess:
        for city in list(queues):
            if not queues[city]:
                del queues[city]
                continue
            _check_cancel()
            c = queues[city].pop(0)
            key = company_key(c)
            if key in done_companies:
                continue  # another branch of a company already handled
            cached = cache.get(c["lead_id"])
            try:
                if cached:
                    reused += 1
                    if cached.get("city") != c["city"]:  # nearest-city fix: redo the draft
                        cached.pop("messages", None)
                    cached.update(city=c["city"], brand_locations=c.get("brand_locations", 1),
                                  maps_link=c.get("maps_link", cached.get("maps_link")))
                    if cached.get("assessment"):
                        cached["sites"] = max(u.as_int(cached.get("brand_locations"), 1), u.as_int(
                            cached["assessment"].get("locations_claimed_on_site"), 1), 1)
                    c = cached
                else:
                    with STATS.stage("verification"):
                        verify(c)
                    if c["verified"]:
                        with STATS.stage("enrichment"):
                            assess(c, cfg)
                        with STATS.stage("contacts"):
                            find_contacts(c)
                        assessed += 1
                    c.pop("site_text", None)
                    cache[c["lead_id"]] = c
            except Exception as e:
                u.log_error("assess", c["name"], e)
                log(f"   ! {c['name']}: {e}")
                continue
            checked.append(c)
            if not c.get("verified"):
                continue
            done_companies.add(key)
            c["branch_cities"] = sorted(branch_cities.get(key, {c["city"]}))
            score(c, cfg)
            if c["assessment"]["fit_score"] >= min_fit:
                good.append(c)
            log(f"   [{len(good):>3}/{want_good}] {c['name'][:40]:40} {city:10} fit {c['assessment']['fit_score']:>3}"
                f"  score {c['lead_score']:>5}  {c['verification_status'][:28]}")
            if assessed % 5 == 0:
                u.save(run_path / "cache.json", cache)
            _progress(run_path, "assessing", len(good), want_good, [x for x in checked if x.get("verified")])
            if len(good) >= want_good or assessed >= max_assess:
                break
    u.save(run_path / "cache.json", cache)

    kept = [c for c in checked if c.get("verified")]
    for c in kept:
        score(c, cfg)
    ranked = rank_all([c for c in kept if c["qualification"] != "Not qualified (low fit)"])
    if len(ranked) < count:  # not enough good ones: fill with the best of the rest, clearly marked
        rest = rank_all([c for c in kept if c["qualification"] == "Not qualified (low fit)"])
        ranked += rest[:count - len(ranked)]
    final = rank_all(ranked[:count])
    for c in final:
        c["in_final"] = True

    # 3) drafts for the final list only
    log(f"-- Writing outreach drafts for {len(final)} leads")
    with STATS.stage("outreach"):
        for i, c in enumerate(final, 1):
            if CANCEL.is_set():
                u.save(run_path / "cache.json", cache)
                _check_cancel()
            if (cache.get(c["lead_id"]) or {}).get("messages") and not fresh:
                c["messages"] = cache[c["lead_id"]]["messages"]
                continue
            try:
                draft(c)
                cache[c["lead_id"]]["messages"] = c["messages"]
            except Exception as e:
                u.log_error("outreach", c["name"], e)
                c["messages"] = {}
            _progress(run_path, f"drafting {i}/{len(final)}", len(good), want_good, final)
    u.save(run_path / "cache.json", cache)
    _archive_previous(run_path)
    u.save(run_path / "companies.json", final)

    # 4) outputs
    files = write_outputs(run_path, final, checked)
    sheet_url = export_google_sheet(run_path, final, f"{cfg['label']} - {location}") if to_sheets else None
    stats = STATS.summary()
    summary = {
        "time": u.now(), "industry": cfg["label"], "location": location, "cities": cities,
        "requested": count, "raw_places": len(raw_all), "candidates": len(cand_all),
        "duplicates_removed": dupes_all, "checked": len(checked), "verified": len(kept),
        "dropped": len(checked) - len(kept), "llm_assessed": assessed, "reused_from_cache": reused, "good_fit": len(good),
        "final_leads": len(final), "errors": len(u.ERRORS), "sheet_url": sheet_url,
        "verify_policy": config.env("VERIFY_POLICY", "standard"),
        **stats,
    }
    summary["cost_per_lead_usd"] = round(stats["estimated_cost_usd"]["total_usd"] / max(len(final), 1), 5)
    u.save(run_path / "run_log.json", summary | {"error_list": u.ERRORS})
    _write_report(run_path, summary, final, checked)
    hist = config.DATA / "runs_history.csv"
    row = {k: summary[k] for k in ("time", "industry", "location", "requested", "final_leads",
                                   "verified", "dropped", "errors", "seconds_total")}
    row["cost_usd"] = summary["estimated_cost_usd"]["total_usd"]
    import pandas as pd
    old = pd.read_csv(hist) if hist.exists() else pd.DataFrame()
    u.write_csv(pd.concat([old, pd.DataFrame([row])], ignore_index=True), hist)
    (run_path / "partial.json").unlink(missing_ok=True)

    log(f"== Done: {len(final)} leads in {summary['seconds_total'] / 60:.1f} min, "
        f"est. cost ${summary['estimated_cost_usd']['total_usd']:.4f} "
        f"(${summary['cost_per_lead_usd']:.5f}/lead), {len(u.ERRORS)} errors")
    log(f"   Sheet: {files['sheet']}")
    log(f"   Verification report: {files['verification']}")
    log(f"   Report: {run_path / 'report.md'}")
    return run_path, final, summary


def _archive_previous(run_path):
    """Keep the previous run's outputs (a smaller re-run must never wipe a
    bigger list): copies them to history/<time>_<N>leads/."""
    import shutil
    prev = u.load(run_path / "companies.json", [])
    if not prev:
        return
    stamp = str(u.load(run_path / "run_log.json", {}).get("time", u.now())).replace(":", "")[:15]
    dest = run_path / "history" / f"{stamp}_{len(prev)}leads"
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("companies.json", "sheet.csv", "tracker_full.csv", "verification_report.csv",
                 "run_log.json", "report.md"):
        if (run_path / name).exists():
            shutil.copy2(run_path / name, dest / name)


def _write_report(run_path, s, final, checked):
    from collections import Counter
    statuses = Counter(c.get("verification_status", "") for c in checked)
    channels = Counter(first_channel(c) for c in final)
    with_person = sum(1 for c in final if (c.get("contact") or {}).get("name"))
    lines = [
        f"# {s['industry']} - {s['location']}", "",
        f"Run: {s['time']}  |  Cities: {', '.join(s['cities'])}", "",
        "## Funnel", "",
        "| Step | Count |", "|---|---|",
        f"| Raw places found | {s['raw_places']} |",
        f"| Candidates after de-duplication | {s['candidates']} (removed {s['duplicates_removed']}) |",
        f"| Checked (verification) | {s['checked']} |",
        f"| Verified & kept | {s['verified']} |",
        f"| Dropped | {s['dropped']} |",
        f"| Assessed by LLM | {s['llm_assessed']} |",
        f"| Good fit (>= min fit) | {s['good_fit']} |",
        f"| Final ranked leads | {s['final_leads']} |",
        f"| With a named decision-maker | {with_person} |", "",
        "## Verification results", "",
        *[f"- {k}: {v}" for k, v in statuses.most_common()], "",
        "## First channel", "", *[f"- {k}: {v}" for k, v in channels.most_common()], "",
        "## Time and cost", "",
        f"- Total time: {s['seconds_total'] / 60:.1f} min; by stage (s): {s['seconds_by_stage']}",
        f"- API calls: {s['api_calls']}",
        f"- Gemini tokens: {s['gemini_tokens']}",
        f"- Estimated cost: {s['estimated_cost_usd']} (per lead ${s['cost_per_lead_usd']})", "",
        "## Top 10", "",
        "| Rank | Company | City | Score | Priority | Contact |", "|---|---|---|---|---|---|",
        *[f"| {c['rank']} | {c['name']} | {c['city']} | {c['lead_score']} | {c['priority']} | "
          f"{(c.get('contact') or {}).get('name') or '-'} |" for c in final[:10]], "",
        f"## Errors ({len(u.ERRORS)})", "",
        *[f"- [{e['stage']}] {e['subject']}: {e['error']}" for e in u.ERRORS[:50]],
    ]
    (run_path / "report.md").write_text("\n".join(lines), encoding="utf-8")
