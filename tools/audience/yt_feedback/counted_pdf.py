"""The PDF of a counted Audience Voice report (tools/engine/comments.py): what to do first, then the evidence, then how to read it.

Prints only what the report object holds. Every count, share and strength was worked out before it came here."""
from __future__ import annotations

import re

from . import youtube
from .pdf_report import ACCENT, ACCENT_SOFT, CORAL, COVER, INK, LINE, MUTED, NEG, NEU, POS, SOFT, _advice, _contact, _cover, _PDF, _short, clean

FOOT = 22                                               # the page's bottom margin
STRENGTH = {"Strong": ACCENT, "Medium": COVER, "Smaller": MUTED, "Early sign": CORAL}
FEW = 20


def _room(pdf: _PDF, need: float) -> None:
    """Start a new page rather than split a block."""
    if pdf.get_y() + need > pdf.h - FOOT:
        pdf.add_page()


def _height(pdf: _PDF, text: str, size: float, h: float, width: float, bold: bool = False) -> float:
    pdf.set_font("body", "B" if bold else "", size)
    return h * len(pdf.multi_cell(width, h, clean(text), dry_run=True, output="LINES")) if text else 0


def _h2(pdf: _PDF, text: str, after: float, sub: str = "") -> None:
    """A heading that keeps at least `after` mm of its section with it."""
    _room(pdf, 18 + (5 if sub else 0) + after)
    pdf.h2(text)
    if sub:
        pdf.para(sub, 8.6, MUTED, h=4.4)
        pdf.ln(1.5)


def _quoted(pdf: _PDF, video: dict, lookup: dict, ids: list[str], n: int) -> None:
    x = pdf.get_x()
    for c in [lookup[i] for i in ids[:n] if i in lookup and re.search(r"\w", clean(lookup[i].text))]:
        pdf.set_x(x)
        pdf.quote(c.text, c.likes, youtube.comment_link(c.video_id or video.get("id", ""), c.id))


def _tiles(pdf: _PDF, rows: list[tuple[str, str, str]]) -> None:
    gap = 4
    w, y = (pdf.cw - (len(rows) - 1) * gap) / len(rows), pdf.get_y()
    for i, (value, label, more) in enumerate(rows):
        x = pdf.l_margin + i * (w + gap)
        pdf.set_fill_color(*SOFT)
        pdf.rect(x, y, w, 25, style="F", round_corners=True, corner_radius=2)
        pdf.set_xy(x + 4, y + 3)
        pdf.set_font("body", "B", 16)
        pdf.set_text_color(*ACCENT)
        pdf.cell(w - 8, 7, value)
        for dy, text, color in ((11, label, INK), (16.5, more, MUTED)):
            pdf.set_xy(x + 4, y + dy)
            pdf.set_font("body", "", 7.8)
            pdf.set_text_color(*color)
            pdf.cell(w - 6, 5, text)
    pdf.set_xy(pdf.l_margin, y + 30)


def _callout(pdf: _PDF, text: str) -> None:
    h = _height(pdf, text, 12, 6, pdf.cw - 10, True) + 8
    y = pdf.get_y()
    pdf.set_fill_color(*ACCENT_SOFT)
    pdf.rect(pdf.l_margin, y, pdf.cw, h, style="F", round_corners=True, corner_radius=2)
    pdf.set_fill_color(*ACCENT)
    pdf.rect(pdf.l_margin, y, 1.4, h, style="F")
    pdf.set_xy(pdf.l_margin + 5, y + 4)
    pdf.set_font("body", "B", 12)
    pdf.set_text_color(*INK)
    pdf.multi_cell(pdf.cw - 10, 6, clean(text), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.set_y(y + h + 4)


def _chip(pdf: _PDF, x: float, y: float, text: str, color) -> float:
    pdf.set_font("body", "B", 7.6)
    w = pdf.get_string_width(text) + 5
    pdf.set_fill_color(*color)
    pdf.rect(x, y, w, 5.4, style="F", round_corners=True, corner_radius=2.6)
    pdf.set_xy(x, y)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(w, 5.4, text, align="C")
    return w


def _opportunity(pdf: _PDF, n: int, o, video: dict, lookup: dict) -> None:
    left, inner = pdf.l_margin, pdf.cw - 6
    title = o.title or f"A video about: {o.topic}"
    need = 6 + _height(pdf, title, 11.5, 5.8, inner, True) + _height(pdf, o.hook, 9.6, 5, inner) + _height(pdf, o.evidence, 8.6, 4.4, inner) + 22
    _room(pdf, min(need + 24, 120))
    y0, page = pdf.get_y(), pdf.page_no()
    w = _chip(pdf, left + 6, y0, f"{o.strength} demand" if o.strength != "Early sign" else o.strength, STRENGTH.get(o.strength, MUTED))
    pdf.set_xy(left + 6 + w + 3, y0)
    pdf.set_font("body", "", 8.4)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 5.4, f"{o.format}  ·  {_short(o.topic, 60)}")
    pdf.set_left_margin(left + 6)
    pdf.set_xy(left + 6, y0 + 7)
    pdf.para(title, 11.5, ACCENT, bold=True, h=5.8)
    if o.hook:
        pdf.para(f"Opening line: “{o.hook}”", 9.6, h=5)
    pdf.ln(.6)
    pdf.set_fill_color(*LINE)                           # demand, against the biggest need of this same video
    y = pdf.get_y() + 1
    pdf.rect(left + 6, y, 46, 1.8, style="F")
    pdf.set_fill_color(*STRENGTH.get(o.strength, MUTED))
    pdf.rect(left + 6, y, 46 * o.share_of_top / 100, 1.8, style="F")
    pdf.set_xy(left + 55, y - 1.5)
    pdf.set_font("body", "", 7.6)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 4.6, f"{o.share_of_top}% of the comments behind this video's biggest need", new_x="LMARGIN", new_y="NEXT")
    pdf.para(o.evidence, 8.6, MUTED, h=4.4)
    _quoted(pdf, video, lookup, o.example_ids, 2)
    pdf.set_left_margin(left)
    if pdf.page_no() == page:
        pdf.set_fill_color(*ACCENT)
        pdf.rect(left, y0, 1.2, pdf.get_y() - y0 - 1, style="F")
    pdf.set_xy(left, pdf.get_y() + 4)


def _mood(pdf: _PDF, r) -> None:
    s = r.sentiment
    parts = [("Positive", s.positive_pct, POS), ("Neutral or mixed", s.neutral_pct, NEU), ("Negative", s.negative_pct, NEG)]
    _h2(pdf, "Mood of the comments", 30, "The mood of each whole comment. It says how people feel, not whether their question was answered.")
    pdf.para(s.mood, 10)
    if r.counted < FEW or not any(p for _, p, _ in parts):
        return
    pdf.ln(2)
    x, y = pdf.l_margin, pdf.get_y()
    for _, p, color in parts:
        w = pdf.cw * p / 100
        if p:
            pdf.set_fill_color(*color)
            pdf.rect(x, y, w, 7, style="F")
            if w > 11:
                pdf.set_xy(x, y)
                pdf.set_font("body", "B", 8.4)
                pdf.set_text_color(255, 255, 255)
                pdf.cell(w, 7, f"{p}%", align="C")
        x += w
    x = pdf.l_margin
    for label, p, color in parts:
        pdf.set_fill_color(*color)
        pdf.rect(x, y + 10.2, 2.6, 2.6, style="F")
        pdf.set_xy(x + 4, y + 9)
        pdf.set_font("body", "", 8.4)
        pdf.set_text_color(*MUTED)
        text = f"{label} {p}%"
        pdf.cell(pdf.get_string_width(text) + 8, 5, text)
        x = pdf.get_x()
    pdf.set_xy(pdf.l_margin, y + 16)


def _topics(pdf: _PDF, r, video: dict, lookup: dict) -> None:
    _h2(pdf, "What people are talking about", 45, f"Each bar is the share of the {r.counted:,} counted comments that touch the topic. One comment can touch several topics, so the bars can add up to more than the whole.")
    if not r.themes:
        pdf.para("No topic came up clearly.", 9.5, MUTED)
    for t in r.themes:
        _room(pdf, 40)
        y = pdf.get_y()
        pdf.set_font("body", "B", 10.5)
        pdf.set_text_color(*INK)
        pdf.cell(pdf.cw - 80, 6, _short(t.name, 48))
        pdf.set_font("body", "", 8.2)
        pdf.set_text_color(*MUTED)
        pdf.cell(80, 6, t.count, align="R", new_x="LMARGIN", new_y="NEXT")
        y = pdf.get_y() + .5
        bar = pdf.cw - 14
        pdf.set_fill_color(*LINE)
        pdf.rect(pdf.l_margin, y, bar, 2.4, style="F")
        pdf.set_fill_color(*COVER)
        pdf.rect(pdf.l_margin, y, bar * min(t.share_pct, 100) / 100, 2.4, style="F")
        pdf.set_xy(pdf.l_margin + bar, y - 1.4)
        pdf.set_font("body", "B", 8.2)
        pdf.set_text_color(*ACCENT)
        pdf.cell(14, 5, f"{t.share_pct}%" if r.counted >= FEW else "", align="R")
        pdf.set_xy(pdf.l_margin, y + 4)
        if t.summary:
            pdf.para(f"Intent: {t.summary}", 8.8, h=4.6)
        if len(t.moods) == 4:
            a, b, c, d = t.moods
            pdf.para(f"Mood of these comments: {a:,} positive, {b:,} neutral or mixed, {c:,} negative" + (f", {d:,} unclear" if d else "") + ".", 8.8, MUTED, h=4.6)
        pdf.ln(.6)
        _quoted(pdf, video, lookup, t.example_ids, 1)
        pdf.ln(2.5)


def _items(pdf: _PDF, title: str, items: list, total: int, empty: str, video: dict, lookup: dict) -> None:
    more = f"The {len(items)} biggest of {total:,} topics." if total > len(items) else ""
    _h2(pdf, title, 22, more)
    if not items:
        pdf.para(empty, 9.5, MUTED)
    for i, it in enumerate(items, 1):
        _room(pdf, 24)
        y, left = pdf.get_y(), pdf.l_margin
        pdf.set_font("body", "B", 10)
        pdf.set_text_color(*ACCENT)
        pdf.cell(7, 5.2, f"{i}.")
        pdf.set_left_margin(left + 7)
        pdf.set_xy(left + 7, y)
        pdf.para(it.text, 10, bold=True)
        pdf.para(it.count, 8.6, MUTED, h=4.4)
        if it.status:
            pdf.para(it.status, 8.6, MUTED, h=4.4)
        _quoted(pdf, video, lookup, it.example_ids, it.show)
        pdf.set_left_margin(left)
        pdf.set_xy(left, pdf.get_y() + 1.5)


def _table(pdf: _PDF, rows) -> None:
    for text, n in rows:
        _room(pdf, 8)
        y = pdf.get_y()
        pdf.set_font("body", "", 9)
        pdf.set_text_color(*INK)
        pdf.cell(pdf.cw - 20, 6, text)
        pdf.set_font("body", "B", 9)
        pdf.set_text_color(*(CORAL if n and text.startswith("Unresolved") else ACCENT))
        pdf.cell(20, 6, f"{n:,}", align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(*LINE)
        pdf.set_line_width(.2)
        pdf.line(pdf.l_margin, y + 6.4, pdf.w - pdf.r_margin, y + 6.4)
        pdf.set_y(y + 7)


def _bullets(pdf: _PDF, items: list[str]) -> None:
    left = pdf.l_margin
    for x in items:
        _room(pdf, _height(pdf, x, 9, 4.7, pdf.cw - 5) + 1)
        y = pdf.get_y()
        pdf.set_fill_color(*CORAL)
        pdf.ellipse(left + .6, y + 1.7, 1.4, 1.4, style="F")
        pdf.set_left_margin(left + 5)
        pdf.set_xy(left + 5, y)
        pdf.para(x, 9, MUTED, h=4.7)
        pdf.set_left_margin(left)
        pdf.set_xy(left, pdf.get_y() + 1.2)


def render(video: dict, r, lookup: dict) -> bytes:
    title = clean(video.get("title", "")) or "YouTube video"
    pdf = _PDF(title)
    pdf.set_title(f"Comment Analyzer report: {title}")
    pdf.set_author("Ping Network Creator Suite")
    pdf.add_page()
    _cover(pdf, video, title)
    n = r.numbers
    s = lambda k, word: f"{n[k]:,} {word}{'' if n[k] == 1 else 's'}"  # noqa: E731
    _tiles(pdf, [(f"{n['comments']:,}", "different comments", "each counted once"), (f"{n['points']:,}", "classified points", f"across {s('topics', 'topic')}"),
                 (f"{n['asking']:,}", "ask a question", f"in {s('question_topics', 'topic')}"), (f"{n['requesting']:,}", "request something", f"in {s('request_topics', 'topic')}")])
    _callout(pdf, r.headline)
    for x in [x for x in r.summary.split("\n") if x != r.sentiment.mood]:
        pdf.para(x, 10)
        pdf.ln(.8)

    if r.why:
        _h2(pdf, "Why viewers come back", 55, "What this video means to the people who wrote, beside what they ask for. A reason counts only when the comment itself says it.")
        for x in r.why:
            _room(pdf, 14 + _height(pdf, x.text, 9.8, 5, pdf.cw) + 14)
            pdf.para(x.title, 10.8, ACCENT, bold=True, h=5.6)
            pdf.para(x.count, 8.6, MUTED, h=4.4)
            if x.detail:
                pdf.para(x.detail, 8.6, MUTED, h=4.4)
            if x.text:
                pdf.para(x.text, 9.8, h=5)
            _quoted(pdf, video, lookup, x.example_ids, 2)
            pdf.ln(2.2)
    if r.opportunities:
        _h2(pdf, "Audience-driven content opportunities", 60, "Video ideas that come from these comments. Demand compares the needs within this video only. It says nothing about how a new video will do.")
        for i, o in enumerate(r.opportunities, 1):
            _opportunity(pdf, i, o, video, lookup)
    if r.video_ideas or r.action_items:
        _h2(pdf, "Action plan", 30)
        for a in [*r.action_items, *r.video_ideas]:
            _room(pdf, sum(_height(pdf, x, 10, 5.4, pdf.cw - 7) for x in a.split("\n")) + 3)
            y = pdf.get_y()
            pdf.set_draw_color(*ACCENT)
            pdf.set_line_width(.3)
            pdf.rect(pdf.l_margin + .2, y + 1.1, 3.2, 3.2)
            pdf.set_line_width(.2)
            pdf.set_xy(pdf.l_margin + 7, y)
            _advice(pdf, a)
            pdf.ln(2)

    _mood(pdf, r)
    _topics(pdf, r, video, lookup)
    _items(pdf, "Questions viewers ask", r.questions, n["question_topics"], "No question came up.", video, lookup)
    _items(pdf, "What viewers request", r.requests, n["request_topics"], "No clear request.", video, lookup)
    _items(pdf, "Complaints and failed tries", r.complaints, 0, "No notable complaint.", video, lookup)
    _items(pdf, "What viewers loved", r.praise, 0, "No standout praise.", video, lookup)
    top = sorted((c for c in lookup.values() if not c.is_reply and not c.is_owner and c.likes and re.search(r"\w", clean(c.text))), key=lambda c: c.likes, reverse=True)[:5]
    if top:
        _h2(pdf, "Most-liked comments", 22, "Straight from YouTube, not chosen by AI.")
        for c in top:
            pdf.quote(c.text, c.likes, youtube.comment_link(c.video_id or video.get("id", ""), c.id))

    _h2(pdf, "How to read the numbers", 30)
    _bullets(pdf, r.reading)
    if rows := [x for x in r.check if x[1]]:
        _h2(pdf, "How the second AI's check ended", 20, "Lines at zero are left out.")
        _table(pdf, rows)
    _h2(pdf, "Before you rely on this report", 25)
    _bullets(pdf, r.notes)
    _contact(pdf)
    pdf.ln(6)
    total = video.get("comment_count") or 0
    pdf.para(f"How this report was made: {len(lookup):,}{f' of the {total:,}' if total > len(lookup) else ''} public comments were read with the YouTube Data API. AI labelled each comment, "
             "and words the summary, tips, titles and opening lines where there are any; code made every count. Quotes and like counts are taken directly from YouTube.", 8, MUTED, h=4.2)
    return bytes(pdf.output())
