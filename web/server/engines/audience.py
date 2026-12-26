"""Audience Voice Notes: one video's comments, or a connected channel's latest 20 videos."""
from __future__ import annotations

import re

import requests
from yt_feedback import analyze, channel_pdf, pdf_report, pipeline, youtube

from ..jobs import ToolError
from . import check
from ..settings import env


def _key() -> str:
    if not env("YOUTUBE_API_KEY") or not env("ANTHROPIC_API_KEY"):
        raise ToolError("This tool needs the YouTube and Claude keys. An admin can see what's missing on the Admin page.")
    return env("YOUTUBE_API_KEY")


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s or "").strip("-")[:60] or "report"


def cited(lookup: dict, *groups) -> dict:
    """Only the comments the report quotes, so the page doesn't carry hundreds it never shows."""
    ids = {i for g in groups for item in g for i in (getattr(item, "example_ids", None) or getattr(item, "evidence_ids", None) or [])}
    return {i: {k: getattr(lookup[i], k) for k in ("author", "text", "likes")} for i in ids if i in lookup}


def video_payload(video: dict, rep, lookup: dict, n: int) -> dict:
    return {"kind": "video", "title": video["title"], "video": video, "report": rep.model_dump(), "comments_read": n,
            "quotes": cited(lookup, rep.themes, rep.questions, rep.requests, rep.complaints, rep.praise)}


def video(url: str, max_comments: int, language: str):
    vid = youtube.extract_video_id(url)

    def run(say):
        key = _key()
        with requests.Session() as s:
            say("Reading the video", .1)
            v = youtube.fetch_video_info(vid, key, s)
            say("Collecting viewer comments", .25)
            comments = youtube.fetch_comments(vid, key, max_comments=max_comments, session=s)
            if len(comments) < .9 * min(v.get("comment_count") or 0, max_comments):      # fewer than there should be: ask once more, before any AI cost
                comments = max(comments, youtube.fetch_comments(vid, key, max_comments=max_comments, session=s), key=len)
        if not comments:
            raise ToolError("This video has no viewer comments yet, so there is nothing to analyse.")
        say(f"Claude is reading {len(comments):,} comments (1 to 2 minutes)", .5)
        rep, lookup, usage = analyze.analyze_comments(v, comments, language=language)
        say("Checking what was written against the comments", .8)
        done, note = check.safely(lambda: check.video_notes(rep.model_dump(), v, lookup))
        rep = analyze.FeedbackReport.model_validate(done)
        say("Making the PDF", .92)
        pdf = pdf_report.render_pdf(v, rep, lookup, usage)
        return {**video_payload(v, rep, lookup, len(comments)), "checked": note,
                "coverage": {"total": v.get("comment_count") or 0, "asked": max_comments, "read": len(comments)}}, pdf, f"Audience-Voice-{slug(v['title'])}.pdf"
    return run


def channel_payload(ch: dict, videos: list, profile, lookup: dict, n: int) -> dict:
    return {"kind": "channel", "title": ch["title"], "channel": ch, "profile": profile.model_dump(), "comments_read": n,
            "videos_read": len(videos), "quotes": cited(lookup, profile.interests, profile.brand_mentions, profile.brand_fit)}


def channel(creds, language: str):
    """creds: read-only Google access the channel's owner gave through Pitch or Diagnosis."""
    def run(say):
        from google.auth.transport.requests import AuthorizedSession
        from yt_feedback.channel_analyze import ChannelProfile
        key = _key()
        say("Reading the latest 20 videos", .1)
        res, _ = pipeline.run_channel_report(
            AuthorizedSession(creds), per_video=50, language=language, api_key=key,
            progress=lambda i, n, t: say(f"Collecting comments, video {i} of {n}", .15 + .3 * i / n),
            wait=lambda f: (say("Claude is reading the comments (1 to 3 minutes)", .5), f())[1])
        lookup = {k: youtube.Comment(**v) for k, v in res["lookup"].items()}
        say("Checking what was written against the comments", .8)
        done, note = check.safely(lambda: check.channel_notes(res["profile"], res["channel"], res["videos"], res["analytics"], lookup))
        profile = ChannelProfile.model_validate(done)
        say("Making the PDF", .92)
        pdf = channel_pdf.render_channel_pdf(res["channel"], res["videos"], profile, lookup, res["analytics"], res["usage"])
        out = channel_payload(res["channel"], res["videos"], profile, lookup, res["cost"]["comments"])
        out["checked"] = note
        out["coverage"] = {"total": sum(x.get("comment_count") or 0 for x in res["videos"]), "asked": 50 * len(res["videos"]), "read": out["comments_read"]}
        return out, pdf, f"Audience-Profile-{slug(res['channel']['title'])}.pdf"
    return run
