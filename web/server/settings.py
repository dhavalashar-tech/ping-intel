"""All configuration, read once from environment variables (or web/.env for local runs)."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

WEB = Path(__file__).resolve().parent.parent
REPO = WEB.parent

# The five tools' engines live in tools/ and are reused as they are.
for p in (REPO, REPO / "tools" / "audience", REPO / "tools" / "reupload", REPO / "tools" / "matcher"):
    if str(p) not in sys.path:
        sys.path.append(str(p))


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


if not os.environ.get("PING_INTEL_NO_ENV_FILE"):
    _load_env_file(WEB / ".env")


def env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


BASE_URL = env("BASE_URL", "http://localhost:8000").rstrip("/")
ROOT = urlsplit(BASE_URL).path.rstrip("/")            # "/intel" when served at mcn.pingnetwork.in/intel, else ""
SECURE = BASE_URL.startswith("https://")
DATA_DIR = Path(env("DATA_DIR", str(WEB / "data")))
TEAM_DOMAIN = env("TEAM_DOMAIN", "pingnetwork.in").lower()
ADMIN_EMAILS = {e.strip().lower() for e in env("ADMIN_EMAILS").split(",") if e.strip()}
# Starting rule for who may sign in; the Admin page can change it. "team" = Ping staff and INVITED_EMAILS, "open" = any Google account.
ACCESS = "open" if env("ACCESS").lower() == "open" else "team"
INVITED_EMAILS = sorted({e.strip().lower() for e in env("INVITED_EMAILS").split(",") if "@" in e})
RETENTION_DAYS = int(env("RETENTION_DAYS", "30"))
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL") or None      # None = each engine's own default

GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET")
ENCRYPTION_KEY = env("TOKEN_ENCRYPTION_KEY")
REDIRECT_URI = env("REDIRECT_URI", f"{BASE_URL}/oauth/callback")   # register exactly this in Google Cloud
INVITE_URL = env("INVITE_URL", f"{BASE_URL}/connect/")

# Runs a creator can buy with Razorpay. RUN_PRICES changes the prices below, in rupees, e.g. "audience=75,diagnosis=250".
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET")
PAYMENTS_LIVE = env("PAYMENTS_LIVE") == "1"           # real money needs this as well as live keys

# Password-free sign-in for a developer's own machine. Ignored on any real address.
# Creators may ask for missing brands. BRAND_REQUESTS=0 closes the form for them; the Ping team always has it.
BRAND_REQUESTS = env("BRAND_REQUESTS") != "0"
DEV_LOGIN = env("DEV_LOGIN") == "1" and urlsplit(BASE_URL).hostname in ("localhost", "127.0.0.1")

TOOLS = {
    "audience": "Audience Voice Notes",
    "reupload": "Reupload Finder",
    "matcher": "Suggested Feed Matcher",
    "pitch": "PING Pitch",
    "diagnosis": "Channel Diagnosis",
}
# What creators see: the tools by what they are for.
CREATOR_NAMES = {"diagnosis": "Channel Check-up", "audience": "What Viewers Want", "pitch": "My Media Kit", "reupload": "Find My Copies", "matcher": "Get Suggested"}
# What a creator can buy, and what Razorpay's page calls it. The last two have no free runs.
SOLD = {
    "audience": "What Viewers Want: one video",
    "audience_channel": "What Viewers Want: a channel's latest videos",
    "diagnosis": "Channel Check-up: one report",
    "pitch": "My Media Kit: one brand pitch",
    "fit": "My Media Kit: one brand fit check",
    "pitch_white": "My Media Kit: one report without Ping branding",
    "matcher": "Get Suggested: one comparison",
    "reupload": "Find My Copies: one scan",
}
PAID_ONLY = {"audience_channel": "audience", "pitch_white": "pitch"}
PRICES = {t.strip(): int(p) for t, _, p in (x.partition("=") for x in env("RUN_PRICES", "audience=75,audience_channel=100,diagnosis=250,pitch=1000,pitch_white=1200,fit=100").split(","))
          if t.strip() in SOLD and p.strip().isdigit() and int(p) > 0}
# What is counted. Rank checks (Feed Matcher) and brand fit checks (Pitch) use no AI, so they have limits of their own.
QUOTAS = {**TOOLS, "ranks": "Search rank checks", "fit": "Brand fit checks"}
# Runs per person per calendar month (India time). An admin changes these on the Admin page. None = no limit.
DEFAULT_LIMITS = {
    "team": {"audience": 40, "reupload": 20, "matcher": 40, "pitch": 40, "diagnosis": 40, "ranks": 100, "fit": 100},
    "creator": {"audience": 3, "reupload": 2, "matcher": 3, "pitch": 1, "diagnosis": 1, "ranks": 10, "fit": 3},
}


def email_limits(text: str) -> dict:
    """"a@x.com:audience=10,diagnosis=2;b@x.com:pitch=3" -> {email: {tool: runs}}. What can't be read is left out, never guessed."""
    out = {}
    for person in text.split(";"):
        email, _, rest = person.strip().partition(":")
        mine = {t.strip(): int(n) for t, _, n in (x.partition("=") for x in rest.split(",")) if t.strip() in QUOTAS and n.strip().isdigit() and int(n) <= 100000}
        if "@" in email and mine:
            out[email.strip().lower()] = mine
    return out


# Limits for single people, kept in the settings so they outlive a restart. The Admin page can change them until the next one.
EMAIL_LIMITS = email_limits(env("EMAIL_LIMITS"))


def key_status() -> list[dict]:
    """What is set up and what is missing. Never returns a value, only whether it is there."""
    g = bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)
    return [
        {"id": "google", "name": "Google sign-in", "ok": g, "needed": True, "vars": "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET",
         "for": "Signing in, and connecting channels for Pitch and Diagnosis"},
        {"id": "encryption", "name": "Encryption key", "ok": bool(ENCRYPTION_KEY), "needed": True, "vars": "TOKEN_ENCRYPTION_KEY",
         "for": "Storing channel access safely"},
        {"id": "youtube", "name": "YouTube Data API", "ok": bool(env("YOUTUBE_API_KEY")), "needed": True, "vars": "YOUTUBE_API_KEY",
         "for": "Every tool"},
        {"id": "anthropic", "name": "Claude AI", "ok": bool(env("ANTHROPIC_API_KEY")), "needed": True, "vars": "ANTHROPIC_API_KEY",
         "for": "Written analysis in every tool"},
        {"id": "gemini", "name": "Gemini", "ok": bool(env("GEMINI_API_KEY")), "needed": False, "vars": "GEMINI_API_KEY",
         "for": "Backup transcripts in Reupload Finder, second opinion in Feed Matcher"},
        {"id": "transcripts", "name": "Transcript service", "ok": bool(env("YT_TRANSCRIPT_IO_TOKEN")), "needed": False,
         "vars": "YT_TRANSCRIPT_IO_TOKEN", "for": "Backup transcripts when YouTube blocks the server"},
        {"id": "drive", "name": "Google Drive copies", "ok": bool(env("DRIVE_COPY_URL") and env("DRIVE_COPY_KEY")), "needed": False,
         "vars": "DRIVE_COPY_URL, DRIVE_COPY_KEY", "for": "Keeping Ping's copies of creator reports in a private Drive folder"},
        {"id": "razorpay", "name": "Razorpay" + (" (test mode)" if RAZORPAY_KEY_ID.startswith("rzp_test_") else ""), "needed": False,
         "ok": bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET) and (RAZORPAY_KEY_ID.startswith("rzp_test_") or PAYMENTS_LIVE),
         "vars": "RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET", "for": "Creators buying extra runs"},
        {"id": "email", "name": "Case email", "ok": bool(env("SMTP_HOST") and env("CASE_EMAIL_TO")), "needed": False,
         "vars": "SMTP_HOST, SMTP_USER, SMTP_PASSWORD, CASE_EMAIL_TO", "for": "Emailing Ping Shield cases to the team"},
    ]
