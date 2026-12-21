"""Offline checks for the paywall (Razorpay, test mode) and the cost log. Nothing real is called."""
import hashlib, hmac, json, os, sys, time, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
import requests
from yt_feedback import costs, payments, channel, channel_analyze
from yt_feedback.channel_analyze import ChannelProfile
from yt_feedback.youtube import Comment

# --- cost maths
assert costs.ai_cost_usd({"model": "claude-opus-5-5", "input_tokens": 50_000, "output_tokens": 10_000}) == 0.4
assert costs.ai_cost_usd({"model": "claude-opus-4-8", "input_tokens": 1_000_000, "output_tokens": 0}) == 5.0
assert costs.ai_cost_usd({"model": "something-new", "input_tokens": 1_000_000, "output_tokens": 0}) == 4.0
assert costs.ai_cost_usd(None) == 0.0
class G:
    def get(self, url, params=None, timeout=None): return url
    headers = {"x": 1}
cs = costs.CountingSession(G())
cs.get("https://www.googleapis.com/youtube/v3/videos"); cs.get("https://www.googleapis.com/youtube/v3/commentThreads")
cs.get("https://youtubeanalytics.googleapis.com/v2/reports")
assert cs.data_units == 2 and cs.analytics_calls == 1 and cs.headers == {"x": 1}
sm = costs.summarize([{"ai_cost_usd": 0.4, "comments": 900, "input_tokens": 60000, "output_tokens": 9000, "youtube_units": 25},
                      {"ai_cost_usd": 0.6, "comments": 1000, "input_tokens": 70000, "output_tokens": 11000, "youtube_units": 27}])
assert sm["count"] == 2 and sm["avg_usd"] == 0.5 and sm["min_usd"] == 0.4 and sm["avg_comments"] == 950
print("cost maths ok")

# --- Razorpay monthly plan: plan reuse, subscription body, cancel
SECRET = "rzp_secret"
rz = payments.Razorpay("rzp_test_abc", SECRET)
assert rz.test_mode
calls = []
PLANS, SUBS = {}, {}
class Resp:
    def __init__(s, body, code=200): s.status_code = code; s.text = json.dumps(body); s._b = body
    def json(s): return s._b
DB = {"subscriptions": [], "report_costs": [], "channel_reports": [], "report_trends": [], "creators": []}
def razorpay_api(method, path, body, params):
    if path == "plans" and method == "GET":
        return {"items": list(PLANS.values())[params["skip"]:params["skip"] + params["count"]]}
    if path == "plans":
        pid = f"plan_{len(PLANS) + 1}"; PLANS[pid] = {"id": pid, **body}; return PLANS[pid]
    if path == "subscriptions":
        sid = f"sub_{len(SUBS) + 1}"
        SUBS[sid] = {"id": sid, "short_url": f"https://rzp.io/i/{sid}", "status": "created", **body}; return SUBS[sid]
    if path.endswith("/cancel"):
        sid = path.split("/")[1]; SUBS[sid]["has_scheduled_changes"] = True; return SUBS[sid]
    return SUBS[path.split("/")[1]]
def fake_request(method, url, params=None, json=None, headers=None, timeout=None, auth=None):
    calls.append((method, url, params, json))
    if "razorpay.com" in url:
        assert auth == ("rzp_test_abc", SECRET)
        return Resp(razorpay_api(method, url.split("/v1/")[1], json, params))
    table = url.rsplit("/", 1)[1]
    rows = DB[table]
    def match(r):
        for k, v in (params or {}).items():
            if k in ("order", "limit", "select", "on_conflict"): continue
            op, _, val = v.partition(".")
            cur = r.get(k)
            if op == "eq" and str(cur) != val: return False
            if op == "neq" and str(cur) == val: return False
            if op == "is" and val == "null" and cur is not None: return False
            if op == "is" and val == "true" and cur is not True: return False
            if op in ("gte", "lt"): continue
        return True
    if method == "POST":
        rows.append({"created_at": "2026-12-08T10:00:00+00:00", "id": len(rows) + 1, **json}); return Resp("", 201)
    if method == "PATCH":
        for r in rows:
            if match(r): r.update(json)
        return Resp("", 204)
    if method == "DELETE":
        DB[table] = [r for r in rows if not match(r)]; return Resp("", 204)
    return Resp([r for r in rows if match(r)])
requests.request = fake_request

p1 = rz.monthly_plan(499)
assert PLANS[p1]["period"] == "monthly" and PLANS[p1]["interval"] == 1 and PLANS[p1]["item"]["amount"] == 49900
assert rz.monthly_plan(499) == p1, "the same price reuses the plan"
assert rz.monthly_plan(599) != p1, "a new price makes a new plan"
sub = rz.create_subscription(p1, "UC9", "X")
assert calls[-1][3]["plan_id"] == p1 and calls[-1][3]["total_count"] == 120 and calls[-1][3]["notes"]["channel_id"] == "UC9"
rz.cancel(sub["id"]); assert calls[-1][3] == {"cancel_at_cycle_end": 1}
PLANS.clear(); SUBS.clear()
assert payments.fee_inr(499, 2.36) == 11.78
print("razorpay ok")

# --- the app with the paywall on (test keys), YouTube and Claude faked
from streamlit.testing.v1 import AppTest
data = json.load(open(ROOT / "sample" / "channel.json"))
prof = ChannelProfile.model_validate_json((ROOT / "sample" / "channel_profile.json").read_text())
comments = [Comment(**c) for c in data["comments"]]
lookup = {f"c{i}": c for i, c in enumerate(comments, 1)}
usage = {"model": "claude-opus-5-5", "input_tokens": 60_000, "output_tokens": 8_000}
ch = {"id": "UC1", "title": "Demo", "handle": "@demo", "subscribers": 5000, "views": 100, "video_count": 3, "uploads": "UU1"}
channel.fetch_my_channel = lambda sess: ch
def fake_latest(sess, up, n):
    sess.get("https://www.googleapis.com/youtube/v3/videos", params={}, timeout=1)  # counted as 1 unit
    return [dict(v) for v in data["videos"]]
class OK:
    status_code = 200
    def json(self): return {}
class Sess:
    def get(self, *a, **k): return OK()
from yt_feedback import google_auth
google_auth.authed_session = lambda tok: Sess()
channel.fetch_latest_videos = fake_latest
channel.fetch_channel_comments = lambda sess, v, m, progress=None, api_key="": (comments, [])
channel.fetch_analytics = lambda sess, ids: data["analytics"]
channel_analyze.analyze_channel = lambda c, v, cm, a, language="English": (prof, lookup, usage)
os.environ.update({"ANTHROPIC_API_KEY": "t", "SUPABASE_URL": "https://p.supabase.co", "SUPABASE_SERVICE_KEY": "svc",
                   "RAZORPAY_KEY_ID": "rzp_test_abc", "RAZORPAY_KEY_SECRET": SECRET, "APP_PASSWORD": "team",
                   "GOOGLE_REDIRECT_URI": "https://app.example"})

def new_app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.session_state["google_token"] = {"access_token": "t", "expires_at": time.time() + 3000}
    at.session_state["mode"] = "My whole channel"
    return at
def text(at):
    return " ".join([m.value for m in at.markdown] + [x.value for x in at.info] + [x.value for x in at.success]
                    + [x.value for x in at.caption])

def sub_paid(sid, start=None):
    now = int(time.time())
    SUBS[sid].update({"status": "active", "current_start": start or now - 3600, "current_end": now + 29 * 86400,
                      "plan_amount": 49900})

# 1) No password needed for creators; first report is a free preview with no downloads, and a plan button
at = new_app(); at.run()
assert not at.exception, at.exception
assert not any(t.label == "Password" for t in at.text_input), "creators must not need the team password"
assert "free preview" in text(at) and "₹499 a month for 4 reports" in text(at)
next(b for b in at.button if b.label == "Get my channel report").click().run()
assert not at.exception, at.exception
res = at.session_state["channel_result"]
assert "Served hot" in text(at) and "Claude" not in text(at), "fun loading lines, no Claude"
assert res["unlocked"] is False and res["cost"]["youtube_units"] == 2  # 1 counted call + the channel lookup
t = text(at)
assert "Free preview" in " ".join(h.value for h in at.subheader) and "Unlock the full report" in t
assert not at.get("download_button"), "no downloads in the preview"
pay = at.get("link_button")
assert pay and "₹499 a month" in pay[0].proto.label and pay[0].proto.url.startswith("https://rzp.io/")
row = DB["report_costs"][-1]
assert row["kind"] == "channel" and row["paid"] is False and row["preview"] is True and row["ai_cost_usd"] == 0.4
sub_row = DB["subscriptions"][-1]
assert sub_row["status"] == "created" and sub_row["amount_inr"] == 499 and sub_row["test_mode"] is True
sid = sub_row["sub_id"]
print("free preview + plan button ok")

# 2) "I've paid" before paying: still locked
next(b for b in at.button if b.label.startswith("I've paid")).click().run()
assert not at.exception and at.session_state["channel_result"]["unlocked"] is False
# 3) they sign up (Razorpay says active) -> the preview on screen unlocks and counts as 1 of 4
sub_paid(sid)
next(b for b in at.button if b.label.startswith("I've paid")).click().run()
assert not at.exception, at.exception
assert at.session_state["channel_result"]["unlocked"] is True
assert any("Download PDF" in b.proto.label for b in at.get("download_button")), "full report shows the PDF"
assert DB["report_costs"][-1]["paid"] is True and DB["subscriptions"][-1]["status"] == "active"
assert "3 of 4" in text(at), text(at)
print("starting the plan unlocks the preview ok")

# 4) a fresh sign-in finds the plan: 3 more full reports this month, then the button locks
at2 = new_app(); at2.run()
assert not at2.exception, at2.exception
for left in (3, 2, 1):
    assert f"{left} of 4" in text(at2), text(at2)
    next(b for b in at2.button if b.label == "Get my channel report").click().run()
    assert not at2.exception, at2.exception
    assert at2.session_state["channel_result"]["unlocked"] is True and DB["report_costs"][-1]["paid"] is True
assert "used all 4" in text(at2)
at2.run()
assert "used all 4" in text(at2) and next(b for b in at2.button if b.label == "Get my channel report").disabled
# cancel: Razorpay is told to stop at the end of the month
at2.get("expander")  # plan box present
next(c for c in at2.checkbox if c.label.startswith("I want to cancel")).check().run()
next(b for b in at2.button if b.label.startswith("Cancel my plan")).click().run()
assert not at2.exception and SUBS[sid].get("has_scheduled_changes")
print("monthly allowance + cancel ok")

# 5) plan lapses (Razorpay: halted) and the free preview is used: must start the plan first
SUBS[sid]["status"] = "halted"
at3 = new_app(); at3.run()
assert not at3.exception, at3.exception
assert "used your free preview" in text(at3)
assert next(b for b in at3.button if b.label == "Get my channel report").disabled and at3.get("link_button")
print("lapsed plan ok")

# 6) one-video tool still needs the team password; costs page needs it too and shows the average
at4 = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
at4.session_state["mode"] = "One video"; at4.run()
assert any(t.label == "Password" for t in at4.text_input)
cp = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
cp.query_params["page"] = "costs"; cp.run()
assert any(t.label == "Password" for t in cp.text_input) and not cp.get("metric")
cp.session_state["authed"] = True; cp.run()
assert not cp.exception, cp.exception
m = cp.get("metric")[0]
assert "Average real cost" in m.proto.label and "$0.40" in m.proto.body, m.proto.body
assert "What's left from one ₹499 monthly plan" in " ".join(x.value for x in cp.markdown)
assert cp.table, "margin table shown"
print("password gates + costs page ok")

# 7) paywall switched off: everything behaves as before (password first, full report)
os.environ["PAYWALL"] = "off"
at5 = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30); at5.run()
assert any(t.label == "Password" for t in at5.text_input)
print("ALL OK")

