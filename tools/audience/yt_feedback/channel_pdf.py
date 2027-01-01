"""PDF version of the channel-wide audience guide for the creator (shares the look of pdf_report)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .channel import channel_stats, gender_label
from .channel_analyze import ChannelProfile
from .channel_report import DEVICE, SUBS, WHY_LATEST, country, fmt_duration, leaderboard, video_title
from .pdf_report import (COVER, DEEP, ACCENT, ACCENT_SOFT, INK, KAACHING_URL, LINE, MUTED, NEG, NEU, POS, SENT_COLOR,
                         WEBSITE_URL, _display_url, _PDF, _quotes, _short, _stat, clean, design)
from .youtube import Comment, comment_link


def _cover(pdf: _PDF, channel: dict, n_videos: int, n_comments: int):
    lm = pdf.l_margin
    pdf.set_fill_color(*COVER)
    pdf.rect(0, 0, pdf.w, 200, style="F")
    chip_h, logo_h = 14, 8
    pdf.set_fill_color(255, 255, 255)
    chip_w = min(pdf.logo_width(logo_h), 70) + 8
    pdf.rect(lm, 12, chip_w, chip_h, style="F", round_corners=True, corner_radius=2)
    pdf.logo(lm + 4, 15, logo_h)
    pdf.set_font("body", "", 8.5)
    pdf.set_text_color(*DEEP)
    pdf.set_xy(lm, 12)
    pdf.cell(pdf.cw, chip_h, _display_url(WEBSITE_URL), align="R", link=WEBSITE_URL)
    pdf.set_xy(lm, 31)
    pdf.set_font("body", "B", 8.5)
    pdf.set_text_color(*DEEP)
    pdf.cell(0, 5, "YOUR AUDIENCE GUIDE", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1.5)
    pdf.set_font("body", "B", 20)
    pdf.set_text_color(255, 255, 255)
    pdf.multi_cell(0, 9, _short(channel.get("title", ""), 90), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.ln(1.5)
    pdf.set_font("body", "", 9)
    pdf.set_text_color(*DEEP)
    bits = [clean(channel.get("handle", "")), clean(channel.get("niche", "")), clean(channel.get("contact_email", "")),
            f"{n_comments:,} comments read from the {n_videos} latest videos",
            "report " + datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y")]
    pdf.multi_cell(0, 5, "  ·  ".join(b for b in bits if b), new_x="LMARGIN", new_y="NEXT", align="L")
    bottom = pdf.get_y() + 9
    pdf.set_fill_color(255, 255, 255)
    pdf.rect(0, bottom, pdf.w, 200 - bottom + 1, style="F")
    design.on_cover(pdf, bottom)
    pdf.set_y(bottom + 9)


def _tiles(pdf: _PDF, stats: list[tuple[str, str]]):
    gap = 4
    w = (pdf.cw - (len(stats) - 1) * gap) / len(stats)
    y = pdf.get_y()
    for i, (v, l) in enumerate(stats):
        _stat(pdf, pdf.l_margin + i * (w + gap), y, w, v, l)
    pdf.set_y(y + 25)


def _callout(pdf: _PDF, text: str, size: float = 11.5, bold: bool = True):
    y0 = pdf.get_y()
    pdf.set_font("body", "B" if bold else "", size)
    lines = pdf.multi_cell(pdf.cw - 10, size * 0.53, clean(text), dry_run=True, output="LINES", align="L")
    h = 8 + size * 0.53 * len(lines)
    if y0 + h > pdf.h - 25:
        pdf.add_page()
        y0 = pdf.get_y()
    pdf.set_fill_color(*ACCENT_SOFT)
    pdf.rect(pdf.l_margin, y0, pdf.cw, h, style="F", round_corners=True, corner_radius=2)
    pdf.set_fill_color(*ACCENT)
    pdf.rect(pdf.l_margin, y0, 1.4, h, style="F")
    pdf.set_xy(pdf.l_margin + 5, y0 + 4)
    pdf.set_text_color(*INK)
    pdf.multi_cell(pdf.cw - 10, size * 0.53, clean(text), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.set_y(y0 + h + 4)


def _bars(pdf: _PDF, x: float, w: float, title: str, items: list[tuple[str, float]]) -> float:
    """A small labelled bar list in a column starting at x. Returns the y where it ends."""
    y = pdf.get_y()
    pdf.set_xy(x, y)
    pdf.set_font("body", "B", 9.5)
    pdf.set_text_color(*INK)
    pdf.cell(w, 6, title)
    y += 7
    top = max((v for _, v in items), default=1) or 1
    lab, num = 26, 11
    for k, v in items:
        pdf.set_xy(x, y)
        pdf.set_font("body", "", 8.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(lab, 4.6, _short(k, 18))
        bw = w - lab - num - 2
        pdf.set_fill_color(*LINE)
        pdf.rect(x + lab, y + 1.4, bw, 1.9, style="F")
        pdf.set_fill_color(*ACCENT)
        pdf.rect(x + lab, y + 1.4, bw * v / top, 1.9, style="F")
        pdf.set_xy(x + w - num, y)
        pdf.cell(num, 4.6, f"{v:.0f}%", align="R")
        y += 5.2
    return y


def _analytics(pdf: _PDF, a: dict | None):
    pdf.h2(f"Who watches (YouTube Analytics, last {(a or {}).get('days', 90)} days)")
    if not a or not any(a.get(k) for k in ("totals", "demographics", "countries")):
        pdf.para("Private YouTube Analytics were not available, so this profile is based on public numbers and "
                 "comments only.", 9.5, MUTED)
        return
    t = a.get("totals") or {}
    if t:
        _tiles(pdf, [(f"{t['views']:,}", "views"), (f"{t['watch_hours']:,}", "watch hours"),
                     (fmt_duration(t["avg_view_duration_s"]), "avg view time"),
                     (f"+{t['subs_gained'] - t['subs_lost']:,}", "net subscribers")])
    d = a.get("demographics") or {}
    blocks = []
    if d.get("age"):
        blocks.append(("Age", list(d["age"].items())))
    if d.get("gender"):
        blocks.append(("Gender", [(gender_label(k), v) for k, v in d["gender"].items()]))
    if a.get("cities"):
        blocks.append(("Top cities (of all views)", [(c["city"], c["pct"]) for c in a["cities"][:6]]))
    if a.get("countries"):
        blocks.append(("Top countries", [(country(c["country"]), c["pct"]) for c in a["countries"][:6]]))
    extra = [(SUBS.get(k, k), v) for k, v in (a.get("subscribed") or {}).items()]
    extra += [(DEVICE.get(k, k.title()), v) for k, v in list((a.get("devices") or {}).items())[:3]]
    if extra:
        blocks.append(("Viewers and devices", extra))
    if not blocks and not t:
        pdf.para("YouTube hides demographics for smaller channels.", 9.5, MUTED)
    gap = 10
    w = (pdf.cw - gap) / 2
    for i in range(0, len(blocks), 2):
        rows = max(len(b[1]) for b in blocks[i:i + 2])
        if pdf.get_y() + 8 + 5.2 * rows > pdf.h - 25:
            pdf.add_page()
        y0 = pdf.get_y()
        ends = []
        for j, (title, items) in enumerate(blocks[i:i + 2]):
            pdf.set_y(y0)
            ends.append(_bars(pdf, pdf.l_margin + j * (w + gap), w, title, items))
        pdf.set_y(max(ends) + 4)


def _sentiment(pdf: _PDF, profile: ChannelProfile):
    s = profile.sentiment
    tot = max(s.positive_pct + s.neutral_pct + s.negative_pct, 1)
    p, n = round(100 * s.positive_pct / tot), round(100 * s.neutral_pct / tot)
    g = max(0, 100 - p - n)
    pdf.h2("Overall sentiment")
    pdf.para(s.mood, 10)
    pdf.ln(2)
    x, y = pdf.l_margin, pdf.get_y()
    for pct, col in ((p, POS), (n, NEU), (g, NEG)):
        if pct:
            pdf.set_fill_color(*col)
            pdf.rect(x, y, pdf.cw * pct / 100, 6, style="F")
            x += pdf.cw * pct / 100
    pdf.set_y(y + 9)
    pdf.set_font("body", "", 8.5)
    lx = pdf.l_margin
    for label, pct, col in (("Positive", p, POS), ("Neutral", n, NEU), ("Negative", g, NEG)):
        pdf.set_fill_color(*col)
        pdf.rect(lx, pdf.get_y() + 1.3, 2.6, 2.6, style="F")
        pdf.set_xy(lx + 4, pdf.get_y())
        pdf.set_text_color(*MUTED)
        txt = f"{label} {pct}%"
        pdf.cell(pdf.get_string_width(txt) + 8, 5, txt)
        lx = pdf.get_x()
    pdf.ln(7)
    return p


def _videos(pdf: _PDF, videos: list[dict], profile: ChannelProfile):
    pdf.h2("Videos people engage with most")
    pdf.para(f"Engagement = (likes + comments) ÷ views. Mood is the tone of each video's top comments. {WHY_LATEST}",
             8.5, MUTED)
    pdf.ln(2)
    cols = [("Video", pdf.cw - 92, "L"), ("Views", 22, "R"), ("Comments", 24, "R"), ("Engagement", 26, "R"), ("Mood", 20, "R")]

    def head():
        pdf.set_font("body", "B", 8)
        pdf.set_text_color(*MUTED)
        for name, w, al in cols:
            pdf.cell(w, 6, name.upper(), align=al)
        pdf.ln(6)

    head()
    for r in leaderboard(videos, profile, limit=15):
        if pdf.get_y() > pdf.h - 32:
            pdf.add_page()
            head()
        y = pdf.get_y()
        pdf.set_draw_color(*LINE)
        pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
        pdf.set_xy(pdf.l_margin, y + 1.5)
        pdf.set_font("body", "", 9)
        pdf.set_text_color(*INK)
        pdf.cell(cols[0][1] - 3, 5, _short(r["title"], 52), link=f"https://www.youtube.com/watch?v={r['id']}")
        pdf.set_text_color(*INK)
        pdf.cell(cols[1][1], 5, f"{r['views']:,}", align="R")
        pdf.cell(cols[2][1], 5, f"{r['comment_count']:,}", align="R")
        pdf.set_font("body", "B", 9)
        pdf.cell(cols[3][1], 5, f"{r['engagement_pct']:.1f}%", align="R")
        pdf.set_font("body", "", 8.5)
        pdf.set_text_color(*SENT_COLOR.get(r["mood"], NEU))
        pdf.cell(cols[4][1], 5, r["mood"] or "–", align="R")
        if r["mood_note"]:
            pdf.set_xy(pdf.l_margin, y + 6.5)
            pdf.set_font("body", "", 8)
            pdf.set_text_color(*MUTED)
            pdf.cell(cols[0][1] - 3, 4.2, _short(r["mood_note"], 75))
            pdf.set_y(y + 12)
        else:
            pdf.set_y(y + 8)


def _numbered(pdf: _PDF, items: list[str]):
    for i, txt in enumerate(items, 1):
        if pdf.get_y() > pdf.h - 30:
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_font("body", "B", 10)
        pdf.set_text_color(*ACCENT)
        pdf.cell(7, 5.4, f"{i}.")
        pdf.set_xy(pdf.l_margin + 7, y)
        pdf.para(txt, 10, h=5.4)
        pdf.ln(0.8)


def _heading_row(pdf: _PDF, left: str, right: str, right_color):
    if pdf.get_y() > pdf.h - 40:
        pdf.add_page()
    pdf.set_font("body", "B", 10.5)
    pdf.set_text_color(*INK)
    x, y, page = pdf.l_margin, pdf.get_y(), pdf.page_no()
    pdf.multi_cell(pdf.cw - 54, 6, clean(left), new_x="LMARGIN", new_y="NEXT", align="L")      # a long name goes on below, never under the right side
    end = pdf.get_y()
    pdf.set_font("body", "", 8)
    pdf.set_text_color(*right_color)
    right = clean(right)
    while len(right) > 2 and pdf.get_string_width(right) > 50:
        right = right[:-2].rstrip() + "…"
    pdf.set_xy(x + pdf.cw - 50, y if pdf.page_no() == page else end - 6)
    pdf.cell(50, 6, right, align="R")
    pdf.set_xy(x, end)


FEW = 30             # the Engine's own limit (tools/engine/manager.py) below which comments can't speak for an audience


def views_note(a: dict | None, videos: list[dict]) -> str:
    """What to know about the big numbers above, only from the numbers themselves."""
    t = (a or {}).get("totals") or {}
    if not t.get("views"):
        return ""
    each, avg = t["watch_hours"] * 3600 / t["views"], channel_stats(videos).get("avg_views_per_video", 0)
    out = f"These views are for the whole channel, older videos included, and views from ads may be among them. Your {len(videos)} latest videos have {avg:,} views each on average."
    if t.get("avg_view_duration_s") and each < .7 * t["avg_view_duration_s"]:
        out += f" Watch hours shared out over all views give about {each:.0f} seconds, less than the average view time above: YouTube may count views of Shorts differently for the two."
    return out


def _voice(pdf: _PDF, voice: dict, lookup: dict[str, Comment]):
    """Why viewers come back and what they ask for again and again, counted by the Engine (tools/engine/habits.py)."""
    def room(need: float):
        if pdf.get_y() + need > pdf.h - 25:
            pdf.add_page()

    def section(title: str, sub: str, items: list[dict]):
        room(75)
        pdf.h2(title)
        pdf.para(sub, 8.6, MUTED, h=4.4)
        pdf.ln(1.5)
        for x in items:
            room(48)
            pdf.para(x["title"], 10.8, ACCENT, bold=True, h=5.6)
            pdf.para(x["count"], 8.6, MUTED, h=4.4)
            for k in ("detail", "where"):
                if x[k]:
                    pdf.para(x[k], 8.6, MUTED, h=4.4)
            if x["text"]:
                pdf.para(x["text"], 9.8, h=5)
            left = pdf.get_x()
            for c in [lookup[i] for i in x["example_ids"][:2] if i in lookup and any(ch.isalnum() for ch in clean(lookup[i].text))]:
                pdf.set_x(left)
                pdf.quote(c.text, c.likes, comment_link(c.video_id, c.id))
            pdf.ln(2.2)
    if voice["why"]:
        section("Why viewers come back to your channel", "What your videos mean to the people who wrote. A reason counts only when the comment itself says it.", voice["why"])
    if voice["asks"]:
        section("What they ask for again and again", "The same question, wish or problem on more than one of your videos.", voice["asks"])
    if not voice["why"] and not voice["asks"]:
        room(40)
        pdf.h2("Why viewers come back to your channel")
    for t in (voice["note"], voice["empty"]):
        if t:
            pdf.para(t, 8.6, MUTED, h=4.4)


def render_channel_pdf(channel: dict, videos: list[dict], profile: ChannelProfile, lookup: dict[str, Comment],
                       analytics: dict | None = None, usage: dict | None = None, counting: str = "", voice: dict | None = None) -> bytes:
    title = clean(channel.get("title", "")) or "YouTube channel"
    pdf = _PDF(title)
    pdf.set_title(f"Audience guide: {title}")
    pdf.set_author("Ping Network Creator Suite")
    pdf.add_page()
    _cover(pdf, {**channel, "niche": f"{profile.niche} ({profile.content_language})"}, len(videos), len(lookup))

    s = profile.sentiment
    tot = max(s.positive_pct + s.neutral_pct + s.negative_pct, 1)
    subs = "hidden" if channel.get("subscribers") is None else f"{channel['subscribers']:,}"
    st = channel_stats(videos)
    _tiles(pdf, [(subs, "subscribers"), (f"{st.get('avg_views_per_video', 0):,}", "avg views / video"),
                 (f"{st.get('avg_engagement_pct', 0):.1f}%", "avg engagement"),
                 (str(st["uploads_per_month"]) if st.get("uploads_per_month") else "–", "uploads / month"),
                 (f"{round(100 * s.positive_pct / tot)}%", "positive comments")])
    lead = (voice or {}).get("lead")
    _callout(pdf, lead or profile.headline)
    if lead:
        pdf.para(profile.headline, 10.5, bold=True)
        pdf.ln(1)
    pdf.para(profile.summary, 10)
    if len(lookup) < FEW:
        pdf.ln(1.5)
        pdf.para(f"Only {len(lookup)} comments were found on these videos. That is too few to speak for your whole audience, so take what is said about comments as a first hint.", 9, NEG, h=4.8)

    if voice:
        _voice(pdf, voice, lookup)
    pdf.h2("Audience snapshot")
    pdf.para(profile.audience_snapshot, 10)
    _analytics(pdf, analytics)
    if note := views_note(analytics, videos):
        pdf.para(note, 8.6, MUTED, h=4.4)
    _sentiment(pdf, profile)
    _videos(pdf, videos, profile)

    pdf.h2("What the audience cares about")
    for t in profile.interests:
        _heading_row(pdf, t.name, f"{t.sentiment}  ·  ~{t.share_pct}% of comments", SENT_COLOR.get(t.sentiment, NEU))
        share = min(max(t.share_pct, 0), 100) / 100
        pdf.set_fill_color(*LINE)
        pdf.rect(pdf.l_margin, pdf.get_y() + 0.5, pdf.cw, 1.8, style="F")
        pdf.set_fill_color(*ACCENT)
        pdf.rect(pdf.l_margin, pdf.get_y() + 0.5, pdf.cw * share, 1.8, style="F")
        pdf.ln(4)
        pdf.para(t.summary, 9.5)
        _quotes(pdf, t.example_ids, lookup, 1)
        pdf.ln(2)

    pdf.h2("Brands and products viewers mention")
    if not profile.brand_mentions:
        pdf.para("Viewers don't name specific brands yet.", 9.5, MUTED)
    for b in profile.brand_mentions:
        _heading_row(pdf, b.brand, f"{b.kind}  ·  ~{b.mentions} mention{'s' if b.mentions != 1 else ''}", ACCENT)
        pdf.para(b.summary, 9.5)
        _quotes(pdf, b.example_ids, lookup, 1)
        pdf.ln(1.5)

    pdf.h2("Past sponsors")
    if not profile.past_sponsors:
        pdf.para("No past sponsors visible in these videos.", 9.5, MUTED)
    for x in profile.past_sponsors:
        _heading_row(pdf, x.brand, _short(video_title(videos, x.video), 45), MUTED)
        pdf.para(x.evidence, 9.5)
        pdf.ln(1)

    pdf.h2("Brands that could suit your channel")
    fit_col = {"strong": POS, "good": ACCENT, "possible": MUTED}
    for f in profile.brand_fit:
        _heading_row(pdf, f.category, f"{f.fit} fit", fit_col.get(f.fit, MUTED))
        pdf.para(f.why, 9.5)
        if f.example_brands:
            pdf.para("Brands like: " + ", ".join(f.example_brands), 8.5, MUTED, h=4.6)
        _quotes(pdf, f.evidence_ids, lookup, 1)
        pdf.ln(2)

    pdf.h2(f"What a brand may look at first: {profile.brand_safety.rating}")
    _numbered(pdf, profile.brand_safety.notes or ["No concerns found in the comments."])
    pdf.h2("What works on your channel")
    _numbered(pdf, profile.what_works)
    pdf.h2("Your next steps")
    _numbered(pdf, profile.next_steps)

    # ---- the way to brands: Kaaching ----
    if pdf.get_y() > pdf.h - 60:
        pdf.add_page()
    pdf.ln(6)
    y0 = pdf.get_y()
    pdf.set_fill_color(*ACCENT_SOFT)
    pdf.rect(pdf.l_margin, y0, pdf.cw, 24, style="F", round_corners=True, corner_radius=2)
    pdf.set_fill_color(*ACCENT)
    pdf.rect(pdf.l_margin, y0, 1.4, 24, style="F")
    pdf.set_xy(pdf.l_margin + 6, y0 + 4.5)
    pdf.set_font("body", "B", 11)
    pdf.set_text_color(*INK)
    pdf.cell(pdf.cw - 50, 6, "Want Ping to pitch you to brands?")
    pdf.set_xy(pdf.l_margin + 6, y0 + 11.5)
    pdf.set_font("body", "", 9.5)
    pdf.set_text_color(*MUTED)
    lead = "Join Kaaching:  "
    pdf.cell(pdf.get_string_width(lead), 6, lead)
    pdf.set_text_color(*ACCENT)
    pdf.set_font("body", "B", 9.5)
    contact = _display_url(KAACHING_URL)
    pdf.cell(pdf.get_string_width(contact), 6, contact, link=KAACHING_URL)
    bx = pdf.w - pdf.r_margin - 45
    pdf.set_fill_color(*ACCENT)
    pdf.rect(bx, y0 + 7, 40, 10, style="F", round_corners=True, corner_radius=2)
    pdf.set_xy(bx, y0 + 7)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("body", "B", 9)
    pdf.cell(40, 10, "Join Kaaching", align="C", link=KAACHING_URL)
    pdf.set_y(y0 + 30)

    note = (f"How this profile was made: the channel's {len(videos)} latest public videos and their {len(lookup):,} "
            "top comments were read with the YouTube Data API"
            + (", private audience numbers with YouTube Analytics (shared by the creator when they signed in)," if analytics else "")
            + " and analysed by Ping's AI. "
            + ("AI sorted each comment and code counted the mood and the share of each interest. Interests, moods of single videos and brand fit are AI's reading; views, " if counting
               else "Interests, percentages and brand fit are AI estimates; views, ")
            + "likes, comments, quotes and analytics come directly from YouTube.")
    pdf.para(note, 8, MUTED, h=4.2)
    if counting:
        pdf.ln(1)
        pdf.para(counting, 8, MUTED, h=4.2)
    return bytes(pdf.output())

