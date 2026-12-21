"""Thumbnail impressions and click-through rate (CTR) per video.

YouTube publishes these in the YouTube Reporting API (bulk daily files, report type channel_reach_basic_a1:
date, channel_id, video_id, video_thumbnail_impressions, video_thumbnail_impressions_ctr), not in the live
Analytics API. So the first time a channel is opened we switch on a daily reach report job for it; YouTube then
writes one file per day, and we download and add them up for the chosen date range.

The live Analytics API is tried first in case it supports the metrics for this project.
Needs: 'YouTube Reporting API' enabled in the Google Cloud project; uses the existing yt-analytics.readonly scope.
"""
import io
import datetime as dt

import pandas as pd
from google.auth.transport.requests import AuthorizedSession
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from tools.pitch import youtube_data as yd

REPORT_TYPE = "channel_reach_basic_a1"
JOB_NAME = "Ping Pitch - reach"


def _from_analytics(creds, start, end):
    """Live API attempt. Returns per-video DataFrame or None if the metrics aren't supported."""
    try:
        df = yd.run_report(creds, start, end, "videoThumbnailImpressions,videoThumbnailImpressionsClickRate",
                           dimensions="video", sort="-videoThumbnailImpressions", max_results=50)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    return pd.DataFrame({"video": df["video"], "impressions": df["videoThumbnailImpressions"].astype(float),
                         "ctr": df["videoThumbnailImpressionsClickRate"].astype(float)})


def _service(creds):
    return build("youtubereporting", "v1", credentials=creds, cache_discovery=False)


def ensure_job(creds):
    """Find or create this channel's reach-report job. Returns (job_id, created_now)."""
    svc = _service(creds)
    jobs = svc.jobs().list().execute().get("jobs", [])
    job = next((j for j in jobs if j.get("reportTypeId") == REPORT_TYPE), None)
    if job:
        return job["id"], False
    job = svc.jobs().create(body={"reportTypeId": REPORT_TYPE, "name": JOB_NAME}).execute()
    return job["id"], True


def _download(creds, url):
    r = AuthorizedSession(creds).get(url, timeout=60)
    r.raise_for_status()
    return pd.read_csv(io.BytesIO(r.content), dtype={"video_id": str, "date": str})


def _from_reporting(creds, start, end):
    job_id, created = ensure_job(creds)
    if created:
        return None, "started"
    svc = _service(creds)
    after = (dt.datetime.combine(start, dt.time()) - dt.timedelta(days=1)).isoformat() + "Z"
    reports, token = [], None
    while True:
        resp = svc.jobs().reports().list(jobId=job_id, startTimeAtOrAfter=after, pageToken=token).execute()
        reports += resp.get("reports", [])
        token = resp.get("nextPageToken")
        if not token:
            break
    if not reports:
        return None, "waiting"
    s, e = start.strftime("%Y%m%d"), end.strftime("%Y%m%d")
    frames, seen = [], set()
    for rep in sorted(reports, key=lambda r: r.get("createTime", ""), reverse=True):
        day = rep.get("startTime", "")[:10]
        if day in seen:                       # YouTube may re-issue a day; keep the newest file
            continue
        seen.add(day)
        if not (start.isoformat() <= day <= end.isoformat()):
            continue
        try:
            frames.append(_download(creds, rep["downloadUrl"]))
        except Exception:
            continue
    if not frames:
        return None, "waiting"
    df = pd.concat(frames, ignore_index=True)
    if "date" in df:
        df = df[(df["date"].astype(str) >= s) & (df["date"].astype(str) <= e)]
    df = df[df["video_id"].fillna("").astype(str) != ""]
    imp = df["video_thumbnail_impressions"].astype(float)
    ctr = df["video_thumbnail_impressions_ctr"].astype(float)
    if ctr.max() > 1:                         # given as a percentage
        ctr = ctr / 100
    df = df.assign(impressions=imp, clicks=imp * ctr)
    g = df.groupby("video_id", as_index=False)[["impressions", "clicks"]].sum()
    g["ctr"] = (g["clicks"] / g["impressions"].where(g["impressions"] > 0)).fillna(0) * 100
    g = g.rename(columns={"video_id": "video"}).sort_values("impressions", ascending=False)
    return g[["video", "impressions", "ctr"]].reset_index(drop=True), "ok"


def fetch(creds, start, end):
    """-> (per-video DataFrame or None, status). status: ok | started | waiting | error message."""
    df = _from_analytics(creds, start, end)
    if df is not None:
        return df.sort_values("impressions", ascending=False).reset_index(drop=True), "ok"
    try:
        return _from_reporting(creds, start, end)
    except HttpError as e:
        reason = str(getattr(e, "reason", e))
        if "has not been used" in reason or "disabled" in reason or "accessNotConfigured" in reason:
            return None, "The YouTube Reporting API isn't enabled in the Google Cloud project yet."
        return None, reason


def totals(df):
    if df is None or df.empty or df["impressions"].sum() <= 0:
        return {}
    imp = float(df["impressions"].sum())
    clicks = float((df["impressions"] * df["ctr"] / 100).sum())
    return {"impressions": imp, "ctr": clicks / imp * 100}

