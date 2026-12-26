"""The last check for the tools that write from comments and video texts. The rules live in tools/pitch/verify.py."""
from __future__ import annotations

import json
import logging
import re

from tools.engine import manager
from tools.pitch import verify

from .. import settings as S
from ..jobs import Held, ToolError
from ..settings import env

NOTE = ("Before this report was released, its text was compared with the {what} it came from{extra}. "
        "It is written by AI, so use your judgement before a big change.")


def note(what: str, r: dict) -> str:
    n = r["corrected"] + r["removed"]
    second = "" if r.get("reviewed", True) else "The second reading by AI didn't work this time, so only the numbers were checked. "
    return second + NOTE.format(what=what, extra=f", and {n} {'line was' if n == 1 else 'lines were'} corrected or taken out" if n else "")


def safely(fn):
    """AI text that couldn't be checked is never released."""
    try:
        return fn()
    except ToolError:
        raise
    except Exception:
        logging.getLogger("ping_intel").exception("Report check failed")
        raise Held("This report couldn't be checked, so it was not released. Please run it again.")


def _settle(ls, find, src):
    return verify.settle([x for x in ls if str(x["box"][x["key"]] or "").strip()], find, src, env("ANTHROPIC_API_KEY"), S.ANTHROPIC_MODEL)


def _slots(box: dict, *names) -> list[dict]:
    """Lines of a report: plain texts, lists of texts, and "list.field" for lists of objects."""
    out = []
    for name in names:
        field = name.split(".")
        v = box.get(field[0])
        if isinstance(v, str):
            out.append({"box": box, "key": field[0], "kind": "say"})
        for i, x in enumerate(v if isinstance(v, list) else []):
            if len(field) == 1 and isinstance(x, str):
                out.append({"box": v, "key": i, "kind": "say"})
            elif len(field) == 2 and x.get(field[1]):
                out.append({"box": x, "key": field[1], "kind": "say"})
    return out


def _tidy(x):
    """Drop list entries whose text was taken out; a lone text becomes empty."""
    if isinstance(x, list):
        return [_tidy(v) for v in x if v is not None and not (isinstance(v, dict) and None in v.values())]
    if isinstance(x, dict):
        return {k: "" if v is None else _tidy(v) for k, v in x.items()}
    return x


def _sentiment(s: dict) -> None:
    keys = ("positive_pct", "neutral_pct", "negative_pct")
    v = [max(0, int(s[k])) for k in keys]
    if sum(v) and sum(v) != 100:
        v = [round(100 * x / sum(v)) for x in v]
        v[1] = max(0, 100 - v[0] - v[2])
        s.update(zip(keys, v))


def _evidence(groups, lookup: dict, field: str, n: int) -> int:
    """Every point must quote a comment that exists, and can't be raised by more people than commented."""
    lost = 0
    for g in groups:
        for item in list(g):
            item[field] = [i for i in item[field] if i in lookup]
            if not item[field]:
                g.remove(item)
                lost += 1
            elif "mentions" in item:
                item["mentions"] = min(max(item["mentions"], len(item[field])), n)
            if "share_pct" in item:
                item["share_pct"] = min(max(item["share_pct"], 0), 100)
    return lost


def _comments(lookup: dict) -> str:
    return "\n".join(json.dumps({"id": i, "likes": c.likes, "text": c.text[:600]}, ensure_ascii=False) for i, c in lookup.items())


def _with_ids(ls, field):
    """The reviewer sees which comments a line leans on."""
    return "\n".join(f'"{str(x["box"][x["key"]])[:90]}" quotes {", ".join(x["box"][field])}' for x in ls if isinstance(x["box"], dict) and x["box"].get(field))


def video_notes(rep: dict, video: dict, lookup: dict) -> tuple[dict, str]:
    groups = [rep[k] for k in ("themes", "questions", "requests", "complaints", "praise")]
    lost = _evidence(groups, lookup, "example_ids", len(lookup))
    _sentiment(rep["sentiment"])
    ls = _slots(rep, "headline", "summary", "themes.summary", "questions.text", "requests.text", "complaints.text", "praise.text", "video_ideas", "action_items") + _slots(rep["sentiment"], "mood")
    own = [v for k, v in rep["sentiment"].items() if k != "mood"] + [x.get("share_pct", x.get("mentions")) for g in groups for x in g] + [len(lookup)]
    src = json.dumps({"video": video, "counts_in_this_report": own}, ensure_ascii=False, default=str) + "\nCOMMENTS\n" + _comments(lookup)
    r = _settle(ls, verify.Said(src, own).find, src + "\nQUOTED COMMENTS\n" + _with_ids(ls, "example_ids"))
    r["removed"] += lost
    rep = _tidy(rep)
    if not rep["headline"]:
        rep["headline"] = f"What viewers say about {video['title']}"
    return rep, note("comments", r)


def channel_notes(p: dict, channel: dict, videos: list, analytics: dict, lookup: dict) -> tuple[dict, str]:
    lost = _evidence([p["interests"], p["brand_mentions"]], lookup, "example_ids", len(lookup))
    lost += _evidence([p["brand_fit"]], lookup, "evidence_ids", len(lookup))
    _sentiment(p["sentiment"])
    texts = " ".join([c.text for c in lookup.values()] + [f"{v.get('title', '')} {v.get('description', '')}" for v in videos])
    low = texts.lower()
    for k in ("brand_mentions", "past_sponsors"):                         # a brand nobody wrote about can't be in the report
        keep = [x for x in p[k] if any(len(w) > 2 and w in low for w in verify._words(x["brand"]))]
        if k == "past_sponsors":
            keep = [x for x in keep if re.fullmatch(r"v\d+", x["video"]) and 1 <= int(x["video"][1:]) <= len(videos)]
        lost += len(p[k]) - len(keep)
        p[k] = keep
    ls = _slots(p, "headline", "summary", "audience_snapshot", "interests.summary", "video_moods.note", "brand_mentions.summary", "brand_fit.why", "sponsor_pitch", "what_works", "next_steps") + _slots(p["sentiment"], "mood")
    own = [v for k, v in p["sentiment"].items() if k != "mood"] + [x["share_pct"] for x in p["interests"]] + [x["mentions"] for x in p["brand_mentions"]] + [len(lookup), len(videos)]
    src = json.dumps({"channel": channel, "videos": [{"ref": f"v{i}", **v} for i, v in enumerate(videos, 1)], "analytics": analytics, "counts_in_this_report": own}, ensure_ascii=False, default=str) + "\nCOMMENTS\n" + _comments(lookup)
    r = _settle(ls, verify.Said(src, own, json.dumps(analytics, default=str)).find, src + "\nQUOTED COMMENTS\n" + _with_ids(ls, "example_ids"))
    r["removed"] += lost
    p = _tidy(p)
    p["headline"] = p["headline"] or f"Who watches {channel['title']}"
    return p, note("comments and channel numbers", r)


def _clock(t: str) -> int | None:
    m = re.match(r"\s*(?:(\d+):)?(\d{1,2}):(\d\d)\b", t)
    return int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def match(rec: dict, prompt: str, ours: dict, ours_tx: str, others: list[str]) -> tuple[dict, dict]:
    """Feed Matcher: no other creator's name in our packaging, titles that fit, chapters that exist, and nothing our video doesn't cover."""
    for k, empty in (("diagnosis", ""), ("titles", []), ("description_first_lines", ""), ("chapters", []), ("tags", []), ("thumbnail", []), ("spoken_keywords_next_time", []), ("end_screen_and_playlist", ""), ("priority", [])):
        rec[k] = rec.get(k) or empty
    own = " ".join(verify._words(f"{ours.get('title', '')} {ours.get('description', '')} {ours_tx or ''}"))
    names = [n for n in {" ".join(verify._words(x)) for x in others if x} if len(n) >= 4 and f" {n} " not in f" {own} "]
    ls = _slots(rec, "titles.title", "description_first_lines", "tags", "thumbnail", "spoken_keywords_next_time")
    public = {id(x) for x in ls}
    ls += _slots(rec, "diagnosis", "titles.why", "end_screen_and_playlist", "priority")
    said = verify.Said(prompt, shares=prompt.split("## Packaging comparison", 1)[-1].split("\n## ", 1)[0])

    def find(lines):
        bad, seen = said.find(lines)
        for i, x in enumerate(lines):
            t = str(x["box"][x["key"]] or "")
            seen += 1
            hit = [n for n in names if f" {n} " in f" {' '.join(verify._words(t))} "] if id(x) in public else []
            if hit:
                bad.setdefault(i, []).append((None, f"it uses another creator's name ({hit[0]}). YouTube treats that as misleading"))
            if x["key"] == "title" and len(t) > 100:
                bad.setdefault(i, []).append((None, "the title is over YouTube's limit of 100 characters. Keep it under 70"))
        return bad, seen
    r = _settle(ls, find, "Rule for this report: every title, tag, description line and spoken phrase must be true to what OUR VIDEO contains.\n" + prompt)
    times = [_clock(str(c)) for c in rec["chapters"]]
    if times and (None in times or times[0] != 0 or times != sorted(set(times)) or times[-1] >= (ours.get("duration_s") or 1e9)):
        r["removed"] += 1
        rec["chapters"] = []                                              # wrong times are worse than none
    return _tidy(rec), r


def copies(d: dict) -> None:
    """Reupload Finder: the scores are measured by code. Take out an AI explanation that doesn't fit what was measured."""
    seen = lost = 0
    for m in d.get("matches", []):
        why, v = [], m["video"]
        if not m.get("explanation"):
            continue
        seen += 1
        a, b = d["original"].get("duration_s") or 0, v.get("duration_s") or 0
        kind, read = m.get("copy_type"), m.get("transcript") is not None and m.get("transcript_status") == "ok"
        if kind == "full_reupload" and a and b and not .7 <= b / a <= 1.4:
            why.append("the lengths are too different for a full copy")
        if kind in ("full_reupload", "clip") and read and m["transcript"] < 15 and (m.get("thumbnail") or 0) < 60 and (m.get("transcript_ai") or 0) < 40:
            why.append("neither the words nor the thumbnail match")
        said = verify.Said(json.dumps([d["original"], {k: x for k, x in m.items() if k != "explanation"}], ensure_ascii=False, default=str), [a, b, a / 60, b / 60])
        for o in m.get("overlaps", []):
            said.clocks |= {int(x) for k, x in o.items() if k.endswith(("start", "end"))}
        if said.find([{"box": m, "key": "explanation"}])[0]:
            why.append("it gives a number that wasn't measured")
        if why:
            lost += 1
            logging.getLogger("ping_intel").info("Reupload verdict removed: %s", why)
            m["copy_type"], m["explanation"] = "unclear", "The AI's description didn't fit the measurements, so it was taken out. Watch the video and decide."
    manager.record(seen, seen, lost)
