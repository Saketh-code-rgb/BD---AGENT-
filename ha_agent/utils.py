"""Small shared helpers: files, logging, cleaning, distances."""

import json
import math
import re
import datetime as dt
from pathlib import Path
from urllib.parse import urlparse, quote

import pandas as pd

from .config import LOGS

ERRORS = []  # errors of the current run (also appended to logs/errors.log)

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; HumanArchiveBD/1.0; research)"}
OSM_HEADERS = {"User-Agent": "HumanArchiveBDAgent/1.0 (business research)"}

# Directories / marketplaces / social sites are never a business's own site.
SKIP_DOMAINS = (
    "justdial", "indiamart", "facebook", "instagram", "urbancompany", "sulekha",
    "linkedin", "youtube", "wikipedia", "quora", "naukri", "glassdoor",
    "ambitionbox", "twitter", "x.com", "pinterest", "tripadvisor", "amazon",
    "flipkart", "yelp", "mapsofindia", "tradeindia", "exportersindia", "google.",
    "reddit", "medium.com", "olx", "wa.me", "yellowpages", "dnb.com", "zigwheels",
    "so.city", "app.link", "linktr.ee", "business.site",
)

GENERIC_NAME_WORDS = {
    "car", "cars", "bike", "bikes", "auto", "autos", "automobile", "automobiles",
    "motor", "motors", "vehicle", "two", "wheeler", "four", "repair", "repairs",
    "repairing", "service", "services", "servicing", "workshop", "garage",
    "centre", "center", "point", "station", "shop", "store", "works", "puncture",
    "tyre", "tyres", "tire", "tires", "wash", "mechanic", "electrician",
    "electrical", "electricals", "electronics", "plumber", "plumbing", "carpenter",
    "welding", "welder", "mobile", "mobiles", "phone", "phones", "ac", "hvac",
    "the", "and", "of", "new", "best", "general", "care", "laundry", "dry",
    "cleaners", "cleaning", "computer", "computers", "laptop", "shoe", "watch",
    "cycle", "cycles", "bicycle", "clinic", "lab", "pharmacy", "medical",
}

HONORIFICS = {"mr", "mrs", "ms", "miss", "dr", "er", "shri", "sri", "smt",
              "prof", "capt", "col", "late"}


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def load(path, default):
    path = Path(path)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str),
                          encoding="utf-8")


def write_csv(df, path):
    """Write CSV; if locked (open in Excel) write a timestamped copy."""
    path = Path(path)
    try:
        df.to_csv(path, index=False, encoding="utf-8-sig")
        return path
    except PermissionError:
        alt = path.with_name(f"{path.stem}_{dt.datetime.now():%H%M%S}{path.suffix}")
        df.to_csv(alt, index=False, encoding="utf-8-sig")
        print(f"NOTE: {path.name} is open in another program (Excel?) - saved {alt.name} instead.")
        return alt


def log_error(stage, subject, error):
    entry = {"time": now(), "stage": stage, "subject": str(subject)[:120],
             "error": str(error)[:400]}
    ERRORS.append(entry)
    try:
        LOGS.mkdir(exist_ok=True)
        with open(LOGS / "errors.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def as_int(value, default=0):
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def normalize_url(url):
    url = str(url or "").strip().split(";")[0].strip()
    if not url:
        return ""
    return url if "://" in url else "http://" + url


def domain_of(url):
    d = urlparse(normalize_url(url)).netloc.lower().removeprefix("www.").split(":")[0]
    if not d or "." not in d or any(s in d for s in SKIP_DOMAINS):
        return ""
    return d


def normalize_phone(raw, country="India"):
    """-> (first number as +91XXXXXXXXXX, all numbers '; '-joined)."""
    nums = []
    for part in re.split(r"[;,/]", str(raw or "")):
        digits = re.sub(r"\D", "", part)
        if not digits:
            continue
        if country.lower() == "india":
            digits = digits.lstrip("0")
            if len(digits) == 12 and digits.startswith("91"):
                digits = digits[2:]
            if len(digits) == 10:
                nums.append("+91" + digits)
                continue
        if len(digits) >= 7:
            nums.append(("+" if part.strip().startswith("+") else "") + digits)
    nums = list(dict.fromkeys(nums))
    return (nums[0] if nums else "", "; ".join(nums))


def pretty_phone(phones):
    """'+919505742248' -> '+91 95057 42248' (Excel keeps it as text)."""
    out = []
    for p in str(phones or "").split(";"):
        p = p.strip()
        m = re.fullmatch(r"\+91(\d{5})(\d{5})", p)
        out.append(f"+91 {m.group(1)} {m.group(2)}" if m else p)
    return "; ".join(x for x in out if x)


def is_indian_mobile(phone):
    return bool(re.fullmatch(r"\+91[6-9]\d{9}", str(phone or "")))


def norm_name(name):
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def is_generic_name(name):
    words = set(norm_name(name).split())
    return not words or words <= GENERIC_NAME_WORDS


def distinctive_words(name):
    return [w for w in norm_name(name).split() if w not in GENERIC_NAME_WORDS and len(w) > 2]


def first_name(full_name):
    for word in str(full_name or "").replace(".", " ").split():
        if word.lower() not in HONORIFICS and len(word) > 1:
            return word
    return ""


def distance_m(a_lat, a_lon, b_lat, b_lon):
    try:
        lat1, lon1, lat2, lon2 = map(math.radians, map(float, (a_lat, a_lon, b_lat, b_lon)))
    except (TypeError, ValueError):
        return float("inf")
    x = (lon2 - lon1) * math.cos((lat1 + lat2) / 2)
    return math.hypot(x, lat2 - lat1) * 6371000


def maps_search_link(name, lat, lon, city=""):
    """Google Maps search centred on the business location (checkable)."""
    if lat and lon:
        return f"https://www.google.com/maps/search/{quote(str(name))}/@{float(lat):.6f},{float(lon):.6f},18z"
    return f"https://www.google.com/maps/search/{quote(f'{name} {city}')}"


def strip_links(text):
    """First emails must contain no links (spam filters)."""
    text = re.sub(r"https?://\S+|www\.\S+", "", str(text or ""))
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def df(rows):
    return pd.DataFrame(rows)
