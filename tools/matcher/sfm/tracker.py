"""Experiment Tracker: logs each change and compares suggested-video traffic before vs after.

v0 uses YouTube Studio CSV exports:
  Studio > Analytics > Advanced mode > select our video > Traffic source: 'Suggested videos'
  > set the date range (e.g. 14 days before the change, then 14 days after) > Export > CSV.
The export lists each source video that sent us views.
"""
from __future__ import annotations

import io
import sqlite3
from datetime import datetime

import pandas as pd

from .youtube import extract_video_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel TEXT,
  our_video_id TEXT NOT NULL,
  our_title TEXT,
  target_video_id TEXT NOT NULL,
  target_title TEXT,
  change_date TEXT NOT NULL,
  change_summary TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  experiment_id INTEGER NOT NULL,
  label TEXT NOT NULL,              -- 'before' or 'after'
  source TEXT NOT NULL,             -- source video id or title
  views REAL NOT NULL,
  impressions REAL,
  ctr REAL,
  FOREIGN KEY (experiment_id) REFERENCES experiments(id)
);
CREATE TABLE IF NOT EXISTS rank_checks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  checked_at TEXT NOT NULL,
  channel TEXT,
  keyword TEXT NOT NULL,
  method TEXT NOT NULL,             -- 'live' or 'api'
  region TEXT,
  position INTEGER,                 -- NULL = not found in results
  video_id TEXT,
  video_title TEXT
);
"""


def connect(path: str = "feed_matcher.db") -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False)
    con.executescript(SCHEMA)
    for table in ("experiments", "rank_checks"):  # upgrade older databases
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        if "channel" not in cols:
            con.execute(f"ALTER TABLE {table} ADD COLUMN channel TEXT")
    con.commit()
    return con


def add_experiment(con, our_id, our_title, target_id, target_title, change_date, summary, channel: str = "") -> int:
    cur = con.execute(
        "INSERT INTO experiments (channel, our_video_id, our_title, target_video_id, target_title, change_date, change_summary, created_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (channel, our_id, our_title, target_id, target_title, str(change_date), summary, datetime.now().isoformat(timespec="seconds")),
    )
    con.commit()
    return cur.lastrowid


def list_experiments(con, channel: str | None = None) -> pd.DataFrame:
    if channel:
        return pd.read_sql_query("SELECT * FROM experiments WHERE channel=? ORDER BY id DESC", con, params=(channel,))
    return pd.read_sql_query("SELECT * FROM experiments ORDER BY id DESC", con)


def _find_col(cols, *needles):
    for c in cols:
        lc = c.lower()
        if all(n in lc for n in needles):
            return c
    return None


def parse_studio_csv(data: bytes) -> pd.DataFrame:
    """Normalise a Studio 'Suggested videos' export to columns: source, views, impressions, ctr."""
    df = pd.read_csv(io.BytesIO(data))
    cols = list(df.columns)
    src = _find_col(cols, "traffic source") or _find_col(cols, "source") or _find_col(cols, "video title") or cols[0]
    views = _find_col(cols, "views")
    if views is None:
        raise ValueError(f"No 'Views' column found. Columns: {cols}")
    imp = next((c for c in cols if "impressions" in c.lower() and "click" not in c.lower()), None)
    ctr = _find_col(cols, "click-through") or _find_col(cols, "ctr")
    out = pd.DataFrame({
        "source": df[src].astype(str).str.strip(),
        "views": pd.to_numeric(df[views], errors="coerce").fillna(0),
    })
    out["impressions"] = pd.to_numeric(df[imp], errors="coerce") if imp else None
    out["ctr"] = pd.to_numeric(df[ctr], errors="coerce") if ctr else None
    out = out[~out["source"].str.lower().isin(["total", "nan", ""])]
    # Studio sometimes prefixes ids like 'YT_RELATED.<id>'; keep the id if we can find one
    out["source"] = out["source"].apply(lambda s: extract_video_id(s.split(".")[-1]) or s)
    return out


def save_snapshot(con, experiment_id: int, label: str, df: pd.DataFrame) -> None:
    con.execute("DELETE FROM snapshots WHERE experiment_id=? AND label=?", (experiment_id, label))
    con.executemany(
        "INSERT INTO snapshots (experiment_id, label, source, views, impressions, ctr) VALUES (?,?,?,?,?,?)",
        [
            (experiment_id, label, r.source, float(r.views),
             None if pd.isna(r.impressions) else float(r.impressions),
             None if pd.isna(r.ctr) else float(r.ctr))
            for r in df.itertuples()
        ],
    )
    con.commit()


def compare(con, experiment_id: int, target_video_id: str, target_title: str = "") -> dict:
    snaps = pd.read_sql_query("SELECT * FROM snapshots WHERE experiment_id=?", con, params=(experiment_id,))
    result = {"has_before": False, "has_after": False}
    for label in ("before", "after"):
        s = snaps[snaps.label == label]
        if s.empty:
            continue
        result[f"has_{label}"] = True
        is_target = (s.source == target_video_id) | (
            s.source.str.lower() == (target_title or "").lower() if target_title else False
        )
        result[f"{label}_total_suggested_views"] = float(s.views.sum())
        result[f"{label}_target_views"] = float(s[is_target].views.sum())
        result[f"{label}_target_present"] = bool(is_target.any())
        result[f"{label}_sources"] = int(len(s))
    if result["has_before"] and result["has_after"]:
        b, a = result["before_total_suggested_views"], result["after_total_suggested_views"]
        result["suggested_views_change_%"] = round(100 * (a - b) / b, 1) if b else None
        result["target_now_sending_views"] = result["after_target_present"] and not result["before_target_present"]
    return result


def save_rank_checks(con, rows: list[dict], method: str, region: str, channel: str = "") -> None:
    now = datetime.now().isoformat(timespec="minutes")
    con.executemany(
        "INSERT INTO rank_checks (checked_at, channel, keyword, method, region, position, video_id, video_title) VALUES (?,?,?,?,?,?,?,?)",
        [(now, channel, r["keyword"], method, region, r["our_best_position"], r["our_video_id"], r["our_video"])
         for r in rows if not r.get("error")],
    )
    con.commit()


def rank_history(con, channel: str | None = None) -> pd.DataFrame:
    if channel:
        return pd.read_sql_query("SELECT * FROM rank_checks WHERE channel=? ORDER BY checked_at", con, params=(channel,))
    return pd.read_sql_query("SELECT * FROM rank_checks ORDER BY checked_at", con)


def snapshot_from_rows(rows: list[dict]) -> pd.DataFrame:
    """Analytics API rows ({source, views}) -> the same shape as a Studio CSV snapshot."""
    df = pd.DataFrame(rows or [], columns=["source", "views"])
    df["impressions"] = None
    df["ctr"] = None
    return df

