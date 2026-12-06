"""Step 6 - Ranking: transparent score = sum of named parts (weights in
industries.yaml), qualification, global rank and High/Medium/Low priority."""

from . import utils as u

DEFAULTS = {"ai_fit": 1.0, "per_location": 2, "decision_fast": 10, "decision_medium": 3,
            "has_website": 5, "has_email": 5, "has_phone": 3, "named_contact": 5}


def score(company, cfg):
    s = cfg.get("scoring") or {}
    w = {**DEFAULTS, **(s.get("weights") or {})}
    a, contact = company["assessment"], company.get("contact", {})
    speed = str(a.get("decision_speed", "")).lower()
    parts = {
        "rubric_fit": round(a["fit_score"] * w["ai_fit"], 1),
        "sites": min(company["sites"], 10) * w["per_location"],
        "decides_fast": w["decision_fast"] if speed == "fast" else w["decision_medium"] if speed == "medium" else 0,
        "website": w["has_website"] if company.get("site_ok") else 0,
        "email": w["has_email"] if company.get("emails") else 0,
        "phone": w["has_phone"] if company.get("phone") else 0,
        "named_contact": w["named_contact"] if contact.get("name") else 0,
    }
    company["score_breakdown"] = parts
    company["lead_score"] = round(sum(parts.values()), 1)
    if a["fit_score"] < u.as_int(s.get("min_fit", 30), 30):
        company["qualification"] = "Not qualified (low fit)"
    elif company["lead_score"] >= u.as_int(s.get("qualify_min_score", 60), 60):
        company["qualification"] = "Qualified"
    else:
        company["qualification"] = "Needs review"
    return company


def rank_all(companies):
    """Sort best first; qualified leads always above unqualified ones."""
    companies.sort(key=lambda c: (c["qualification"].startswith("Not"), -c["lead_score"]))
    n = len(companies)
    for i, c in enumerate(companies, 1):
        c["rank"] = i
        c["priority"] = "High" if i <= max(1, round(n * 0.3)) else "Medium" if i <= round(n * 0.7) else "Low"
    return companies


REPAIR_HINTS = ("repair", "craft=", "service", "workshop", "shoemaker", "watchmaker")


def priority_key(company, tag_order):
    """Cheap pre-ranking (before any LLM call) so the budget goes to the
    most promising candidates: repair/craft categories first (shops that
    mostly SELL score low later), then chains, website, phone, YAML order."""
    tag = company.get("type_query", "")
    idx = tag_order.index(tag) if tag in tag_order else len(tag_order)
    hands_on = any(h in tag.lower() for h in REPAIR_HINTS) or any(
        h in company["name"].lower() for h in ("repair", "service", "servicing", "workshop", "garage", "care"))
    return (hands_on, company.get("brand_locations", 1) > 1, bool(company.get("website")),
            bool(company.get("phone") or company.get("osm_email")), -idx)
