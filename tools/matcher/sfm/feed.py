"""Feed Observer: reads the logged-out 'Up next' / suggested list of a watch page.

YouTube has no official API for related videos, so this reads the public watch page.
Keep volume low (a few runs per target, with pauses) and use it internally only.
"""
from __future__ import annotations

import json
import random
import time
from collections import defaultdict

import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept-Language": "en-IN,en;q=0.9",
}
COOKIES = {"CONSENT": "YES+1", "SOCS": "CAI"}  # skips the EU consent wall


def fetch_watch_html(video_id: str, gl: str = "IN", hl: str = "en") -> str:
    r = requests.get(
        "https://www.youtube.com/watch",
        params={"v": video_id, "gl": gl, "hl": hl},
        headers=HEADERS,
        cookies=COOKIES,
        timeout=20,
    )
    r.raise_for_status()
    return r.text


def extract_initial_data(html: str) -> dict:
    for marker in ("var ytInitialData = ", "window[\"ytInitialData\"] = ", "ytInitialData = "):
        i = html.find(marker)
        if i != -1:
            obj, _ = json.JSONDecoder().raw_decode(html[i + len(marker):])
            return obj
    raise ValueError("ytInitialData not found on page (YouTube layout may have changed).")


def _text(node) -> str:
    if not node:
        return ""
    if isinstance(node, str):
        return node
    if "simpleText" in node:
        return node["simpleText"]
    if "runs" in node:
        return "".join(r.get("text", "") for r in node["runs"])
    if "content" in node:
        return node["content"]
    return ""


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _from_compact(r: dict) -> dict:
    return {
        "video_id": r.get("videoId", ""),
        "title": _text(r.get("title")),
        "channel": _text(r.get("longBylineText") or r.get("shortBylineText")),
        "views_text": _text(r.get("viewCountText") or r.get("shortViewCountText")),
        "length_text": _text(r.get("lengthText")),
        "published_text": _text(r.get("publishedTimeText")),
    }


def _from_lockup(r: dict) -> dict | None:
    if r.get("contentType") not in (None, "LOCKUP_CONTENT_TYPE_VIDEO"):
        return None
    meta = (r.get("metadata") or {}).get("lockupMetadataViewModel") or {}
    parts: list[str] = []
    rows = (((meta.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows")) or []
    for row in rows:
        for p in row.get("metadataParts", []) or []:
            t = _text(p.get("text"))
            if t:
                parts.append(t)
    length = ""
    for n in _walk(r.get("contentImage", {})):
        if "thumbnailBadgeViewModel" in n:
            length = n["thumbnailBadgeViewModel"].get("text", "") or length
    return {
        "video_id": r.get("contentId", ""),
        "title": _text(meta.get("title")),
        "channel": parts[0] if parts else "",
        "views_text": next((p for p in parts[1:] if "view" in p.lower()), ""),
        "length_text": length,
        "published_text": next((p for p in parts[1:] if "ago" in p.lower()), ""),
    }


def extract_suggestions(data: dict) -> list[dict]:
    """Ordered, de-duplicated suggested videos from ytInitialData."""
    try:
        scope = data["contents"]["twoColumnWatchNextResults"]["secondaryResults"]
    except (KeyError, TypeError):
        scope = data
    seen, out = set(), []
    for n in _walk(scope):
        item = None
        if "compactVideoRenderer" in n:
            item = _from_compact(n["compactVideoRenderer"])
        elif "lockupViewModel" in n:
            item = _from_lockup(n["lockupViewModel"])
        if item and item["video_id"] and item["video_id"] not in seen:
            seen.add(item["video_id"])
            item["position"] = len(out) + 1
            out.append(item)
    return out


def observe(video_id: str, runs: int = 3, gl: str = "IN", pause=(4.0, 8.0), progress=None) -> dict:
    """Load the target's watch page `runs` times and aggregate what shows up.

    Returns {"runs_ok": n, "errors": [...], "videos": [ {video_id, title, channel, seen, seen_pct, avg_position, best_position, ...} ]}
    """
    agg: dict[str, dict] = {}
    positions: dict[str, list[int]] = defaultdict(list)
    errors: list[str] = []
    ok = 0
    for i in range(runs):
        try:
            sugg = extract_suggestions(extract_initial_data(fetch_watch_html(video_id, gl=gl)))
            ok += 1
            for s in sugg:
                agg.setdefault(s["video_id"], dict(s))
                positions[s["video_id"]].append(s["position"])
        except Exception as e:  # network, layout change, rate limit
            errors.append(f"run {i + 1}: {e}")
        if progress:
            progress((i + 1) / runs)
        if i < runs - 1:
            time.sleep(random.uniform(*pause))
    videos = []
    for vid, info in agg.items():
        ps = positions[vid]
        info.pop("position", None)
        info.update(
            seen=len(ps),
            seen_pct=round(100 * len(ps) / max(ok, 1)),
            avg_position=round(sum(ps) / len(ps), 1),
            best_position=min(ps),
        )
        videos.append(info)
    videos.sort(key=lambda v: (-v["seen"], v["avg_position"]))
    return {"runs_ok": ok, "errors": errors, "videos": videos}

