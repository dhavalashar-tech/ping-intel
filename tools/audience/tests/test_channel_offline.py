"""Offline checks for channel mode: sign-in state, YouTube/Analytics parsing, Claude request, HTML+PDF, and the app UI."""
import json, os, sys, time, pathlib
import httpx2 as httpx, anthropic
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from yt_feedback import google_auth, channel, channel_analyze
from yt_feedback.channel_report import render_channel_html
from yt_feedback.channel_pdf import render_channel_pdf
from yt_feedback.youtube import Comment

# --- signed state: valid, tampered, expired
st_ = google_auth.make_state("k")
assert google_auth.check_state("k", st_) and not google_auth.check_state("other", st_)
ts, n, sig = st_.split("."); old = f"{int(ts) - 3600}.{n}"
assert not google_auth.check_state("k", f"{old}.{google_auth._sign('k', old)}")
url = google_auth.sign_in_url("cid", "https://x.streamlit.app", st_)
assert "yt-analytics.readonly" in url and "youtube.readonly" in url and "access_type=online" in url
assert "access_type=offline" in google_auth.sign_in_url("cid", "https://x", st_, offline=True)
from cryptography.fernet import Fernet
from yt_feedback import secure
K = Fernet.generate_key().decode()
assert secure.decrypt(secure.encrypt("1//refresh", K), K) == "1//refresh"
try: secure.decrypt(secure.encrypt("x", K), Fernet.generate_key().decode()); assert False
except secure.SecureError: pass

# --- fake YouTube + Analytics session
data = json.load(open(ROOT / "sample" / "channel.json"))
class R:
    def __init__(s, d, code=200): s.d = d; s.status_code = code; s.text = json.dumps(d)
    def json(s): return s.d
class S:
    calls = []
    def get(s, url, params, timeout):
        S.calls.append((url, dict(params)))
        assert "key" not in params, "OAuth requests must not send an empty API key"
        if url.endswith("/channels"):
            return R({"items": [{"id": "UC1", "snippet": {"title": "Demo", "customUrl": "@demo"},
                                 "statistics": {"subscriberCount": "5000", "viewCount": "100", "videoCount": "3"},
                                 "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]})
        if url.endswith("/playlistItems"):
            return R({"items": [{"contentDetails": {"videoId": v}} for v in ("a", "b", "c")]})
        if url.endswith("/videos"):
            return R({"items": [{"id": v, "snippet": {"title": f"T{v}", "publishedAt": "2026-11-01T00:00:00Z"},
                                 "statistics": {"viewCount": "1000", "likeCount": "50", "commentCount": "0" if v == "c" else "10"},
                                 "contentDetails": {"duration": "PT10M5S"}, "status": {"privacyStatus": "public"}} for v in ("a", "b", "c")]})
        if url.endswith("/commentThreads"):
            if params["videoId"] == "b":
                return R({"error": {"message": "disabled", "errors": [{"reason": "commentsDisabled"}]}}, 403)
            return R({"items": [{"snippet": {"totalReplyCount": 0, "topLevelComment": {"id": f"x{i}", "snippet": {"textOriginal": f"hi {i}", "likeCount": i}}}} for i in range(5)]})
        if "youtubeanalytics" in url:
            dims = params.get("dimensions")
            rows = {None: [[1000, 600, 125, 41.2, 30, 5]], "ageGroup,gender": [["age18-24", "male", 60.0], ["age18-24", "female", 20.0], ["age65-", "male", 20.0]],
                    "country": [["IN", 900], ["US", 100]], "city": [["Mumbai", 300], ["/m/0abc", 50]], "subscribedStatus": [["SUBSCRIBED", 30], ["UNSUBSCRIBED", 70]],
                    "deviceType": [["MOBILE", 90], ["DESKTOP", 10]], "video": [["a", 500, 130, 40.0]]}[dims]
            return R({"rows": rows})
        raise AssertionError(url)
s = S()
ch = channel.fetch_my_channel(s); assert ch["subscribers"] == 5000 and ch["uploads"] == "UU1"
vids = channel.fetch_latest_videos(s, "UU1", 20); assert [v["id"] for v in vids] == ["a", "b", "c"] and vids[0]["engagement_pct"] == 6.0 and vids[0]["duration_s"] == 605
cs, skipped = channel.fetch_channel_comments(s, vids, 50)
assert len(cs) == 5 and skipped == ["Tb"] and all(c.video_id == "a" for c in cs)
# comments are read with the API key (OAuth read-only scope is refused by the comment endpoints)
class KeyS:
    seen = []
    def get(self, url, params, timeout):
        KeyS.seen.append(params.get("key"))
        return R({"items": [{"snippet": {"totalReplyCount": 0, "topLevelComment": {"id": "k1", "snippet": {"textOriginal": "nice", "likeCount": 1}}}}]})
orig_session = channel.requests.Session
channel.requests.Session = KeyS
cs2, _ = channel.fetch_channel_comments(s, vids[:1], 50, api_key="APIKEY")
channel.requests.Session = orig_session
assert len(cs2) == 1 and KeyS.seen == ["APIKEY"]
# every video failing shows the real error instead of "no comments"
class Deny:
    def get(self, url, params, timeout):
        return R({"error": {"message": "Request had insufficient authentication scopes.", "errors": [{"reason": "insufficientPermissions"}]}}, 403)
try:
    channel.fetch_channel_comments(Deny(), vids[:2], 50); assert False
except channel.YouTubeError as e:
    assert "insufficient" in str(e), e
a = channel.fetch_analytics(s, ["a", "b"])
assert not a["errors"], a["errors"]
assert a["demographics"]["age"] == {"18–24": 80.0, "65+": 20.0} and a["countries"][0]["pct"] == 90.0 and a["per_video"]["a"]["avg_view_pct"] == 40.0
assert [c["city"] for c in a["cities"]] == ["Mumbai"]
assert channel.channel_stats(vids)["avg_views_per_video"] == 1000
print("youtube + analytics parsing ok")

# --- Claude request (mocked) with the sample channel
sent = {}
canned = (ROOT / "sample" / "channel_profile.json").read_text()
def handler(req):
    sent["body"] = json.loads(req.content)
    return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": canned}], "stop_reason": "end_turn", "stop_sequence": None,
        "usage": {"input_tokens": 9000, "output_tokens": 3000}})
client = anthropic.Anthropic(api_key="t", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
comments = [Comment(**c) for c in data["comments"]]
prof, lookup, usage = channel_analyze.analyze_channel(data["channel"], data["videos"], comments, data["analytics"], client=client)
user = sent["body"]["messages"][0]["content"]
assert '"v": "v1"' in user and "paid_promotion_label" in user and "Top cities" in user and "Viewer age" in user and "Top countries" in user and sent["body"]["fallbacks"] == "default"
assert len(prof.brand_fit) == 5 and usage["input_tokens"] == 9000
html = render_channel_html(data["channel"], data["videos"], prof, lookup, data["analytics"], usage)
assert "Why the latest videos" in html and "<script" not in html and "Past sponsors" in html and "Mumbai" in html
assert "Don&#x27;t buy a smartwatch" in html.split("Past sponsors")[1][:600]
pdf = render_channel_pdf(data["channel"], data["videos"], prof, lookup, data["analytics"], usage)
pdf2 = render_channel_pdf(data["channel"], data["videos"], prof, lookup, None, None)  # no analytics
assert pdf[:4] == b"%PDF" and pdf2[:4] == b"%PDF"
print("claude request + html + pdf ok")

# --- storage: record contents and the REST calls (fake requests)
from yt_feedback import storage
rec = storage.build_record(data["channel"], data["videos"], data["analytics"], prof.model_dump(), len(comments), usage,
                           "English", stats=channel.channel_stats(data["videos"]), contact_email="biz@example.com")
card = rec["card"]
assert card["channel"]["niche"] == "Budget tech reviews" and card["channel"]["contact_email"] == "biz@example.com"
assert card["audience"]["top_cities"][0]["city"] == "Mumbai" and card["past_sponsors"][0] == "FitPulse"
assert card["engagement"]["avg_views_per_video"] > 0 and card["engagement"]["uploads_per_month"]
blob = json.dumps(rec, ensure_ascii=False)
assert rec["channel_id"] == data["channel"]["id"] and rec["positive_pct"] == 68 and rec["comments_analyzed"] == 28
assert not any(c["text"] in blob for c in data["comments"]), "viewer comment text must not be stored"
assert "access_token" not in blob
db_calls = []
class DBResp:
    def __init__(s, body="[]", code=201): s.status_code = code; s.text = body
    def json(s): return json.loads(s.text)
def fake_request(method, url, params=None, json=None, headers=None, timeout=None):
    db_calls.append((method, url, params, json, headers))
    return DBResp("[]" if method == "GET" else "", 200)
storage.requests.request = fake_request
st_store = storage.Store("https://p.supabase.co", "svc")
st_store.save(rec); st_store.history("UC1"); st_store.delete_channel("UC1")
assert [(c[0], c[1].rsplit("/", 1)[1]) for c in db_calls] == [
    ("POST", "channel_reports"), ("POST", "report_trends"), ("DELETE", "channel_reports"), ("GET", "channel_reports"),
    ("DELETE", "channel_reports"), ("DELETE", "report_trends"), ("DELETE", "creators")]
trend = db_calls[1][3]
assert trend["positive_pct"] == 68 and "subscribers" not in trend and "analytics" not in trend
assert db_calls[0][1] == "https://p.supabase.co/rest/v1/channel_reports" and db_calls[0][4]["apikey"] == "svc"
assert db_calls[2][2]["created_at"].startswith("lt.") and db_calls[4][2] == {"channel_id": "eq.UC1"}
assert "Authorization" not in storage.Store("https://p", "sb_secret_abc").headers  # new Supabase keys: apikey only
assert storage.Store("https://p", "eyJhbGci.x.y").headers["Authorization"] == "Bearer eyJhbGci.x.y"
assert [channel.gender_label(g) for g in ("male", "female", "user_specified", "genderUserSpecified")] == ["Male", "Female", "Self-described", "Self-described"]
print("storage ok")

# --- privacy page is public (no password)
from streamlit.testing.v1 import AppTest
os.environ["APP_PASSWORD"] = "secret"
pt = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
pt.query_params["page"] = "privacy"
pt.run()
assert not pt.exception and "YouTube Terms of Service" in " ".join(m.value for m in pt.markdown)
del os.environ["APP_PASSWORD"]
print("privacy page ok")

# --- the app, signed in (everything external faked)
from streamlit.testing.v1 import AppTest
channel.fetch_my_channel = lambda sess: ch
at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
at.session_state["google_token"] = {"access_token": "t", "expires_at": time.time() + 3000}
at.session_state["mode"] = "My whole channel"
at.run()
assert not at.exception, at.exception
txt = " ".join(m.value for m in at.markdown) + " ".join(x.value for x in at.success)
assert "Signed in as **Demo**" in txt and "latest 20 videos" in txt, txt
assert any(b.label == "Get my channel report" for b in at.button), [b.label for b in at.button]
print("app signed-in view ok")

# --- click "Get my channel report" with YouTube and Claude faked; it is saved to the (fake) database
os.environ["ANTHROPIC_API_KEY"] = "test"
os.environ["SUPABASE_URL"] = "https://p.supabase.co"; os.environ["SUPABASE_SERVICE_KEY"] = "svc"
os.environ["TOKEN_KEY"] = K
at.session_state["google_token"] = {"access_token": "t", "refresh_token": "1//r", "expires_at": time.time() + 3000}
db_calls.clear()
channel.fetch_latest_videos = lambda sess, up, n: [dict(v) for v in data["videos"]]
channel.fetch_channel_comments = lambda sess, v, m, progress=None, api_key="": (comments, [])
channel.fetch_analytics = lambda sess, ids: data["analytics"]
channel_analyze.analyze_channel = lambda c, v, cm, a, language="English": (prof, lookup, usage)
next(b for b in at.button if b.label == "Get my channel report").click().run()
assert not at.exception, at.exception
assert at.session_state["channel_result"]["profile"]["headline"] == prof.headline
assert any(c[0] == "POST" and c[3]["channel_id"] == "UC1" for c in db_calls), db_calls
saved_creator = next(c[3] for c in db_calls if c[1].endswith("/creators") and c[0] == "POST")
assert saved_creator["refresh_token_enc"] != "1//r" and secure.decrypt(saved_creator["refresh_token_enc"], K) == "1//r"
print("app channel report run + save + encrypted refresh key ok")

# --- monthly refresh job: one creator refreshes, one has revoked access (data deleted)
import importlib.util
spec = importlib.util.spec_from_file_location("refresh_reports", ROOT / "scripts" / "refresh_reports.py")
job = importlib.util.module_from_spec(spec); spec.loader.exec_module(job)
creators = [{"channel_id": "UC1", "channel_title": "Demo", "refresh_token_enc": secure.encrypt("good", K), "per_video": 50, "language": "English"},
            {"channel_id": "UC2", "channel_title": "Gone", "refresh_token_enc": secure.encrypt("revoked", K)}]
def fake_refresh(rt, cid, cs):
    if rt == "revoked": raise google_auth.AuthError("invalid_grant")
    return {"access_token": "new", "expires_at": time.time() + 3000}
job.google_auth.refresh_access_token = fake_refresh
job.run_channel_report = lambda sess, **kw: ({}, {**rec, "channel_id": "UC1"})
db_calls.clear()
def fake_request2(method, url, params=None, json=None, headers=None, timeout=None):
    db_calls.append((method, url, params, json, headers))
    if method == "GET" and url.endswith("/creators"):
        return DBResp(json_mod.dumps(creators), 200)
    return DBResp("[]" if method == "GET" else "", 200)
import json as json_mod
storage.requests.request = fake_request2
for k, v in {"GOOGLE_CLIENT_ID": "c", "GOOGLE_CLIENT_SECRET": "s"}.items(): os.environ[k] = v
assert job.main() == 0
ops = [(c[0], c[1].rsplit("/", 1)[1], (c[2] or {}).get("channel_id")) for c in db_calls]
assert ("DELETE", "creators", "eq.UC2") in ops and ("PATCH", "creators", "eq.UC1") in ops and ("POST", "channel_reports", None) in ops, ops
assert ("DELETE", "creators", "eq.UC1") not in ops
print("refresh job ok")
print("ALL OK")

