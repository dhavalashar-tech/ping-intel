"""YouTube Analytics API (official). Real search terms and suggested-video sources for our videos.

Auth: an OAuth refresh token for a Google account with access to the IFN channel (or Ping's CMS).
Get one once with:  python scripts/get_refresh_token.py
Then put GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN in secrets.
"""
from __future__ import annotations

import time
from datetime import date

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
SCOPES = [
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",  # Search Console
]

_cache: dict = {}


def access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    key = (client_id, refresh_token)
    tok = _cache.get(key)
    if tok and tok["exp"] > time.time() + 60:
        return tok["value"]
    r = requests.post(TOKEN_URL, data={
        "client_id": client_id, "client_secret": client_secret,
        "refresh_token": refresh_token, "grant_type": "refresh_token",
    }, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"Google sign-in failed ({r.status_code}): {r.text[:200]}")
    j = r.json()
    _cache[key] = {"value": j["access_token"], "exp": time.time() + int(j.get("expires_in", 3600))}
    return j["access_token"]


def _query(token: str, ids: str, start: date, end: date, metrics: str, dimensions: str = "",
           filters: str = "", sort: str = "", max_results: int | None = None) -> list[dict]:
    params = {"ids": ids, "startDate": str(start), "endDate": str(end), "metrics": metrics}
    if dimensions:
        params["dimensions"] = dimensions
    if filters:
        params["filters"] = filters
    if sort:
        params["sort"] = sort
    if max_results:
        params["maxResults"] = max_results
    if ids.startswith("contentOwner=="):
        params["onBehalfOfContentOwner"] = ids.split("==", 1)[1]
    r = requests.get(REPORTS_URL, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube Analytics error {r.status_code}: {r.text[:300]}")
    j = r.json()
    cols = [h["name"] for h in j.get("columnHeaders", [])]
    return [dict(zip(cols, row)) for row in j.get("rows", []) or []]


def traffic_detail(token: str, ids: str, video_id: str, source_type: str, start: date, end: date) -> list[dict]:
    """Top 25 details for one traffic source type.

    source_type: 'YT_SEARCH' (search terms) or 'RELATED_VIDEO' (videos that suggested ours).
    """
    rows = _query(
        token, ids, start, end,
        metrics="views,estimatedMinutesWatched",
        dimensions="insightTrafficSourceDetail",
        filters=f"video=={video_id};insightTrafficSourceType=={source_type}",
        sort="-views", max_results=25,
    )
    return [{"source": r["insightTrafficSourceDetail"], "views": r.get("views", 0),
             "watch_minutes": r.get("estimatedMinutesWatched", 0)} for r in rows]


def traffic_by_type(token: str, ids: str, video_id: str, start: date, end: date) -> list[dict]:
    """Views by traffic source type (search, suggested, browse, external…)."""
    rows = _query(token, ids, start, end, metrics="views",
                  dimensions="insightTrafficSourceType", filters=f"video=={video_id}", sort="-views")
    return [{"source_type": r["insightTrafficSourceType"], "views": r["views"]} for r in rows]


def channel_search_terms(token: str, ids: str, start: date, end: date) -> list[dict]:
    """Top search terms across the whole channel (no video filter)."""
    rows = _query(token, ids, start, end, metrics="views",
                  dimensions="insightTrafficSourceDetail",
                  filters="insightTrafficSourceType==YT_SEARCH", sort="-views", max_results=25)
    return [{"search_term": r["insightTrafficSourceDetail"], "views": r["views"]} for r in rows]

