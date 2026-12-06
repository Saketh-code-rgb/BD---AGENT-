"""Pluggable web search (used for web discovery and LinkedIn lookups).

Providers, first one configured wins:
  SERPER_API_KEY  - serper.dev (Google results, 2,500 free searches)
  BRAVE_API_KEY   - Brave Search API
  (none)          - ddgs library, if it works on this machine
If nothing works, search is skipped and the agent says so.
"""

import requests

from .config import env
from .costs import STATS

_DDGS_BROKEN = False


def provider():
    if env("SERPER_API_KEY"):
        return "serper"
    if env("BRAVE_API_KEY"):
        return "brave"
    return "ddgs" if not _DDGS_BROKEN else "none"


def web_search(query, n=10):
    """-> [{'title', 'url', 'snippet'}]; [] if unavailable."""
    global _DDGS_BROKEN
    p = provider()
    try:
        if p == "serper":
            r = requests.post("https://google.serper.dev/search",
                              headers={"X-API-KEY": env("SERPER_API_KEY")},
                              json={"q": query, "gl": "in", "num": n}, timeout=20)
            r.raise_for_status()
            STATS.add("search")
            return [{"title": x.get("title", ""), "url": x.get("link", ""),
                     "snippet": x.get("snippet", "")} for x in r.json().get("organic", [])]
        if p == "brave":
            r = requests.get("https://api.search.brave.com/res/v1/web/search",
                             headers={"X-Subscription-Token": env("BRAVE_API_KEY"),
                                      "Accept": "application/json"},
                             params={"q": query, "count": n, "country": "IN"}, timeout=20)
            r.raise_for_status()
            STATS.add("search")
            return [{"title": x.get("title", ""), "url": x.get("url", ""),
                     "snippet": x.get("description", "")}
                    for x in r.json().get("web", {}).get("results", [])]
        if p == "ddgs":
            try:
                from ddgs import DDGS
            except Exception:  # not installed, or blocked (e.g. Windows Smart App Control)
                _DDGS_BROKEN = True
                return []
            with DDGS(timeout=15) as d:
                res = list(d.text(query, region="in-en", max_results=n) or [])
            STATS.add("search")
            return [{"title": x.get("title", ""), "url": x.get("href", ""),
                     "snippet": x.get("body", "")} for x in res]
    except Exception as e:
        if "DLL load failed" in str(e):
            _DDGS_BROKEN = True
        print(f"   web search failed ({p}): {str(e)[:80]}")
    return []


def available():
    if provider() in ("serper", "brave"):
        return True
    if provider() == "ddgs":
        try:
            from ddgs import DDGS  # noqa: F401
            import primp  # noqa: F401  (the DLL some Windows policies block)
            return True
        except Exception:
            global _DDGS_BROKEN
            _DDGS_BROKEN = True
            return False
    return False
