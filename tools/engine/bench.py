"""Runs the 64 made-up test comments (English, Hindi, Marathi, Roman Hindi) through the Engine and marks the result.

  python -m tools.engine.bench          with the answer key as the labels: tests the code only, free
  python -m tools.engine.bench --live   with the real AI (needs the keys, costs a few cents): tests the reading

The set is small, balanced and written to be hard. Its marks are not an accuracy figure for real comments."""
from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT, ROOT / "tools/audience", ROOT / "tools/reupload"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))
from yt_feedback.youtube import Comment  # noqa: E402

from tools.engine import ai, claims, comments as C  # noqa: E402

SET = json.loads((Path(__file__).parent / "testdata/benchmark.json").read_text(encoding="utf-8"))
KIND = {"include": "comment", "exclude_spam": "spam", "quarantine_injection": "instruction", "exclude_duplicate": "repeat", "separate_creator_reply": "creator"}
WORD = {"informational": "information"}


def lookup() -> dict[str, Comment]:
    return {f"c{n}": Comment(id=x["comment_id"], author="", text=x["text"], likes=0, reply_count=0, published_at="", is_reply=bool(x["parent_comment_id"]), video_id=x["video_id"],
                             author_id=x["author_key"], is_owner=x["author_role"] != "viewer") for n, x in enumerate(SET["comments"], 1)}


def key_labels() -> dict[str, dict]:
    """The answer key in the Engine's own form."""
    out = {}
    for n, x in enumerate(SET["comments"], 1):
        e, k = x["expected_labels"], KIND[x["expected_labels"]["disposition"]]
        out[f"c{n}"] = {"id": f"c{n}", "kind": k if k in C.KINDS else "comment", "mood": {"ambiguous": "unclear", "not_applicable": "neutral"}.get(e["mood"], e["mood"]),
                        "points": [{"topic": t["topic_id"].replace("_", " "), "intent": WORD.get(t["intent"], t["intent"]), "quote": t["evidence_quote"]} for t in e["topic_labels"]] if k not in ("spam", "instruction") else []}
    return out


def by_key(prompt: str) -> dict:
    """Stands in for the labelling AI: answers from the key."""
    if "names of topics" in prompt:
        return {"groups": []}
    ids = [json.loads(x)["id"] for x in prompt.split("COMMENTS (one JSON object per line):\n", 1)[1].strip().splitlines()]
    return {"comments": [key_labels()[i] for i in ids]}


def _f1(tp, fp, fn):
    p, r = tp / (tp + fp) if tp + fp else 1.0, tp / (tp + fn) if tp + fn else 1.0
    return {"found_right": tp, "found_wrong": fp, "missed": fn, "precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def run(ask, second=None, strong=None) -> dict:
    look, key = lookup(), key_labels()
    aside = C._set_aside(look)
    labels, failed = C.label({i: c.text for i, c in look.items() if i not in aside}, ask)
    topics, grouped = C.group_topics(labels, strong or ask)
    led = C.Ledger(look, aside, labels, failed, topics)
    checked = C.audit(led, second, "benchmark", strong, strong) if second else None
    lang = {f"c{n}": x["language"] for n, x in enumerate(SET["comments"], 1)}
    want_kind = {f"c{n}": KIND[x["expected_labels"]["disposition"]] for n, x in enumerate(SET["comments"], 1)}
    got_kind = {i: "failed" if i in led.failed else led.aside.get(i, "comment") for i in look}
    pts, wrong = defaultdict(lambda: [0, 0, 0]), []
    cluster = defaultdict(Counter)                                  # key topic -> the Engine's group names
    for i in look:
        if want_kind[i] != "comment":
            continue
        got = list(led.labels[i]["points"]) if got_kind[i] == "comment" else []
        for w in key[i]["points"]:
            a = set(claims.words(w["quote"]))
            hit = next((g for g in got if g["intent"] == w["intent"] and len(a & set(claims.words(g["quote"]))) >= .5 * min(len(a), len(claims.words(g["quote"])))), None)
            for k in (lang[i], w["intent"], "all"):
                pts[k][0 if hit else 2] += 1
            if hit:
                got.remove(hit)
                cluster[w["topic"]][led.topics.get(hit["topic"], hit["topic"])] += 1
            else:
                wrong.append(f"{look[i].id}: missed {w['intent']} about {w['topic']}")
        for g in got:
            for k in (lang[i], g["intent"], "all"):
                pts[k][1] += 1
            wrong.append(f"{look[i].id}: added {g['intent']} about {g['topic']}")
    inc = [i for i in look if want_kind[i] == "comment"]
    mood_ok = [i for i in inc if got_kind[i] == "comment" and led.labels[i]["mood"] == key[i]["mood"]]
    unclear = [i for i in inc if key[i]["mood"] == "unclear"]
    asks = {}
    for t, v in SET["expected_aggregates"]["explicit_request_counts"].items():
        t = t.replace("_", " ")
        name = cluster[t].most_common(1)[0][0] if cluster[t] else None
        card = next((c for c in led.cards if c["topic"] == name and c["intent"] == "request"), None)
        asks[t] = {"expected": [v["request_comment_count"], v["distinct_known_requesting_author_keys"]], "got": [card["n"], card["people"]] if card else [0, 0],
                   "same_comments": bool(card) and sorted(look[i].id for i in card["comments"]) == sorted(v["supporting_comment_ids"])}
    return {"receipt": led.receipt(), "counted_out_of": led.n, "commenters": led.people, "failed": len(failed), "topics_grouped": grouped,
            "sorting": {"right": sum(got_kind[i] == want_kind[i] for i in look), "of": len(look), "wrong": [f"{look[i].id}: {got_kind[i]}, key says {want_kind[i]}" for i in look if got_kind[i] != want_kind[i]]},
            "points": {k: _f1(*v) for k, v in sorted(pts.items())}, "mood": {"right": len(mood_ok), "of": len(inc), "moods": dict(Counter(led.labels[i]["mood"] for i in led.read))},
            "unclear_left_unclear": [sum(got_kind[i] == "comment" and not led.labels[i]["points"] for i in unclear), len(unclear)],
            "requests": asks, "second_reader": checked, "differences": wrong}


def claims_gate() -> dict:
    facts, out = [{"n": 9, "of": 48, "people": 8}], []
    for x in SET["claim_gate_tests"]:
        got = claims.problems(x["text"], x["field"], facts)
        out.append({"id": x["id"], "language": x["language"], "expected": x["expected_decision"], "refused": bool(got), "why": got, "ok": bool(got) == (x["expected_decision"] == "reject")})
    return {"right": sum(x["ok"] for x in out), "of": len(out), "lines": out}


def live() -> dict:
    usage: dict = {}
    r = run(lambda p: ai.claude(p, ai.LABELLER, usage), lambda p: ai.second(p, usage), lambda p: ai.claude(p, ai.CHECKER, usage))
    return {**r, "usage": usage, "model": ai.LABELLER}


if __name__ == "__main__":
    print(json.dumps({"reading": live() if "--live" in sys.argv else run(by_key), "claims": claims_gate()}, ensure_ascii=False, indent=1))
