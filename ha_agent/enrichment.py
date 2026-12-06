"""Step 4 - Enrichment: read the company website, then ask the LLM for
sub-type, sites, worker estimate (with method), recordable tasks and the
rubric score. The LLM sees only real evidence and must not invent facts."""

import re

import requests
from bs4 import BeautifulSoup

from .costs import STATS
from .llm import ask_json
from . import utils as u

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PAGES = ("", "/about", "/about-us", "/contact", "/contact-us", "/team", "/our-team")
_SITE = {}


def fetch_page(url):
    try:
        STATS.add("website_pages")
        r = requests.get(url, headers=u.HEADERS, timeout=12)
        if r.status_code != 200 or "html" not in r.headers.get("Content-Type", "html"):
            return "", set()
        soup = BeautifulSoup(r.text, "html.parser")
        mails = set(EMAIL_RE.findall(r.text)) | {
            a["href"][7:].split("?")[0] for a in soup.select('a[href^="mailto:"]')}
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return soup.get_text(" ", strip=True), mails
    except Exception:
        return "", set()


def read_site(website):
    """Home + about/contact/team pages, once per site. -> (text, emails)."""
    if not website:
        return "", []
    if website not in _SITE:
        base = website.rstrip("/")
        text, mails = fetch_page(base)
        if text:
            for p in PAGES[1:]:
                t, m = fetch_page(base + p)
                text += " " + t
                mails |= m
        stem = u.domain_of(website).split(".")[0]
        emails = sorted({m.lower() for m in mails
                         if stem and stem in m.lower()
                         and not m.lower().endswith((".png", ".jpg", ".gif", ".webp", ".svg"))})
        _SITE[website] = (re.sub(r"\s+", " ", text)[:8000], emails)
    return _SITE[website]


ASSESS_SYS = """
You assess businesses for Human Archive. Human Archive records first-person
video (cap/wrist camera) of skilled hands-on work to train AI and robots.
A deployment is a 1-2 day visit; workers do their normal jobs; the business
keeps operating and is paid for recorded hours.

RUBRIC for fit_score (0-100):
1. Skilled hands-on work with tools (not desk work, not simple picking/packing).
2. Real workers doing real jobs (not trainees, not staged).
3. Enough people and work: chains / multi-branch businesses score higher.
4. Fast yes: an owner or manager who can decide this week beats a corporate.
Shops that only SELL products (no repair/service work) score below 30.

Use ONLY the evidence given. Never invent people, numbers or facts. When
evidence is thin (map listing only), keep estimates modest and say so.

workers_estimate: number of hands-on workers across all sites.
workers_basis: HOW you estimated it, e.g. "website lists 12 technicians",
"3 branches x ~4 technicians typical for a mobile repair shop",
"single small shop, typical 2-3 technicians (map listing only)".

Reply with JSON only:
{
 "official_name": "string",
 "business_type": "specific sub-type, e.g. 'mobile repair chain', 'two-wheeler service centre'",
 "services": ["..."],
 "fit_score": 0,
 "workers_estimate": 0,
 "workers_basis": "string",
 "tasks": ["2-3 real recordable tasks"],
 "why": "1-2 lines: why this business is a good (or poor) target",
 "decision_speed": "fast | medium | slow",
 "locations_claimed_on_site": 1,
 "named_people": [{"name": "string", "title": "string"}]
}
named_people: ONLY people whose full name appears verbatim in the website text.
"""


def assess(company, cfg):
    site_text = company.get("site_text", "")
    evidence = (
        f"Industry: {cfg.get('label')}\n"
        f"Target kinds of places: {cfg.get('targets', '')}\n"
        f"Example tasks: {cfg.get('tasks_hint', '')}\n\n"
        f"Business name: {company['name']}\n"
        f"Category: {company.get('category', '')}\n"
        f"City: {company['city']}\n"
        f"Listing details: {company.get('snippet', '')}\n"
        f"Verification: {company.get('verification_status', '')}\n"
        f"Website text:\n{site_text[:6000] or '(no website)'}"
    )
    a = ask_json(ASSESS_SYS, evidence)
    a["named_people"] = [p for p in a.get("named_people") or []
                         if isinstance(p, dict) and p.get("name") and p["name"] in site_text]
    a["tasks"] = [str(t) for t in (a.get("tasks") or [])][:3]
    a["services"] = [str(s) for s in a.get("services") or []]
    a["fit_score"] = max(0, min(100, u.as_int(a.get("fit_score"))))
    a["workers_estimate"] = u.as_int(a.get("workers_estimate"))
    official = str(a.get("official_name") or "")
    if official and site_text and official.lower() in site_text.lower():
        company["name"] = official
    company["sites"] = max(u.as_int(company.get("brand_locations"), 1),
                           u.as_int(a.get("locations_claimed_on_site"), 1), 1)
    company["assessment"] = a
    return company
