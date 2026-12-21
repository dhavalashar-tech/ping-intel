"""On-page (HTML) version of the channel-wide brand-ready audience profile."""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape

from .channel import channel_stats, gender_label
from .channel_analyze import ChannelProfile
from .report import CSS, _quotes
from .youtube import Comment

COUNTRIES = {
    "IN": "India", "US": "United States", "GB": "United Kingdom", "AE": "UAE", "CA": "Canada", "AU": "Australia",
    "NP": "Nepal", "BD": "Bangladesh", "PK": "Pakistan", "LK": "Sri Lanka", "SA": "Saudi Arabia", "SG": "Singapore",
    "MY": "Malaysia", "ID": "Indonesia", "PH": "Philippines", "DE": "Germany", "FR": "France", "QA": "Qatar",
    "KW": "Kuwait", "OM": "Oman", "BH": "Bahrain", "NZ": "New Zealand", "ZA": "South Africa", "NG": "Nigeria",
    "KE": "Kenya", "BR": "Brazil", "MX": "Mexico", "IT": "Italy", "ES": "Spain", "NL": "Netherlands",
}
DEVICE = {"MOBILE": "Mobile", "TV": "TV", "DESKTOP": "Computer", "TABLET": "Tablet", "GAME_CONSOLE": "Console"}
WHY_LATEST = ("Why the latest videos: brands pay for the audience a creator has today, and recent videos show "
              "who is watching now and what they care about.")
SUBS = {"SUBSCRIBED": "Subscribers", "UNSUBSCRIBED": "Non-subscribers"}

EXTRA_CSS = """
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:7px 6px;border-top:1px solid var(--line)}
th{color:var(--muted);font-weight:600;font-size:12px;border-top:0}td.n,th.n{text-align:right;white-space:nowrap}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:16px 0}
.tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.tile b{display:block;font-size:20px}.tile span{color:var(--muted);font-size:12px;text-transform:uppercase}
.hbar{display:grid;grid-template-columns:110px 1fr 48px;gap:8px;align-items:center;font-size:13px;margin:4px 0}
.hbar .share{margin:0}.pitch{white-space:pre-wrap;background:var(--bg);border-radius:8px;padding:12px}
"""


def country(code: str) -> str:
    return COUNTRIES.get(code, code)


def fmt_duration(s: int) -> str:
    return f"{s // 60}:{s % 60:02d}"


def video_title(videos: list[dict], ref: str) -> str:
    """Turn an AI video ref like 'v3' back into the video's title."""
    try:
        return videos[int(ref.lstrip("v")) - 1]["title"]
    except (ValueError, IndexError, KeyError):
        return ref


def leaderboard(videos: list[dict], profile: ChannelProfile, limit: int | None = None) -> list[dict]:
    """Videos sorted by engagement rate, each with its comment mood from the AI (if any)."""
    moods = {m.video: m for m in profile.video_moods}
    rows = []
    for i, v in enumerate(videos, 1):
        m = moods.get(f"v{i}")
        rows.append({**v, "mood": m.sentiment if m else "", "mood_note": m.note if m else ""})
    rows.sort(key=lambda r: r["engagement_pct"], reverse=True)
    return rows[:limit] if limit else rows


def _bars(items: list[tuple[str, float]]) -> str:
    top = max((v for _, v in items), default=1) or 1
    return "".join(
        f"<div class='hbar'><span>{escape(k)}</span><div class='share'><i style='width:{100 * v / top:.0f}%'></i></div>"
        f"<span class='count'>{v:.0f}%</span></div>" for k, v in items)


def _analytics_html(a: dict | None) -> str:
    if not a or not any(a.get(k) for k in ("totals", "demographics", "countries")):
        return ("<section class='card'><h2>Who watches</h2><p class='meta'>Private YouTube Analytics were not "
                "available, so this profile is based on public numbers and comments only.</p></section>")
    out = [f"<section class='card'><h2>Who watches <span class='count'>(YouTube Analytics, last {a.get('days', 90)} days)</span></h2>"]
    t = a.get("totals") or {}
    if t:
        tiles = [(f"{t['views']:,}", "views"), (f"{t['watch_hours']:,}", "watch hours"),
                 (fmt_duration(t["avg_view_duration_s"]), "avg view time"),
                 (f"+{t['subs_gained'] - t['subs_lost']:,}", "net subscribers")]
        out.append("<div class='tiles'>" + "".join(f"<div class='tile'><b>{v}</b><span>{l}</span></div>" for v, l in tiles) + "</div>")
    d = a.get("demographics") or {}
    cols = []
    if d.get("age"):
        cols.append("<div><h3>Age</h3>" + _bars(list(d["age"].items())) + "</div>")
    if d.get("gender"):
        cols.append("<div><h3>Gender</h3>" + _bars([(gender_label(k), v) for k, v in d["gender"].items()]) + "</div>")
    if a.get("cities"):
        cols.append("<div><h3>Top cities</h3>" + _bars([(c["city"], c["pct"]) for c in a["cities"][:6]]) + "</div>")
    if a.get("countries"):
        cols.append("<div><h3>Top countries</h3>" + _bars([(country(c["country"]), c["pct"]) for c in a["countries"][:6]]) + "</div>")
    extra = []
    if a.get("subscribed"):
        extra += [(SUBS.get(k, k), v) for k, v in a["subscribed"].items()]
    if a.get("devices"):
        extra += [(DEVICE.get(k, k.title()), v) for k, v in list(a["devices"].items())[:3]]
    if extra:
        cols.append("<div><h3>Viewers and devices</h3>" + _bars(extra) + "</div>")
    if cols:
        out.append("<div class='grid'>" + "".join(cols) + "</div>")
    elif not t:
        out.append("<p class='meta'>YouTube hides demographics for smaller channels.</p>")
    out.append("</section>")
    return "".join(out)


def render_channel_html(channel: dict, videos: list[dict], profile: ChannelProfile, lookup: dict[str, Comment],
                        analytics: dict | None = None, usage: dict | None = None) -> str:
    s = profile.sentiment
    tot = max(s.positive_pct + s.neutral_pct + s.negative_pct, 1)
    p, n = round(100 * s.positive_pct / tot), round(100 * s.neutral_pct / tot)
    g = max(0, 100 - p - n)
    subs = "hidden" if channel.get("subscribers") is None else f"{channel['subscribers']:,}"
    rows = "".join(
        f"<tr><td><a href='https://www.youtube.com/watch?v={escape(r['id'])}'>{escape(r['title'])}</a>"
        f"<div class='count'>{escape(r['mood_note'])}</div></td><td class='n'>{r['views']:,}</td>"
        f"<td class='n'>{r['comment_count']:,}</td><td class='n'>{r['engagement_pct']:.1f}%</td>"
        f"<td><span class='pill {escape(r['mood'])}'>{escape(r['mood'] or '–')}</span></td></tr>"
        for r in leaderboard(videos, profile))
    interests = "".join(
        f"<div class='theme'><div class='theme-head'><strong>{escape(t.name)}</strong>"
        f"<span class='pill {t.sentiment}'>{t.sentiment} · ~{t.share_pct}%</span></div>"
        f"<div class='share'><i style='width:{min(max(t.share_pct, 0), 100)}%'></i></div>"
        f"<div>{escape(t.summary)}</div>{_quotes(t.example_ids, lookup)}</div>" for t in profile.interests)
    mentions = "".join(
        f"<li><strong>{escape(b.brand)}</strong> <span class='count'>({escape(b.kind)}, ~{b.mentions})</span>: "
        f"{escape(b.summary)}{_quotes(b.example_ids, lookup, 1)}</li>" for b in profile.brand_mentions
    ) or "<li class='meta'>Viewers don't name specific brands yet.</li>"
    fits = "".join(
        f"<div class='theme'><div class='theme-head'><strong>{escape(f.category)}</strong>"
        f"<span class='pill {'positive' if f.fit == 'strong' else ''}'>{escape(f.fit)} fit</span></div>"
        f"<div>{escape(f.why)}</div><div class='count'>Brands like: {escape(', '.join(f.example_brands))}</div>"
        f"{_quotes(f.evidence_ids, lookup, 1)}</div>" for f in profile.brand_fit)
    st = channel_stats(videos)
    glance = [(subs, "subscribers"), (f"{st.get('avg_views_per_video', 0):,}", "avg views / video"),
              (f"{st.get('avg_engagement_pct', 0):.1f}%", "avg engagement"),
              (f"{st['uploads_per_month']}" if st.get("uploads_per_month") else "–", "uploads / month")]
    glance_html = "<div class='tiles'>" + "".join(f"<div class='tile'><b>{escape(v)}</b><span>{l}</span></div>" for v, l in glance) + "</div>"
    sponsors = "".join(f"<li><strong>{escape(x.brand)}</strong> <span class='count'>({escape(video_title(videos, x.video))})</span>: {escape(x.evidence)}</li>"
                       for x in profile.past_sponsors) or "<li class='meta'>No past sponsors visible in these videos.</li>"
    contact = f" · contact: {escape(channel['contact_email'])}" if channel.get("contact_email") else ""
    safety = "".join(f"<li>{escape(x)}</li>" for x in profile.brand_safety.notes) or "<li>No concerns found.</li>"
    works = "".join(f"<li>{escape(x)}</li>" for x in profile.what_works)
    steps = "".join(f"<li>{escape(x)}</li>" for x in profile.next_steps)
    when = datetime.now(timezone.utc).strftime("%d %b %Y")
    usage_note = ""  # the AI model and token counts are logged for the team (?page=costs), not shown to creators
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Brand-ready audience profile: {escape(channel.get('title', ''))}</title><style>{CSS}{EXTRA_CSS}</style></head><body><main>
<div class="meta">BRAND-READY AUDIENCE PROFILE</div>
<h1>{escape(channel.get('title', ''))}</h1>
<div class="meta">{escape(channel.get('handle', ''))} · {escape(profile.niche)} · {escape(profile.content_language)}{contact}</div>
<div class="meta">{channel.get('views', 0):,} total views · {len(videos)} latest videos · {len(lookup):,} comments read</div>
{glance_html}
<p class="headline">{escape(profile.headline)}</p>
<p>{escape(profile.summary)}</p>
<section class="card"><h2>Audience snapshot</h2><p>{escape(profile.audience_snapshot)}</p></section>
{_analytics_html(analytics)}
<section class="card"><h2>Overall sentiment</h2><div>{escape(s.mood)}</div>
<div class="bar"><span style="width:{p}%;background:var(--pos)"></span><span style="width:{n}%;background:var(--neu)"></span><span style="width:{g}%;background:var(--neg)"></span></div>
<div class="legend"><span><i class="dot" style="background:var(--pos)"></i>Positive {p}%</span><span><i class="dot" style="background:var(--neu)"></i>Neutral {n}%</span><span><i class="dot" style="background:var(--neg)"></i>Negative {g}%</span></div></section>
<section class="card"><h2>Videos people engage with most</h2><p class="meta">Engagement = (likes + comments) ÷ views. {escape(WHY_LATEST)}</p>
<table><tr><th>Video</th><th class="n">Views</th><th class="n">Comments</th><th class="n">Engagement</th><th>Mood</th></tr>{rows}</table></section>
<section class="card"><h2>What the audience cares about</h2>{interests}</section>
<section class="card"><h2>Brands and products viewers mention</h2><ul>{mentions}</ul></section>
<section class="card"><h2>Past sponsors</h2><ul>{sponsors}</ul></section>
<section class="card"><h2>Brand fit</h2>{fits}</section>
<section class="card"><h2>Ready-to-send sponsor pitch</h2><div class="pitch">{escape(profile.sponsor_pitch)}</div></section>
<div class="grid">
<section class="card"><h2>Brand safety: {escape(profile.brand_safety.rating)}</h2><ul>{safety}</ul></section>
<section class="card"><h2>What works on this channel</h2><ul>{works}</ul></section>
</div>
<section class="card"><h2>Next steps to win brand deals</h2><ul>{steps}</ul></section>
<footer>Generated {when}{usage_note}. Percentages, interests and brand fit are AI estimates; views, likes, comments and analytics come from YouTube.</footer>
</main></body></html>"""

