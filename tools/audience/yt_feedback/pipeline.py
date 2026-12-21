"""One channel report, start to finish. Used by the web app and by the monthly refresh job."""
from __future__ import annotations

from typing import Callable

import requests

from . import channel as yt
from . import channel_analyze
from .costs import CountingSession
from .storage import build_record

CHANNEL_VIDEOS = 20


def run_channel_report(
    session: requests.Session,
    per_video: int = 50,
    language: str = "English",
    contact_email: str = "",
    channel: dict | None = None,
    say: Callable[[str], None] = lambda msg: None,
    progress: Callable[[int, int, str], None] | None = None,
    wait: Callable[[Callable], object] | None = None,
    api_key: str = "",
) -> tuple[dict, dict]:
    """Returns (result for display, record for the database). result["cost"] holds the YouTube units used.

    `wait`, if given, runs the slow AI step (it gets a no-argument function and returns its result), so
    the web page can show something fun while it runs."""
    session = CountingSession(session)
    ch = channel or yt.fetch_my_channel(session)
    say("🎬 Lining up your latest videos...")
    videos = yt.fetch_latest_videos(session, ch["uploads"], CHANNEL_VIDEOS)
    if not videos:
        raise ValueError("No public videos found on this channel.")
    comments, skipped = yt.fetch_channel_comments(session, videos, per_video, progress=progress, api_key=api_key)
    say(f"💬 Collected {len(comments):,} comments from {len(videos)} videos.")
    say("📊 Peeking at your YouTube Analytics...")
    analytics = yt.fetch_analytics(session, [v["id"] for v in videos])
    per = analytics.get("per_video") or {}
    for v in videos:
        v.update(per.get(v["id"], {}))
    say(f"🔥 Cooking your report from {len(comments):,} comments. This usually takes 1 to 3 minutes...")

    def analyze():
        return channel_analyze.analyze_channel(ch, videos, comments, analytics, language=language)
    profile, lookup, usage = wait(analyze) if wait else analyze()
    pdump = profile.model_dump()
    result = {
        "channel": {**ch, "contact_email": contact_email}, "videos": videos, "analytics": analytics,
        "usage": usage, "skipped": skipped, "profile": pdump,
        "lookup": {k: c.to_dict() for k, c in lookup.items()},
        "cost": {"youtube_units": session.data_units + (1 if channel else 0),  # +1: the channel lookup at sign-in
                 "analytics_calls": session.analytics_calls, "comments": len(comments), "videos": len(videos)},
    }
    record = build_record(ch, videos, analytics, pdump, len(comments), usage, language,
                          stats=yt.channel_stats(videos), contact_email=contact_email)
    return result, record

