"""Audience Voice Notes: one video's comments, or a connected channel's latest 20 videos."""
from __future__ import annotations

import re

import requests
from yt_feedback import analyze, channel_pdf, counted_pdf, pdf_report, pipeline, youtube

from tools.engine import comments as engine, design, habits, manager

from ..jobs import ToolError
from . import check
from ..settings import env


def _key() -> str:
    if not env("YOUTUBE_API_KEY") or not env("ANTHROPIC_API_KEY"):
        raise ToolError("This tool needs the YouTube and Claude keys. An admin can see what's missing on the Admin page.")
    return env("YOUTUBE_API_KEY")


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s or "").strip("-")[:60] or "report"


def cited(lookup: dict, *groups, video: str = "") -> dict:
    """Only the comments the report quotes, so the page doesn't carry hundreds it never shows. With a link to each where YouTube has one."""
    of = lambda x, k: x.get(k) if isinstance(x, dict) else getattr(x, k, None)  # noqa: E731
    ids = {i for g in groups for item in g for i in (of(item, "example_ids") or of(item, "evidence_ids") or [])}
    link = lambda c: youtube.comment_link(c.video_id or video, c.id)  # noqa: E731
    return {i: {**{k: getattr(lookup[i], k) for k in ("author", "text", "likes")}, **({"link": link(lookup[i])} if link(lookup[i]) else {})} for i in ids if i in lookup}


def video_payload(video: dict, rep, lookup: dict, n: int) -> dict:
    return {"kind": "video", "title": video["title"], "video": video, "report": rep.model_dump(), "comments_read": n,
            "quotes": cited(lookup, rep.themes, rep.questions, rep.requests, rep.complaints, rep.praise, getattr(rep, "opportunities", []), getattr(rep, "why", []), video=video.get("id", ""))}


def video(url: str, max_comments: int, language: str):
    vid = youtube.extract_video_id(url)

    def run(say):
        key = _key()
        with requests.Session() as s:
            say("Reading the video", .1)
            v = youtube.fetch_video_info(vid, key, s)
            say("Collecting viewer comments", .25)
            def collect():                                            # the comments and what is known about THIS attempt stay together
                info: dict = {}
                return youtube.fetch_comments(vid, key, max_comments=max_comments, session=s, info=info), info
            comments, info = collect()
            if len(comments) < .9 * min(v.get("comment_count") or 0, max_comments):      # fewer than there should be: ask once more, before any AI cost
                comments, info = max((comments, info), collect(), key=lambda x: len(x[0]))
        if not comments:
            raise ToolError("This video has no viewer comments yet, so there is nothing to analyse.")
        if counted():
            return _counted(v, comments, max_comments, language, {"complete": False, "pages": info.get("complete", False), **info}, say)
        say(f"Claude is reading {len(comments):,} comments (1 to 2 minutes)", .5)
        rep, lookup, usage = analyze.analyze_comments(v, comments, language=language)
        say("Checking what was written against the comments", .8)
        done, note = check.safely(lambda: check.video_notes(rep.model_dump(), v, lookup))
        rep = analyze.FeedbackReport.model_validate(done)
        say("Making the PDF", .92)
        design.offer(lambda: pdf_report.render_pdf(v, rep, lookup, usage))
        pdf = pdf_report.render_pdf(v, rep, lookup, usage)
        return {**video_payload(v, rep, lookup, len(comments)), "method": "estimate", "checked": note,
                "coverage": {"total": v.get("comment_count") or 0, "asked": max_comments, "read": len(comments)}}, pdf, f"Audience-Voice-{slug(v['title'])}.pdf"
    return run


def counted() -> bool:
    """AUDIENCE_NOTES=estimate in the settings brings back the earlier way, where one AI reads all comments at once and estimates."""
    return env("AUDIENCE_NOTES", "count").lower() != "estimate"


def _counted(v: dict, comments: list, asked: int, language: str, complete: dict | bool, say):
    """Every comment labelled, every number counted by code, every line read twice."""
    try:
        rep, lookup, more = check.safely(lambda: engine.notes(v, comments, language, asked, complete, say))
    except engine.TooFew as e:
        n = e.args[0]
        raise ToolError(f"Only {n} viewer {'comment was' if n == 1 else 'comments were'} found on this video. That is too few for a report, so nothing was read and no run was used.")
    r = more["receipt"]
    n = r["read"] + sum(r["left_out"].values())              # everything that was looked at; only failures are missing
    rep = analyze.CountedReport.model_validate({**rep, "counted": r["read"], "notes": more["say"] + [more["note"]]})
    say("Making the PDF", .92)
    design.offer(lambda: counted_pdf.render(v, rep, lookup))
    pdf = counted_pdf.render(v, rep, lookup)
    return {**video_payload(v, rep, lookup, n), "method": "count", "manifest": more["manifest"], "checked": more["note"],
            "coverage": {"total": v.get("comment_count") or 0, "asked": asked, "read": n}, "receipt": r, "audit": more["audit"], "usage": more["usage"], "told": more["say"]}, pdf, f"Audience-Voice-{slug(v['title'])}.pdf"


def channel_payload(ch: dict, videos: list, profile, lookup: dict, n: int, voice: dict | None = None) -> dict:
    voice = voice or habits.none(habits.UNSURE)
    return {"kind": "channel", "title": ch["title"], "channel": ch, "profile": profile.model_dump(), "comments_read": n, "voice": voice,
            "videos_read": len(videos), "quotes": cited(lookup, profile.interests, profile.brand_mentions, profile.brand_fit, voice["why"], voice["asks"])}


def readable(p, videos: list[dict]):
    """The AI's working codes as words: "(v18)" goes, "v1" becomes the video's title, "engagement_pct 3.53" a percentage, 2514319 gets its commas."""
    if isinstance(p, dict):
        return {k: v if k in ("video", "example_ids", "evidence_ids") else readable(v, videos) for k, v in p.items()}
    if isinstance(p, list):
        return [readable(x, videos) for x in p]
    if not isinstance(p, str):
        return p

    def title(m):
        n = int(m[1])
        return f"“{re.split(r'[|#]', videos[n - 1]['title'])[0].strip()[:60]}”" if 1 <= n <= len(videos) else m[0]
    p = re.sub(r"\s*\((?:videos?\s+)?v\d+(?:\s*(?:,|and|&)\s*v\d+)*\)", "", p)
    p = re.sub(r"\bv(\d{1,2})\b", title, p)
    p = re.sub(r"\bengagement_pct\b\s*(?:of|is|:|=)?\s*(\d+(?:\.\d+)?)%?", r"engagement \1%", p).replace("engagement_pct", "engagement")
    return re.sub(r"(?<![\d.,/#=_-])\d{5,}(?![\d.,/_-]*\d)", lambda m: f"{int(m[0]):,}", p)


def counted_profile(p: dict, lookup: dict, seed: str, usage: dict | None = None) -> dict:
    """The mood and the share of each interest, counted over the comments instead of estimated. Without a count there is no report."""
    names = {f"t{n}": f"{x['name']}: {x['summary']}" for n, x in enumerate(p["interests"], 1)}
    try:
        t = engine.tally({i: c.text for i, c in lookup.items() if not c.is_owner}, names, str(seed), usage=usage)
    except RuntimeError as e:
        raise manager.SendBack(f"This report was not released because the comments could not be counted. {e}. Please run it again.") from e
    p["sentiment"].update(t["mood"])
    for n, x in enumerate(p["interests"], 1):
        x["share_pct"] = t["shares"][f"t{n}"]
    p["interests"].sort(key=lambda x: -x["share_pct"])       # biggest first, now that they are counted
    if len(lookup) < manager.FEW_COMMENTS:
        for x in p["brand_fit"]:
            x["fit"] = "possible"                            # a handful of comments can't make a brand a strong fit
    p["sponsor_pitch"] = ""
    return {k: v for k, v in t.items() if k not in ("moods", "shares")}


def counting(lookup: dict, t: dict, skipped: list) -> str:
    """Where every collected comment went, always the same list, also when a number is 0."""
    own, empty = sum(c.is_owner for c in lookup.values()), sum(not c.is_owner and not c.text.strip() for c in lookup.values())
    return (f"Where every comment went: {len(lookup):,} collected = {t['read']:,} counted for the mood and the interests + {own:,} from the channel itself + {empty:,} empty + "
            f"{t['disputed']:,} left out after a second AI objected + {len(lookup) - t['read'] - own - empty - t['disputed']:,} unreadable. These are the top comments of each video, without the replies under them."
            + (f" The comments of {len(skipped):,} {'video' if len(skipped) == 1 else 'videos'} could not be collected." if skipped else ""))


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
        res["profile"] = readable(res["profile"], res["videos"])
        say("Counting moods and interests over the comments", .7)
        usage: dict = {}
        tally = check.safely(lambda: counted_profile(res["profile"], lookup, res["channel"]["id"] if "id" in res["channel"] else res["channel"]["title"], usage))
        voice, record = check.safely(lambda: habits.read(res["videos"], lookup, language, str(res["channel"].get("id") or res["channel"]["title"]), usage, lambda t, f: say(t, .72 + .1 * f)))
        say("Checking what was written against the comments", .83)
        done, note = check.safely(lambda: check.channel_notes(res["profile"], res["channel"], res["videos"], res["analytics"], lookup))
        profile, line = ChannelProfile.model_validate(done), counting(lookup, tally, res.get("skipped") or [])
        say("Making the PDF", .92)
        draw = lambda: channel_pdf.render_channel_pdf(res["channel"], res["videos"], profile, lookup, res["analytics"], res["usage"], line, voice)  # noqa: E731
        design.offer(draw)
        pdf = draw()
        out = channel_payload(res["channel"], res["videos"], profile, lookup, res["cost"]["comments"], voice)
        if record:
            out["manifest"] = record
        out["checked"], out["tally"], out["usage"], out["counting"] = note, tally, usage, line
        out["coverage"] = {"total": sum(x.get("comment_count") or 0 for x in res["videos"]), "asked": 50 * len(res["videos"]), "read": out["comments_read"]}
        return out, pdf, f"Audience-Profile-{slug(res['channel']['title'])}.pdf"
    return run
