"""The brand fit check and the pitch that opens from it. No internet and no real AI."""
import io
import json
import re

import pandas as pd
import pytest
from pypdf import PdfReader

from web.tests.test_web import AI, CID, H, approve, connect, counts, creator, finish, pdf_text, razorpay, server, settle, signed_in  # noqa: F401
from web import make_samples as samples
from web.server import main, settings as S, store
from web.server.engines import channels
from tools.engine import manager, meter
from tools.pitch import advise, fit

F = pd.DataFrame


def brief(**k):
    return {"brand": "Demo Masala", "about": "packaged spices", "topics": ["recipe", "masala"], "ages": list(fit.AGES[2:4]), "gender": "female", "countries": ["IN"], "restricted": "",
            "competitors": [], "price": "", "goal": "", "trouble": False, **k}


def data(**k):
    """A home cooking channel: mostly women of 25 to 44 in India, two thirds of its own views from recipes, one video that ads made big."""
    v = F([("a1", "Dal recipe", 90000, 90000), ("a2", "Paneer masala at home", 70000, 70000), ("a3", "Kitchen tour", 40000, 40000), ("a4", "My mixer review", 40000, 40000), ("a5", "Festival recipe ad film", 500000, 1000)],
          columns=["video", "title", "views", "own_views"]).assign(desc="")
    v["text"] = v["title"]
    r = F([{"video": f"r{i}", "title": f"Upload {i}", "desc": "", "paid": False, "format": "Long-form", "published": f"2026-{11 - i // 4:02d}-{20 - i % 4 * 4:02d}", "views": 10000, "own_views": 10000, "averageViewPercentage": 40, "processing": False} for i in range(20)])
    demo = F([("age13-17", "female", 3), ("age18-24", "female", 12), ("age25-34", "female", 30), ("age35-44", "female", 20), ("age25-34", "male", 20), ("age45-54", "male", 15)], columns=["ageGroup", "gender", "viewerPercentage"])
    cs = [{"text": f"Which masala did you use, number {i}?" if i < 5 else f"Nice video, thank you {i}", "likes": i, "video": "a1", "video_title": "Dal recipe"} for i in range(50)]
    return {"views": 1_000_000, "start": "2025-12-01", "end": "2026-11-30", "source": "YouTube Analytics", "videos": v, "recent": r, "demo": demo, "demo_all": demo, "demo_place": "",
            "geo": F([("IN", 800000), ("AE", 100000)], columns=["country", "views"]), "comments": cs, "ads_share": .1, **k}


# ---------- the score ----------
def test_one_channel_three_brands_three_verdicts():
    good = fit.check(data(), brief())
    edge = fit.check(data(), brief(brand="Demo Mixer", topics=["mixer"], gender="any"))
    bad = fit.check(data(), brief(brand="Demo Razors", topics=["shaving", "beard"], gender="male", ages=list(fit.AGES[1:2])))
    assert [x["verdict"] for x in (good, edge, bad)] == [fit.STRONG, fit.POSSIBLE, fit.NO], [(x["score"], [(p["key"], p["points"]) for p in x["parts"]]) for x in (good, edge, bad)]
    assert bad["suggestions"] and bad["suggestions"][0]["category"] == "Food and spices" and "%" in bad["suggestions"][0]["why"] and not good["suggestions"]
    assert all(not fit.problems(x) for x in (good, edge, bad))


def test_views_from_ads_prove_nothing():
    p = {x["key"]: x for x in fit.check(data(), brief())["parts"]}["content"]
    assert p["numbers"]["views_on_topic"] == round(161000 / 241000, 4)              # not the 500,000 that ads bought
    assert "a5" not in [v["video"] for v in fit.check(data(), brief())["videos"]]    # and no idea is built on that video


def test_missing_data_is_said_and_never_filled_in():
    r = fit.check(data(comments=data()["comments"][:8]), brief())
    p = {x["key"]: x for x in r["parts"]}
    assert not p["demand"]["known"] and p["demand"]["points"] is None and not p["sponsors"]["known"]
    assert r["score"] == round(100 * sum(x["points"] for x in r["parts"] if x["known"]) / (35 + 25 + 15))
    for gap in ({"demo": F()}, {"geo": F()}, {"videos": F()}, {"views": 200}):
        r = fit.check(data(**gap), brief())
        assert r["verdict"] in (fit.UNKNOWN, fit.NO) and (r["verdict"] == fit.NO or r["score"] is None), gap
        assert not fit.problems(r)
    assert fit.check(data(demo=F()), brief())["verdict"] == fit.UNKNOWN and fit.check(data(views=200, geo=F([("IN", 190)], columns=["country", "views"])), brief())["verdict"] == fit.UNKNOWN


def test_rules_that_beat_the_score():
    assert "outside" in fit.check(data(), brief(countries=["AE"]))["blocks"][0]
    young = data()["demo"].assign(viewerPercentage=[20, 10, 30, 20, 10, 10])
    assert fit.check(data(demo_all=young), brief(restricted="alcohol"))["verdict"] == fit.NO
    ok = fit.check(data(), brief(restricted="alcohol"))
    assert ok["verdict"] == fit.STRONG and "law" in ok["cautions"][0]
    assert fit.check(data(demo_all=F()), brief(restricted="alcohol"))["verdict"] == fit.UNKNOWN      # nobody knows how many are under 18
    assert fit.check(data(), brief(trouble=True))["verdict"] == fit.NO
    r = data()["recent"]
    r.loc[0, ["title", "paid"]] = ["Cooking with Everest", True]
    assert "Everest" in fit.check(data(recent=r), brief(competitors=["everest"]))["blocks"][0].replace("everest", "Everest")
    r.loc[0, "paid"] = False
    x = fit.check(data(recent=r), brief(competitors=["everest"]))
    assert x["verdict"] == fit.STRONG and "Check that no deal" in x["cautions"][0]
    low = fit.check(data(), brief(gender="male", ages=["18-24"]))
    assert low["verdict"] == fit.NO                                                                  # the wrong people, however good the topic


def test_words_are_whole_words_in_every_script():
    p = fit.pattern(fit.split("tea, Recipes, air fryer, मसाला, मसाला"))
    assert p.search("Best TEA") and p.search("one recipe") and p.search("Air  fryers") and p.search("घर का मसाला, रोज")
    assert not p.search("our team") and not p.search("गरममसालादार")
    assert fit.split("a, tea,, TEA ,#chai\nchai") == ["tea", "chai"]


def test_repeated_comments_and_links_do_not_count():
    cs = [{"text": "masala!!", "likes": 1, "video": "a", "video_title": "t"}] * 100 + [{"text": "masala www.spam.com", "likes": 1, "video": "a", "video_title": "t"}] + [{"text": f"hello {i}", "likes": 0, "video": "a", "video_title": "t"} for i in range(39)]
    p = {x["key"]: x for x in fit.check(data(comments=cs), brief())["parts"]}["demand"]
    assert p["numbers"]["comments_read"] == 40 and p["numbers"]["comments_on_topic"] == 1


def test_the_engine_stops_a_changed_verdict():
    r = fit.check(data(), brief(countries=["AE"]))
    assert manager.inspect({**r, "verdict": fit.STRONG}, None, manager._new_sheet()) == ["the verdict did not follow from the score"]
    assert manager.inspect({**fit.check(data(), brief()), "score": 99}, None, manager._new_sheet()) == ["the score was not the sum of its parts"]
    assert manager.inspect(r, None, manager._new_sheet()) == []


# ---------- the written part ----------
def written(monkeypatch, answer):
    monkeypatch.setattr(advise._v, "ask_json", lambda *a, **k: answer)
    f = fit.check(data(), brief())
    return f, advise.brand_fit("Demo Masala", "spices", {}, "k", None, f)


def test_ai_cannot_change_the_verdict_or_invent_videos_and_comments(monkeypatch):
    f, b = written(monkeypatch, {"verdict": "Perfect fit!!", "headline": "h", "reasons_for": ["Great content that people love.", "50% are women", "'Dal recipe' leads", "a 3", "b 4"],
                                 "ideas": [{"video": 0, "text": "Idea"}, {"video": 0, "text": "Same video"}, {"video": 77, "text": "No such video"}, {"video": 1, "text": "Second"}], "quotes": [0, 99, "x", 0, 1]})
    assert b["verdict"] == f["verdict"] and b["reasons_for"] == ["50% are women", "'Dal recipe' leads", "a 3"]
    assert [i["title"] for i in b["ideas"]] == ["Dal recipe", "Paneer masala at home"] and b["ideas"][0]["views"] == 90000
    assert [q["text"] for q in b["quotes"]] == [f["comments"][0]["text"], f["comments"][1]["text"]]


# ---------- the whole way: check, pay, pitch ----------
ASK = {"channel_id": CID, "brand": "Demo Cookware", "about": "pots and pans", "topics": "recipe, dal, naan, rajma, kadhi, dabba, chai, chutney", "age_from": "25-34", "age_to": "35-44", "gender": "any", "countries": "IN"}
PITCH = {"channel_id": CID, "mode": "pitch", "start": "2026-11-01", "end": "2026-11-28"}


@pytest.fixture()
def channel(server, monkeypatch, counts):  # noqa: F811
    channels.db.delete_channel(CID)
    connect(monkeypatch, signed_in(server))
    d = samples.channel_data()
    keys = {None: "totals", "subscribedStatus": "subs_split", "day": "daily", "video": "videos", "creatorContentType": "formats", "insightTrafficSourceType": "traffic", "country": "geo",
            "ageGroup,gender": "demo", "city,country": "cities", "month": "yearly", "day,insightTrafficSourceType": "traffic_daily"}

    def rep(cr, s, e, metrics, dimensions=None, filters=None, **k):
        if metrics == "views,engagedViews":
            return d["engaged"]
        if dimensions == "day,insightTrafficSourceType" and "estimated" in metrics:
            return d["traffic_daily"].assign(estimatedMinutesWatched=1)
        key = keys[dimensions]
        return d[key].drop(columns=[x for x in ("title", "format", "length", "watch_hours") if key in ("videos", "yearly") and x in d[key]]).copy()
    title = {**dict(zip(d["videos"]["video"], d["videos"]["title"])), **dict(zip(d["recent"]["video"], d["recent"]["title"]))}
    cm = [{"video": "smplvid0000", "video_title": title["smplvid0000"], "text": f"Which kadhai is in this recipe, please tell me {i}" if i % 4 == 0 else f"Thank you so much {i}", "likes": i, "owner_replied": False, "author": "x"} for i in range(60)]
    for obj, name, fn in ((channels.yd, "run_report", rep), (channels.yd, "video_details", lambda cr, ids: {v: {"title": title.get(v, v), "seconds": 600, "live": False, "published": "2026-11-10"} for v in ids}),
                          (channels, "_details", lambda cr, ids: {}), (channels.usp, "lifetime_data", lambda *a: d["lifetime"]), (channels.recent, "performance", lambda *a: d["recent"].copy()),
                          (channels.reach, "fetch", lambda *a: (None, "")), (channels.voice, "fetch_comments", lambda *a, **k: (cm, {})),
                          (channels.organic, "by_video", lambda cr, ids, s, e: {v: None for v in ids})):
        monkeypatch.setattr(obj, name, fn)
    calls = []
    said = {**AI, "headline": "The viewers cook at home.", "decoded": [], "reasons_for": ["'Dal makhani, slow cooked overnight' shows the pot in use."], "reasons_against": ["Some views come from outside India."], "best_products": [],
            "ideas": [{"video": 0, "text": "Cook it again in the brand's pot."}, {"video": 1, "text": "One pot, three dinners."}], "quotes": [0, 1]}

    def claude(p, *a, **k):
        calls.append(p)
        meter.add("claude-sonnet-5-5", 1000, 100)
        return json.dumps(approve(p) if "last checker" in p else {"fixes": []} if "failed a check" in p else said)
    monkeypatch.setattr(channels.voice, "call_claude", claude)
    yield server, calls
    channels.db.delete_channel(CID)                    # the next test file starts without it


def test_check_then_pitch(channel):
    c, calls = signed_in(channel[0]), channel[1]
    r = c.post("/intel/api/report", json={**PITCH, "brand": "Demo Cookware"}, headers=H)
    assert r.status_code == 400 and "fit check" in r.json()["detail"]                              # no way round the check
    j = finish(c, c.post("/intel/api/fit", json=ASK, headers=H))
    assert j["status"] == "done", j["error"]
    assert j["result"]["verdict"] in fit.PASS and not j["has_pdf"] and calls == [], j["result"]     # not one AI call
    p = finish(c, c.post("/intel/api/report", json={**PITCH, "fit": j["id"], "revenue": True}, headers=H))
    assert p["status"] == "done", p["error"]
    b, f = p["result"]["brandfit"], p["result"]["fit"]
    assert b["verdict"] == f["verdict"] == j["result"]["verdict"] and f["score"] == j["result"]["score"] and p["result"]["brand"] == "Demo Cookware"
    assert len(b["ideas"]) == 2 and len(b["quotes"]) == 2 and 1 <= len(f["reasons"]) <= 3
    flat = lambda t: re.sub(r"\W+", "", t)  # noqa: E731
    raw = c.get(f"/intel/api/jobs/{p['id']}/pdf").content
    text = flat("".join(x.extract_text() for x in PdfReader(io.BytesIO(raw)).pages))
    for t in [f["measured"], *(x["finding"] for x in f["reasons"]), *(x["text"] for x in b["ideas"]), *(x["text"] for x in b["quotes"]), f["limitation"], "Contact Ping Network"]:
        assert flat(t) in text, t
    signed_in(c, "boss@pingnetwork.in")
    cost = {x["quota"]: x for x in c.get("/intel/api/admin").json()["costs"]}
    assert cost["fit"]["total"] == 0 and cost["fit"]["calls"] == 0 and cost["pitch"]["total"] > 0


def test_no_means_no_pitch_for_anyone(channel):
    c, calls = signed_in(channel[0]), channel[1]
    j = finish(c, c.post("/intel/api/fit", json={**ASK, "countries": "VN"}, headers=H))
    assert j["result"]["verdict"] == fit.NO and calls == []
    assert c.post("/intel/api/report", json={**PITCH, "fit": j["id"]}, headers=H).status_code == 400
    signed_in(c, "other@pingnetwork.in")                                                            # and nobody else's check
    assert c.post("/intel/api/report", json={**PITCH, "fit": j["id"]}, headers=H).status_code == 404


def test_a_brand_that_wants_everybody_is_refused(channel):
    c = signed_in(channel[0])
    assert c.post("/intel/api/fit", json={**ASK, "age_from": "13-17", "age_to": "65-", "countries": ""}, headers=H).status_code == 400
    assert c.post("/intel/api/fit", json={**ASK, "age_from": "45-54", "age_to": "18-24"}, headers=H).status_code == 400
    assert c.post("/intel/api/fit", json={**ASK, "topics": " , "}, headers=H).status_code == 400


def test_a_failed_brand_page_costs_nothing(channel, monkeypatch):
    c = signed_in(channel[0])
    j = finish(c, c.post("/intel/api/fit", json=ASK, headers=H))
    monkeypatch.setattr(channels.voice, "call_claude", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("busy")))
    p = finish(c, c.post("/intel/api/report", json={**PITCH, "fit": j["id"]}, headers=H))
    assert p["status"] == "failed" and "brand page" in p["error"] and c.get("/intel/api/me").json()["usage"]["pitch"]["used"] == 0


def test_creator_pays_for_a_check_after_three_and_for_a_pitch_only_after_a_yes(channel, monkeypatch, razorpay):  # noqa: F811
    c = creator(channel[0])
    store.set_setting("limits", {"creator": {"pitch": 0}})
    store.add_member(CID, "c@gmail.com")
    ids = [finish(c, c.post("/intel/api/fit", json={**ASK, "countries": x}, headers=H)) for x in ("IN", "VN", "VN")]
    assert c.post("/intel/api/fit", json=ASK, headers=H).status_code == 429                          # a no counts too
    c.post("/intel/api/pay", json={"tool": "fit"}, headers=H)
    assert list(razorpay.values())[-1]["amount"] == 10000
    settle(list(razorpay.values())[-1])
    assert c.post("/intel/api/pay/check", headers=H).json() == {"paid": ["fit"]}
    assert finish(c, c.post("/intel/api/fit", json=ASK, headers=H))["status"] == "done"
    r = c.post("/intel/api/report", json={**PITCH, "fit": ids[0]["id"]}, headers=H)
    assert r.status_code == 429 and "1,000" in r.json()["detail"]
    c.post("/intel/api/pay", json={"tool": "pitch"}, headers=H)
    settle(list(razorpay.values())[-1])
    c.post("/intel/api/pay/check", headers=H)
    assert c.post("/intel/api/report", json={**PITCH, "fit": ids[1]["id"]}, headers=H).status_code == 400
    assert c.get("/intel/api/me").json()["paid"]["pitch"] == 1                                       # a refused pitch doesn't use the payment
    assert finish(c, c.post("/intel/api/report", json={**PITCH, "fit": ids[0]["id"]}, headers=H))["status"] == "done"


def test_white_label_pitch_never_says_ping(channel):
    c = signed_in(channel[0])
    j = finish(c, c.post("/intel/api/fit", json=ASK, headers=H))
    p = finish(c, c.post("/intel/api/report", json={**PITCH, "fit": j["id"], "white": True, "contact": "me@x.com"}, headers=H))
    assert p["status"] == "done", p["error"]
    t = pdf_text(c.get(f"/intel/api/jobs/{p['id']}/pdf").content).lower()
    assert "ping network" not in t and "contact me@x.com" in re.sub(r"\s+", " ", t)
