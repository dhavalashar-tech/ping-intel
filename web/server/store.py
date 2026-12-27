"""The suite's own database: people, sessions, limits, usage, jobs, cases. One SQLite file in DATA_DIR."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from . import settings as S

IST = timezone(timedelta(hours=5, minutes=30))
SESSION_DAYS = 14
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, name TEXT, picture TEXT, hd TEXT, first_seen REAL, last_seen REAL);
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, email TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS oauth_states (state TEXT PRIMARY KEY, browser TEXT NOT NULL, kind TEXT NOT NULL, data TEXT, created REAL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT, tool TEXT, month TEXT, job TEXT, at REAL);
CREATE INDEX IF NOT EXISTS usage_i ON usage (email, tool, month);
CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, email TEXT, tool TEXT, title TEXT, status TEXT, step TEXT,
  progress REAL DEFAULT 0, error TEXT, result TEXT, review TEXT, pdf BLOB, pdf_name TEXT, created REAL, finished REAL);
CREATE INDEX IF NOT EXISTS jobs_i ON jobs (email, created);
CREATE TABLE IF NOT EXISTS members (channel_id TEXT, email TEXT, PRIMARY KEY (channel_id, email));
CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, job TEXT, email TEXT, title TEXT, copies INTEGER, emailed INTEGER,
  summary TEXT, csv TEXT, created REAL);
CREATE TABLE IF NOT EXISTS copies (job TEXT PRIMARY KEY, email TEXT, tool TEXT, title TEXT, channel_id TEXT, name TEXT, kind TEXT,
  data BLOB, at REAL, made REAL, drive TEXT DEFAULT '', url TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS decisions (job TEXT, tool TEXT, status TEXT, attempts INTEGER, lines INTEGER, facts INTEGER, corrected INTEGER,
  removed INTEGER, reviewed INTEGER, why TEXT, at REAL);
CREATE TABLE IF NOT EXISTS costs (job TEXT, quota TEXT, status TEXT, calls INTEGER, input INTEGER, output INTEGER, usd REAL, unpriced INTEGER, at REAL);
CREATE TABLE IF NOT EXISTS brand_requests (id TEXT PRIMARY KEY, email TEXT, name TEXT, website TEXT, status TEXT, sells TEXT, topics TEXT, adults TEXT, note TEXT, at REAL, done REAL);
CREATE TABLE IF NOT EXISTS payments (id TEXT PRIMARY KEY, ref TEXT, email TEXT, tool TEXT, amount INTEGER, url TEXT, test INTEGER,
  created REAL, status TEXT DEFAULT 'open', paid REAL, payment_id TEXT DEFAULT '', job TEXT DEFAULT '');
"""


class LimitReached(Exception):
    pass


@contextmanager
def db():
    con = sqlite3.connect(S.DATA_DIR / "ping_intel.db", timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


def init() -> None:
    S.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
        # Anything still "running" was cut off by a restart: say so and give the run back.
        for r in c.execute("SELECT id FROM jobs WHERE status IN ('queued','running')").fetchall():
            c.execute("UPDATE jobs SET status='failed', error=?, finished=? WHERE id=?",
                      ("The server restarted during this run. It wasn't counted, so please run it again.", time.time(), r["id"]))
            _give_back(c, r["id"])
    cleanup()


def cleanup() -> None:
    now = time.time()
    with db() as c:
        c.execute("DELETE FROM sessions WHERE expires<?", (now,))
        c.execute("DELETE FROM oauth_states WHERE created<?", (now - 3600,))
        c.execute("DELETE FROM jobs WHERE created<?", (now - S.RETENTION_DAYS * 86400,))
        c.execute("DELETE FROM decisions WHERE at<?", (now - S.RETENTION_DAYS * 86400,))
        c.execute("DELETE FROM copies WHERE made<?", (now - S.RETENTION_DAYS * 86400,))


# ---------- settings ----------
def get_setting(key: str, default):
    with db() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def set_setting(key: str, value) -> None:
    with db() as c:
        c.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))


def design() -> dict:
    """The design switch and its template. Off until an admin turns it on."""
    return {"on": False, "template": "midnight", "own": None, **get_setting("design", {})}


def design_log(tool: str, why: str) -> None:
    """How often the template was used, and why the standard PDF went out the last time it wasn't."""
    d = get_setting("design_log", {"used": 0, "kept": 0, "last": None})
    d["kept" if why else "used"] += 1
    if why:
        d["last"] = {"tool": tool, "why": why, "at": time.time()}
    set_setting("design_log", d)


def limits() -> dict:
    saved = get_setting("limits", {})
    return {role: {**d, **saved.get(role, {})} for role, d in S.DEFAULT_LIMITS.items()}


def email_limits() -> dict:
    """{email: {tool: runs a month}} for the people who have limits of their own. A tool that isn't named follows the normal limit."""
    return get_setting("email_limits", S.EMAIL_LIMITS)


def access() -> dict:
    """mode: 'team' = Ping staff plus invited emails; 'open' = any Google account signs in as a creator."""
    return {"mode": S.ACCESS, "invited": S.INVITED_EMAILS, **get_setting("access", {})}


# ---------- people and sessions ----------
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def save_user(email: str, name: str, picture: str, hd: str) -> None:
    now = time.time()
    with db() as c:
        c.execute("INSERT INTO users VALUES (?,?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET name=excluded.name, "
                  "picture=excluded.picture, hd=excluded.hd, last_seen=excluded.last_seen", (email, name, picture, hd, now, now))


def new_session(email: str) -> str:
    token = secrets.token_urlsafe(32)
    with db() as c:
        c.execute("INSERT INTO sessions VALUES (?,?,?)", (_hash(token), email, time.time() + SESSION_DAYS * 86400))
    return token


def session_user(token: str) -> dict | None:
    if not token:
        return None
    with db() as c:
        r = c.execute("SELECT u.* FROM sessions s JOIN users u ON u.email=s.email WHERE s.id=? AND s.expires>?",
                      (_hash(token), time.time())).fetchone()
    return dict(r) if r else None


def end_session(token: str) -> None:
    with db() as c:
        c.execute("DELETE FROM sessions WHERE id=?", (_hash(token or ""),))


def new_state(browser: str, kind: str, data: dict) -> str:
    state = secrets.token_urlsafe(32)
    with db() as c:
        c.execute("INSERT INTO oauth_states VALUES (?,?,?,?,?)", (state, _hash(browser), kind, json.dumps(data), time.time()))
    return state


def take_state(state: str, browser: str) -> tuple[str, dict] | None:
    """Single use, ten minutes, and only in the browser that started it."""
    with db() as c:
        r = c.execute("DELETE FROM oauth_states WHERE state=? RETURNING *", (state,)).fetchone()
    if not r or r["browser"] != _hash(browser or "") or time.time() - r["created"] > 600:
        return None
    return r["kind"], json.loads(r["data"])


# ---------- usage and jobs ----------
def month() -> str:
    return datetime.now(IST).strftime("%Y-%m")


def month_words() -> dict:
    """{"month": "December", "resets": "1 January"}, India time."""
    now = datetime.now(IST)
    return {"month": now.strftime("%B"), "resets": (now.replace(day=1) + timedelta(days=32)).strftime("1 %B")}


def used(email: str) -> dict:
    with db() as c:
        rows = c.execute("SELECT tool, COUNT(*) n FROM usage WHERE email=? AND month=? GROUP BY tool", (email, month())).fetchall()
    return {t: 0 for t in S.QUOTAS} | {r["tool"]: r["n"] for r in rows}


def _give_back(c, jid: str) -> None:
    """Failed runs are free, and a paid run can be used again."""
    c.execute("DELETE FROM usage WHERE job=?", (jid,))
    c.execute("UPDATE payments SET job='' WHERE job=?", (jid,))


# ---------- extra runs bought with Razorpay ----------
def add_payment(pid: str, ref: str, email: str, tool: str, amount: int, url: str, test: bool) -> None:
    with db() as c:
        c.execute("INSERT INTO payments (id,ref,email,tool,amount,url,test,created) VALUES (?,?,?,?,?,?,?,?)", (pid, ref, email, tool, amount, url, int(test), time.time()))


def open_payment(email: str, tool: str, amount: int, since: float) -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM payments WHERE email=? AND tool=? AND amount=? AND status='open' AND created>? ORDER BY created DESC LIMIT 1",
                      (email, tool, amount, since)).fetchone()
    return dict(r) if r else None


def unpaid(email: str, since: float) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM payments WHERE email=? AND status='open' AND created>? ORDER BY created DESC LIMIT 5", (email, since))]


def mark_paid(pid: str, payment_id: str) -> bool:
    """True only the first time, so one payment can never add two runs."""
    with db() as c:
        return c.execute("UPDATE payments SET status='paid', paid=?, payment_id=? WHERE id=? AND status='open'", (time.time(), payment_id, pid)).rowcount == 1


def close_payment(pid: str) -> None:
    with db() as c:
        c.execute("UPDATE payments SET status='closed' WHERE id=? AND status='open'", (pid,))


def paid_runs(email: str) -> dict:
    with db() as c:
        return {r["tool"]: r["n"] for r in c.execute("SELECT tool, COUNT(*) n FROM payments WHERE email=? AND status='paid' AND job='' GROUP BY tool", (email,))}


def list_payments() -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute("SELECT email,tool,amount,test,paid,payment_id,job<>'' AS used FROM payments WHERE status='paid' ORDER BY paid DESC LIMIT 500")]


def start_job(email: str, tool: str, title: str, limit: int | None, quota: str = "") -> str:
    """Count the run and create the job in one step, so two quick clicks can't slip past the limit."""
    jid = secrets.token_hex(10)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            n = c.execute("SELECT COUNT(*) FROM usage WHERE email=? AND tool=? AND month=?", (email, quota or tool, month())).fetchone()[0]
            if limit is not None and n >= limit:
                # The free runs are used up: spend a paid one, if there is one.
                if not c.execute("UPDATE payments SET job=? WHERE id=(SELECT id FROM payments WHERE email=? AND tool=? AND status='paid' AND job='' "
                                 "ORDER BY paid LIMIT 1)", (jid, email, quota or tool)).rowcount:
                    raise LimitReached
            else:
                c.execute("INSERT INTO usage (email,tool,month,job,at) VALUES (?,?,?,?,?)", (email, quota or tool, month(), jid, time.time()))
            c.execute("INSERT INTO jobs (id,email,tool,title,status,step,created) VALUES (?,?,?,?,'queued','Waiting to start',?)",
                      (jid, email, tool, title[:200], time.time()))
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise
    return jid


def job_step(jid: str, step: str, progress: float) -> None:
    with db() as c:
        c.execute("UPDATE jobs SET status='running', step=?, progress=? WHERE id=?", (step, min(max(progress, 0), .99), jid))


def job_title(jid: str, title: str) -> None:
    with db() as c:
        c.execute("UPDATE jobs SET title=? WHERE id=?", (title[:200], jid))


def job_done(jid: str, result: dict, pdf: bytes | None, pdf_name: str) -> None:
    with db() as c:
        c.execute("UPDATE jobs SET status='done', step='Done', progress=1, result=?, pdf=?, pdf_name=?, finished=? WHERE id=?",
                  (json.dumps(result, ensure_ascii=False), pdf, pdf_name, time.time(), jid))


def job_failed(jid: str, error: str) -> None:
    with db() as c:
        c.execute("UPDATE jobs SET status='failed', error=?, finished=? WHERE id=?", (error[:600], time.time(), jid))
        _give_back(c, jid)


def add_decision(jid: str, d: dict) -> None:
    """What the Engine decided about a report, for the Admin page. No channel name or report text is kept here."""
    with db() as c:
        c.execute("INSERT INTO decisions (job,tool,status,attempts,lines,facts,corrected,removed,reviewed,why,at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (jid, *(d[k] for k in ("tool", "status", "attempts", "lines", "facts", "corrected", "removed")), int(d["reviewed"]), d["why"][:300], time.time()))


def list_decisions(n: int = 30) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM decisions ORDER BY at DESC LIMIT ?", (n,))]


def ask_brand(email: str, name: str, website: str) -> str:
    """'' when saved, otherwise what is in the way: 'waiting', 'added' or 'many'."""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        rows = [dict(r) for r in c.execute("SELECT email, name, status FROM brand_requests")]
        same = [r for r in rows if r["name"].casefold() == name.casefold()]
        if any(r["status"] == "added" for r in same):
            return "added"
        if any(r["status"] == "new" and r["email"] == email for r in same):
            return "waiting"
        if sum(r["status"] == "new" and r["email"] == email for r in rows) >= 5:
            return "many"
        c.execute("INSERT INTO brand_requests VALUES (?,?,?,?,'new','','','','',?,NULL)", (secrets.token_urlsafe(9), email, name, website, time.time()))
        c.execute("COMMIT")
    return ""


def brand_requests(email: str | None = None) -> list[dict]:
    """Waiting ones first. With an email: only that person's."""
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM brand_requests WHERE ? IS NULL OR email=? ORDER BY status<>'new', at DESC LIMIT 300", (email, email))]


def waiting_brands() -> int:
    with db() as c:
        return c.execute("SELECT COUNT(DISTINCT lower(name)) FROM brand_requests WHERE status='new'").fetchone()[0]


def added_brands() -> list[dict]:
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT name, sells, topics, adults FROM brand_requests WHERE status='added' ORDER BY done DESC")]
    return list({r["name"].casefold(): r for r in reversed(rows)}.values())


def answer_brand(rid: str, status: str, name: str, sells: str, topics: str, adults: str, note: str) -> bool:
    """One answer for everybody who is waiting for the same brand from the same website."""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT * FROM brand_requests WHERE id=?", (rid,)).fetchone()
        if not r:
            return False
        ids = [rid] + [x["id"] for x in c.execute("SELECT id, name FROM brand_requests WHERE status='new' AND website=? AND id<>?", (r["website"], rid)) if x["name"].casefold() == r["name"].casefold()]
        for i in ids:
            c.execute("UPDATE brand_requests SET status=?, name=?, sells=?, topics=?, adults=?, note=?, done=? WHERE id=?", (status, name or r["name"], sells, topics, adults, note, time.time(), i))
        c.execute("COMMIT")
    return True


def add_cost(jid: str, quota: str, status: str, c: dict) -> None:
    """What a run spent on AI. No name, channel or text, so it may stay for a year."""
    with db() as con:
        con.execute("DELETE FROM costs WHERE at<?", (time.time() - 365 * 86400,))
        con.execute("INSERT INTO costs VALUES (?,?,?,?,?,?,?,?,?)", (jid, quota, status, c["calls"], c["input"], c["output"], c["usd"], c["unpriced"], time.time()))


def list_costs() -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute("SELECT quota, COUNT(*) runs, AVG(usd) average, MAX(usd) highest, SUM(usd) total, AVG(calls) calls, SUM(unpriced) unpriced, "
                                           "SUM(status='failed') failed FROM costs GROUP BY quota ORDER BY quota")]


def get_job(jid: str) -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    return dict(r) if r else None


def list_jobs(email: str, tool: str | None = None) -> list[dict]:
    q = "SELECT id,tool,title,status,created,finished,pdf IS NOT NULL AS has_pdf FROM jobs WHERE email=?"
    args: list = [email]
    if tool:
        q, args = q + " AND tool=?", args + [tool]
    with db() as c:
        return [dict(r) for r in c.execute(q + " ORDER BY created DESC LIMIT 50", args)]


def delete_job(jid: str) -> None:
    with db() as c:
        c.execute("DELETE FROM jobs WHERE id=?", (jid,))


def save_review(jid: str, review: dict) -> None:
    with db() as c:
        c.execute("UPDATE jobs SET review=? WHERE id=?", (json.dumps(review), jid))


def running(email: str) -> int:
    with db() as c:
        return c.execute("SELECT COUNT(*) FROM jobs WHERE email=? AND status IN ('queued','running')", (email,)).fetchone()[0]


# ---------- channels a creator may open ----------
def add_member(channel_id: str, email: str) -> None:
    with db() as c:
        c.execute("INSERT OR IGNORE INTO members VALUES (?,?)", (channel_id, email))


def member_channels(email: str) -> set[str]:
    with db() as c:
        return {r["channel_id"] for r in c.execute("SELECT channel_id FROM members WHERE email=?", (email,))}


def forget_channel(channel_id: str) -> None:
    with db() as c:
        c.execute("DELETE FROM members WHERE channel_id=?", (channel_id,))
        c.execute("DELETE FROM copies WHERE channel_id=?", (channel_id,))      # Ping keeps nothing from a removed channel


# ---------- Ping's copies of what creators download ----------
def keep_copy(job: dict, channel_id: str, name: str, kind: str, data: bytes) -> None:
    with db() as c:
        c.execute("INSERT OR REPLACE INTO copies (job,email,tool,title,channel_id,name,kind,data,at,made) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (job["id"], job["email"], job["tool"], job["title"], channel_id, name, kind, data, time.time(), job["created"]))


def copy_sent(jid: str, url: str, ok: bool) -> None:
    with db() as c:
        c.execute("UPDATE copies SET drive=?, url=? WHERE job=?", ("yes" if ok else "failed", url, jid))


def list_copies() -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute("SELECT job,email,tool,title,name,at,drive,url FROM copies ORDER BY at DESC LIMIT 500")]


def get_copy(jid: str) -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM copies WHERE job=?", (jid,)).fetchone()
    return dict(r) if r else None


def delete_copy(jid: str) -> None:
    with db() as c:
        c.execute("DELETE FROM copies WHERE job=?", (jid,))


# ---------- cases, admin ----------
def add_case(**k) -> None:
    with db() as c:
        c.execute("INSERT INTO cases VALUES (:id,:job,:email,:title,:copies,:emailed,:summary,:csv,:created)", {**k, "created": time.time()})


def list_cases() -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute("SELECT id,email,title,copies,emailed,created FROM cases ORDER BY created DESC LIMIT 200")]


def get_case(cid: str) -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM cases WHERE id=?", (cid,)).fetchone()
    return dict(r) if r else None


def usage_table() -> list[dict]:
    with db() as c:
        people = [dict(r) for r in c.execute("SELECT email,name,hd,last_seen FROM users ORDER BY last_seen DESC")]
    return [{**p, "used": used(p["email"])} for p in people]
