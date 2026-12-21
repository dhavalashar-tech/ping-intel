"""Render a FeedbackReport as a single self-contained HTML page."""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape

from .analyze import FeedbackReport, Item
from .youtube import Comment

CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--muted:#6b6b66;--line:#e6e4de;--pos:#2f8f5b;--neu:#9a9a92;--neg:#c8463d;--accent:#c4302b}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1f1f1d;--ink:#ecebe6;--muted:#a3a29b;--line:#33322f;--pos:#4fbf83;--neu:#77766f;--neg:#ef6b61;--accent:#ff5c55}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:980px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:17px;margin:0 0 12px}
.meta{color:var(--muted);font-size:13px}.headline{font-size:19px;font-weight:600;margin:20px 0 8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin:16px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(340px,100%),1fr));gap:16px}.grid .card{margin:0}
.bar{display:flex;height:14px;border-radius:7px;overflow:hidden;margin:10px 0 6px}
.bar span{display:block}.legend{display:flex;gap:16px;font-size:13px;color:var(--muted);flex-wrap:wrap}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px}
.theme{border-top:1px solid var(--line);padding:12px 0}.theme:first-of-type{border-top:0;padding-top:0}
.theme-head{display:flex;justify-content:space-between;gap:12px;align-items:baseline}
.pill{font-size:12px;padding:1px 8px;border-radius:99px;border:1px solid var(--line);color:var(--muted);white-space:nowrap}
.pill.positive{color:var(--pos)}.pill.negative{color:var(--neg)}
.share{height:5px;background:var(--line);border-radius:3px;margin:6px 0}.share i{display:block;height:100%;background:var(--accent);border-radius:3px}
ul{margin:0;padding-left:18px}li{margin:6px 0}.count{color:var(--muted);font-size:12px}
blockquote{margin:6px 0 0;padding:4px 10px;border-left:3px solid var(--line);color:var(--muted);font-size:13px}
details summary{cursor:pointer;color:var(--muted);font-size:12px}
footer{color:var(--muted);font-size:12px;margin-top:28px}
"""


def _quotes(ids: list[str], lookup: dict[str, Comment], limit: int = 2) -> str:
    qs = []
    for cid in ids[:limit]:
        c = lookup.get(cid)
        if c:
            t = c.text if len(c.text) <= 220 else c.text[:217] + "..."
            qs.append(f"<blockquote>“{escape(t)}” <span class='count'>· {c.likes} likes</span></blockquote>")
    if not qs:
        return ""
    return f"<details><summary>Example comments</summary>{''.join(qs)}</details>"


def _items(title: str, items: list[Item], lookup: dict[str, Comment]) -> str:
    if not items:
        body = "<p class='meta'>Nothing notable.</p>"
    else:
        body = "<ul>" + "".join(
            f"<li>{escape(i.text)} <span class='count'>· ~{i.mentions} mention{'s' if i.mentions != 1 else ''}</span>"
            f"{_quotes(i.example_ids, lookup)}</li>"
            for i in items
        ) + "</ul>"
    return f"<section class='card'><h2>{escape(title)}</h2>{body}</section>"


def render_html(video: dict, report: FeedbackReport, lookup: dict[str, Comment], usage: dict | None = None) -> str:
    s = report.sentiment
    total = max(s.positive_pct + s.neutral_pct + s.negative_pct, 1)
    p, n, g = (round(100 * x / total) for x in (s.positive_pct, s.neutral_pct, s.negative_pct))

    themes = "".join(
        f"<div class='theme'><div class='theme-head'><strong>{escape(t.name)}</strong>"
        f"<span class='pill {t.sentiment}'>{t.sentiment} · ~{t.share_pct}%</span></div>"
        f"<div class='share'><i style='width:{min(max(t.share_pct, 0), 100)}%'></i></div>"
        f"<div>{escape(t.summary)}</div>{_quotes(t.example_ids, lookup)}</div>"
        for t in report.themes
    )
    ideas = "".join(f"<li>{escape(x)}</li>" for x in report.video_ideas)
    actions = "".join(f"<li>{escape(x)}</li>" for x in report.action_items)
    url = f"https://www.youtube.com/watch?v={escape(video.get('id', ''))}"
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    usage_note = ""
    if usage:
        usage_note = ""  # the AI model and token counts are logged for the team (?page=costs), not shown to creators

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Audience Voice: {escape(video.get('title', 'Video'))}</title><style>{CSS}</style></head><body><main>
<div class="meta">Audience Voice report</div>
<h1>{escape(video.get('title', ''))}</h1>
<div class="meta">{escape(video.get('channel', ''))} · {video.get('views', 0):,} views · {len(lookup):,} comments analyzed · <a href="{url}">open video</a></div>
<p class="headline">{escape(report.headline)}</p>
<p>{escape(report.summary)}</p>

<section class="card"><h2>Overall sentiment</h2><div>{escape(s.mood)}</div>
<div class="bar"><span style="width:{p}%;background:var(--pos)"></span><span style="width:{n}%;background:var(--neu)"></span><span style="width:{g}%;background:var(--neg)"></span></div>
<div class="legend"><span><i class="dot" style="background:var(--pos)"></i>Positive {p}%</span><span><i class="dot" style="background:var(--neu)"></i>Neutral {n}%</span><span><i class="dot" style="background:var(--neg)"></i>Negative {g}%</span></div></section>

<section class="card"><h2>What people are talking about</h2>{themes}</section>

<div class="grid">
{_items("Questions viewers ask", report.questions, lookup)}
{_items("Requests", report.requests, lookup)}
{_items("Complaints", report.complaints, lookup)}
{_items("What they loved", report.praise, lookup)}
</div>

<div class="grid" style="margin-top:16px">
<section class="card"><h2>Next video ideas</h2><ul>{ideas}</ul></section>
<section class="card"><h2>What to do next</h2><ul>{actions}</ul></section>
</div>
<footer>Generated {when}{usage_note}. Percentages and mention counts are AI estimates.</footer>
</main></body></html>"""

