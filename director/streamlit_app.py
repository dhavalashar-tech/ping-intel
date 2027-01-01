"""PING Intel on Streamlit, for showing the Director. Same screens and same code as the website version in web/.

Streamlit only carries requests between the page and web/server, which runs inside this process.
Storage here is temporary: Streamlit wipes saved reports and connected channels when the app restarts.
"""
import base64
import hmac
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st
from cryptography.fernet import Fernet

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
EMAIL = "demo@pingnetwork.in"
# Streamlit turns scrolling off for the embedded page itself, so its body does the scrolling instead.
SCROLL = "<style>html{height:100%;overflow:hidden}body{height:100vh;height:100dvh;overflow:hidden auto;-webkit-overflow-scrolling:touch}</style>"

st.set_page_config(page_title="Ping Network Creator Suite", page_icon=str(REPO / "web/static/ping-logo.png"), layout="wide", initial_sidebar_state="collapsed")
st.html("""<style>
[data-testid="stHeader"],[data-testid="stToolbar"],[data-testid="stDecoration"],[data-testid="stStatusWidget"],footer{display:none!important}
.stApp,[data-testid="stAppViewContainer"],[data-testid="stMain"]{background:#fff!important;overflow:hidden!important}
[data-testid="stMainBlockContainer"]{padding:0!important;max-width:none!important}[data-testid="stVerticalBlock"]{gap:0!important}
iframe{height:100vh!important;height:100dvh!important;display:block;border:0}[data-stale="true"],.stElementContainer{opacity:1!important}
</style>""")


def secret(*path) -> str:
    try:
        v = st.secrets
        for p in path:
            v = v[p]
        return str(v).strip()
    except Exception:
        return ""


def google() -> bool:
    return all(secret("auth", k) for k in ("client_id", "client_secret", "redirect_uri", "cookie_secret", "server_metadata_url"))


def password() -> str:
    return secret("DEMO_PASSWORD") or secret("suite", "team_password")


@st.cache_resource(show_spinner="Opening Ping Network Creator Suite")
def start(origin: str):
    """Once per server start. Takes the same Secrets as the existing suite, so they can be copied across."""
    data = tempfile.mkdtemp(prefix="ping-intel-")
    for name in ("YOUTUBE_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        os.environ[name] = secret("shared", name) or secret(name)
    os.environ.update({
        "PING_INTEL_NO_ENV_FILE": "1", "DATA_DIR": data, "BASE_URL": origin, "REDIRECT_URI": origin, "INVITE_URL": f"{origin}/?invite=",
        "ADMIN_EMAILS": f"{EMAIL},{secret('ADMIN_EMAILS')}", "ACCESS": secret("ACCESS"), "INVITED_EMAILS": secret("INVITED_EMAILS"), "EMAIL_LIMITS": secret("EMAIL_LIMITS"), "DEV_LOGIN": "0",
        "GOOGLE_CLIENT_ID": secret("pitch", "google", "client_id") or secret("auth", "client_id"),
        "GOOGLE_CLIENT_SECRET": secret("pitch", "google", "client_secret") or secret("auth", "client_secret"),
        # Storage here is wiped on restart anyway, so a fresh key each time loses nothing.
        "TOKEN_ENCRYPTION_KEY": secret("pitch", "TOKEN_ENCRYPTION_KEY") or Fernet.generate_key().decode(),
        "YT_TRANSCRIPT_IO_TOKEN": secret("reupload", "YT_TRANSCRIPT_IO_TOKEN"),
        # Test keys only: storage is wiped on restart here, so this version never takes real money (PAYMENTS_LIVE stays off).
        "RAZORPAY_KEY_ID": secret("RAZORPAY_KEY_ID"), "RAZORPAY_KEY_SECRET": secret("RAZORPAY_KEY_SECRET"), "RUN_PRICES": secret("RUN_PRICES"), "PAYMENTS_LIVE": "0",
        "BRAND_REQUESTS": secret("BRAND_REQUESTS"), "DRIVE_COPY_URL": secret("DRIVE_COPY_URL"), "DRIVE_COPY_KEY": secret("DRIVE_COPY_KEY")})
    from web.server import main, store
    from web.server.engines import channels
    store.init()
    channels.init()

    page = Path(data) / "page"
    shutil.copytree(REPO / "web/static", page)
    shutil.copy(REPO / "director/stage.js", page)
    html = (page / "index.html").read_text(encoding="utf-8").replace("{{ROOT}}", ".").replace("{{NOTICE}}", "")
    (page / "index.html").write_text(html.replace("</head>", SCROLL + "</head>").replace('<script src="./app.js">', '<script src="./stage.js"></script>\n<script src="./app.js">'), encoding="utf-8")
    return main.app, store, st.components.v1.declare_component("ping_intel", path=str(page))


url = urlsplit(st.context.url or "http://localhost:8501")
app, store, component = start(secret("APP_URL").rstrip("/") or f"{url.scheme}://{url.netloc}")
ss = st.session_state


def ask(path: str, method: str = "GET", view: str = "", **k):
    from fastapi.testclient import TestClient
    from web.server import auth
    # Streamlit can't set cookies, so one fixed value stands in for "the browser that started this".
    # An invite still only accepts the exact channel it was made for.
    cookies = {auth.COOKIE: ss.get("token", ""), auth.BROWSER: "streamlit"}
    c = TestClient(app, raise_server_exceptions=False, follow_redirects=False, cookies=cookies)
    return c.request(method, path, headers={"x-ping-intel": "1", "x-view-as": view}, **k)


def sign_in(given: str) -> dict:
    if not password():
        return {"status": 503, "json": {"detail": "No password is set in this app's Secrets yet."}}
    if not hmac.compare_digest(given.encode(), password().encode()):
        time.sleep(1.5)
        return {"status": 401, "json": {"detail": "That password isn't right."}}
    store.save_user(EMAIL, "Ping team", "", "pingnetwork.in")
    ss.token = store.new_session(EMAIL)
    return {"status": 200, "json": {"ok": True}}


def answer(req: dict) -> dict:
    path, method, body = str(req.get("path", "")), str(req.get("method", "GET")), req.get("body")
    if path == "stage-login":
        return sign_in(str((body or {}).get("password", "")))
    if path == "stage-google":
        if not google():
            return {"status": 503, "json": {"detail": "Google sign-in isn't set up in this app's Secrets yet."}}
        st.login()                                         # Streamlit sends the whole tab to Google and keeps its own secure cookie
        st.stop()
    if path == "logout":
        store.end_session(ss.pop("token", ""))
        if google() and st.user.is_logged_in:
            st.logout()
            st.stop()
        return {"status": 200, "json": {"ok": True}}
    k = {}
    if isinstance(body, dict) and "__file" in body:
        f = body["__file"]
        k = {"data": {"label": f["label"]}, "files": {"file": (f["name"], f["text"].encode())}}
    elif body is not None:
        k = {"json": body}
    r = ask("/api/" + path, method, view="creator" if req.get("view") == "creator" else "", **k)
    if req.get("file") and r.status_code == 200:
        name = re.search(r'filename="([^"]+)"', r.headers.get("content-disposition", ""))
        return {"status": 200, "file": base64.b64encode(r.content).decode(), "type": r.headers["content-type"], "name": name[1] if name else "report"}
    try:
        return {"status": r.status_code, "json": r.json()}
    except ValueError:
        return {"status": 500, "json": {"detail": "Something went wrong. Please try again."}}


if "start" not in ss:
    q = st.query_params
    ss.start = {"hash": "", "notice": "", "invite": q.get("invite", ""), "ways": {"google": google(), "password": bool(password())}}
    if google() and st.user.is_logged_in:
        from web.server.auth import role_of
        u = st.user.to_dict()
        email, hd = str(u.get("email", "")).lower(), str(u.get("hd") or "")
        if u.get("email_verified") is True and role_of(email, hd):
            store.save_user(email, u.get("name") or "", u.get("picture") or "", hd)
            ss.token = store.new_session(email)
        else:
            ss.start["hash"] = "no-access"
    if q.get("state"):                                     # back from Google's consent screen
        r = ask("/oauth/callback", params={x: q.get(x, "") for x in ("state", "code", "error")})
        if r.status_code == 303:
            ss.start["hash"] = r.headers["location"].split("#")[-1]
        else:
            m = re.search(r'data-notice="([^"]*)"', r.text)
            import html
            ss.start["notice"] = html.unescape(m[1]) if m and m[1] else "Google sign-in didn't finish. Please try again."
        st.query_params.clear()

req = component(start=ss.start, reply=ss.get("reply"), key="ping_intel", default=None, height=900)
if req and req["id"] != ss.get("last"):
    ss.last = req["id"]
    ss.reply = {"id": req["id"], **answer(req)}
    st.rerun()
