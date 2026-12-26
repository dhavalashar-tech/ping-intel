"""Fetch comments for a YouTube video through the YouTube Data API v3."""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict

import requests

API_BASE = "https://www.googleapis.com/youtube/v3"

_ID_PATTERNS = [
    r"(?:v=|/shorts/|/embed/|/live/|youtu\.be/)([A-Za-z0-9_-]{11})",
    r"^([A-Za-z0-9_-]{11})$",
]


@dataclass
class Comment:
    id: str
    author: str
    text: str
    likes: int
    reply_count: int
    published_at: str
    is_reply: bool = False
    video_id: str = ""  # set in channel mode, so each comment knows which video it came from
    author_id: str = ""  # the commenter's channel, only used to count people once; never shown or sent to AI
    is_owner: bool = False  # written by the channel itself

    def to_dict(self) -> dict:
        return asdict(self)


class YouTubeError(RuntimeError):
    pass


def extract_video_id(url_or_id: str) -> str:
    s = url_or_id.strip()
    for pat in _ID_PATTERNS:
        m = re.search(pat, s)
        if m:
            return m.group(1)
    raise ValueError(f"Could not find a YouTube video id in: {url_or_id!r}")


def _get(session: requests.Session, path: str, params: dict) -> dict:
    # With a signed-in creator the session carries an OAuth token instead of an API key.
    params = {k: v for k, v in params.items() if not (k == "key" and not v)}
    resp = session.get(f"{API_BASE}/{path}", params=params, timeout=30)
    if resp.status_code != 200:
        try:
            err = resp.json()["error"]
            reason = (err.get("errors") or [{}])[0].get("reason", "")
            msg = f"{err.get('message')} ({reason})"
        except Exception:
            msg = resp.text[:300]
        if "commentsDisabled" in msg:
            raise YouTubeError("Comments are turned off for this video.")
        if "quotaExceeded" in msg:
            raise YouTubeError("YouTube API daily quota is used up. Try again tomorrow or raise the quota in Google Cloud.")
        raise YouTubeError(f"YouTube API error {resp.status_code}: {msg}")
    return resp.json()


def fetch_video_info(video_id: str, api_key: str, session: requests.Session | None = None) -> dict:
    session = session or requests.Session()
    data = _get(session, "videos", {"part": "snippet,statistics", "id": video_id, "key": api_key})
    items = data.get("items") or []
    if not items:
        raise YouTubeError(f"Video {video_id} not found (it may be private or deleted).")
    sn, st = items[0]["snippet"], items[0].get("statistics", {})
    return {
        "id": video_id,
        "title": sn.get("title", ""),
        "channel": sn.get("channelTitle", ""),
        "published_at": sn.get("publishedAt", ""),
        "description": (sn.get("description") or "")[:1500],
        "views": int(st.get("viewCount", 0) or 0),
        "likes": int(st.get("likeCount", 0) or 0),
        "comment_count": int(st.get("commentCount", 0) or 0),
    }


def _who(sn: dict, owner: str) -> dict:
    a = (sn.get("authorChannelId") or {}).get("value", "")
    return {"author_id": a, "is_owner": bool(a) and a == (owner or sn.get("channelId", ""))}


MAX_THREADS = 100          # long reply threads opened one by one; each costs 1 unit of the daily quota


def fetch_comments(
    video_id: str,
    api_key: str,
    max_comments: int = 500,
    order: str = "relevance",
    include_replies: bool = True,
    session: requests.Session | None = None,
    info: dict | None = None,
) -> list[Comment]:
    """Fetch top-level comments (plus the replies the API returns inline).

    Each page costs 1 unit of the 10,000/day default quota and returns up to 100 threads. A comment that YouTube lists
    on two pages is kept once. info["complete"] tells whether every page was
    read to the end, info["threads_left"] how many long reply threads were over the limit and only partly read.
    """
    session = session or requests.Session()
    out: list[Comment] = []
    long_threads: list[str] = []          # YouTube hands over only the first few replies of a thread with the page
    page_token = None
    have: set[str] = set()
    whole = False
    while len(out) < max_comments:
        params = {
            "part": "snippet,replies" if include_replies else "snippet",
            "videoId": video_id,
            "maxResults": 100,
            "order": order,
            "textFormat": "plainText",
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token
        data = _get(session, "commentThreads", params)
        for item in data.get("items", []):
            top = item["snippet"]["topLevelComment"]
            ts = top["snippet"]
            owner = item["snippet"].get("channelId", "")
            if top["id"] in have:
                continue
            have.add(top["id"])
            out.append(Comment(
                id=top["id"],
                author=ts.get("authorDisplayName", ""),
                text=ts.get("textOriginal") or ts.get("textDisplay", ""),
                likes=int(ts.get("likeCount", 0)),
                reply_count=int(item["snippet"].get("totalReplyCount", 0)),
                published_at=ts.get("publishedAt", ""),
                **_who(ts, owner),
            ))
            if include_replies:
                inline = (item.get("replies") or {}).get("comments", [])
                if int(item["snippet"].get("totalReplyCount", 0)) > len(inline):
                    long_threads.append(top["id"])
                for r in inline:
                    rs = r["snippet"]
                    if r["id"] in have:
                        continue
                    have.add(r["id"])
                    out.append(Comment(
                        id=r["id"],
                        author=rs.get("authorDisplayName", ""),
                        text=rs.get("textOriginal") or rs.get("textDisplay", ""),
                        likes=int(rs.get("likeCount", 0)),
                        reply_count=0,
                        published_at=rs.get("publishedAt", ""),
                        is_reply=True,
                        **_who(rs, owner),
                    ))
            if len(out) >= max_comments:
                break
        page_token = data.get("nextPageToken")
        if not page_token:
            whole = True
            break
    for parent in long_threads[:MAX_THREADS]:
        page_token = None
        while len(out) < max_comments:
            params = {"part": "snippet", "parentId": parent, "maxResults": 100, "textFormat": "plainText", "key": api_key}
            data = _get(session, "comments", {**params, **({"pageToken": page_token} if page_token else {})})
            for r in data.get("items", []):
                rs = r["snippet"]
                if r["id"] not in have:
                    have.add(r["id"])
                    out.append(Comment(id=r["id"], author=rs.get("authorDisplayName", ""), text=rs.get("textOriginal") or rs.get("textDisplay", ""),
                                       likes=int(rs.get("likeCount", 0)), reply_count=0, published_at=rs.get("publishedAt", ""), is_reply=True, **_who(rs, "")))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        whole = whole and not page_token
    if info is not None:
        info.update(complete=whole, threads_left=max(0, len(long_threads) - MAX_THREADS))
    return out[:max_comments]

