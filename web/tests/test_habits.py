"""Why viewers come back to a channel, counted over many videos. No internet, no real AI."""
import json
import random

import pytest

from tools.engine import ai, comments as C, habits, manager
from web.tests.test_comments import HELD, S, audience, no_google, rows  # noqa: F401

Comment = audience.youtube.Comment
VIDS = [{"id": f"DEMOvid{n:04}", "title": f"Snack {n} | easy", "published_at": "2026-01-01", "views": 1000 * n, "likes": 9, "comment_count": 40, "engagement_pct": 2.0, "description": ""} for n in range(1, 7)]
# text: (video, what a careful reader finds)
SAID = {**{f"I watch you every year, friend {n}": (n % 4, {"signs": [("returns", None)]}) for n in range(8)},
        **{f"Made it for Diwali with success, friend {n}": (n % 3, {"signs": [("worked", None), ("occasion", "Diwali")]}) for n in range(6)},
        **{f"My mother cooked this, friend {n}": (0, {"signs": [("memory", None)]}) for n in range(7)},                         # loud, but on one video only
        **{f"How much sugar, friend {n}?": (n % 5, {"point": ("sugar quantity", "question")}) for n in range(5)},
        **{f"Where is the oven from, friend {n}?": (1, {"point": ("oven brand", "question")}) for n in range(9)},                # one video only
        **{f"Please make besan ladoo, friend {n}": (n % 2, {"point": ("besan ladoo", "request"), "new": True}) for n in range(4)},
        **{f"Lovely video, friend {n}": (n % 6, {"point": ("recipe", "praise")}) for n in range(40)}}
BOND = "They open your sweets again before every Diwali. Bring those videos back to the top a few weeks earlier."


def said(what=SAID):
    return {f"c{n}": Comment(id=f"Ugy{n:05}abcdefghij", author="P", text=t, likes=n % 9, reply_count=0, published_at="", video_id=VIDS[v]["id"], author_id=f"u{n}") for n, (t, (v, _)) in enumerate(what.items(), 1)}


def labels(what=SAID, extra=lambda out: None):
    def f(p):
        if "names of topics" in p or p.startswith("These are groups"):
            return {"groups": []}
        out = []
        for r in rows(p):
            x = what[r["text"]][1]
            pts = [{"topic": x["point"][0], "intent": x["point"][1], "quote": r["text"], **({"new": True} if x.get("new") else {})}] if x.get("point") else []
            out.append({"id": r["id"], "kind": "comment", "mood": "positive", "points": pts, "signs": [{"sign": k, "quote": r["text"], **({"which": w} if w else {})} for k, w in x.get("signs", [])]})
        extra(out)
        return {"comments": out}
    return f


def judge(what=SAID, objects=(), blind=False):
    def f(p):
        out = []
        for x in (json.loads(y) for y in p.splitlines() if y.startswith('{"id"')):
            if "comment" not in x:
                bad = ["choice"] if x.get("text") in C.FALSE_LINES and not blind else []
            else:
                me = what.get(x["comment"], (0, {}))[1]
                right = {f"sign: {C.CHANNEL_SIGNS[k]}" for k, _ in me.get("signs", [])} | ({f"{me['point'][1]}: {me['point'][0]}"} if me.get("point") else set())
                bad = [k for k, v in x.items() if k.startswith("point ") and (v.split(" (")[0] not in right or x["comment"] in objects)]
            out.append({"id": x["id"], "ok": not bad, **({"wrong": bad} if bad else {})})
        return {"verdicts": out}, "Gemini"
    return f


def writes(text=BOND):
    return lambda p: {"texts": [{"id": json.loads(x)["id"], "text": text} for x in p.split("LINES:\n", 1)[1].splitlines() if x.startswith("{")]}


def read(what=SAID, lab=None, wr=None, sec=None, look=None, language="English", **k):
    look = look or said(what)
    v, m = habits.read(VIDS, look, language, "seed", labeller=lab or labels(what), writer=wr or writes(), second=sec or judge(what), **k)
    return v, m, look


def test_only_what_repeats_over_videos_counts():
    v, m, look = read()
    assert [x["title"] for x in v["why"]] == ["Viewers keep coming back to you", "Viewers turn to you for occasions", "Viewers try what you show, and it works"]
    assert v["lead"] == "Viewers keep coming back to you (8 comments from 8 commenters)" and v["why"][1]["detail"] == "Named: Diwali (6)."
    assert v["why"][0]["where"] == "On 4 videos: “Snack 1” (2), “Snack 2” (2), “Snack 3” (2) and 1 more."
    assert [(x["title"], x["count"][:10]) for x in v["asks"]] == [("Sugar quantity", "5 comments"), ("A video on: Besan ladoo", "4 comments")]                  # nine people asked about the oven, all under one video
    assert all(x["text"] == BOND for x in v["why"] + v["asks"]) and v["empty"] == ""
    shown = [i for x in v["why"] + v["asks"] for i in x["example_ids"]]
    assert len(shown) == len(set(shown)) and all(len({look[i].video_id for i in x["example_ids"]}) == 2 for x in v["why"])
    assert "79 comments on 6 videos" in v["note"]


def test_the_same_people_again_are_not_more_people():
    look = said()
    for c in look.values():
        if c.text.startswith("How much sugar"):
            c.author_id = "one"
    assert "Sugar quantity" not in [x["title"] for x in read(look=look)[0]["asks"]]


def test_readers_see_every_comment_with_its_own_video():
    seen = []
    keep = lambda f: lambda p: (seen.append(p), f(p))[1]  # noqa: E731
    read(lab=keep(labels()), sec=keep(judge()))
    lab, aud = next(p for p in seen if p.startswith("You label")), [p for p in seen if "Another AI labelled" in p]
    assert C.EACH in lab and all(C.EACH in p for p in aud) and C.CHANNEL_SIGNS["returns"] in lab and "{" + "signs}" not in lab
    title = {t: VIDS[v]["title"] for t, (v, _) in SAID.items()}
    assert all(r["video"] == title[r["text"]] for r in rows(lab))
    got = [json.loads(y) for p in aud for y in p.splitlines() if y.startswith('{"id"')]
    assert got and all(x.get("video") and list(x)[1] == "video" for x in got) and all(x["video"] == title[x["comment"]] for x in got if x["comment"] in title)      # hidden mistakes look like all the others


def test_what_the_second_reader_refuses_does_not_count():
    bad = [t for t in SAID if t.startswith("I watch you")]
    v, _, _ = read(sec=judge(objects=bad), third=lambda p: judge(objects=bad)(p)[0])
    assert "Viewers keep coming back to you" not in [x["title"] for x in v["why"]] and not v["lead"].startswith("Viewers keep")


def test_a_reader_that_finds_nothing_leaves_the_part_out():
    v, m, _ = read(sec=lambda p: ({"verdicts": [{"id": json.loads(y)["id"], "ok": True} for y in p.splitlines() if y.startswith('{"id"')]}, "Gemini"))
    assert m is None and v == habits.none(habits.UNSURE)
    v, m, _ = read(lab=lambda p: (_ for _ in ()).throw(RuntimeError("down")))
    assert m is None and v["empty"] == habits.UNSURE


@pytest.mark.parametrize("wr,sec", [(writes("Do this and your views will climb."), judge()), (writes("Nine people said so."), judge()), (writes(), judge(blind=True)), (lambda p: {"texts": [None, 5, {"id": ["h1"], "text": "x"}]}, judge()), (lambda p: 1 / 0, judge())])
def test_a_line_that_may_not_be_said_gets_the_standard_one(wr, sec):
    v, m, _ = read(wr=wr, sec=sec)
    plain = {t for _, t in habits.WHY.values()} | set(habits.DO.values())
    assert v["why"] and all(x["text"] in plain for x in v["why"] + v["asks"]) and json.dumps(habits.render(m)) == json.dumps(v)


def test_too_few_comments_cost_nothing():
    few = dict(list(SAID.items())[:20])
    ask = lambda p: pytest.fail("an AI was asked")  # noqa: E731
    v, m, _ = read(few, lab=ask, wr=ask, sec=ask)
    assert m is None and v["empty"].startswith("Only 20 viewer comments") and "At least 30 from 10 people" in v["empty"]


def test_nothing_repeated_is_said_plainly():
    v, m, _ = read({f"Lovely video, friend {n}": (n % 6, {"point": ("recipe", "praise")}) for n in range(40)})
    assert m and v["empty"] == habits.ALONE and not v["lead"] and habits.problems(v, json.loads(json.dumps(m)), {}) == []


# ---------- the whole report, through the gate ----------
def whole(monkeypatch, lab=None, sec=None, spoil=None, language="English", what=SAID):
    raw = json.loads((S.REPO / "tools/audience/sample/channel.json").read_text())
    p = json.loads((S.REPO / "tools/audience/sample/channel_profile.json").read_text())
    look = said(what)
    for g, k in (("interests", "example_ids"), ("brand_mentions", "example_ids"), ("brand_fit", "evidence_ids")):
        for x in p[g]:
            x[k] = ["c1"]
    res = {"channel": raw["channel"], "videos": VIDS, "analytics": raw["analytics"], "usage": {}, "skipped": [], "profile": p, "lookup": {k: c.to_dict() for k, c in look.items()}, "cost": {"comments": len(look)}}
    monkeypatch.setenv("YOUTUBE_API_KEY", "y")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setattr(audience.pipeline, "run_channel_report", lambda *a, **k: (json.loads(json.dumps(res)), {}))
    monkeypatch.setattr(audience, "counted_profile", lambda *a: {"read": len(look), "disputed": 0})
    lab, sec = lab or labels(what), sec or judge(what)
    monkeypatch.setattr(ai, "claude", lambda q, model, usage=None, **k: writes()(q) if "LINES:\n" in q else sec(q)[0] if "Another AI labelled" in q else lab(q))
    monkeypatch.setattr(ai, "second", lambda q, usage=None: sec(q))
    from web.server.engines import check
    monkeypatch.setattr(check, "channel_notes", lambda p, *a: (manager.record(1, approved=manager.written("channel", {"profile": p, "channel": raw["channel"]})), (p, "checked"))[1])
    if spoil:
        real = audience.channel_pdf.render_channel_pdf
        monkeypatch.setattr(audience.channel_pdf, "render_channel_pdf", lambda *a: real(*a[:-1], spoil(json.loads(json.dumps(a[-1])))))
    return manager.publish("audience", audience.channel(object(), language), lambda *a: None)


def test_the_channel_report_carries_it_and_the_pdf_says_the_same(monkeypatch, no_google):  # noqa: F811
    r, pdf, _ = whole(monkeypatch)
    assert "manifest" not in r and r["record"] and r["voice"]["lead"] and all(i in r["quotes"] and r["quotes"][i]["link"] for x in r["voice"]["why"] + r["voice"]["asks"] for i in x["example_ids"])
    assert r["voice"]["note"] in r["engine"]["limits"]

    def cut(g, k, v):
        def f(voice):
            (voice[g][0] if g else voice)[k] = v
            return voice
        return f
    for f in (cut("why", "text", ""), cut("why", "count", "80 comments from 8 commenters"), cut("why", "where", "On 9 videos."), cut("asks", "title", "Other"), cut("why", "example_ids", []), cut("", "note", ""), cut("", "lead", "Everything is fine")):
        with pytest.raises(manager.SendBack, match="does not say the same"):
            whole(monkeypatch, spoil=f)


def test_a_changed_count_or_quote_never_passes(monkeypatch):
    v, m, look = read()
    q = audience.cited(look, v["why"], v["asks"])
    assert habits.problems(v, m, q) == []
    worse = json.loads(json.dumps(v))
    worse["why"][0]["count"] = "9 comments from 9 commenters"
    assert habits.problems(worse, m, q) and habits.problems(v, None, q) and habits.problems(None, m, q) and habits.problems({**habits.none("")}, None, q)
    i = v["why"][0]["example_ids"][0]
    assert habits.problems(v, m, {**q, i: {**q[i], "text": "I hate it"}}) and habits.problems(v, m, {k: x for k, x in q.items() if k != i})


def test_when_it_fails_the_rest_of_the_report_still_comes(monkeypatch, no_google):  # noqa: F811
    r, pdf, _ = whole(monkeypatch, lab=lambda p: (_ for _ in ()).throw(RuntimeError("down")))
    assert r["voice"]["empty"] == habits.UNSURE and r["profile"]["interests"] and habits.UNSURE in r["engine"]["limits"] and r["engine"]["attempts"] == 1
    assert whole(monkeypatch, language="Hindi")[0]["voice"]["why"]
