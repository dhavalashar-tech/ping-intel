"""PING Pitch and Channel Diagnosis: channel connections, data loading and the two PDF reports.

The loading steps follow tools/pitch/app.py; the reports, prompts and storage are that tool's own modules.
"""
from __future__ import annotations

import datetime as dt
import re
import threading

import pandas as pd
from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError
from tools.engine import design
from tools.pitch import organic, advise, db, fit, reach, recent, report, usp, verify, voice
from tools.pitch import google_oauth as go
from tools.pitch import youtube_data as yd

from .. import settings as S
from ..jobs import Held, ToolError
from ..settings import env

CHANNEL_ID = re.compile(r"^UC[\w-]{22}$")
ready = False
_pdf_lock = threading.Lock()        # report.py and matplotlib keep global state, so one PDF at a time


def init() -> None:
    global ready
    if S.ENCRYPTION_KEY:
        db.init(S.ENCRYPTION_KEY, str(S.DATA_DIR / "pitch.db"))
        ready = True


def need() -> None:
    if not ready:
        raise ToolError("Channel connections need TOKEN_ENCRYPTION_KEY on the server.")


def creds(row: dict):
    return go.make_credentials(db.decrypt(row["refresh_token_enc"]), S.GOOGLE_CLIENT_ID, S.GOOGLE_CLIENT_SECRET,
                               row["granted_scopes"].split())


def public(row: dict) -> dict:
    out = {k: row.get(k) for k in ("channel_id", "owner_email", "added_by", "note", "status", "channel_title", "thumbnail", "connected_at")}
    return {**out, "revenue": go.YTA_MONETARY in (row.get("granted_scopes") or "").split()}


def find(text: str) -> tuple[str, str]:
    """A UC… ID, an @handle or a channel link -> (channel id, title if we looked it up)."""
    t = text.strip()
    m = re.search(r"(UC[\w-]{22})(?![\w-])", t)
    if m:
        return m[1], ""
    m = re.search(r"@([\w.\-\u0080-\uffff]{2,60})", t) or re.fullmatch(r"([\w.\-]{3,60})", t)
    if not m:
        raise ToolError("Paste the channel's link, its @handle, or its ID that starts with UC.")
    if not env("YOUTUBE_API_KEY"):
        raise ToolError("Finding a channel by name needs the YouTube key. Paste the channel ID that starts with UC instead.")
    from sfm import search
    ch = search.resolve_channel("@" + m[1], env("YOUTUBE_API_KEY"))
    if not ch:
        raise ToolError(f"YouTube has no channel called @{m[1]}. Check the spelling, or paste the channel's link.")
    return ch["id"], ch["title"]


# ---------- connecting ----------
def finish_connect(tok: dict, expected: str | None) -> list[dict]:
    """After Google's consent screen. expected = the invited channel; None = whatever the person signed in with."""
    granted = tok.get("scope", "").split()
    refresh = tok.get("refresh_token")
    if [s for s in go.REQUIRED_SCOPES if s not in granted] or not refresh:
        if refresh:
            go.revoke(refresh)
        raise ToolError("Some permissions were not ticked. Try again and tick all the boxes on Google's screen.")
    c = go.make_credentials(refresh, S.GOOGLE_CLIENT_ID, S.GOOGLE_CLIENT_SECRET, granted, tok.get("access_token"))
    try:
        found = yd.my_channels(c)
    except HttpError:
        raise ToolError("YouTube didn't return the channel. Please try again in a minute.")
    use = [ch for ch in found if expected is None or ch["id"] == expected]
    if not use:
        go.revoke(refresh)          # never keep access to the wrong channel
        names = ", ".join(ch["snippet"]["title"] for ch in found) or "an account with no YouTube channel"
        raise ToolError(f"You signed in with {names}. Try again and pick the account that owns the channel"
                        + (f" {expected}." if expected else "."))
    return [{"id": ch["id"], "title": ch["snippet"]["title"], "granted": granted, "token": db.encrypt(refresh),
             "thumb": ch["snippet"].get("thumbnails", {}).get("default", {}).get("url"),
             "email": go.email_from_id_token(tok.get("id_token", "")) or ""} for ch in use]


def save_connection(ch: dict, added_by: str = "") -> None:
    if not db.get_channel(ch["id"]):
        db.upsert_channel(ch["id"], ch["email"], added_by, "")
    db.mark_connected(ch["id"], ch["title"], ch["thumb"], ch["granted"], ch["email"], ch["token"])


def disconnect(row: dict) -> None:
    if row.get("refresh_token_enc"):
        go.revoke(db.decrypt(row["refresh_token_enc"]))
    db.delete_channel(row["channel_id"])


# ---------- data ----------
def _loader(out: dict, notes: list):
    def safe(key, fn, label=None):
        try:
            out[key] = fn()
        except HttpError:
            out[key] = pd.DataFrame()
            if label:
                notes.append(f"YouTube didn't return {label} for this period.")
    return safe


def load(c, row: dict, start: dt.date, end: dt.date, revenue: bool, notes: list) -> dict:
    cid, s, e = row["channel_id"], start.isoformat(), end.isoformat()
    out: dict = {"info": next((x for x in yd.my_channels(c) if x["id"] == cid), None)}
    safe = _loader(out, notes)

    def rep(metrics, **k):
        return lambda: yd.run_report(c, s, e, metrics, **k)
    vm = "views,estimatedMinutesWatched"
    before = start - (end - start) - dt.timedelta(days=1), start - dt.timedelta(days=1)      # the same number of days just before

    def prev(metrics, **k):
        return lambda: yd.run_report(c, before[0].isoformat(), before[1].isoformat(), metrics, **k)
    safe("prev_totals", prev("views,estimatedMinutesWatched,likes,comments,shares"))
    safe("prev_traffic", prev("views", dimensions="insightTrafficSourceType", sort="-views"))
    safe("totals", rep(vm + ",averageViewDuration,subscribersGained,subscribersLost,likes,comments,shares"), "the period totals")
    safe("engaged", rep("views,engagedViews"))
    safe("subs_split", rep(vm + ",averageViewDuration", dimensions="subscribedStatus"))
    safe("daily", rep(vm + ",subscribersGained,subscribersLost", dimensions="day", sort="day"), "daily numbers")
    top = dict(dimensions="video", sort="-views")
    safe("videos", rep(vm + ",averageViewDuration,likes,subscribersGained", **top, max_results=200))
    if out["videos"].empty:
        safe("videos", rep(vm + ",averageViewDuration,likes,subscribersGained", **top, max_results=50), "top videos")
    safe("formats", rep(vm, dimensions="creatorContentType", sort="-views"))
    safe("traffic", rep(vm, dimensions="insightTrafficSourceType", sort="-views"), "traffic sources")
    safe("traffic_daily", rep("views", dimensions="day,insightTrafficSourceType", sort="day"))
    safe("geo", rep(vm, dimensions="country", sort="-views", max_results=25), "countries")
    safe("demo", rep("viewerPercentage", dimensions="ageGroup,gender"), "age and gender")
    safe("demo_in", rep("viewerPercentage", dimensions="ageGroup,gender", filters="country==IN"))
    safe("cities", rep(vm + ",averageViewDuration", dimensions="city,country", sort="-views", max_results=25))
    if revenue and go.YTA_MONETARY in (row["granted_scopes"] or "").split():
        safe("revenue", rep("estimatedRevenue,estimatedAdRevenue,cpm,playbackBasedCpm,monetizedPlaybacks"), "revenue")
        safe("revenue_daily", rep("estimatedRevenue", dimensions="day", sort="day"))
    v = out["videos"]
    if not v.empty:
        det = yd.video_details(c, v["video"].tolist())
        v.insert(1, "title", v["video"].map(lambda x: det.get(x, {}).get("title", x)))
        v.insert(2, "format", v["video"].map(lambda x: yd.video_format(det.get(x))))
        v.insert(3, "length", v["video"].map(lambda x: det.get(x, {}).get("seconds")))
    return out


def ad_views(c, data: dict, start: dt.date, end: dt.date) -> None:
    """How many views of each leading video were bought, for this period, for all time and for the latest uploads. Then ranks
    the videos by the rest."""
    today, life, rec = dt.date.today().isoformat(), data.get("lifetime") or {}, data.get("recent")
    organic.measure_top(c, data["videos"], start.isoformat(), end.isoformat())
    data["videos"] = organic.ranked(data["videos"])
    if life.get("top") is not None and not life["top"].empty:
        organic.measure_top(c, life["top"], life["since"], today, need=25)
        life["top"] = organic.ranked(life["top"])
    if rec is not None and not rec.empty:
        new = rec.head(25).copy()
        organic.measure_all(c, new, min(new["published"].astype(str)), today)
        for k in ("ad_views", "own_views", "own_pct_viewed"):
            rec[k] = new[k].reindex(rec.index)
    data["ads_checked"] = organic.tally(data["videos"], life.get("top"), rec)
    if not data["ads_checked"]["videos"] and not data["videos"].empty:
        raise RuntimeError("no video could be measured")


def yearly(c) -> pd.DataFrame:
    last = dt.date.today().replace(day=1) - dt.timedelta(days=1)
    first = (last.replace(day=1) - dt.timedelta(days=330)).replace(day=1)
    m = "views,estimatedMinutesWatched,subscribersGained"
    try:
        df = yd.run_report(c, first.isoformat(), last.replace(day=1).isoformat(), m, dimensions="month", sort="month")
    except HttpError:
        df = yd.run_report(c, first.isoformat(), last.isoformat(), m, dimensions="month", sort="month")
    if not df.empty:
        df["watch_hours"] = df["estimatedMinutesWatched"] / 60
        try:
            organic.add_months(c, df)
        except HttpError:
            pass                                       # the trend is still right, only not split by ads
    return df


def _voices(c, row, data, key, model) -> dict:
    out, vids = {}, data["videos"]
    if vids.empty:
        return out
    title = row.get("channel_title") or row["channel_id"]
    for label, pick in (("Shorts", vids["format"] == "Short"), ("Long-form videos", vids["format"] != "Short")):
        top = vids[pick].head(10)
        if top.empty:
            continue
        cs, _ = voice.fetch_comments(c, row["channel_id"], top["video"].tolist(), dict(zip(top["video"], top["title"])),
                                     allowed_ids=set(vids["video"]), api_key=env("YOUTUBE_API_KEY") or None)
        if cs:
            out[label] = voice.analyse(cs, f"{title} ({label} only)", key, model)          # checks itself against the comments
    return out


def why(e: Exception) -> str:
    """The reason in words the team can act on. The full error is in the server log."""
    code = re.match(r"Claude API error (\d+)", str(e))
    if code:
        return {"401": "the Claude key wasn't accepted", "429": "the Claude account hit its limit, try again in a few minutes", "529": "Claude was busy, try again in a few minutes"}.get(
            code[1], "the Claude account has no credits left" if "credit balance" in str(e) else f"Claude answered with error {code[1]}")
    if isinstance(e, ValueError):
        return "Claude's answer couldn't be read, even after asking again"
    if "cut off" in str(e):
        return "Claude's answer was too long and got cut off"
    if isinstance(e, HttpError):
        return f"YouTube answered with error {e.resp.status}"
    return "it couldn't be prepared this time"


# ---------- does this brand fit? ----------
def _details(c, ids: list) -> dict:
    """{video: description and YouTube's own "includes paid promotion" label}."""
    out = {}
    yt = yd._yt(c)
    for i in range(0, len(ids), 50):
        for v in yt.videos().list(part="snippet,paidProductPlacementDetails", id=",".join(ids[i:i + 50])).execute().get("items", []):
            out[v["id"]] = {"desc": v["snippet"].get("description", ""), "paid": bool((v.get("paidProductPlacementDetails") or {}).get("hasPaidProductPlacement"))}
    return out


def fit_data(c, row: dict, brief: dict, say) -> dict:
    """Everything the check reads: twelve months of YouTube Analytics, the latest uploads and public comments. No AI."""
    end = dt.date.today() - dt.timedelta(days=3)
    start = end - dt.timedelta(days=364)
    s, e, cid = start.isoformat(), end.isoformat(), row["channel_id"]
    totals = yd.run_report(c, s, e, "views")
    d: dict = {"start": s, "end": e, "source": f"YouTube Analytics, {start.day} {start:%b %Y} to {end.day} {end:%b %Y}", "demo_place": "",
               "views": 0 if totals.empty else float(totals["views"].iloc[0])}
    demo = lambda **k: yd.run_report(c, s, e, "viewerPercentage", dimensions="ageGroup,gender", **k)  # noqa: E731
    d["demo_all"] = d["demo"] = demo()
    if len(brief["countries"]) == 1:                       # the brand's own country, when YouTube has enough viewers there
        there = demo(filters=f"country=={brief['countries'][0]}")
        if not there.empty and there["viewerPercentage"].sum():
            d["demo"], d["demo_place"] = there, brief["countries"][0]
    d["geo"] = yd.run_report(c, s, e, "views", dimensions="country", sort="-views")
    t = yd.run_report(c, s, e, "views", dimensions="insightTrafficSourceType", sort="-views")
    d["ads_share"] = 0 if t.empty else float(t[t.iloc[:, 0].astype(str) == organic.PAID]["views"].sum() / (t["views"].sum() or 1))
    say("Reading the videos people watched", .3)
    try:
        v = yd.run_report(c, s, e, "views", dimensions="video", sort="-views", max_results=200)
    except HttpError:
        v = yd.run_report(c, s, e, "views", dimensions="video", sort="-views", max_results=50)
    r = recent.performance(c, cid, 50)
    say("Separating ad views from real views", .5)
    if not v.empty:
        v = v.head(60).reset_index(drop=True)
        organic.measure_all(c, v, s, e)
    if not r.empty:
        organic.measure_all(c, r, min(r["published"].astype(str)), dt.date.today().isoformat())
    ids = list(dict.fromkeys([*(v["video"] if not v.empty else []), *(r["video"] if not r.empty else [])]))
    names, more = yd.video_details(c, ids), _details(c, ids)
    for f in (v, r):
        if not f.empty:
            f["title"] = f["video"].map(lambda x: names.get(x, {}).get("title", x))
            f["desc"] = f["video"].map(lambda x: more.get(x, {}).get("desc", ""))
            f["paid"] = f["video"].map(lambda x: more.get(x, {}).get("paid", False))
            f["text"] = f["title"] + " " + f["desc"].str[:150]          # further down are links and hashtags that every video repeats
    d["videos"], d["recent"] = v, r
    say("Reading what viewers ask for", .75)
    pick = list(dict.fromkeys([*(v["video"].head(10) if not v.empty else []), *(r["video"].head(10) if not r.empty else [])]))
    d["comments"] = voice.fetch_comments(c, cid, pick, {x: names.get(x, {}).get("title", x) for x in pick}, allowed_ids=set(ids), api_key=env("YOUTUBE_API_KEY") or None)[0] if pick else []
    return d


def fit_check(row: dict, brief: dict):
    need()
    if row["status"] != "connected":
        raise ToolError("This channel isn't connected yet. Send the owner an invite link first.")

    def run(say):
        try:
            say("Reading who watches and from where", .1)
            d = fit_data(creds(row), row, brief, say)
        except RefreshError:
            db.set_status(row["channel_id"], "revoked", "Owner removed access or it expired")
            raise
        except HttpError as e:                             # a gap in YouTube's answer is not a verdict
            raise ToolError(f"YouTube didn't answer this time (error {e.resp.status}). Please run the check again.") from e
        say("Working out the score", .95)
        out = fit.check(d, brief)
        name = row.get("channel_title") or row["channel_id"]
        return {**out, "title": f"{name} and {brief['brand']}", "brand": brief["brand"], "channel": {"id": row["channel_id"], "title": name, "thumbnail": row.get("thumbnail") or ""}}, None, ""
    return run


def _fit_for_page(f: dict | None) -> dict | None:
    if not f:
        return None
    return {**{k: f[k] for k in ("verdict", "score", "parts", "blocks", "missing", "cautions", "start", "end", "limitation", "contact")}, "reasons": fit.reasons(f), "measured": fit.measured(f), "quotable": [c["text"] for c in f["comments"]]}


# ---------- the reports ----------
def build(data: dict, start, end, mode: str, voices: dict, opts: dict) -> bytes:
    sections = None if opts.get("revenue") else [x for x in report.SECTION_KEYS if x != "Revenue"] + ["Channel at a glance", "Summary", "Video strategy", "Audience Voice"]
    with _pdf_lock:
        return report.build_pdf(data, start, end, voice=voices or None, sections=sections, mode=mode,
                                prepared_for=opts.get("brand", ""), contact_email=opts.get("contact", ""),
                                booking_link=opts.get("booking", ""), white=bool(opts.get("white")))


def screen(data: dict, start, end, mode: str, voices: dict, opts: dict, notes: list) -> dict:
    """What the page shows next to the PDF: the report's own summary, not a second calculation."""
    info = data.get("info") or {}
    sn, st = info.get("snippet", {}), info.get("statistics", {})
    pitch = mode == "pitch"
    if not pitch:                       # the Diagnosis PDF uses all viewers, not only those in India: show the same figure
        data = {k: v for k, v in data.items() if k != "demo_in"}
    tiles, points = report.safe_summary(data, start, end, voices or None, pitch)
    tiles, notes_by_tile = [list(t[:2]) for t in tiles], {}
    if not pitch:
        ch, org = report.changes(data), report.organic_views(data)
        for key, label in (("views", "Views (period)"), ("watch", "Watch hours"), ("engagement", "Engagement rate"), ("organic", "Views without ads")):
            if key in ch:
                notes_by_tile[label] = {"text": report.change_text(ch[key], "pt" if key == "engagement" else "%"), "up": bool(ch[key] > 0), "down": bool(ch[key] < 0)}
        if org is not None:
            tiles.insert(1, ["Views without ads", f"{org:,}"])
    diag = data.get("diag") or {}
    daily = data.get("daily")
    title = sn.get("title", "YouTube channel")
    return {
        "kind": mode, "white": bool(opts.get("white")), "title": f"{title} for {opts['brand']}" if pitch and opts.get("brand") else title,
        "channel": {"title": title, "handle": sn.get("customUrl", ""), "thumbnail": sn.get("thumbnails", {}).get("default", {}).get("url", ""),
                    "subscribers": int(st.get("subscriberCount", 0) or 0), "views": int(st.get("viewCount", 0) or 0)},
        "start": start.isoformat(), "end": end.isoformat(), "tiles": tiles, "changes": notes_by_tile, "points": points, "brand": opts.get("brand", ""),
        "brandfit": data.get("brandfit"), "fit": _fit_for_page(data.get("fit")), "usp": data.get("usp"), "summary": diag.get("summary"), "takeaways": diag.get("key_takeaways"),
        "daily": [] if daily is None or daily.empty else [[str(d), int(v)] for d, v in zip(daily["day"], daily["views"])],
        "voices": {k: {x: v.get(x) for x in ("summary", "sentiment", "themes", "questions", "content_requests", "complaints", "brand_signals", "stats")}
                   for k, v in (voices or {}).items()},
        "lists": {k: {"top": v["top_period"][:5], "latest": v["recent"][:5], "ads": v.get("ad_led", [])} for k, v in (data.get("strategy_lists") or {}).items()},
        "advice": data.get("advice"),
        "traffic": _traffic(data.get("traffic")),
        "notes": notes, "checked": report.checked_note(data), "ads_known": report.ads_known(data), "plain_summary": bool(data.get("plain")),
    }


def _traffic(t) -> list:
    if t is None or t.empty:
        return []
    total = t["views"].sum() or 1
    return [[report.TRAFFIC_NAMES.get(str(s), str(s).replace("_", " ").capitalize()), round(100 * v / total)]
            for s, v in zip(t.iloc[:, 0], t["views"]) if v / total >= .01][:6]


def make(row: dict, mode: str, start: dt.date, end: dt.date, opts: dict):
    need()
    if row["status"] != "connected":
        raise ToolError("This channel isn't connected yet. Send the owner an invite link first.")

    def run(say):
        key, model, notes = env("ANTHROPIC_API_KEY"), S.ANTHROPIC_MODEL, []
        c = creds(row)
        cid = row["channel_id"]

        def part(label, fn):
            """Optional sections: if one fails, the report still comes out and says what's missing."""
            try:
                return fn()
            except RefreshError:
                raise
            except Exception as e:
                import logging
                logging.getLogger("ping_intel").warning("%s skipped: %r", label, e)
                notes.append(f"{label}: {why(e)}")
        try:
            say("Reading YouTube Analytics", .05)
            data = load(c, row, start, end, bool(opts.get("revenue")), notes)
            if opts.get("fit"):
                f = opts["fit"]
                data["fit"] = {**f, "limitation": fit.limitation(f), "contact": (opts.get("contact") or "the channel") if opts.get("white") else "Ping Network"}
            if data["totals"].empty:
                raise ToolError("YouTube has no analytics for this channel in these dates. Try a longer period.")
            say("Reading the last 12 months and lifetime bests", .2)
            for k, label, fn in (("yearly", "The 12-month trend", lambda: yearly(c)),
                                 ("lifetime", "Lifetime performance", lambda: usp.lifetime_data(c, cid, data["info"])),
                                 ("recent", "The last 10 uploads", lambda: recent.performance(c, cid, 50)),
                                 ("reach", "Impressions and click-through rate", lambda: reach.fetch(c, start, end))):
                v = part(label, fn)
                if k == "reach":
                    df, status = v or (None, "")
                    if df is not None and not df.empty:
                        data["reach"] = df
                    elif status in ("started", "waiting"):
                        notes.append("Impressions and click-through rate start appearing 1 to 2 days after a channel is first opened here.")
                elif v is not None:
                    data[k] = v
            say("Separating ad views from real views", .28)
            part("Ad views per video, so videos are ranked by total views", lambda: ad_views(c, data, start, end))
            voices: dict = {}
            if mode == "diagnosis":
                lists = advise.build_lists((data.get("lifetime") or {}).get("top"), data["videos"], data.get("recent"), start, end)
                if advise.has_data(lists):
                    data["strategy_lists"] = lists
            if key:
                say("Reading viewer comments (about a minute)", .35)
                voices = part("Audience Voice", lambda: _voices(c, row, data, key, model)) or {}
                if "lifetime" in data and not data["lifetime"]["top"].empty:
                    say("Working out what makes this channel special", .5)
                    u = part("The creator's USP", lambda: usp.analyse(row.get("channel_title") or cid, (data["info"] or {}).get("statistics", {}), data["lifetime"], key, model))
                    if u:
                        data["usp"] = u
                if "recent" in data and not data["recent"].empty:
                    say("Reading comments on the latest uploads", .62)
                    r = part("Comment notes on the last 10 uploads", lambda: recent.decode(c, cid, row.get("channel_title") or cid, data["recent"], key, model, env("YOUTUBE_API_KEY") or None))
                    if r:
                        data["comments_sample"] = r.pop("sample", None)
                        data["recent_decode"] = r
                if mode == "diagnosis":
                    say("Comparing what works with what is being uploaded", .75)
                    if data.get("strategy_lists"):
                        a = part("Video strategy advice", lambda: advise.analyse(data["strategy_lists"], start, end, key, model))
                        if a:
                            data["advice"] = a
                    say("Writing the summary and action points", .85)
                    sm = part("The written summary", lambda: advise.summarise(report.report_facts(data, start, end), start, end, key, model))
                    if sm:
                        data["diag"] = {"summary": sm["summary"], "key_takeaways": sm["key_takeaways"]}
                elif opts.get("brand"):
                    say(f"Checking the fit for {opts['brand']}", .82)
                    bf = part("The brand-fit check", lambda: advise.brand_fit(opts["brand"], opts.get("about", ""), report.report_facts(data, start, end), key, model, data.get("fit")))
                    if bf:
                        data["brandfit"] = bf
            else:
                notes.append("The Claude key is missing, so this report has the numbers but no written analysis.")
            if key:
                say("Checking what was written against YouTube's data", .9)
                try:
                    data["checks"] = verify.check(data, start, end, key, model)
                except Exception:                                  # unchecked advice is never released
                    import logging
                    logging.getLogger("ping_intel").exception("Report check failed")
                    for k in ("diag", "advice", "usp", "brandfit", "recent_decode"):
                        data.pop(k, None)
                    notes.append("The written advice: it couldn't be checked against the data, so it was left out")
            if data.get("fit"):                                     # a brand pitch without its written page isn't worth paying for
                if not data.get("brandfit"):
                    raise ToolError("The brand page couldn't be written and checked this time, so no pitch was made. Please run it again.")
                data["brandfit"]["headline"] = data["brandfit"]["headline"] or f"{data['fit']['verdict']} for {opts['brand']}: {data['fit']['score']} of 100."
            if mode == "diagnosis" and not data.get("diag"):        # page 1 never comes out without its summary
                data["diag"], data["plain"] = report.plain_summary(data), True          # written by code
            say("Making the PDF", .93)
            design.offer(lambda: build(data, start, end, mode, voices, opts))
            pdf = build(data, start, end, mode, voices, opts)
            say("Checking the finished report once more", .97)
            again = yd.run_report(c, start.isoformat(), end.isoformat(), "views,estimatedMinutesWatched")
            wrong = verify.numbers_agree(data, again, screen(data, start, end, mode, voices, opts, [])["tiles"], pdf)
            if wrong:
                raise Held(f"This report was not released, because {wrong}. Please run it again.")
        except RefreshError:
            db.set_status(cid, "revoked", "Owner removed access or it expired")
            raise
        out = screen(data, start, end, mode, voices, opts, notes)
        clean = re.sub(r"[^A-Za-z0-9]+", "-", out["title"]).strip("-") or cid
        label = "Brand-Pitch-Kit" if mode == "pitch" else "Channel-Audit"
        out["channel"]["id"] = cid                    # lets Ping's copies go when the channel is removed
        return out, pdf, f"{clean}-{label}-{end:%d%b%Y}.pdf"
    return run
