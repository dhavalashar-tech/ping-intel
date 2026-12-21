"""Save channel reports to a Supabase (Postgres) table through its REST API, using plain `requests`.

Turned on only when SUPABASE_URL and SUPABASE_SERVICE_KEY are set. Storage never blocks a report:
if the database is down or not set up, the creator still gets their report.

YouTube's developer policies allow keeping a creator's authorized data for at most 30 days (then it
must be refreshed or deleted), and require deleting it within 7 days of a request. So every save also
deletes this table's rows older than RETENTION_DAYS, and `delete_channel` removes a creator's rows at once.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import requests

TABLE = "channel_reports"       # full reports (YouTube data): kept 30 days, refreshed or deleted
CREATORS = "creators"            # one row per opted-in channel: encrypted refresh key + settings
TRENDS = "report_trends"         # Ping's own scores per report (no YouTube numbers): the monthly history
SUBSCRIPTIONS = "subscriptions"  # one row per Razorpay monthly plan sign-up (status copied from Razorpay)
COSTS = "report_costs"           # what each report really cost to make (Claude tokens, YouTube units)
RETENTION_DAYS = 30


class StorageError(RuntimeError):
    pass


class Store:
    def __init__(self, url: str, key: str):
        self.root = url.rstrip("/") + "/rest/v1/"
        self.base = self.root + TABLE
        # Supabase's new secret keys (sb_secret_...) are not JWTs and must go only in the `apikey` header;
        # sending them as a Bearer token makes every request fail. Old service_role keys (JWTs, "eyJ...")
        # also need the Authorization header.
        self.headers = {"apikey": key, "Content-Type": "application/json"}
        if key.startswith("eyJ"):
            self.headers["Authorization"] = f"Bearer {key}"

    def _call(self, method: str, params: dict | None = None, json=None, prefer: str = "return=minimal",
              table: str = TABLE):
        try:
            r = requests.request(method, self.root + table, params=params, json=json,
                                 headers={**self.headers, "Prefer": prefer}, timeout=20)
        except requests.RequestException as e:
            raise StorageError(f"database unreachable ({e.__class__.__name__})") from e
        if r.status_code >= 300:
            hint = ""
            if r.status_code in (401, 403):
                hint = " Check SUPABASE_SERVICE_KEY: it must be the secret / service_role key, not the publishable / anon key."
            elif r.status_code == 404 or "PGRST205" in r.text:
                hint = " The table is missing: run db/schema.sql in Supabase's SQL Editor."
            raise StorageError(f"database error {r.status_code} on {table}: {r.text[:200]}.{hint}")
        return r.json() if r.text and method == "GET" else None

    def purge_old(self) -> None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).isoformat()
        self._call("DELETE", {"created_at": f"lt.{cutoff}"})

    def save(self, record: dict) -> None:
        self._call("POST", json=record)
        self._call("POST", json=trend_row(record), table=TRENDS)
        self.purge_old()

    def history(self, channel_id: str, limit: int = 10) -> list[dict]:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).isoformat()
        return self._call("GET", {
            "channel_id": f"eq.{channel_id}", "created_at": f"gte.{cutoff}", "order": "created_at.desc",
            "limit": str(limit),
            "select": "created_at,subscribers,videos_analyzed,comments_analyzed,positive_pct,avg_engagement_pct",
        }) or []

    def delete_channel(self, channel_id: str) -> None:
        """Everything we hold about a channel: reports, history and the stored refresh key."""
        for table in (TABLE, TRENDS, CREATORS):  # subscriptions are kept: they are Ping's own sales records
            self._call("DELETE", {"channel_id": f"eq.{channel_id}"}, table=table)

    # ---- opted-in creators (automatic 30-day refresh) ----
    def upsert_creator(self, row: dict) -> None:
        self._call("POST", {"on_conflict": "channel_id"}, json=row,
                   prefer="resolution=merge-duplicates,return=minimal", table=CREATORS)

    def update_creator(self, channel_id: str, fields: dict) -> None:
        self._call("PATCH", {"channel_id": f"eq.{channel_id}"}, json=fields, table=CREATORS)

    def delete_creator(self, channel_id: str) -> None:
        self._call("DELETE", {"channel_id": f"eq.{channel_id}"}, table=CREATORS)

    def get_creator(self, channel_id: str) -> dict | None:
        rows = self._call("GET", {"channel_id": f"eq.{channel_id}", "limit": "1"}, table=CREATORS)
        return rows[0] if rows else None

    def creators_due(self, days: int = RETENTION_DAYS - 2) -> list[dict]:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        return self._call("GET", {"last_refreshed_at": f"lt.{cutoff}", "order": "last_refreshed_at.asc"},
                          table=CREATORS) or []

    def latest_report(self, channel_id: str) -> dict | None:
        rows = self._call("GET", {"channel_id": f"eq.{channel_id}", "order": "created_at.desc", "limit": "1",
                                  "select": "created_at,language,comments_analyzed,videos_analyzed"})
        return rows[0] if rows else None

    # ---- paywall: monthly plans (Razorpay subscriptions) ----
    def add_subscription(self, row: dict) -> None:
        self._call("POST", json=row, table=SUBSCRIPTIONS)

    def update_subscription(self, sub_id: str, fields: dict) -> None:
        fields = {**fields, "updated_at": datetime.now(timezone.utc).isoformat()}
        self._call("PATCH", {"sub_id": f"eq.{sub_id}"}, json=fields, table=SUBSCRIPTIONS)

    def channel_subscriptions(self, channel_id: str) -> list[dict]:
        return self._call("GET", {"channel_id": f"eq.{channel_id}", "order": "created_at.desc", "limit": "5"},
                          table=SUBSCRIPTIONS) or []

    def all_subscriptions(self) -> list[dict]:
        return self._call("GET", {"select": "sub_id,channel_id,status,amount_inr,test_mode,created_at",
                                  "limit": "5000"}, table=SUBSCRIPTIONS) or []

    def full_reports_since(self, channel_id: str, since_iso: str) -> int:
        rows = self._call("GET", {"channel_id": f"eq.{channel_id}", "kind": "eq.channel", "paid": "is.true",
                                  "created_at": f"gte.{since_iso}", "select": "id"}, table=COSTS) or []
        return len(rows)

    # ---- cost log ----
    def log_cost(self, row: dict) -> None:
        self._call("POST", json=row, table=COSTS)

    def costs(self, since_days: int = 90) -> list[dict]:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=since_days)).isoformat()
        return self._call("GET", {"created_at": f"gte.{cutoff}", "order": "created_at.desc", "limit": "5000"},
                          table=COSTS) or []

    def mark_cost_paid(self, report_ref: str) -> None:
        self._call("PATCH", {"report_ref": f"eq.{report_ref}"}, json={"paid": True}, table=COSTS)

    def free_previews_used(self, channel_id: str, days: int = 30) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        rows = self._call("GET", {"channel_id": f"eq.{channel_id}", "kind": "eq.channel", "preview": "is.true",
                                  "created_at": f"gte.{cutoff}", "select": "id"}, table=COSTS) or []
        return len(rows)

    def trends(self, channel_id: str, limit: int = 12) -> list[dict]:
        return self._call("GET", {"channel_id": f"eq.{channel_id}", "order": "created_at.desc",
                                  "limit": str(limit)}, table=TRENDS) or []


def trend_row(record: dict) -> dict:
    """The monthly history keeps only Ping's own AI analysis (mood %, niche, interests, sponsor categories),
    not YouTube's numbers, which YouTube's rules allow us to hold for 30 days at most."""
    p = record.get("profile") or {}
    return {
        "channel_id": record["channel_id"],
        "positive_pct": record.get("positive_pct"),
        "neutral_pct": record.get("neutral_pct"),
        "negative_pct": record.get("negative_pct"),
        "niche": p.get("niche"),
        "interests": [i.get("name") for i in p.get("interests", [])],
        "sponsor_categories": [f.get("category") for f in p.get("brand_fit", [])],
        "brand_safety": (p.get("brand_safety") or {}).get("rating"),
    }


def brand_card(channel: dict, stats: dict, analytics: dict | None, profile: dict, contact_email: str) -> dict:
    """The fields a brand scans, grouped. Add, remove or rename fields HERE only: they are stored as one
    JSON column (`card`), so changing this list needs no database change."""
    a = analytics or {}
    d = a.get("demographics") or {}
    t = a.get("totals") or {}
    return {
        "channel": {"name": channel.get("title"), "handle": channel.get("handle"), "contact_email": contact_email or None,
                    "niche": profile.get("niche"), "language": profile.get("content_language")},
        "audience": {"age": d.get("age"), "gender": d.get("gender"), "top_countries": a.get("countries"),
                     "top_cities": a.get("cities"), "devices": a.get("devices"), "subscribed_split": a.get("subscribed")},
        "engagement": {"subscribers": channel.get("subscribers"), "avg_views_per_video": stats.get("avg_views_per_video"),
                       "avg_engagement_pct": stats.get("avg_engagement_pct"), "uploads_per_month": stats.get("uploads_per_month"),
                       "watch_hours_90d": t.get("watch_hours"), "avg_view_duration_s": t.get("avg_view_duration_s")},
        "interests": [i.get("name") for i in profile.get("interests", [])],
        "brand_mentions": [b.get("brand") for b in profile.get("brand_mentions", [])],
        "sentiment": profile.get("sentiment"),
        "brand_safety": profile.get("brand_safety"),
        "past_sponsors": [p.get("brand") for p in profile.get("past_sponsors", [])],
        "best_sponsor_categories": [f.get("category") for f in profile.get("brand_fit", [])],
        "sponsor_pitch": profile.get("sponsor_pitch"),
    }


def build_record(channel: dict, videos: list[dict], analytics: dict | None, profile: dict,
                 n_comments: int, usage: dict | None, language: str, stats: dict | None = None,
                 contact_email: str = "") -> dict:
    """What gets stored. Deliberately left out: Google sign-in tokens and the text or authors of viewers' comments."""
    stats = stats or {}
    s = profile.get("sentiment", {})
    keep = ("id", "title", "published_at", "views", "likes", "comment_count", "engagement_pct",
            "avg_view_duration_s", "avg_view_pct", "paid_promotion")
    return {
        "channel_id": channel["id"],
        "channel_title": channel.get("title"),
        "handle": channel.get("handle"),
        "subscribers": channel.get("subscribers"),
        "total_views": channel.get("views"),
        "video_count": channel.get("video_count"),
        "videos_analyzed": len(videos),
        "comments_analyzed": n_comments,
        "positive_pct": s.get("positive_pct"),
        "neutral_pct": s.get("neutral_pct"),
        "negative_pct": s.get("negative_pct"),
        "avg_engagement_pct": round(sum(v["engagement_pct"] for v in videos) / max(len(videos), 1), 2),
        "language": language,
        "niche": profile.get("niche"),
        "contact_email": contact_email or None,
        "card": brand_card(channel, stats, analytics, profile, contact_email),
        "videos": [{k: v.get(k) for k in keep if k in v} for v in videos],
        "analytics": {k: v for k, v in (analytics or {}).items() if k != "errors"},
        "profile": {k: v for k, v in profile.items()},
        "model": (usage or {}).get("model"),
        "input_tokens": (usage or {}).get("input_tokens"),
        "output_tokens": (usage or {}).get("output_tokens"),
    }

