import json
from datetime import date

from sfm import analytics, search, tracker

SEARCH_PAGE = {"contents": {"twoColumnSearchResultsRenderer": {"primaryContents": {"sectionListRenderer": {"contents": [
    {"itemSectionRenderer": {"contents": [
        {"videoRenderer": {"videoId": "TOPVIDEO001", "title": {"runs": [{"text": "Butter Chicken | Chef X"}]},
                           "ownerText": {"runs": [{"text": "Chef X", "navigationEndpoint": {"browseEndpoint": {"browseId": "UCchefx0000000000000000"}}}]},
                           "viewCountText": {"simpleText": "10M views"}}},
        {"adSlotRenderer": {}},
        {"videoRenderer": {"videoId": "IFNVIDEO001", "title": {"runs": [{"text": "Butter Chicken Restaurant Style"}]},
                           "ownerText": {"runs": [{"text": "India Food Network", "navigationEndpoint": {"browseEndpoint": {"browseId": "UCifn00000000000000000000"[:24]}}}]},
                           "viewCountText": {"simpleText": "2M views"}}},
    ]}}]}}}}}


class Resp:
    def __init__(self, text="", js=None, status=200):
        self.text, self._js, self.status_code = text, js, status

    def json(self):
        return self._js

    def raise_for_status(self):
        pass


def test_search_page_and_ranks(monkeypatch):
    html = "var ytInitialData = " + json.dumps(SEARCH_PAGE) + ";"
    monkeypatch.setattr(search.requests, "get", lambda *a, **k: Resp(text=html))
    res = search.search_page_results("butter chicken")
    assert [r["video_id"] for r in res] == ["TOPVIDEO001", "IFNVIDEO001"]
    mine = search.our_ranks(res, channel_id="", channel_title="India Food Network")
    assert mine[0]["position"] == 2
    rows = search.check_keywords(["butter chicken"], "live", "", "India Food Network")
    assert rows[0]["our_best_position"] == 2 and rows[0]["top_result"].startswith("Butter Chicken | Chef X")


def test_autocomplete_and_ideas(monkeypatch):
    def fake_get(url, params=None, **k):
        q = params["q"]
        return Resp(js=[q, [f"{q} recipe", "butter chicken recipe", f"{q} masala"]])
    monkeypatch.setattr(search.requests, "get", fake_get)
    monkeypatch.setattr(search.time, "sleep", lambda s: None)
    ideas = search.keyword_ideas("butter chicken", deep=True)
    top = ideas[0]
    assert top["keyword"] == "butter chicken recipe" and top["hits"] == 27


def test_api_search_and_channel(monkeypatch):
    def fake_get(url, params=None, **k):
        if url.endswith("/search"):
            return Resp(js={"items": [{"id": {"videoId": "AAA"}, "snippet": {"title": "t", "channelTitle": "IFN", "channelId": "UC1"}}]})
        return Resp(js={"items": [{"id": "UC1", "snippet": {"title": "IFN"}}]})
    monkeypatch.setattr(search.requests, "get", fake_get)
    assert search.search_api_results("x", "key")[0]["channel_id"] == "UC1"
    assert search.resolve_channel("@ifn", "key") == {"id": "UC1", "title": "IFN"}


def test_analytics(monkeypatch):
    calls = {}
    monkeypatch.setattr(analytics.requests, "post", lambda *a, **k: Resp(js={"access_token": "tok", "expires_in": 3600}))

    def fake_get(url, params=None, headers=None, **k):
        calls.update(params)
        return Resp(js={"columnHeaders": [{"name": "insightTrafficSourceDetail"}, {"name": "views"}, {"name": "estimatedMinutesWatched"}],
                        "rows": [["butter chicken", 1200, 5000], ["murgh makhani", 300, 900]]})
    monkeypatch.setattr(analytics.requests, "get", fake_get)
    tok = analytics.access_token("id", "secret", "refresh")
    rows = analytics.traffic_detail(tok, "contentOwner==ABC", "VID", "YT_SEARCH", date(2026, 11, 1), date(2026, 11, 28))
    assert rows[0] == {"source": "butter chicken", "views": 1200, "watch_minutes": 5000}
    assert calls["onBehalfOfContentOwner"] == "ABC" and "YT_SEARCH" in calls["filters"]
    snap = tracker.snapshot_from_rows(rows)
    assert list(snap.columns) == ["source", "views", "impressions", "ctr"]


def test_rank_history(tmp_path):
    con = tracker.connect(str(tmp_path / "r.db"))
    tracker.save_rank_checks(con, [{"keyword": "k", "our_best_position": 4, "our_video_id": "v", "our_video": "t", "error": ""},
                                   {"keyword": "bad", "our_best_position": None, "our_video_id": "", "our_video": "", "error": "x"}],
                             "live", "IN")
    h = tracker.rank_history(con)
    assert len(h) == 1 and h.iloc[0].position == 4


def test_profiles_and_channel_separation(tmp_path):
    from sfm import profiles
    p = profiles.load({"channels": {"ifn": {"name": "India Food Network", "handle": "@ifn"},
                                    "ramdasi": {"handle": "@drramdasi", "analytics_ids": "contentOwner==X"}}})
    assert p["ifn"]["name"] == "India Food Network" and p["ramdasi"]["name"] == "ramdasi"
    assert profiles.load({}) == {}
    con = tracker.connect(str(tmp_path / "c.db"))
    tracker.add_experiment(con, "A", "a", "T", "t", "2026-12-01", "", channel="ifn")
    tracker.add_experiment(con, "B", "b", "T", "t", "2026-12-01", "", channel="ramdasi")
    assert list(tracker.list_experiments(con, "ifn").our_video_id) == ["A"]
    assert len(tracker.list_experiments(con)) == 2


def test_old_db_upgrade(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE experiments (id INTEGER PRIMARY KEY, our_video_id TEXT, our_title TEXT, target_video_id TEXT,"
                " target_title TEXT, change_date TEXT, change_summary TEXT, created_at TEXT)")
    old.commit(); old.close()
    con = tracker.connect(path)
    assert "channel" in [r[1] for r in con.execute("PRAGMA table_info(experiments)")]


def test_comments(monkeypatch):
    from sfm import comments
    pages = [
        {"items": [{"snippet": {"topLevelComment": {"snippet": {"textDisplay": "Which cream should I use? Amul or fresh?", "likeCount": 9}}}},
                   {"snippet": {"topLevelComment": {"snippet": {"textDisplay": "Kasuri methi makes it! &amp; smoky", "likeCount": 2}}}}],
         "nextPageToken": "p2"},
        {"items": [{"snippet": {"topLevelComment": {"snippet": {"textDisplay": "kasuri methi is key", "likeCount": 1}}}}]},
    ]
    monkeypatch.setattr(comments.requests, "get", lambda *a, **k: Resp(js=pages.pop(0)))
    got = comments.fetch("VID", "key", max_comments=10)
    assert len(got) == 3 and "&" in got[1]["text"]
    summ = comments.summarize(got)
    terms = {t["term"]: t["comments_using"] for t in summ["top_terms"]}
    assert terms["kasuri methi"] == 2
    assert summ["top_questions"][0].startswith("Which cream")
    monkeypatch.setattr(comments.requests, "get", lambda *a, **k: Resp(text='{"reason":"commentsDisabled"}', status=403))
    assert comments.fetch("VID", "key") == []


def test_gemini_and_prompt(monkeypatch):
    from sfm import ai
    sent = {}

    def fake_post(url, params=None, json=None, timeout=None):
        sent.update(url=url, body=json)
        return Resp(js={"candidates": [{"content": {"parts": [{"text": '{"titles": [{"title": "T", "why": "w"}]}'}]}}]})
    monkeypatch.setattr("requests.post", fake_post)
    rec = ai.recommend_gemini("prompt", "key", model="gemini-x")
    assert rec["titles"][0]["title"] == "T" and "gemini-x:generateContent" in sent["url"]
    assert sent["body"]["generationConfig"]["responseMimeType"] == "application/json"
    c = {"count": 2, "top_terms": [{"term": "kasuri methi", "comments_using": 2}], "top_questions": ["Which cream?"]}
    p = ai.build_prompt({"duration_s": 60}, {"duration_s": 60}, "", "", [], {}, [], niche="food", target_comments=c)
    assert "Viewer comments on the TARGET video" in p and "kasuri methi" in p and "niche: food" in p


def test_search_console(monkeypatch):
    from sfm import searchconsole
    sent = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, body=json)
        return Resp(js={"rows": [{"keys": ["butter chicken recipe"], "clicks": 40, "impressions": 2000, "ctr": 0.02, "position": 8.43}]})
    monkeypatch.setattr(searchconsole.requests, "post", fake_post)
    monkeypatch.setattr(searchconsole.requests, "get", lambda *a, **k: Resp(js={"siteEntry": [
        {"siteUrl": "sc-domain:ifn.com", "permissionLevel": "siteOwner"},
        {"siteUrl": "https://x.com/", "permissionLevel": "siteUnverifiedUser"}]}))
    assert searchconsole.list_sites("tok") == ["sc-domain:ifn.com"]
    rows = searchconsole.top_queries("tok", "sc-domain:ifn.com", date(2026, 11, 1), date(2026, 11, 28), contains="butter")
    assert rows[0] == {"query": "butter chicken recipe", "clicks": 40, "impressions": 2000, "ctr_%": 2.0, "avg_position": 8.4}
    assert "sc-domain%3Aifn.com" in sent["url"] and sent["body"]["dimensionFilterGroups"][0]["filters"][0]["expression"] == "butter"


def test_trends(monkeypatch):
    import pandas as pd
    from sfm import trends

    class Fake:
        def build_payload(self, kw, timeframe, geo, gprop):
            self.kw, self.gprop = kw, gprop
        def interest_over_time(self):
            return pd.DataFrame({"butter chicken": [80, 100], "murgh makhani": [10, 20], "isPartial": [False, True]})
        def interest_by_region(self, resolution, inc_low_vol):
            return pd.DataFrame({"butter chicken": [100, 0], "murgh makhani": [30, 0]}, index=["Maharashtra", "Nowhere"])
        def related_queries(self):
            return {self.kw[0]: {"top": pd.DataFrame({"query": ["x"], "value": [100]}), "rising": None}}
    fake = Fake()
    monkeypatch.setattr(trends, "_client", lambda: fake)
    r = trends.compare(["butter chicken", " murgh makhani ", ""], youtube=True)
    assert fake.gprop == "youtube" and "isPartial" not in r["over_time"]
    assert r["averages"] == {"butter chicken": 90.0, "murgh makhani": 15.0}
    assert list(r["by_region"].index) == ["Maharashtra"]
    assert trends.related_queries("butter chicken")["top"].iloc[0]["query"] == "x"


def test_parse_json_repairs_model_slips():
    from sfm import ai
    messy = '''```json
{
 "titles": [{"title": "Dal Gosht", "why": "w"}],   // exactly 3
 "tags": ["dal gosht", "mutton dal",],
 "link": "https://example.com/x"
}
```'''
    got = ai._parse_json(messy)
    assert got["tags"] == ["dal gosht", "mutton dal"] and got["link"] == "https://example.com/x"


def test_gemini_retries_then_succeeds(monkeypatch):
    from sfm import ai
    replies = ['{"titles": [ broken', '{"titles": [{"title": "T", "why": "w"}]}']

    def fake_post(url, params=None, json=None, timeout=None):
        assert "responseSchema" in json["generationConfig"]
        return Resp(js={"candidates": [{"content": {"parts": [
            {"text": "thinking…", "thought": True}, {"text": replies.pop(0)}]}}]})
    monkeypatch.setattr("requests.post", fake_post)
    assert ai.recommend_gemini("p", "k")["titles"][0]["title"] == "T"


def test_gemini_schema_fallback(monkeypatch):
    from sfm import ai
    calls = []

    def fake_post(url, params=None, json=None, timeout=None):
        calls.append("responseSchema" in json["generationConfig"])
        if calls[-1]:
            return Resp(text="Invalid JSON schema field", status=400)
        return Resp(js={"candidates": [{"content": {"parts": [{"text": '{"titles": []}'}]}}]})
    monkeypatch.setattr("requests.post", fake_post)
    assert ai.recommend_gemini("p", "k") == {"titles": []} and calls == [True, False]


def test_gemini_backoff_on_overload(monkeypatch):
    import time as _t
    from sfm import ai
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    replies = [Resp(text="high demand", status=503), Resp(text="high demand", status=503),
               Resp(js={"candidates": [{"content": {"parts": [{"text": '{"titles": []}'}]}}]})]
    monkeypatch.setattr("requests.post", lambda *a, **k: replies.pop(0))
    assert ai.recommend_gemini("p", "k") == {"titles": []}


def test_gemini_overload_message(monkeypatch):
    import time as _t
    import pytest
    from sfm import ai
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    monkeypatch.setattr("requests.post", lambda *a, **k: Resp(text="high demand", status=503))
    with pytest.raises(RuntimeError, match="overloaded"):
        ai.recommend_gemini("p", "k", model="m")

