"""Runs the whole suite without the internet: fake Google, YouTube and AI answers.   python -m pytest web/tests"""
import base64
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

os.environ.update(PING_INTEL_NO_ENV_FILE="1", DATA_DIR=tempfile.mkdtemp(), BASE_URL="https://mcn.pingnetwork.in/intel", ADMIN_EMAILS="boss@pingnetwork.in",
                  GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="sec", YOUTUBE_API_KEY="yk", ANTHROPIC_API_KEY="ak", GEMINI_API_KEY="", DEV_LOGIN="1")
from cryptography.fernet import Fernet  # noqa: E402

os.environ["TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from web import make_samples as samples  # noqa: E402
from web.server import auth, main, pay, settings as S, store  # noqa: E402
from web.server.engines import audience, channels, matcher, reupload  # noqa: E402
from tools.engine import manager  # noqa: E402

H = {"x-ping-intel": "1"}


def approve(prompt, **no):
    """A second reader for the report check: a verdict for every line. It catches what verify hides to test it, and refuses lines holding a word in `no`."""
    from tools.pitch import verify
    out = []
    for x in prompt.rsplit("LINES:\n", 1)[1].strip().splitlines():
        m = re.match(r"(\d+)\. (.*)", x)
        if m:
            why = "nothing in the data says so" if m[2] in verify.PLANTS else next((w for k, w in no.items() if k in m[2]), "")
            out.append({"id": int(m[1]), "ok": False, "kind": "cause", "why": why} if why else {"id": int(m[1]), "ok": True})
    return {"lines": out}


def writes(answer):
    """Claude for a whole report: the checker's part, corrections, or `answer`."""
    return lambda p, *a, **k: json.dumps(approve(p) if "last checker" in p else {"fixes": []} if "failed a check" in p else answer)


@pytest.fixture()
def counts(monkeypatch):
    """The AIs that sort comments and check the sorting."""
    from tools.engine import ai
    rows = lambda p, at: [json.loads(x) for x in p.split(at, 1)[1].splitlines() if x.startswith('{"id"')]  # noqa: E731
    monkeypatch.setattr(ai, "claude", lambda p, *a, **k: {"comments": [{"id": r["id"], "mood": "positive", "themes": []} for r in rows(p, "per line):")]})
    monkeypatch.setattr(ai, "second", lambda p, *a: ({"verdicts": [{"id": r["id"], "ok": r["mood"] == "positive" and "point 1" not in r, **({} if r["mood"] == "positive" and "point 1" not in r else {"wrong": ["mood"]})} for r in rows(p, "missing")]}, "Gemini"))
CID = "UC" + "a" * 22
U = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
U2 = "https://youtu.be/aaaaaaaaaaa"


@pytest.fixture()
def server():
    with TestClient(main.app, base_url="https://mcn.pingnetwork.in") as c:
        with store.db() as d:
            for t in ("usage", "jobs", "sessions", "settings", "members", "cases", "payments"):
                d.execute(f"DELETE FROM {t}")
        yield c


def signed_in(c, email="a@pingnetwork.in", hd="pingnetwork.in"):
    store.save_user(email, "Test", "", hd)
    c.cookies.clear()
    c.cookies.set(auth.COOKIE, store.new_session(email), domain="mcn.pingnetwork.in", path="/")
    return c


def finish(c, r):
    assert r.status_code == 200, r.text
    for _ in range(400):
        j = c.get(f"/intel/api/jobs/{r.json()['job']}").json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(.05)
    raise AssertionError("job never finished")


def idt(**k):
    c = {"iss": "https://accounts.google.com", "aud": "cid", "exp": time.time() + 99, "email_verified": True, "email": "a@pingnetwork.in", "hd": "pingnetwork.in", **k}
    return "x." + base64.urlsafe_b64encode(json.dumps(c).encode()).decode().rstrip("=") + ".y"


# ---------- access ----------
def test_nothing_private_without_signin(server):
    assert server.get("/intel/").status_code == 200 and server.get("/").status_code == 200      # proxy may or may not strip /intel
    assert server.get("/intel/samples/pitch.json").status_code == 200
    for p in ("jobs", "channels", "admin", "matcher/experiments", "matcher/ideas?seed=x", "jobs/abc", "jobs/abc/pdf"):
        assert server.get("/intel/api/" + p).status_code == 401, p
    for p in ("audience/video", "reupload/scan", "matcher/analyse", "report", "channels/invite", "admin/test-keys"):
        assert server.post("/intel/api/" + p, json={}, headers=H).status_code in (401, 422), p
    assert server.post("/intel/api/audience/video", json={"url": U}, headers=H).status_code == 401
    assert server.post("/intel/api/dev-login", headers=H).status_code == 404                    # never on a real address


def test_other_sites_cannot_post(server):
    assert signed_in(server).post("/intel/api/audience/video", json={"url": U}).status_code == 403


def test_roles(server):
    assert auth.role_of("boss@pingnetwork.in", "pingnetwork.in") == "admin"
    assert auth.role_of("a@pingnetwork.in", "pingnetwork.in") == "team"
    assert auth.role_of("boss@pingnetwork.in", "") is None          # not the real Workspace account
    assert auth.role_of("x@gmail.com", "") is None
    store.set_setting("access", {"mode": "team", "invited": ["x@gmail.com"]})
    assert auth.role_of("x@gmail.com", "") == "creator"
    store.set_setting("access", {"mode": "open", "invited": []})
    assert auth.role_of("y@gmail.com", "") == "creator"


def login(c, monkeypatch, **claims):
    c.cookies.clear()
    r = c.get("/intel/oauth/login", follow_redirects=False)
    assert r.headers["location"].startswith("https://accounts.google.com/") and "youtube" not in r.headers["location"]
    state = r.headers["location"].split("state=")[1].split("&")[0]
    monkeypatch.setattr(auth.go, "exchange_code", lambda *a: {"id_token": idt(**claims)})
    return state, c.get(f"/intel/oauth/callback?state={state}&code=x", follow_redirects=False)


def test_google_signin(server, monkeypatch):
    state, r = login(server, monkeypatch)
    assert r.headers["location"] == "/intel/#home"
    assert "Secure" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"] and "Path=/intel" in r.headers["set-cookie"]
    assert server.get("/intel/api/me").json()["user"]["role"] == "team"
    assert server.get(f"/intel/oauth/callback?state={state}&code=x", follow_redirects=False).headers["location"].endswith("#signin-expired")
    assert login(server, monkeypatch, email="z@gmail.com", hd="")[1].headers["location"].endswith("#no-access")
    assert login(server, monkeypatch, aud="someone-else")[1].headers["location"].endswith("#signin-failed")
    state = store.new_state("another browser", "login", {})
    assert server.get(f"/intel/oauth/callback?state={state}&code=x", follow_redirects=False).headers["location"].endswith("#signin-expired")


# ---------- limits ----------
def fake_run(monkeypatch, fail=False):
    def fn(say):
        if fail:
            raise ValueError("No good")
        return {"title": "T"}, None, ""
    monkeypatch.setattr(audience, "video", lambda *a: fn)


def test_limit_counts_and_failed_runs_are_free(server, monkeypatch):
    monkeypatch.setattr(manager, "inspect", lambda *a: [])          # made-up results: the Engine has its own tests
    c = signed_in(server)
    store.set_setting("limits", {"team": {"audience": 2}})
    fake_run(monkeypatch, fail=True)
    for _ in range(3):
        j = finish(c, c.post("/intel/api/audience/video", json={"url": U}, headers=H))
        assert j["status"] == "failed" and j["error"] == "No good"
    fake_run(monkeypatch)
    for _ in range(2):
        finish(c, c.post("/intel/api/audience/video", json={"url": U}, headers=H))
    r = c.post("/intel/api/audience/video", json={"url": U}, headers=H)
    assert r.status_code == 429 and "reset on the 1st" in r.json()["detail"]
    jid = c.get("/intel/api/jobs").json()["jobs"][0]["id"]
    assert c.delete(f"/intel/api/jobs/{jid}", headers=H).status_code == 200
    assert c.get("/intel/api/me").json()["usage"]["audience"] == {"used": 2, "limit": 2}        # deleting doesn't give a run back
    signed_in(c, "boss@pingnetwork.in")
    assert c.get("/intel/api/me").json()["usage"]["audience"]["limit"] is None


def test_reports_are_private(server, monkeypatch):
    fake_run(monkeypatch)
    c = signed_in(server)
    j = finish(c, c.post("/intel/api/audience/video", json={"url": U}, headers=H))
    signed_in(c, "b@pingnetwork.in")
    assert c.get(f"/intel/api/jobs/{j['id']}").status_code == 404
    assert c.delete(f"/intel/api/jobs/{j['id']}", headers=H).status_code == 404


def test_restart_gives_the_run_back(server):
    jid = store.start_job("a@pingnetwork.in", "pitch", "x", 5)
    store.init()
    assert store.get_job(jid)["status"] == "failed" and store.used("a@pingnetwork.in")["pitch"] == 0


# ---------- the tools ----------
def test_audience_video(server, monkeypatch):
    d = json.loads((S.REPO / "tools/audience/sample/comments.json").read_text())
    cs = [audience.youtube.Comment(**x) for x in d["comments"]]
    rep = audience.analyze.FeedbackReport.model_validate_json((S.REPO / "tools/audience/sample/analysis.json").read_text())
    monkeypatch.setattr(audience.youtube, "fetch_video_info", lambda *a: d["video"])
    monkeypatch.setattr(audience.youtube, "fetch_comments", lambda *a, **k: cs)
    monkeypatch.setattr(audience.analyze, "analyze_comments", lambda *a, **k: (rep, {f"c{i}": x for i, x in enumerate(cs, 1)}, {"model": "m", "input_tokens": 1, "output_tokens": 1}))
    monkeypatch.setattr(channels.voice, "call_claude", writes({}))
    monkeypatch.setenv("AUDIENCE_NOTES", "estimate")                             # the earlier way still works
    c = signed_in(server)
    assert c.post("/intel/api/audience/video", json={"url": "https://example.com"}, headers=H).status_code == 400
    j = finish(c, c.post("/intel/api/audience/video", json={"url": U}, headers=H))
    assert j["status"] == "done" and j["has_pdf"] and j["title"] == d["video"]["title"]
    assert c.get(f"/intel/api/jobs/{j['id']}/pdf").content[:4] == b"%PDF"


def test_reupload_to_case(server, monkeypatch):
    demo = json.loads((S.REPO / "tools/reupload/sample/demo_scan.json").read_text())
    monkeypatch.setattr(reupload.pipeline, "scan", lambda *a, **k: (k["progress"](2, "Searching"), reupload.pipeline.ScanResult.from_dict(demo))[1])
    c = signed_in(server)
    j = finish(c, c.post("/intel/api/reupload/scan", json={"url": U, "first_date": "2026-10-10"}, headers=H))
    assert j["status"] == "done", j["error"]
    contact, mid = {"name": "Asha", "email": "a@b.co", "owns_rights": True}, demo["matches"][0]["video"]["id"]
    assert c.post(f"/intel/api/jobs/{j['id']}/case", json=contact, headers=H).status_code == 400          # nothing confirmed yet
    assert c.put(f"/intel/api/jobs/{j['id']}/review", json={"decisions": {mid: "yes"}, "opened": [mid]}, headers=H).status_code == 200
    assert c.post(f"/intel/api/jobs/{j['id']}/case", json={**contact, "owns_rights": False}, headers=H).status_code == 422
    r = c.post(f"/intel/api/jobs/{j['id']}/case", json=contact, headers=H).json()
    assert r["emailed"] is False and mid in r["summary"]
    assert "Copy" in c.get(f"/intel/api/jobs/{j['id']}/csv").text
    assert c.get("/intel/api/admin").status_code == 403
    signed_in(c, "boss@pingnetwork.in")
    assert c.get("/intel/api/admin").json()["cases"][0]["id"] == r["id"]
    assert mid in c.get(f"/intel/api/admin/cases/{r['id']}.csv").text


def test_matcher_and_experiment(server, monkeypatch):
    v = lambda i, ch: samples.vid(i, "Butter chicken " + ch, ch, 1000, 5, 10, "desc", ["a"])  # noqa: E731
    monkeypatch.setattr(matcher.youtube, "get_videos", lambda ids, key: {i: v(i, "Ours" if i == "dQw4w9WgXcQ" else "Tandoor") for i in ids})
    monkeypatch.setattr(matcher.youtube, "get_transcript", lambda i: "words here")
    monkeypatch.setattr(matcher.comments, "fetch", lambda *a: [{"text": "how do you get it smoky?", "likes": 3}])
    monkeypatch.setattr(matcher.feed, "observe", lambda *a, **k: {"runs_ok": 1, "errors": [], "videos": [{"video_id": "bbbbbbbbbbb", "title": "n", "channel": "N", "best_position": 1, "seen": 1}]})
    monkeypatch.setattr(matcher.ai, "recommend", lambda *a, **k: {"titles": [{"title": "Like Tandoor", "why": "x"}], "priority": ["a"]})
    monkeypatch.setattr(channels.voice, "call_claude", writes({}))
    c = signed_in(server)
    assert c.post("/intel/api/matcher/analyse", json={"ours": U, "target": U}, headers=H).status_code == 400
    j = finish(c, c.post("/intel/api/matcher/analyse", json={"ours": U, "target": U2}, headers=H))
    assert j["status"] == "done", j["error"]
    rec = j["result"]["recs"]["Claude"]
    assert rec["rec"]["titles"] == [] and rec["flagged"] == [] and "taken out" in j["result"]["checked"]      # it used another creator's name
    assert c.post("/intel/api/matcher/experiments", json={"job": j["id"], "change_date": "2026-12-01", "summary": "New title"}, headers=H).status_code == 200
    e = c.get("/intel/api/matcher/experiments").json()["experiments"][0]
    for label, n in (("before", 10), ("after", 40)):
        r = c.post(f"/intel/api/matcher/experiments/{e['id']}/csv", data={"label": label}, files={"file": ("x.csv", f"Traffic source,Views\nYT_RELATED.aaaaaaaaaaa,{n}\n".encode())}, headers=H)
        assert r.json() == {"rows": 1}, r.text
    assert c.get("/intel/api/matcher/experiments").json()["experiments"][0]["result"]["suggested_views_change_%"] == 300.0
    signed_in(c, "x@gmail.com", "")
    store.set_setting("access", {"mode": "open"})
    assert c.get("/intel/api/matcher/experiments").json()["experiments"] == []                 # creators don't see the team's


def test_ranks(server, monkeypatch):
    monkeypatch.setattr(matcher.search, "resolve_channel", lambda *a: {"id": CID, "title": "IFN"})
    monkeypatch.setattr(matcher.search, "search_page_results", lambda kw, gl, **k: [{"position": 1, "title": "t", "channel": "IFN", "channel_id": CID, "video_id": "v"}])
    j = finish(signed_in(server), server.post("/intel/api/matcher/ranks", json={"channel": "@ifn", "keywords": ["dal"]}, headers=H))
    assert j["status"] == "done" and j["result"]["rows"][0]["our_best_position"] == 1
    assert j["result"]["rows"][0]["top"] == {"video_id": "v", "title": "t", "channel": "IFN", "channel_id": CID, "views_text": ""}


AI = {"summary": "s", "sentiment": {"positive": 60, "neutral": 30, "negative": 10}, "themes": [], "questions": [], "content_requests": [], "complaints": [], "brand_signals": [],
      "brand_categories": [], "unanswered_highlights": [], "usp": "Line", "verdict": "Partial fit", "headline": "Maybe", "working": ["w"], "fixing": ["f"], "next_actions": [{"text": "n"}],
      "Shorts": {"analysis": "a", "actions": ["b"]}, "Long-form": {"analysis": "a", "actions": ["b"]}, "overall_actions": ["c"], "videos": [], "takeaways": ["t"], "brand_takeaways": ["t"]}


def connect(monkeypatch, c, cid=CID, got=CID, scopes=None):
    """The real invite flow: team member makes a link, owner approves on (fake) Google."""
    r = c.post("/intel/api/channels/invite", json={"channel_id": cid, "owner_email": "owner@x.com"}, headers=H)
    token = r.json()["link"].rsplit("/", 1)[1]
    assert r.json()["link"].startswith("https://mcn.pingnetwork.in/intel/connect/")
    c.cookies.clear()                                                                          # the owner has no Ping login
    assert c.get(f"/intel/connect/{token}").status_code == 200 and c.get(f"/intel/api/invite/{token}").json()["channel_id"] == cid
    url = c.post(f"/intel/api/invite/{token}", headers=H).json()["url"]
    monkeypatch.setattr(auth.go, "exchange_code", lambda *a: {"scope": " ".join(scopes or auth.go.scopes_for(False)), "refresh_token": "rt", "access_token": "at", "id_token": idt(email="owner@x.com")})
    monkeypatch.setattr(channels.yd, "my_channels", lambda cr: [{"id": got, "snippet": {"title": "Demo", "thumbnails": {}}, "statistics": {"subscriberCount": "10"}}])
    revoked = []
    monkeypatch.setattr(auth.go, "revoke", revoked.append)
    return token, c.get(f"/intel/oauth/callback?state={url.split('state=')[1].split('&')[0]}&code=x", follow_redirects=False), revoked


def test_wrong_channel_is_refused_and_revoked(server, monkeypatch):
    other = "UC" + "z" * 22
    _, r, revoked = connect(monkeypatch, signed_in(server), cid=other, got=CID)
    assert r.status_code == 400 and revoked == ["rt"] and channels.db.get_channel(other)["status"] == "pending"
    _, r, revoked = connect(monkeypatch, signed_in(server), cid=other, got=other, scopes=["openid"])
    assert r.status_code == 400 and revoked == ["rt"]


def test_connect_then_pitch_and_diagnosis(server, monkeypatch, counts):
    token, r, _ = connect(monkeypatch, signed_in(server))
    assert r.headers["location"].endswith("#connected"), r.text
    assert server.get(f"/intel/api/invite/{token}").status_code == 404                         # single use
    row = channels.db.get_channel(CID)
    assert row["status"] == "connected" and row["refresh_token_enc"] != "rt" and channels.db.decrypt(row["refresh_token_enc"]) == "rt"
    d = samples.channel_data()

    def rep(cr, s, e, metrics, dimensions=None, filters=None, **k):
        if filters and filters.startswith("video=="):
            return d["traffic"].copy()
        if dimensions == "day,insightTrafficSourceType" and "estimated" in metrics:
            return d["traffic_daily"].assign(estimatedMinutesWatched=1)
        if s < "2026-11-01" and dimensions in (None, "insightTrafficSourceType"):      # the period before
            assert (s, e) == ("2026-10-04", "2026-10-31")
            return d["prev_totals"] if dimensions is None else d["traffic"][["insightTrafficSourceType", "views"]].copy()
        if metrics == "views,engagedViews":
            return d["engaged"]
        key = {None: "totals", "subscribedStatus": "subs_split", "day": "daily", "video": "videos", "creatorContentType": "formats", "insightTrafficSourceType": "traffic",
               "country": "geo", "ageGroup,gender": "demo", "city,country": "cities", "month": "yearly", "day,insightTrafficSourceType": "traffic_daily"}[dimensions]
        return d[key].drop(columns=[x for x in ("title", "format", "length", "watch_hours") if key in ("videos", "yearly") and x in d[key]]).copy()
    monkeypatch.setattr(channels.yd, "run_report", rep)
    monkeypatch.setattr(channels.yd, "video_details", lambda cr, ids: {v: {"title": "Video " + v, "seconds": 30 if i % 2 else 600, "live": False, "published": "2026-11-10"} for i, v in enumerate(ids)})
    monkeypatch.setattr(channels.usp, "lifetime_data", lambda *a: d["lifetime"])
    monkeypatch.setattr(channels.recent, "performance", lambda *a: d["recent"])
    monkeypatch.setattr(channels.reach, "fetch", lambda *a: (pd.DataFrame([{"video": "v", "title": "t", "impressions": 1000, "ctr": 5.0}]), "ok"))
    cm = [{"video": "smplrec0000", "video_title": "t", "text": "nice", "likes": 2, "owner_replied": False, "author": "x"}]
    monkeypatch.setattr(channels.voice, "fetch_comments", lambda *a, **k: (cm, {}))
    monkeypatch.setattr(channels.voice, "call_claude", writes(AI))
    ran, real = [], channels.verify.check
    monkeypatch.setattr(channels.verify, "check", lambda *a, **k: ran.append(1) or real(*a, **k))
    c = signed_in(server)
    body = {"channel_id": CID, "mode": "pitch", "start": "2026-11-01", "end": "2026-11-28"}
    j = finish(c, c.post("/intel/api/report", json=body, headers=H))
    assert j["status"] == "done", j["error"]
    assert j["result"]["notes"] == [] and not j["result"]["brandfit"] and j["result"]["tiles"]            # a brand needs a fit check first: test_fit.py
    assert c.get(f"/intel/api/jobs/{j['id']}/pdf").content[:4] == b"%PDF"
    j = finish(c, c.post("/intel/api/report", json={**body, "mode": "diagnosis"}, headers=H))
    assert j["status"] == "done" and j["result"]["takeaways"]["working"] == ["w"] and j["result"]["notes"] == [], (j["error"], j["result"])

    # AI down: numbers still come out, and the report says what is missing
    monkeypatch.setattr(channels.voice, "call_claude", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("busy")))
    j = finish(c, c.post("/intel/api/report", json={**body, "mode": "diagnosis"}, headers=H))
    assert j["status"] == "done" and any("written summary" in n for n in j["result"]["notes"])

    # owner removes access
    from google.auth.exceptions import RefreshError
    monkeypatch.setattr(channels.yd, "my_channels", lambda cr: (_ for _ in ()).throw(RefreshError("gone")))
    j = finish(c, c.post("/intel/api/report", json=body, headers=H))
    assert j["status"] == "failed" and "removed" in j["error"] and channels.db.get_channel(CID)["status"] == "revoked"

    # a creator can't see or use the team's channel
    store.set_setting("access", {"mode": "open"})
    signed_in(c, "x@gmail.com", "")
    assert c.get("/intel/api/channels").json()["channels"] == []
    assert c.post("/intel/api/report", json=body, headers=H).status_code == 404
    assert c.post("/intel/api/channels/invite", json={"channel_id": CID, "owner_email": "o@x.com"}, headers=H).status_code == 403
    assert c.delete(f"/intel/api/channels/{CID}", headers=H).status_code == 404
    assert len(ran) >= 2, "the check before release did not run"


def test_admin_saves(server):
    c = signed_in(server, "boss@pingnetwork.in")
    lim = {r: {t: 7 for t in S.QUOTAS} for r in ("team", "creator")}
    assert c.put("/intel/api/admin", json={"limits": lim, "mode": "team", "invited": ["New@X.com ", ""]}, headers=H).status_code == 200
    d = c.get("/intel/api/admin").json()
    assert d["limits"] == lim and d["access"]["invited"] == ["new@x.com"]
    blob = json.dumps(d)
    assert "yk" not in blob.split('"keys"')[0] and not any(v in blob for v in (os.environ["TOKEN_ENCRYPTION_KEY"],))


def test_admin_sees_the_creator_side(server, monkeypatch):
    v = {**H, "x-view-as": "creator"}
    c = signed_in(server, "boss@pingnetwork.in")
    _, r, _ = connect(monkeypatch, c)                       # a channel the team connected
    signed_in(c, "boss@pingnetwork.in")
    assert c.get("/intel/api/channels").json()["channels"]
    d = c.get("/intel/api/me", headers=v).json()
    assert d["user"]["role"] == "creator" and d["user"]["viewing"] and d["usage"]["pitch"]["limit"] == 1
    assert c.get("/intel/api/channels", headers=v).json()["channels"] == []
    assert c.get("/intel/api/admin", headers=v).status_code == 403
    assert c.post("/intel/api/channels/invite", json={"channel_id": CID, "owner_email": "o@x.com"}, headers=v).status_code == 403
    assert c.get("/intel/api/me").json()["user"]["role"] == "admin"
    signed_in(c)                                            # the header gives nobody else anything
    assert c.get("/intel/api/me", headers={"x-view-as": "admin"}).json()["user"]["role"] == "team"
    assert c.get("/intel/api/me", headers=v).json()["user"]["role"] == "team"


def test_creator_connects_own_channel(server, monkeypatch):
    store.set_setting("access", {"mode": "team", "invited": ["x@gmail.com"]})
    c = signed_in(server, "x@gmail.com", "")
    mine = "UC" + "m" * 22
    url = c.post("/intel/api/channels/connect", headers=H).json()["url"]
    monkeypatch.setattr(auth.go, "exchange_code", lambda *a: {"scope": " ".join(auth.go.scopes_for(False)), "refresh_token": "rt", "id_token": idt(email="x@gmail.com")})
    monkeypatch.setattr(channels.yd, "my_channels", lambda cr: [{"id": mine, "snippet": {"title": "Mine", "thumbnails": {}}}])
    r = c.get(f"/intel/oauth/callback?state={url.split('state=')[1].split('&')[0]}&code=x", follow_redirects=False)
    assert r.status_code == 303 and [x["channel_id"] for x in c.get("/intel/api/channels").json()["channels"]] == [mine]


def test_long_ai_answers_are_not_lost(monkeypatch):
    """The first real run lost three sections because small limits cut Claude's answer off."""
    calls = []

    class R:
        status_code = 200

        def __init__(self, stop):
            self.stop = stop

        def json(self):
            return {"stop_reason": self.stop, "content": [{"type": "thinking", "thinking": "x"}, {"type": "text", "text": "{}"}]}
    stops = iter(["max_tokens", "end_turn"])
    monkeypatch.setattr(channels.voice.requests, "post", lambda *a, json, **k: (calls.append(json["max_tokens"]), R(next(stops)))[1])
    assert channels.voice.call_claude("p", "k", max_tokens=1800) == "{}" and calls == [8000, 16000]
    monkeypatch.setattr(channels.voice.requests, "post", lambda *a, **k: R("max_tokens"))
    with pytest.raises(RuntimeError) as e:
        channels.voice.call_claude("p", "k")
    assert "cut off" in channels.why(e.value)
    assert "credits" in channels.why(RuntimeError("Claude API error 400: Your credit balance is too low"))


def test_page_and_pdf_agree_and_ads_are_measured():
    import datetime as dt
    from tools.pitch import report
    d = samples.channel_data()
    d["demo_in"] = pd.DataFrame([{"ageGroup": "age25-34", "gender": "female", "viewerPercentage": 90.0}, {"ageGroup": "age25-34", "gender": "male", "viewerPercentage": 10.0}])
    tiles = dict(channels.screen(d, samples.START, samples.END, "diagnosis", {}, {}, [])["tiles"])
    assert tiles["Women viewers"] == "63%"                 # all viewers, as printed in the Diagnosis PDF
    paid = {"2026-12-01": .7, "2026-12-02": .1, "2026-12-03": .8, "2026-12-04": .2}
    up = {"2026-12-03": ["Dal"], "2026-12-04": ["Rice"]}
    assert report._cause(dt.date(2026, 12, 3), up, True, paid) == "ads (80% of views)"
    assert report._cause(dt.date(2026, 12, 4), up, True, paid) == "Upload: Rice"
    assert "few ad views" in report._cause(dt.date(2026, 12, 2), {}, True, paid, dip=True)
    assert report._cause(dt.date(2026, 12, 2), {}, True, None, dip=True) == "likely an ad pause"


def pdf_text(raw):
    import subprocess
    return " ".join(subprocess.run(["pdftotext", "-", "-"], input=raw, capture_output=True, check=True).stdout.decode().split())


def test_fixed_lines_fit_the_channel():
    d = samples.channel_data()                              # no ads
    t = pdf_text(channels.build(d, samples.START, samples.END, "diagnosis", {}, {}))
    assert "ad targeting" not in t and "did not choose" not in t
    d["demo"] = pd.DataFrame([{"ageGroup": "age18-24", "gender": "male", "viewerPercentage": 80.0}, {"ageGroup": "age25-34", "gender": "female", "viewerPercentage": 20.0}])
    d["traffic"] = pd.DataFrame([{"insightTrafficSourceType": "ADVERTISING", "views": 800, "estimatedMinutesWatched": 100}, {"insightTrafficSourceType": "YT_SEARCH", "views": 200, "estimatedMinutesWatched": 300}])
    t = pdf_text(channels.build(d, samples.START, samples.END, "diagnosis", {}, {}))
    assert "Ads bring 80% of views but 25% of watch time" in t and "The core audience is men (80%" in t
    for word in ("home cooks", "Marathi", "dish name", "winter and festival"):
        assert word not in t


def test_rank_checks_have_their_own_limit(server, monkeypatch):
    monkeypatch.setattr(manager, "inspect", lambda *a: [])          # made-up results: the Engine has its own tests
    monkeypatch.setattr(matcher, "ranks", lambda *a: lambda say: ({"kind": "ranks", "title": "R"}, None, ""))
    monkeypatch.setattr(matcher, "analyse", lambda *a: lambda say: ({"kind": "analysis", "title": "A"}, None, ""))
    store.set_setting("access", {"mode": "open"})
    store.set_setting("limits", {"creator": {"ranks": 2, "matcher": 1}})
    c = signed_in(server, "x@gmail.com", "")
    rank = lambda: c.post("/intel/api/matcher/ranks", json={"channel": "@ifn", "keywords": ["dal"]}, headers=H)  # noqa: E731
    compare = lambda: c.post("/intel/api/matcher/analyse", json={"ours": U, "target": U2}, headers=H)  # noqa: E731
    for _ in range(2):
        finish(c, rank())
    r = rank()
    assert r.status_code == 429 and "Search rank checks for this month" in r.json()["detail"]
    finish(c, compare())                                    # still allowed: rank checks didn't use it up
    assert compare().status_code == 429
    use = c.get("/intel/api/me").json()["usage"]
    assert use["ranks"] == {"used": 2, "limit": 2} and use["matcher"] == {"used": 1, "limit": 1}
    assert len(c.get("/intel/api/jobs?tool=matcher").json()["jobs"]) == 3


def test_changes_against_the_period_before():
    from tools.pitch import report
    T = lambda ad, org: pd.DataFrame([{"insightTrafficSourceType": "ADVERTISING", "views": ad}, {"insightTrafficSourceType": "YT_SEARCH", "views": org}])  # noqa: E731
    R = lambda v, m, k: pd.DataFrame([{"views": v, "estimatedMinutesWatched": m, "likes": k, "comments": 0, "shares": 0}])  # noqa: E731
    d = {"totals": R(1000, 600, 10), "prev_totals": R(500, 600, 10), "traffic": T(700, 300), "prev_traffic": T(100, 400)}
    assert report.changes(d) == {"views": 100, "watch": 0, "engagement": -1.0, "organic": -25}      # ads hid a real drop
    assert report.organic_views(d) == 300 and report.organic_views({"traffic": T(1, 99)}) is None
    assert report.changes({"totals": R(1, 1, 1)}) == {} and "views" not in report.changes({**d, "prev_totals": R(0, 0, 0)})


def test_find_channel(monkeypatch):
    from sfm import search
    seen = []
    monkeypatch.setattr(search, "resolve_channel", lambda q, k: seen.append(q) or {"id": CID, "title": "IFN"})
    assert channels.find(f"https://www.youtube.com/channel/{CID}/videos") == (CID, "") and channels.find(f" {CID} ") == (CID, "") and not seen
    for x in ("@indiafoodnetwork", "https://www.youtube.com/@indiafoodnetwork/videos", "indiafoodnetwork"):
        assert channels.find(x) == (CID, "IFN")
    assert set(seen) == {"@indiafoodnetwork"}
    with pytest.raises(channels.ToolError):
        channels.find("https://example.com/x y")


def test_rank_goes_past_the_first_page(monkeypatch):
    from sfm import search
    vid = lambda i: {"videoRenderer": {"videoId": f"v{i:03}", "title": {"simpleText": f"T{i}"}, "ownerText": {"runs": [{"text": "IFN" if i == 47 else "X", "navigationEndpoint": {"browseEndpoint": {"browseId": CID if i == 47 else "UCx"}}}]}}}  # noqa: E731
    more = lambda t: {"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": t, "request": "CONTINUATION_REQUEST_TYPE_SEARCH"}}}}  # noqa: E731
    asked, broken = [], []

    class R:
        status_code, text = 200, '"INNERTUBE_CLIENT_VERSION":"2.2026"'
        def __init__(self, d=None): self.d = d
        def raise_for_status(self):
            if broken: raise search.requests.HTTPError("429")
        def json(self): return self.d

    def post(url, json, **k):
        n = int(json["continuation"]); asked.append(n)
        return R({"onResponseReceivedCommands": [{"appendContinuationItemsAction": {"continuationItems": [vid(i) for i in range(n, n + 20)] + [more(str(n + 20))]}}]})
    monkeypatch.setattr(search.time, "sleep", lambda s: None)
    monkeypatch.setattr(search.requests, "get", lambda *a, **k: type("G", (R,), {"raise_for_status": lambda s: None})())
    monkeypatch.setattr(search, "extract_initial_data", lambda t: {"contents": [vid(i) for i in range(1, 21)] + [more("21")]})
    monkeypatch.setattr(search.requests, "post", post)
    row = search.check_keywords(["dal"], "live", CID, "IFN")[0]
    assert row["our_best_position"] == 47 and asked == [21, 41]                      # stops once found
    row = search.check_keywords(["dal"], "live", "UCnobody", "Nobody")[0]
    assert row["our_best_position"] is None and row["results_checked"] == 100
    broken.append(1)
    row = search.check_keywords(["dal"], "live", CID, "IFN")[0]
    assert row["results_checked"] == 20 and not row["error"]                         # honest about how far it got


def test_ping_keeps_a_copy_only_after_telling_the_creator(server):
    store.set_setting("access", {"mode": "open"})
    ch, get = "UC" + "k" * 22, lambda c, j, q="?told=1": c.get(f"/intel/api/jobs/{j}/pdf{q}")

    def report(email):
        j = store.start_job(email, "diagnosis", "Mine", None)
        store.job_done(j, {"kind": "diagnosis", "channel": {"id": ch, "title": "Mine"}}, b"%PDF-x", "Mine.pdf")
        return j
    kept = lambda: {x["job"] for x in store.list_copies()}  # noqa: E731
    a, b, t = report("x@gmail.com"), report("x@gmail.com"), report("a@pingnetwork.in")
    c = signed_in(server, "x@gmail.com", "")
    assert get(c, a, "").content == b"%PDF-x" and a not in kept()        # not told, no copy
    assert get(c, a).status_code == 200 and get(c, a).status_code == 200 and get(c, b).status_code == 200
    assert {a, b} <= kept() and sum(x["job"] == a for x in store.list_copies()) == 1
    assert c.get(f"/intel/api/admin/copies/{a}").status_code == 403       # admins only
    assert get(signed_in(c), t).status_code == 200 and t not in kept()    # the team's own reports aren't copied
    assert c.get(f"/intel/api/admin/copies/{a}").status_code == 403
    signed_in(c, "boss@pingnetwork.in")
    store.delete_job(a)                                                   # Ping's copy outlives the creator's
    assert c.get(f"/intel/api/admin/copies/{a}").content == b"%PDF-x"
    assert a in {x["job"] for x in c.get("/intel/api/admin").json()["copies"]}
    assert c.delete(f"/intel/api/admin/copies/{a}", headers=H).status_code == 200 and a not in kept() and b in kept()
    store.forget_channel(ch)
    assert b not in kept()


def test_month_words(monkeypatch):
    class D(store.datetime):
        @classmethod
        def now(cls, tz=None): return cls(2026, 12, 31, 23, tzinfo=tz)
    monkeypatch.setattr(store, "datetime", D)
    assert store.month_words() == {"month": "December", "resets": "1 January"}


def test_copies_go_to_drive(server, monkeypatch):
    from web.server import drive
    calls, bad = [], []

    class R:
        def __init__(self, d): self.d = d
        def json(self):
            if self.d is None: raise ValueError
            return self.d

    def post(url, json, timeout):
        calls.append(json)
        if bad: return R(bad[0])
        return R({"ok": True, "url": "https://drive.google.com/f", "folder": "https://drive.google.com/top"})
    monkeypatch.setattr(drive.requests, "post", post)
    monkeypatch.setattr(drive.time, "sleep", lambda s: None)
    monkeypatch.setattr(drive.pool, "submit", lambda f, *a, **k: f(*a, **k))
    store.set_setting("access", {"mode": "open"})
    ch = "UC" + "d" * 22

    def made():
        j = store.start_job("x@gmail.com", "diagnosis", "Mine", None)
        store.job_done(j, {"channel": {"id": ch}}, b"%PDF-x", "Mine.pdf")
        assert signed_in(server, "x@gmail.com", "").get(f"/intel/api/jobs/{j}/pdf?told=1").status_code == 200
        return j, next(x for x in store.list_copies() if x["job"] == j)
    assert made()[1]["drive"] == "" and not calls                                    # not set up: nothing sent
    monkeypatch.setenv("DRIVE_COPY_URL", "https://script.google.com/macros/s/x/exec")
    monkeypatch.setenv("DRIVE_COPY_KEY", "sekret")
    j, c = made()
    assert c["drive"] == "yes" and c["url"] and base64.b64decode(calls[-1]["data"]) == b"%PDF-x" and calls[-1]["channel"] == ch
    a = signed_in(server, "boss@pingnetwork.in")
    d = a.get("/intel/api/admin")
    assert d.json()["folder"].endswith("/top") and "sekret" not in d.text
    bad.append({"ok": False, "error": "key"})
    assert a.delete(f"/intel/api/admin/copies/{j}", headers=H).status_code == 400 and store.get_copy(j)      # Drive refused: say so, keep the row
    bad[0] = None
    assert "Anyone" in a.post("/intel/api/admin/test-keys", headers=H).json()["drive"] if not os.environ.get("ANTHROPIC_API_KEY") else True
    j2, c2 = made()
    assert c2["drive"] == "failed"                                                   # the creator still got the file
    bad.clear()
    a = signed_in(server, "boss@pingnetwork.in")
    assert a.post(f"/intel/api/admin/copies/{j2}/drive", headers=H).status_code == 200 and store.get_copy(j2)["drive"] == "yes"
    assert a.delete(f"/intel/api/admin/copies/{j}", headers=H).status_code == 200 and calls[-1] == {"action": "delete", "key": "sekret", "job": j}
    drive.forget(ch)
    assert calls[-1]["action"] == "forget" and calls[-1]["channel"] == ch


def ad_heavy():
    """Invented numbers: most views come from ads, and nearly all of them on one Short."""
    from tools.pitch import advise
    d = samples.channel_data()
    t = d["traffic"].copy()
    t.loc[len(t)] = {**t.iloc[0].to_dict(), t.columns[0]: "ADVERTISING", "views": int(t["views"].sum() * 2)}
    d["traffic"] = d["prev_traffic"] = t
    v = d["videos"].sort_values("views", ascending=False).reset_index(drop=True)
    v["ad_views"] = float("nan")
    v.loc[0, "ad_views"], v.loc[1, "ad_views"] = int(v.loc[0, "views"] * .98), 0
    d["videos"] = v
    d["strategy_lists"] = advise.build_lists(d["lifetime"]["top"], v, d["recent"], samples.START, samples.END)
    d.pop("diag", None)
    return d, v


def test_summary_is_never_empty_and_ads_are_named():
    from tools.pitch import report
    d, v = ad_heavy()
    d["diag"] = report.plain_summary(d)
    s = json.dumps(d["diag"], ensure_ascii=False)
    assert "Ads brought 67% of them" in s and "depends on ads" in s and d["diag"]["key_takeaways"]["working"]
    assert not any(v.loc[0, "title"] in x for x in d["diag"]["key_takeaways"]["working"])      # bought views are not "working"
    text = pdf_text(channels.build(d, samples.START, samples.END, "diagnosis", {}, {}))
    assert "98% of these views came from ads" in text and "What's working" in text and "10 · TALK" not in text
    facts = report.report_facts(d, samples.START, samples.END)
    assert any("ad_views" in x for x in facts["top_shorts_this_period"] + facts["top_longform_this_period"])
    json.dumps(facts)


def test_bad_ai_answers_are_asked_again(monkeypatch):
    v = channels.voice
    assert v.read_json('Sure:\n{"a": "one\ntwo", "b": [1, 2,],}') == {"a": "one\ntwo", "b": [1, 2]}
    answers = iter(['{"a": "a "bad" quote"}', RuntimeError("Claude API error 529: busy"), '{"a": 1}'])

    def call(*a, **k):
        x = next(answers)
        if isinstance(x, Exception):
            raise x
        return x
    monkeypatch.setattr(v, "call_claude", call)
    monkeypatch.setattr(v.time, "sleep", lambda s: None)
    assert v.ask_json("p", "k") == {"a": 1}
    answers = iter([RuntimeError("Claude API error 401: no")])
    with pytest.raises(RuntimeError):
        v.ask_json("p", "k")


def test_what_counts_as_a_short_and_the_date(monkeypatch):
    import datetime as dt
    from tools.pitch import report, youtube_data as yd
    f = lambda s, p: yd.video_format({"seconds": s, "published": p})  # noqa: E731
    assert [f(50, "2012-09-01"), f(50, "2022-01-01"), f(120, "2022-09-01"), f(120, "2026-09-12"), f(200, "2026-09-12")] == ["Long-form", "Short", "Long-form", "Short", "Long-form"]

    class D(dt.datetime):
        @classmethod
        def now(cls, tz=None): return dt.datetime(2026, 12, 24, 20, 55, tzinfo=dt.timezone.utc).astimezone(tz)
    monkeypatch.setattr(report.dt, "datetime", D)
    assert report._today() == dt.date(2026, 12, 25)


# ---------- ad views must never look like viewers' choice ----------
def fake_ads(monkeypatch, ads, minutes=lambda v: v * 2):
    """A pretend YouTube Analytics: ads = {video: (all views, ad views)}. Counts the questions asked."""
    asked = []

    def rep(c, s, e, m, dimensions=None, filters=None, **k):
        ids = filters.split("==")[1].split(",")
        days = (__import__("datetime").date.fromisoformat(e) - __import__("datetime").date.fromisoformat(s)).days + 1
        assert len(ids) * days <= 50000, "YouTube would refuse this"
        asked.append(ids)
        allv, ad = sum(ads[v][0] for v in ids), sum(ads[v][1] for v in ids)
        rows = [{"insightTrafficSourceType": "YT_SEARCH", "views": allv - ad, "estimatedMinutesWatched": (allv - ad) * 4}]
        if ad:
            rows.append({"insightTrafficSourceType": "ADVERTISING", "views": ad, "estimatedMinutesWatched": ad * .2})
        return pd.DataFrame(rows)
    monkeypatch.setattr(channels.yd, "run_report", rep)
    return asked


def dosa(n=30):
    """The case that started this: the most viewed video of all got there with ads."""
    rows = [{"video": "v00", "title": "3 Batters 1 Dosa | Crispy Dosa Hack | IFN", "views": 3_100_000}] + [
        {"video": f"v{i:02}", "title": f"Home recipe number {i:02}", "views": 900_000 - i * 20_000} for i in range(1, n)]
    df = pd.DataFrame(rows).assign(format="Long-form", length=600, published="2024-05-01", averageViewPercentage=40.0, engagement_rate=2.0, likes=10, comments=1, shares=1, subscribersGained=5,
                                   averageViewDuration=100, estimatedMinutesWatched=1000)
    ads = {r["video"]: (r["views"], 0) for r in rows}
    ads["v00"], ads["v05"] = (3_100_000, 2_900_000), (800_000, 200_000)
    return df, ads


def test_ranking_leaves_out_ad_views_and_asks_little(monkeypatch):
    from tools.pitch import advise, organic
    df, ads = dosa()
    asked = fake_ads(monkeypatch, ads)
    organic.measure_top(None, df, "2015-01-01", "2026-12-26")             # eleven years: groups must stay small
    top = organic.ranked(df)
    want = sorted(ads, key=lambda v: -(ads[v][0] - ads[v][1]))[:10]
    assert top["video"].tolist()[:10] == want and "v00" not in want and "v05" not in want[:9]
    assert len(asked) < 25
    row = df.set_index("video").loc["v00"]
    assert row["ad_views"] == 2_900_000 and row["own_views"] == 200_000 and round(row["own_pct_viewed"]) == 40       # 4 of 10 minutes, without the ad viewers
    lists = advise.build_lists(df, None, None, samples.START, samples.END)["Long-form"]
    assert "Dosa" not in json.dumps(lists["all_time"]) and lists["ad_led"][0]["title"].startswith("3 Batters") and lists["ad_led"][0]["counted"] == "all time"
    clean, none = dosa()
    asked2 = fake_ads(monkeypatch, {v: (x[0], 0) for v, x in none.items()})
    organic.measure_top(None, clean, "2026-11-01", "2026-11-28")
    assert len(asked2) == 1 and advise.build_lists(clean, None, None, samples.START, samples.END)["Long-form"]["ad_led"] == []          # no ads: one question, nothing named


def test_a_video_below_the_first_page_can_still_win(monkeypatch):
    from tools.pitch import organic
    df, ads = dosa(40)
    for i in range(0, 14):                                               # the first fourteen are nearly all ads
        ads[f"v{i:02}"] = (ads[f"v{i:02}"][0], ads[f"v{i:02}"][0] * .95)
    fake_ads(monkeypatch, ads)
    organic.measure_top(None, df, "2026-11-01", "2026-11-28")
    assert organic.ranked(df)["video"].tolist()[:10] == [f"v{i}" for i in range(14, 24)]


def test_when_youtube_does_not_answer_nothing_is_guessed(monkeypatch):
    from googleapiclient.errors import HttpError
    from tools.pitch import organic
    df, _ = dosa()

    class R(dict):
        status, reason = 500, "x"
    monkeypatch.setattr(channels.yd, "run_report", lambda *a, **k: (_ for _ in ()).throw(HttpError(R(), b"{}")))
    organic.measure_top(None, df, "2026-11-01", "2026-11-28")
    assert df["ad_views"].isna().all() and organic.led(df) == [] and organic.tally(df) == {"videos": 0, "led": 0}


def with_dosa(monkeypatch):
    from tools.pitch import advise
    df, ads = dosa()
    d = samples.channel_data()
    d["videos"], d["lifetime"] = df.copy(), {**d["lifetime"], "top": df.copy()}
    ads |= {v: (1000, 0) for v in d["recent"]["video"]}
    fake_ads(monkeypatch, ads)
    channels.ad_views(None, d, samples.START, samples.END)
    d["strategy_lists"] = advise.build_lists(d["lifetime"]["top"], d["videos"], d["recent"], samples.START, samples.END)
    return d


def test_advice_to_copy_an_ad_led_video_never_gets_out(monkeypatch):
    from tools.pitch import verify
    good = ["Make a follow-up to 'Home recipe number 01', which earned 880,000 views.", "Don't plan more videos like '3 Batters 1 Dosa': ads brought its views."]
    bad = ["Make more videos like '3 Batters 1 Dosa' this month.", "Film a series in the 3 batters 1 dosa style.", "Ads helped, but repeat '3 Batters 1 Dosa' with new fillings."]
    d = written(with_dosa(monkeypatch), do=good + bad, working=["3 Batters 1 Dosa is your winning format."])
    verify.check(d, samples.START, samples.END)
    kt = d["diag"]["key_takeaways"]
    assert [x["text"] for x in kt["next_actions"]] == good and kt["working"] == []


def test_ai_is_told_and_the_report_says_it(monkeypatch):
    from tools.pitch import report, usp
    d = with_dosa(monkeypatch)
    p = usp._prompt("Ch", {}, d["lifetime"])
    line = next(x for x in p.splitlines() if "3 Batters" in x)
    assert "views=200,000" in line and "AD-LED" in line and not line.startswith("1.")
    monkeypatch.setattr(usp.voice, "ask_json", lambda *a, **k: {"content_that_works": [{"category": "Dosa", "video_numbers": [1], "examples": ["3 Batters 1 Dosa", "Home recipe number 01"]}]})
    u = usp.analyse("Ch", {}, d["lifetime"], "k")
    assert u["content_that_works"][0]["examples"] == ["Home recipe number 01"] and u["without_ads"]
    assert "3 Batters" in json.dumps(report.report_facts(d, samples.START, samples.END)["big_only_because_of_ads"])
    d["diag"] = report.plain_summary(d)
    assert "3 Batters" in d["diag"]["summary"][1] and not any("Batters" in x for x in d["diag"]["key_takeaways"]["working"])
    t = pdf_text(channels.build(d, samples.START, samples.END, "diagnosis", {}, {}))
    assert "Big numbers because of ads (not used for the advice)" in t and "94% from ads" in t and "ranked by views that did not come from ads" in t and "Ad views were measured for" in t
    s = channels.screen(d, samples.START, samples.END, "diagnosis", {}, {}, [])
    assert s["lists"]["Long-form"]["ads"] and "Ad views were measured" in s["checked"]
    json.dumps(s)
    assert channels.build(d, samples.START, samples.END, "pitch", {}, {"brand": "Tata"})[:4] == b"%PDF"


def test_an_ad_campaign_is_not_a_season(monkeypatch):
    from tools.pitch import organic
    y = pd.DataFrame({"month": ["2026-01", "2026-02", "2026-03", "2026-04"], "watch_hours": [100.0, 500.0, 200.0, 150.0]})
    monkeypatch.setattr(channels.yd, "run_report", lambda *a, **k: pd.DataFrame([{"day": "2026-02-10", "insightTrafficSourceType": "ADVERTISING", "views": 9, "estimatedMinutesWatched": 450 * 60}]))
    organic.add_months(None, y)
    assert organic.hours(y).tolist() == [100, 50, 200, 150] and organic.hours(y).idxmax() == 2


# ---------- the automatic check before a report is released ----------
def written(d, **k):
    d["diag"] = {"summary": k.get("summary", ["Fine."]), "key_takeaways": {"working": k.get("working", []), "fixing": k.get("fixing", []), "next_actions": [{"text": x} for x in k.get("do", [])]}}
    return d


def test_checker_keeps_true_lines_and_removes_false_ones():
    from tools.pitch import verify
    d, v = ad_heavy()
    row = d["totals"].iloc[0]
    paid, good = v.loc[0], v.loc[1]
    views, watch = f"{int(row['views']):,}", f"{int(row['estimatedMinutesWatched'] / 60):,}"
    true = [f"The channel had {views} views and {watch} watch hours.", f"'{good['title']}' ({int(good['views']):,} views) did well.",
            f"'{good['title']}' brought about {int(good['views']) // 1000}K views.", "Ads bring 67% of views."]
    false = [f"The channel had {int(row['views']) + 5000:,} views.", f"'{good['title']}' ({int(paid['views']):,} views) did well.",
             "'Mutton Rogan Josh at home' got 45,000 views.", "Views grew 4x this month.", "Subscribers bring 91.7% of views."]
    written(d, summary=true + false,
            working=[f"'{paid['title']}' is your biggest hit."], fixing=[f"'{paid['title']}' got {int(paid['views']):,} views, mostly from paid ads."],
            do=["Film 3 Shorts in the next 7-10 days.", f"Copy '{paid['title']}' first.", "Stop uploading soups this month.", "Make '3 Soups, 1 Pot' next week.", "Keep titles under 50 characters."])
    r = verify.check(d, samples.START, samples.END)
    k = d["diag"]["key_takeaways"]
    assert d["diag"]["summary"] == true
    assert k["working"] == [] and len(k["fixing"]) == 1
    assert [x["text"] for x in k["next_actions"]] == ["Film 3 Shorts in the next 7-10 days.", "Stop uploading soups this month.", "Keep titles under 50 characters."]
    assert r["removed"] == len(false) + 3 and r["facts"] >= 12


def test_checker_asks_for_a_correction_and_checks_it_again(monkeypatch):
    from tools.pitch import verify
    d, v = ad_heavy()
    right = f"{int(d['totals'].iloc[0]['views']):,}"
    written(d, summary=["The channel had 9,999,111 views. It is a food channel.", "The channel had 8,888,111 views."], do=["Post on Sunday because viewers prefer it."])
    asked = []

    def ask(prompt, *a, **k):
        asked.append(prompt)
        if "last checker" in prompt:
            return approve(prompt, Sunday="the data has nothing about Sunday")
        if len(asked) == 2:
            assert "9,999,111 is not in the data" in prompt and "nothing about Sunday" in prompt
            return {"fixes": [{"id": 0, "text": "Post one video a week."}, {"id": 1, "text": f"The channel had {right} views."}, {"id": 2, "text": "The channel had 7,777,111 views."}]}
        return {"fixes": []}
    monkeypatch.setattr(verify.voice, "ask_json", ask)
    r = verify.check(d, samples.START, samples.END, "k")
    assert d["diag"]["summary"] == [f"The channel had {right} views."] and r["corrected"] == 2 and r["removed"] == 1     # still wrong after two tries: out
    assert d["diag"]["key_takeaways"]["next_actions"] == [{"text": "Post one video a week."}]
    written(d, summary=["The channel had 9,999,111 views."])
    monkeypatch.setattr(verify.voice, "ask_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    verify.check(d, samples.START, samples.END, "k")
    assert "diag" not in d                                                  # Claude down: the false line still goes


def test_report_is_held_back_when_numbers_disagree():
    from tools.pitch import report, verify
    d = samples.channel_data()
    pdf = channels.build(d, samples.START, samples.END, "diagnosis", {}, {})
    tiles = channels.screen(d, samples.START, samples.END, "diagnosis", {}, {}, [])["tiles"]
    assert verify.numbers_agree(d, d["totals"], tiles, pdf) == ""
    assert "changed" in verify.numbers_agree(d, d["totals"].assign(views=d["totals"]["views"] * 1.2), tiles, pdf)
    assert "not the same in the PDF" in verify.numbers_agree(d, d["totals"], [["Views (period)", "1,234,567"]], pdf)
    t = d["traffic"].copy(); t["views"] = t["views"] * 2
    assert "add up" in verify.numbers_agree({**d, "traffic": t}, d["totals"], tiles, pdf)


def test_unchecked_advice_is_never_released(monkeypatch):
    """If the checker itself breaks, the report comes out with its numbers and without the AI's words."""
    d = samples.channel_data()
    d["info"] = {"id": CID, "snippet": {"title": "Demo"}, "statistics": {}}
    for name, value in (("load", lambda *a: d), ("yearly", lambda *a: d["yearly"]), ("_voices", lambda *a: {}), ("creds", lambda *a: None), ("need", lambda: None), ("ad_views", lambda *a: None)):
        monkeypatch.setattr(channels, name, value)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(channels.usp, "lifetime_data", lambda *a: d["lifetime"])
    monkeypatch.setattr(channels.usp, "analyse", lambda *a: {"usp": "INVENTED"})
    monkeypatch.setattr(channels.recent, "performance", lambda *a: d["recent"])
    monkeypatch.setattr(channels.recent, "decode", lambda *a: {"takeaways": ["INVENTED"]})
    monkeypatch.setattr(channels.reach, "fetch", lambda *a: (None, ""))
    monkeypatch.setattr(channels.yd, "run_report", lambda *a, **k: d["totals"])
    monkeypatch.setattr(channels.advise, "analyse", lambda *a: {"overall_actions": ["INVENTED"]})
    monkeypatch.setattr(channels.advise, "summarise", lambda *a: {"summary": ["INVENTED"], "key_takeaways": {}})
    monkeypatch.setattr(channels.verify, "check", lambda *a: 1 / 0)
    out, pdf, _ = channels.make({"status": "connected", "channel_id": CID}, "diagnosis", samples.START, samples.END, {})(lambda *a: None)
    assert "INVENTED" not in json.dumps(out) and "INVENTED" not in pdf_text(pdf) and out["summary"] and "couldn't be checked" in out["notes"][-1]


# ---------- the same check in the other tools ----------
def notes_sample():
    d = json.loads((S.REPO / "tools/audience/sample/comments.json").read_text())
    look = {f"c{i}": audience.youtube.Comment(**x) for i, x in enumerate(d["comments"], 1)}
    return json.loads((S.REPO / "tools/audience/sample/analysis.json").read_text()), d["video"], look


def test_audience_notes_are_checked(monkeypatch):
    from web.server.engines import check
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    rep, video, look = notes_sample()
    good = json.loads(json.dumps(rep))
    assert check.video_notes(rep, video, look)[0] == good                        # a true report isn't touched
    q = rep["questions"]
    q.append({"text": "Is it dishwasher safe?", "mentions": 4, "example_ids": ["c999"]})      # quotes a comment that doesn't exist
    q[0]["mentions"] = 5000
    rep["video_ideas"].append("Reach the 73,512 viewers who asked for part two.")
    rep["sentiment"].update(positive_pct=80, neutral_pct=60, negative_pct=20)
    out, note = check.video_notes(rep, video, look)
    assert [x["text"] for x in out["questions"]] == [x["text"] for x in good["questions"]] and out["questions"][0]["mentions"] == len(look)
    assert out["video_ideas"] == good["video_ideas"] and "2 lines were" in note
    s = out["sentiment"]
    assert s["positive_pct"] + s["neutral_pct"] + s["negative_pct"] == 100
    audience.analyze.FeedbackReport.model_validate(out)


def test_channel_notes_drop_invented_brands(monkeypatch):
    from yt_feedback import channel_analyze
    from web.server.engines import check
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = json.loads((S.REPO / "tools/audience/sample/channel.json").read_text())
    p = json.loads((S.REPO / "tools/audience/sample/channel_profile.json").read_text())
    look = channel_analyze.build_prompt(c["channel"], c["videos"], [audience.youtube.Comment(**x) for x in c["comments"]], c["analytics"])[1]
    before = json.loads(json.dumps(p))
    n = len(p["brand_mentions"])
    p["brand_mentions"].append({"brand": "Zyntherra", "kind": "praises", "summary": "Viewers love it.", "mentions": 3, "example_ids": ["c1"]})
    p["past_sponsors"].append({"brand": "Zyntherra", "video": "v1", "evidence": "description"})
    out, _ = check.channel_notes(p, c["channel"], c["videos"], c["analytics"], look)
    assert len(out["brand_mentions"]) == n and out == before
    channel_analyze.ChannelProfile.model_validate(out)


def test_comment_part_of_a_diagnosis_uses_real_likes(monkeypatch, counts):
    v = channels.voice
    cs = [{"video": "a", "video_title": "Dal", "text": "How long does it keep?", "likes": 12, "reply_count": 0, "owner_replied": False, "date": ""},
          {"video": "a", "video_title": "Dal", "text": "Where is the pan from?", "likes": 30, "reply_count": 1, "owner_replied": True, "date": ""}]
    ai = {**AI, "summary": "People ask about storage. It has 48,000 fans.", "questions": ["How long does it keep?", "Why do 9,500 people love it?"],
          "unanswered_highlights": [{"id": 1, "comment": "How long does it keep?", "why": "common"}, {"id": 0, "comment": "Where is the pan from?", "why": "x"}, {"id": 9, "comment": "Invented", "why": "x"}]}
    monkeypatch.setattr(v, "call_claude", writes(ai))
    d = v.analyse(cs, "Demo", "k")
    assert d["summary"] == "People ask about storage." and d["questions"] == ["How long does it keep?"]
    assert d["unanswered_highlights"] == [{"comment": "How long does it keep?", "why": "common", "likes": 12}]      # answered and invented ones are out


def test_feed_matcher_suggestions_are_checked(monkeypatch):
    from web.server.engines import check
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    rec = {"diagnosis": "Tandoor Tales covers the smoky step. Our title has 36 characters.", "titles": [{"title": "Smoky Butter Chicken", "why": "true"}, {"title": "Butter Chicken like Tandoor Tales", "why": "x"}, {"title": "B" * 120, "why": "x"}],
           "tags": ["butter chicken", "tandoor tales"], "chapters": ["0:00 Start", "5:10 Gravy", "14:00 Serve"], "priority": ["Change the title.", "Copy what got 88,000 views."]}
    prompt = "Title: Butter chicken\n## Packaging comparison\n- Title length (chars): ours 36 vs target 60\n"
    out, r = check.match(json.loads(json.dumps(rec)), prompt, {"title": "Butter chicken", "duration_s": 372}, "marinate", ["Tandoor Tales"])
    assert [t["title"] for t in out["titles"]] == ["Smoky Butter Chicken"] and out["tags"] == ["butter chicken"] and out["priority"] == ["Change the title."]
    assert out["chapters"] == [] and out["diagnosis"] == rec["diagnosis"] and r["removed"] == 5
    assert check.match({**rec, "chapters": ["0:00 Start", "5:10 Gravy"]}, prompt, {"title": "t", "duration_s": 372}, "", [])[0]["chapters"] == ["0:00 Start", "5:10 Gravy"]


def test_reupload_verdicts_must_fit_the_measurements():
    from web.server.engines import check
    d = json.loads((S.REPO / "tools/reupload/sample/demo_scan.json").read_text())
    good = json.dumps(d)
    check.copies(d)
    assert json.dumps(d) == good
    d["matches"][0]["video"]["duration_s"] = 40                                   # a "full copy" of a 12 minute video
    d["matches"][1]["explanation"] = "They stole this and will lose their channel."
    check.copies(d)
    assert "stole" not in json.dumps(d) and "Likeness:" in d["matches"][1]["explanation"]      # AI's own sentence is never shown
    assert d["matches"][0]["copy_type"] == "unclear" and d["matches"][0]["combined"] == json.loads(good)["matches"][0]["combined"]


def test_a_broken_check_holds_the_report_back():
    from web.server.engines import check
    with pytest.raises(check.ToolError):
        check.safely(lambda: 1 / 0)


def test_launch_films_are_served_and_allowed():
    """The homepage plays its films from memory, so the page rules must allow that and every film must exist."""
    from fastapi.testclient import TestClient
    from web.server import main
    c = TestClient(main.app)
    assert "media-src 'self' blob:" in c.get("/").headers["content-security-policy"]
    for v in ("wide", "tall"):
        for d in ("", "-morning", "-evening"):
            assert c.get(f"/launch/film-{v}{d}.mp4").headers["content-type"] == "video/mp4" and c.get(f"/launch/start-{v}{d}.jpg").status_code == 200
        assert c.get(f"/launch/orbit-{v}.mp4").status_code == 200 and c.get(f"/launch/orbit-{v}.jpg").status_code == 200


# ---------- extra runs with Razorpay ----------
@pytest.fixture()
def razorpay(monkeypatch):
    links = {}

    def call(method, path, body=None):
        if method == "POST":
            pid = f"plink_{len(links)}"
            links[pid] = {**body, "id": pid, "short_url": f"https://rzp.io/{pid}", "status": "created", "amount_paid": 0, "payments": []}
            return links[pid]
        return links[path.split("/")[1]]
    monkeypatch.setattr(S, "RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setattr(S, "RAZORPAY_KEY_SECRET", "y")
    monkeypatch.setattr(pay, "call", call)
    return links


def settle(link, **k):
    link.update({"status": "paid", "amount_paid": link["amount"], "payments": [{"payment_id": "pay_1"}], **k})


def creator(server, limit=0):
    store.set_setting("access", {"mode": "open", "invited": []})
    store.set_setting("limits", {"creator": {"audience": limit, "diagnosis": limit}})
    return signed_in(server, "c@gmail.com", "")


def test_paid_run_opens_once_and_only_after_razorpay_says_paid(server, monkeypatch, razorpay):
    monkeypatch.setattr(manager, "inspect", lambda *a: [])          # made-up results: the Engine has its own tests
    monkeypatch.setattr(S, "PRICES", {"audience": 250})
    monkeypatch.setattr(audience, "video", lambda *a: lambda say: ({"kind": "x"}, None, ""))
    c, run = creator(server), lambda: c.post("/intel/api/audience/video", json={"url": U}, headers=H)
    assert run().status_code == 429 and c.get("/intel/api/me").json()["prices"] == {"audience": 250}
    r = c.post("/intel/api/pay", json={"tool": "audience"}, headers=H).json()
    assert r["url"] == "https://rzp.io/plink_0" and razorpay["plink_0"]["amount"] == 25000
    assert c.post("/intel/api/pay", json={"tool": "audience"}, headers=H).json() == r and len(razorpay) == 1       # same page again, not a second one
    assert c.post("/intel/api/pay/check", headers=H).json() == {"paid": []} and run().status_code == 429
    settle(razorpay["plink_0"], amount_paid=100)
    assert c.post("/intel/api/pay/check", headers=H).json() == {"paid": []}                                        # part of the money isn't enough
    settle(razorpay["plink_0"], reference_id="someone-else")
    assert c.post("/intel/api/pay/check", headers=H).json() == {"paid": []}
    razorpay["plink_0"]["reference_id"] = store.unpaid("c@gmail.com", 0)[0]["ref"]
    assert c.post("/intel/api/pay/check", headers=H).json() == {"paid": ["audience"]}
    assert c.post("/intel/api/pay/check", headers=H).json() == {"paid": []}                                        # counted once
    assert c.get("/intel/api/me").json()["paid"] == {"audience": 1}
    assert c.post("/intel/api/pay", json={"tool": "audience"}, headers=H).status_code == 400                       # no second purchase while one is left
    assert finish(c, run())["status"] == "done" and run().status_code == 429
    signed_in(server, "boss@pingnetwork.in")
    p = c.get("/intel/api/admin").json()["payments"]
    assert len(p) == 1 and p[0]["amount"] == 25000 and p[0]["used"] and p[0]["test"] and p[0]["payment_id"] == "pay_1"


def test_failed_paid_run_can_be_used_again(server, monkeypatch, razorpay):
    monkeypatch.setattr(manager, "inspect", lambda *a: [])          # made-up results: the Engine has its own tests
    monkeypatch.setattr(S, "PRICES", {"audience": 250})

    def broken(*a):
        def go(say):
            raise RuntimeError("no")
        return go
    monkeypatch.setattr(audience, "video", broken)
    c = creator(server)
    c.post("/intel/api/pay", json={"tool": "audience"}, headers=H)
    settle(razorpay["plink_0"])
    c.post("/intel/api/pay/check", headers=H)
    assert finish(c, c.post("/intel/api/audience/video", json={"url": U}, headers=H))["status"] == "failed"
    assert c.get("/intel/api/me").json()["paid"] == {"audience": 1}


def test_free_runs_first_and_team_never_pays(server, razorpay):
    c = creator(server, 1)
    assert c.post("/intel/api/pay", json={"tool": "diagnosis"}, headers=H).status_code == 400
    assert c.post("/intel/api/pay", json={"tool": "audience"}, headers=H).status_code == 400                       # and no price means not for sale
    signed_in(server)
    assert "prices" not in c.get("/intel/api/me").json() and c.post("/intel/api/pay", json={"tool": "diagnosis"}, headers=H).status_code == 400


def test_live_keys_do_nothing_without_the_switch(server, monkeypatch):
    monkeypatch.setattr(S, "RAZORPAY_KEY_ID", "rzp_live_x")
    monkeypatch.setattr(S, "RAZORPAY_KEY_SECRET", "y")
    assert not pay.ready() and "prices" not in creator(server).get("/intel/api/me").json()
    monkeypatch.setattr(S, "PAYMENTS_LIVE", True)
    assert pay.ready() and not pay.test_mode()


def test_price_list_and_paid_only_items(server, monkeypatch, razorpay):
    monkeypatch.setattr(manager, "inspect", lambda *a: [])          # made-up results: the Engine has its own tests
    assert S.PRICES == {"audience": 75, "audience_channel": 100, "diagnosis": 250, "pitch": 1000, "pitch_white": 1200, "fit": 100}
    assert set(S.PRICES) <= set(S.SOLD)
    monkeypatch.setattr(main, "allowed_channel", lambda u, cid: {"status": "connected", "channel_title": "Ch", "channel_id": cid})
    monkeypatch.setattr(channels, "creds", lambda row: None)
    monkeypatch.setattr(audience, "channel", lambda *a: lambda say: ({"kind": "x"}, None, ""))
    made = []
    monkeypatch.setattr(channels, "make", lambda row, mode, s, e, opts: made.append(opts["white"]) or (lambda say: ({"kind": mode}, None, "")))
    c = creator(server, 3)
    store.set_setting("limits", {"creator": {"pitch": 1}})

    def read():
        return c.post("/intel/api/audience/channel", json={"channel_id": CID}, headers=H)

    def pitch(white):
        return c.post("/intel/api/report", json={"channel_id": CID, "mode": "pitch", "start": "2026-01-01", "end": "2026-02-01", "white": white}, headers=H)
    assert read().status_code == 429 and pitch(True).status_code == 429        # never free, even with free videos and a free pitch left
    for tool, go, price in (("audience_channel", read, 10000), ("pitch_white", lambda: pitch(True), 120000)):
        c.post("/intel/api/pay", json={"tool": tool}, headers=H)
        link = list(razorpay.values())[-1]
        assert link["amount"] == price
        settle(link)
        assert c.post("/intel/api/pay/check", headers=H).json() == {"paid": [tool]}
        assert finish(c, go())["status"] == "done" and go().status_code == 429
    assert c.get("/intel/api/me").json()["usage"]["audience"]["used"] == 0      # free videos untouched
    assert finish(c, pitch(False))["status"] == "done" and pitch(False).status_code == 429
    signed_in(server)
    assert finish(c, pitch(True))["status"] == "done" and finish(c, read())["status"] == "done"      # the team never pays
    assert True in made and False in made


def test_without_razorpay_creators_keep_what_they_had(server, monkeypatch):
    monkeypatch.setattr(manager, "inspect", lambda *a: [])          # made-up results: the Engine has its own tests
    monkeypatch.setattr(main, "allowed_channel", lambda u, cid: {"status": "connected", "channel_title": "Ch", "channel_id": cid})
    monkeypatch.setattr(channels, "creds", lambda row: None)
    monkeypatch.setattr(audience, "channel", lambda *a: lambda say: ({"kind": "x"}, None, ""))
    c = creator(server, 1)
    assert "audience_channel" not in c.get("/intel/api/me").json()["usage"]
    assert finish(c, c.post("/intel/api/audience/channel", json={"channel_id": CID}, headers=H))["status"] == "done"
    assert c.post("/intel/api/report", json={"channel_id": CID, "mode": "pitch", "start": "2026-01-01", "end": "2026-02-01", "white": True}, headers=H).status_code == 400


def test_white_label_pdf_has_no_ping_anywhere():
    import io
    from datetime import date
    from pypdf import PdfReader
    made = {w: PdfReader(io.BytesIO(channels.build(samples.channel_data(), date(2026, 1, 1), date(2026, 2, 1), "pitch", {}, {"brand": "Tata Sampann", "contact": "me@x.com", "white": w})))
            for w in (False, True)}
    text = {w: "\n".join(p.extract_text() for p in r.pages) for w, r in made.items()}
    assert "ping network" in text[False].lower() and "pingnetwork" in text[False].lower()
    assert "ping network" not in text[True].lower() and "pingnetwork" not in text[True].lower() and "Prepared for Tata Sampann on" in text[True]
    assert len(made[False].pages[0].images) == len(made[True].pages[0].images) + 1      # the logo is gone too
    assert "ping" not in str(made[True].metadata).lower()


# ---------- engine repairs: say only what was really read, checked and measured ----------
def test_report_counts_only_comments_the_ai_read(monkeypatch):
    import pandas as pd
    from tools.pitch import recent, voice
    cs = [{"likes": i, "owner_replied": i < 100, "video_title": "A video", "text": "x" * 250, "video": str(i % 10), "reply_count": 0} for i in range(1000)]
    seen = {}

    def ask(prompt, *a, **k):
        seen["n"] = prompt.split("COMMENTS:\n", 1)[1].count("\n") + 1
        return {"sentiment": {"positive": 100}}
    monkeypatch.setattr(voice, "ask_json", ask)
    st = voice.analyse(cs, "c", "")["stats"]
    assert st["comments_read"] == seen["n"] < 300 and st["comments_collected"] == 1000
    assert st["reply_rate"] == 0                                    # only the least-liked were answered, and those weren't read
    df = pd.DataFrame([{"video": "0"}, {"video": "1"}])
    assert sum(map(len, recent._pick(df, cs).values())) == 60       # 30 for each of the two uploads, none from other videos


def test_reviewer_objection_cannot_be_ignored(monkeypatch):
    from tools.pitch import verify, voice

    def run(fixes, down=False):
        box = {"a": "Viewers left because the intro was dull.", "b": "Views rose."}

        def ask(prompt, *a, **k):
            if down:
                raise RuntimeError("busy")
            if "last checker" in prompt:
                return approve(prompt, dull="the data shows no cause")
            return {"fixes": [{**f, "id": f["id"]} for f in fixes]}
        monkeypatch.setattr(voice, "ask_json", ask)
        return box, verify.settle([{"box": box, "key": k, "kind": "say"} for k in "ab"], lambda ls: ({}, 0), "src", "key")
    box, r = run([])
    assert box == {"a": None, "b": "Views rose."} and r["removed"] == 1 and r["reviewed"]
    box, r = run([{"id": 0, "text": "Viewers left in the intro."}])
    assert box["a"] == "Viewers left in the intro." and r["corrected"] == 1 and r["removed"] == 0
    box, r = run([], down=True)
    assert box == {"a": None, "b": None} and r["reviewed"] is False                 # nobody read it a second time: it isn't shown
    from web.server.engines import check
    assert "second reading" in check.note("comments", r) and "second reading" not in check.note("comments", {**r, "reviewed": True})


def test_strong_copy_needs_words_measured_by_code():
    from reupload_finder import pipeline as P

    def band(**k):
        m = P.Match(video={"id": "x"}, found_via=["title"], **k)
        m.combined = P.combine(m, P.ScanOptions())
        return P.band(m.combined), m.unproven
    assert band(metadata=75, thumbnail=55, ai_likelihood=85) == ("possible", True)                  # nothing to compare
    assert band(metadata=60, thumbnail=30, transcript=5, transcript_ai=90) == ("possible", True)    # only the AI sees it
    assert band(metadata=60, thumbnail=30, transcript=90, transcript_ai=90) == ("strong", False)


# ---------- the Engine: the manager every report must pass ----------
def sample(name):
    r = json.loads((S.WEB / "static/samples" / f"{name}.json").read_text())
    return {**r, "method": "estimate"} if name == "audience" else r


CLEAN = {"checks": 1, "lines": 20, "facts": 50, "corrected": 0, "removed": 0, "reviewed": True}


def test_engine_passes_good_reports_and_stops_bad_ones():
    good = {n: sample(n) for n in ("audience", "diagnosis", "pitch", "reupload", "matcher")}
    for n, r in good.items():
        assert manager.inspect(r, None, CLEAN) == [], n
        ok = {**CLEAN, "approved": set(manager.written(manager.kind_of(r), r))}
        assert manager.inspect(r, None, ok) == [], n
        if ok["approved"]:                                                         # one line that nobody approved is enough
            assert "a line in it was never checked" in manager.inspect(r, None, {**ok, "approved": set(list(ok["approved"])[1:])}), n
        assert "its text was never checked" in manager.inspect(r, None, {**CLEAN, "checks": 0}), n
    assert manager.inspect({"kind": "x"}, None, CLEAN) and manager.inspect({"kind": "video"}, None, CLEAN) == ["parts of it were missing"]
    assert "the PDF could not be read" in manager.inspect(good["pitch"], b"not a pdf", CLEAN)

    def broken(name, change):
        r = sample(name)
        change(r)
        return " ".join(manager.inspect(r, None, CLEAN))
    assert "could not be found" in broken("audience", lambda r: r["report"]["themes"][0].update(example_ids=["c99999"]))
    assert "no comment behind it" in broken("audience", lambda r: r["report"]["themes"][0].update(example_ids=[]))
    assert "did not add up" in broken("audience", lambda r: r["report"]["sentiment"].update(positive_pct=99, negative_pct=50))
    assert "more comments than were read" in broken("audience", lambda r: r["report"]["themes"][0].update(mentions=10 ** 6))
    assert "summary is missing" in broken("diagnosis", lambda r: r.update(summary=[]))
    assert "strong without" in broken("reupload", lambda r: r["matches"][0].update(band="strong", transcript=5))
    assert "another creator" in broken("matcher", lambda r: next(iter(r["recs"].values())).update(flagged=["Someone"]))


def test_engine_sends_back_once_then_holds():
    log, tries = [], []

    def tool(*outcomes):
        tries.clear()

        def make(say):
            tries.append(1)
            o = outcomes[len(tries) - 1]
            if isinstance(o, Exception):
                raise o
            r = sample("audience")
            manager.record(*o, approved=manager.written("video", r))
            return r, None, "f"
        return make
    say = lambda *a: None  # noqa: E731
    r, _, _ = manager.publish("audience", tool((10, 30, 1, 1)), say, log.append)
    assert r["engine"]["attempts"] == 1 and log[-1]["status"] == "published" and log[-1]["facts"] == 30
    r, _, _ = manager.publish("audience", tool(manager.SendBack("Numbers changed."), (10, 30, 0, 0)), say, log.append)
    assert r["engine"]["attempts"] == 2                                            # redone, and fine the second time
    r, _, _ = manager.publish("audience", tool((10, 30, 0, 8), (10, 30, 0, 8)), say, log.append)
    assert len(tries) == 2 and any("taken out" in x for x in r["engine"]["limits"]) and "approved" not in r["engine"]  # still thin: published, but it says so
    with pytest.raises(manager.SendBack, match="Numbers changed"):
        manager.publish("audience", tool(*[manager.SendBack("Numbers changed.")] * 2), say, log.append)
    assert log[-1]["status"] == "held" and len(tries) == 2
    with pytest.raises(ValueError):                                                # a wrong link isn't redone
        manager.publish("audience", tool(ValueError("bad link")), say, log.append)
    assert len(tries) == 1


def test_engine_says_when_there_are_too_few_comments():
    r = {**sample("audience"), "comments_read": 7}
    assert "Only 7 comments" in manager.limits(r, CLEAN)[1]
    (only,) = manager.limits({**r, "comments_read": 400}, CLEAN)
    assert "estimated report" in only                                              # the earlier way always says what it is


def test_held_report_costs_nothing_and_admin_sees_why(server, monkeypatch):
    bad = sample("audience")
    bad["report"]["themes"][0]["example_ids"] = ["c99999"]
    monkeypatch.setattr(audience, "video", lambda *a: lambda say: (manager.record(5), (json.loads(json.dumps(bad)), None, ""))[1])
    c = signed_in(server)
    before = c.get("/intel/api/me").json()["usage"]["audience"]["used"]
    j = finish(c, c.post("/intel/api/audience/video", json={"url": U}, headers=H))
    assert j["status"] == "failed" and "Engine held this report back" in j["error"]
    assert c.get("/intel/api/me").json()["usage"]["audience"]["used"] == before
    signed_in(c, "boss@pingnetwork.in")
    d = c.get("/intel/api/admin").json()["decisions"][0]
    assert d["status"] == "held" and d["attempts"] == 2 and "could not be found" in d["why"]


def test_engine_catches_unread_comments():
    r = {**sample("audience"), "comments_read": 898, "coverage": {"total": 2000, "asked": 2000, "read": 898}}
    assert manager.inspect(r, None, CLEAN) == []
    assert "898 of 2,000 comments were read (45%). YouTube did not hand over the rest and doesn't say why" in manager.limits(r, CLEAN)[1]
    r["coverage"]["asked"] = 898
    assert "set to read up to 898" in manager.limits(r, CLEAN)[1]
    assert manager.inspect({**r, "comments_read": 2000}, None, CLEAN) == ["the number of comments read was not reported correctly"]
    assert manager.limits({**r, "comments_read": 1950, "coverage": {"total": 2000, "asked": 2000, "read": 1950}}, CLEAN)[1:] == []
    d = {"kind": "diagnosis", "voices": {"Shorts": {"stats": {"comments_read": 300, "comments_collected": 1000}}}}
    assert "Shorts: 300 of the 1,000" in manager.limits(d, CLEAN)[0]


def test_long_reply_threads_are_read_to_the_end(monkeypatch):
    from yt_feedback import youtube as y
    reply = lambda i: {"id": f"r{i}", "snippet": {"authorDisplayName": "a", "textOriginal": f"reply {i}", "likeCount": 0}}  # noqa: E731

    def get(session, path, params):
        if path == "commentThreads":
            return {"items": [{"snippet": {"totalReplyCount": 150, "topLevelComment": {"id": "t", "snippet": {"textOriginal": "top"}}},
                               "replies": {"comments": [reply(i) for i in range(5)]}}]}
        start = int(params.get("pageToken", 0))
        return {"items": [reply(i) for i in range(start, min(start + 100, 150))], **({"nextPageToken": "100"} if start == 0 else {})}
    monkeypatch.setattr(y, "_get", get)
    got = y.fetch_comments("v", "k", max_comments=2000, session=object())
    assert len(got) == 151 == len({c.id for c in got})
    assert len(y.fetch_comments("v", "k", max_comments=60, session=object())) == 60
