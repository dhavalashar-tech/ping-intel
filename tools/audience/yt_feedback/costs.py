"""What one report really costs to make: Claude tokens (money) and YouTube API units (free daily quota).

Each finished report is logged as one row in the `report_costs` table, so the average real cost per
report can be read on the app's costs page (?page=costs). Prices are Anthropic's list prices in US
dollars per million tokens; update PRICES here if they change.
"""
from __future__ import annotations

import requests

# US$ per million tokens: (input, output). Output includes Claude's thinking tokens.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-opus-4-7": (5.00, 25.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-fable-5-2": (8.00, 40.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
DEFAULT_PRICE = PRICES["claude-opus-5-5"]
YOUTUBE_DAILY_UNITS = 10_000  # YouTube Data API's free daily quota per Google Cloud project


def ai_cost_usd(usage: dict | None) -> float:
    """Claude's charge for one call, from the token counts the API returned."""
    if not usage:
        return 0.0
    model = str(usage.get("model") or "")
    pin, pout = next((p for m, p in PRICES.items() if model.startswith(m)), DEFAULT_PRICE)
    return round(((usage.get("input_tokens") or 0) * pin + (usage.get("output_tokens") or 0) * pout) / 1_000_000, 4)


class CountingSession:
    """Wraps a requests session and counts YouTube API calls. Every list call this app makes
    (channels, playlistItems, videos, commentThreads) costs 1 unit of the Data API quota; YouTube
    Analytics calls have their own separate quota, so they are counted apart."""

    def __init__(self, session: requests.Session):
        self._s = session
        self.data_units = 0
        self.analytics_calls = 0

    def get(self, url, *args, **kwargs):
        if "youtubeanalytics" in url:
            self.analytics_calls += 1
        elif "googleapis.com/youtube/" in url:
            self.data_units += 1
        return self._s.get(url, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._s, name)


def cost_row(kind: str, usage: dict | None, youtube_units: int, comments: int, videos: int = 1,
             channel_id: str | None = None, paid: bool = False, analytics_calls: int = 0,
             report_ref: str | None = None, preview: bool = False) -> dict:
    """One line for the `report_costs` table. kind: 'channel' (creator report), 'refresh' (monthly
    automatic refresh) or 'video' (one-video report)."""
    u = usage or {}
    return {
        "kind": kind,
        "channel_id": channel_id,
        "paid": paid,
        "model": u.get("model"),
        "input_tokens": u.get("input_tokens"),
        "output_tokens": u.get("output_tokens"),
        "ai_cost_usd": ai_cost_usd(usage),
        "youtube_units": youtube_units,
        "analytics_calls": analytics_calls,
        "comments": comments,
        "videos": videos,
        "report_ref": report_ref,
        "preview": preview,  # made as a free preview (even if bought afterwards)
    }


def summarize(rows: list[dict]) -> dict:
    """Averages for the costs page."""
    if not rows:
        return {"count": 0}
    n = len(rows)
    costs = [float(r.get("ai_cost_usd") or 0) for r in rows]
    return {
        "count": n,
        "avg_usd": round(sum(costs) / n, 4),
        "min_usd": round(min(costs), 4),
        "max_usd": round(max(costs), 4),
        "total_usd": round(sum(costs), 2),
        "avg_input_tokens": round(sum(r.get("input_tokens") or 0 for r in rows) / n),
        "avg_output_tokens": round(sum(r.get("output_tokens") or 0 for r in rows) / n),
        "avg_comments": round(sum(r.get("comments") or 0 for r in rows) / n),
        "avg_youtube_units": round(sum(r.get("youtube_units") or 0 for r in rows) / n, 1),
    }

