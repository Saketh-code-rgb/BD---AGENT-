"""Configuration: .env settings, industries.yaml, paths."""

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RUNS = DATA / "runs"
LOGS = ROOT / "logs"

# Values already in the environment win over .env.
load_dotenv(ROOT / ".env", override=False)


def env(name, default=""):
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def env_int(name, default):
    try:
        return int(float(env(name, str(default))))
    except ValueError:
        return default


def env_float(name, default):
    try:
        return float(env(name, str(default)))
    except ValueError:
        return default


def env_path(name, default=""):
    """A file path from .env. Relative paths are read from the project folder,
    so the same .env works on any machine (e.g. keys/google-service-account.json)."""
    value = env(name, default)
    if not value:
        return ""
    path = Path(value).expanduser()
    return str(path if path.is_absolute() else ROOT / path)


def env_bool(name, default=False):
    return env(name, str(default)).lower() in ("1", "true", "yes", "on")


def load_config():
    with open(ROOT / "industries.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def industries():
    return {k: v for k, v in load_config().items()
            if isinstance(v, dict) and k not in ("markets", "scoring")}


def markets():
    return load_config().get("markets") or {}


def _key(s):
    return re.sub(r"[^a-z0-9]+", "", str(s).lower())


def resolve_industry(name):
    """'Repair and Servicing' or 'repair_servicing' -> (key, cfg)."""
    all_ind = industries()
    for key, cfg in all_ind.items():
        if _key(name) in (_key(key), _key(cfg.get("label", ""))):
            cfg = dict(cfg)
            cfg.setdefault("label", key)
            # industry scoring overrides the defaults
            base = load_config().get("scoring") or {}
            own = cfg.get("scoring") or {}
            cfg["scoring"] = {**base, **own,
                              "weights": {**(base.get("weights") or {}), **(own.get("weights") or {})}}
            return key, cfg
    names = ", ".join(f'"{c.get("label", k)}"' for k, c in all_ind.items())
    raise ValueError(f"Unknown industry '{name}'. Available: {names}")


def resolve_cities(location):
    """'Delhi NCR' / 'delhi_ncr' -> its cities; 'Pune' -> ['Pune'];
    'Delhi, Noida' -> ['Delhi', 'Noida']."""
    for key, m in markets().items():
        label = m.get("label", key) if isinstance(m, dict) else key
        cities = m.get("cities", []) if isinstance(m, dict) else m
        if _key(location) in (_key(key), _key(label)):
            return list(cities)
    return [c.strip() for c in str(location).split(",") if c.strip()]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def run_dir(industry_key, location):
    path = RUNS / f"{industry_key}__{slug(location)}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_live_allowed():
    """Live sending also needs LIVE_SENDING_ENABLED=true in .env, so a
    stray --live flag alone can never email real businesses."""
    return env_bool("LIVE_SENDING_ENABLED", False)
