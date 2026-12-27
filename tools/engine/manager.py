"""The Ping Intelligence Engine's manager: no tool's report is published until it passes here.

Each tool does its own work and has it checked line by line (tools/pitch/verify.py). The manager then looks at the finished
report as a whole: was it really checked, is every quote a real comment, do the numbers fit together, is anything essential
missing, and did too much have to be taken out? A report that fails is sent back to the tool once. If it fails again it is
held back, and the person is told why. Every decision is kept for the Admin page.

It cannot promise a report without any mistake: it stops what the data doesn't support, not every wrong reading of it.
"""
from __future__ import annotations

import contextvars
import hashlib
import io
import json
import logging
import re
import unicodedata
from collections import Counter
from typing import Callable

log = logging.getLogger("ping_intel")
_sheet: contextvars.ContextVar[dict | None] = contextvars.ContextVar("engine_sheet", default=None)

TOO_MANY = .4            # more than this share of the lines taken out: the work wasn't good enough. A starting limit
FEW_COMMENTS = 30        # fewer viewer comments than this can't speak for an audience. A starting limit
ENOUGH = .9              # below this share of the comments, the reader is told how many were read
MIN_WORDS = 30           # the same limit as the Reupload Finder's own rule for a "strong" match


class SendBack(Exception):
    """The work can't be published as it is. The message is shown to the person if redoing it doesn't help."""


def _new_sheet() -> dict:
    return {"checks": 0, "lines": 0, "facts": 0, "corrected": 0, "removed": 0, "reviewed": True, "approved": set()}


def same(t) -> str:
    return " ".join(str(t or "").split())


def record(lines: int, facts: int = 0, corrected: int = 0, removed: int = 0, reviewed: bool = True, approved=()) -> None:
    """Every checker reports its work here, so the manager knows that it really ran."""
    s = _sheet.get()
    if s is not None:
        s["checks"] += 1
        s["lines"] += lines
        s["facts"] += facts
        s["corrected"] += corrected
        s["removed"] += removed
        s["reviewed"] = s["reviewed"] and reviewed
        s["approved"] |= {same(t) for t in approved}


# ---------- what each kind of report must have ----------
def _total_100(s: dict | None) -> bool:
    v = [x for k, x in (s or {}).items() if k.split("_")[0] in ("positive", "neutral", "negative")]
    return not v or sum(v) in (0, 100)


def _quotes(r: dict, groups) -> list[str]:
    ids = [i for g in groups for x in g for i in (x.get("example_ids") or x.get("evidence_ids") or [])]
    bare = [x for g in groups for x in g if not (x.get("example_ids") or x.get("evidence_ids"))]
    out = ["a quoted comment could not be found"] if any(i not in r.get("quotes", {}) for i in ids) else []
    return out + (["a point had no comment behind it"] if bare else [])


def _video(r: dict) -> list[str]:
    if r.get("method") != "estimate":
        return _counted(r)                                    # a missing record is a reason to stop, not a reason to check less
    p, groups = r["report"], [r["report"].get(k) or [] for k in ("themes", "questions", "requests", "complaints", "praise")]
    out = _quotes(r, groups)
    if not p.get("summary") or not any(groups):
        out.append("nothing useful was left after checking")
    if not _total_100(p.get("sentiment")):
        out.append("the mood percentages did not add up")
    if any(x.get("mentions", 0) > r["comments_read"] for g in groups for x in g):
        out.append("a point claimed more comments than were read")
    if r.get("coverage") and r["coverage"]["read"] != r["comments_read"]:
        out.append("the number of comments read was not reported correctly")
    return out


def _counted(r: dict) -> list[str]:
    """Audience Notes, comment by comment. The report is made again from its record by code, and must come out the same."""
    from tools.engine import comments
    m, p = r.get("manifest"), r["report"]
    if not isinstance(m, dict):
        return ["its record of the comments is missing"]
    c = {**comments.receipt(m["rows"]), **m["scope"]}
    d = comments.decide(c)
    out = list(d["why"])
    if {k: r["receipt"].get(k) for k in c} != c:
        out.append("its count of the comments is not what the record says")
    if m["advice"] != d["advice"]:
        out.append("it gave advice without enough comments")
    again = comments.render(m)
    if any(json.dumps(p.get(k), sort_keys=True) != json.dumps(v, sort_keys=True) for k, v in again.items()) or p.get("counted") != c["read"]:
        out.append("something in the report is not what the counts say")
    if any(q not in m["rows"] or hashlib.sha256(x["text"].encode()).hexdigest()[:16] != m["rows"][q]["text"] for q, x in r["quotes"].items()) \
            or any(i not in r["quotes"] for g in (*SHOWN, "opportunities", "why") for x in p[g] for i in x["example_ids"]):
        out.append("a quoted comment could not be found")
    if any(x.get("link") and hashlib.sha256(x["link"].rsplit("&lc=", 1)[-1].encode()).hexdigest()[:16] != m["rows"][q]["yt"] for q, x in r["quotes"].items() if q in m["rows"]):
        out.append("a link went to another comment")
    ids = [x["yt"] for x in m["rows"].values() if x["at"] != "listed twice"]
    if len(ids) != len(set(ids)):
        out.append("a comment was counted twice")
    if r["comments_read"] != c["read"] + sum(c["left_out"].values()) or r["coverage"]["read"] != r["comments_read"]:
        out.append("the number of comments read was not reported correctly")
    return out


def _channel(r: dict) -> list[str]:
    p = r["profile"]
    out = _quotes(r, [p.get(k) or [] for k in ("interests", "brand_mentions", "brand_fit")])
    if not p.get("summary") or not p.get("interests"):
        out.append("nothing useful was left after checking")
    if not _total_100(p.get("sentiment")):
        out.append("the mood percentages did not add up")
    from tools.engine import habits
    return out + habits.problems(r.get("voice"), r.get("manifest"), r.get("quotes", {}))


def _numbers(r: dict) -> list[str]:
    out = [] if r.get("tiles") else ["the main numbers are missing"]
    if r["kind"] == "diagnosis" and not r.get("summary"):
        out.append("the summary is missing")
    if any(not _total_100(v.get("sentiment")) for v in (r.get("voices") or {}).values()):
        out.append("the mood percentages did not add up")
    if r["kind"] == "pitch" and r.get("fit"):
        from tools.pitch import fit
        f, b = r["fit"], r.get("brandfit")
        out += fit.problems(f)
        if f["verdict"] not in fit.PASS:
            out.append("the brand is not a fit")
        if not b or b["verdict"] != f["verdict"]:
            out.append("the verdict was not the one that was measured")
        elif any(q["text"] not in f["quotable"] for q in b.get("quotes") or []):
            out.append("a quoted comment could not be found")
    return out


def _fit(r: dict) -> list[str]:
    from tools.pitch import fit
    return fit.problems(r)


def _match(r: dict) -> list[str]:
    good = [x for x in (r.get("recs") or {}).values() if x.get("rec")]
    if not good and r.get("recs"):
        return ["the AI gave no usable recommendations"]
    out = ["another creator's name was still in a suggestion"] if any(x.get("flagged") for x in good) else []
    if any(not (x["rec"].get("titles") or x["rec"].get("priority")) for x in good):
        out.append("nothing useful was left after checking")
    return out


def _copies(r: dict) -> list[str]:
    from reupload_finder import pipeline
    out = []
    if any(m.get("band") == "strong" and (m.get("transcript") or 0) < MIN_WORDS for m in r.get("matches", [])):
        out.append("a match was called strong without matching words")
    if any(m.get("band") and m["band"] != pipeline.band(m["combined"]) for m in r.get("matches", [])):
        out.append("a match was not called what its score says")
    if any(m.get("explanation") and m["explanation"] != measured(m) for m in r.get("matches", [])):
        out.append("a match was described with something that was not measured")
    return out


def measured(m: dict) -> str:
    """What code measured about a possible copy, in fixed words. The kind of copy is AI's reading and is shown as a label."""
    said = [("the title and description", m.get("metadata")), ("the thumbnail", m.get("thumbnail")), ("the spoken words", m.get("transcript"))]
    have = [f"{n} {v} of 100" for n, v in said if v is not None]
    gone = "" if m.get("transcript") is not None else " The spoken words could not be compared."
    more = f" AI rates the meaning of the words {m['transcript_ai']} of 100, translations included." if m.get("transcript_ai") is not None else ""
    return (f"Likeness: {', '.join(have)}." if have else "Nothing could be measured.") + gone + more


SHOWN = ("themes", "questions", "requests", "complaints", "praise")


def written(kind: str, r: dict) -> list[str]:
    """Every sentence in the finished report that an AI wrote. Counted Audience Notes has none, and Reupload Finder has none."""
    out: list = []

    def take(box, *names):
        for name in names:
            field = name.split(".")
            v = (box or {}).get(field[0])
            for x in v if isinstance(v, list) else [v]:
                out.append(x.get(field[1]) if isinstance(x, dict) and len(field) == 2 else x.get("text") if isinstance(x, dict) else x)
    if kind == "video" and r.get("method") == "estimate":
        take(r["report"], "headline", "summary", *(f"{k}.{'summary' if k == 'themes' else 'text'}" for k in SHOWN), "video_ideas", "action_items")
        out.append(r["report"]["sentiment"].get("mood"))
        out = [x for x in out if x != f"What viewers say about {r['video']['title']}"]
    elif kind == "channel":
        take(r["profile"], "headline", "summary", "audience_snapshot", "interests.summary", "video_moods.note", "brand_mentions.summary", "brand_fit.why", "what_works", "next_steps")
        take(r["profile"].get("brand_safety"), "notes")
        out = [x for x in out + [r["profile"]["sentiment"].get("mood")] if x != f"Who watches {r['channel']['title']}"]
    elif kind in ("diagnosis", "pitch"):
        from tools.pitch import verify
        plain = r.get("plain_summary")
        out += [x["box"][x["key"]] for x in verify.lines({"diag": None if plain else {"summary": r.get("summary"), "key_takeaways": r.get("takeaways")}, "advice": r.get("advice"), "usp": r.get("usp"), "brandfit": r.get("brandfit")})]
        for v in (r.get("voices") or {}).values():
            take(v, "summary", "themes.summary", "questions", "content_requests", "complaints", "brand_signals")
    elif kind == "analysis":
        for x in r["recs"].values():
            take(x.get("rec"), "diagnosis", "titles.title", "titles.why", "description_first_lines", "tags", "thumbnail", "spoken_keywords_next_time", "end_screen_and_playlist", "priority")
    return [same(x) for x in out if same(x)]


# What is true of every report of its kind, whatever the AI wrote.
STANDING = {"analysis": "These are tests to try. Only YouTube decides what it suggests next to a video, and nobody can promise a place there.",
            "fit": "The score compares this channel with what was filled in about the brand. The weights are Ping's own starting points, and the brand decides for itself.",
            "scan": "The scores measure likeness. They don't show who owns a video or whether a copy was allowed: watch it and check before you act."}

RULES: dict[str, Callable[[dict], list[str]]] = {
    "video": _video, "channel": _channel, "diagnosis": _numbers, "pitch": _numbers, "fit": _fit, "analysis": _match, "scan": _copies, "ranks": lambda r: []}


def kind_of(r: dict) -> str:
    return r.get("kind") or ("scan" if "matches" in r and "original" in r else "")


def _has_ai(kind: str, r: dict) -> bool:
    if kind in ("diagnosis", "pitch"):
        return any(r.get(k) for k in ("advice", "usp", "brandfit", "voices"))
    if kind == "scan":
        return any(m.get("explanation") for m in r["matches"])
    if kind == "analysis":
        return any(x.get("rec") for x in r["recs"].values())
    return kind in ("video", "channel")


def inspect(r: dict, pdf: bytes | None, sheet: dict) -> list[str]:
    """What is wrong with the finished report. Empty: it may be published."""
    kind = kind_of(r)
    if kind not in RULES:
        return ["it is a kind of report the Engine doesn't know"]
    try:
        out = RULES[kind](r)
        if _has_ai(kind, r) and not sheet["checks"]:
            out.append("its text was never checked")
        elif sheet.get("approved") is not None and any(x not in sheet["approved"] for x in written(kind, r)):
            out.append("a line in it was never checked")
    except (KeyError, TypeError, AttributeError):
        out = ["parts of it were missing"]
    if pdf is not None:
        try:
            from pypdf import PdfReader
            text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
            if not text.strip():
                raise ValueError("empty")
            if want := _printed(kind, r):
                if lost := _lost(want, "\n".join(_body(p) for p in PdfReader(io.BytesIO(pdf)).pages)):
                    log.warning("The PDF does not have %d of %d texts, the first is number %d", len(lost), len(want), lost[0])
                    out.append("the PDF does not say the same as the page")
        except Exception:
            out.append("the PDF could not be read")
    return out


def _body(page) -> str:
    """The text of a PDF page without its running head and foot, found by their place on the page, so a sentence that goes on overleaf stays one sentence."""
    out, top, mm = [], float(page.mediabox.height), 72 / 25.4

    def take(text, cm, tm, font, size):
        y = tm[5] * cm[3] + cm[5]
        if 16 * mm < y and (y < top - 18 * mm or page.page_number == 0) or not text.strip():
            out.append(text)
    page.extract_text(visitor_text=take)
    return "".join(out)


_RTL = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefe]")          # Hebrew and Arabic scripts


def _letters(t: str) -> str:
    """The letters, marks and digits of every script, and + and %, in one spelling. Spaces, punctuation, emoji and the PDF's own control codes don't count."""
    t = unicodedata.normalize("NFKC", "".join(c for c in t if unicodedata.category(c) not in ("Cc", "Cf")))
    return "".join(c for c in t if c in "+%" or unicodedata.category(c)[0] in "LMN" and not 0xFE00 <= ord(c) <= 0xFE0F)


def _runs(t: str) -> Counter:
    """What can be compared when the order can't: right-to-left words, Latin words and numbers whole, letters of other scripts one by one
    (a PDF may show a gap inside an Indian word), each with how often it stands there."""
    t = unicodedata.normalize("NFKC", "".join(c for c in t if c in " \n" or unicodedata.category(c) not in ("Cc", "Cf")))
    return Counter(w for x in re.findall(f"(?:{_RTL.pattern})+|[0-9]+|[A-Za-z\u00c0-\u024f\u1e00-\u1eff]+|\\S", t) if (w := _letters(x)))


def _lost(want: list[str], text: str) -> list[int]:
    """Which of these texts the PDF doesn't have, one after the other, so a line can't be excused by the same words elsewhere. Right-to-left text keeps its words
    in a PDF but not the order of words, numbers and Latin names: it must be there word for word between the lines before and after it."""
    text = unicodedata.normalize("NFKC", "".join(c for c in text if c in " \n" or unicodedata.category(c) not in ("Cc", "Cf")))
    at = [i for i, c in enumerate(text) if _letters(c)]
    flat, pos, lost, waiting = "".join(text[i] for i in at), 0, [], []

    def there(end):
        """Do the waiting right-to-left texts stand between the last line found and this place?"""
        here = _runs(text[at[pos] if pos < len(at) else len(text): at[end] if end < len(at) else len(text)])
        return not sum((_runs(want[n]) for n in waiting), Counter()) - here
    for n, x in enumerate(want):
        if _RTL.search(x):
            waiting.append(n)
            continue
        x = _letters(x)
        k = first = flat.find(x, pos)
        if k < 0:
            lost.append(n)
            continue
        while waiting and k >= 0 and not there(k):           # a short line can also stand inside the text that is waited for
            k = flat.find(x, k + 1)
        if k < 0:
            lost, k = lost + waiting, first
        waiting, pos = [], k + len(x)
    if waiting and not there(len(at)):
        lost += waiting
    return sorted(lost)


def _printed(kind: str, r: dict) -> list[str]:
    """Everything a counted report says, in the order the PDF prints it: every count beside its own title, every tip, note and quoted comment, in any language."""
    if kind == "channel":
        return _printed_profile(r)
    if kind != "video" or r.get("method") == "estimate":
        return []
    from yt_feedback import pdf_report
    p, short, n = r["report"], pdf_report._short, r["report"]["numbers"]
    quote = lambda ids, k: [pdf_report.shown(r["quotes"][i]["text"]) for i in ids[:k] if i in r["quotes"]]  # noqa: E731
    out = [f"{n['comments']:,} different comments", f"{n['points']:,} classified points", f"{n['asking']:,} ask a question", f"{n['requesting']:,} request something",
           p["headline"], *(x for x in p["summary"].split("\n") if x != p["sentiment"]["mood"])]
    for x in p["why"]:
        out += [f"{x['title']} {x['count']}", x["detail"], x["text"], *quote(x["example_ids"], 2)]
    for x in p["opportunities"]:
        out += [x["title"] or f"A video about: {x['topic']}", x["hook"], f"{x['share_of_top']}% of the comments behind this video's biggest need {x['evidence']}", *quote(x["example_ids"], 2)]
    out += [*p["action_items"], *p["video_ideas"], p["sentiment"]["mood"]]
    for x in p["themes"]:
        out += [f"{short(x['name'], 48)} {x['count']}", x["summary"], *quote(x["example_ids"], 1)]
    for x in (x for k in ("questions", "requests", "complaints", "praise") for x in p[k]):
        out += [f"{x['text']} {x['count']} {x['status']}", *quote(x["example_ids"], x["show"])]
    out += [*p["reading"], *(f"{t} {k}" for t, k in p["check"] if k), *p["notes"]]
    return [y for x in out for y in x.split("\n") if _letters(y)]


def _printed_profile(r: dict) -> list[str]:
    """The same for a channel's Audience Profile."""
    from yt_feedback import pdf_report
    p, s, v = r["profile"], r["profile"]["sentiment"], r["voice"]
    quote = lambda ids, k=1: [pdf_report.shown(r["quotes"][i]["text"]) for i in ids[:k] if i in r["quotes"]]  # noqa: E731
    total = max(sum(s[f"{k}_pct"] for k in ("positive", "neutral", "negative")), 1)
    out = [f"{r['comments_read']:,} comments read from the {r['videos_read']} latest videos", f"{round(100 * s['positive_pct'] / total)}% POSITIVE COMMENTS", v["lead"], p["headline"], p["summary"]]
    for x in [*v["why"], *v["asks"]]:
        out += [f"{x['title']} {x['count']}", x["detail"], x["where"], x["text"], *quote(x["example_ids"], 2)]
    out += [v["note"], v["empty"], p["audience_snapshot"], s["mood"]]
    for x in p["interests"]:
        out += [f"{x['name']} {x['sentiment']} {x['share_pct']}% of comments", x["summary"], *quote(x["example_ids"])]
    for x in p["brand_mentions"]:
        out += [f"{x['brand']} {x['kind']} {x['mentions']} mention", x["summary"], *quote(x["example_ids"])]
    for x in p["past_sponsors"]:
        out += [x["brand"], x["evidence"]]
    for x in p["brand_fit"]:
        out += [f"{x['category']} {x['fit']} fit", x["why"], ", ".join(x["example_brands"]), *quote(x["evidence_ids"])]
    out += [p["brand_safety"]["rating"], *p["brand_safety"]["notes"], *p["what_works"], *p["next_steps"], r.get("counting", "")]
    return [y for x in out for y in str(x).split("\n") if _letters(y)]


def _weak(sheet: dict) -> bool:
    total = sheet["lines"]
    return total >= 6 and sheet["removed"] / total > TOO_MANY


def coverage(r: dict) -> list[str]:
    """How many of the comments that exist were read, and why not all."""
    out, c = [], r.get("coverage")
    if c and c["total"] and c["read"] < ENOUGH * c["total"]:
        why = (f"This run was set to read up to {c['asked']:,}." if c["asked"] < c["total"] else
               "YouTube did not hand over the rest and doesn't say why.")
        out.append(f"{c['read']:,} of {c['total']:,} comments were read ({round(100 * c['read'] / c['total'])}%). {why}")
    for name, v in (r.get("voices") or {}).items():
        st = v.get("stats") or {}
        n, all_ = st.get("comments_read") or 0, st.get("comments_collected") or 0
        if all_ and n < ENOUGH * all_:
            out.append(f"{name}: {n:,} of the {all_:,} collected comments were read ({round(100 * n / all_)}%), the most liked first.")
    return out


def limits(r: dict, sheet: dict) -> list[str]:
    """What the reader must know before relying on it."""
    if r.get("told"):
        return list(r["told"])                                # counted: its own list has everything
    first = [STANDING[kind_of(r)]] if kind_of(r) in STANDING else []
    if r.get("method") == "estimate":
        first.append("This is an estimated report: one AI read all comments at once and guessed the shares. Nothing in it was counted.")
    if r.get("ads_known") is False:
        first.append("YouTube didn't say how many of these views came from ads. They can't be called organic.")
    out, n = first, r.get("comments_read")
    if kind_of(r) in ("video", "channel") and n is not None and n < FEW_COMMENTS:
        out.append(f"Only {n} {'comment was' if n == 1 else 'comments were'} read. That is too few to speak for the whole audience.")
    out += coverage(r) + ([r["counting"]] if r.get("counting") else [])
    if kind_of(r) == "channel":
        out += [x for x in ((r.get("voice") or {}).get("note"), (r.get("voice") or {}).get("empty")) if x]
    if not sheet["reviewed"]:
        out.append("The second reading by AI didn't work this time, so the lines nobody could check were left out.")
    if _weak(sheet):
        out.append(f"{sheet['removed']} points were taken out because the data did not support them, so this report is shorter than usual.")
    return out


# ---------- the gate ----------
def publish(tool: str, make: Callable, say: Callable, keep: Callable[[dict], None] = lambda d: None):
    """Have the tool make its report, inspect it, send it back once if needed. Returns the report only when it passed.
    make(say) -> (result, pdf or None, pdf name)."""
    why: list[str] = []
    for attempt in (1, 2):
        token = _sheet.set(_new_sheet())
        try:
            try:
                result, pdf, name = make(say)
                why, sheet = inspect(result, pdf, _sheet.get()), _sheet.get()
                shown = ""
            except SendBack as e:
                result, sheet, why, shown = None, _sheet.get(), [str(e)], str(e)
        finally:
            _sheet.reset(token)
        weak = result is not None and not why and _weak(sheet)
        if result is not None and not why and not (weak and attempt == 1):
            if m := result.pop("manifest", None):               # the full record is for the gate only: the page gets its fingerprint
                from tools.engine import comments
                result["record"] = comments.digest(m)
            sheet = {k: v for k, v in sheet.items() if k != "approved"}
            result["engine"] = {**sheet, "attempts": attempt, "limits": limits(result, sheet)}
            keep({"tool": tool, "status": "published", "attempts": attempt, "why": "", **sheet})
            return result, pdf, name
        log.warning("Engine sent %s back (try %d): %s", tool, attempt, why or "too many lines removed")
        if attempt == 1:
            say("The Engine found a problem and sent it back to be redone", .05)
    keep({"tool": tool, "status": "held", "attempts": 2, "why": "; ".join(why), **{k: v for k, v in sheet.items() if k != "approved"}})
    raise SendBack(shown or f"The Engine held this report back because {' and '.join(why)}. Please run it again.")
