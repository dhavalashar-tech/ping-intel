"""Suggested Feed Matcher: compare our video with a target, keyword ideas, rank check, experiments."""
from __future__ import annotations

from contextlib import closing
from datetime import date

from sfm import ai, analysis, comments, feed, search, tracker, youtube

from .. import settings as S
from ..jobs import ToolError
from ..settings import env
from . import check


def _db():
    return closing(tracker.connect(str(S.DATA_DIR / "feed_matcher.db")))


def _yt() -> str:
    if not env("YOUTUBE_API_KEY"):
        raise ToolError("This tool needs the YouTube key. An admin can see what's missing on the Admin page.")
    return env("YOUTUBE_API_KEY")


def video_ids(ours: str, target: str) -> tuple[str, str]:
    a, b = youtube.extract_video_id(ours), youtube.extract_video_id(target)
    if not a or not b:
        raise ToolError("One of the links isn't a YouTube video. Copy it from the video's Share button.")
    if a == b:
        raise ToolError("Both links are the same video. The target should be the video you want to appear next to.")
    return a, b


def build(ours, target, ours_tx, target_tx, ours_c, target_c, observed, neighbours, niche, recommend, recheck=None) -> dict:
    """The analysis itself, with no network calls except recommend(prompt), so tests and samples can use it."""
    ours_text, target_text = analysis.video_text(ours, ours_tx), analysis.video_text(target, target_tx)
    gaps = analysis.keyword_gaps(ours_text, target_text, [analysis.video_text(n) for n in neighbours])
    compare = analysis.basic_compare(ours, target)
    profile = analysis.neighbourhood_profile(neighbours)
    viewer = []
    if target_c and target_c["count"]:
        viewer = analysis.keyword_gaps(ours_text + " " + (ours_c or {}).get("text", ""), target_c["text"], [], top=15)
    prompt = ai.build_prompt(ours, target, ours_tx, target_tx, gaps, profile, compare, niche=niche,
                             ours_comments=ours_c, target_comments=target_c)
    banned = [target["channel"]] + [n["channel"] for n in neighbours if n["channel"] != ours["channel"]]
    recs = {}
    for name, fn in recommend.items():
        try:
            r = fn(prompt)
            stats = None
            if recheck:
                r, stats = recheck(r, prompt, banned)
            recs[name] = {"rec": r, "flagged": [] if recheck else ai.guardrail_check(r, banned), "stats": stats}
        except ToolError:
            raise
        except Exception as e:
            recs[name] = {"error": str(e)[:300] if isinstance(e, RuntimeError) else f"{name} didn't give a usable answer this time."}
    def said(c):
        return {"count": c["count"], "terms": [t["term"] for t in c["top_terms"][:12]], "questions": c["top_questions"][:4]} if c else None
    keep = ("id", "title", "channel", "url", "thumbnail", "views", "duration_s")
    return {"title": ours["title"], "ours": {k: ours[k] for k in keep}, "target": {k: target[k] for k in keep},
            "compare": compare, "observed": {**observed, "videos": observed["videos"][:25]}, "neighbours": profile,
            "presence": analysis.find_our_presence(observed["videos"], ours["id"], ours["channel"]),
            "gaps": gaps, "shared": analysis.shared_terms(ours_text, target_text), "viewer_words": [g["term"] for g in viewer],
            "said": {"ours": said(ours_c), "target": said(target_c)}, "recs": recs,
            "notes": [] if ours_tx else ["No captions were found for your video. Upload captions in YouTube Studio: they help YouTube understand the topic."]}


def analyse(ours_url: str, target_url: str, niche: str, region: str, runs: int):
    a, b = video_ids(ours_url, target_url)

    def run(say):
        key = _yt()
        say("Reading both videos", .08)
        info = youtube.get_videos([a, b], key)
        if a not in info or b not in info:
            raise ToolError("One of the videos wasn't found. It may be private, deleted or a wrong link.")
        say("Reading transcripts", .18)
        tx = youtube.get_transcript(a), youtube.get_transcript(b)
        say("Reading viewer comments", .28)
        c, notes = [None, None], []
        try:
            c = [comments.summarize(comments.fetch(v, key)) for v in (a, b)]
        except Exception:
            notes.append("Viewer comments couldn't be read this time, so they are not part of this analysis.")
        say("Looking at what YouTube suggests next to the target", .4)
        obs = feed.observe(b, runs=runs, gl=region, progress=lambda f: say("Looking at what YouTube suggests next to the target", .4 + .2 * f))
        ids = [v["video_id"] for v in obs["videos"][:25]]
        meta = youtube.get_videos(ids, key) if ids else {}
        if not obs["runs_ok"]:
            notes.append("YouTube didn't show its suggested list to this server, so that part is missing.")
        say("AI is writing the recommendations", .7)
        engines = {}
        if env("ANTHROPIC_API_KEY"):
            engines["Claude"] = lambda p: ai.recommend(p, env("ANTHROPIC_API_KEY"), model=env("CLAUDE_MODEL") or ai.DEFAULT_MODEL)
        if env("GEMINI_API_KEY"):
            engines["Gemini"] = lambda p: ai.recommend_gemini(p, env("GEMINI_API_KEY"), model=env("GEMINI_MODEL") or ai.DEFAULT_GEMINI_MODEL)
        out = build(info[a], info[b], *tx, *c, obs, [meta[i] for i in ids if i in meta], niche, engines,
                    lambda r, prompt, others: check.safely(lambda: check.match(r, prompt, info[a], tx[0], others)))
        out["notes"] += notes
        out["kind"] = "analysis"
        done = [r["stats"] for r in out["recs"].values() if r.get("stats")]
        if done:
            out["checked"] = check.note("two videos", {**{k: sum(x[k] for x in done) for k in ("corrected", "removed")}, "reviewed": all(x.get("reviewed", True) for x in done)})
        return out, None, ""
    return run


def ideas(seed: str, region: str) -> list[dict]:
    return search.keyword_ideas(seed, gl=region)[:20]


def ranks(channel: str, keywords: list[str], region: str):
    def run(say):
        key = _yt()
        say("Finding the channel", .05)
        ch = search.resolve_channel(channel, key)
        if not ch:
            raise ToolError("That channel wasn't found. Use its handle, like @indiafoodnetwork, or its UC… ID.")
        rows = search.check_keywords(keywords, "live", ch["id"], ch["title"], gl=region,
                                     progress=lambda f: say("Checking search results", .05 + .9 * f))
        with _db() as con:
            tracker.save_rank_checks(con, rows, "live", region, channel=ch["id"])
        bad = sum(bool(r["error"]) for r in rows)
        for r in rows:
            r["error"] = bool(r["error"])
        return {"kind": "ranks", "title": f"Search rank: {ch['title']}", "channel": ch, "rows": rows,
                "notes": [f"{bad} keywords couldn't be checked because YouTube didn't answer."] if bad else []}, None, ""
    return run


# ---------- experiments (shared by the Ping team; a creator sees only their own) ----------
def add_experiment(result: dict, change_date: date, summary: str, owner: str) -> int:
    with _db() as con:
        return tracker.add_experiment(con, result["ours"]["id"], result["ours"]["title"], result["target"]["id"],
                                      result["target"]["title"], change_date, summary, channel=owner)


def experiments(owner: str | None) -> list[dict]:
    with _db() as con:
        rows = tracker.list_experiments(con, owner).to_dict("records")
        return [{**r, "result": tracker.compare(con, r["id"], r["target_video_id"], r["target_title"])} for r in rows]


def upload(eid: int, label: str, data: bytes, owner: str | None) -> int:
    with _db() as con:
        if not any(r["id"] == eid for r in tracker.list_experiments(con, owner).to_dict("records")):
            raise ToolError("That experiment wasn't found.")
        try:
            df = tracker.parse_studio_csv(data)
        except Exception:
            raise ToolError("That file couldn't be read. Export Suggested videos from YouTube Studio as a CSV and try again.")
        tracker.save_snapshot(con, eid, label, df)
        return len(df)
