"""'Sign in with Google' for creators: read-only access to their own YouTube channel and analytics.

Plain OAuth 2.0 web flow with `requests`, so no extra libraries. The creator's password never
reaches this app: Google shows its own sign-in and consent screen and hands back a short-lived token.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import urlencode

import requests

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
STATE_MAX_AGE = 15 * 60  # seconds a sign-in link stays valid


class AuthError(RuntimeError):
    pass


def _sign(key: str, msg: str) -> str:
    return base64.urlsafe_b64encode(hmac.new(key.encode(), msg.encode(), hashlib.sha256).digest()[:18]).decode()


def make_state(key: str) -> str:
    """A signed, time-stamped value that proves the sign-in came back from a link this app made.

    Streamlit starts a fresh session after Google redirects back, so the check can't rely on session memory.
    """
    msg = f"{int(time.time())}.{secrets.token_urlsafe(9)}"
    return f"{msg}.{_sign(key, msg)}"


def check_state(key: str, state: str) -> bool:
    try:
        ts, nonce, sig = state.split(".")
        ok = hmac.compare_digest(sig, _sign(key, f"{ts}.{nonce}"))
        return ok and 0 <= time.time() - int(ts) <= STATE_MAX_AGE
    except Exception:
        return False


def sign_in_url(client_id: str, redirect_uri: str, state: str, offline: bool = False) -> str:
    """offline=True asks Google for a long-lived refresh key too, so the app can update the creator's
    report every 30 days without them signing in again (only when the creator opts in)."""
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline" if offline else "online",
        "include_granted_scopes": "true",
        "prompt": "select_account consent",
        "state": state,
    })


def exchange_code(code: str, client_id: str, client_secret: str, redirect_uri: str) -> dict:
    """Swap the one-time code Google sent back for an access token. Returns the token dict with `expires_at`."""
    resp = requests.post(TOKEN_URL, data={
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }, timeout=30)
    data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    if resp.status_code != 200 or "access_token" not in data:
        reason = data.get("error_description") or data.get("error") or resp.text[:200]
        if "redirect_uri_mismatch" in str(reason):
            reason = "the GOOGLE_REDIRECT_URI secret doesn't match the redirect address in Google Cloud"
        raise AuthError(f"Google sign-in didn't complete: {reason}")
    granted = set((data.get("scope") or "").split())
    missing = [s.rsplit("/", 1)[-1] for s in SCOPES if s not in granted]
    if missing:
        raise AuthError(
            "Google sign-in worked, but these permissions were not allowed: " + ", ".join(missing)
            + ". Sign in again and tick every box on Google's screen."
        )
    data["expires_at"] = time.time() + int(data.get("expires_in", 3600)) - 60
    return data


def refresh_access_token(refresh_token: str, client_id: str, client_secret: str) -> dict:
    """Get a fresh one-hour access token from a stored refresh key. Raises AuthError if the creator
    removed access, or the key expired (keys from apps still in Google's 'Testing' mode last 7 days)."""
    resp = requests.post(TOKEN_URL, data={
        "refresh_token": refresh_token, "client_id": client_id, "client_secret": client_secret,
        "grant_type": "refresh_token",
    }, timeout=30)
    data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    if resp.status_code != 200 or "access_token" not in data:
        raise AuthError(f"refresh failed: {data.get('error') or resp.status_code}")
    data["expires_at"] = time.time() + int(data.get("expires_in", 3600)) - 60
    return data


def token_valid(token: dict | None) -> bool:
    return bool(token and token.get("access_token") and token.get("expires_at", 0) > time.time())


def authed_session(token: dict) -> requests.Session:
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {token['access_token']}"
    return s


def revoke(token: dict) -> None:
    """Revoke the app's access. Revoking the refresh key (if any) removes all access at once."""
    try:
        requests.post(REVOKE_URL, params={"token": token.get("refresh_token") or token["access_token"]}, timeout=10)
    except Exception:
        pass

