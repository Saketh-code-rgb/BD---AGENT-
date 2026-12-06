"""Step 2 - Discovery: find candidate businesses, each with a source URL.

Sources:
  * OpenStreetMap (Nominatim + Overpass) - free, always on.
  * Google Places API (Text Search) - optional, needs GOOGLE_MAPS_API_KEY.
  * Web search - optional (see search.py).
IndiaMART is not used: no public API, and scraping breaks its terms.
"""

import json
import re
import time
from urllib.parse import urlparse

import requests

from .config import env, env_int
from .costs import STATS
from .search import web_search, available as search_available
from . import utils as u

OVERPASS_SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
CACHE_DAYS = 7
PLACES_DAY_LIMIT = False  # set when Google says the daily quota is used up
EXCLUDED_TITLES = ("training", "course", "diploma", "college", "university", "jobs",
                   "vacancy", "directory", "list of", "top 10", "top 20", "best 10")

_GEO = {}
# Names OpenStreetMap still knows by the older spelling.
GEO_ALIASES = {"gurugram": "Gurgaon, Haryana", "bengaluru": "Bangalore", "prayagraj": "Allahabad"}
CITY_TYPES = ("city", "town", "municipality", "state_district", "county", "district", "city_district")


def city_bbox(city, country="India"):
    key = (city.lower(), country.lower())
    if key not in _GEO:
        q = GEO_ALIASES.get(city.strip().lower(), city)
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": f"{q}, {country}", "format": "jsonv2", "limit": 8},
                         headers=u.OSM_HEADERS, timeout=30)
        STATS.add("nominatim")
        r.raise_for_status()
        results = r.json()
        if not results:
            raise ValueError(f"City not found on OpenStreetMap: {city}")
        # prefer a real city/district area over a same-named village or building
        b = next((x for x in results if x.get("addresstype") in CITY_TYPES), None)
        if b is None:
            b = results[0]
            u.log_error("discovery", city, f"'{city}' matched a {b.get('addresstype')} "
                        f"({b.get('display_name', '')[:80]}) - check the city name")
        s, n, w, e = map(float, b["boundingbox"])
        _GEO[key] = {"bbox": (s, w, n, e), "lat": float(b["lat"]), "lon": float(b["lon"])}
        time.sleep(1)  # Nominatim policy: 1 request/second
    return _GEO[key]


def overpass(query, retries=3):
    """-> list of elements, or None if every server failed.
    Results are cached for 7 days in data/cache/osm (re-runs are instant)."""
    import hashlib
    from .config import DATA
    cache = DATA / "cache" / "osm" / (hashlib.sha1(query.encode()).hexdigest()[:16] + ".json")
    if cache.exists() and time.time() - cache.stat().st_mtime < CACHE_DAYS * 86400:
        return json.loads(cache.read_text(encoding="utf-8"))
    for server in OVERPASS_SERVERS:
        for attempt in range(1, retries + 1):
            try:
                STATS.add("overpass")
                r = requests.post(server, data={"data": query}, headers=u.OSM_HEADERS,
                                  timeout=(15, 90))
                r.raise_for_status()
                els = r.json().get("elements", [])
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(els), encoding="utf-8")
                return els
            except Exception as e:
                print(f"   Overpass retry {attempt}/{retries} ({urlparse(server).netloc}): {str(e)[:70]}")
                if "Expecting value" in str(e) or "406" in str(e):
                    break  # this mirror is returning junk - try the next one
                time.sleep(6 * attempt)
    return None


def _filter(tag):
    """'shop=laundry' -> ('["shop"="laundry"]', 'laundry'); raw filters pass through."""
    tag = str(tag).strip()
    if tag.startswith("["):
        values = re.findall(r'="([^"]+)"', tag)
        return tag, (values[-1] if values else tag)
    k, _, v = tag.partition("=")
    return f'["{k.strip()}"="{v.strip()}"]', v.strip()


def _matches(tags, flt):
    """Does an element's tags satisfy a filter like ["shop"="repair"]?"""
    return all(tags.get(k) == v for k, v in re.findall(r'\["([^"]+)"="([^"]+)"\]', flt))


def discover_osm(cfg, city, country="India", group_size=4):
    """Categories are queried in groups (fewer requests = kinder to the
    public Overpass servers); busy groups are retried once."""
    s, w, n, e = city_bbox(city, country)["bbox"]
    bbox = f"{s},{w},{n},{e}"
    tags = list(cfg.get("osm_tags") or [])
    raw, seen, failed, retried = [], set(), [], False
    queue = [tags[i:i + group_size] for i in range(0, len(tags), group_size)]
    while queue:
        group = queue.pop(0)
        filters = [(_filter(t), t) for t in group]
        print(f"   OSM {', '.join(group)}", end=" ", flush=True)
        union = "".join(f"nwr{flt}({bbox});" for (flt, _), _t in filters)
        els = overpass(f"[out:json][timeout:90];({union});out center tags;")
        if els is None:
            print("-> servers busy")
            failed.append(group)
        else:
            print(f"-> {len(els)}")
        for el in els or []:
            sid = f"{el.get('type')}/{el.get('id')}"
            if sid in seen:
                continue
            seen.add(sid)
            t_el = el.get("tags", {})
            (flt, category), tag = next((f for f in filters if _matches(t_el, f[0][0])), filters[0])
            raw.append({"source_id": sid, "category": category, "tag": tag,
                        "lat": el.get("lat") or el.get("center", {}).get("lat"),
                        "lon": el.get("lon") or el.get("center", {}).get("lon"),
                        "tags": t_el})
        if not queue and failed and not retried:
            print(f"   retrying {len(failed)} busy group(s) in 20 s")
            time.sleep(20)
            queue, failed, retried = failed, [], True
        time.sleep(1.5)
    for group in failed:
        u.log_error("discovery", f"{city} {', '.join(group)}", "OpenStreetMap busy - categories skipped")

    records = []
    for r in raw:
        t = r["tags"]
        name = re.sub(r"\s+", " ", str(t.get("name:en") or t.get("name") or "")).strip()
        if not name:
            continue
        site = u.normalize_url(t.get("website") or t.get("contact:website"))
        phone, phones = u.normalize_phone(t.get("phone") or t.get("contact:phone")
                                          or t.get("contact:mobile"), country)
        records.append({
            "lead_id": r["source_id"], "name": name, "category": r["category"],
            "type_query": r["tag"], "city": city,
            "address": ", ".join(x for x in (t.get("addr:housenumber"), t.get("addr:street"),
                                             t.get("addr:suburb"), t.get("addr:city"),
                                             t.get("addr:postcode")) if x),
            "latitude": r["lat"], "longitude": r["lon"],
            "website": site if u.domain_of(site) else "", "domain": u.domain_of(site),
            "phone": phone, "phones_all": phones,
            "osm_email": str(t.get("email") or t.get("contact:email") or "").lower(),
            "brand": t.get("brand", ""), "opening_hours": t.get("opening_hours", ""),
            "source": "OpenStreetMap", "source_id": r["source_id"],
            "source_url": f"https://www.openstreetmap.org/{r['source_id']}",
            "maps_url": "", "place_id": "", "maps_status": "",
        })
    raw_rows = [{k: v for k, v in r.items() if k != "tags"} | {"tags": json.dumps(r["tags"], ensure_ascii=False)}
                for r in raw]
    return raw_rows, records


PLACES_FIELDS = ("places.id,places.displayName,places.formattedAddress,places.location,"
                 "places.internationalPhoneNumber,places.websiteUri,places.googleMapsUri,"
                 "places.businessStatus,places.userRatingCount,places.primaryTypeDisplayName,nextPageToken")


def places_text_search(query, lat=None, lon=None, radius=30000, pages=1):
    global PLACES_DAY_LIMIT
    key = env("GOOGLE_MAPS_API_KEY")
    if not key:
        return []
    import hashlib
    from .config import DATA
    cache = DATA / "cache" / "places" / (hashlib.sha1(
        json.dumps([query, lat, lon, radius, pages]).encode()).hexdigest()[:16] + ".json")
    if cache.exists() and time.time() - cache.stat().st_mtime < CACHE_DAYS * 86400:
        return json.loads(cache.read_text(encoding="utf-8"))
    if PLACES_DAY_LIMIT:
        return None
    out, token = [], None
    for _ in range(pages):
        body = {"textQuery": query, "regionCode": "IN", "pageSize": 20}
        if lat and lon:
            body["locationBias"] = {"circle": {"center": {"latitude": lat, "longitude": lon},
                                               "radius": float(radius)}}
        if token:
            body["pageToken"] = token
        r = None
        for attempt in range(4):  # back off on per-minute quota (HTTP 429)
            try:
                r = requests.post("https://places.googleapis.com/v1/places:searchText",
                                  headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": PLACES_FIELDS},
                                  json=body, timeout=30)
            except requests.RequestException as e:
                r = None
                err = str(e)
            else:
                STATS.add("places")
                if r.status_code != 429:
                    break
                err = "HTTP 429 quota"
                if "per day" in r.text:
                    PLACES_DAY_LIMIT = True
                    print("   Google Maps daily quota reached - skipping Google Maps for the rest of this run")
                    break
            time.sleep(15 * (attempt + 1))
        if r is None or not r.ok:
            u.log_error("places", query, f"{err if r is None or r.status_code == 429 else 'HTTP ' + str(r.status_code)}: "
                        f"{'' if r is None else r.text[:150]}")
            return None  # None = lookup failed (not 'no results')
        data = r.json()
        out += data.get("places", [])
        token = data.get("nextPageToken")
        if not token:
            break
        time.sleep(2)
    if out:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out), encoding="utf-8")
    return out


def _from_place(p, city, category, country="India"):
    site = u.normalize_url(p.get("websiteUri"))
    phone, phones = u.normalize_phone(p.get("internationalPhoneNumber"), country)
    loc = p.get("location", {})
    return {
        "lead_id": f"gmaps/{p['id']}", "name": p.get("displayName", {}).get("text", ""),
        "category": p.get("primaryTypeDisplayName", {}).get("text", category),
        "type_query": category, "city": city, "address": p.get("formattedAddress", ""),
        "latitude": loc.get("latitude"), "longitude": loc.get("longitude"),
        "website": site if u.domain_of(site) else "", "domain": u.domain_of(site),
        "phone": phone, "phones_all": phones, "osm_email": "", "brand": "", "opening_hours": "",
        "source": "Google Maps", "source_id": f"gmaps/{p['id']}",
        "source_url": p.get("googleMapsUri", ""), "maps_url": p.get("googleMapsUri", ""),
        "place_id": p["id"], "maps_status": p.get("businessStatus", ""),
        "maps_reviews": p.get("userRatingCount", 0),
    }


def discover_places(cfg, city, country="India"):
    if not env("GOOGLE_MAPS_API_KEY"):
        return []
    c = city_bbox(city, country)
    out = []
    for term in cfg.get("search_terms") or []:
        found = places_text_search(f"{term} in {city}", c["lat"], c["lon"],
                                   pages=env_int("PLACES_MAX_PAGES", 1)) or []
        print(f"   Google Maps '{term}' -> {len(found)}")
        out += [_from_place(p, city, term, country) for p in found]
    return out


def discover_web(cfg, city, country="India"):
    if not search_available():
        return []
    found = {}
    for term in cfg.get("search_terms") or []:
        for res in web_search(f"{term} in {city} {country}", 10):
            d = u.domain_of(res["url"])
            if not d or d in found or any(x in res["title"].lower() for x in EXCLUDED_TITLES):
                continue
            found[d] = {
                "lead_id": f"web/{d}", "name": re.split(r"\s[-|–:]\s", res["title"])[0].strip() or d,
                "category": term, "type_query": term, "city": city, "address": "",
                "latitude": None, "longitude": None, "website": f"https://{d}", "domain": d,
                "phone": "", "phones_all": "", "osm_email": "", "brand": "", "opening_hours": "",
                "source": "Web search", "source_id": f"web/{d}", "source_url": res["url"],
                "maps_url": "", "place_id": "", "maps_status": "", "snippet": res["snippet"],
            }
        time.sleep(1)
    print(f"   Web search -> {len(found)} sites")
    return list(found.values())


def merge_and_dedupe(records):
    """Remove genuine duplicates (same source ID, or same name within
    150 m / same website domain). Different branches are KEPT."""
    out, dupes = [], 0
    for rec in records:
        twin = None
        for c in out:
            if rec["source_id"] == c["source_id"]:
                twin = c
            elif u.norm_name(rec["name"]) == u.norm_name(c["name"]) and \
                    u.distance_m(rec["latitude"], rec["longitude"], c["latitude"], c["longitude"]) < 150:
                twin = c
            elif rec["source"] == "Web search" and rec["domain"] and rec["domain"] == c["domain"]:
                twin = c
            if twin:
                break
        if twin is None:
            out.append(rec)
            continue
        dupes += 1
        # keep the richer data on the surviving record, remember both sources
        for k in ("website", "domain", "phone", "phones_all", "address", "maps_url",
                  "place_id", "maps_status", "osm_email"):
            if not twin.get(k) and rec.get(k):
                twin[k] = rec[k]
        if rec["source_url"] and rec["source_url"] not in twin["source_url"]:
            twin["source_url"] += " ; " + rec["source_url"]
            twin["source"] += " + " + rec["source"]

    # branches = same distinctive business name in this city (records are NOT merged).
    # The OSM "brand" tag is NOT used: it is often the product brand (e.g. Apple).
    counts = {}
    for r in out:
        if not u.is_generic_name(r["name"]):
            k = u.norm_name(r["name"])
            counts[k] = counts.get(k, 0) + 1
    for r in out:
        r["brand_locations"] = counts.get(u.norm_name(r["name"]), 1) if not u.is_generic_name(r["name"]) else 1
        r["snippet"] = r.get("snippet") or (
            f"{r['source']} listing ({r['type_query']})"
            + (f"; brand {r['brand']}" if r.get("brand") else "")
            + f"; {r['brand_locations']} location(s) with this name in {r['city']}"
            + (f"; address {r['address']}" if r.get("address") else "")
            + (f"; {r.get('maps_reviews')} Google reviews" if r.get("maps_reviews") else ""))
        if not r.get("maps_url"):
            r["maps_link"] = u.maps_search_link(r["name"], r["latitude"], r["longitude"], r["city"])
        else:
            r["maps_link"] = r["maps_url"]
    return out, dupes


def discover(cfg, city, country="India", use_web=True, use_places=True):
    raw, records = discover_osm(cfg, city, country)
    if use_places:
        records += discover_places(cfg, city, country)
    if use_web:
        records += discover_web(cfg, city, country)
    candidates, dupes = merge_and_dedupe(records)
    print(f"   {len(raw)} raw places -> {len(candidates)} candidates ({dupes} duplicates removed)")
    return raw, candidates, dupes
