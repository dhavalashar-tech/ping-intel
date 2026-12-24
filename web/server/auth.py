"""Google sign-in, roles, and connecting a YouTube channel. One redirect address serves both flows."""
from __future__ import annotations

import base64
import json
import time

from fastapi import HTTPException, Request
from tools.pitch import google_oauth as go

from . import settings as S, store

COOKIE, BROWSER = "ping_intel", "ping_intel_b"
LOGIN_SCOPES = ["openid", "email", "profile"]


def role_of(email: str, hd: str) -> str | None:
    """admin / team / creator, or None for no access. Worked out on every request, so removing someone is immediate."""
    email, hd = (email or "").lower(), (hd or "").lower()
    if email.endswith("@" + S.TEAM_DOMAIN):
        # 'hd' is Google's own statement that the account belongs to Ping's Workspace.
        if hd != S.TEAM_DOMAIN:
            return None
        return "admin" if email in S.ADMIN_EMAILS else "team"
    if email in S.ADMIN_EMAILS:
        return "admin"
    a = store.access()
    if email in a["invited"] or a["mode"] == "open":
        return "creator"
    return None


def current_user(request: Request) -> dict:
    u = store.session_user(request.cookies.get(COOKIE, ""))
    role = role_of(u["email"], u["hd"]) if u else None
    if not role:
        raise HTTPException(401, "Please sign in.")
    # An admin can look at the suite as a creator. The server really applies the creator's rules, not only the page.
    viewing = role == "admin" and request.headers.get("x-view-as") == "creator"
    return {**u, "role": "creator" if viewing else role, "viewing": viewing}


def admin_user(request: Request) -> dict:
    u = current_user(request)
    if u["role"] != "admin":
        raise HTTPException(403, "Only an admin can open this.")
    return u


def staff(u: dict) -> bool:
    return u["role"] in ("admin", "team")


def need_google() -> None:
    if not (S.GOOGLE_CLIENT_ID and S.GOOGLE_CLIENT_SECRET):
        raise HTTPException(503, "Google sign-in isn't set up on this server yet.")


def login_url(state: str) -> str:
    return go.build_auth_url(S.GOOGLE_CLIENT_ID, S.REDIRECT_URI, state, LOGIN_SCOPES).replace(
        "access_type=offline", "access_type=online").replace("prompt=consent+select_account", "prompt=select_account")


def connect_url(state: str, revenue: bool, hint: str | None = None) -> str:
    return go.build_auth_url(S.GOOGLE_CLIENT_ID, S.REDIRECT_URI, state, go.scopes_for(revenue), login_hint=hint)


def exchange(code: str) -> dict:
    return go.exchange_code(code, S.GOOGLE_CLIENT_ID, S.GOOGLE_CLIENT_SECRET, S.REDIRECT_URI)


def identity(id_token: str) -> dict:
    """Claims of a token received straight from Google over TLS (OpenID Connect Core 3.1.3.7 allows this)."""
    try:
        part = id_token.split(".")[1]
        c = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except Exception:
        raise ValueError("Google's reply couldn't be read.")
    if (c.get("iss") not in ("https://accounts.google.com", "accounts.google.com") or c.get("aud") != S.GOOGLE_CLIENT_ID
            or c.get("exp", 0) < time.time() or c.get("email_verified") is not True or not c.get("email")):
        raise ValueError("Google couldn't confirm this account.")
    return {"email": c["email"].lower(), "name": c.get("name", ""), "picture": c.get("picture", ""), "hd": c.get("hd", "")}
