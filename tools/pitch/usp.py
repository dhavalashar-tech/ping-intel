"""Creator USP: lifetime strengths and what content works best."""
import datetime as dt
import json

import pandas as pd
from googleapiclient.errors import HttpError

from tools.pitch import organic, voice
from tools.pitch import youtube_data as yd

METRICS = ("views,estimatedMinutesWatched,averageViewPercentage,likes,comments,shares,subscribersGained")


def lifetime_data(creds, channel_id, channel_info):
    """Top 50 videos of all time + lifetime format split + lifetime totals."""
    created = (channel_info or {}).get("snippet", {}).get("publishedAt", "")[:10] or "2006-01-01"
    start, end = max(created, "2006-01-01"), dt.date.today().isoformat()
    out = {"since": start}
    # 200 rather than 50, so a channel led by one format still has ten of the other
    try:
        top = yd.run_report(creds, start, end, METRICS, dimensions="video", sort="-views", max_results=200)
    except HttpError:
        top = yd.run_report(creds, start, end, METRICS, dimensions="video", sort="-views", max_results=50)
    if not top.empty:
        det = yd.video_details(creds, top["video"].tolist())
        top.insert(1, "title", top["video"].map(lambda v: det.get(v, {}).get("title", v)))
        top.insert(2, "format", top["video"].map(lambda v: yd.video_format(det.get(v))))
        top.insert(3, "length", top["video"].map(lambda v: det.get(v, {}).get("seconds")))
        top.insert(4, "published", top["video"].map(lambda v: det.get(v, {}).get("published", "")))
        top["likes"] = top["likes"].clip(lower=0)
        top["engagement_rate"] = ((top["likes"] + top["comments"] + top["shares"]) /
                                  top["views"].where(top["views"] > 0) * 100).fillna(0).round(2)
    out["top"] = top
    try:
        out["formats"] = yd.run_report(creds, start, end, "views,estimatedMinutesWatched,subscribersGained",
                                       dimensions="creatorContentType", sort="-views")
    except Exception:
        out["formats"] = pd.DataFrame()
    try:
        out["totals"] = yd.run_report(creds, start, end, "views,estimatedMinutesWatched,subscribersGained,likes,comments,shares")
    except Exception:
        out["totals"] = pd.DataFrame()
    return out


def _best(life):
    """The 50 videos the USP is built on, by the views they earned without ads."""
    return organic.ranked(life["top"]).head(50)


def _own(r):
    a = r.get("ad_views")
    return int(r["views"]) - (int(a) if a is not None and a == a else 0)


def _seen(r):
    """How much of it was watched, without ads where that was measured."""
    own = r.get("own_pct_viewed")
    return own if own is not None and own == own else r["averageViewPercentage"]


def _ads(r):
    """What to tell the AI about ads on this video."""
    s = organic.share(r)
    return "" if s < .1 else f' | {s:.0%} of its views were bought with ads and are not counted here' + (" (AD-LED)" if s >= organic.LED else "")


def _prompt(title, stats, life):
    top = _best(life)
    rows = "\n".join(
        f'{i + 1}. "{r["title"]}" | {r["format"]} | {int(r["length"] or 0)}s | posted {r["published"]} | '
        f'views={_own(r):,} | viewed on average={_seen(r):.0f}% | engagement={r["engagement_rate"]}% | '
        f'subs+={int(r["subscribersGained"])}{_ads(r)}'
        for i, (_, r) in enumerate(top.iterrows()))
    fm = life.get("formats")
    fm_txt = ", ".join(f'{r.iloc[0]}: {int(r["views"]):,} views, {int(r["subscribersGained"]):,} subs'
                       for _, r in fm.iterrows()) if fm is not None and not fm.empty else "n/a"
    schema = {
        "usp": "one punchy positioning line for brands (max 25 words)",
        "strengths": [{"title": "short strength", "evidence": "one sentence with numbers from the data"}],
        "content_that_works": [{"category": "content type/topic you identified from titles",
                                "video_numbers": ["the list numbers of every video in this category, as ints"],
                                "why": "one sentence with numbers", "examples": ["1-2 exact titles"]}],
        "formats": "one or two sentences on Shorts vs long-form performance",
        "best_for_brands": ["brand categories that fit, each with a short reason"],
        "watch_outs": ["1-3 honest weaknesses or risks a brand should know"],
    }
    return (f'You are a YouTube strategist at Ping Network writing the lifetime USP of the channel "{title}" '
            "for brand pitches.\n\n"
            f"Channel: {stats.get('subscriberCount', '?')} subscribers, {stats.get('viewCount', '?')} lifetime views, "
            f"{stats.get('videoCount', '?')} videos, data since {life['since']}.\n"
            f"Lifetime views by format: {fm_txt}.\n\n"
            f"Top {len(top)} videos of all time, by views that did not come from ads (views, % of video watched, engagement = likes+comments+shares / views, "
            f"subscribers gained):\n{rows}\n\n"
            "Group the videos into 3-6 content categories from their titles, and judge what works using views, "
            "engagement, % watched and subscribers gained. Use only this data; don't invent facts. "
            "\"viewed on average\" is the average part of a video that was watched: never write that viewers watch to the end or subscribe from it. "
            "Write big numbers with commas and rates with %. "
            "A video marked AD-LED got most of its views from ads: never use it as a strength, an example or proof of what works.\n\n"
            "Return ONLY a JSON object with exactly this structure (no markdown):\n"
            f"{json.dumps(schema, indent=1)}\n\n3-5 strengths. Write in English. Be specific and concise.")


def analyse(title, stats, life, api_key, model=None):
    if life["top"].empty:
        raise ValueError("No lifetime video data available.")
    data = voice.ask_json(_prompt(title, stats, life), api_key, model, max_tokens=3000)
    for k in ("strengths", "content_that_works", "best_for_brands", "watch_outs"):
        data.setdefault(k, [])
    best = _best(life)
    views = [_own(r) for _, r in best.iterrows()]          # the share is added up here, never taken from the AI
    for c in data["content_that_works"]:
        mine = {n for n in c.pop("video_numbers", []) if isinstance(n, int) and 1 <= n <= len(views)}
        c["share_of_top_views_pct"] = round(100 * sum(views[n - 1] for n in mine) / (sum(views) or 1)) if mine else None
        led = {str(r["title"]) for _, r in best.iterrows() if organic.share(r) >= organic.LED}
        c["examples"] = [x for x in c.get("examples", []) if not any(str(x).strip() and str(x).strip() in t for t in led)]
    data["without_ads"] = any(organic.share(r) >= .1 for _, r in best.iterrows())
    data.setdefault("usp", "")
    data.setdefault("formats", "")
    return data

