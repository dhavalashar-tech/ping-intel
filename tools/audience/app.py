"""Web page version: paste a YouTube link (or sign in for a whole-channel report), get the audience report.

Run locally:   streamlit run app.py
Hosted:        Streamlit Community Cloud (see SETUP_WEB.md)
"""
from __future__ import annotations

import hmac
import itertools
import random
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
import json
import os
from pathlib import Path

import anthropic
import streamlit as st

from yt_feedback import google_auth
from yt_feedback.analyze import FeedbackReport, analyze_comments
from yt_feedback.channel import fetch_my_channel
from yt_feedback.channel_analyze import ChannelProfile
from yt_feedback.channel_pdf import render_channel_pdf
from yt_feedback.channel_report import render_channel_html
from yt_feedback.costs import YOUTUBE_DAILY_UNITS, cost_row, summarize
from yt_feedback.payments import ACCESS, LINK_MINUTES, NOT_STARTED, PaymentError, Razorpay, fee_inr
from yt_feedback.pipeline import CHANNEL_VIDEOS, run_channel_report
from yt_feedback.secure import SecureError, decrypt, encrypt
from yt_feedback.storage import RETENTION_DAYS, Store, StorageError
from yt_feedback.pdf_report import render_pdf
from yt_feedback.report import render_html
from yt_feedback.youtube import Comment, YouTubeError, extract_video_id, fetch_comments, fetch_video_info

HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "sample"



from suite_config import tool_secret

def secret(name: str) -> str:
    return "off" if name == "PAYWALL" else tool_secret("audience", name)


# Make the Anthropic SDK see the key whether it came from Streamlit secrets or the environment.
if secret("ANTHROPIC_API_KEY"):
    os.environ["ANTHROPIC_API_KEY"] = secret("ANTHROPIC_API_KEY")


def password_ok(title: bool = True) -> bool:
    """If APP_PASSWORD is set, ask for it once per browser session so strangers can't spend your credits."""
    pw = secret("APP_PASSWORD")
    if not pw or st.session_state.get("audience_authed"):
        return True
    if title:
        st.title("Audience Voice")
    else:
        st.caption("The one-video tool is for the Ping team. Creators: choose “My whole channel”.")
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered, pw):
            st.session_state.audience_authed = True
            st.rerun()
        st.error("That password is not right.")
    return False


@st.cache_data(ttl=3600, show_spinner=False)
def get_comments(video_id: str, max_comments: int, order: str, yt_key: str):
    video = fetch_video_info(video_id, yt_key)
    comments = fetch_comments(video_id, yt_key, max_comments=max_comments, order=order)
    return video, [c.to_dict() for c in comments]


@st.cache_data(ttl=3600, show_spinner=False)
def get_analysis(video: dict, comments: list[dict], language: str):
    report, lookup, usage = analyze_comments(video, [Comment(**c) for c in comments], language=language)
    return report.model_dump(), {k: v.to_dict() for k, v in lookup.items()}, usage


def show_report(video: dict, report: FeedbackReport, lookup: dict[str, Comment], usage: dict | None):
    html = render_html(video, report, lookup, usage)
    slug = re.sub(r"[^a-z0-9]+", "-", (video.get("title") or video["id"]).lower()).strip("-")[:60] or video["id"]
    try:
        pdf = render_pdf(video, report, lookup, usage)
        st.download_button("⬇ Download PDF report", pdf, file_name=f"audience-voice-{slug}.pdf",
                           mime="application/pdf", type="primary")
    except Exception as e:  # the on-page report still works if the PDF can't be built
        st.warning(f"The PDF couldn't be made this time ({e}). The report below is still complete.")
    st.iframe(html, height="content")  # all comment and AI text is HTML-escaped in render_html
    c1, c2 = st.columns(2)
    c1.download_button("Download web version (HTML)", html, file_name=f"audience-voice-{slug}.html", mime="text/html")
    c2.download_button("Download raw data (JSON)", report.model_dump_json(indent=2),
                       file_name=f"audience-voice-{slug}.json", mime="application/json")



# ---------------- The fun bit: what creators see while their report is cooking ----------------

CHANNEL_LINES = [
    "🔥 Cooking up your piping hot report...",
    "👀 Reading what your fans really think...",
    "💌 Sorting the love notes from the hot takes...",
    "🛍️ Spotting the brands your audience can't stop talking about...",
    "🎯 Matching your audience with sponsors who'd love them...",
    "🧠 Finding the topics your viewers keep coming back to...",
    "📈 Working out which videos hit hardest...",
    "🌶️ Adding a pinch of spice to the insights...",
    "✍️ Writing your sponsor pitch...",
    "🛡️ Running a quick brand-safety check...",
    "🧁 Frosting the charts...",
    "🍽️ Almost plated. Adding the final garnish...",
]
VIDEO_LINES = [
    "🔥 Cooking up your piping hot report...",
    "👀 Reading every comment so you don't have to...",
    "💌 Sorting the love notes from the hot takes...",
    "❓ Rounding up the questions your viewers keep asking...",
    "💡 Hunting for your next video idea...",
    "🙋 Collecting what your audience wants more of...",
    "🧯 Finding the complaints before they go viral...",
    "🍽️ Almost plated. Adding the final garnish...",
]


def cooking(fn, lines: list[str], expected_s: float, title: str = "Ping is cooking your report"):
    """Run the slow AI step in the background while showing a rotating fun line and a progress bar
    that eases towards the end. Errors from `fn` are raised here as usual."""
    first, rest = lines[0], lines[1:]
    order = itertools.cycle([first] + random.sample(rest, len(rest)))
    box = st.empty()
    bar = st.progress(0.0)
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(fn)
        line, shown_at = next(order), 0.0
        while not job.done():
            t = time.monotonic() - start
            if t - shown_at >= 3.5:
                line, shown_at = next(order), t
            box.markdown(f"**{title}** · {line}")
            # Eases towards 95% around the expected time, then crawls: never sits still, never "done" early.
            bar.progress(min(0.97, 0.95 * (1 - 0.5 ** (t / (expected_s / 2.5)))), text=f"{int(t)}s")
            time.sleep(0.5)
        result = job.result()
    box.markdown(f"**{title}** · ✅ Served hot! Here it is.")
    bar.progress(1.0, text="Done")
    return result


LANGUAGES = ["English", "Hindi", "Gujarati", "Marathi", "Tamil", "Spanish"]


def video_mode(yt_key: str, ai_key: str):
    st.caption("Paste a YouTube video link to see what its viewers are talking about.")

    with st.form("go"):
        url = st.text_input("YouTube video link", placeholder="https://www.youtube.com/watch?v=...")
        col1, col2, col3 = st.columns(3)
        max_comments = col1.select_slider("Comments to read", options=[100, 250, 500, 1000, 2000], value=500)
        order = col2.selectbox("Which comments", ["Top comments", "Newest first"])
        language = col3.selectbox("Report language", LANGUAGES)
        go = st.form_submit_button("Analyze comments", type="primary")
    demo = st.button("See an example report (no keys needed)")

    if demo:
        data = json.loads((SAMPLE / "comments.json").read_text())
        comments = [Comment(**c) for c in data["comments"]]
        report = FeedbackReport.model_validate_json((SAMPLE / "analysis.json").read_text())
        st.info("Example only: made-up comments on a made-up video.")
        show_report(data["video"], report, {f"c{i}": c for i, c in enumerate(comments, 1)}, None)

    elif go:
        missing = [n for n, v in [("YouTube key", yt_key), ("Anthropic key", ai_key)] if not v]
        if missing:
            st.error(f"The app is missing its {' and '.join(missing)}. Add them in the app's Secrets settings (see the setup guide).")
            st.stop()
        try:
            video_id = extract_video_id(url)
        except ValueError:
            st.error("That doesn't look like a YouTube video link. Copy the link from the video's Share button and try again.")
            st.stop()
        try:
            with st.spinner("Reading comments from YouTube..."):
                video, raw = get_comments(video_id, max_comments, "time" if order == "Newest first" else "relevance", yt_key)
        except YouTubeError as e:
            st.error(str(e))
            st.stop()
        if not raw:
            st.warning("This video has no comments yet.")
            st.stop()
        try:
            rep, lk, usage = cooking(lambda: get_analysis(video, raw, language), VIDEO_LINES, expected_s=45)
        except anthropic.AuthenticationError:
            st.error("The Anthropic key was not accepted. Check it in the app's Secrets settings.")
            st.stop()
        except anthropic.RateLimitError:
            st.error("Our report kitchen is busy right now. Wait a minute and try again.")
            st.stop()
        except (anthropic.APIError, RuntimeError) as e:
            st.error(f"The analysis didn't finish: {e}")
            st.stop()
        log_once(f"video:{video_id}:{max_comments}:{order}:{language}",
                 cost_row("video", usage, youtube_units=1 + -(-len(raw) // 100), comments=len(raw)))
        show_report(video, FeedbackReport.model_validate(rep), {k: Comment(**v) for k, v in lk.items()}, usage)


# ---------------- Settings for the paywall and the cost log (all in Streamlit Secrets) ----------------

def setting_num(name: str, default: float) -> float:
    try:
        return float(secret(name) or default)
    except ValueError:
        return default


def report_price() -> int:
    """Monthly plan price in rupees. Change MONTHLY_PRICE_INR in Secrets to change it (existing
    subscribers keep the price they signed up at; new sign-ups get the new one)."""
    return int(setting_num("MONTHLY_PRICE_INR", 499))


def reports_per_month() -> int:
    """Full channel reports included in the monthly plan."""
    return int(setting_num("REPORTS_PER_MONTH", 4))


def free_previews() -> int:
    """Free previews each channel gets per 30 days before it has to pay first."""
    return int(setting_num("FREE_PREVIEWS_PER_MONTH", 1))


def razorpay() -> Razorpay | None:
    kid, ksecret = secret("RAZORPAY_KEY_ID"), secret("RAZORPAY_KEY_SECRET")
    return Razorpay(kid, ksecret) if kid and ksecret else None


def paywall_on() -> bool:
    return razorpay() is not None and secret("PAYWALL").lower() not in ("off", "false", "0", "no")


def log_once(key: str, row: dict) -> None:
    """Write one row to the cost log, once per report (Streamlit re-runs the page often)."""
    done = st.session_state.setdefault("cost_logged", set())
    store = get_store()
    if key in done or not store:
        return
    try:
        store.log_cost(row)
        done.add(key)
    except StorageError as e:  # the cost log never blocks a report, but the team should see why it failed
        done.add(key)
        st.warning(f"⚠️ For the Ping team: the cost log couldn't be saved. {e}")


# ---------------- Channel mode: the creator signs in with Google, then asks for their channel report ----------------

def google_config() -> tuple[str, str, str]:
    return secret("GOOGLE_CLIENT_ID"), secret("GOOGLE_CLIENT_SECRET"), secret("GOOGLE_REDIRECT_URI")


def privacy_url() -> str:
    base = secret("PRIVACY_POLICY_URL")
    if base:
        return base
    app_url = secret("GOOGLE_REDIRECT_URI").rstrip("/")
    return f"{app_url}?page=privacy" if app_url else "?page=privacy"


def get_store() -> Store | None:
    url, key = secret("SUPABASE_URL"), secret("SUPABASE_SERVICE_KEY")
    return Store(url, key) if url and key else None


def privacy_page():
    st.markdown((HERE / "PRIVACY.md").read_text())


def handle_google_return():
    """Google sends the creator back to this page with ?code=...&state=... (or ?error=...). Finish sign-in here."""
    qp = st.query_params
    if "error" in qp:
        st.session_state.auth_error = ("Sign-in was cancelled." if qp.get("error") == "access_denied"
                                       else f"Google sign-in failed: {qp.get('error')}")
        st.query_params.clear()
        st.session_state.mode = "My whole channel"
        return
    if "code" not in qp:
        return
    code, state = qp.get("code", ""), qp.get("state", "")
    st.query_params.clear()
    cid, csecret, redirect = google_config()
    if not (cid and csecret and redirect):
        return
    if not google_auth.check_state(csecret, state):
        st.session_state.auth_error = "That sign-in link had expired. Please sign in again."
        return
    try:
        st.session_state.google_token = google_auth.exchange_code(code, cid, csecret, redirect)
        st.session_state.pop("yt_channel", None)
        st.session_state.pop("channel_result", None)
        st.session_state.mode = "My whole channel"
    except google_auth.AuthError as e:
        st.session_state.auth_error = str(e)


def sign_out():
    """Forget the sign-in in this browser. (Google's access token also expires by itself within an hour.)"""
    for k in ("google_token", "yt_channel", "channel_result"):
        st.session_state.pop(k, None)


def delete_and_disconnect(channel_id: str) -> str | None:
    """Delete this creator's stored reports and revoke the app's Google access. Returns an error message, if any."""
    err = None
    store = get_store()
    if store:
        try:
            creator = store.get_creator(channel_id)
            if creator and secret("TOKEN_KEY"):
                try:  # also cancel the stored refresh key with Google
                    google_auth.revoke({"refresh_token": decrypt(creator["refresh_token_enc"], secret("TOKEN_KEY"))})
                except SecureError:
                    pass
            store.delete_channel(channel_id)
        except StorageError as e:
            err = f"We couldn't delete your stored data just now ({e}). Please try again or contact us."
    tok = st.session_state.get("google_token")
    if tok and not err:
        google_auth.revoke(tok)
    if not err:
        sign_out()
    return err


# ---------------- Paywall: a monthly plan (Razorpay subscription) ----------------

PLAN_CHECK_SECONDS = 300  # ask Razorpay again after this long


def _ts(v) -> str | None:
    """Razorpay gives times as Unix seconds; the database wants ISO dates."""
    return datetime.fromtimestamp(int(v), timezone.utc).isoformat() if v else None


def _save_sub_status(sub: dict) -> None:
    store = get_store()
    if store:
        try:
            store.update_subscription(sub["id"], {"status": sub.get("status"), "current_start": _ts(sub.get("current_start")),
                                                  "current_end": _ts(sub.get("current_end"))})
        except StorageError:
            pass


def get_plan(channel_id: str, force: bool = False) -> dict | None:
    """This channel's paid-up monthly plan (Razorpay's subscription details), or None."""
    cache = st.session_state.get("plan_cache")
    now = datetime.now(timezone.utc).timestamp()
    if not force and cache and cache["channel_id"] == channel_id and now - cache["at"] < PLAN_CHECK_SECONDS:
        return cache["sub"]
    rzp, store = razorpay(), get_store()
    ids = list(st.session_state.get("my_subs", []))
    if store:
        try:
            ids += [r["sub_id"] for r in store.channel_subscriptions(channel_id)
                    if r["status"] in ACCESS | NOT_STARTED and r["sub_id"] not in ids]
        except StorageError:
            pass
    found = None
    for sid in ids:
        try:
            sub = rzp.fetch_subscription(sid)
        except PaymentError:
            continue
        _save_sub_status(sub)
        if sub.get("status") in ACCESS:
            found = sub
            break
    st.session_state.plan_cache = {"channel_id": channel_id, "sub": found, "at": now}
    return found


def plan_month(sub: dict) -> tuple[str, str]:
    """(start, end) of the month the creator has paid for, as ISO dates."""
    start = sub.get("current_start") or sub.get("start_at") or sub.get("created_at")
    end = sub.get("current_end") or sub.get("charge_at")
    return _ts(start) or datetime.now(timezone.utc).isoformat(), _ts(end) or ""


def plan_reports_left(channel_id: str, sub: dict) -> int:
    start, _ = plan_month(sub)
    store = get_store()
    used = st.session_state.get("full_reports_this_session", 0)
    if store:
        try:
            used = store.full_reports_since(channel_id, start)
        except StorageError:
            pass
    return max(0, reports_per_month() - used)


def previews_left(channel_id: str) -> int:
    store = get_store()
    if not store:  # no database: one free preview per browser session
        return 0 if st.session_state.get("previewed") else free_previews()
    try:
        return max(0, free_previews() - store.free_previews_used(channel_id))
    except StorageError:
        return 0 if st.session_state.get("previewed") else free_previews()


def unlock_current_report() -> None:
    """The creator just started the plan while a free preview is on screen: unlock it (it counts as
    one of this month's reports)."""
    res = st.session_state.get("channel_result")
    if res and not res.get("unlocked"):
        res["unlocked"] = True
        st.session_state.full_reports_this_session = st.session_state.get("full_reports_this_session", 0) + 1
        store = get_store()
        if store and res.get("report_ref"):
            try:
                store.mark_cost_paid(res["report_ref"])
            except StorageError:
                pass


def nice_date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%-d %b %Y")
    except (TypeError, ValueError):
        return "next month"


@st.fragment(run_every=4)
def watch_signup(sub_id: str, channel_id: str, started: float):
    """Checks with Razorpay every few seconds while the creator signs up in the other tab."""
    if datetime.now(timezone.utc).timestamp() - started > LINK_MINUTES * 60:
        st.caption("This sign-up link has expired. Refresh the page to get a new one.")
        return
    try:
        sub = razorpay().fetch_subscription(sub_id)
    except PaymentError as e:
        st.caption(f"Checking your payment... ({e})")
        return
    if sub.get("status") in ACCESS:
        _save_sub_status(sub)
        st.session_state.plan_cache = {"channel_id": channel_id, "sub": sub,
                                       "at": datetime.now(timezone.utc).timestamp()}
        st.session_state.pop("signup", None)
        st.rerun()
    st.caption("Waiting for your payment... this page updates by itself once it's done.")


def subscribe_box(ch: dict):
    """The 'Start monthly plan' button. Opens Razorpay's page (UPI AutoPay, cards, netbanking) in a new tab."""
    rzp, price, n = razorpay(), report_price(), reports_per_month()
    link = st.session_state.get("signup")
    if not link or link.get("channel_id") != ch["id"]:
        try:
            sub = rzp.create_subscription(rzp.monthly_plan(price), ch["id"], ch["title"])
        except PaymentError as e:
            st.error(f"Payments aren't working right now ({e}). Please try again in a few minutes.")
            return
        link = {"id": sub["id"], "url": sub["short_url"], "channel_id": ch["id"],
                "started": datetime.now(timezone.utc).timestamp()}
        st.session_state.signup = link
        st.session_state.setdefault("my_subs", []).append(sub["id"])
        store = get_store()
        if store:
            try:
                store.add_subscription({"sub_id": sub["id"], "plan_id": sub.get("plan_id"), "channel_id": ch["id"],
                                        "channel_title": ch["title"], "amount_inr": price,
                                        "status": sub.get("status", "created"), "test_mode": rzp.test_mode})
            except StorageError:
                pass
    st.link_button(f"Start the monthly plan: ₹{price:,} a month", link["url"], type="primary")
    st.caption(f"Includes {n} full reports with PDF every month. Secure payment by Razorpay (UPI AutoPay, cards "
               "or netbanking), renewed automatically each month. Cancel any time here. Opens in a new tab; "
               "come back here after paying." + (" **Test mode: no real money is taken.**" if rzp.test_mode else ""))
    watch_signup(link["id"], ch["id"], link["started"])
    if st.button("I've paid: check now"):
        if get_plan(ch["id"], force=True):
            st.session_state.pop("signup", None)
            st.rerun()
        st.info("We haven't received the payment yet. If you just paid, wait a few seconds and try again.")


def plan_box(ch: dict, sub: dict, left: int):
    _, end = plan_month(sub)
    with st.expander("Your monthly plan"):
        st.markdown(f"**₹{(int(sub['plan_amount']) // 100 if sub.get('plan_amount') else report_price()):,} a month** · {left} of {reports_per_month()} "
                    f"full reports left this month · renews on {nice_date(end)}")
        if sub.get("status") == "pending":
            st.warning("This month's payment didn't go through. Razorpay will try again; check your UPI or card.")
        if sub.get("ended_at") or sub.get("has_scheduled_changes") or sub.get("cancel_at_cycle_end"):
            st.caption("Cancelled: it won't renew. You keep your reports until the end of this month.")
        elif st.checkbox("I want to cancel my plan"):
            if st.button("Cancel my plan (keeps working until the end of this month)"):
                try:
                    razorpay().cancel(sub["id"])
                    get_plan(ch["id"], force=True)
                    st.success("Your plan is cancelled. It won't renew, and you keep your reports until "
                               f"{nice_date(end)}.")
                except PaymentError as e:
                    st.error(f"Couldn't cancel just now ({e}). Please try again or contact us.")


def show_preview(res: dict):
    """The free part of a channel report: the headline, mood and top interests. No downloads."""
    profile = ChannelProfile.model_validate(res["profile"])
    s = profile.sentiment
    st.subheader("Free preview")
    st.markdown(f"**{profile.headline}**")
    st.write(profile.summary)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Niche", profile.niche)
    c2.metric("Positive", f"{s.positive_pct}%")
    c3.metric("Neutral", f"{s.neutral_pct}%")
    c4.metric("Negative", f"{s.negative_pct}%")
    st.caption(s.mood)
    st.markdown("**What your audience cares about most**")
    for i in profile.interests[:3]:
        st.markdown(f"- **{i.name}** (about {i.share_pct}% of comments)")
    st.info(
        f"**Unlock the full report** with the monthly plan (₹{report_price():,} a month, "
        f"{reports_per_month()} full reports every month) to get: "
        f"all {len(profile.interests)} audience interests with your viewers' own words, "
        f"{len(profile.brand_fit)} best-fit sponsor categories with example brands, "
        f"{len(profile.brand_mentions)} brands your viewers mention, past sponsors, brand safety rating, "
        "a ready-to-send sponsor pitch, what works on your channel and next steps, "
        "plus the brand-ready **PDF** to send to sponsors."
    )


def costs_page():
    """For the Ping team: what reports really cost to make, and what's left from each sale."""
    st.title("Audience Voice: running costs")
    if not secret("APP_PASSWORD"):
        st.error("Set APP_PASSWORD in Secrets to open this page.")
        return
    if not password_ok():
        return
    store = get_store()
    if not store:
        st.warning("The cost log needs the database (SUPABASE_URL and SUPABASE_SERVICE_KEY in Secrets).")
        return
    days = st.selectbox("Period", [7, 30, 90, 365], index=1, format_func=lambda d: f"Last {d} days")
    usd_inr = setting_num("USD_TO_INR", 88)
    try:
        rows = store.costs(days)
        recent = store.costs(30)
        subs = store.all_subscriptions()
    except StorageError as e:
        st.error(f"Couldn't read the cost log ({e}). Did you run the new part of db/schema.sql in Supabase?")
        return
    live = [x for x in subs if x["status"] in ACCESS and not x.get("test_mode")]
    test_live = [x for x in subs if x["status"] in ACCESS and x.get("test_mode")]
    first = [r for r in rows if r["kind"] == "channel"]
    ch_sum = summarize(first)
    if ch_sum["count"]:
        avg_inr = ch_sum["avg_usd"] * usd_inr
        price, n = report_price(), reports_per_month()
        fee = fee_inr(price, setting_num("RAZORPAY_FEE_PCT", 2.36))
        # How many full reports a paying channel actually runs in 30 days, on average
        paid_recent = [r for r in recent if r["kind"] == "channel" and r.get("paid")]
        payers = {r["channel_id"] for r in paid_recent} or {None}
        used = min(n, len(paid_recent) / len(payers)) if paid_recent else 1
        n_subs = len(live) or len(test_live) or 1
        previews_cost = sum(float(r["ai_cost_usd"] or 0) for r in recent
                            if r["kind"] == "channel" and r.get("preview") and not r.get("paid")) * usd_inr / n_subs
        st.metric("Average real cost of one channel report", f"₹{avg_inr:,.0f}  (${ch_sum['avg_usd']:.2f})",
                  help=f"Claude AI cost, from the actual tokens used. Rupees at ₹{usd_inr:g} per US$ (USD_TO_INR in Secrets).")
        st.markdown(
            f"Based on **{ch_sum['count']}** channel reports in this period. Cheapest ${ch_sum['min_usd']:.2f}, "
            f"most expensive ${ch_sum['max_usd']:.2f}. On average each read {ch_sum['avg_comments']:,} comments "
            f"and used {ch_sum['avg_youtube_units']:g} of the {YOUTUBE_DAILY_UNITS:,} free daily YouTube units "
            f"(YouTube itself costs nothing)."
        )
        st.markdown(f"**What's left from one ₹{price:,} monthly plan** ({n} reports included, plus the automatic "
                    "monthly refresh if the creator turned it on)")

        def left_row(label, reports):
            ai = avg_inr * reports
            return {"": label, "Plan price ₹": f"{price:,.0f}", "Razorpay fee ₹": f"−{fee:,.0f}",
                    "AI cost ₹": f"−{ai:,.0f}", "Free previews, shared ₹": f"−{previews_cost:,.0f}",
                    "Left for Ping ₹": f"{price - fee - ai - previews_cost:,.0f}"}
        st.table([left_row(f"At today's average use ({used:.1f} reports + refresh)", used + 1),
                  left_row(f"If a creator uses all {n} reports + refresh", n + 1)])
        st.caption("Before income tax and GST on the sale. 'Free previews, shared' is the AI cost of the last 30 days' "
                   "free previews that didn't lead to a plan, divided across paying creators.")
    else:
        st.info("No channel reports logged yet in this period. The average appears here after the first one.")
    st.markdown(f"**Paying creators now:** {len(live)} on the monthly plan, about ₹"
                f"{sum(x['amount_inr'] for x in live):,} a month"
                + (f" (plus {len(test_live)} in test mode, not counted)." if test_live else "."))
    st.markdown("**By kind of report**")
    names = {"channel": "Channel report (creator)", "refresh": "Automatic monthly refresh", "video": "One video"}
    table = []
    for kind, label in names.items():
        sm = summarize([r for r in rows if r["kind"] == kind])
        if sm["count"]:
            table.append({"Kind": label, "Reports": sm["count"], "Average $": sm["avg_usd"],
                          "Average ₹": round(sm["avg_usd"] * usd_inr, 1), "Total $": sm["total_usd"],
                          "Avg comments": sm["avg_comments"], "Avg tokens in / out":
                          f"{sm['avg_input_tokens']:,} / {sm['avg_output_tokens']:,}"})
    if table:
        st.dataframe(table, hide_index=True)
    with st.expander("Every report in this period"):
        st.dataframe([{"Date": r["created_at"][:16].replace("T", " "), "Kind": r["kind"], "Paid": r.get("paid"),
                       "Cost $": r["ai_cost_usd"], "Comments": r["comments"], "Videos": r["videos"],
                       "Tokens in": r["input_tokens"], "Tokens out": r["output_tokens"], "Model": r["model"],
                       "YouTube units": r["youtube_units"]} for r in rows], hide_index=True)


WHY_LATEST = ("Brands pay for the audience you have today, not the one you had years ago. Your most recent videos "
              "show who is watching now and what they care about, and they also keep the report fast and low-cost.")


def estimate_cost(n_comments: int) -> float:
    """Rough Claude cost: about 55 input tokens per comment at $4/M, plus ~$0.30 of output and thinking."""
    return 0.30 + n_comments * 55 * 4 / 1_000_000


def show_channel_report(res: dict):
    channel, videos, analytics, usage = res["channel"], res["videos"], res.get("analytics"), res.get("usage")
    profile = ChannelProfile.model_validate(res["profile"])
    lookup = {k: Comment(**v) for k, v in res["lookup"].items()}
    slug = re.sub(r"[^a-z0-9]+", "-", (channel.get("title") or "channel").lower()).strip("-")[:60] or "channel"
    if res.get("skipped"):
        st.caption(f"Skipped {len(res['skipped'])} video(s) whose comments couldn't be read (often comments are turned off).")
    try:
        pdf = render_channel_pdf(channel, videos, profile, lookup, analytics, usage)
        st.download_button("⬇ Download PDF (brand-ready audience profile)", pdf,
                           file_name=f"audience-profile-{slug}.pdf", mime="application/pdf", type="primary")
    except Exception as e:
        st.warning(f"The PDF couldn't be made this time ({e}). The report below is still complete.")
    html = render_channel_html(channel, videos, profile, lookup, analytics, usage)
    st.iframe(html, height="content")
    c1, c2 = st.columns(2)
    c1.download_button("Download web version (HTML)", html, file_name=f"audience-profile-{slug}.html", mime="text/html")
    c2.download_button("Download raw data (JSON)", json.dumps({**res, "lookup": None}, ensure_ascii=False, indent=2),
                       file_name=f"audience-profile-{slug}.json", mime="application/json")


def demo_channel_result() -> dict:
    data = json.loads((SAMPLE / "channel.json").read_text())
    return {
        "channel": data["channel"], "videos": data["videos"], "analytics": data["analytics"], "usage": None,
        "profile": json.loads((SAMPLE / "channel_profile.json").read_text()),
        "lookup": {f"c{i}": c for i, c in enumerate(data["comments"], 1)}, "skipped": [],
    }


def channel_mode(ai_key: str):
    cid, csecret, redirect = google_config()
    token_key = secret("TOKEN_KEY")
    can_refresh = bool(get_store() and token_key)
    if err := st.session_state.pop("auth_error", None):
        st.error(err)

    token = st.session_state.get("google_token")
    if not google_auth.token_valid(token):
        if token:
            st.info("Your sign-in has timed out (Google keeps it for one hour). Please sign in again.")
            st.session_state.pop("google_token", None)
        st.markdown(
            "Get a **brand-ready audience profile** of your whole channel: which videos people engage with most, "
            "the overall mood, what your audience cares about, brands they mention, and a ready-to-send sponsor pitch."
        )
        st.markdown(
            "First, sign in with the Google account that owns your YouTube channel. Google will ask you to allow "
            "**read-only** access to your channel and its YouTube Analytics. We never see your password."
        )
        st.info(
            "**What we keep.** When you make a channel report, Ping Network stores it with your channel's details "
            f"and YouTube Analytics summary so you can see your recent reports. Stored reports are deleted after "
            f"{RETENTION_DAYS} days unless they are refreshed, and you can delete them at any time. We don't store "
            "your password, your Google email, or your viewers' comments. Comment text is sent to Anthropic's Claude AI to write the report. "
            f"[Read the privacy policy]({privacy_url()})."
        )
        agreed = st.checkbox("I agree to the privacy policy and the YouTube Terms of Service "
                             "(https://www.youtube.com/t/terms).")
        keep_fresh = can_refresh and st.checkbox(
            f"Keep my profile up to date: refresh it automatically every {RETENTION_DAYS} days (you can stop any time)",
            value=True,
            help="Google will give the app a read-only key that we store encrypted, so we can update your report "
                 "without you signing in again. Untick to sign in just for today.")
        if not (cid and csecret and redirect):
            st.warning("Google sign-in isn't set up on this app yet. Add GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and "
                       "GOOGLE_REDIRECT_URI in the app's Secrets (see the setup guide).")
        elif not agreed:
            st.caption("Tick the box above to continue to Google sign-in.")
        else:
            url = google_auth.sign_in_url(cid, redirect, google_auth.make_state(csecret), offline=keep_fresh)
            # Streamlit Cloud shows the app inside a sandboxed frame that blocks a link from replacing the page,
            # so a same-tab link does nothing there. A link button opens Google in a new tab, which is allowed;
            # Google then sends the creator back to the app in that tab, already signed in.
            st.link_button("Sign in with Google", url, type="primary")
            st.caption("Google's sign-in opens in a new tab. After you allow access, you'll continue in that tab.")
        if st.button("See an example channel report"):
            st.session_state.channel_result = demo_channel_result()
            st.session_state.channel_demo = True
        if st.session_state.get("channel_demo") and st.session_state.get("channel_result"):
            st.info("Example only: a made-up channel with made-up comments and numbers.")
            show_channel_report(st.session_state.channel_result)
        return

    session = google_auth.authed_session(token)
    if "yt_channel" not in st.session_state:
        try:
            st.session_state.yt_channel = fetch_my_channel(session)
        except YouTubeError as e:
            st.error(str(e))
            if st.button("Sign out"):
                sign_out()
                st.rerun()
            return
    ch = st.session_state.yt_channel
    subs = "hidden" if ch["subscribers"] is None else f"{ch['subscribers']:,}"
    c1, c2 = st.columns([4, 1])
    c1.success(f"Signed in as **{ch['title']}** {ch['handle']} · {subs} subscribers · {ch['video_count']:,} videos")
    if c2.button("Sign out"):
        sign_out()
        st.rerun()

    store = get_store()
    with st.expander("Your stored reports and privacy"):
        if store:
            try:
                rows = store.history(ch["id"])
            except StorageError as e:
                rows = []
                st.caption(f"Couldn't load your past reports ({e}).")
            if rows:
                st.dataframe([{
                    "Date": r["created_at"][:10], "Subscribers": r["subscribers"], "Videos": r["videos_analyzed"],
                    "Comments": r["comments_analyzed"], "Positive %": r["positive_pct"],
                    "Avg engagement %": r["avg_engagement_pct"]} for r in rows], hide_index=True)
            else:
                st.caption("No stored reports yet.")
            try:
                creator = store.get_creator(ch["id"])
            except StorageError:
                creator = None
            if creator:
                st.caption(f"Automatic refresh is ON (last refreshed {creator['last_refreshed_at'][:10]}).")
                if st.button("Stop automatic refresh"):
                    try:
                        google_auth.revoke({"refresh_token": decrypt(creator["refresh_token_enc"], token_key)})
                    except SecureError:
                        pass
                    store.delete_creator(ch["id"])
                    st.success("Automatic refresh stopped. Your stored reports will be deleted after "
                               f"{RETENTION_DAYS} days.")
        st.caption(f"Stored reports are deleted after {RETENTION_DAYS} days unless they are refreshed. "
                   f"[Privacy policy]({privacy_url()})")
        if st.button("Delete my stored data and disconnect"):
            err = delete_and_disconnect(ch["id"])
            if err:
                st.error(err)
            else:
                st.session_state.auth_error = None
                st.success("Done. Your stored reports are deleted and the app no longer has access to your Google account.")
                st.stop()

    paywall = paywall_on()
    sub = get_plan(ch["id"]) if paywall else None
    left = plan_reports_left(ch["id"], sub) if sub else 0
    res = st.session_state.get("channel_result")
    if sub and left and res and not res.get("unlocked", True) and not st.session_state.get("channel_demo"):
        unlock_current_report()  # they just started the plan while the free preview was on screen
        left -= 1
    full_next = not paywall or bool(sub and left)
    free_left = previews_left(ch["id"]) if paywall and not sub else 0
    blocked = paywall and not full_next and not free_left
    if paywall:
        n, price = reports_per_month(), report_price()
        if sub:
            plan_box(ch, sub, left)
            notice = st.empty()  # updated again after a report runs

            def show_allowance(left_now: int):
                if left_now:
                    notice.success(f"Your monthly plan is active: **{left_now} of {n}** full reports left this month.")
                else:
                    notice.info(f"You've used all {n} full reports for this month. Your next ones are ready on "
                                f"{nice_date(plan_month(sub)[1])}.")
            show_allowance(left)
        elif free_left:
            st.info(f"Your first report is a **free preview**. Full reports and the PDF come with the monthly "
                    f"plan: ₹{price:,} a month for {n} reports.")
        else:
            st.info(f"You've used your free preview. Start the monthly plan (₹{price:,} a month, {n} full "
                    "reports with PDF) to get your full report.")

    with st.form("channel"):
        n_videos = CHANNEL_VIDEOS
        st.markdown(f"**Reads your latest {n_videos} videos.** {WHY_LATEST}")
        col1, col2 = st.columns(2)
        per_video = col1.select_slider("Top comments per video", options=[25, 50, 100], value=50)
        language = col2.selectbox("Report language", LANGUAGES)
        contact_email = st.text_input("Business email for brand enquiries (optional)",
                                      placeholder="you@example.com",
                                      help="Shown in your report and stored with it, so brands know how to reach you.")
        st.caption(f"Up to {n_videos * per_video:,} comments · estimated AI cost about "
                   f"${estimate_cost(n_videos * per_video):.2f} · uses about {n_videos + 4} of the 10,000 daily YouTube units")
        go = st.form_submit_button("Get my channel report", type="primary", disabled=blocked)

    preview_on_screen = bool(res and not res.get("unlocked", True) and not st.session_state.get("channel_demo"))
    if blocked and not sub and not preview_on_screen:
        subscribe_box(ch)

    if go and blocked:
        go = False  # the allowance ran out since the page was drawn
    if go:
        st.session_state.channel_demo = False
        if not ai_key:
            st.error("The app is missing its Anthropic key. Add it in the app's Secrets settings.")
            st.stop()
        try:
            with st.status("🔥 Ping is cooking your channel report...", expanded=True) as status:
                bar = st.progress(0.0, text="Gathering comments...")
                result, record = run_channel_report(
                    session, per_video=per_video, language=language, contact_email=contact_email.strip(),
                    channel=ch, say=st.write, api_key=secret("YOUTUBE_API_KEY"),
                    progress=lambda i, n, t: bar.progress(i / n, text=f"Gathering comments {i}/{n}: {t[:60]}"),
                    wait=lambda fn: cooking(fn, CHANNEL_LINES, expected_s=100))
                status.update(label="✅ Your piping hot channel report is ready!", state="complete", expanded=False)
        except YouTubeError as e:
            st.error(str(e))
            st.stop()
        except ValueError as e:
            st.warning(str(e))
            st.stop()
        except anthropic.AuthenticationError:
            st.error("The Anthropic key was not accepted. Check it in the app's Secrets settings.")
            st.stop()
        except anthropic.RateLimitError:
            st.error("Our report kitchen is busy right now. Wait a minute and try again.")
            st.stop()
        except (anthropic.APIError, RuntimeError) as e:
            st.error(f"The analysis didn't finish: {e}")
            st.stop()
        unlocked = full_next
        ref = uuid.uuid4().hex
        result["unlocked"], result["report_ref"] = unlocked, ref
        if paywall and unlocked:
            st.session_state.full_reports_this_session = st.session_state.get("full_reports_this_session", 0) + 1
            show_allowance(left - 1)
        elif paywall:
            st.session_state.previewed = True
        c_ = result.get("cost") or {}
        log_once(ref, cost_row("channel", result.get("usage"), c_.get("youtube_units", 0), c_.get("comments", 0),
                               c_.get("videos", 0), channel_id=ch["id"], paid=unlocked,
                               analytics_calls=c_.get("analytics_calls", 0), report_ref=ref,
                               preview=not unlocked))
        st.session_state.channel_result = result
        if store:
            try:
                store.save(record)
                if st.session_state.get("google_token", {}).get("refresh_token") and token_key:
                    store.upsert_creator({
                        "channel_id": ch["id"], "channel_title": ch["title"],
                        "refresh_token_enc": encrypt(st.session_state.google_token["refresh_token"], token_key),
                        "per_video": per_video, "language": language, "contact_email": contact_email.strip() or None,
                        "last_refreshed_at": datetime.now(timezone.utc).isoformat(), "last_error": None,
                    })
                    st.caption(f"Saved. We'll refresh your report automatically every {RETENTION_DAYS} days.")
                else:
                    st.caption(f"Saved to your stored reports (kept {RETENTION_DAYS} days).")
            except (StorageError, SecureError) as e:
                st.warning(f"⚠️ Your report is ready, but it couldn't be saved to the database. {e}")
        else:
            st.info("Saving is off: SUPABASE_URL and SUPABASE_SERVICE_KEY were not found in the app's Secrets.")

    res = st.session_state.get("channel_result")
    if res and not st.session_state.get("channel_demo"):
        if res.get("unlocked", True):
            show_channel_report(res)
        else:
            show_preview(res)
            if not sub:
                subscribe_box(ch)


if st.query_params.get("page") == "privacy":  # public, no password: Google's review links here
    privacy_page()
    st.stop()

if st.query_params.get("page") == "costs":  # the Ping team's running-costs page (asks for APP_PASSWORD)
    costs_page()
    st.stop()

handle_google_return()  # before the password screen: Google's one-time code expires within minutes

# With the paywall on, creators reach their channel report without the team password (they pay instead);
# the one-video tool stays behind APP_PASSWORD for the Ping team. With it off, the password guards everything.
if paywall_on() or password_ok():
    st.title("Audience Voice")
    mode = st.radio("What do you want to analyze?", ["One video", "My whole channel"], horizontal=True, key="mode",
                    label_visibility="collapsed")
    if mode == "One video":
        if password_ok(title=False):
            video_mode(secret("YOUTUBE_API_KEY"), secret("ANTHROPIC_API_KEY"))
    else:
        channel_mode(secret("ANTHROPIC_API_KEY"))
    st.divider()
    st.caption(f"[Privacy policy]({privacy_url()}) · [YouTube Terms of Service](https://www.youtube.com/t/terms) · "
               "[Google Privacy Policy](http://www.google.com/policies/privacy)")

