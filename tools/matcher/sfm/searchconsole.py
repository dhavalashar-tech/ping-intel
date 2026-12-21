"""Google Search Console API: Google searches that bring people to a channel's website.

Uses the same Google sign-in as YouTube Analytics (the sign-in script asks for both).
The signed-in account must have access to the site in Search Console.
"""
from __future__ import annotations

from datetime import date
from urllib.parse import quote

import requests

BASE = "https://searchconsole.googleapis.com/webmasters/v3"


def list_sites(token: str) -> list[str]:
    r = requests.get(f"{BASE}/sites", headers={"Authorization": f"Bearer {token}"}, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"Search Console error {r.status_code}: {r.text[:300]}")
    return [s["siteUrl"] for s in r.json().get("siteEntry", []) if s.get("permissionLevel") != "siteUnverifiedUser"]


def top_queries(token: str, site_url: str, start: date, end: date, contains: str = "",
                with_page: bool = False, limit: int = 100) -> list[dict]:
    """Search queries with clicks, impressions, CTR and average position."""
    body = {
        "startDate": str(start), "endDate": str(end),
        "dimensions": ["query", "page"] if with_page else ["query"],
        "rowLimit": limit,
    }
    if contains:
        body["dimensionFilterGroups"] = [{"filters": [
            {"dimension": "query", "operator": "contains", "expression": contains}]}]
    r = requests.post(
        f"{BASE}/sites/{quote(site_url, safe='')}/searchAnalytics/query",
        json=body, headers={"Authorization": f"Bearer {token}"}, timeout=30,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Search Console error {r.status_code}: {r.text[:300]}")
    out = []
    for row in r.json().get("rows", []) or []:
        keys = row.get("keys", [])
        out.append({
            "query": keys[0] if keys else "",
            **({"page": keys[1]} if with_page and len(keys) > 1 else {}),
            "clicks": row.get("clicks", 0),
            "impressions": row.get("impressions", 0),
            "ctr_%": round(100 * row.get("ctr", 0), 2),
            "avg_position": round(row.get("position", 0), 1),
        })
    return out

