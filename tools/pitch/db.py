"""Storage for Ping Pitch.

SQLite is used so the app runs with zero setup. For production, swap this
module for Postgres / Supabase (same function names) - see README.
Refresh tokens are always stored encrypted (Fernet / AES).
"""
import datetime as dt
import secrets
import sqlite3

from cryptography.fernet import Fernet

DB_PATH = "ping_connect.db"
_fernet = None


def init(encryption_key: str, path: str = DB_PATH):
    global _fernet, DB_PATH
    DB_PATH = path
    _fernet = Fernet(encryption_key.encode() if isinstance(encryption_key, str) else encryption_key)
    with _conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS channels (
                channel_id            TEXT PRIMARY KEY,
                owner_email           TEXT NOT NULL,
                added_by              TEXT,
                note                  TEXT,
                status                TEXT NOT NULL DEFAULT 'pending',  -- pending | connected | revoked
                channel_title         TEXT,
                thumbnail             TEXT,
                granted_scopes        TEXT,
                connected_google_email TEXT,
                refresh_token_enc     TEXT,
                created_at            TEXT,
                connected_at          TEXT,
                last_error            TEXT
            );
            CREATE TABLE IF NOT EXISTS invites (
                token           TEXT PRIMARY KEY,
                channel_id      TEXT NOT NULL,
                include_revenue INTEGER NOT NULL DEFAULT 1,
                created_at      TEXT,
                expires_at      TEXT,
                used_at         TEXT
            );
            CREATE TABLE IF NOT EXISTS studio_viewers (
                channel_id  TEXT PRIMARY KEY,
                filename    TEXT,
                data_json   TEXT NOT NULL,
                uploaded_at TEXT
            );
            CREATE TABLE IF NOT EXISTS ai_usage (
                channel_id TEXT NOT NULL,
                day        TEXT NOT NULL,
                n          INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (channel_id, day)
            );
            CREATE TABLE IF NOT EXISTS reports (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id    TEXT NOT NULL,
                channel_title TEXT,
                mode          TEXT,
                period_start  TEXT,
                period_end    TEXT,
                with_voice    INTEGER NOT NULL DEFAULT 0,
                source        TEXT,            -- 'creator' | 'team'
                sha           TEXT NOT NULL,
                pdf           BLOB NOT NULL,
                created_at    TEXT,
                UNIQUE (channel_id, sha)
            );
            """
        )


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def _now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


# ---------- encryption ----------
def encrypt(text: str) -> str:
    return _fernet.encrypt(text.encode()).decode()


def decrypt(text: str) -> str:
    return _fernet.decrypt(text.encode()).decode()


# ---------- channels ----------
def upsert_channel(channel_id, owner_email, added_by="", note=""):
    with _conn() as c:
        existing = c.execute("SELECT status FROM channels WHERE channel_id=?", (channel_id,)).fetchone()
        if existing:
            c.execute(
                "UPDATE channels SET owner_email=?, added_by=?, note=? WHERE channel_id=?",
                (owner_email, added_by, note, channel_id),
            )
        else:
            c.execute(
                "INSERT INTO channels (channel_id, owner_email, added_by, note, status, created_at) "
                "VALUES (?,?,?,?, 'pending', ?)",
                (channel_id, owner_email, added_by, note, _now().isoformat()),
            )


def get_channel(channel_id):
    with _conn() as c:
        r = c.execute("SELECT * FROM channels WHERE channel_id=?", (channel_id,)).fetchone()
        return dict(r) if r else None


def list_channels():
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM channels ORDER BY created_at DESC")]


def mark_connected(channel_id, title, thumbnail, scopes, google_email, refresh_token_enc):
    with _conn() as c:
        c.execute(
            "UPDATE channels SET status='connected', channel_title=?, thumbnail=?, granted_scopes=?, "
            "connected_google_email=?, refresh_token_enc=?, connected_at=?, last_error=NULL WHERE channel_id=?",
            (title, thumbnail, " ".join(scopes), google_email, refresh_token_enc, _now().isoformat(), channel_id),
        )


def set_status(channel_id, status, error=None):
    with _conn() as c:
        c.execute("UPDATE channels SET status=?, last_error=? WHERE channel_id=?", (status, error, channel_id))


def delete_channel(channel_id):
    with _conn() as c:
        c.execute("DELETE FROM invites WHERE channel_id=?", (channel_id,))
        c.execute("DELETE FROM studio_viewers WHERE channel_id=?", (channel_id,))
        c.execute("DELETE FROM channels WHERE channel_id=?", (channel_id,))


# ---------- invites ----------
def create_invite(channel_id, include_revenue=True, valid_days=7) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    with _conn() as c:
        c.execute(
            "INSERT INTO invites (token, channel_id, include_revenue, created_at, expires_at) VALUES (?,?,?,?,?)",
            (token, channel_id, int(include_revenue), now.isoformat(),
             (now + dt.timedelta(days=valid_days)).isoformat()),
        )
    return token


def get_invite(token):
    if not token:
        return None
    with _conn() as c:
        r = c.execute("SELECT * FROM invites WHERE token=?", (token,)).fetchone()
        return dict(r) if r else None


def invite_usable(inv) -> bool:
    if not inv or inv["used_at"]:
        return False
    return dt.datetime.fromisoformat(inv["expires_at"]) > _now()


def use_invite(token):
    with _conn() as c:
        c.execute("UPDATE invites SET used_at=? WHERE token=?", (_now().isoformat(), token))


# ---------- AI usage (daily cap for self-serve creators) ----------
def ai_used(channel_id, day):
    with _conn() as c:
        r = c.execute("SELECT n FROM ai_usage WHERE channel_id=? AND day=?", (channel_id, day)).fetchone()
        return r["n"] if r else 0


def ai_add(channel_id, day):
    with _conn() as c:
        c.execute("INSERT INTO ai_usage (channel_id, day, n) VALUES (?,?,1) "
                  "ON CONFLICT(channel_id, day) DO UPDATE SET n = n + 1", (channel_id, day))


# ---------- New / casual / regular viewers uploaded from YouTube Studio ----------
def save_studio(channel_id, filename, data_json):
    with _conn() as c:
        c.execute("INSERT INTO studio_viewers (channel_id, filename, data_json, uploaded_at) VALUES (?,?,?,?) "
                  "ON CONFLICT(channel_id) DO UPDATE SET filename=excluded.filename, data_json=excluded.data_json, "
                  "uploaded_at=excluded.uploaded_at", (channel_id, filename, data_json, _now().isoformat()))


def get_studio(channel_id):
    with _conn() as c:
        r = c.execute("SELECT * FROM studio_viewers WHERE channel_id=?", (channel_id,)).fetchone()
        return dict(r) if r else None


def delete_studio(channel_id):
    with _conn() as c:
        c.execute("DELETE FROM studio_viewers WHERE channel_id=?", (channel_id,))


# ---------- saved report copies ----------
def save_report(channel_id, channel_title, mode, period_start, period_end, with_voice, source, pdf_bytes):
    """Keep a copy of a generated PDF. Deduplicated by content hash per channel, so the same
    report rendered again on a page rerun is not stored twice. Returns the content sha."""
    import hashlib
    sha = hashlib.sha256(pdf_bytes).hexdigest()
    with _conn() as c:
        c.execute(
            "INSERT OR IGNORE INTO reports "
            "(channel_id, channel_title, mode, period_start, period_end, with_voice, source, sha, pdf, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (channel_id, channel_title, mode, str(period_start), str(period_end),
             int(bool(with_voice)), source, sha, sqlite3.Binary(pdf_bytes), _now().isoformat()))
    return sha


def list_reports(channel_id=None, limit=500):
    cols = ("id, channel_id, channel_title, mode, period_start, period_end, with_voice, source, "
            "created_at, length(pdf) AS size")
    with _conn() as c:
        if channel_id:
            rows = c.execute(f"SELECT {cols} FROM reports WHERE channel_id=? ORDER BY created_at DESC LIMIT ?",
                             (channel_id, limit)).fetchall()
        else:
            rows = c.execute(f"SELECT {cols} FROM reports ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def get_report(report_id):
    with _conn() as c:
        r = c.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        return dict(r) if r else None

