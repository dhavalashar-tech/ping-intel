"""The mistakes found in the first real reports. Each one stays fixed. All names and numbers are invented."""
import copy
import datetime as dt
import io

import pandas as pd
import pytest
from pypdf import PdfReader

from web.tests.test_web import samples  # first: it sets the test settings
from tools.engine import comments as C
from tools.pitch import advise, fit, report, usp, verify
from web.server.engines import channels


@pytest.fixture
def data():
    return copy.deepcopy(samples.channel_data())


def facts(d):
    return verify.Facts(d, samples.START, samples.END)


def why(text, kind, f):
    return " / ".join(w for _, w in verify.examine(text, kind, f)[0])


def words(pdf):
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)


def test_1_action_points_never_share_a_line(monkeypatch):
    """Every line of an action, and every number box, starts below the action before it, on whichever page it lands."""
    long = "Make one long video a week from the dishes that already do well, put the finished dish in the first five seconds, and say in the title how long it takes. " * 2
    for start in (30, 150, 230, 268):
        pdf, seen, measuring = report._setup(), [], []
        pdf.add_page()
        pdf.set_y(start)
        write = pdf.multi_cell

        def spy(w, h=None, text="", **k):
            if k.get("dry_run") or measuring:                # fpdf2 measures by calling itself once more
                measuring.append(1)
                try:
                    return write(w, h, text, **k)
                finally:
                    measuring.pop()
            page, y = pdf.page, pdf.get_y()
            out = write(w, h, text, **k)
            seen.append((page, y, pdf.page, pdf.get_y(), text))
            return out
        monkeypatch.setattr(pdf, "multi_cell", spy)
        report._key_actions(pdf, {}, [{"section": "Content strategy", "text": f"{n} {long}"} for n in range(5)])
        body = [x for x in seen if x[4][:1].isdigit()]
        assert len(body) == 5 and all(a[0] == a[2] for a in body)                 # none is split over two pages
        assert all((b[0], b[1]) >= (a[2], a[3]) for a, b in zip(body, body[1:]))


def test_2_a_sentence_is_never_cut_in_the_middle():
    s = verify.sentences
    assert s("The big ad-led videos (e.g. 'Rice Bowl') got bought views. Make more dal.") == ["The big ad-led videos (e.g. 'Rice Bowl') got bought views.", "Make more dal."]
    assert s("'What? No Oven! Easy Cake' did well. Repeat it.") == ["'What? No Oven! Easy Cake' did well.", "Repeat it."]
    t = "Dal videos do well. 'Rice Bowl' got 9M views. Those views were bought, so don't read it as demand. Make more dal."
    assert verify.without(t, {"'Rice Bowl' got 9M views."}) == "Dal videos do well. Make more dal."


def test_3_one_figure_for_the_part_viewed_and_the_right_age(data, monkeypatch):
    assert usp._seen({"averageViewPercentage": 11.0, "own_pct_viewed": 5.0}) == 5 and usp._seen({"averageViewPercentage": 11.0, "own_pct_viewed": float("nan")}) == 11
    monkeypatch.setattr(report, "_today", lambda: dt.date(2026, 12, 27))
    data["info"].setdefault("snippet", {})["publishedAt"] = "2012-05-01T00:00:00Z"
    f = facts(data)
    assert f.age == 14 and "14 years old" in why("Use the 12-year-old library.", "do", f) and "years old" not in why("Use the 14-year-old library.", "do", f)


def test_4_advice_fits_the_date_and_says_one_thing(data, monkeypatch):
    monkeypatch.setattr(report, "_today", lambda: dt.date(2026, 12, 27))
    assert report.coming()["Makar Sankranti"] == 18 and "18 days from now" in report.calendar()
    f = facts(data)
    assert "too late" in why("Publish til recipes 3-4 weeks before Sankranti.", "do", f)
    assert "too late" not in why("Send the offer two weeks before the day of the launch.", "do", f)
    assert "too late" not in why("Publish til recipes for Sankranti now.", "do", f)
    assert "decide about it later" in why("Stop the Christmas Shorts. Look at them again on 31 December before you decide.", "do", f) or "decide about it later" in why("Stop the Christmas Shorts and look at them again before you decide.", "do", f)


def test_5_no_claim_that_viewers_watch_to_the_end(data):
    f = facts(data)
    for t in ("Viewers watch to the end and subscribe.", "People who watch these videos through to the end like them.", "They stay until the very end."):
        assert "watch to the end" in why(t, "good", f), t
    assert "watch to the end" not in why("Add an end screen to each video.", "do", f)
    f.sub_share = .03
    assert "3% of the views" in why("It has a loyal audience.", "good", f)
    f.sub_share = .4
    assert "loyal" not in why("It has a loyal audience.", "good", f)


def test_6_city_shares_are_of_all_views(data):
    total = float(data["totals"].iloc[0]["views"])
    data["cities"] = pd.DataFrame({"city": ["Delhi", "Pune"], "country": ["IN", "IN"], "views": [total * .3, total * .2], "estimatedMinutesWatched": [10, 10]})
    f = report.report_facts(data, samples.START, samples.END)
    assert "top_regions_share" not in f and any(abs(v - .3) < .001 for v in f["regions_share_of_all_views_where_city_is_known"].values())
    assert any(abs(p - 30) < .01 for p in facts(data).pcts) and "Of all views" in words(report.build_pdf(data, samples.START, samples.END))


def test_7_a_year_is_not_set_against_a_quarter(data):
    f = facts(data)
    f.own, f.counts, f.year_counts = 1_360_000, {1_360_000.0}, {1_460_000.0}
    assert "over a year" in why("It got 1.46M of the views this quarter.", "good", f) and "over a year" not in why("It got 1.46M views in 12 months.", "good", f)


def test_9_numbers_look_like_numbers():
    n = verify.neat
    assert n("It got 2453339 views and a 4.52 engagement rate, 0.901 of them Shorts.") == "It got 2,453,339 views and a 4.52% engagement rate, 90% of them Shorts."
    for t in ("Posted in 2024 with 1500 views, 12,345,678 in all.", "'Rice 100000 Ways' did well.", "See https://x.test/v/1234567"):
        assert n(t) == t
    df = pd.DataFrame({"length": [47, 61, None]})
    assert list(report.is_clip(df)) == [True, False, False]


def test_9_an_old_clip_is_no_long_form_example(data):
    top = data["lifetime"]["top"]
    i = top.index[top["format"] != "Short"][0]
    top.loc[i, "length"], top.loc[i, "title"] = 47, "Tiny old clip"
    assert "Tiny old clip" not in str(advise.build_lists(top, data["videos"], data["recent"], samples.START, samples.END))


def test_10_a_pitch_for_one_brand_sells_to_no_other(data):
    data["usp"] = {"strengths": [], "best_for_brands": ["Pressure cooker makers"], "content_that_works": []}
    general = words(channels.build(copy.deepcopy(data), samples.START, samples.END, "pitch", {}, {}))
    named = words(channels.build({**copy.deepcopy(data), "brandfit": {"name": "Demo Masala"}}, samples.START, samples.END, "pitch", {}, {"brand": "Demo Masala"}))
    assert "Pressure cooker makers" not in named and "Recommended brand categories" not in named
    assert "Pressure cooker makers" in general or "Recommended brand categories" in general


def test_11_praise_for_the_dish_is_one_topic_and_never_the_headline():
    p = lambda t, i="praise": {"points": [{"topic": t, "intent": i}]}  # noqa: E731
    labels = {str(n): x for n, x in enumerate([p("nankhatai results")] * 5 + [p("nankhatai")] * 4 + [p("recipes")] * 3 + [p("clear steps")] * 3 + [p("sugar", "question")] * 2)}
    names = C.plain_praise({}, labels, "Nankhatai Recipe | Demo Kitchen")
    assert {names.get(t, t) for t in ("nankhatai results", "nankhatai", "recipes")} == {"video"} and "clear steps" not in names and "sugar" not in names and "video" in C.VAGUE
    asked = {**labels, **{f"q{n}": p("nankhatai", "question") for n in range(3)}}
    assert C.plain_praise({}, asked, "Nankhatai Recipe").get("nankhatai") is None      # a topic people ask about keeps its name
