"""Step 3 - Verification: prove each business exists before anything else.

Checks (PASS / FAIL / N/A) are stored per row for the verification report.
Policy (VERIFY_POLICY in .env):
  standard - keep if independently confirmed (website or Google Maps) OR it
             is a mapped OpenStreetMap place with a phone (call to confirm).
  strict   - keep only if confirmed by the website or a live Maps listing.
Anything without a way to contact it is dropped. Nothing is ever invented.
"""

import re

from .config import env
from .discovery import places_text_search
from .enrichment import read_site
from . import utils as u

CHECKS = ["source_record", "website_resolves", "name_on_website", "phone_on_website",
          "maps_listing_live", "maps_phone_match", "contact_channel"]


def _digits(s):
    return re.sub(r"\D", "", str(s or ""))


def maps_lookup(company):
    """Find this business on Google Maps near its coordinates (optional)."""
    if not env("GOOGLE_MAPS_API_KEY") or not company.get("latitude"):
        return None
    found = places_text_search(f"{company['name']} {company['city']}",
                               company["latitude"], company["longitude"], radius=500)
    if found is None:
        return "error"  # quota / network - not evidence either way
    for p in found:
        loc = p.get("location", {})
        if (u.distance_m(company["latitude"], company["longitude"],
                         loc.get("latitude"), loc.get("longitude")) < 300
                and set(u.distinctive_words(company["name"]))
                & set(u.distinctive_words(p.get("displayName", {}).get("text", "")))):
            return p
    return None


def verify(company):
    c = company
    checks = {k: "N/A" for k in CHECKS}
    notes = []

    checks["source_record"] = "PASS" if c.get("source_url") else "FAIL"

    text, emails = read_site(c.get("website"))
    c["site_text"] = text
    c["emails"] = list(emails)
    if c.get("osm_email") and c["osm_email"] not in c["emails"]:
        c["emails"].append(c["osm_email"])
    c["site_ok"] = len(text) > 300

    if c.get("website"):
        checks["website_resolves"] = "PASS" if c["site_ok"] else "FAIL"
        if c["site_ok"]:
            words = u.distinctive_words(c["name"])
            checks["name_on_website"] = "PASS" if (not words or any(w in text.lower() for w in words)) else "FAIL"
            if c.get("phone"):
                checks["phone_on_website"] = "PASS" if _digits(c["phone"])[-8:] in _digits(text) else "FAIL"

    # Google Maps (optional)
    if c.get("place_id"):
        checks["maps_listing_live"] = "PASS" if c.get("maps_status", "OPERATIONAL") == "OPERATIONAL" else "FAIL"
    elif env("GOOGLE_MAPS_API_KEY") and env("VERIFY_WITH_MAPS", "true").lower() == "true":
        p = maps_lookup(c)
        if p == "error":
            notes.append("Google Maps lookup failed (quota/network) - not counted")
        elif p:
            checks["maps_listing_live"] = "PASS" if p.get("businessStatus") == "OPERATIONAL" else "FAIL"
            c["maps_url"] = c["maps_link"] = p.get("googleMapsUri", c.get("maps_link"))
            mphone, _ = u.normalize_phone(p.get("internationalPhoneNumber"))
            if mphone and c.get("phone"):
                checks["maps_phone_match"] = "PASS" if mphone == c["phone"] else "FAIL"
            if not c.get("phone") and mphone:
                c["phone"] = c["phones_all"] = mphone
                notes.append("phone from Google Maps")
            if not c.get("website") and u.domain_of(p.get("websiteUri")):
                c["website"] = u.normalize_url(p["websiteUri"])
                c["domain"] = u.domain_of(c["website"])
                notes.append("website from Google Maps")
        else:
            checks["maps_listing_live"] = "FAIL"

    checks["contact_channel"] = "PASS" if (c.get("phone") or c["emails"]) else "FAIL"

    web_ok = checks["website_resolves"] == "PASS" and checks["name_on_website"] == "PASS"
    maps_ok = checks["maps_listing_live"] == "PASS"
    policy = env("VERIFY_POLICY", "standard").lower()

    if checks["contact_channel"] == "FAIL":
        status, keep = "Dropped: no phone or email anywhere", False
    elif web_ok and maps_ok:
        status, keep = "Verified (website + Google Maps)", True
    elif web_ok:
        status, keep = "Verified (website)", True
    elif maps_ok:
        status, keep = "Verified (Google Maps listing live)", True
    elif checks["maps_listing_live"] == "FAIL" and c.get("place_id"):
        status, keep = "Dropped: Google Maps says closed", False
    elif policy == "strict":
        status, keep = "Dropped: not independently confirmed (strict policy)", False
    elif checks["source_record"] == "PASS" and c.get("source", "").startswith("OpenStreetMap"):
        status, keep = "Listed on OpenStreetMap - confirm by call", True
    else:
        status, keep = "Dropped: could not verify", False

    if checks["website_resolves"] == "FAIL":
        notes.append(f"website did not load: {c['website']}")
    if checks["name_on_website"] == "FAIL":
        notes.append("website does not mention this name")
    for field, label in (("phone", "phone"), ("address", "address")):
        if not c.get(field):
            notes.append(f"{label} missing")
    if not c["emails"]:
        notes.append("email missing")

    c["checks"] = checks
    c["verified"] = keep
    c["verification_status"] = status
    c["verification_confidence"] = ("High" if (web_ok and maps_ok) else
                                    "Medium" if (web_ok or maps_ok) else "Low")
    c["verification_notes"] = "; ".join(notes)
    return c
