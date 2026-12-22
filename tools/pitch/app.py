"""Ping Pitch

Team adds a channel ID + owner email -> tool creates a private invite link ->
owner opens it, signs in with Google and allows read-only access ->
tool checks the approved channel matches -> team sees the channel's data.

Entry points, decided by the URL:
  /?connect               public page: any creator connects their own channel (no invite needed)
  /?invite=TOKEN          owner landing page for a team invite
  /?code=...&state=...    Google redirect back (state 'self.*' = self sign-up, otherwise an invite token)
  /                       team dashboard (password protected)
A creator who signed in sees only their own channel(s), with the full dashboard and PDF.
"""
import datetime as dt
import json
import hmac
import re
import secrets
import smtplib
import time
import urllib.parse
from email.message import EmailMessage

import pandas as pd
import streamlit as st
from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError

from tools.pitch import db
from tools.pitch import recent
from tools.pitch import advise
from tools.pitch import reach
from tools.pitch import report
from tools.pitch import studio_import
from tools.pitch import theme
from tools.pitch import usp
from tools.pitch import voice
from tools.pitch import google_oauth as go
from tools.pitch import youtube_data as yd

theme.apply()

from suite_config import pitch_config
CFG = pitch_config()
if not CFG.get("APP_BASE_URL") or not CFG.get("TOKEN_ENCRYPTION_KEY") or not CFG.get("google", {}).get("client_id") or not CFG.get("google", {}).get("client_secret") or not (CFG.get("TEAM_PASSWORD") or CFG.get("team_members")):
    st.warning("PING Pitch needs its staging Google OAuth, encryption and team access settings. See README.md before enabling.")
    st.stop()
BASE_URL = CFG["APP_BASE_URL"].rstrip("/")
REDIRECT_URI = BASE_URL          # register exactly this in Google Cloud Console
CLIENT_ID = CFG["google"]["client_id"]
CLIENT_SECRET = CFG["google"]["client_secret"]
CHANNEL_ID_RE = re.compile(r"^UC[\w-]{22}$")

db.init(CFG["TOKEN_ENCRYPTION_KEY"], CFG.get("DB_PATH", "ping_connect.db"))


# ------------------------------------------------------------------ helpers
def creds_for(row):
    return go.make_credentials(
        db.decrypt(row["refresh_token_enc"]), CLIENT_ID, CLIENT_SECRET, row["granted_scopes"].split()
    )


def auth_url_for_invite(inv):
    row = db.get_channel(inv["channel_id"])
    return go.build_auth_url(
        CLIENT_ID, REDIRECT_URI, inv["token"], go.scopes_for(bool(inv["include_revenue"])),
        login_hint=row["owner_email"] if row else None,
    )


def invite_link(token):
    return f"{BASE_URL}?invite={token}"


CONNECT_URL = f"{BASE_URL}?connect"


def _sig(msg):
    return hmac.new(CFG["TOKEN_ENCRYPTION_KEY"].encode(), msg.encode(), "sha256").hexdigest()[:32]


def signup_state():
    """Signed, short-lived OAuth state for self sign-ups (no database row needed)."""
    nonce, ts = secrets.token_urlsafe(9), str(int(time.time()))
    return f"self.{nonce}.{ts}.{_sig(nonce + '.' + ts)}"


def signup_state_ok(state, max_age=3600):
    try:
        _, nonce, ts, sig = state.split(".")
        return hmac.compare_digest(sig, _sig(nonce + "." + ts)) and 0 <= time.time() - int(ts) < max_age
    except Exception:
        return False


def signup_auth_url(include_revenue=False):
    return go.build_auth_url(CLIENT_ID, REDIRECT_URI, signup_state(), go.scopes_for(include_revenue))


def ai_gate(channel_id):
    """Self-serve creators get a daily number of AI analyses per channel; the team is unlimited."""
    if not st.session_state.get("creator") or st.session_state.get("pitch_authed"):
        return
    limit = int(CFG.get("CREATOR_AI_DAILY_LIMIT", 6))
    day = dt.date.today().isoformat()
    if db.ai_used(channel_id, day) >= limit:
        raise ValueError(f"today's limit of {limit} AI analyses for this channel is used up - it resets tomorrow")
    db.ai_add(channel_id, day)


def invite_email(channel_id, link):
    subject = "Ping Network – please connect your YouTube channel"
    body = (
        "Hello,\n\n"
        f"Ping Network would like read-only access to the statistics of your YouTube channel ({channel_id}) "
        "so our team can review its performance with you.\n\n"
        f"Please open this link, sign in with the Google account that owns the channel, and click Allow:\n{link}\n\n"
        "We can only VIEW analytics. We cannot upload, edit, delete or change anything on your channel. "
        "You can remove our access at any time from https://myaccount.google.com/permissions\n\n"
        "The link is valid for 7 days.\n\nRegards,\nPing Network"
    )
    return subject, body


def smtp_configured():
    return "smtp" in CFG and CFG["smtp"].get("user")


def send_email(to, subject, body):
    s = CFG["smtp"]
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f'{s.get("from_name", "Ping Network")} <{s["user"]}>'
    msg["To"] = to
    msg.set_content(body)
    with smtplib.SMTP(s.get("host", "smtp.gmail.com"), int(s.get("port", 587))) as server:
        server.starttls()
        server.login(s["user"], s["password"])
        server.send_message(msg)


def fmt_int(v):
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return "–"


def fmt_secs(v):
    try:
        v = int(v)
        return f"{v // 60}:{v % 60:02d}"
    except (TypeError, ValueError):
        return "–"


# ------------------------------------------------------------------ owner side
def owner_page(token):
    theme.topbar("Secure · Read-only")
    inv = db.get_invite(token)
    if not db.invite_usable(inv):
        st.error("This link has expired or has already been used. Please ask your Ping Network contact for a new one.")
        return
    include_rev = bool(inv["include_revenue"])
    st.markdown("# Connect your YouTube channel to Ping Network")
    theme.hero("Read-only access, removable any time",
               "Ping Network will only <b>view</b> your channel's analytics to prepare brand pitches. "
               "We can't upload, edit, delete, comment or change anything.", "🔒")
    theme.steps([("1 · Continue with Google", "Use the Google account that owns this channel."),
                 ("2 · Pick this channel", "If you manage several channels, choose the one below."),
                 ("3 · Tick all boxes & Allow", "That's it — you can close the page afterwards.")])
    st.markdown(
        f"""
Ping Network is asking for **read-only** access to channel **`{inv['channel_id']}`**.

**What we will see:** views, watch time, subscribers, top videos, traffic sources, audience countries and age/gender
{", and estimated revenue" if include_rev else ""}.

**What we can't do:** upload, edit, delete, comment or change any setting on your channel.

You can remove access any time at [myaccount.google.com/permissions](https://myaccount.google.com/permissions).
"""
    )
    st.link_button("Continue with Google", auth_url_for_invite(inv), type="primary")


def handle_callback(qp):
    theme.topbar("Channel connection")
    token = qp.get("state", "")
    inv = db.get_invite(token)
    if not db.invite_usable(inv):
        st.error("This link has expired or has already been used. Please ask your Ping Network contact for a new one.")
        return

    if "error" in qp:
        st.warning("Access was not granted. If this was a mistake, you can try again.")
        st.link_button("Try again", auth_url_for_invite(inv))
        return

    try:
        tok = go.exchange_code(qp.get("code", ""), CLIENT_ID, CLIENT_SECRET, REDIRECT_URI)
    except Exception as e:
        st.error(f"Google sign-in could not be completed ({e}). Please try again.")
        st.link_button("Try again", auth_url_for_invite(inv))
        return

    granted = tok.get("scope", "").split()
    missing = [s for s in go.REQUIRED_SCOPES if s not in granted]
    if missing or not tok.get("refresh_token"):
        if tok.get("refresh_token"):
            go.revoke(tok["refresh_token"])
        st.error("Some permissions were not ticked. Please try again and tick **all** the boxes on Google's screen.")
        st.link_button("Try again", auth_url_for_invite(inv))
        return

    creds = go.make_credentials(tok["refresh_token"], CLIENT_ID, CLIENT_SECRET, granted, tok.get("access_token"))
    try:
        channels = yd.my_channels(creds)
    except HttpError as e:
        st.error(f"Could not read the channel from YouTube: {e}")
        return

    expected = inv["channel_id"]
    match = next((c for c in channels if c["id"] == expected), None)
    if not match:
        go.revoke(tok["refresh_token"])   # don't keep access to the wrong channel
        found = ", ".join(f'{c["snippet"]["title"]} ({c["id"]})' for c in channels) or "no YouTube channel"
        st.error(
            f"The account you signed in with gave access to **{found}**, not to channel `{expected}`.\n\n"
            "Please try again and choose the account / channel that matches."
        )
        st.link_button("Try again", auth_url_for_invite(inv))
        return

    db.mark_connected(
        expected,
        match["snippet"]["title"],
        match["snippet"].get("thumbnails", {}).get("default", {}).get("url"),
        granted,
        go.email_from_id_token(tok.get("id_token", "")),
        db.encrypt(tok["refresh_token"]),
    )
    db.use_invite(token)
    theme.channel_card(match["snippet"]["title"],
                       match["snippet"].get("thumbnails", {}).get("default", {}).get("url", ""),
                       match["snippet"].get("customUrl", ""), "Read-only access shared with Ping Network")
    st.success(f"✅ **{match['snippet']['title']}** is now connected to Ping Network. You can close this page.")
    if go.YTA_MONETARY not in granted and inv["include_revenue"]:
        st.info("Revenue access was not shared. Ping Network will see views and audience data only.")


# ------------------------------------------------------------------ creators (self-serve)
def connect_page():
    theme.topbar("Free for creators")
    if st.button("← Back", key="connect_back"):
        st.query_params.clear()
        st.rerun()
    st.markdown("# Your channel's brand-ready media kit, free")
    theme.hero("Connect once, get your real numbers in a pitch-ready PDF",
               "See who actually watches you - age, gender, cities and countries - plus watch time, traffic, "
               "your best content, what viewers say in the comments, and a media kit you can send to brands.", "🚀")
    theme.steps([("1 · Continue with Google", "Use the Google account that owns your YouTube channel."),
                 ("2 · Pick your channel", "If you manage several channels, choose the one you want."),
                 ("3 · Tick all boxes & Allow", "Your dashboard opens straight away.")])
    st.markdown(
        """
**Read-only.** Ping Pitch can only *view* your analytics. It can't upload, edit, delete, comment or change
anything on your channel.

**Who sees your data:** you, and Ping Network's team (so we can help you with brand deals). We don't sell it or
share it with anyone else.

**Leave any time:** disconnect from your dashboard, or remove access at
[myaccount.google.com/permissions](https://myaccount.google.com/permissions).
"""
    )
    share_rev = st.checkbox("Also share my revenue data (optional) — lets the report show earnings for brand pitches",
                            value=False, key="rev_opt")
    st.link_button("Continue with Google", signup_auth_url(share_rev), type="primary")
    st.caption("Already connected? Click the same button to sign back in.")


def self_callback(qp):
    theme.topbar("Connecting your channel")
    if not signup_state_ok(qp.get("state", "")):
        st.error("This sign-in link has expired. Please start again.")
        st.link_button("Start again", CONNECT_URL)
        return
    if "error" in qp:
        st.warning("Access was not granted. If this was a mistake, you can try again.")
        st.link_button("Try again", signup_auth_url(), type="primary")
        return
    try:
        tok = go.exchange_code(qp.get("code", ""), CLIENT_ID, CLIENT_SECRET, REDIRECT_URI)
    except Exception as e:
        st.error(f"Google sign-in could not be completed ({e}). Please try again.")
        st.link_button("Try again", signup_auth_url(), type="primary")
        return
    granted = tok.get("scope", "").split()
    if [x for x in go.REQUIRED_SCOPES if x not in granted] or not tok.get("refresh_token"):
        if tok.get("refresh_token"):
            go.revoke(tok["refresh_token"])
        st.error("Some permissions were not ticked. Please try again and tick **all** the boxes on Google's screen.")
        st.link_button("Try again", signup_auth_url(), type="primary")
        return
    creds = go.make_credentials(tok["refresh_token"], CLIENT_ID, CLIENT_SECRET, granted, tok.get("access_token"))
    try:
        channels = yd.my_channels(creds)
    except HttpError as e:
        st.error(f"Could not read your channel from YouTube: {e}")
        return
    if not channels:
        go.revoke(tok["refresh_token"])
        st.error("This Google account has no YouTube channel. Please try again and pick the account (or brand "
                 "account) that owns your channel.")
        st.link_button("Try again", signup_auth_url(), type="primary")
        return
    email = go.email_from_id_token(tok.get("id_token", "")) or ""
    ids = []
    for ch in channels:
        cid = ch["id"]
        if not db.get_channel(cid):                 # keep team-added details if the channel already exists
            db.upsert_channel(cid, email, "Self sign-up", "")
        sn = ch["snippet"]
        db.mark_connected(cid, sn["title"], sn.get("thumbnails", {}).get("default", {}).get("url"), granted, email,
                          db.encrypt(tok["refresh_token"]))
        ids.append(cid)
    load_all.clear()
    st.session_state.creator = {"email": email, "channels": ids}
    st.query_params.clear()
    st.rerun()


def creator_app():
    me = st.session_state.creator
    rows = [r for r in (db.get_channel(c) for c in me["channels"]) if r and r["status"] == "connected"]
    theme.topbar(me.get("email") or "Creator")
    if not rows:
        st.warning("Your channel isn't connected any more. Connect it again to see your dashboard.")
        st.session_state.pop("creator", None)
        st.link_button("Connect again", CONNECT_URL, type="primary")
        return
    labels = {r["channel_title"] or r["channel_id"]: r for r in rows}
    left, right = st.columns([3, 1])
    row = labels[left.selectbox("Your channel", list(labels))] if len(labels) > 1 else rows[0]
    if right.button("Sign out"):
        st.session_state.pop("creator", None)
        st.query_params["connect"] = ""
        st.rerun()
    st.caption("Read-only. Ping Network's team can also see this data to help you with brand deals.")
    dashboard(row)
    st.divider()
    with st.expander("Disconnect my channel"):
        st.write("Removes Ping Pitch's access to your channel and deletes your data from this tool. "
                 "You can connect again any time.")
        if st.button("Disconnect and delete my data", type="secondary"):
            if row.get("refresh_token_enc"):
                go.revoke(db.decrypt(row["refresh_token_enc"]))
            db.delete_channel(row["channel_id"])
            load_all.clear()
            pdf_for.clear()
            me["channels"] = [c for c in me["channels"] if c != row["channel_id"]]
            if not me["channels"]:
                st.session_state.pop("creator", None)
                st.query_params["connect"] = ""
            st.rerun()


# ------------------------------------------------------------------ team side
def home_page():
    """Front door: choose Creators or Ping team."""
    theme.topbar()
    st.markdown("# Ping Pitch")
    st.caption("Real YouTube Analytics, turned into a brand-ready media kit.")
    st.write("")
    c1, c2 = st.columns(2, gap="large")
    with c1:
        with st.container(border=True):
            st.markdown("### 👥  Creators")
            st.write("Connect your YouTube channel and get your own brand-ready media kit — free. "
                     "Real audience, watch time, top content and comment insights, in one PDF.")
            st.write("")
            if st.button("Continue as creator", type="primary", key="go_creator"):
                st.query_params["connect"] = ""
                st.rerun()
    with c2:
        with st.container(border=True):
            st.markdown("### 🏢  Ping team")
            st.write("Ping staff — open the team workspace to add channels, send invites "
                     "and build brand pitches for every creator.")
            st.write("")
            if st.button("Team login", type="primary", key="go_team"):
                st.query_params["team"] = ""
                st.rerun()


def team_login():
    if st.session_state.get("pitch_authed"):
        return True
    theme.topbar("Team")
    if st.button("← Back", key="team_back"):
        st.query_params.clear()
        st.rerun()
    theme.hero("Ping Pitch",
               "Real YouTube Analytics for brand pitches — audience age, gender & cities, watch time, "
               "traffic, revenue and AI comment insights, in one PDF.", "📊")
    try:
        members = dict(CFG["team_members"])
    except Exception:
        members = {}

    if members:
        name = st.selectbox("Your name", ["— select —"] + sorted(members))
        pw = st.text_input("Password", type="password")
        st.caption(f"Are you a creator? [Connect your channel here →]({CONNECT_URL})")
        if pw and name != "— select —":
            if hmac.compare_digest(str(pw), str(members[name])):
                st.session_state.pitch_authed = True
                st.session_state.me = name
                st.rerun()
            else:
                st.error("Wrong name or password")
    else:
        pw = st.text_input("Team password", type="password")
        st.caption(f"Are you a creator? [Connect your channel here →]({CONNECT_URL})")
        if pw:
            if hmac.compare_digest(str(pw), str(CFG["TEAM_PASSWORD"])):
                st.session_state.pitch_authed = True
                st.rerun()
            else:
                st.error("Wrong password")
    return False


def add_channel_tab():
    with st.form("add"):
        st.subheader("Add a channel")
        channel_id = st.text_input("Channel ID", placeholder="UCxxxxxxxxxxxxxxxxxxxxxx").strip()
        owner_email = st.text_input("Channel owner's email").strip()
        note = st.text_input("Note (optional)", placeholder="e.g. Dr Rajat Gupta pitch")
        include_rev = st.checkbox("Also ask for revenue data", value=True)
        submitted = st.form_submit_button("Create invite link", type="primary")

    if submitted:
        if not CHANNEL_ID_RE.match(channel_id):
            st.error("Channel ID should start with UC and be 24 characters (YouTube Studio → Settings → Channel → Advanced settings).")
        elif "@" not in owner_email:
            st.error("Enter a valid owner email.")
        else:
            existing = db.get_channel(channel_id)
            if existing and existing["status"] == "connected":
                st.info("This channel is already connected. Open it from the Channels tab.")
            else:
                db.upsert_channel(channel_id, owner_email, st.session_state.get("me", ""), note)
                token = db.create_invite(channel_id, include_rev)
                st.session_state.last_invite = (channel_id, owner_email, invite_link(token))

    if st.session_state.get("last_invite"):
        channel_id, owner_email, link = st.session_state.last_invite
        subject, body = invite_email(channel_id, link)
        st.success("Invite link created (valid 7 days, single use). Send it to the owner:")
        st.code(link, language=None)
        c1, c2 = st.columns(2)
        mailto = f"mailto:{owner_email}?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"
        c1.link_button("Open in my email app", mailto)
        if smtp_configured() and c2.button("Send email now"):
            try:
                send_email(owner_email, subject, body)
                st.success(f"Email sent to {owner_email}")
            except Exception as e:
                st.error(f"Email failed: {e}")


def last_12_months():
    today = dt.date.today()
    first_this = today.replace(day=1)
    end = (first_this - dt.timedelta(days=1)).replace(day=1)            # first day of last full month
    start = (end.replace(day=1) - dt.timedelta(days=330)).replace(day=1)  # 11 months before that
    return start, end


@st.cache_data(ttl=6 * 3600, show_spinner="Fetching 12-month trend…")
def load_yearly(channel_id):
    """Monthly views / watch time for the last 12 full months (independent of the chosen date range)."""
    row = db.get_channel(channel_id)
    creds = creds_for(row)
    start, end = last_12_months()
    metrics = "views,estimatedMinutesWatched,subscribersGained"
    last_day = (end.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    try:
        df = yd.run_report(creds, start.isoformat(), end.isoformat(), metrics, dimensions="month", sort="month")
    except HttpError:
        df = yd.run_report(creds, start.isoformat(), last_day.isoformat(), metrics, dimensions="month", sort="month")
    if not df.empty:
        df["watch_hours"] = df["estimatedMinutesWatched"] / 60
    return df


@st.cache_data(ttl=3600, show_spinner="Fetching data from YouTube…")
def load_all(channel_id, start, end):
    row = db.get_channel(channel_id)
    creds = creds_for(row)
    s, e = start.isoformat(), end.isoformat()
    out, errors = {}, {}

    def safe(key, fn):
        try:
            out[key] = fn()
        except HttpError as ex:
            errors[key] = str(ex.reason if hasattr(ex, "reason") else ex)
            out[key] = pd.DataFrame()

    info = next((c for c in yd.my_channels(creds) if c["id"] == channel_id), None)  # RefreshError surfaces here
    out["info"] = info
    safe("totals", lambda: yd.run_report(
        creds, s, e, "views,estimatedMinutesWatched,averageViewDuration,subscribersGained,subscribersLost,likes,comments,shares"))
    safe("engaged", lambda: yd.run_report(creds, s, e, "views,engagedViews"))
    safe("subs_split", lambda: yd.run_report(
        creds, s, e, "views,estimatedMinutesWatched,averageViewDuration", dimensions="subscribedStatus"))
    safe("daily", lambda: yd.run_report(
        creds, s, e, "views,estimatedMinutesWatched,subscribersGained,subscribersLost", dimensions="day", sort="day"))
    safe("videos", lambda: yd.run_report(
        creds, s, e, "views,estimatedMinutesWatched,averageViewDuration,likes,subscribersGained",
        dimensions="video", sort="-views", max_results=50))
    safe("formats", lambda: yd.run_report(
        creds, s, e, "views,estimatedMinutesWatched", dimensions="creatorContentType", sort="-views"))
    safe("traffic", lambda: yd.run_report(
        creds, s, e, "views,estimatedMinutesWatched", dimensions="insightTrafficSourceType", sort="-views"))
    safe("geo", lambda: yd.run_report(
        creds, s, e, "views,estimatedMinutesWatched", dimensions="country", sort="-views", max_results=25))
    safe("demo", lambda: yd.run_report(creds, s, e, "viewerPercentage", dimensions="ageGroup,gender"))
    safe("demo_in", lambda: yd.run_report(creds, s, e, "viewerPercentage", dimensions="ageGroup,gender",
                                          filters="country==IN"))
    safe("cities", lambda: yd.run_report(
        creds, s, e, "views,estimatedMinutesWatched,averageViewDuration", dimensions="city,country",
        sort="-views", max_results=25))

    if go.YTA_MONETARY in (row["granted_scopes"] or "").split():
        safe("revenue", lambda: yd.run_report(
            creds, s, e, "estimatedRevenue,estimatedAdRevenue,cpm,playbackBasedCpm,monetizedPlaybacks"))
        safe("revenue_daily", lambda: yd.run_report(
            creds, s, e, "estimatedRevenue", dimensions="day", sort="day"))

    if not out["videos"].empty:
        det = yd.video_details(creds, out["videos"]["video"].tolist())
        out["videos"].insert(1, "title", out["videos"]["video"].map(lambda v: det.get(v, {}).get("title", v)))
        out["videos"].insert(2, "format", out["videos"]["video"].map(lambda v: yd.video_format(det.get(v))))
        out["videos"].insert(3, "length", out["videos"]["video"].map(lambda v: det.get(v, {}).get("seconds")))
    return out, errors


@st.cache_data(ttl=6 * 3600, show_spinner="Fetching impressions and click-through rate…")
def load_reach(channel_id, start, end):
    """(per-video DataFrame with titles, status)."""
    creds = creds_for(db.get_channel(channel_id))
    df, status = reach.fetch(creds, start, end)
    if df is not None and not df.empty:
        top = df.head(50)
        det = yd.video_details(creds, top["video"].tolist())
        df = top.assign(title=top["video"].map(lambda v: det.get(v, {}).get("title", v)))
    return df, status


@st.cache_data(ttl=3 * 3600, show_spinner="Fetching the last 10 uploads…")
def load_recent(channel_id, day):
    """day (today's date) is in the cache key so the list refreshes daily."""
    return recent.performance(creds_for(db.get_channel(channel_id)), channel_id)


@st.cache_data(ttl=86400, show_spinner="Reading comments on the last 10 uploads and asking AI… (1–2 minutes)")
def decode_recent(channel_id, day):
    df = load_recent(channel_id, day)
    if df.empty:
        raise ValueError("No uploads found.")
    row = db.get_channel(channel_id)
    ai_gate(channel_id)
    return recent.decode(creds_for(row), channel_id, row.get("channel_title") or channel_id, df,
                         CFG["ANTHROPIC_API_KEY"], CFG.get("ANTHROPIC_MODEL"), CFG.get("YOUTUBE_API_KEY"))


def usp_week():
    y, w, _ = dt.date.today().isocalendar()
    return f"{y}-W{w:02d}"


@st.cache_data(ttl=86400, show_spinner="Fetching lifetime performance…")
def load_lifetime(channel_id, week):
    row = db.get_channel(channel_id)
    creds = creds_for(row)
    info = next((c for c in yd.my_channels(creds) if c["id"] == channel_id), None)
    return usp.lifetime_data(creds, channel_id, info), info


@st.cache_data(ttl=7 * 86400, show_spinner="Working out the creator's USP… (about 30–60 seconds)")
def usp_for(channel_id, week):
    life, info = load_lifetime(channel_id, week)
    title = (info or {}).get("snippet", {}).get("title", channel_id)
    ai_gate(channel_id)
    return usp.analyse(title, (info or {}).get("statistics", {}), life,
                       CFG["ANTHROPIC_API_KEY"], CFG.get("ANTHROPIC_MODEL"))


def usp_key(channel_id, week):
    return f"usp::{channel_id}::{week}"


def recent_key(channel_id, day):
    return f"recent::{channel_id}::{day}"


VOICE_GROUPS = [("Short", "📱 Shorts"), ("Long-form", "🎬 Long-form videos")]


@st.cache_data(ttl=86400, show_spinner="Reading comments and asking AI… (about 30–60 seconds)")
def voice_for(channel_id, start, end, fmt="All"):
    data, _ = load_all(channel_id, start, end)
    vids = data["videos"]
    label = {"Short": "Shorts", "Long-form": "long-form videos"}.get(fmt, "videos")
    if fmt != "All" and "format" in vids:
        vids = vids[vids["format"] == "Short"] if fmt == "Short" else vids[vids["format"] != "Short"]
    if vids.empty:
        raise ValueError(f"No {label} had views in this period, so there are no comments to read.")
    top = vids.head(10)
    titles = dict(zip(vids["video"], vids["title"] if "title" in vids else vids["video"]))
    creds = creds_for(db.get_channel(channel_id))
    comments, problems = voice.fetch_comments(creds, channel_id, top["video"].tolist(), titles,
                                              allowed_ids=set(vids["video"]),
                                              api_key=CFG.get("YOUTUBE_API_KEY"))
    if not comments:
        why = {"commentsDisabled": "comments are turned off on those videos",
               "channel-wide: commentsDisabled": "comments are turned off channel-wide",
               "forbidden": "YouTube refused access to the comments",
               "insufficientPermissions": "reading comments needs YOUTUBE_API_KEY in the app's Secrets",
               "channel-wide: insufficientPermissions": "reading comments needs YOUTUBE_API_KEY in the app's Secrets",
               "keyInvalid": "YOUTUBE_API_KEY in Secrets is not valid",
               "accessNotConfigured": "YouTube Data API is not enabled for the API key's Google project",
               "quotaExceeded": "today's YouTube API limit for this Google project is used up (resets at 1:30 pm IST)"}
        detail = "; ".join(f"{n}× {why.get(r, r)}" for r, n in problems.items()) or \
            f"the top {label} have no viewer comments yet"
        raise ValueError(f"No viewer comments to read on {label}. Reason: {detail}.")
    title = (data["info"] or {}).get("snippet", {}).get("title", channel_id)
    ctx = f"{title} — {label} only" if fmt != "All" else title
    ai_gate(channel_id)
    result = voice.analyse(comments, ctx, CFG["ANTHROPIC_API_KEY"], CFG.get("ANTHROPIC_MODEL"))
    result["stats"]["skipped_videos"] = sum(problems.values())
    return result


def voices_for(channel_id, start, end):
    """{'Shorts': result, 'Long-form videos': result}, skipping formats that fail."""
    out = {}
    for fmt, label in VOICE_GROUPS:
        try:
            out[label.split(" ", 1)[1]] = voice_for(channel_id, start, end, fmt)
        except Exception:
            pass
    return out


def voice_key(channel_id, start, end):
    return f"voice::{channel_id}::{start}::{end}"


PDF_SECTIONS = ["Summary", "Channel at a glance", "Creator USP (lifetime)", "Performance in this period",
                "Engaged views & loyalty", "New, casual & regular viewers", "Impressions & click-through rate",
                "Revenue", "Daily trends",
                "12-month trend", "Traffic sources", "Top countries", "Top cities", "Audience age & gender",
                "Shorts vs long-form", "Video strategy", "Last 10 uploads", "Audience Voice"]
PDF_DEFAULT = [x for x in PDF_SECTIONS if x != "Revenue"]   # creator earnings are usually not for brands


@st.cache_data(ttl=3600, show_spinner="Building PDF report…")
def pdf_for(channel_id, start, end, voice_json="", sections=tuple(PDF_DEFAULT), prepared_for="", recent_json="",
            usp_json="", mode="pitch", contact_email="", booking_link="", studio_json="", brand_about=""):
    """All arguments are part of the cache key, so the PDF is rebuilt whenever any of them changes."""
    data, _ = load_all(channel_id, start, end)
    data = dict(data)
    if "Creator USP (lifetime)" in sections:
        try:
            data["lifetime"] = load_lifetime(channel_id, usp_week())[0]
            if usp_json:
                data["usp"] = json.loads(usp_json)
        except Exception:
            pass
    if "Last 10 uploads" in sections:
        try:
            data["recent"] = load_recent(channel_id, dt.date.today().isoformat())
            if recent_json:
                data["recent_decode"] = json.loads(recent_json)
        except Exception:
            pass
    if "12-month trend" in sections:
        try:
            data["yearly"] = load_yearly(channel_id)
        except Exception:
            pass
    if studio_json:
        data["studio_viewers"] = json.loads(studio_json)
    if "Impressions & click-through rate" in sections:
        try:
            rdf, _ = load_reach(channel_id, start, end)
            if rdf is not None and not rdf.empty:
                data["reach"] = rdf
        except Exception:
            pass
    if mode == "diagnosis" and "Video strategy" in sections:
        try:
            life = data.get("lifetime") or load_lifetime(channel_id, usp_week())[0]
            data["lifetime"] = life
            rec = data.get("recent")
            if rec is None:
                rec = load_recent(channel_id, dt.date.today().isoformat())
                data["recent"] = rec
            lists = advise.build_lists(life.get("top"), data.get("videos"), rec, start, end)
            if advise.has_data(lists):
                data["strategy_lists"] = lists
                ai_gate(channel_id)
                data["advice"] = advise.analyse(lists, start, end, CFG["ANTHROPIC_API_KEY"],
                                                 CFG.get("ANTHROPIC_MODEL"))
        except Exception:
            pass
    # Diagnosis: whole-report performance summary + key action points (front of the report)
    if mode == "diagnosis":
        try:
            facts = report.report_facts(data, start, end)
            ai_gate(channel_id)
            summ = advise.summarise(facts, start, end, CFG["ANTHROPIC_API_KEY"], CFG.get("ANTHROPIC_MODEL"))
            diag = dict(data.get("diag") or {})
            diag["summary"] = summ.get("summary")
            diag["key_takeaways"] = summ.get("key_takeaways")
            data["diag"] = diag
        except Exception:
            pass
    # Brand Pitch: decode the data against the named brand and give a fit verdict
    if mode == "pitch" and prepared_for.strip():
        try:
            facts = report.report_facts(data, start, end)
            ai_gate(channel_id)
            data["brandfit"] = advise.brand_fit(prepared_for.strip(), brand_about.strip(), facts,
                                                CFG["ANTHROPIC_API_KEY"], CFG.get("ANTHROPIC_MODEL"))
        except Exception:
            pass
    v = json.loads(voice_json) if voice_json and "Audience Voice" in sections else None
    return report.build_pdf(data, start, end, voice=v or None, sections=list(sections),
                            prepared_for=prepared_for.strip(), mode=mode,
                            contact_email=contact_email.strip(), booking_link=booking_link.strip())


def md(text):
    """Show viewer-written text safely in markdown."""
    return re.sub(r"([\\`*_{}\[\]()#+\-!|>~<])", r"\\\1", str(text))


def render_voice(v):
    s = v.get("stats", {})
    st.caption(f"Based on {s.get('comments_read', 0):,} top comments across {s.get('videos', 0)} videos · "
               f"channel replied to {s.get('reply_rate', 0)}% of them · {v.get('languages', '')}")
    st.markdown(md(v.get("summary", "")))
    sent = v.get("sentiment", {})
    a, b, c = st.columns(3)
    a.metric("😊 Positive", f"{sent.get('positive', 0)}%")
    b.metric("😐 Neutral", f"{sent.get('neutral', 0)}%")
    c.metric("😞 Negative", f"{sent.get('negative', 0)}%")
    if v.get("themes"):
        st.markdown("**What the comments are about**")
        st.dataframe(pd.DataFrame([{
            "Theme": t.get("theme"), "Share": f"{t.get('share_pct', '')}%",
            "What people say": t.get("summary"), "Example": t.get("example")} for t in v["themes"]]),
            hide_index=True, width="stretch")

    def bullets(col, title, items):
        col.markdown(f"**{title}**")
        col.markdown("\n".join(f"- {md(x)}" for x in items) if items else "_None found_")

    l, r = st.columns(2)
    bullets(l, "❓ Questions viewers ask", v.get("questions", []))
    bullets(r, "🎬 Videos viewers are asking for", v.get("content_requests", []))
    l, r = st.columns(2)
    bullets(l, "⚠️ Complaints", v.get("complaints", []))
    bullets(r, "🛍️ Brand signals (for pitches)", v.get("brand_signals", []))
    if v.get("unanswered_highlights"):
        st.markdown("**💬 Unanswered comments worth replying to**")
        for u in v["unanswered_highlights"]:
            st.markdown(f"- “{md(u.get('comment', ''))}” — {u.get('likes', 0)} likes  \n  _{md(u.get('why', ''))}_")


def voice_section(row, rng):
    st.divider()
    theme.section("Audience Voice", "🗣️", "What viewers are saying in the comments")
    vkey = voice_key(row["channel_id"], rng[0], rng[1])
    if "ANTHROPIC_API_KEY" not in CFG:
        st.info("To switch this on, add ANTHROPIC_API_KEY to the app's Secrets "
                "(the same Claude API key Ping Audience Voice uses).")
        return
    if not st.session_state.get(vkey):
        st.caption("Reads the most relevant comments on this period's top 10 Shorts and top 10 long-form videos "
                   "and sums each up with AI: themes, questions, requests, complaints, brand signals and comments "
                   "worth replying to. Takes 1–2 minutes; the result is then added to the PDF report too.")
        st.button("Analyse comments", on_click=lambda: st.session_state.__setitem__(vkey, True))
        return
    tabs = st.tabs([label for _, label in VOICE_GROUPS])
    for tab, (fmt, label) in zip(tabs, VOICE_GROUPS):
        with tab:
            try:
                render_voice(voice_for(row["channel_id"], rng[0], rng[1], fmt))
            except Exception as e:
                st.warning(f"Couldn't analyse comments: {e}")
    if st.button("Re-run analysis"):
        voice_for.clear()
        pdf_for.clear()
        st.rerun()


FORMAT_LABELS = {"SHORTS": "Shorts", "VIDEOONDEMAND": "Long-form videos", "LIVESTREAM": "Live streams",
                 "STORY": "Stories", "UNSPECIFIED": "Other"}


def video_table(df):
    t = pd.DataFrame({
        "Video": df["title"],
        "Views": df["views"],
        "Watch hrs": (df["estimatedMinutesWatched"] / 60).round(0).astype(int),
        "Avg view": df["averageViewDuration"].map(fmt_secs),
        "Length": df["length"].map(fmt_secs),
        "Likes": df["likes"].clip(lower=0),
        "Subs +": df["subscribersGained"],
        "Link": "https://youtu.be/" + df["video"],
    })
    st.dataframe(t, hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open"),
                                "Views": st.column_config.NumberColumn(format="localized")})


def nice_table(df, key, label, namer):
    """Readable names, % share and watch hours instead of raw API columns."""
    if df is None or df.empty or key not in df:
        return df
    total = df["views"].sum() or 1
    out = pd.DataFrame({label: df[key].map(namer), "Views": df["views"].astype(int),
                        "Share": (df["views"] / total).map("{:.1%}".format)})
    if "estimatedMinutesWatched" in df:
        out["Watch hrs"] = (df["estimatedMinutesWatched"] / 60).round(0).astype(int)
    return out


def yearly_section(row):
    theme.section("12-month trend", "📅", "Last 12 full months of watch time")
    try:
        y = load_yearly(row["channel_id"])
    except Exception as e:
        st.caption(f"12-month trend unavailable: {e}")
        return
    if y.empty:
        st.caption("No monthly data yet.")
        return
    y = y.copy()
    y["Month"] = pd.to_datetime(y["month"]).dt.strftime("%b %Y")
    top = y.nlargest(3, "watch_hours")
    low = y.nsmallest(1, "watch_hours").iloc[0]
    avg = y["watch_hours"].mean() or 1
    a, b, c = st.columns(3)
    a.metric("Peak month (watch time)", top.iloc[0]["Month"], f"{top.iloc[0]['watch_hours'] / avg - 1:+.0%} vs average",
             delta_color="off")
    b.metric("Quietest month", low["Month"], f"{low['watch_hours'] / avg - 1:+.0%} vs average", delta_color="off")
    c.metric("Best months to pitch", ", ".join(pd.to_datetime(top["month"]).dt.strftime("%b")))
    import altair as alt
    cd = pd.DataFrame({"Month": y["Month"], "Watch hours": y["watch_hours"].round(0),
                       "Peak": y.index.isin(top.index)})
    st.altair_chart(
        alt.Chart(cd).mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, size=34).encode(
            x=alt.X("Month:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("Watch hours:Q", title="Watch hours"),
            color=alt.condition("datum.Peak", alt.value(theme.CORAL), alt.value(theme.NAVY)),
            tooltip=["Month", alt.Tooltip("Watch hours:Q", format=",.0f")]).properties(height=280),
        width="stretch")
    st.caption("Coral bars = top 3 months.")
    with st.expander("Monthly numbers"):
        st.dataframe(pd.DataFrame({"Month": y["Month"], "Views": y["views"],
                                   "Watch hours": y["watch_hours"].round(0).astype(int),
                                   "Subscribers gained": y["subscribersGained"]}), hide_index=True, width="stretch")


def summary_box(row, data, rng):
    cid = row["channel_id"]
    d = dict(data)
    try:
        d["yearly"] = load_yearly(cid)
    except Exception:
        pass
    if st.session_state.get(usp_key(cid, usp_week())):
        try:
            d["usp"] = usp_for(cid, usp_week())
        except Exception:
            pass
    v = None
    if st.session_state.get(voice_key(cid, rng[0], rng[1])):
        v = voices_for(cid, rng[0], rng[1]) or None
    tiles, pts = report.safe_summary(d, rng[0], rng[1], v)
    if not pts:
        return
    with st.expander("📋 Summary — the report in one minute", expanded=True):
        cols = st.columns(len(tiles)) if tiles else []
        for col, (label, value) in zip(cols, tiles):
            col.metric(label, value)
        st.markdown("\n".join(f"- **{label}:** {md(text)}" for label, text in pts))
        st.caption("Built from this report's own numbers. The same summary opens the PDF.")


def usp_section(row):
    cid, week = row["channel_id"], usp_week()
    with st.expander("⭐ Creator USP (lifetime) — strengths & what content works best", expanded=True):
        try:
            life, _ = load_lifetime(cid, week)
        except Exception as e:
            st.caption(f"Lifetime data unavailable: {e}")
            return
        top = life["top"]
        fm = life.get("formats")
        if fm is not None and not fm.empty:
            total = fm["views"].sum() or 1
            cols = st.columns(len(fm))
            for col, (_, r) in zip(cols, fm.iterrows()):
                col.metric(f"Lifetime {report._format_name(r.iloc[0])} views",
                           fmt_int(r["views"]), f"{r['views'] / total:.0%} · {fmt_int(r['subscribersGained'])} subs",
                           delta_color="off")
        uk = usp_key(cid, week)
        if "ANTHROPIC_API_KEY" in CFG and not st.session_state.get(uk):
            st.caption(f"Looks at the channel's top {len(top)} videos of all time (since {life['since']}) and works out "
                       "its strengths, which content types work best and which brands fit.")
            st.button("Find this creator's USP", key=f"usp::{cid}", on_click=lambda: st.session_state.__setitem__(uk, True))
        elif "ANTHROPIC_API_KEY" in CFG:
            try:
                u = usp_for(cid, week)
            except Exception as e:
                st.session_state[uk] = False
                st.warning(f"Couldn't work out the USP: {e}")
                u = None
            if u:
                st.success(f"**USP:** {md(u.get('usp', ''))}")
                if u.get("strengths"):
                    st.markdown("**💪 Strengths**")
                    st.markdown("\n".join(f"- **{md(x.get('title', ''))}**: {md(x.get('evidence', ''))}" for x in u["strengths"]))
                if u.get("content_that_works"):
                    st.markdown("**🎯 What content works best**")
                    st.dataframe(pd.DataFrame([{
                        "Content type": c.get("category"), "Share of top-50 views": f"{c.get('share_of_top_views_pct', '')}%",
                        "Why it works": c.get("why"), "Examples": " · ".join(c.get("examples", []))}
                        for c in u["content_that_works"]]), hide_index=True, width="stretch")
                if u.get("formats"):
                    st.markdown(f"**📱 Shorts vs long-form:** {md(u['formats'])}")
                l, r = st.columns(2)
                l.markdown("**🛍️ Best fit for brands**")
                l.markdown("\n".join(f"- {md(x)}" for x in u.get("best_for_brands", [])) or "_—_")
                r.markdown("**⚠️ Watch-outs**")
                r.markdown("\n".join(f"- {md(x)}" for x in u.get("watch_outs", [])) or "_—_")
        if not top.empty:
            st.markdown("**Top 10 videos of all time**")
            st.dataframe(pd.DataFrame({
                "Video": top["title"], "Format": top["format"], "Posted": top["published"],
                "Views": top["views"].astype(int), "Avg % viewed": top["averageViewPercentage"].round(0).astype(int).astype(str) + "%",
                "Engagement": top["engagement_rate"].map("{:.2f}%".format), "Subs +": top["subscribersGained"].astype(int),
                "Link": "https://youtu.be/" + top["video"]}).head(10), hide_index=True, width="stretch",
                column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open"),
                               "Views": st.column_config.NumberColumn(format="localized")})
        st.caption("Lifetime figures from YouTube Analytics.")


def recent_section(row):
    st.divider()
    theme.section("Last 10 uploads", "🆕", "Performance & comment decoding")
    cid, today = row["channel_id"], dt.date.today().isoformat()
    try:
        df = load_recent(cid, today)
    except Exception as e:
        st.caption(f"Couldn't load the latest uploads: {e}")
        return
    if df.empty:
        st.caption("No uploads found.")
        return
    df = recent.latest(df)
    proc = df["processing"] if "processing" in df else pd.Series(False, index=df.index)
    ready = df[~proc] if (~proc).any() else df
    a, b, c, d = st.columns(4)
    a.metric("Avg engagement rate", f"{ready['engagement_rate'].mean():.2f}%")
    best_v = ready.loc[ready["views"].idxmax()]
    best_e = ready.loc[ready["engagement_rate"].idxmax()]
    b.metric("Most views", fmt_int(best_v["views"]), best_v["title"][:40], delta_color="off")
    c.metric("Best engagement", f"{best_e['engagement_rate']:.2f}%", best_e["title"][:40], delta_color="off")
    d.metric("Avg % of video watched", f"{ready['averageViewPercentage'].mean():.0f}%")
    st.dataframe(pd.DataFrame({
        "Video": df["title"], "Status": proc.map({True: "⏳ Processing", False: "✅"}),
        "Published": df["published"], "Format": df["format"],
        "Length": df["length"].map(fmt_secs), "Views": df["views"].astype(int),
        "Watch hrs": df["watch_hours"].round(0).astype(int),
        "Avg % viewed": df["averageViewPercentage"].round(0).astype(int).astype(str) + "%",
        "Likes": df["likes"].astype(int), "Comments": df["comments"].astype(int), "Shares": df["shares"].astype(int),
        "Engagement": df["engagement_rate"].map("{:.2f}%".format), "Subs +": df["subscribersGained"].astype(int),
        "Link": "https://youtu.be/" + df["video"]}), hide_index=True, width="stretch",
        column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open"),
                       "Views": st.column_config.NumberColumn(format="localized")})
    st.caption("Figures are each video's totals from upload until today. Engagement = (likes + comments + shares) ÷ views. "
               "⏳ Processing = uploaded in the last 3 days; YouTube hasn't caught up yet, so these are left out of the "
               "averages. The Brand Pitch PDF shows the last 10 settled uploads instead.")

    rk = recent_key(cid, today)
    if "ANTHROPIC_API_KEY" not in CFG:
        return
    if not st.session_state.get(rk):
        st.button("Decode comments on these 10 uploads", key=f"decode::{cid}",
                  on_click=lambda: st.session_state.__setitem__(rk, True))
        return
    try:
        dec = decode_recent(cid, today)
    except Exception as e:
        st.session_state[rk] = False
        st.warning(f"Couldn't decode comments: {e}")
        return
    if dec.get("takeaways"):
        st.markdown("**💡 Takeaways across the last 10 uploads**")
        st.markdown("\n".join(f"- {md(t)}" for t in dec["takeaways"]))
    titles = dict(zip(df["video"], df["title"]))
    for v in dec.get("videos", []):
        sent = v.get("sentiment") or {}
        label = titles.get(v.get("video"), v.get("video"))
        tag = f"😊 {sent.get('positive', 0)}% · 😞 {sent.get('negative', 0)}%" if sent else "no comments"
        with st.expander(f"{label} — {tag}"):
            st.markdown(md(v.get("summary", "")))
            if v.get("themes"):
                st.markdown("**Themes:** " + md(", ".join(v["themes"])))
            if v.get("questions"):
                st.markdown("**Viewers ask:** " + md(" · ".join(v["questions"])))
            if v.get("standout_comment"):
                st.markdown(f"> {md(v['standout_comment'])}")
    st.caption(f"From {dec.get('comments_read', 0)} top comments across these uploads; percentages are approximate.")


def loyalty_section(data, errors):
    lo = report.loyalty(data)
    if not lo:
        if "engaged" in errors or "subs_split" in errors:
            st.caption(f"Engaged views / subscriber split not available: "
                       f"{errors.get('engaged') or errors.get('subs_split')}")
        return
    theme.section("Engaged views & loyalty", "🔁", "Real viewing, and how much comes from subscribers")
    cols = st.columns(4)
    if "engaged" in lo:
        cols[0].metric("Engaged views", fmt_int(lo["engaged"]), f"{lo['engaged_rate']:.0%} of all views",
                       delta_color="off")
    if "sub_views" in lo:
        cols[1].metric("Views from subscribers", f"{lo['sub_views']:.0%}")
        cols[2].metric("Watch time from subscribers", f"{lo['sub_watch']:.0%}")
        cols[3].metric("Avg view: subscribers vs others", f"{fmt_secs(lo['sub_avd'])} vs {fmt_secs(lo['non_avd'])}")
    st.caption("Engaged views = views that continued past the first few seconds (YouTube's own count). "
               "YouTube Studio's 'new / casual / regular viewers' split isn't available through YouTube's API, "
               "so subscribers vs non-subscribers is shown as the loyal-vs-new audience view.")


def reach_section(row, rng):
    theme.section("Impressions & click-through rate", "👁️",
                  "How often YouTube showed the videos, and how often people clicked")
    try:
        df, status = load_reach(row["channel_id"], rng[0], rng[1])
    except Exception as e:
        st.caption(f"Impressions not available: {e}")
        return
    if status == "started":
        load_reach.clear()
        st.info("Impressions reporting is now switched on for this channel. YouTube creates the first daily files "
                "within about 1–2 days; after that they appear here and in the PDF automatically.")
        return
    if status == "waiting":
        load_reach.clear()
        st.info("Waiting for YouTube's first impressions files for this channel (usually 1–2 days after switching on). "
                "Check back tomorrow.")
        return
    if df is None or df.empty:
        st.caption(f"Impressions not available: {status}")
        return
    t = reach.totals(df)
    c = st.columns(3)
    c[0].metric("Impressions", fmt_int(t["impressions"]))
    c[1].metric("Click-through rate", f"{t['ctr']:.1f}%")
    best = df[df["impressions"] >= max(1000, df["impressions"].quantile(0.5))]
    if not best.empty:
        b = best.loc[best["ctr"].idxmax()]
        c[2].metric("Best click-through", f"{b['ctr']:.1f}%", str(b["title"])[:40], delta_color="off")
    st.dataframe(pd.DataFrame({"Video": df["title"], "Impressions": df["impressions"].round(0).astype(int),
                               "CTR": df["ctr"].map("{:.1f}%".format)}).head(25),
                 hide_index=True, width="stretch")
    st.caption("Impressions = times a video's thumbnail was shown on YouTube (over 1 second, at least half visible). "
               "CTR = share of those that were clicked. Covers the date range above, from YouTube's daily reach reports.")


def viewer_mix_section(row):
    cid = row["channel_id"]
    theme.section("New, casual & regular viewers", "👥", "From a YouTube Studio export - YouTube's API doesn't share this")
    saved = db.get_studio(cid)
    with st.expander("How to get this file from YouTube Studio" if saved else
                     "➕ Add new / casual / regular viewers (upload a YouTube Studio export)", expanded=not saved):
        st.markdown("1. YouTube Studio → **Analytics** → **Advanced mode**\n"
                    "2. **Breakdown: Content**, pick the date range (ideally the same as above)\n"
                    "3. **Metrics:** New viewers, Returning viewers, Casual viewers, Regular viewers\n"
                    "4. Click the **download ↓** icon → **Comma-separated values (.csv)**, then upload the file here.")
        up = st.file_uploader("Studio export (.zip or .csv)", type=["zip", "csv"], key=f"studio::{cid}")
        if up is not None and st.session_state.get(f"studio_done::{cid}") != up.file_id:
            try:
                parsed = studio_import.parse(up.getvalue(), up.name)
                db.save_studio(cid, up.name, json.dumps(parsed))
                st.session_state[f"studio_done::{cid}"] = up.file_id
                pdf_for.clear()
                saved = db.get_studio(cid)
                st.success(f"Imported {len(parsed['videos'])} videos.")
            except Exception as e:
                st.error(f"Couldn't read this file: {e}")
    if not saved:
        return
    d = json.loads(saved["data_json"])
    sm = studio_import.summary(d)
    if not sm:
        st.caption("The uploaded file had no viewer numbers.")
        return
    t = sm["total"]
    cols = st.columns(4)
    cols[0].metric("New viewers", fmt_int(t.get("new")), f"{sm['new_share']:.0%} of viewers", delta_color="off")
    cols[1].metric("Casual viewers", fmt_int(t.get("casual")), f"{sm['casual_share']:.1%}", delta_color="off")
    cols[2].metric("Regular viewers", fmt_int(t.get("regular")), f"{sm['regular_share']:.1%}", delta_color="off")
    cols[3].metric("Returning (casual + regular)", fmt_int(t.get("returning")))
    if sm.get("videos"):
        st.dataframe(pd.DataFrame([{
            "Video": v["title"], "Regular": int(v.get("regular", 0)), "Casual": int(v.get("casual", 0)),
            "Returning": int(v.get("returning", 0)), "New": int(v.get("new", 0)),
            "Returning share": f"{v['returning_share']:.0%}"} for v in sm["videos"][:25]]),
            hide_index=True, width="stretch")
    hl = []
    if sm.get("most_loyal"):
        hl.append(f"**Loyal fans' favourite:** {sm['most_loyal']['title']} ({sm['most_loyal']['returning_share']:.0%} returning)")
    if sm.get("most_new"):
        hl.append(f"**Biggest new reach:** {sm['most_new']['title']} ({fmt_int(sm['most_new'].get('new'))} new viewers)")
    if hl:
        st.markdown("  \n".join(hl))
    st.caption(f"Uploaded {saved['uploaded_at'][:10]} from {saved['filename']}"
               + (f" (period {d['period']})" if d.get("period") else "")
               + ". Per-video rows can't be added up - one person can watch several videos."
               + (" No 'Total' row in the file, so the totals above are a sum and over-count." if d.get("total_is_sum") else ""))
    if st.button("Remove this upload", key=f"studio_rm::{cid}"):
        db.delete_studio(cid)
        st.session_state.pop(f"studio_done::{cid}", None)
        pdf_for.clear()
        st.rerun()


def formats_section(data):
    theme.section("Shorts vs long-form", "🎬", "Which format brings the views")
    fm = data.get("formats")
    if fm is not None and not fm.empty:
        total = fm["views"].sum() or 1
        cols = st.columns(len(fm))
        for col, (_, r) in zip(cols, fm.iterrows()):
            col.metric(f"{report._format_name(r.iloc[0])} views",
                       fmt_int(r["views"]), f"{r['views'] / total:.0%} of all views", delta_color="off")
    vids = data["videos"]
    if vids.empty:
        return
    shorts = vids[vids["format"] == "Short"]
    longs = vids[vids["format"].isin(["Long-form", "Live", "Unknown"])]
    t1, t2 = st.tabs([f"📱 Top Shorts ({len(shorts)})", f"🎬 Top long-form videos ({len(longs)})"])
    with t1:
        video_table(shorts.head(25)) if not shorts.empty else st.caption("No Shorts among the top 50 videos.")
    with t2:
        video_table(longs.head(25)) if not longs.empty else st.caption("No long-form videos among the top 50.")
    st.caption("From the channel's 50 most-viewed videos in this period. Shorts = videos up to 3 minutes long.")


def dashboard(row):
    today = dt.date.today()
    c1, c2 = st.columns([2, 1])
    rng = c1.date_input(
        "Date range (YouTube data lags 2–3 days)",
        (today - dt.timedelta(days=30), today - dt.timedelta(days=3)),
        max_value=today,
    )
    if not isinstance(rng, tuple) or len(rng) != 2:
        st.info("Pick a start and end date.")
        return
    if c2.button("Refresh data"):
        load_all.clear()
        load_yearly.clear()
        load_lifetime.clear()
        pdf_for.clear()
        voice_for.clear()

    try:
        data, errors = load_all(row["channel_id"], rng[0], rng[1])
    except RefreshError:
        db.set_status(row["channel_id"], "revoked", "Owner removed access or token expired")
        st.error("The owner has removed Ping's access (or it expired). Create a new invite link to reconnect.")
        return

    info = data["info"]
    with st.expander("📄 PDF report — choose type, sections & brand", expanded=False):
        cid = row["channel_id"]
        kind = st.radio("Report type", ["🤝 Brand Pitch — send to brands", "🩺 Diagnosis — internal audit"],
                        key=f"mode::{cid}", horizontal=True,
                        help="Brand Pitch leaves out complaints, unanswered comments, reply rate, watch-outs and "
                             "uploads still processing, and ends with brand categories, formats and your contact. "
                             "Diagnosis keeps everything.")
        mode = "diagnosis" if kind.startswith("🩺") else "pitch"
        brand = st.text_input("Prepared for (brand name, optional)", key=f"brand::{cid}",
                              placeholder="e.g. Tata Sampann")
        brand_about = ""
        if mode == "pitch" and brand.strip():
            brand_about = st.text_input("What does this brand sell / who's their customer? (optional)",
                                        key=f"babout::{cid}",
                                        placeholder="e.g. packaged spices & staples for home cooks",
                                        help="Improves the fit check. Leave blank and we'll infer from the brand name.")
        contact_email, booking_link = "", ""
        if mode == "pitch":
            c1, c2 = st.columns(2)
            contact_email = c1.text_input("Contact email on the last page", key=f"cemail::{cid}",
                                          value=(st.session_state.get("creator") or {}).get("email", ""),
                                          placeholder="you@pingnetwork.in")
            booking_link = c2.text_input("Booking link (optional)", key=f"cbook::{cid}",
                                         placeholder="e.g. calendly.com/ping")
        sections = st.multiselect("Sections to include", PDF_SECTIONS, default=PDF_DEFAULT, key=f"sec::{cid}",
                                  help="Revenue is off by default because creator earnings usually aren't shared with brands.")
        st.caption("The date range above applies to every section except the 12-month trend.")
        vk = voice_key(cid, rng[0], rng[1])
        if "Audience Voice" in sections and not st.session_state.get(vk):
            if "ANTHROPIC_API_KEY" in CFG:
                st.info("Audience Voice isn't in this PDF yet: the comments haven't been analysed for this date range.")
                st.button("➕ Add Audience Voice to this report (takes 1–2 minutes)", key=f"addvoice::{cid}",
                          on_click=lambda: st.session_state.__setitem__(vk, True))
            else:
                st.caption("Audience Voice needs ANTHROPIC_API_KEY in the app's Secrets.")
        uk = usp_key(cid, usp_week())
        if "Creator USP (lifetime)" in sections and not st.session_state.get(uk) and "ANTHROPIC_API_KEY" in CFG:
            st.button("➕ Add the creator's USP (about 1 minute)", key=f"addusp::{cid}",
                      on_click=lambda: st.session_state.__setitem__(uk, True))
        rk = recent_key(cid, dt.date.today().isoformat())
        if "Last 10 uploads" in sections and not st.session_state.get(rk) and "ANTHROPIC_API_KEY" in CFG:
            st.button("➕ Add comment decoding for the last 10 uploads (1–2 minutes)", key=f"addrecent::{cid}",
                      on_click=lambda: st.session_state.__setitem__(rk, True))
        try:
            voices = voices_for(cid, rng[0], rng[1]) \
                if st.session_state.get(voice_key(cid, rng[0], rng[1])) and "Audience Voice" in sections else {}
            today = dt.date.today().isoformat()
            rdec = {}
            if "Last 10 uploads" in sections and st.session_state.get(recent_key(cid, today)):
                try:
                    rdec = decode_recent(cid, today)
                except Exception:
                    rdec = {}
            ures = {}
            if "Creator USP (lifetime)" in sections and st.session_state.get(usp_key(cid, usp_week())):
                try:
                    ures = usp_for(cid, usp_week())
                except Exception:
                    ures = {}
            pdf_bytes = pdf_for(cid, rng[0], rng[1], json.dumps(voices) if voices else "",
                                tuple(x for x in PDF_SECTIONS if x in sections), brand or "",
                                json.dumps(rdec) if rdec else "", json.dumps(ures) if ures else "",
                                mode, contact_email or "", booking_link or "",
                                (db.get_studio(cid) or {}).get("data_json", ""), brand_about or "")
            safe_name = re.sub(r"[^A-Za-z0-9]+", "_", (info or {}).get("snippet", {}).get("title", cid))
            suffix = f"_for_{re.sub(r'[^A-Za-z0-9]+', '_', brand).strip('_')}" if brand.strip() else ""
            label = "Brand Pitch" if mode == "pitch" else "Diagnosis"
            # Keep Ping's own copy of every report a creator generates (deduped by content hash).
            if st.session_state.get("creator"):
                try:
                    db.save_report(cid, (info or {}).get("snippet", {}).get("title", ""), mode,
                                   rng[0], rng[1], bool(voices), "creator", pdf_bytes)
                except Exception:
                    pass
            st.download_button(f"📄 Download {label} PDF" + (" (with Audience Voice)" if voices else ""), pdf_bytes,
                               type="primary", mime="application/pdf",
                               file_name=f"{safe_name}_{label.replace(' ', '_')}{suffix}_{rng[0]:%d%b}-{rng[1]:%d%b%Y}.pdf")
        except Exception as e:
            st.caption(f"PDF report unavailable: {e}")

    if info:
        stats = info.get("statistics", {})
        sn = info["snippet"]
        theme.channel_card(sn["title"], sn.get("thumbnails", {}).get("default", {}).get("url", ""),
                           " · ".join(x for x in [sn.get("customUrl", ""), sn.get("country", "")] if x))
        a, b, c = st.columns(3)
        a.metric("Subscribers (lifetime)", fmt_int(stats.get("subscriberCount")))
        b.metric("Views (lifetime)", fmt_int(stats.get("viewCount")))
        c.metric("Videos", fmt_int(stats.get("videoCount")))
        summary_box(row, data, rng)
        usp_section(row)

    theme.section("Performance in this period", "📈", f"{rng[0]:%d %b %Y} – {rng[1]:%d %b %Y}")
    t = data["totals"]
    if not t.empty:
        r = t.iloc[0]
        cols = st.columns(6)
        cols[0].metric("Views", fmt_int(r["views"]))
        cols[1].metric("Watch time (hrs)", fmt_int(r["estimatedMinutesWatched"] / 60))
        cols[2].metric("Avg view duration", fmt_secs(r["averageViewDuration"]))
        cols[3].metric("Net subscribers", fmt_int(r["subscribersGained"] - r["subscribersLost"]))
        cols[4].metric("Likes", fmt_int(r["likes"]))
        cols[5].metric("Shares", fmt_int(r["shares"]))

    loyalty_section(data, errors)
    viewer_mix_section(row)
    reach_section(row, rng)

    rev = data.get("revenue")
    if rev is not None and not rev.empty:
        r = rev.iloc[0]
        cols = st.columns(4)
        cols[0].metric("Est. revenue (USD)", f"${r['estimatedRevenue']:,.2f}")
        cols[1].metric("Ad revenue (USD)", f"${r['estimatedAdRevenue']:,.2f}")
        cols[2].metric("CPM", f"${r['cpm']:,.2f}")
        cols[3].metric("Playback-based CPM", f"${r['playbackBasedCpm']:,.2f}")
    elif "revenue" in errors:
        st.caption(f"Revenue not available: {errors['revenue']}")
    elif go.YTA_MONETARY not in (row["granted_scopes"] or "").split():
        st.caption("Revenue not shared by the owner.")

    daily = data["daily"]
    if not daily.empty:
        daily = daily.set_index("day")
        st.markdown("**Daily views**")
        st.line_chart(daily["views"], color=theme.NAVY)
        st.markdown("**Daily subscribers gained vs lost**")
        st.bar_chart(daily[["subscribersGained", "subscribersLost"]].rename(
            columns={"subscribersGained": "Gained", "subscribersLost": "Lost"}), color=[theme.GREEN, theme.CORAL])

    theme.section("Audience & reach", "🌍", "Where viewers come from and who they are")
    left, right = st.columns(2)
    with left:
        st.markdown("**Traffic sources**")
        st.dataframe(nice_table(data["traffic"], "insightTrafficSourceType", "Source",
                                lambda k: report.TRAFFIC_NAMES.get(k, str(k).replace("_", " ").title())),
                     hide_index=True, width="stretch")
        st.markdown("**Top countries**")
        st.dataframe(nice_table(data["geo"], "country", "Country", report._country), hide_index=True, width="stretch")
        cities = data.get("cities")
        if cities is not None and not cities.empty:
            st.markdown("**Top cities**")
            total = cities["views"].sum() or 1
            st.dataframe(pd.DataFrame({
                "City": cities["city"], "Country": cities["country"].map(report._country),
                "Views": cities["views"], "Share of top 25": (cities["views"] / total).map("{:.1%}".format),
                "Watch hrs": (cities["estimatedMinutesWatched"] / 60).round(0).astype(int),
                "Avg view": cities["averageViewDuration"].map(fmt_secs)}), hide_index=True, width="stretch")
            st.caption("YouTube's estimated city of each view. YouTube doesn't give age or gender per city.")
    with right:
        st.markdown("**Audience age & gender (% of views)**")
        opts = ["All viewers"] + (["India only"] if not data.get("demo_in", pd.DataFrame()).empty else [])
        which = st.radio("Audience", opts, horizontal=True, label_visibility="collapsed") if len(opts) > 1 else opts[0]
        demo = data["demo_in"] if which == "India only" else data["demo"]
        if not demo.empty:
            piv = demo.pivot(index="ageGroup", columns="gender", values="viewerPercentage").fillna(0)
            st.bar_chart(piv, color=[{"female": theme.CORAL, "male": theme.NAVY}.get(c, "#A8B1C7") for c in piv.columns])
            g = demo.groupby("gender")["viewerPercentage"].sum()
            st.caption(" · ".join(f"{k.replace('user_specified', 'other').title()}: {v:.0f}%" for k, v in g.items()))
        else:
            st.caption("Not enough viewers for demographics.")

    yearly_section(row)
    formats_section(data)
    recent_section(row)

    d1, d2 = st.columns(2)
    d1.download_button("Download daily data (CSV)", data["daily"].to_csv(index=False),
                       file_name=f"{row['channel_id']}_daily.csv")
    d2.download_button("Download top videos (CSV)", data["videos"].to_csv(index=False),
                       file_name=f"{row['channel_id']}_videos.csv")
    for k, v in errors.items():
        if k not in ("revenue", "formats"):
            st.caption(f"{k}: {v}")

    voice_section(row, rng)


SELF_ADDED = "Self sign-up"


def channels_tab(rows, key, empty_msg):
    """List one group of channels (creators or team-added) with open / invite / remove."""
    if not rows:
        st.info(empty_msg)
        return
    badge = {"connected": "🟢 Connected", "pending": "🟡 Waiting for owner", "revoked": "🔴 Access removed"}
    table = pd.DataFrame([{
        "Channel": r["channel_title"] or r["channel_id"],
        "Channel ID": r["channel_id"],
        "Owner email": r["owner_email"],
        "Status": badge.get(r["status"], r["status"]),
        "Added by": r["added_by"],
        "Note": r["note"],
        "Connected on": (r["connected_at"] or "")[:10],
    } for r in rows])
    st.dataframe(table, hide_index=True, width="stretch")

    labels = {f'{r["channel_title"] or r["channel_id"]} — {badge.get(r["status"])}': r["channel_id"] for r in rows}
    pick = st.selectbox("Open channel", list(labels), key=f"pick::{key}")
    row = db.get_channel(labels[pick])

    if row["status"] == "connected":
        dashboard(row)
    else:
        st.warning("The owner has not connected this channel yet." if row["status"] == "pending"
                   else "Access was removed. Send a new link to reconnect.")
        if st.button("Create a new invite link", key=f"invite::{key}"):
            token = db.create_invite(row["channel_id"])
            st.code(invite_link(token), language=None)

    with st.expander("Remove this channel"):
        st.write("Deletes it from the tool and gives up Ping's access.")
        if st.button("Remove channel", type="secondary", key=f"rm::{key}"):
            if row.get("refresh_token_enc"):
                go.revoke(db.decrypt(row["refresh_token_enc"]))
            db.delete_channel(row["channel_id"])
            load_all.clear()
            pdf_for.clear()
            st.rerun()


def team_app():
    if not team_login():
        return
    st.sidebar.text_input("Your name", key="me", help="Saved as 'Added by' on channels you add")
    theme.topbar("Team workspace")
    st.caption(f"Public link for creators to connect on their own: {CONNECT_URL}")
    saved = db.list_reports()
    rep_label = f"Creator reports ({len(saved)})" if saved else "Creator reports"
    t_channels, t_add, t_reports = st.tabs(["Channels", "Add channel", rep_label])
    with t_channels:
        channels_tab(db.list_channels(), "all",
                     "No channels yet. Add one in 'Add channel', or share the public link above.")
    with t_add:
        add_channel_tab()
    with t_reports:
        reports_tab(saved)


def reports_tab(saved):
    """Every PDF a creator generated for themselves — Ping's own copy, newest first."""
    st.write("Your copy of every report a creator downloaded, saved automatically.")
    if not saved:
        st.info("No creator reports yet. A copy is kept here each time a creator downloads their report.")
        return
    table = pd.DataFrame([{
        "Channel": r["channel_title"] or r["channel_id"],
        "Report": "Brand Pitch" if r["mode"] == "pitch" else "Diagnosis",
        "Audience Voice": "Yes" if r["with_voice"] else "No",
        "Period": f'{(r["period_start"] or "")[:10]} → {(r["period_end"] or "")[:10]}',
        "Downloaded": (r["created_at"] or "").replace("T", " ")[:16],
    } for r in saved])
    st.dataframe(table, hide_index=True, width="stretch")
    labels = {f'{r["channel_title"] or r["channel_id"]} · '
              f'{"Diagnosis" if r["mode"] != "pitch" else "Brand Pitch"} · '
              f'{(r["created_at"] or "").replace("T", " ")[:16]}': r["id"] for r in saved}
    pick = st.selectbox("Download a copy", list(labels), key="rep_pick")
    rep = db.get_report(labels[pick])
    if rep:
        name = re.sub(r"[^A-Za-z0-9]+", "_", rep["channel_title"] or rep["channel_id"])
        lab = "Diagnosis" if rep["mode"] != "pitch" else "Brand_Pitch"
        st.download_button("📄 Download this copy", bytes(rep["pdf"]), type="primary", mime="application/pdf",
                           file_name=f"{name}_{lab}_{(rep['created_at'] or '')[:10]}.pdf", key="rep_dl")


# ------------------------------------------------------------------ router
qp = st.query_params
if "state" in qp and ("code" in qp or "error" in qp):
    if qp.get("state", "").startswith("self."):
        self_callback(qp)
    else:
        handle_callback(qp)
elif "invite" in qp:
    owner_page(qp["invite"])
elif st.session_state.get("creator"):
    creator_app()
elif "connect" in qp:
    connect_page()
elif st.session_state.get("pitch_authed") or "team" in qp:
    team_app()
else:
    home_page()

