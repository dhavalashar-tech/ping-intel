"""YouTube Data API v3 + YouTube Analytics API v2 calls."""
import re

import pandas as pd
from googleapiclient.discovery import build


def _yt(creds):
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _yta(creds):
    return build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)


def public_yt(api_key):
    """Client for public data (e.g. comments) using a YouTube API key."""
    return build("youtube", "v3", developerKey=api_key, cache_discovery=False)


def my_channels(creds):
    """Channels the signed-in account authorised (for Brand Accounts: the one picked on the consent screen)."""
    resp = _yt(creds).channels().list(part="snippet,statistics", mine=True, maxResults=50).execute()
    return resp.get("items", [])


def run_report(creds, start, end, metrics, dimensions=None, sort=None, max_results=None, filters=None):
    args = dict(ids="channel==MINE", startDate=start, endDate=end, metrics=metrics)
    if dimensions:
        args["dimensions"] = dimensions
    if sort:
        args["sort"] = sort
    if max_results:
        args["maxResults"] = max_results
    if filters:
        args["filters"] = filters
    resp = _yta(creds).reports().query(**args).execute()
    cols = [h["name"] for h in resp.get("columnHeaders", [])]
    return pd.DataFrame(resp.get("rows", []), columns=cols)


def video_titles(creds, video_ids):
    titles = {}
    ids = list(video_ids)
    for i in range(0, len(ids), 50):
        resp = _yt(creds).videos().list(part="snippet", id=",".join(ids[i:i + 50])).execute()
        for v in resp.get("items", []):
            titles[v["id"]] = v["snippet"]["title"]
    return titles


SHORTS_MAX_SECONDS = 180          # up to 3 minutes, but only for uploads since the date below
SHORTS_3_MIN_SINCE = "2024-10-15"  # before this a Short was at most 60 seconds
SHORTS_SINCE = "2020-09-01"        # Shorts didn't exist before: an old short clip is a normal video


def _seconds(iso):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def video_details(creds, video_ids):
    """{video_id: {"title", "seconds", "live"}} for up to any number of ids."""
    out = {}
    ids = list(video_ids)
    for i in range(0, len(ids), 50):
        resp = _yt(creds).videos().list(part="snippet,contentDetails,liveStreamingDetails",
                                        id=",".join(ids[i:i + 50])).execute()
        for v in resp.get("items", []):
            out[v["id"]] = {"title": v["snippet"]["title"],
                            "published": v["snippet"].get("publishedAt", "")[:10],
                            "seconds": _seconds(v.get("contentDetails", {}).get("duration")),
                            "live": "liveStreamingDetails" in v}
    return out


def video_format(detail):
    if not detail:
        return "Unknown"
    if detail.get("live"):
        return "Live"
    secs, pub = detail.get("seconds"), str(detail.get("published") or "9999")[:10]
    if secs is not None and pub >= SHORTS_SINCE and secs <= (SHORTS_MAX_SECONDS if pub >= SHORTS_3_MIN_SINCE else 60):
        return "Short"
    return "Long-form"


def latest_uploads(creds, channel_id, n=10):
    """The channel's n most recent uploads: [{"video", "published"}], newest first."""
    ch = _yt(creds).channels().list(part="contentDetails", id=channel_id).execute().get("items", [])
    if not ch:
        return []
    uploads = ch[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    items = _yt(creds).playlistItems().list(part="contentDetails", playlistId=uploads,
                                            maxResults=min(50, n * 2)).execute().get("items", [])
    vids = [{"video": it["contentDetails"]["videoId"],
             "published": it["contentDetails"].get("videoPublishedAt", "")[:10]} for it in items]
    vids.sort(key=lambda v: v["published"], reverse=True)
    return vids[:n]

