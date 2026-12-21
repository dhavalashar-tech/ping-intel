import json
import sqlite3

import pandas as pd

from sfm import ai, analysis, feed, tracker, youtube


def test_extract_video_id():
    assert youtube.extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10") == "dQw4w9WgXcQ"
    assert youtube.extract_video_id("https://youtu.be/dQw4w9WgXcQ?si=x") == "dQw4w9WgXcQ"
    assert youtube.extract_video_id("https://youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube.extract_video_id("dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube.extract_video_id("not a link") is None


def test_parse_duration():
    assert youtube.parse_duration("PT1H2M3S") == 3723
    assert youtube.parse_duration("PT12M") == 720
    assert youtube.fmt_duration(3723) == "1:02:03"


SAMPLE = {
    "contents": {"twoColumnWatchNextResults": {
        "results": {"compactVideoRenderer": {"videoId": "IGNOREDxxxx"}},
        "secondaryResults": {"secondaryResults": {"results": [
            {"compactVideoRenderer": {
                "videoId": "AAAAAAAAAAA", "title": {"simpleText": "Butter Chicken Restaurant Style"},
                "longBylineText": {"runs": [{"text": "Some Chef"}]},
                "viewCountText": {"simpleText": "2.1M views"}, "lengthText": {"simpleText": "12:04"}}},
            {"lockupViewModel": {
                "contentId": "BBBBBBBBBBB", "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                "contentImage": {"thumbnailViewModel": {"overlays": [{"thumbnailBadgeViewModel": {"text": "9:30"}}]}},
                "metadata": {"lockupMetadataViewModel": {
                    "title": {"content": "Paneer Butter Masala"},
                    "metadata": {"contentMetadataViewModel": {"metadataRows": [
                        {"metadataParts": [{"text": {"content": "India Food Network"}}]},
                        {"metadataParts": [{"text": {"content": "500K views"}}, {"text": {"content": "1 year ago"}}]}]}}}}}},
            {"lockupViewModel": {"contentId": "PLAYLIST123", "contentType": "LOCKUP_CONTENT_TYPE_PLAYLIST"}},
            {"compactVideoRenderer": {"videoId": "AAAAAAAAAAA", "title": {"simpleText": "dup"}}},
        ]}},
    }}
}


def test_extract_initial_data_and_suggestions():
    html = "<html><script>var ytInitialData = " + json.dumps(SAMPLE) + ";</script></html>"
    data = feed.extract_initial_data(html)
    s = feed.extract_suggestions(data)
    assert [v["video_id"] for v in s] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]
    assert s[0]["channel"] == "Some Chef" and s[0]["length_text"] == "12:04"
    assert s[1]["title"] == "Paneer Butter Masala"
    assert s[1]["channel"] == "India Food Network"
    assert s[1]["views_text"] == "500K views" and s[1]["length_text"] == "9:30"
    assert s[1]["position"] == 2


def test_observe_aggregates(monkeypatch):
    html = "var ytInitialData = " + json.dumps(SAMPLE) + ";"
    monkeypatch.setattr(feed, "fetch_watch_html", lambda vid, gl="IN": html)
    res = feed.observe("XXXXXXXXXXX", runs=2, pause=(0, 0))
    assert res["runs_ok"] == 2
    assert res["videos"][0]["seen"] == 2 and res["videos"][0]["seen_pct"] == 100
    presence = analysis.find_our_presence(res["videos"], "ZZZZZZZZZZZ", "India Food Network")
    assert not presence["exact"] and presence["same_channel"][0]["video_id"] == "BBBBBBBBBBB"


def _v(**kw):
    base = dict(id="x", title="", description="", tags=[], channel="", duration_s=600, views=1000,
                likes=50, age_days=30, language="en")
    base.update(kw)
    return base


def test_gaps_and_compare():
    ours = _v(title="Butter Chicken Recipe", description="easy butter chicken at home")
    target = _v(title="Restaurant Style Butter Chicken | Makhani Gravy",
                description="0:00 intro\n1:10 marinade\n4:00 makhani gravy\n9:00 smoky dhungar finish",
                tags=["butter chicken", "murgh makhani"])
    neigh = [_v(title="Murgh Makhani restaurant style"), _v(title="Restaurant style paneer makhani")]
    gaps = analysis.keyword_gaps(analysis.video_text(ours), analysis.video_text(target),
                                 [analysis.video_text(n) for n in neigh])
    terms = [g["term"] for g in gaps]
    assert "makhani" in terms and "restaurant" in terms
    assert "butter" not in terms  # already in ours
    rows = {r["Check"]: r for r in analysis.basic_compare(ours, target)}
    assert rows["Chapters in description"]["Target"] == "yes"
    assert rows["Chapters in description"]["Ours"] == "no"
    prof = analysis.neighbourhood_profile(neigh)
    assert prof["videos"] == 2 and prof["common_title_words"][0][0] in ("makhani", "restaurant", "style")


def test_prompt_and_guardrail():
    ours, target = _v(title="Butter Chicken", channel="IFN"), _v(title="Butter Chicken", channel="Ranveer Brar")
    p = ai.build_prompt(ours, target, "", "", [], {}, analysis.basic_compare(ours, target))
    assert "OUR VIDEO" in p and "TARGET VIDEO" in p
    assert ai._parse_json('Here:\n{"titles": []}\n') == {"titles": []}
    rec = {"titles": [{"title": "Butter chicken like Ranveer Brar", "why": "x"}]}
    assert ai.guardrail_check(rec, ["Ranveer Brar", "IFN"]) == ["Ranveer Brar"]


def test_tracker_flow(tmp_path):
    con = tracker.connect(str(tmp_path / "t.db"))
    eid = tracker.add_experiment(con, "OURVIDEO001", "Ours", "TARGETVID01", "Target Title", "2026-12-06", "new title")
    before = ("Traffic source,Views,Impressions,Impressions click-through rate (%)\n"
              "Total,100,2000,5\nYT_RELATED.OTHERVIDEO1,100,2000,5\n").encode()
    after = ("Traffic source,Views,Impressions,Impressions click-through rate (%)\n"
             "Total,260,4000,6.5\nYT_RELATED.OTHERVIDEO1,120,2000,6\nYT_RELATED.TARGETVID01,140,2000,7\n").encode()
    b = tracker.parse_studio_csv(before)
    assert list(b.source) == ["OTHERVIDEO1"]
    tracker.save_snapshot(con, eid, "before", b)
    tracker.save_snapshot(con, eid, "after", tracker.parse_studio_csv(after))
    r = tracker.compare(con, eid, "TARGETVID01", "Target Title")
    assert r["before_total_suggested_views"] == 100 and r["after_total_suggested_views"] == 260
    assert r["after_target_views"] == 140 and r["target_now_sending_views"] is True
    assert r["suggested_views_change_%"] == 160.0
    assert len(tracker.list_experiments(con)) == 1

