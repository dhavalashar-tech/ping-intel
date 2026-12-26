"""Fetch comments for a YouTube video through the YouTube Data API v3."""
from __future__ import annotations

import re
from collections import Counter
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
    parent_id: str = ""  # the comment this one replies to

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


def comment_link(video_id: str, comment_id: str) -> str:
    """The comment on YouTube, highlighted. '' for an id that YouTube would not give."""
    ok = re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or "") and re.fullmatch(r"[A-Za-z0-9_.-]{12,120}", comment_id or "")
    return f"https://www.youtube.com/watch?v={video_id}&lc={comment_id}" if ok else ""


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
    """Fetch top-level comments and their replies.

    Each page costs 1 unit of the 10,000/day default quota and returns up to 100 threads. A comment that YouTube lists
    on two pages is kept once. What is written to info:
      pages         every page of the comment list was read to its end
      threads_left  reply threads that were not read to their end, because of max_comments or MAX_THREADS
      threads_short reply threads read to their end that still hold fewer replies than YouTube counts
      repeats       listings that YouTube gave twice
      complete      pages, and no thread left. Nothing that YouTube offered was skipped
    """
    session = session or requests.Session()
    out: list[Comment] = []
    replies: dict[str, int] = {}          # thread -> how many replies YouTube counts
    more: list[str] = []                  # YouTube hands over only the first few replies of a thread with the page
    ended: set[str] = set()               # threads whose replies were read to the last page
    page_token = None
    have: set[str] = set()
    pages, repeats = False, 0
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
        data, cut = _get(session, "commentThreads", params), False
        for item in data.get("items", []):
            top = item["snippet"]["topLevelComment"]
            ts = top["snippet"]
            owner = item["snippet"].get("channelId", "")
            if top["id"] in have:
                repeats += 1
                continue
            if len(out) >= max_comments:                     # the limit was reached and this page holds more
                cut = True
                break
            have.add(top["id"])
            replies[top["id"]] = int(item["snippet"].get("totalReplyCount", 0))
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
                if replies[top["id"]] > len(inline):
                    more.append(top["id"])
                else:
                    ended.add(top["id"])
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
                        parent_id=top["id"],
                        **_who(rs, owner),
                    ))
        page_token = data.get("nextPageToken")
        if cut:
            break
        if not page_token:
            pages = True
            break
    for parent in more[:MAX_THREADS]:
        page_token = None
        while len(out) < max_comments:
            params = {"part": "snippet", "parentId": parent, "maxResults": 100, "textFormat": "plainText", "key": api_key}
            data = _get(session, "comments", {**params, **({"pageToken": page_token} if page_token else {})})
            for r in data.get("items", []):
                rs = r["snippet"]
                if r["id"] not in have:
                    have.add(r["id"])
                    out.append(Comment(id=r["id"], author=rs.get("authorDisplayName", ""), text=rs.get("textOriginal") or rs.get("textDisplay", ""),
                                       likes=int(rs.get("likeCount", 0)), reply_count=0, published_at=rs.get("publishedAt", ""), is_reply=True, parent_id=parent, **_who(rs, owner)))
            page_token = data.get("nextPageToken")
            if not page_token:
                ended.add(parent)
                break
    dropped = {c.parent_id for c in out[max_comments:] if c.parent_id}     # replies that came with a page and went over the limit
    pages = pages and all(c.is_reply for c in out[max_comments:])
    out = out[:max_comments]
    got = Counter(c.parent_id for c in out if c.is_reply)
    left = [t for t, n in replies.items() if n and (t in dropped or t not in ended)]
    if info is not None:
        info.update(pages=pages, threads_left=len(left), threads_short=sum(got[t] < n for t, n in replies.items() if t not in left), repeats=repeats, complete=pages and not left)
    return out
