"""Diagnosis-mode video strategy: compare a creator's best-ever videos, what they upload now,
and what performs now — per format — and turn it into concrete action points (via Claude).
"""
import json

from tools.pitch import voice as _v


def _vid(r, views_key="views"):
    try:
        v = int(float(r.get(views_key, 0) or 0))
    except (TypeError, ValueError):
        v = 0
    def _int(key):
        try:
            return int(float(r.get(key, 0) or 0))
        except (TypeError, ValueError):
            return 0
    return {
        "title": str(r.get("title") or r.get("video", ""))[:90],
        "views": v,
        "pct_viewed": round(float(r.get("averageViewPercentage", 0) or 0)),
        "engagement": round(float(r.get("engagement_rate", 0) or 0), 2),
        "published": str(r.get("published", ""))[:10],
        "subs": _int("subscribersGained"),
        "shares": _int("shares"),
        # Saves = videos added to any playlist (YouTube Analytics API: videosAddedToPlaylists)
        "saves": _int("videosAddedToPlaylists") or _int("saves"),
    }


def _is_short(series):
    return series.astype(str).eq("Short")


def build_lists(lifetime_top, period_videos, recent_df, start, end):
    """-> {"Shorts": {all_time, recent, top_period}, "Long-form": {...}} (plain dicts, top 10 each)."""
    s, e = str(start)[:10], str(end)[:10]
    out = {}
    for label, want_short in (("Shorts", True), ("Long-form", False)):
        at, tp, rc = [], [], []
        if lifetime_top is not None and not lifetime_top.empty and "format" in lifetime_top:
            d = lifetime_top[_is_short(lifetime_top["format"]) == want_short]
            at = [_vid(r) for _, r in d.head(10).iterrows()]
        if period_videos is not None and not period_videos.empty and "format" in period_videos:
            d = period_videos[_is_short(period_videos["format"]) == want_short]
            d = d.sort_values("views", ascending=False)
            tp = [_vid(r) for _, r in d.head(10).iterrows()]
        if recent_df is not None and not recent_df.empty and "format" in recent_df:
            d = recent_df[_is_short(recent_df["format"]) == want_short].copy()
            pub = d["published"].astype(str).str[:10]
            d = d[(pub >= s) & (pub <= e)].sort_values("published", ascending=False)
            rc = [_vid(r) for _, r in d.head(10).iterrows()]
        out[label] = {"all_time": at, "recent": rc, "top_period": tp}
    return out


def has_data(lists):
    return any(any(v.values()) for v in lists.values())


PROMPT = """You are a YouTube strategist advising a creator. The reporting period is {start} to {end}.

For each format (Shorts and Long-form) you get three lists of the creator's own videos:
- all_time: their best-ever videos by lifetime views (what the audience loved most)
- recent: what they actually UPLOADED during this period
- top_period: what got the most VIEWS during this period (older or newer)

Compare the three for each format and judge: is what they're uploading now aligned with what performs
best (all-time and this period)? Which themes/styles should they make MORE of, and which to drop?
Be specific and name the themes or titles you mean. No generic advice, no hype words.

Return ONLY valid JSON, no prose around it:
{{
  "Shorts": {{"analysis": "2-4 sentences comparing the three lists", "actions": ["3-5 concrete next steps"]}},
  "Long-form": {{"analysis": "2-4 sentences", "actions": ["3-5 concrete next steps"]}},
  "overall_actions": ["3-5 top priorities across both formats, most important first"]
}}

If a format has little or no data, say so briefly in its analysis and give fewer actions.

DATA:
{data}
"""


def analyse(lists, start, end, api_key, model=None):
    txt = _v.call_claude(PROMPT.format(start=start, end=end, data=json.dumps(lists, ensure_ascii=False)),
                         api_key, model, max_tokens=2000)
    data = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
    for label in ("Shorts", "Long-form"):
        d = data.get(label) or {}
        data[label] = {"analysis": str(d.get("analysis", "")), "actions": list(d.get("actions", []))}
    data["overall_actions"] = list(data.get("overall_actions", []))
    return data

