"""Search Rank: keyword ideas (autocomplete) and where our videos rank on YouTube search."""
from __future__ import annotations

import random
import re
import string
import time

import requests

from .feed import COOKIES, HEADERS, _text, _walk, extract_initial_data
from .youtube import API


# ---------- Keyword ideas (YouTube autocomplete, free, unofficial) ----------
def autocomplete(query: str, gl: str = "IN", hl: str = "en") -> list[str]:
    r = requests.get(
        "https://suggestqueries.google.com/complete/search",
        params={"client": "firefox", "ds": "yt", "q": query, "hl": hl, "gl": gl.lower()},
        headers=HEADERS,
        timeout=10,
    )
    r.raise_for_status()
    data = r.json()
    return [s for s in (data[1] if len(data) > 1 else []) if isinstance(s, str)]


def keyword_ideas(seed: str, deep: bool = False, gl: str = "IN", progress=None) -> list[dict]:
    """Seed suggestions, plus 'seed a', 'seed b'… when deep=True. Ranked by how often a phrase recurs."""
    queries = [seed] + ([f"{seed} {c}" for c in string.ascii_lowercase] if deep else [])
    seen: dict[str, dict] = {}
    for i, q in enumerate(queries):
        try:
            for pos, s in enumerate(dict.fromkeys(autocomplete(q, gl=gl))):
                row = seen.setdefault(s, {"keyword": s, "hits": 0, "best_position": pos + 1})
                row["hits"] += 1
                row["best_position"] = min(row["best_position"], pos + 1)
        except Exception:
            pass
        if progress:
            progress((i + 1) / len(queries))
        if deep:
            time.sleep(random.uniform(0.3, 0.8))
    return sorted(seen.values(), key=lambda r: (-r["hits"], r["best_position"]))


# ---------- Rank: live search page (free, matches what logged-out viewers see) ----------
def _add_results(data, out: list[dict], seen: set) -> str:
    """Append the videos in one page of results. Returns the token for the next page, or ""."""
    token = ""
    for n in _walk(data):
        cmd = ((n.get("continuationItemRenderer") or {}).get("continuationEndpoint") or {}).get("continuationCommand") or {}
        if cmd.get("token") and cmd.get("request", "").endswith("_SEARCH"):
            token = cmd["token"]
        v = n.get("videoRenderer")
        if not v or not v.get("videoId") or v["videoId"] in seen:
            continue
        seen.add(v["videoId"])
        out.append({
            "position": len(out) + 1,
            "video_id": v["videoId"],
            "title": _text(v.get("title")),
            "channel": _text(v.get("ownerText") or v.get("longBylineText")),
            "channel_id": (((v.get("ownerText") or {}).get("runs") or [{}])[0]
                           .get("navigationEndpoint", {}).get("browseEndpoint", {}).get("browseId", "")),
            "views_text": _text(v.get("viewCountText")),
        })
    return token


def search_page_results(keyword: str, gl: str = "IN", hl: str = "en", depth: int = 0, found=None) -> list[dict]:
    """The first page (about 20 videos). With depth, keeps loading more, as scrolling does, until found(results) or depth."""
    r = requests.get(
        "https://www.youtube.com/results",
        params={"search_query": keyword, "gl": gl, "hl": hl},
        headers=HEADERS, cookies=COOKIES, timeout=20,
    )
    r.raise_for_status()
    data = extract_initial_data(r.text)
    out, seen = [], set()
    token = _add_results(data.get("contents", data), out, seen)
    ver = re.search(r'"INNERTUBE_CLIENT_VERSION":"([\d.]+)"', r.text)
    pages = 0
    while depth and ver and token and len(out) < depth and pages < 10 and not (found and found(out)):
        time.sleep(random.uniform(0.6, 1.2))
        pages += 1
        try:
            m = requests.post("https://www.youtube.com/youtubei/v1/search", params={"prettyPrint": "false"},
                              json={"context": {"client": {"clientName": "WEB", "clientVersion": ver[1], "gl": gl, "hl": hl}},
                                    "continuation": token}, headers=HEADERS, cookies=COOKIES, timeout=20)
            m.raise_for_status()
            token = _add_results(m.json().get("onResponseReceivedCommands", []), out, seen)
        except (requests.RequestException, ValueError):
            break                       # keep what we have; results_checked says how far we got
    return out[:depth] if depth else out


# ---------- Rank: Data API search (official, 100 quota units per call) ----------
def search_api_results(keyword: str, api_key: str, gl: str = "IN", lang: str = "en", max_results: int = 50) -> list[dict]:
    r = requests.get(
        f"{API}/search",
        params={"part": "snippet", "q": keyword, "type": "video", "regionCode": gl,
                "relevanceLanguage": lang, "maxResults": max_results, "key": api_key},
        timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError(f"YouTube search error {r.status_code}: {r.text[:300]}")
    out = []
    for i, it in enumerate(r.json().get("items", [])):
        sn = it.get("snippet", {})
        out.append({
            "position": i + 1,
            "video_id": it.get("id", {}).get("videoId", ""),
            "title": sn.get("title", ""),
            "channel": sn.get("channelTitle", ""),
            "channel_id": sn.get("channelId", ""),
            "views_text": "",
        })
    return out


def resolve_channel(handle_or_id: str, api_key: str) -> dict | None:
    """'@indiafoodnetwork' or 'UC…' -> {id, title}. 1 quota unit."""
    s = (handle_or_id or "").strip()
    if not s:
        return None
    params = {"part": "snippet", "key": api_key}
    if s.startswith("UC") and len(s) == 24:
        params["id"] = s
    else:
        params["forHandle"] = s if s.startswith("@") else f"@{s}"
    r = requests.get(f"{API}/channels", params=params, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube channel lookup error {r.status_code}: {r.text[:200]}")
    items = r.json().get("items", [])
    if not items:
        return None
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"]}


def our_ranks(results: list[dict], channel_id: str = "", channel_title: str = "") -> list[dict]:
    """All of our videos in a result list."""
    ct = (channel_title or "").strip().lower()
    return [
        r for r in results
        if (channel_id and r.get("channel_id") == channel_id) or (ct and r.get("channel", "").strip().lower() == ct)
    ]


def check_keywords(keywords: list[str], method: str, channel_id: str, channel_title: str,
                   api_key: str = "", gl: str = "IN", progress=None, depth: int = 100) -> list[dict]:
    """Rank check for many keywords. method = 'live' (down to `depth`) or 'api'."""
    rows = []
    for i, kw in enumerate(keywords):
        try:
            res = search_api_results(kw, api_key, gl=gl) if method == "api" else search_page_results(
                kw, gl=gl, depth=depth, found=lambda out: our_ranks(out, channel_id, channel_title))
            mine = our_ranks(res, channel_id, channel_title)
            top = res[0] if res else {}
            rows.append({
                "keyword": kw,
                "our_best_position": mine[0]["position"] if mine else None,
                "our_video": mine[0]["title"] if mine else "",
                "our_video_id": mine[0]["video_id"] if mine else "",
                "our_videos_in_results": len(mine),
                "results_checked": len(res),
                "top_result": f"{top.get('title', '')} — {top.get('channel', '')}" if top else "",
                "top": {k: top.get(k, "") for k in ("video_id", "title", "channel", "channel_id", "views_text")} if top else None,
                "error": "",
            })
        except Exception as e:
            rows.append({"keyword": kw, "our_best_position": None, "our_video": "", "our_video_id": "",
                         "our_videos_in_results": 0, "results_checked": 0, "top_result": "", "error": str(e)[:200]})
        if progress:
            progress((i + 1) / len(keywords))
        if method == "live" and i < len(keywords) - 1:
            time.sleep(random.uniform(2.0, 4.0))
    return rows

