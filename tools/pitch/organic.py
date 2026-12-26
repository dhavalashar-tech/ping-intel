"""Views a video earned by itself, apart from the views that ads bought.

YouTube Analytics says where a video's views came from. Views from the source ADVERTISING were paid for: they show the ad
budget, not what viewers chose. This module measures them for each video that could reach a "best videos" list and ranks
by the rest. It can't see one thing: views YouTube gave later because an ad made the video better known.
"""
from __future__ import annotations

import datetime as dt
import logging
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from googleapiclient.errors import HttpError

from tools.pitch import youtube_data as yd

log = logging.getLogger("ping_intel")
PAID = "ADVERTISING"
LED = .5              # from this share on, ads are the reason for the number
LIMIT = 50_000        # YouTube refuses (videos x days) above this


def _split(creds, ids, start, end):
    """(all views, ad views, all minutes, ad minutes) for these videos together."""
    t = yd.run_report(creds, start, end, "views,estimatedMinutesWatched", dimensions="insightTrafficSourceType", filters="video==" + ",".join(ids))
    if t.empty:
        return 0.0, 0.0, 0.0, 0.0
    ad = t[t.iloc[:, 0].astype(str) == PAID]
    return tuple(float(x) for x in (t["views"].sum(), ad["views"].sum(), t["estimatedMinutesWatched"].sum(), ad["estimatedMinutesWatched"].sum()))


def by_video(creds, ids, start, end) -> dict:
    """{video: the four numbers above}. A video YouTube didn't answer for is missing. Groups are asked first: most have no ads at all."""
    ids, out = list(ids), {}
    if not ids:
        return out
    days = (dt.date.fromisoformat(str(end)[:10]) - dt.date.fromisoformat(str(start)[:10])).days + 1
    size = max(1, min(10, LIMIT // max(days, 1)))
    ask = []
    for i in range(0, len(ids), size):
        group = ids[i:i + size]
        try:
            if len(group) > 1 and _split(creds, group, start, end)[1] == 0:
                out.update({v: None for v in group})             # None: no ad views at all
                continue
        except HttpError as e:
            log.warning("Ad check for a group failed: %r", e)
        ask += group

    def one(v):
        try:
            return v, _split(creds, [v], start, end)
        except HttpError as e:
            log.warning("Ad check for %s failed: %r", v, e)
            return v, False
    if ask:
        with ThreadPoolExecutor(6) as pool:
            out.update({v: r for v, r in pool.map(one, ask) if r is not False})
    return out


def _put(df, index, got) -> None:
    for i, v in df.loc[index, "video"].items():
        if v not in got:
            continue
        views, r = float(df.at[i, "views"]), got[v]
        ads = 0.0 if r is None else min(r[1], views)
        df.at[i, "ad_views"], df.at[i, "own_views"] = ads, max(views - ads, 0.0)
        length = float(df.at[i, "length"] or 0) if "length" in df and df.at[i, "length"] == df.at[i, "length"] else 0
        if ads and length and r[0] - r[1] >= 1:                  # how much was watched by people the ads didn't bring
            df.at[i, "own_pct_viewed"] = (r[2] - r[3]) * 60 / (r[0] - r[1]) / length * 100


def _prepare(df):
    for c in ("ad_views", "own_views", "own_pct_viewed"):
        if c not in df:
            df[c] = float("nan")


def measure_top(creds, df, start, end, need=10, cap=60) -> None:
    """Measure enough videos of each format to be sure of its real top `need`. Works down the list by total views and stops
    when no video further down could still get in, because a video's own views are never more than its total."""
    if df is None or df.empty:
        return
    _prepare(df)
    short = df["format"].astype(str) == "Short" if "format" in df else pd.Series(False, index=df.index)
    for pick in (short, ~short):
        rows = df[pick].sort_values("views", ascending=False)
        for n in range(0, min(len(rows), cap), 10):
            part = rows.iloc[n:n + 10]
            _put(df, part.index, by_video(creds, part["video"].tolist(), start, end))
            own = df.loc[rows.index, "own_views"].dropna().nlargest(need)
            rest = rows.iloc[n + 10:]
            if rest.empty or (len(own) >= need and own.iloc[-1] >= float(rest["views"].iloc[0])):
                break


def measure_all(creds, df, start, end) -> None:
    if df is None or df.empty:
        return
    _prepare(df)
    _put(df, df.index, by_video(creds, df["video"].tolist(), start, end))


def ranked(df):
    """Best first, by the views each video earned without ads."""
    if df is None or df.empty or "ad_views" not in df:
        return df
    return df.assign(_k=(df["views"] - df["ad_views"]).fillna(df["views"])).sort_values("_k", ascending=False).drop(columns="_k")


def share(r) -> float:
    a, v = r.get("ad_views"), r.get("views")
    return float(a) / float(v) if a is not None and a == a and v else 0.0


def led(df, n=10) -> list:
    """Videos that are near the top only because of ads: in the top n by total views, with ads bringing at least half."""
    if df is None or df.empty or "ad_views" not in df:
        return []
    return [r for _, r in df.sort_values("views", ascending=False).head(n).iterrows() if share(r) >= LED]


def add_months(creds, y) -> None:
    """Adds each month's watch hours without ads, so an ad campaign isn't taken for a season."""
    if y is None or y.empty:
        return
    months = pd.to_datetime(y["month"])
    last = (months.max() + pd.offsets.MonthEnd(0)).date()
    t = yd.run_report(creds, months.min().date().isoformat(), last.isoformat(), "views,estimatedMinutesWatched", dimensions="day,insightTrafficSourceType", sort="day")
    if t.empty:
        return
    t = t[t["insightTrafficSourceType"].astype(str) == PAID]
    ad = t.groupby(t["day"].astype(str).str[:7])["estimatedMinutesWatched"].sum() / 60
    paid = months.dt.strftime("%Y-%m").map(ad).fillna(0.0).clip(upper=y["watch_hours"])
    y["own_hours"] = y["watch_hours"] - paid


def hours(y):
    """The column that shows the real season: without ads when ads were a real part of any month."""
    if "own_hours" in y and ((y["watch_hours"] - y["own_hours"]) >= .1 * y["watch_hours"].where(y["watch_hours"] > 0)).any():
        return y["own_hours"]
    return y["watch_hours"]


def tally(*frames) -> dict:
    """What was checked, for the report's own note."""
    seen, ads = {}, set()
    for f in frames:
        if f is None or getattr(f, "empty", True) or "ad_views" not in f:
            continue
        for _, r in f.iterrows():
            if r["ad_views"] == r["ad_views"]:
                seen[r["video"]] = 1
                if share(r) >= LED:
                    ads.add(r["video"])
    return {"videos": len(seen), "led": len(ads)}
