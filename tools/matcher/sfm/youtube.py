"""YouTube Data API helpers: video IDs, metadata and transcripts."""
from __future__ import annotations

import re
from datetime import datetime, timezone

import requests

API = "https://www.googleapis.com/youtube/v3"
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_video_id(url_or_id: str) -> str | None:
    """Accept a full URL (watch, youtu.be, shorts, embed, live) or a bare 11-char ID."""
    s = (url_or_id or "").strip()
    if _ID_RE.match(s):
        return s
    patterns = [
        r"[?&]v=([A-Za-z0-9_-]{11})",
        r"youtu\.be/([A-Za-z0-9_-]{11})",
        r"/shorts/([A-Za-z0-9_-]{11})",
        r"/embed/([A-Za-z0-9_-]{11})",
        r"/live/([A-Za-z0-9_-]{11})",
    ]
    for p in patterns:
        m = re.search(p, s)
        if m:
            return m.group(1)
    return None


def parse_duration(iso: str) -> int:
    """ISO-8601 duration (PT1H2M3S) -> seconds."""
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def fmt_duration(sec: int) -> str:
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def get_videos(ids: list[str], api_key: str) -> dict[str, dict]:
    """Fetch metadata for up to 50 videos per call. Returns {video_id: info}."""
    out: dict[str, dict] = {}
    ids = [i for i in dict.fromkeys(ids) if i]
    for start in range(0, len(ids), 50):
        chunk = ids[start:start + 50]
        r = requests.get(
            f"{API}/videos",
            params={"part": "snippet,contentDetails,statistics", "id": ",".join(chunk), "key": api_key},
            timeout=20,
        )
        if r.status_code != 200:
            raise RuntimeError(f"YouTube Data API error {r.status_code}: {r.text[:300]}")
        for item in r.json().get("items", []):
            sn, cd, st = item.get("snippet", {}), item.get("contentDetails", {}), item.get("statistics", {})
            published = sn.get("publishedAt", "")
            age_days = None
            if published:
                dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
                age_days = (datetime.now(timezone.utc) - dt).days
            thumbs = sn.get("thumbnails", {})
            thumb = (thumbs.get("maxres") or thumbs.get("high") or thumbs.get("medium") or {}).get("url", "")
            out[item["id"]] = {
                "id": item["id"],
                "title": sn.get("title", ""),
                "description": sn.get("description", ""),
                "tags": sn.get("tags", []) or [],
                "channel": sn.get("channelTitle", ""),
                "channel_id": sn.get("channelId", ""),
                "published": published,
                "age_days": age_days,
                "category_id": sn.get("categoryId", ""),
                "language": sn.get("defaultAudioLanguage") or sn.get("defaultLanguage") or "",
                "duration_s": parse_duration(cd.get("duration", "")),
                "views": int(st.get("viewCount", 0) or 0),
                "likes": int(st.get("likeCount", 0) or 0),
                "comments": int(st.get("commentCount", 0) or 0),
                "thumbnail": thumb,
                "url": f"https://www.youtube.com/watch?v={item['id']}",
            }
    return out


def get_transcript(video_id: str, languages=("en", "en-IN", "hi")) -> str:
    """Best-effort transcript text. Returns '' if captions are unavailable."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        return ""
    try:
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=list(languages))
        return " ".join(s.text for s in fetched)
    except Exception:
        pass
    try:  # older library versions
        rows = YouTubeTranscriptApi.get_transcript(video_id, languages=list(languages))  # type: ignore[attr-defined]
        return " ".join(r["text"] for r in rows)
    except Exception:
        return ""

