"""Time and cost tracking for each run (needed for 'cost per 50')."""

import time
import contextlib

from .config import env_float


class RunStats:
    def __init__(self):
        self.reset()

    def reset(self):
        self.started = time.time()
        self.stages = {}
        self.calls = {"gemini": 0, "places": 0, "hunter": 0, "search": 0,
                      "overpass": 0, "nominatim": 0, "website_pages": 0}
        self.tokens_in = 0
        self.tokens_out = 0

    @contextlib.contextmanager
    def stage(self, name):
        t = time.time()
        try:
            yield
        finally:
            self.stages[name] = round(self.stages.get(name, 0) + time.time() - t, 1)

    def add(self, service, n=1, tokens_in=0, tokens_out=0):
        self.calls[service] = self.calls.get(service, 0) + n
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out

    def cost(self):
        """Estimated USD. Prices come from .env (see .env.example)."""
        parts = {
            "gemini": self.tokens_in / 1e6 * env_float("GEMINI_PRICE_INPUT_PER_M", 0.10)
                      + self.tokens_out / 1e6 * env_float("GEMINI_PRICE_OUTPUT_PER_M", 0.40),
            "google_places": self.calls["places"] * env_float("PLACES_PRICE_PER_CALL", 0.035),
            "hunter": self.calls["hunter"] * env_float("HUNTER_PRICE_PER_CALL", 0.0),
            "web_search": self.calls["search"] * env_float("SEARCH_PRICE_PER_CALL", 0.0),
        }
        return {k: round(v, 4) for k, v in parts.items()} | {"total_usd": round(sum(parts.values()), 4)}

    def summary(self):
        return {
            "seconds_total": round(time.time() - self.started, 1),
            "seconds_by_stage": self.stages,
            "api_calls": self.calls,
            "gemini_tokens": {"input": self.tokens_in, "output": self.tokens_out},
            "estimated_cost_usd": self.cost(),
        }


STATS = RunStats()
