"""Step 5 - Contact finding. Every person comes with a source URL.
No names are guessed: if nobody is found, the field stays blank and is
flagged for manual research.

Sources, in order of trust:
  1. Hunter.io domain search (HUNTER_API_KEY)         - name, title, email
  2. Names printed on the company's own website       - name, title
  3. LinkedIn profiles found by web search (if available) - name, title, URL
"""

import re

import requests

from .config import env
from .costs import STATS
from .search import web_search, available as search_available
from . import utils as u

TITLES = ["founder", "owner", "co-founder", "proprietor", "managing director", "director",
          "ceo", "partner", "operations", "general manager", "regional manager",
          "branch manager", "head", "manager"]
GENERIC_INBOX = ("info", "contact", "hello", "support", "sales", "care", "enquiry",
                 "inquiry", "admin", "service", "help", "office", "mail", "booking")


def hunter(domain):
    if not env("HUNTER_API_KEY") or not domain:
        return []
    try:
        r = requests.get("https://api.hunter.io/v2/domain-search",
                         params={"domain": domain, "api_key": env("HUNTER_API_KEY"), "limit": 10},
                         timeout=20)
        STATS.add("hunter")
        if r.status_code == 429:
            u.log_error("contacts", domain, "Hunter monthly limit reached")
            return []
        r.raise_for_status()
        return [{"name": f"{p['first_name']} {p.get('last_name') or ''}".strip(),
                 "title": p.get("position") or "", "email": p["value"], "linkedin": p.get("linkedin") or "",
                 "source": f"Hunter.io ({domain})",
                 "source_url": (p.get("sources") or [{}])[0].get("uri", f"https://{domain}"),
                 "confidence": "High" if (p.get("confidence") or 0) >= 80 else "Medium"}
                for p in r.json().get("data", {}).get("emails", [])
                if p.get("first_name") and p.get("type") != "generic"
                and domain.split(".")[0].lower() not in f"{p['first_name']} {p.get('last_name') or ''}".lower()]
    except Exception as e:
        u.log_error("contacts", domain, f"Hunter: {e}")
        return []


NOT_STAFF = ("customer", "client", "testimonial", "review", "student", "patient", "guest", "user")
CITY_ALIASES = {"gurugram": ["gurgaon", "gurugram"], "delhi": ["delhi"], "noida": ["noida"],
                "faridabad": ["faridabad"], "ghaziabad": ["ghaziabad"], "hyderabad": ["hyderabad", "secunderabad"]}
NCR = {"delhi", "gurugram", "noida", "faridabad", "ghaziabad"}


def _place_words(company):
    city = company["city"].lower()
    words = set(CITY_ALIASES.get(city, [city]))
    if city in NCR:  # a Delhi NCR business may list any NCR city
        words |= {w for c in NCR for w in CITY_ALIASES[c]} | {"ncr"}
    return words


def looks_like_person(name, company_name):
    """A real person's name: 2-5 words, letters only, not the company name,
    not a job title like 'Director at X'."""
    n = name.strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z.'\s]{2,40}", n) or not 2 <= len(n.split()) <= 5:
        return False
    low = n.lower()
    if " at " in f" {low} " or any(t in low.split() for t in ("director", "manager", "owner", "founder", "ceo")):
        return False
    if n.isupper() and len(n) > 6:
        return False  # 'DE LEATHER CRAFT' - a company page, not a person
    # reject only if the "name" is made of the company's own words ('Leather Craft');
    # owners often share the shop name ('Bunty Nagpal' of Nagpal Electronics) - that's fine
    name_words = set(u.norm_name(n).split())
    company_words = set(u.norm_name(company_name).split())
    return not name_words <= company_words


def linkedin_people(company):
    """Decision-makers on LinkedIn whose profile title names this company."""
    words = u.distinctive_words(company["name"])
    if not words or not search_available():
        return []
    q = f'site:linkedin.com/in "{company["name"]}" {company["city"]} owner OR founder OR director OR manager'
    people = []
    for res in web_search(q, 8):
        url, title, snip = res["url"], res["title"], res["snippet"]
        if "linkedin.com/in/" not in url:
            continue
        blob = f"{title} {snip}".lower()
        if not all(w in blob for w in words[:2]):
            continue  # company name must really appear
        if not any(p in blob for p in _place_words(company)):
            continue  # same city too - many Indian shop names repeat across the country
        role = next((t for t in TITLES if t in blob), "")
        if not role:
            continue
        name = re.split(r"\s[-–|,]\s|\s[-–|]", title)[0].strip()
        if not looks_like_person(name, company["name"]):
            continue
        people.append({"name": name, "title": role.title(), "email": "", "linkedin": url.split("?")[0],
                       "source": "LinkedIn (web search)", "source_url": url.split("?")[0],
                       "confidence": "Medium"})
    return people


def find_contacts(company):
    c = company
    where = c.get("website") or c.get("source_url", "").split(" ; ")[0]
    people = hunter(c.get("domain"))

    for p in c["assessment"].get("named_people", []):
        if any(w in str(p.get("title", "")).lower() for w in NOT_STAFF):
            continue  # testimonials / customers are not contacts
        if not looks_like_person(p["name"], c["name"]):
            continue
        if not any(p["name"].lower() == x["name"].lower() for x in people):
            people.append({"name": p["name"], "title": p.get("title") or "", "email": "", "linkedin": "",
                           "source": "Company website", "source_url": where, "confidence": "Medium"})

    if not any(any(t in x["title"].lower() for t in TITLES[:8]) for x in people):
        for p in linkedin_people(c):
            if not any(p["name"].lower() == x["name"].lower() for x in people):
                people.append(p)

    emails = c.get("emails", [])
    personal = [e for e in emails if e.split("@")[0] not in GENERIC_INBOX]
    generic = [e for e in emails if e.split("@")[0] in GENERIC_INBOX]
    for p in people:
        if not p["email"]:
            fn = u.first_name(p["name"]).lower()
            p["email"] = next((e for e in personal if fn and fn in e.split("@")[0]), "")
            if p["email"]:
                p["confidence"] = "High"

    def rank(p):
        r = next((i for i, t in enumerate(TITLES) if t in p["title"].lower()), 99)
        return r - (0.5 if p["email"] else 0)

    people.sort(key=rank)
    phone = c.get("phone", "")
    if people:
        top = dict(people[0])
        if not top["email"] and generic:
            top["email"] = generic[0]
            top["email_note"] = "company inbox"
        top["phone"] = phone
        top["note"] = "" if (top["email"] or top["linkedin"]) else "no direct email/LinkedIn - call the business"
        c["contact"] = top
    else:
        mail = (generic or personal or [""])[0]
        c["contact"] = {"name": "", "title": "", "email": mail, "linkedin": "", "phone": phone,
                        "source": "Company inbox" if mail else ("Business phone" if phone else ""),
                        "source_url": where, "confidence": "Low",
                        "note": "decision-maker not found - ask for the owner (manual research)"}
    backup = dict(people[1]) if len(people) > 1 else None
    if not backup and c["contact"].get("name") and (phone or generic):
        backup = {"name": "", "title": "Front desk / business line", "email": generic[0] if generic else "",
                  "linkedin": "", "phone": phone, "source": "Business listing", "source_url": where,
                  "confidence": "Medium"}
    c["backup"] = backup
    return c
