"""The Ping Intelligence Engine's manager: no tool's report is published until it passes here.

Each tool does its own work and has it checked line by line (tools/pitch/verify.py). The manager then looks at the finished
report as a whole: was it really checked, is every quote a real comment, do the numbers fit together, is anything essential
missing, and did too much have to be taken out? A report that fails is sent back to the tool once. If it fails again it is
held back, and the person is told why. Every decision is kept for the Admin page.

It cannot promise a report without any mistake: it stops what the data doesn't support, not every wrong reading of it.
"""
from __future__ import annotations

import contextvars
import io
import logging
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
    return {"checks": 0, "lines": 0, "facts": 0, "corrected": 0, "removed": 0, "reviewed": True}


def record(lines: int, facts: int = 0, corrected: int = 0, removed: int = 0, reviewed: bool = True) -> None:
    """Every checker reports its work here, so the manager knows that it really ran."""
    s = _sheet.get()
    if s is not None:
        s["checks"] += 1
        s["lines"] += lines
        s["facts"] += facts
        s["corrected"] += corrected
        s["removed"] += removed
        s["reviewed"] = s["reviewed"] and reviewed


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


def _channel(r: dict) -> list[str]:
    p = r["profile"]
    out = _quotes(r, [p.get(k) or [] for k in ("interests", "brand_mentions", "brand_fit")])
    if not p.get("summary") or not p.get("interests"):
        out.append("nothing useful was left after checking")
    if not _total_100(p.get("sentiment")):
        out.append("the mood percentages did not add up")
    return out


def _numbers(r: dict) -> list[str]:
    out = [] if r.get("tiles") else ["the main numbers are missing"]
    if r["kind"] == "diagnosis" and not r.get("summary"):
        out.append("the summary is missing")
    if any(not _total_100(v.get("sentiment")) for v in (r.get("voices") or {}).values()):
        out.append("the mood percentages did not add up")
    return out


def _match(r: dict) -> list[str]:
    good = [x for x in (r.get("recs") or {}).values() if x.get("rec")]
    if not good and r.get("recs"):
        return ["the AI gave no usable recommendations"]
    out = ["another creator's name was still in a suggestion"] if any(x.get("flagged") for x in good) else []
    if any(not (x["rec"].get("titles") or x["rec"].get("priority")) for x in good):
        out.append("nothing useful was left after checking")
    return out


def _copies(r: dict) -> list[str]:
    bad = [m for m in r.get("matches", []) if m.get("band") == "strong" and (m.get("transcript") or 0) < MIN_WORDS]
    return ["a match was called strong without matching words"] if bad else []


RULES: dict[str, Callable[[dict], list[str]]] = {
    "video": _video, "channel": _channel, "diagnosis": _numbers, "pitch": _numbers, "analysis": _match, "scan": _copies, "ranks": lambda r: []}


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
    except (KeyError, TypeError, AttributeError):
        out = ["parts of it were missing"]
    if pdf is not None:
        try:
            from pypdf import PdfReader
            if not any(p.extract_text().strip() for p in PdfReader(io.BytesIO(pdf)).pages):
                raise ValueError("empty")
        except Exception:
            out.append("the PDF could not be read")
    return out


def _weak(sheet: dict) -> bool:
    total = sheet["lines"]
    return total >= 6 and sheet["removed"] / total > TOO_MANY


def coverage(r: dict) -> list[str]:
    """How many of the comments that exist were read, and why not all."""
    out, c = [], r.get("coverage")
    if c and c["total"] and c["read"] < ENOUGH * c["total"]:
        why = (f"This run was set to read up to {c['asked']:,}." if c["asked"] < c["total"] else
               "YouTube did not give the rest. They are usually hidden, deleted or held for review.")
        out.append(f"{c['read']:,} of {c['total']:,} comments were read ({round(100 * c['read'] / c['total'])}%). {why}")
    for name, v in (r.get("voices") or {}).items():
        st = v.get("stats") or {}
        n, all_ = st.get("comments_read") or 0, st.get("comments_collected") or 0
        if all_ and n < ENOUGH * all_:
            out.append(f"{name}: {n:,} of the {all_:,} collected comments were read ({round(100 * n / all_)}%), the most liked first.")
    return out


def limits(r: dict, sheet: dict) -> list[str]:
    """What the reader must know before relying on it."""
    out, n = [], r.get("comments_read")
    if kind_of(r) in ("video", "channel") and n is not None and n < FEW_COMMENTS:
        out.append(f"Only {n} {'comment was' if n == 1 else 'comments were'} read. That is too few to speak for the whole audience.")
    out += coverage(r)
    if not sheet["reviewed"]:
        out.append("The second reading by AI didn't work this time, so only numbers, titles and quotes were checked.")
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
            result["engine"] = {**sheet, "attempts": attempt, "limits": limits(result, sheet)}
            keep({"tool": tool, "status": "published", "attempts": attempt, "why": "", **sheet})
            return result, pdf, name
        log.warning("Engine sent %s back (try %d): %s", tool, attempt, why or "too many lines removed")
        if attempt == 1:
            say("The Engine found a problem and sent it back to be redone", .05)
    keep({"tool": tool, "status": "held", "attempts": 2, "why": "; ".join(why), **sheet})
    raise SendBack(shown or f"The Engine held this report back because {' and '.join(why)}. Please run it again.")
