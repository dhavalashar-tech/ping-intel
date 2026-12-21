"""Google OAuth helpers (plain HTTP, no session-bound Flow object).

Streamlit starts a fresh session when Google redirects back, so the
code exchange is done statelessly here. The invite token is used as
the OAuth `state`, which ties the callback to the right channel.
"""
import base64
import json
import urllib.parse

import requests
from google.oauth2.credentials import Credentials

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"

YT_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
YTA_READONLY = "https://www.googleapis.com/auth/yt-analytics.readonly"
YTA_MONETARY = "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"
EMAIL = "https://www.googleapis.com/auth/userinfo.email"

REQUIRED_SCOPES = [YT_READONLY, YTA_READONLY]


def scopes_for(include_revenue: bool):
    s = ["openid", EMAIL, YT_READONLY, YTA_READONLY]
    if include_revenue:
        s.append(YTA_MONETARY)
    return s


def build_auth_url(client_id, redirect_uri, state, scopes, login_hint=None):
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",          # gives a refresh token
        "prompt": "consent select_account",  # always show account + channel picker
        "include_granted_scopes": "false",
        "state": state,
    }
    if login_hint:
        params["login_hint"] = login_hint
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def exchange_code(code, client_id, client_secret, redirect_uri) -> dict:
    r = requests.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    data = r.json()
    if r.status_code != 200:
        raise RuntimeError(data.get("error_description") or data.get("error") or r.text)
    return data


def email_from_id_token(id_token: str):
    """Read the email claim. The token came straight from Google's token
    endpoint over TLS, so it is used for display/audit only."""
    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload)).get("email")
    except Exception:
        return None


def make_credentials(refresh_token, client_id, client_secret, scopes, access_token=None):
    return Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri=TOKEN_URL,
        client_id=client_id,
        client_secret=client_secret,
        scopes=scopes,
    )


def revoke(token):
    try:
        requests.post(REVOKE_URL, params={"token": token}, timeout=10)
    except Exception:
        pass

