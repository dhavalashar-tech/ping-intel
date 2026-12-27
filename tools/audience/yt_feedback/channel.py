"""Channel-wide data for a signed-in creator: channel info, latest videos, top comments, private analytics."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Callable

import requests

from .youtube import Comment, YouTubeError, _get, fetch_comments

ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
ANALYTICS_DAYS = 90


def fetch_my_channel(session: requests.Session) -> dict:
    data = _get(session, "channels", {"part": "snippet,statistics,contentDetails", "mine": "true"})
    items = data.get("items") or []
    if not items:
        raise YouTubeError("This Google account has no YouTube channel. Sign in with the account that owns the channel.")
    ch = items[0]
    sn, st = ch["snippet"], ch.get("statistics", {})
    return {
        "id": ch["id"],
        "title": sn.get("title", ""),
        "handle": sn.get("customUrl", ""),
        "description": (sn.get("description") or "")[:1500],
        "country": sn.get("country", ""),
        "subscribers": None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0) or 0),
        "views": int(st.get("viewCount", 0) or 0),
        "video_count": int(st.get("videoCount", 0) or 0),
        "uploads": ch["contentDetails"]["relatedPlaylists"]["uploads"],
    }


def _duration_seconds(iso: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def fetch_latest_videos(session: requests.Session, uploads_playlist: str, n: int) -> list[dict]:
    """The channel's n most recent public uploads, with views, likes and comment counts (about 2 quota units per 50)."""
    ids: list[str] = []
    page = None
    while len(ids) < n:
        params = {"part": "contentDetails", "playlistId": uploads_playlist, "maxResults": 50}
        if page:
            params["pageToken"] = page
        data = _get(session, "playlistItems", params)
        ids += [it["contentDetails"]["videoId"] for it in data.get("items", [])]
        page = data.get("nextPageToken")
        if not page:
            break
    ids = ids[:n]
    videos = []
    for i in range(0, len(ids), 50):
        data = _get(session, "videos", {"part": "snippet,statistics,contentDetails,status,paidProductPlacementDetails", "id": ",".join(ids[i:i + 50])})
        for v in data.get("items", []):
            if v.get("status", {}).get("privacyStatus") not in (None, "public"):
                continue  # only report on what the public (and sponsors) can see
            sn, st = v["snippet"], v.get("statistics", {})
            views = int(st.get("viewCount", 0) or 0)
            likes = int(st.get("likeCount", 0) or 0)
            comments = int(st.get("commentCount", 0) or 0)
            videos.append({
                "id": v["id"],
                "title": sn.get("title", ""),
                "published_at": sn.get("publishedAt", ""),
                "views": views,
                "likes": likes,
                "comment_count": comments,
                "duration_s": _duration_seconds(v.get("contentDetails", {}).get("duration", "")),
                "engagement_pct": round(100 * (likes + comments) / views, 2) if views else 0.0,
                "description": (sn.get("description") or "")[:600],
                "paid_promotion": bool(v.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement")),
            })
    order = {vid: i for i, vid in enumerate(ids)}
    return sorted(videos, key=lambda v: order.get(v["id"], 0))


def fetch_channel_comments(
    session: requests.Session,
    videos: list[dict],
    per_video: int,
    progress: Callable[[int, int, str], None] | None = None,
    api_key: str = "",
) -> tuple[list[Comment], list[str]]:
    """Top (most relevant) comments for each video. Returns (comments, titles of videos that were skipped).

    Comments are public, so they are read with the app's API key. Google's comment endpoints refuse a
    sign-in token that only has the read-only YouTube permission (they want a broader one), which made
    every video fail before. If no API key is given, the signed-in session is used.
    """
    if api_key:
        session = requests.Session()
    out: list[Comment] = []
    skipped: list[str] = []
    errors: list[str] = []
    for i, v in enumerate(videos, 1):
        if progress:
            progress(i, len(videos), v["title"])
        if not v["comment_count"]:
            continue
        try:
            cs = fetch_comments(v["id"], api_key, max_comments=per_video, order="relevance",
                                include_replies=False, session=session)
        except YouTubeError as e:
            if "quota" in str(e).lower():
                raise
            skipped.append(v["title"])
            errors.append(str(e))
            continue
        for c in cs:
            c.video_id = v["id"]
        out += cs
    if not out and errors:
        # Every video failed: show the real reason instead of "no comments".
        raise YouTubeError(f"Couldn't read comments from YouTube: {errors[0]}")
    return out, skipped


# ---------------- YouTube Analytics (private, needs the creator's sign-in) ----------------

def gender_label(g: str) -> str:
    """YouTube reports 'male', 'female' and 'user_specified' (also seen as 'genderUserSpecified')."""
    k = str(g).lower()
    if "female" in k:
        return "Female"
    if "male" in k:
        return "Male"
    return "Self-described"


def _report(session: requests.Session, **params) -> list[list]:
    end = date.today()
    start = end - timedelta(days=ANALYTICS_DAYS)
    q = {"ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(), **params}
    resp = session.get(ANALYTICS_URL, params=q, timeout=30)
    if resp.status_code != 200:
        raise YouTubeError(f"YouTube Analytics error {resp.status_code}: {resp.text[:200]}")
    return resp.json().get("rows") or []


def fetch_analytics(session: requests.Session, video_ids: list[str]) -> dict:
    """Private audience stats for the last 90 days. Each part is optional: small channels often get
    empty demographics (YouTube hides them below a privacy threshold), and a failure in one part
    doesn't stop the report."""
    out: dict = {"days": ANALYTICS_DAYS, "errors": []}

    def part(name: str, fn):
        try:
            out[name] = fn()
        except Exception as e:  # keep going; note it for the debug view
            out["errors"].append(f"{name}: {e}")

    def totals():
        rows = _report(session, metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost")
        if not rows:
            return {}
        v, mins, avd, avp, gained, lost = rows[0]
        return {"views": int(v), "watch_hours": round(mins / 60), "avg_view_duration_s": int(avd),
                "avg_view_pct": round(float(avp), 1), "subs_gained": int(gained), "subs_lost": int(lost)}

    def demographics():
        rows = _report(session, dimensions="ageGroup,gender", metrics="viewerPercentage", sort="gender,ageGroup")
        age: dict[str, float] = {}
        gender: dict[str, float] = {}
        for ag, g, pct in rows:
            ag = ag.replace("age", "").replace("-", "–")
            ag = ag[:-1] + "+" if ag.endswith("–") else ag
            age[ag] = age.get(ag, 0) + pct
            g = gender_label(g)
            gender[g] = gender.get(g, 0) + pct
        return {"age": {k: round(v, 1) for k, v in sorted(age.items())},
                "gender": {k: round(v, 1) for k, v in sorted(gender.items(), key=lambda kv: -kv[1])}}

    def countries():
        rows = _report(session, dimensions="country", metrics="views", sort="-views", maxResults=10)
        total = sum(r[1] for r in rows) or 1
        return [{"country": c, "views": int(v), "pct": round(100 * v / total, 1)} for c, v in rows]

    def cities():
        rows = _report(session, dimensions="city", metrics="views", sort="-views", maxResults=10)
        total = max((out.get("totals") or {}).get("views", 0), sum(r[1] for r in rows)) or 1      # of all views: YouTube names the city for a part of them only
        # Keep readable names only; YouTube may return some cities as internal codes like "/m/0abc".
        return [{"city": c, "views": int(v), "pct": round(100 * v / total, 1)} for c, v in rows if not str(c).startswith("/")]

    def subscribed():
        rows = _report(session, dimensions="subscribedStatus", metrics="views")
        total = sum(r[1] for r in rows) or 1
        return {s: round(100 * v / total, 1) for s, v in rows}

    def devices():
        rows = _report(session, dimensions="deviceType", metrics="views", sort="-views")
        total = sum(r[1] for r in rows) or 1
        return {d: round(100 * v / total, 1) for d, v in rows}

    def per_video():
        if not video_ids:
            return {}
        rows = _report(session, dimensions="video", metrics="views,averageViewDuration,averageViewPercentage",
                       filters="video==" + ",".join(video_ids[:200]), sort="-views", maxResults=200)
        return {vid: {"avg_view_duration_s": int(avd), "avg_view_pct": round(float(avp), 1)} for vid, _v, avd, avp in rows}

    part("totals", totals)
    part("demographics", demographics)
    part("countries", countries)
    part("cities", cities)
    part("subscribed", subscribed)
    part("devices", devices)
    part("per_video", per_video)
    return out


def channel_stats(videos: list[dict]) -> dict:
    """Simple numbers brands ask for, worked out from the latest videos."""
    if not videos:
        return {}
    dates = sorted(v["published_at"][:10] for v in videos if v.get("published_at"))
    per_month = None
    if len(dates) >= 2:
        span = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days or 1
        per_month = round((len(dates) - 1) * 30.4 / span, 1)
    return {
        "avg_views_per_video": round(sum(v["views"] for v in videos) / len(videos)),
        "avg_engagement_pct": round(sum(v["engagement_pct"] for v in videos) / len(videos), 2),
        "uploads_per_month": per_month,
        "paid_promotion_videos": sum(1 for v in videos if v.get("paid_promotion")),
    }

