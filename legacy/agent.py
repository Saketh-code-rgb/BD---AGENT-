"""Human Archive BD Agent.

Industry + city -> discover -> clean/dedupe -> verify/enrich -> score ->
contacts -> outreach drafts -> lead tracker (CSV + optional Google Sheets)
-> summary report.

Discovery sources:
  1. OpenStreetMap (Nominatim + Overpass)  - primary.
  2. DuckDuckGo web search                 - optional; often blocked on cloud
                                              servers, so it gives up quickly.

Safety defaults:
  * Nothing is emailed during discovery.
  * send_first() mails YOUR test inbox unless live=True, and live mode asks
    you to type SEND for every single email. Daily cap + duplicate log.
  * Follow-ups stop if reply detection fails.
  * Facts are never invented: missing data is labelled, every fact keeps
    its source.
"""

import os
import re
import json
import math
import time
import random
import smtplib
import ssl
import argparse
import imaplib
import traceback
import email.utils
import datetime as dt

from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml
import pandas as pd

from bs4 import BeautifulSoup
from dotenv import load_dotenv


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

# Values already in the environment (e.g. from Colab Secrets) win.
load_dotenv(BASE_DIR / ".env", override=False)

DEFAULT_MODEL = "gemini-3.5-flash-lite"

SKIP = (
    "justdial", "indiamart", "facebook", "instagram", "urbancompany",
    "sulekha", "linkedin", "youtube", "wikipedia", "quora", "naukri",
    "glassdoor", "ambitionbox", "twitter", "x.com", "pinterest",
    "tripadvisor", "amazon", "flipkart", "yelp", "mapsofindia",
    "tradeindia", "exportersindia", "google.", "reddit", "medium.com",
    "olx", "wa.me", "yellowpages", "dnb.com", "zigwheels", "so.city",
)

EXCLUDED_TITLE_TERMS = (
    "training institute", "training course", "diploma", "college",
    "university", "job vacancy", "jobs in", "course details",
    "business directory", "list of companies", "top 10", "top 25",
    "best 10", "best 20",
)

TITLES = [
    "founder", "owner", "co-founder", "managing director", "director",
    "ceo", "proprietor", "operations", "regional manager",
    "general manager", "head", "partner", "manager",
]

FOLLOWUP_DAYS = [3, 7]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; HABDResearch/1.0)"}
OSM_HEADERS = {"User-Agent": "HumanArchiveBDAgent/1.0 (business research)"}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

GENERIC = (
    "info", "contact", "hello", "support", "sales", "care", "enquiry",
    "inquiry", "admin", "service", "help", "office", "mail",
)

GENERIC_NAME_WORDS = {
    "car", "cars", "bike", "bikes", "auto", "autos", "automobile",
    "automobiles", "motor", "motors", "vehicle", "two", "wheeler", "four",
    "repair", "repairs", "repairing", "service", "services", "servicing",
    "workshop", "garage", "centre", "center", "point", "station", "shop",
    "store", "works", "puncture", "tyre", "tyres", "tire", "tires", "wash",
    "mechanic", "electrician", "electrical", "electricals", "electronics",
    "plumber", "plumbing", "carpenter", "welding", "welder", "mobile",
    "ac", "hvac", "the", "and", "of", "new", "best", "general", "care",
}

OVERPASS_SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

DEFAULT_WEIGHTS = {
    "ai_fit": 1.0,          # x Gemini fit score (0-100)
    "per_location": 2,      # per mapped/claimed location, max 10 locations
    "decision_fast": 10,
    "decision_medium": 3,
    "has_website": 5,
    "has_email": 5,
    "has_phone": 3,
    "named_contact": 5,
}

# Turned off when DuckDuckGo stops answering (or web search is disabled),
# so LinkedIn lookups don't waste minutes on timeouts.
WEB_SEARCH_OK = True

_ERRORS = []


def env(name, default=""):
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


# --------------------------------------------------
# UTILITIES
# --------------------------------------------------

def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def slug(industry, city):
    return f"{industry}_{re.sub(r'[^a-z0-9]+', '-', city.lower()).strip('-')}"


def store(industry, city):
    path = BASE_DIR / "data" / slug(industry, city)
    path.mkdir(parents=True, exist_ok=True)
    return path


def load(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save(path, obj):
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def write_csv(df, path):
    """Write a CSV; if the file is locked (e.g. open in Excel), write a
    timestamped copy instead of crashing. Returns the path written."""
    path = Path(path)
    try:
        df.to_csv(path, index=False, encoding="utf-8-sig")
        return path
    except PermissionError:
        alt = path.with_name(f"{path.stem}_{dt.datetime.now():%H%M%S}{path.suffix}")
        df.to_csv(alt, index=False, encoding="utf-8-sig")
        print(f"NOTE: {path.name} is open in another program (Excel?). "
              f"Saved as {alt.name} instead - close Excel to update {path.name}.")
        return alt


def log_error(stage, subject, error):
    """Record an error for the report and logs/errors.log; never raises."""
    entry = {"time": now(), "stage": stage, "subject": str(subject),
             "error": str(error)[:500]}
    _ERRORS.append(entry)
    try:
        log_dir = BASE_DIR / "logs"
        log_dir.mkdir(exist_ok=True)
        with open(log_dir / "errors.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def load_config():
    with open(BASE_DIR / "industries.yaml", encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def load_industries():
    return {k: v for k, v in load_config().items()
            if k != "markets" and isinstance(v, dict)}


def resolve_cities(name):
    """'Delhi' -> ['Delhi']; 'delhi_ncr' (a market in industries.yaml) ->
    its cities; 'Delhi, Noida' -> ['Delhi', 'Noida']."""
    markets = load_config().get("markets") or {}
    key = str(name).strip()
    for market, cities in markets.items():
        if key.lower() == str(market).lower():
            return list(cities)
    return [c.strip() for c in key.split(",") if c.strip()]


def normalize_url(url):
    url = str(url or "").strip().split(";")[0].strip()
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    return url


def domain_of(url):
    domain = urlparse(normalize_url(url)).netloc.lower().removeprefix("www.")
    domain = domain.split(":")[0]
    if not domain or "." not in domain:
        return ""
    if any(item in domain for item in SKIP):
        return ""
    return domain


def normalize_phone(raw, country="India"):
    """Return (first number in +91XXXXXXXXXX form, all numbers joined)."""
    numbers = []
    for part in re.split(r"[;,/]", str(raw or "")):
        digits = re.sub(r"\D", "", part)
        if not digits:
            continue
        if country.lower() == "india":
            digits = digits.lstrip("0")
            if len(digits) == 12 and digits.startswith("91"):
                digits = digits[2:]
            if len(digits) == 10:
                numbers.append("+91" + digits)
                continue
        if len(digits) >= 7:
            numbers.append(("+" if part.strip().startswith("+") else "") + digits)
    numbers = list(dict.fromkeys(numbers))
    return (numbers[0] if numbers else "", "; ".join(numbers))


def pretty_phone(phones):
    """'+919505742248; +914023456789' -> '+91 95057 42248; +91 40234 56789'.
    Spaces keep Excel from turning numbers into 9.19506E+11."""
    out = []
    for p in str(phones or "").split(";"):
        p = p.strip()
        m = re.fullmatch(r"\+91(\d{5})(\d{5})", p)
        out.append(f"+91 {m.group(1)} {m.group(2)}" if m else p)
    return "; ".join(x for x in out if x)


def as_int(value, default=0):
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


HONORIFICS = {"mr", "mrs", "ms", "miss", "dr", "er", "shri", "sri", "smt",
              "prof", "capt", "col", "late"}


def first_name(full_name):
    """'Mr. Yogendra Singh' -> 'Yogendra'; '' -> ''."""
    for word in str(full_name or "").replace(".", " ").split():
        if word.lower() not in HONORIFICS and len(word) > 1:
            return word  # skips initials like 'R.'
    return ""


def norm_name(name):
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def is_generic_name(name):
    words = set(norm_name(name).split())
    return not words or words <= GENERIC_NAME_WORDS


def distance_m(a_lat, a_lon, b_lat, b_lon):
    try:
        lat1, lon1, lat2, lon2 = map(math.radians, map(float, (a_lat, a_lon, b_lat, b_lon)))
    except (TypeError, ValueError):
        return float("inf")
    x = (lon2 - lon1) * math.cos((lat1 + lat2) / 2)
    return math.hypot(x, lat2 - lat1) * 6371000


# --------------------------------------------------
# GEMINI JSON GENERATION
# --------------------------------------------------

def _parse_json(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {"items": value}
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def ask_json(system, user, attempts=5):
    """Call Gemini and return a dict. The API key is sent in a header,
    never in the URL, so it can't leak into error messages or logs."""

    api_key = env("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")

    model = env("GEMINI_MODEL", DEFAULT_MODEL)
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }
    pause = float(env("LLM_PAUSE", "6"))
    last_error = None

    for attempt in range(attempts):
        try:
            response = requests.post(
                url, headers={"x-goog-api-key": api_key}, json=body, timeout=90,
            )
        except requests.RequestException as error:
            last_error = error
            time.sleep(5 * (attempt + 1))
            continue

        if response.status_code == 404:
            raise RuntimeError(
                f"Gemini model '{model}' is not available to this key. "
                "Run the 'check Gemini' cell to pick a model."
            )
        if response.status_code in (429, 500, 502, 503, 504):
            last_error = RuntimeError(f"Gemini HTTP {response.status_code}")
            time.sleep(15 * (attempt + 1))
            continue
        if not response.ok:
            raise RuntimeError(
                f"Gemini HTTP {response.status_code}: {response.text[:300]}"
            )

        candidates = response.json().get("candidates", [])
        if not candidates:
            last_error = RuntimeError("Gemini returned no candidates.")
            time.sleep(pause)
            continue

        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        time.sleep(pause)

        try:
            return _parse_json(text)
        except json.JSONDecodeError as error:
            last_error = RuntimeError(f"Gemini returned invalid JSON: {error}")

    raise RuntimeError(f"Gemini failed after {attempts} attempts: {last_error}")


# --------------------------------------------------
# 1. DISCOVERY - OPENSTREETMAP
# --------------------------------------------------

_GEO_CACHE = {}


def city_bbox(city, country="India"):
    """Return (south, west, north, east) for a city via Nominatim."""
    key = (city.lower(), country.lower())
    if key in _GEO_CACHE:
        return _GEO_CACHE[key]
    response = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": f"{city}, {country}", "format": "jsonv2", "limit": 1},
        headers=OSM_HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    if not data:
        raise ValueError(f"City not found on OpenStreetMap: {city}, {country}")
    south, north, west, east = map(float, data[0]["boundingbox"])
    _GEO_CACHE[key] = (south, west, north, east)
    time.sleep(1)  # Nominatim policy: max 1 request/second
    return _GEO_CACHE[key]


def overpass(query, retries=2):
    """Run an Overpass query, rotating servers. Returns None on failure
    (so callers can tell 'failed' apart from 'zero results')."""
    for server in OVERPASS_SERVERS:
        for attempt in range(1, retries + 1):
            try:
                response = requests.post(
                    server, data={"data": query}, headers=OSM_HEADERS,
                    timeout=(15, 90),
                )
                response.raise_for_status()
                return response.json().get("elements", [])
            except Exception as error:
                print(f"   Overpass retry {attempt}/{retries} "
                      f"({urlparse(server).netloc}): {str(error)[:80]}")
                time.sleep(3 * attempt)
    return None


def discover_osm(cfg, city, country="India", industry=""):
    """One record per OSM place (branches stay separate). Returns
    (raw_records, clean_records, duplicates_removed)."""

    tags = cfg.get("osm_tags") or []
    if not tags:
        print("No osm_tags in industries.yaml for this industry.")
        return [], [], 0

    south, west, north, east = city_bbox(city, country)
    bbox = f"{south},{west},{north},{east}"
    raw, seen_ids = [], set()
    queue = [str(t) for t in tags]
    failed, retried = [], False

    while queue:
        tag = queue.pop(0)
        key, _, value = tag.partition("=")
        key, value = key.strip(), value.strip()
        if not key or not value:
            continue
        print(f"OSM: {key}={value}", end=" ", flush=True)
        elements = overpass(
            f'[out:json][timeout:60];nwr["{key}"="{value}"]({bbox});'
            "out center tags;"
        )
        if elements is None:
            print("-> servers busy")
            failed.append(tag)
        else:
            print(f"-> {len(elements)} places")
        if not queue and failed and not retried:
            print(f"Retrying {len(failed)} busy categories in 20 s...")
            time.sleep(20)
            queue, failed, retried = failed, [], True

        for item in elements or []:
            t = item.get("tags", {})
            source_id = f"{item.get('type')}/{item.get('id')}"
            if source_id in seen_ids:
                continue  # same place matched two tags
            seen_ids.add(source_id)
            raw.append({
                "source_id": source_id,
                "name_raw": t.get("name:en") or t.get("name") or "",
                "category": value,
                "tag": f"{key}={value}",
                "lat": item.get("lat") or item.get("center", {}).get("lat"),
                "lon": item.get("lon") or item.get("center", {}).get("lon"),
                "tags": t,
            })
        time.sleep(2)

    for tag in failed:
        log_error("discovery", f"{city} {tag}",
                  "OpenStreetMap servers busy - category skipped; re-run later")

    # ---- normalise ----
    records = []
    for r in raw:
        t = r["tags"]
        name = re.sub(r"\s+", " ", str(r["name_raw"])).strip()
        if not name:
            continue  # unnamed places can't be contacted
        website = normalize_url(t.get("website") or t.get("contact:website"))
        phone, phones = normalize_phone(
            t.get("phone") or t.get("contact:phone") or t.get("contact:mobile"),
            country,
        )
        address = ", ".join(x for x in (
            t.get("addr:housenumber"), t.get("addr:street"),
            t.get("addr:suburb"), t.get("addr:city"), t.get("addr:postcode"),
        ) if x)
        records.append({
            "lead_id": r["source_id"],
            "name": name,
            "industry": industry,
            "category": r["category"],
            "type_query": r["tag"],
            "city": city,
            "address": address,
            "latitude": r["lat"],
            "longitude": r["lon"],
            "website": website if domain_of(website) else "",
            "domain": domain_of(website),
            "phone": phone,
            "phones_all": phones,
            "osm_email": str(t.get("email") or t.get("contact:email") or "").lower(),
            "brand": t.get("brand", ""),
            "opening_hours": t.get("opening_hours", ""),
            "source": "OpenStreetMap",
            "source_id": r["source_id"],
            "source_url": f"https://www.openstreetmap.org/{r['source_id']}",
        })

    # ---- deduplicate: same name within 50 m = same place mapped twice ----
    clean, dupes = [], 0
    for rec in records:
        key = norm_name(rec["name"])
        if any(norm_name(c["name"]) == key
               and distance_m(rec["latitude"], rec["longitude"],
                              c["latitude"], c["longitude"]) < 50
               for c in clean):
            dupes += 1
            continue
        clean.append(rec)

    # ---- branch count per brand (records are NOT merged) ----
    counts = {}
    for rec in clean:
        if rec["brand"] or not is_generic_name(rec["name"]):
            k = norm_name(rec["brand"] or rec["name"])
            counts[k] = counts.get(k, 0) + 1
    for rec in clean:
        k = norm_name(rec["brand"] or rec["name"])
        rec["brand_locations"] = counts.get(k, 1) if (
            rec["brand"] or not is_generic_name(rec["name"])) else 1
        rec["snippet"] = (
            f"OpenStreetMap listing ({rec['type_query']})"
            + (f"; brand {rec['brand']}" if rec["brand"] else "")
            + f"; {rec['brand_locations']} location(s) with this name in {city}"
            + (f"; address {rec['address']}" if rec["address"] else "")
            + (f"; hours {rec['opening_hours']}" if rec["opening_hours"] else "")
        )

    raw_rows = [{k: v for k, v in r.items() if k != "tags"} | {
        "tags": json.dumps(r["tags"], ensure_ascii=False)} for r in raw]
    print(f"OpenStreetMap: {len(raw)} raw places, {len(clean)} named after "
          f"cleaning, {dupes} duplicates removed.")
    return raw_rows, clean, dupes


# --------------------------------------------------
# 1b. DISCOVERY - DUCKDUCKGO (optional)
# --------------------------------------------------

def discover_web(cfg, city, country="India", industry="", max_failures=3):
    """DuckDuckGo search; gives up after `max_failures` consecutive
    failures/empty answers (DuckDuckGo often blocks cloud servers)."""

    global WEB_SEARCH_OK
    try:
        from ddgs import DDGS
    except ImportError:
        print("ddgs not installed - skipping web search.")
        WEB_SEARCH_OK = False
        return []

    found, failures = {}, 0
    with DDGS(timeout=15) as search:
        for query_type in cfg.get("queries", []):
            for query in (f"{query_type} in {city} {country}",
                          f"{query_type} company {city} official website"):
                try:
                    results = list(search.text(query, region="in-en",
                                               max_results=15) or [])
                except Exception as error:
                    results = []
                    print(f"   Web search failed: {str(error)[:80]}")

                if not results:
                    failures += 1
                    if failures >= max_failures:
                        print("DuckDuckGo is not answering from this machine. "
                              "Continuing with OpenStreetMap results only.")
                        WEB_SEARCH_OK = False
                        return list(found.values())
                    time.sleep(5)
                    continue

                failures = 0
                for result in results:
                    domain = domain_of(result.get("href"))
                    title = (result.get("title") or "").strip()
                    if not domain or domain in found:
                        continue
                    if any(term in title.lower() for term in EXCLUDED_TITLE_TERMS):
                        continue
                    found[domain] = {
                        "lead_id": f"web:{domain}",
                        "name": re.split(r"\s[-|–:]\s", title)[0].strip() or domain,
                        "industry": industry,
                        "category": str(query_type),
                        "type_query": str(query_type),
                        "city": city,
                        "address": "", "latitude": None, "longitude": None,
                        "website": f"https://{domain}",
                        "domain": domain,
                        "phone": "", "phones_all": "", "osm_email": "",
                        "brand": "", "opening_hours": "",
                        "source": "DuckDuckGo",
                        "source_id": f"web:{domain}",
                        "source_url": result.get("href", ""),
                        "brand_locations": 1,
                        "snippet": result.get("body", ""),
                    }
                time.sleep(2.5)

    print(f"DuckDuckGo: {len(found)} candidate websites.")
    return list(found.values())


def discover(cfg, city, country="India", use_web=True, industry=""):
    """Returns (raw_records, candidates, duplicates_removed)."""
    raw, companies, dupes = discover_osm(cfg, city, country, industry)
    if use_web:
        known = {c["domain"] for c in companies if c.get("domain")}
        for company in discover_web(cfg, city, country, industry):
            if company["domain"] in known:
                dupes += 1
                continue
            companies.append(company)
            known.add(company["domain"])
    return raw, companies, dupes


# --------------------------------------------------
# 2. VERIFICATION AND ENRICHMENT
# --------------------------------------------------

_SITE_CACHE = {}


def fetch_page(url):
    try:
        response = requests.get(url, headers=HEADERS, timeout=12)
        if response.status_code != 200:
            return "", set()
        if "html" not in response.headers.get("Content-Type", "html"):
            return "", set()
        soup = BeautifulSoup(response.text, "html.parser")
        mails = set(EMAIL_RE.findall(response.text))
        mails |= {a["href"][7:].split("?")[0]
                  for a in soup.select('a[href^="mailto:"]')}
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return soup.get_text(" ", strip=True), mails
    except Exception:
        return "", set()


def read_site(website):
    """Fetch home + about/contact pages once per site (branches share)."""
    if website in _SITE_CACHE:
        return _SITE_CACHE[website]
    base = website.rstrip("/")
    text, mails = fetch_page(base)
    if text:
        for path in ("/about", "/about-us", "/contact", "/contact-us", "/team"):
            page_text, page_mails = fetch_page(base + path)
            text += " " + page_text
            mails |= page_mails
    _SITE_CACHE[website] = (re.sub(r"\s+", " ", text)[:7000], mails)
    return _SITE_CACHE[website]


def enrich(company):
    """Adds site_text, emails and an explicit verification status."""
    notes = []
    company["site_text"], company["emails"] = "", []

    if company.get("website"):
        text, mails = read_site(company["website"])
        company["site_text"] = text
        stem = company["domain"].split(".")[0]
        company["emails"] = sorted({
            m.lower() for m in mails
            if not m.lower().endswith((".png", ".jpg", ".gif", ".webp", ".svg"))
            and stem in m.lower()
        })

    if company.get("osm_email") and company["osm_email"] not in company["emails"]:
        company["emails"].append(company["osm_email"])
        notes.append("email from OpenStreetMap")

    company["site_ok"] = len(company["site_text"]) > 300
    name_words = [w for w in norm_name(company["name"]).split()
                  if w not in GENERIC_NAME_WORDS and len(w) > 2]
    name_on_site = company["site_ok"] and (
        not name_words
        or any(w in company["site_text"].lower() for w in name_words)
    )

    if company.get("website") and company["site_ok"] and name_on_site:
        status, confidence = "Verified - website matches business", "High"
        notes.append(f"website loaded: {company['website']}")
    elif company.get("website") and company["site_ok"]:
        status, confidence = "Website loaded - name not matched", "Medium"
        notes.append("check the website belongs to this branch")
    elif company.get("website"):
        status, confidence = "Website unreachable", "Low"
        notes.append(f"could not load {company['website']}")
    elif company["source"] == "OpenStreetMap":
        status, confidence = "OSM listing only (no website)", "Low"
        notes.append("exists on OpenStreetMap; confirm by phone or visit")
    else:
        status, confidence = "Unverified", "Low"

    if not company.get("phone"):
        notes.append("phone missing")
    if not company["emails"]:
        notes.append("email missing")
    if not company.get("address"):
        notes.append("address missing")

    company["verification_status"] = status
    company["verification_confidence"] = confidence
    company["verification_notes"] = "; ".join(notes)
    return company


def reachable(company):
    return bool(company.get("site_ok") or company.get("phone")
                or company.get("emails"))


# --------------------------------------------------
# 3. LEAD SCORING (transparent, weights in industries.yaml)
# --------------------------------------------------

SCORE_SYS = """
You assess businesses for Human Archive.

Human Archive records first-person video of skilled hands-on work to
train AI and robots. Workers wear a cap camera for 1-2 days. The business
keeps operating and is paid per hour recorded.

GOOD: skilled hands-and-tools work; real workers doing real jobs; enough
workers or locations; one owner who can decide quickly.
BAD: desk work; simple picking and packing; trainees; large corporates
requiring months of approvals; shops that only sell products.

Use ONLY the evidence given. Never invent people or facts. If evidence is
thin (e.g. only a map listing), say so in "why" and keep estimates modest.

Reply with JSON only:
{
 "official_name": "string",
 "business_type": "string",
 "services": ["service 1", "service 2"],
 "fit_score": 0,
 "workers_estimate": 0,
 "workers_basis": "string",
 "tasks": ["task 1", "task 2"],
 "why": "string",
 "decision_speed": "fast | medium | slow",
 "locations_claimed_on_site": 1,
 "named_people": [{"name": "string", "title": "string"}]
}

fit_score is 0-100. Only list services and people that the evidence
supports; only include people whose full name appears verbatim in the
supplied website text.
"""


def score(company, cfg):
    site_text = company.get("site_text", "")
    evidence = (
        f"Industry: {cfg.get('label', '')}\n"
        f"Business name: {company['name']}\n"
        f"Category: {company.get('category', '')}\n"
        f"Source: {company.get('source', '')}\n"
        f"Details: {company.get('snippet', '')}\n"
        f"Verification: {company.get('verification_status', '')}\n"
        f"Site text:\n{site_text[:5500] or '(none)'}"
    )
    a = ask_json(SCORE_SYS, evidence)

    a["named_people"] = [
        p for p in a.get("named_people") or []
        if isinstance(p, dict) and p.get("name") and p["name"] in site_text
    ]
    a["tasks"] = [str(t) for t in a.get("tasks") or []]
    a["services"] = [str(s) for s in a.get("services") or []]
    a["fit_score"] = max(0, min(100, as_int(a.get("fit_score"))))

    official = str(a.get("official_name") or "")
    if official and site_text and official.lower() in site_text.lower():
        company["name"] = official

    company["sites"] = max(as_int(company.get("brand_locations"), 1),
                           as_int(a.get("locations_claimed_on_site"), 1), 1)
    company["assessment"] = a
    return company


def compute_score(company, cfg):
    """Score = sum of named parts, so every point can be explained."""
    w = {**DEFAULT_WEIGHTS, **((cfg.get("scoring") or {}).get("weights") or {})}
    a, contact = company["assessment"], company.get("contact", {})
    speed = str(a.get("decision_speed", "")).lower()
    parts = {
        "ai_fit": round(a["fit_score"] * w["ai_fit"], 1),
        "locations": min(company["sites"], 10) * w["per_location"],
        "decision_speed": w["decision_fast"] if speed == "fast"
                          else w["decision_medium"] if speed == "medium" else 0,
        "website": w["has_website"] if company.get("site_ok") else 0,
        "email": w["has_email"] if company.get("emails") else 0,
        "phone": w["has_phone"] if company.get("phone") else 0,
        "named_contact": w["named_contact"] if contact.get("name") else 0,
    }
    company["score_breakdown"] = parts
    company["lead_score"] = round(sum(parts.values()), 1)

    rules = cfg.get("scoring") or {}
    if a["fit_score"] < as_int(rules.get("min_fit", 30), 30):
        company["qualification"] = "Not qualified (low fit)"
    elif company["lead_score"] >= as_int(rules.get("qualify_min_score", 60), 60):
        company["qualification"] = "Qualified"
    else:
        company["qualification"] = "Needs review"
    return company


# --------------------------------------------------
# 4. CONTACT DISCOVERY
# --------------------------------------------------

def linkedin_lookup(name, company):
    if not WEB_SEARCH_OK or not name:
        return ""
    try:
        from ddgs import DDGS
        with DDGS(timeout=15) as search:
            for result in search.text(
                f'site:linkedin.com/in "{name}" "{company}"',
                region="in-en", max_results=5,
            ) or []:
                href = result.get("href", "")
                if ("linkedin.com/in/" in href
                        and name.split()[-1].lower()
                        in result.get("title", "").lower()):
                    return href
    except Exception:
        pass
    return ""


def hunter(domain):
    api_key = env("HUNTER_API_KEY")
    if not api_key or not domain:
        return []
    try:
        response = requests.get(
            "https://api.hunter.io/v2/domain-search",
            params={"domain": domain, "api_key": api_key, "limit": 10},
            timeout=20,
        )
        response.raise_for_status()
        return [
            {
                "name": f"{p['first_name']} {p.get('last_name') or ''}".strip(),
                "title": p.get("position") or "",
                "email": p["value"],
                "source": "Hunter.io",
                "confidence": "High" if (p.get("confidence") or 0) >= 80 else "Medium",
            }
            for p in response.json().get("data", {}).get("emails", [])
            if p.get("first_name")
        ]
    except Exception as error:
        log_error("contacts", domain, f"Hunter: {error}")
        return []


def find_contacts(company):
    people = hunter(company.get("domain"))
    where = company.get("website") or company.get("source_url") or "OpenStreetMap"

    for person in company["assessment"].get("named_people", []):
        if not any(person["name"].lower() == p["name"].lower() for p in people):
            people.append({
                "name": person["name"],
                "title": person.get("title") or "",
                "email": "",
                "source": f"{where} (named on website)",
                "confidence": "Medium",
            })

    emails = company.get("emails", [])
    personal = [a for a in emails if a.split("@")[0] not in GENERIC]
    generic = [a for a in emails if a.split("@")[0] in GENERIC]

    for person in people:
        if not person["email"]:
            first = first_name(person["name"]).lower()
            person["email"] = next(
                (a for a in personal if first and first in a.split("@")[0]), "")
            if person["email"]:
                person["confidence"] = "High"

    def rank(person):
        title_rank = next(
            (i for i, t in enumerate(TITLES) if t in person["title"].lower()), 99)
        return title_rank - (0.5 if person["email"] else 0)

    people.sort(key=rank)

    if people:
        top = people[0]
        if not top["email"] and generic:
            top["email"] = generic[0]
            top["source"] += " + company inbox from website"
        top["linkedin"] = linkedin_lookup(top["name"], company["name"])
        top["phone"] = company.get("phone", "")
        top["note"] = "" if top["email"] else "email not found - manual research"
        company["contact"] = top
    else:
        mail = (generic or personal or [""])[0]
        company["contact"] = {
            "name": "",
            "title": "Owner / decision-maker (name not found)",
            "email": mail,
            "phone": company.get("phone", ""),
            "linkedin": "",
            "source": f"{where} (company " + ("inbox" if mail else "phone") + " only)",
            "confidence": "Medium" if mail else "Low",
            "note": "decision-maker not found - manual research needed",
        }

    backup = people[1] if len(people) > 1 else None
    if not backup and company["contact"].get("name") and company.get("phone"):
        backup = {"name": "", "title": "Business phone", "email": "",
                  "phone": company["phone"], "source": where, "confidence": "Medium"}
    company["backup"] = backup
    return company


# --------------------------------------------------
# 5. OUTREACH DRAFTS (email + LinkedIn)
# --------------------------------------------------

DRAFT_SYS = """
Write outreach for Human Archive.

Human Archive records first-person video of skilled hands-on work to
train AI and robots. A deployment is a 1-2 day visit: workers wear a small
cap camera and keep doing their normal jobs; the business keeps operating
and is paid for the recorded hours.

Plain language. No hype. No invented facts. Use only the supplied
information.

Reply with JSON only:
{
 "subject": "string",
 "email": "maximum 5 lines",
 "linkedin": "maximum 280 characters",
 "followup_1": "maximum 3 lines, new angle",
 "followup_2": "maximum 2 lines, polite last note"
}

The email should end with a low-effort ask for a 15-minute call.
Do not add a signature; it is appended automatically.
"""


def sender_line():
    return f"{env('SENDER_NAME', 'Your Name')}, {env('SENDER_TITLE', 'Human Archive')}"


def draft(company, sender=None):
    who = first_name(company["contact"]["name"]) or "there"
    a = company["assessment"]
    facts = (
        f"Recipient first name: {who}\n"
        f"Company: {company['name']}\n"
        f"What they do: {a.get('business_type')}\n"
        f"Services: {', '.join(a.get('services', [])) or 'unknown'}\n"
        f"Tasks we'd film: {', '.join(a.get('tasks', []))}\n"
        f"Sites: {company['sites']} in {company['city']}\n"
        f"Sender: {sender or sender_line()}"
    )
    m = ask_json(DRAFT_SYS, facts)
    company["messages"] = {
        "subject": str(m.get("subject") or ""),
        "email": str(m.get("email") or ""),
        "linkedin": str(m.get("linkedin") or m.get("dm") or "")[:300],
        "followup_1": str(m.get("followup_1") or ""),
        "followup_2": str(m.get("followup_2") or ""),
    }
    company["approval_status"] = "Pending review"
    return company


# --------------------------------------------------
# 6. LEAD TRACKER, GOOGLE SHEETS, REPORT
# --------------------------------------------------

def fmt_person(p):
    if not p:
        return ""
    bits = [p.get("name") or "Name not found", p.get("title") or ""]
    bits += [p.get("email") or "", pretty_phone(p.get("phone")), p.get("linkedin") or ""]
    return " | ".join(b for b in bits if b)


def first_channel(contact):
    mail = contact.get("email", "")
    if mail and contact.get("name") and mail.split("@")[0] not in GENERIC:
        return "Email"
    if contact.get("linkedin"):
        return "LinkedIn"
    if mail:
        return "Email (company inbox)"
    if contact.get("phone"):
        return "Phone"
    return "Walk-in"


def build_tracker(companies, log=None):
    log = log or {}
    rows = []
    ranked = sorted(companies, key=lambda c: -c.get("lead_score", 0))
    for index, c in enumerate(ranked, 1):
        a = c.get("assessment", {})
        contact = c.get("contact", {})
        m = c.get("messages") or {}
        sent = log.get(c["lead_id"], {})
        due = ""
        if sent and not sent.get("replied") and sent.get("touches", 0) <= len(FOLLOWUP_DAYS):
            due = (dt.datetime.fromisoformat(sent["last"])
                   + dt.timedelta(days=FOLLOWUP_DAYS[sent["touches"] - 1])).date().isoformat()
        rows.append({
            "Rank": index,
            "Business name": c["name"],
            "Industry": c.get("industry", ""),
            "Category": c.get("category", ""),
            "City": c["city"],
            "Address": c.get("address", ""),
            "Latitude": c.get("latitude"),
            "Longitude": c.get("longitude"),
            "Website": c.get("website", ""),
            "Phone": pretty_phone(c.get("phones_all") or c.get("phone", "")),
            "Public email": "; ".join(c.get("emails", [])),
            "Discovery source": c.get("source", ""),
            "Source record ID": c.get("source_id", ""),
            "Evidence / source URL": c.get("source_url", ""),
            "Verification status": c.get("verification_status", ""),
            "Verification notes": c.get("verification_notes", ""),
            "Services": "; ".join(a.get("services", [])),
            "Confidence": c.get("verification_confidence", ""),
            "Business type": a.get("business_type", ""),
            "Hands-on work to record": "; ".join(a.get("tasks", [])),
            "Approx. hands-on workers": f"{a.get('workers_estimate', '')} ({a.get('workers_basis', '')})",
            "Why this company": a.get("why", ""),
            "Lead score": c.get("lead_score", 0),
            "Score breakdown": ", ".join(f"{k} {v}" for k, v in (c.get("score_breakdown") or {}).items() if v),
            "Priority": "High" if index <= 15 else "Medium" if index <= 35 else "Low",
            "Qualification status": c.get("qualification", ""),
            "Decision-maker name": contact.get("name", ""),
            "Decision-maker role": contact.get("title", ""),
            "Primary contact": fmt_person(contact),
            "Backup contact": fmt_person(c.get("backup")),
            "Contact source": contact.get("source", ""),
            "Contact confidence": contact.get("confidence", ""),
            "Contact notes": contact.get("note", ""),
            "First channel": first_channel(contact),
            "Email subject": m.get("subject", ""),
            "Email body": m.get("email", ""),
            "LinkedIn message": m.get("linkedin", ""),
            "Follow-up 1 draft": m.get("followup_1", ""),
            "Follow-up 2 draft": m.get("followup_2", ""),
            "Approval status": c.get("approval_status", "No draft"),
            "Email status": ("Replied" if sent.get("replied") else
                             f"Sent{' (test)' if sent.get('test') else ''} x{sent['touches']}"
                             if sent else "Not sent"),
            "Email sent at": sent.get("first", sent.get("last", "")) if sent else "",
            "LinkedIn review status": "Draft - review manually" if m.get("linkedin") else "",
            "Reply status": "Replied" if sent.get("replied") else ("No reply yet" if sent else ""),
            "Last contacted": sent.get("last", ""),
            "Follow-up due": due,
            "Reviewer / owner": "",
            "Error notes": c.get("error", ""),
            "Updated at": now(),
        })
    return pd.DataFrame(rows)


def export_sheets(df, title):
    """Write the tracker to Google Sheets if credentials exist.
    Returns a status string; CSV is always written separately."""
    try:
        import gspread
    except ImportError:
        return "Skipped - gspread not installed (CSV written instead)"

    try:
        try:
            from google.colab import auth  # Colab: sign in with your Google account
            auth.authenticate_user()
            import google.auth
            creds, _ = google.auth.default(scopes=[
                "https://www.googleapis.com/auth/spreadsheets",
                "https://www.googleapis.com/auth/drive"])
            client = gspread.authorize(creds)
        except ImportError:
            key_file = env("GOOGLE_SERVICE_ACCOUNT_FILE")
            if not key_file or not Path(key_file).exists():
                return ("Skipped - set GOOGLE_SERVICE_ACCOUNT_FILE in .env to "
                        "enable Google Sheets (CSV written instead)")
            client = gspread.service_account(filename=key_file)

        sheet_id = env("GOOGLE_SHEET_ID")
        book = client.open_by_key(sheet_id) if sheet_id else client.create(
            "Human Archive Lead Tracker")
        tab = title[:90]
        try:
            ws = book.worksheet(tab)
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = book.add_worksheet(title=tab, rows=max(len(df) + 10, 50),
                                    cols=len(df.columns) + 2)
        values = [list(df.columns)] + df.fillna("").astype(str).values.tolist()
        ws.update(values=values, range_name="A1")
        return f"Exported to Google Sheets: {book.url} (tab '{tab}')"
    except Exception as error:
        log_error("sheets", title, error)
        return f"Failed - {str(error)[:150]} (CSV written instead)"


def write_report(output_dir, stats):
    save(output_dir / "report.json", stats)
    lines = [f"# Run report - {stats['industry']} / {stats['city']}",
             f"Run at: {stats['finished_at']}", ""]
    for key, value in stats.items():
        if key in ("errors", "industry", "city", "finished_at"):
            continue
        if isinstance(value, dict):
            lines.append(f"- **{key}**: " + ", ".join(f"{k}: {v}" for k, v in value.items()))
        else:
            lines.append(f"- **{key}**: {value}")
    lines += ["", f"## Errors ({len(stats['errors'])})"]
    lines += [f"- [{e['stage']}] {e['subject']}: {e['error']}" for e in stats["errors"]] or ["- none"]
    (output_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return "\n".join(lines)


def refresh_tracker(industry, city, sheets=False):
    """Rebuild tracker.csv (e.g. after sending) from companies + send log."""
    output_dir = store(industry, city)
    companies = load(output_dir / "companies.json", [])
    tracker = build_tracker(companies, load(output_dir / "log.json", {}))
    write_csv(tracker, output_dir / "tracker.csv")
    if sheets:
        print(export_sheets(tracker, slug(industry, city)))
    return tracker


# --------------------------------------------------
# 7. MAIN PIPELINE
# --------------------------------------------------

def priority(company):
    """Cheap pre-ranking so Gemini calls go to the most promising leads."""
    return (bool(company.get("website")),
            bool(company.get("phone") or company.get("osm_email")),
            company.get("brand_locations", 1))


def run(industry, city, top=5, country="India", use_web=False, sender=None,
        sheets=False):
    """Run the pipeline for one city. `top` = leads in the final tracker
    (Gemini is called for up to 2 x top leads)."""

    global WEB_SEARCH_OK
    WEB_SEARCH_OK = bool(use_web)
    _ERRORS.clear()
    started = now()

    industries = load_industries()
    if industry not in industries:
        raise ValueError(f"Industry '{industry}' not in industries.yaml. "
                         f"Available: {list(industries)}")
    cfg = industries[industry]
    output_dir = store(industry, city)

    print(f"\n=== {cfg.get('label', industry)} | {city} ===")
    try:
        raw, candidates, dupes = discover(cfg, city, country, use_web, industry)
    except Exception as error:
        log_error("discovery", city, error)
        raw, candidates, dupes = [], [], 0
        print("Discovery failed:", error)

    write_csv(pd.DataFrame(raw), output_dir / "raw_discovery.csv")
    write_csv(pd.DataFrame(candidates), output_dir / "candidates.csv")

    candidates.sort(key=priority, reverse=True)
    done, dropped, no_contact = [], 0, 0

    for company in candidates:
        if len(done) >= top * 2:
            break
        if not (company.get("website") or company.get("phone") or company.get("osm_email")):
            no_contact += 1
            continue
        print(f"[{len(done) + 1}/{top * 2}] {company['name']} "
              f"({company.get('domain') or company.get('phone')})")
        try:
            company = enrich(company)
            if not reachable(company):
                dropped += 1
                print("   Dropped: website did not load and no phone/email.")
                continue
            company = score(company, cfg)
            company = find_contacts(company)
            company = compute_score(company, cfg)
            print(f"   {company['verification_status']} | score "
                  f"{company['lead_score']} | {company['qualification']}")
            done.append(company)
        except Exception as error:
            log_error("scoring", company["name"], error)
            print("   Skipped:", error)
        save(output_dir / "partial.json", done)

    best = sorted(done, key=lambda c: -c["lead_score"])[:top]

    print(f"\nWriting outreach drafts for {len(best)} leads...")
    for company in best:
        if company["qualification"].startswith("Not qualified"):
            company["messages"], company["approval_status"] = {}, "No draft (not qualified)"
            continue
        try:
            draft(company, sender)
        except Exception as error:
            log_error("drafts", company["name"], error)
            company["messages"], company["approval_status"] = {}, "Draft failed"
            company["error"] = str(error)[:200]

    for c in best:
        c.pop("site_text", None)  # keep companies.json small
    save(output_dir / "companies.json", best)

    tracker = build_tracker(best, load(output_dir / "log.json", {}))
    tracker_path = write_csv(tracker, output_dir / "tracker.csv")
    sheet_status = export_sheets(tracker, slug(industry, city)) if sheets \
        else "Not requested (CSV written)"

    vcount = {}
    for c in best:
        vcount[c["verification_status"]] = vcount.get(c["verification_status"], 0) + 1
    stats = {
        "industry": industry,
        "city": city,
        "started_at": started,
        "finished_at": now(),
        "raw records discovered": len(raw),
        "duplicates removed": dupes,
        "valid named candidates": len(candidates),
        "candidates without any contact info": no_contact,
        "leads checked (verified + scored)": len(done),
        "dropped (site down, no phone/email)": dropped,
        "leads in tracker": len(best),
        "verification results": vcount,
        "contact coverage": {
            "email": sum(1 for c in best if c["contact"].get("email")),
            "phone": sum(1 for c in best if c.get("phone")),
            "named decision-maker": sum(1 for c in best if c["contact"].get("name")),
        },
        "qualified": sum(1 for c in best if c["qualification"] == "Qualified"),
        "outreach-ready (draft + contact)": sum(
            1 for c in best if (c.get("messages") or {}).get("email")
            and (c["contact"].get("email") or c.get("phone"))),
        "google sheets": sheet_status,
        "tracker csv": str(tracker_path),
        "errors": list(_ERRORS),
    }
    print("\n" + write_report(output_dir, stats))
    print("\nReview every lead and verify contact details before outreach.")
    return tracker


def run_many(industry, cities, **kwargs):
    """Run several cities (or a market name from industries.yaml)."""
    if isinstance(cities, str):
        cities = resolve_cities(cities)
    trackers = [run(industry, city, **kwargs) for city in cities]
    trackers = [t for t in trackers if not t.empty]
    return pd.concat(trackers, ignore_index=True) if trackers else pd.DataFrame()


# --------------------------------------------------
# 8. EMAIL SENDING
# --------------------------------------------------

def smtp_connect():
    user, password = env("SMTP_USER"), env("SMTP_PASS")
    if not user or not password:
        raise RuntimeError("SMTP_USER or SMTP_PASS is not set.")
    host = env("SMTP_HOST", "smtp.gmail.com")
    port = as_int(env("SMTP_PORT", "465"), 465)
    context = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, context=context, timeout=60)
    else:  # 587 etc.: connect, then STARTTLS
        server = smtplib.SMTP(host, port, timeout=60)
        server.starttls(context=context)
    server.login(user, password)
    return server


def check_email_login():
    """Log in to SMTP and IMAP without sending anything."""
    with smtp_connect():
        pass
    imap = imaplib.IMAP4_SSL(env("IMAP_HOST", "imap.gmail.com"), timeout=60)
    try:
        imap.login(env("SMTP_USER"), env("SMTP_PASS"))
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    return "SMTP and IMAP login OK (nothing sent)."


def send_mail(to, subject, body, in_reply_to=None):
    user = env("SMTP_USER")
    message = EmailMessage()
    message["From"] = f"{env('SENDER_NAME', user)} <{user}>"
    message["To"] = to
    message["Subject"] = subject
    message_id = email.utils.make_msgid(domain=user.split("@")[-1] or "gmail.com")
    message["Message-ID"] = message_id
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
        message["References"] = in_reply_to
    message.set_content(
        body
        + f"\n\n{env('SENDER_NAME')}\n{env('SENDER_TITLE')}"
        + "\n\nNot relevant? Reply 'no' and I won't write again."
    )
    with smtp_connect() as server:
        server.send_message(message)
    return message_id


def send_first(industry, city, live=False, limit=3, approve=input):
    output_dir = store(industry, city)
    companies = load(output_dir / "companies.json", [])
    log = load(output_dir / "log.json", {})
    cap = as_int(env("DAILY_EMAIL_CAP", "30"), 30)
    today = dt.date.today().isoformat()
    sent_today = sum(1 for r in log.values() if str(r.get("last", "")).startswith(today))
    sent = 0

    if not companies:
        print("No companies.json yet - run discovery first.")
        return

    for company in companies:
        contact = company.get("contact", {})
        m = company.get("messages") or {}
        if sent >= limit or sent_today + sent >= cap:
            print("Limit or daily cap reached.")
            break
        if company["lead_id"] in log or not contact.get("email"):
            continue  # already contacted / no email
        if not m.get("subject") or not m.get("email"):
            continue

        subject = m["subject"]
        if live:
            print("\n" + "-" * 60)
            print("TO:     ", contact["email"])
            print("SUBJECT:", subject)
            print(m["email"])
            if approve("Type SEND to send this email: ").strip() != "SEND":
                print("Skipped.")
                continue
            recipient = contact["email"]
        else:
            recipient = env("TEST_EMAIL")
            if not recipient:
                raise RuntimeError("TEST_EMAIL is not set.")
            subject += f" [TEST for {contact['email']}]"

        message_id = send_mail(recipient, subject, m["email"])
        log[company["lead_id"]] = {
            "name": company["name"], "to": recipient, "msgid": message_id,
            "touches": 1, "first": now(), "last": now(),
            "replied": False, "test": not live,
        }
        save(output_dir / "log.json", log)
        print("Sent ->", recipient)
        sent += 1
        if sent < limit:
            time.sleep(random.uniform(45, 120) if live else 3)

    print(f"Email sending completed. Sent: {sent}")
    refresh_tracker(industry, city)


def send_one(industry, city, lead_id, live=False):
    """Send the first email for ONE lead (used by the web app, where the
    person approves each lead on screen). Test mode mails TEST_EMAIL."""
    output_dir = store(industry, city)
    companies = {c["lead_id"]: c for c in load(output_dir / "companies.json", [])}
    log = load(output_dir / "log.json", {})
    company = companies.get(lead_id)
    if not company:
        raise ValueError("Lead not found.")
    if lead_id in log:
        raise RuntimeError(f"Already emailed on {log[lead_id]['first']} - not sending twice.")
    contact, m = company.get("contact", {}), company.get("messages") or {}
    if not m.get("subject") or not m.get("email"):
        raise RuntimeError("This lead has no email draft.")

    today = dt.date.today().isoformat()
    if sum(1 for r in log.values() if str(r.get("last", "")).startswith(today)) \
            >= as_int(env("DAILY_EMAIL_CAP", "30"), 30):
        raise RuntimeError("Daily email cap reached.")

    if live:
        if not contact.get("email"):
            raise RuntimeError("No email address for this lead - use phone instead.")
        recipient, subject = contact["email"], m["subject"]
    else:
        recipient = env("TEST_EMAIL")
        if not recipient:
            raise RuntimeError("TEST_EMAIL is not set.")
        subject = f"{m['subject']} [TEST for {contact.get('email') or 'no email on file'}]"

    message_id = send_mail(recipient, subject, m["email"])
    log[lead_id] = {"name": company["name"], "to": recipient, "msgid": message_id,
                    "touches": 1, "first": now(), "last": now(),
                    "replied": False, "test": not live}
    save(output_dir / "log.json", log)
    refresh_tracker(industry, city)
    return recipient


def due_followups(industry, city):
    """Check replies and list follow-ups that are due. Raises if the
    inbox can't be checked (so nothing is sent blind)."""
    output_dir = store(industry, city)
    companies = {c["lead_id"]: c for c in load(output_dir / "companies.json", [])}
    log = load(output_dir / "log.json", {})
    due = []
    for lead_id, record in log.items():
        if record["replied"] or record["touches"] > len(FOLLOWUP_DAYS):
            continue
        if replied(record["msgid"]):
            record["replied"] = True
            continue
        days = FOLLOWUP_DAYS[record["touches"] - 1]
        waited = (dt.datetime.now() - dt.datetime.fromisoformat(record["last"])).days
        body = ((companies.get(lead_id) or {}).get("messages") or {}).get(
            f"followup_{record['touches']}", "")
        due.append({"lead_id": lead_id, "name": record.get("name", lead_id),
                    "to": record["to"], "touch": record["touches"] + 1,
                    "days_waited": waited, "due": waited >= days, "body": body})
    save(output_dir / "log.json", log)
    refresh_tracker(industry, city)
    return due


def send_followup(industry, city, lead_id):
    output_dir = store(industry, city)
    companies = {c["lead_id"]: c for c in load(output_dir / "companies.json", [])}
    log = load(output_dir / "log.json", {})
    record, company = log.get(lead_id), companies.get(lead_id)
    if not record or not company:
        raise ValueError("Lead not in the send log.")
    if record["replied"]:
        raise RuntimeError("They replied - no follow-up.")
    if record["touches"] > len(FOLLOWUP_DAYS):
        raise RuntimeError("All follow-ups already sent.")
    if replied(record["msgid"]):
        record["replied"] = True
        save(output_dir / "log.json", log)
        raise RuntimeError("A reply just arrived - follow-up cancelled.")
    body = (company.get("messages") or {}).get(f"followup_{record['touches']}")
    if not body:
        raise RuntimeError("No follow-up draft.")
    record["msgid"] = send_mail(record["to"], "Re: " + company["messages"]["subject"],
                                body, in_reply_to=record["msgid"])
    record["touches"] += 1
    record["last"] = now()
    save(output_dir / "log.json", log)
    refresh_tracker(industry, city)
    return record["to"]


def update_draft(industry, city, lead_id, subject, body, linkedin, approved):
    """Save hand edits to a lead's drafts (web app 'Save' button)."""
    output_dir = store(industry, city)
    companies = load(output_dir / "companies.json", [])
    for c in companies:
        if c["lead_id"] == lead_id:
            c.setdefault("messages", {})
            c["messages"].update({"subject": subject, "email": body, "linkedin": linkedin})
            c["approval_status"] = "Approved" if approved else "Edited - pending review"
            break
    else:
        raise ValueError("Lead not found.")
    save(output_dir / "companies.json", companies)
    refresh_tracker(industry, city)


def list_runs():
    """[(industry, city_folder_name, path)] for every finished run."""
    runs = []
    for path in sorted((BASE_DIR / "data").glob("*/companies.json")):
        runs.append(path.parent)
    return runs


# --------------------------------------------------
# 9. REPLY DETECTION
# --------------------------------------------------

def replied(message_id):
    """True if a reply to message_id is in the inbox. Raises on failure,
    so follow-ups never go out when we can't check."""
    if not message_id or "\r" in message_id or "\n" in message_id:
        raise ValueError("Invalid Message-ID.")
    since = (dt.datetime.now() - dt.timedelta(days=90)).strftime("%d-%b-%Y")
    imap = imaplib.IMAP4_SSL(env("IMAP_HOST", "imap.gmail.com"), timeout=120)
    try:
        imap.login(env("SMTP_USER"), env("SMTP_PASS"))
        status, _ = imap.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("Could not open inbox.")
        for header in ("In-Reply-To", "References"):
            status, data = imap.search(None, "SINCE", since, "HEADER", header, message_id)
            if status != "OK":
                raise RuntimeError(f"Inbox search failed ({header}).")
            if data and data[0].strip():
                return True
        return False
    finally:
        try:
            imap.logout()
        except Exception:
            pass


# --------------------------------------------------
# 10. FOLLOW-UPS
# --------------------------------------------------

def followups(industry, city, approve=input):
    output_dir = store(industry, city)
    companies = {c["lead_id"]: c for c in load(output_dir / "companies.json", [])}
    log = load(output_dir / "log.json", {})

    for lead_id, record in log.items():
        if record["replied"] or record["touches"] > len(FOLLOWUP_DAYS):
            continue
        try:
            if replied(record["msgid"]):
                record["replied"] = True
                save(output_dir / "log.json", log)
                print("Reply detected from", record.get("name", lead_id), "- stopping.")
                continue
        except Exception as error:
            log_error("followups", lead_id, error)
            print("Reply check failed, stopping follow-ups:", error)
            return

        company = companies.get(lead_id)
        if not company:
            continue
        days = FOLLOWUP_DAYS[record["touches"] - 1]
        if (dt.datetime.now() - dt.datetime.fromisoformat(record["last"])).days < days:
            continue
        body = (company.get("messages") or {}).get(f"followup_{record['touches']}")
        if not body:
            continue

        print("\n" + "-" * 60)
        print("TO:", record["to"])
        print(body)
        if approve("Type SEND to send this follow-up: ").strip() != "SEND":
            print("Follow-up skipped.")
            continue
        record["msgid"] = send_mail(record["to"], "Re: " + company["messages"]["subject"],
                                    body, in_reply_to=record["msgid"])
        record["touches"] += 1
        record["last"] = now()
        save(output_dir / "log.json", log)
        print("Follow-up sent:", record.get("name", lead_id))

    print("Follow-up check completed.")
    refresh_tracker(industry, city)


# --------------------------------------------------
# 11. LINKEDIN (local computer only, never auto-sends)
# --------------------------------------------------

def linkedin_dm(profile_url, text):
    """Types a message into LinkedIn for you to review and send by hand.
    Needs a visible browser, so it does NOT work in Colab."""
    if "COLAB_RELEASE_TAG" in os.environ or "COLAB_GPU" in os.environ:
        print("LinkedIn step needs a visible browser - run it on your own computer.")
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(BASE_DIR / ".li_session"), headless=False)
        page = context.new_page()
        page.goto(profile_url)
        page.wait_for_timeout(random.randint(3000, 6000))
        page.get_by_role("button", name=re.compile("^Message")).first.click()
        box = page.locator("div.msg-form__contenteditable").first
        box.click()
        box.type(text, delay=random.randint(40, 90))
        input("Message typed. Review and send it in LinkedIn, then press Enter.")
        context.close()


# --------------------------------------------------
# 12. COMMAND LINE
# --------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cmd", choices=["run", "send", "followups", "linkedin", "check-email"])
    parser.add_argument("--industry", default="repair_servicing")
    parser.add_argument("--city", default="Delhi",
                        help="City, comma list, or market name (e.g. delhi_ncr)")
    parser.add_argument("--country", default="India")
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--web", action="store_true", help="Also use DuckDuckGo.")
    parser.add_argument("--sheets", action="store_true", help="Export to Google Sheets.")
    parser.add_argument("--live", action="store_true",
                        help="Email prospects (asks SEND for each one).")
    args = parser.parse_args()

    if args.cmd == "run":
        run_many(args.industry, args.city, top=args.top, country=args.country,
                 use_web=args.web, sheets=args.sheets)
    elif args.cmd == "send":
        send_first(args.industry, args.city, args.live, args.limit)
    elif args.cmd == "followups":
        followups(args.industry, args.city)
    elif args.cmd == "check-email":
        print(check_email_login())
    elif args.cmd == "linkedin":
        companies = load(store(args.industry, args.city) / "companies.json", [])
        if not companies:
            raise RuntimeError("No companies found. Run discovery first.")
        linkedin_dm(env("TEST_LINKEDIN_URL"),
                    (companies[0].get("messages") or {}).get("linkedin", ""))
