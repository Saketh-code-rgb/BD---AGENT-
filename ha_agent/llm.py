"""Gemini JSON calls (key sent in a header, never in the URL)."""

import json
import re
import time

import requests

from .config import env, env_float
from .costs import STATS

DEFAULT_MODEL = "gemini-3.5-flash-lite"


def _parse_json(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {"items": value}
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def ask_json(system, user, attempts=5):
    api_key = env("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set in .env")
    model = env("GEMINI_MODEL", DEFAULT_MODEL)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }
    pause = env_float("LLM_PAUSE", 6)
    last = None
    for attempt in range(attempts):
        try:
            r = requests.post(url, headers={"x-goog-api-key": api_key}, json=body, timeout=90)
        except requests.RequestException as e:
            last = e
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code == 404:
            raise RuntimeError(f"Gemini model '{model}' not available - run: python run.py check")
        if r.status_code in (429, 500, 502, 503, 504):
            last = RuntimeError(f"Gemini HTTP {r.status_code}")
            time.sleep(15 * (attempt + 1))
            continue
        if not r.ok:
            raise RuntimeError(f"Gemini HTTP {r.status_code}: {r.text[:200]}")
        data = r.json()
        usage = data.get("usageMetadata", {})
        STATS.add("gemini", tokens_in=usage.get("promptTokenCount", 0),
                  tokens_out=usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0))
        cands = data.get("candidates", [])
        time.sleep(pause)
        if not cands:
            last = RuntimeError("Gemini returned no candidates")
            continue
        text = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", [])
                       if not p.get("thought"))
        try:
            return _parse_json(text)
        except json.JSONDecodeError as e:
            last = RuntimeError(f"invalid JSON from Gemini: {e}")
    raise RuntimeError(f"Gemini failed after {attempts} attempts: {last}")


def list_models():
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                     headers={"x-goog-api-key": env("GEMINI_API_KEY")},
                     params={"pageSize": 1000}, timeout=30)
    r.raise_for_status()
    return [m["name"].split("/")[-1] for m in r.json().get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])]
