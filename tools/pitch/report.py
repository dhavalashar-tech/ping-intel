"""PDF channel report for Ping Pitch (fpdf2 + matplotlib)."""
import unicodedata
import datetime as dt
import io
from pathlib import Path
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
import pandas as pd  # noqa: E402
from fpdf import FPDF  # noqa: E402

from tools.engine import design
from tools.pitch import organic

try:
    import pycountry  # noqa: E402
except ImportError:      # names fall back to the short list below
    pycountry = None

_HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(_HERE, "fonts") if os.path.isdir(os.path.join(_HERE, "fonts")) else _HERE

# One Ping look for every PDF and the website: blue covers, navy text, coral accents.
LOGO = Path(__file__).resolve().parent.parent / "audience" / "yt_feedback" / "assets" / "ping-logo.png"
BLUE = (66, 148, 248)     # covers
DEEP = (4, 18, 71)        # small text on blue
NAVY = (17, 42, 140)
ACCENT = (255, 104, 73)   # coral: stripes, bars, highlights
GREY = (110, 117, 128)
LIGHT = (236, 245, 253)
LINE = (227, 233, 243)

# ---- Diagnosis-report palette (matches Shweta's mockup); applied only while _DIAG is True ----
RED_DEEP = NAVY             # call-to-action band
RED = (196, 58, 29)        # the same coral, dark enough to read as text
SKY = (234, 242, 251)      # pale-blue tile / "what this tells us" box
SKY_HEAD = (219, 233, 248)  # table header fill
SKY_INK = (38, 92, 162)    # blue headings / table-header text
ROSE = (255, 240, 235)     # pale coral "action points" box
CHART_BLUE = BLUE
_DIAG = False              # set True around the diagnosis body so shared helpers restyle

TRAFFIC_NAMES = {
    "YT_SEARCH": "YouTube search", "RELATED_VIDEO": "Suggested videos", "SUBSCRIBER": "Browse features (home, subscriptions)",
    "EXT_URL": "External websites & apps", "NO_LINK_OTHER": "Direct or unknown", "PLAYLIST": "Playlists",
    "YT_CHANNEL": "Channel pages", "YT_OTHER_PAGE": "Other YouTube features", "NOTIFICATION": "Notifications",
    "SHORTS": "Shorts feed", "END_SCREEN": "End screens", "ADVERTISING": "YouTube advertising",
    "HASHTAGS": "Hashtag pages", "LIVE_REDIRECT": "Live redirects", "PRODUCT_PAGE": "Product pages",
    "SOUND_PAGE": "Sound pages", "CAMPAIGN_CARD": "Campaign cards", "VIDEO_REMIXES": "Remixes",
    "ANNOTATION": "Annotations", "NO_LINK_EMBEDDED": "Embedded players", "IMMERSIVE_LIVE": "Immersive live",
}
COUNTRY_NAMES = {
    "IN": "India", "US": "United States", "AE": "UAE", "GB": "United Kingdom", "CA": "Canada", "AU": "Australia",
    "SA": "Saudi Arabia", "PK": "Pakistan", "BD": "Bangladesh", "NP": "Nepal", "LK": "Sri Lanka", "SG": "Singapore",
    "MY": "Malaysia", "QA": "Qatar", "KW": "Kuwait", "OM": "Oman", "BH": "Bahrain", "DE": "Germany", "FR": "France",
    "IT": "Italy", "ES": "Spain", "NL": "Netherlands", "NZ": "New Zealand", "ZA": "South Africa", "NG": "Nigeria",
    "KE": "Kenya", "ID": "Indonesia", "PH": "Philippines", "VN": "Vietnam", "TH": "Thailand", "JP": "Japan",
    "KR": "South Korea", "BR": "Brazil", "MX": "Mexico", "AR": "Argentina", "CO": "Colombia", "PE": "Peru",
    "CL": "Chile", "PL": "Poland", "TR": "Turkey", "EG": "Egypt", "RU": "Russia", "UA": "Ukraine", "IE": "Ireland",
    "SE": "Sweden", "NO": "Norway", "CH": "Switzerland", "BE": "Belgium", "PT": "Portugal", "IL": "Israel",
    "HK": "Hong Kong", "TW": "Taiwan", "FJ": "Fiji", "MU": "Mauritius", "TT": "Trinidad & Tobago", "GY": "Guyana",
}


def _country(code):
    if code in COUNTRY_NAMES:
        return COUNTRY_NAMES[code]
    if pycountry:
        c = pycountry.countries.get(alpha_2=str(code))
        if c:
            return getattr(c, "common_name", None) or c.name
    return str(code)


def _n(v):
    try:
        return f"{int(round(float(v))):,}"
    except (TypeError, ValueError):
        return "–"


def _pl(n, word, plural=None):
    """1 like / 2 likes."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    return f"{n:,} {word if n == 1 else (plural or word + 's')}"


def _age(label):
    """'age65-' -> '65+', 'age25-34' -> '25-34'."""
    t = str(label).replace("age", "")
    return t[:-1] + "+" if t.endswith("-") else t


FORMAT_NAMES = {"shorts": "Shorts", "videoondemand": "Long-form", "livestream": "Live streams", "story": "Stories"}


def _format_name(v):
    """creatorContentType value -> readable name (older uploads come back as 'unspecified')."""
    k = str(v).lower().replace("_", "").replace(" ", "")
    return FORMAT_NAMES.get(k, "Other / older uploads")


def _dur(v):
    try:
        v = int(v)
        return f"{v // 60}:{v % 60:02d}"
    except (TypeError, ValueError):
        return "–"


def _money(v):
    try:
        return f"${float(v):,.2f}"
    except (TypeError, ValueError):
        return "–"


def _today():
    """Today in India. The server's own clock runs on UTC, which is still yesterday until 5:30 in the morning."""
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()


class Report(design.Look, FPDF):
    footer_text = ""

    def _render_styled_text_line(self, *a, **k):
        """fpdf2 2.9 forgets to choose a font again after a line that used a second one (Hindi in an English line), and what follows is invisible."""
        self.current_font_is_set_on_page = False
        return super()._render_styled_text_line(*a, **k)

    def multi_cell(self, *a, **k):
        k.setdefault("align", "L")          # justified text leaves uneven gaps after bullets
        return super().multi_cell(*a, **k)

    def footer(self):
        self.set_y(-12)
        self.set_font("Noto", size=7.5)
        self.set_text_color(*GREY)
        self.cell(0, 5, self.footer_text, align="L")
        self.cell(0, 5, f"Page {self.page_no()}/{{nb}}", align="R")


def _setup():
    pdf = Report(format="A4", unit="mm")
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_font("Noto", "", os.path.join(FONT_DIR, "NotoSans-Regular.ttf"))
    pdf.add_font("Noto", "B", os.path.join(FONT_DIR, "NotoSans-Bold.ttf"))
    pdf.add_font("NotoDeva", "", os.path.join(FONT_DIR, "NotoSansDevanagari-Regular.ttf"))
    pdf.set_fallback_fonts(["NotoDeva"], exact_match=False)
    try:
        pdf.set_text_shaping(True)   # proper Hindi rendering when uharfbuzz is installed
    except Exception:
        pass
    return pdf


def _section(pdf, title):
    if pdf.get_y() > 250:
        pdf.add_page()
    pdf.ln(4)
    y = pdf.get_y()
    design.behind_heading(pdf, 7)
    pdf.set_font("Noto", "B", 12)
    pdf.set_text_color(*NAVY)
    pdf.cell(0, 7, title, new_x="LMARGIN", new_y="NEXT")
    if not design.beside_heading(pdf, y, 7):
        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.6)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + 18, pdf.get_y())
    pdf.ln(3)


def _tiles(pdf, items, per_row=4):
    # items may be (label, value) or (label, value, note) — note is a small line under the value.
    w = (pdf.w - pdf.l_margin - pdf.r_margin - (per_row - 1) * 3) / per_row
    has_note = any(len(it) > 2 and it[2] for it in items)
    h = 21 if has_note else 17
    if pdf.get_y() + h > pdf.page_break_trigger:   # don't start a row that won't fit
        pdf.add_page()
    for i, it in enumerate(items):
        label, value = it[0], it[1]
        note = it[2] if len(it) > 2 else ""
        col = i % per_row
        if col == 0 and i:
            pdf.ln(h + 3)
            if pdf.get_y() + h > pdf.page_break_trigger:
                pdf.add_page()
        x = pdf.l_margin + col * (w + 3)
        y = pdf.get_y()
        pdf.set_fill_color(*LIGHT)
        pdf.rect(x, y, w, h, style="F")
        pdf.set_xy(x + 3, y + 2.5)
        pdf.set_font("Noto", size=7.5)
        pdf.set_text_color(*GREY)
        pdf.cell(w - 6, 4, _fit(pdf, label.upper(), w - 6))
        pdf.set_xy(x + 3, y + 7.5)
        pdf.set_font("Noto", "B", 13)
        pdf.set_text_color(*NAVY)
        pdf.cell(w - 6, 7, _fit(pdf, str(value), w - 6))
        if note:
            pdf.set_xy(x + 3, y + 14.5)
            pdf.set_font("Noto", size=7)
            pdf.set_text_color(*GREY)
            pdf.cell(w - 6, 4, _fit(pdf, str(note), w - 6))
        pdf.set_xy(pdf.l_margin, y)
    pdf.ln(h + 2)


def _fit(pdf, text, width):
    text = str(text)
    if pdf.get_string_width(text) <= width:
        return text
    while text and pdf.get_string_width(text + "…") > width:
        text = text[:-1]
    return text + "…"


def _table_head(pdf, headers, widths, aligns):
    pdf.set_font("Noto", "B", 8)
    if _DIAG:
        pdf.set_fill_color(*SKY_HEAD)
        pdf.set_text_color(*SKY_INK)
    else:
        pdf.set_fill_color(*NAVY)
        pdf.set_text_color(255, 255, 255)
    for h, w, a in zip(headers, widths, aligns):
        pdf.cell(w, 7, " " + h + " ", fill=True, align=a)
    pdf.ln()
    pdf.set_font("Noto", size=8)
    pdf.set_text_color(40, 40, 40)


def _table(pdf, headers, rows, widths, aligns, wrap=()):
    """Table with zebra rows. Columns listed in `wrap` (by index) wrap onto several lines; others are clipped."""
    line_h = 4.4
    if pdf.get_y() + 21 > 272:          # never leave a header alone at the bottom of a page
        pdf.add_page()
    _table_head(pdf, headers, widths, aligns)
    for i, row in enumerate(rows):
        lines = 1
        for j in wrap:
            n = len(pdf.multi_cell(widths[j] - 3, line_h, str(row[j]), dry_run=True, output="LINES"))
            lines = max(lines, n)
        h = max(6.5, lines * line_h + 2.2)
        if pdf.get_y() + h > 272:
            pdf.add_page()
            _table_head(pdf, headers, widths, aligns)
        x0, y0 = pdf.l_margin, pdf.get_y()
        if i % 2 == 1:
            pdf.set_fill_color(*LIGHT)
            pdf.rect(x0, y0, sum(widths), h, style="F")
        x = x0
        for j, (val, w, a) in enumerate(zip(row, widths, aligns)):
            if j in wrap:
                pdf.set_xy(x + 1.5, y0 + 1.1)
                pdf.multi_cell(w - 3, line_h, str(val), align="L", new_x="RIGHT", new_y="TOP")
            else:
                pdf.set_xy(x, y0 + (h - 6.5) / 2)
                pdf.cell(w, 6.5, " " + _fit(pdf, val, w - 3) + " ", align=a)
            x += w
        pdf.set_xy(x0, y0 + h)


def _chart(daily, column, title, color, money=False):
    fig, ax = plt.subplots(figsize=(8, 2.6), dpi=160)
    x = pd.to_datetime(daily["day"])
    y = daily[column]
    ax.plot(x, y, color=[c / 255 for c in design.rgb(color)], linewidth=1.8)
    ax.fill_between(x, y, color=[c / 255 for c in design.rgb(color)], alpha=0.12)
    ax.set_title(title, loc="left", fontsize=10, color=design.rgb("#112A8C"), fontweight="bold")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color("#cccccc")
    ax.spines["bottom"].set_color("#cccccc")
    ax.tick_params(labelsize=7.5, colors="#555555")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
        lambda v, _: (f"${v:,.0f}" if money else f"{v:,.0f}")))
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b"))
    ax.grid(axis="y", color="#eeeeee", linewidth=0.8)
    ax.set_ylim(bottom=0)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def _bullets(pdf, title, items):
    if not items:
        return
    if pdf.get_y() > 255:
        pdf.add_page()
    pdf.set_font("Noto", "B", 9.5)
    pdf.set_text_color(*NAVY)
    pdf.cell(0, 6, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Noto", size=8.5)
    pdf.set_text_color(40, 40, 40)
    for it in items:
        pdf.set_x(pdf.l_margin + 2)
        pdf.multi_cell(0, 4.6, "•  " + str(it), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(0.6)
    pdf.ln(1.5)


def _voice(pdf, v, label="", pitch=False):
    if pdf.get_y() > (150 if _DIAG else 60):
        pdf.add_page()
    _section(pdf, "Audience Voice: what viewers are saying" + (f" ({label})" if label else ""))
    st = v.get("stats", {})
    pdf.set_font("Noto", size=8)
    pdf.set_text_color(*GREY)
    basis = (f"Based on {st.get('comments_read', 0):,} of the most relevant comments across "
             f"{_pl(st.get('videos', 0), 'top video')} in this period.")
    if not pitch:
        basis += f" The channel replied to {st.get('reply_rate', 0)}% of them."
    pdf.multi_cell(0, 4.5, f"{basis} {v.get('languages', '')}".strip(), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("Noto", size=9.5)
    pdf.set_text_color(30, 30, 30)
    pdf.multi_cell(0, 5.2, v.get("summary", ""), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    sent = v.get("sentiment", {})
    _tiles(pdf, [("Positive", f"{sent.get('positive', 0)}%"), ("Neutral", f"{sent.get('neutral', 0)}%"),
                 ("Negative", f"{sent.get('negative', 0)}%")], per_row=3)

    themes = v.get("themes", [])
    if themes:
        pdf.ln(2)
        full = pdf.w - pdf.l_margin - pdf.r_margin
        _table(pdf, ["Theme", "Share", "What people say"],
               [(t.get("theme", ""), f"{t.get('share_pct', '')}%", t.get("summary", "")) for t in themes],
               [full * .26, full * .1, full * .64], ["L", "R", "L"], wrap=(0, 2))
        pdf.ln(3)
    _bullets(pdf, "Questions viewers ask", v.get("questions", []))
    _bullets(pdf, "Videos viewers are asking for", v.get("content_requests", []))
    if not pitch:
        _bullets(pdf, "Complaints", v.get("complaints", []))
    _bullets(pdf, "Brand signals (products and buying intent)", v.get("brand_signals", []))
    if not pitch:
        _bullets(pdf, "Unanswered comments worth replying to",
                 [f"\u201c{u.get('comment', '')}\u201d ({_pl(u.get('likes', 0), 'like')}). {u.get('why', '')}"
                  for u in v.get("unanswered_highlights", [])])
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4, "Quotes are translated into English; percentages are approximate.",
                   new_x="LMARGIN", new_y="NEXT")


SECTION_KEYS = {
    "Performance in this period": ["totals"],
    "Engaged views & loyalty": ["engaged", "subs_split"],
    "New, casual & regular viewers": ["studio_viewers"],
    "Impressions & click-through rate": ["reach"],
    "Revenue": ["revenue", "revenue_daily"],
    "Daily trends": ["daily"],
    "12-month trend": ["yearly"],
    "Traffic sources": ["traffic"],
    "Top countries": ["geo"],
    "Top cities": ["cities"],
    "Audience age & gender": ["demo", "demo_in"],
    "Shorts vs long-form": ["formats", "videos"],
    "Video strategy": ["advice", "strategy_lists"],
    "Last 10 uploads": ["recent", "recent_decode"],
    "Creator USP (lifetime)": ["lifetime", "usp"],
}


def _usp(pdf, life, u, pitch=False, brand=False):
    full = pdf.w - pdf.l_margin - pdf.r_margin
    _section(pdf, f"Creator USP (lifetime, since {life.get('since', '')[:4]})")
    if u and u.get("usp"):
        y = pdf.get_y()
        pdf.set_fill_color(*LIGHT)
        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.8)
        pdf.set_font("Noto", "B", 11)
        pdf.set_text_color(*NAVY)
        pdf.set_x(pdf.l_margin + 4)
        pdf.multi_cell(full - 6, 6, u["usp"], fill=True, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.line(pdf.l_margin, y, pdf.l_margin, pdf.get_y())
        pdf.ln(3)
    fm = life.get("formats")
    if fm is not None and not fm.empty:
        total = fm["views"].sum() or 1
        _tiles(pdf, [(_format_name(r.iloc[0]), _n(r["views"]), f"{r['views'] / total:.0%} of lifetime views") for _, r in fm.head(4).iterrows()],
               per_row=min(4, len(fm)))
    if u:
        _bullets(pdf, "Strengths", [": ".join(t for t in (x.get("title"), x.get("evidence")) if t) for x in u.get("strengths", [])])
        cw = u.get("content_that_works", [])
        if cw:
            if pdf.get_y() > 235:
                pdf.add_page()
            pdf.set_font("Noto", "B", 9.5)
            pdf.set_text_color(*NAVY)
            pdf.cell(0, 6, "What content works best", new_x="LMARGIN", new_y="NEXT")
            for c in cw:
                pdf.set_font("Noto", "B", 8.5)
                pdf.set_text_color(40, 40, 40)
                pdf.set_x(pdf.l_margin + 2)
                pdf.multi_cell(0, 4.6, f"\u2022  {c.get('category', '')}" + (f" ({c['share_of_top_views_pct']}% of top-50 views{' without ads' if u.get('without_ads') else ''})" if c.get("share_of_top_views_pct") else ""),
                               new_x="LMARGIN", new_y="NEXT")
                pdf.set_font("Noto", size=8.5)
                pdf.set_x(pdf.l_margin + 6)
                ex = "; ".join(c.get("examples", []))
                pdf.multi_cell(0, 4.6, c.get("why", "") + (f" e.g. {ex}" if ex else ""), new_x="LMARGIN", new_y="NEXT")
                pdf.ln(0.8)
            pdf.ln(1.5)
        if u.get("formats"):
            _bullets(pdf, "Shorts vs long-form", [u["formats"]])
        if not brand:                                        # a pitch made for one brand doesn't offer the channel to others
            _bullets(pdf, "Best fit for brands", u.get("best_for_brands", []))
        if not pitch:
            _bullets(pdf, "Watch-outs", u.get("watch_outs", []))
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4, "Lifetime figures from YouTube Analytics. Top videos (split by format) are compared in the "
                         "next section.", new_x="LMARGIN", new_y="NEXT")


def _recent(pdf, df, dec, pitch=False):
    """Diagnosis: latest 10 uploads, very new ones labelled 'Processing' and left out of averages.
    Pitch: the last 10 uploads older than 3 days, so no rows of zeros."""
    from tools.pitch import recent as _rc
    df = (_rc.settled(df) if pitch else _rc.latest(df)).reset_index(drop=True)
    if df.empty:
        return
    proc = df["processing"] if "processing" in df else pd.Series(False, index=df.index)
    ready = df[~proc] if (~proc).any() else df
    if pdf.get_y() > 70:
        pdf.add_page()
    _section(pdf, f"Last {len(df)} uploads: performance")
    full = pdf.w - pdf.l_margin - pdf.r_margin
    own = ready["views"] - (ready["ad_views"].fillna(0) if "ad_views" in ready else 0)
    by_ads = float(1 - own.sum() / (ready["views"].sum() or 1)) >= .1
    best_v = ready.loc[own.idxmax()]
    best_e = ready.loc[ready["engagement_rate"].idxmax()]
    _tiles(pdf, [("Avg engagement rate", f"{ready['engagement_rate'].mean():.2f}%"),
                 ("Avg % of video watched", f"{ready['averageViewPercentage'].mean():.0f}%"),
                 ("Total views", _n(df["views"].sum())),
                 ("Subscribers gained", _n(df["subscribersGained"].sum()))])
    pdf.set_font("Noto", size=8.5)
    pdf.set_text_color(30, 30, 30)
    pdf.multi_cell(0, 4.6, f"Most views{' without ads' if by_ads else ''}: {best_v['title']} ({_n(own.max())}). "
                           + (f"Ads brought {1 - own.sum() / ready['views'].sum():.0%} of these uploads' views. " if by_ads else "") + 
                           f"Best engagement: {best_e['title']} ({best_e['engagement_rate']:.2f}%).",
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    def cells(r, p):
        if p:
            return ["Processing", "–", "–", "–", "–", "–"]
        return [_n(r["views"]), f"{r['averageViewPercentage']:.0f}%", _n(r["likes"]), _n(r["comments"]),
                _n(r["shares"]), f"{r['engagement_rate']:.2f}%"]
    rows = [[i + 1, r["title"], str(r["published"])[5:], "Short" if r["format"] == "Short" else "Long"] + cells(r, p)
            for i, ((_, r), p) in enumerate(zip(df.iterrows(), proc))]
    _table(pdf, ["#", "Video", "Posted", "Type", "Views", "% viewed", "Likes", "Cmts", "Shares", "Engage."], rows,
           [full * .04, full * .34, full * .07, full * .06, full * .1, full * .08, full * .08, full * .07, full * .07,
            full * .09], ["L", "L", "L", "L", "R", "R", "R", "R", "R", "R"])
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    note = "Totals from upload until today. Engagement = (likes + comments + shares) / views."
    if proc.any():
        note += (" 'Processing' = uploaded in the last 3 days; YouTube Analytics hasn't caught up yet, "
                 "so these are left out of the averages.")
    elif pitch:
        note += " Uploads from the last 3 days are not shown while YouTube Analytics catches up."
    pdf.multi_cell(0, 4, note, new_x="LMARGIN", new_y="NEXT")
    if not dec:
        return
    shown = set(df["video"])
    vids = [v for v in dec.get("videos", []) if v.get("video") in shown]
    takeaways = (dec.get("brand_takeaways") or []) if pitch else dec.get("takeaways", [])
    if not vids and not takeaways:
        return
    _section(pdf, f"Last {len(df)} uploads: what viewers say")
    _bullets(pdf, "Highlights" if pitch else "Takeaways", takeaways)
    titles = dict(zip(df["video"], df["title"]))
    for v in vids:
        if pdf.get_y() > 245:
            pdf.add_page()
        sent = v.get("sentiment") or {}
        head = titles.get(v.get("video"), v.get("video", ""))
        if sent:
            head += (f"   ({sent.get('positive', 0)}% positive)" if pitch else
                     f"   ({sent.get('positive', 0)}% positive, {sent.get('negative', 0)}% negative)")
        pdf.set_font("Noto", "B", 9)
        pdf.set_text_color(*NAVY)
        pdf.multi_cell(0, 5, head, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Noto", size=8.5)
        pdf.set_text_color(40, 40, 40)
        parts = [v.get("summary", "")]
        if v.get("themes"):
            parts.append("Themes: " + ", ".join(v["themes"]) + ".")
        if v.get("questions"):
            parts.append("Viewers ask: " + " / ".join(v["questions"]))
        if v.get("standout_comment"):
            parts.append(f"\u201c{v['standout_comment']}\u201d")
        pdf.multi_cell(0, 4.6, " ".join(p for p in parts if p), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4, f"From {_pl(dec.get('comments_read', 0), 'top comment')}; quotes translated into English; "
                         "percentages are approximate.", new_x="LMARGIN", new_y="NEXT")


# Indian festival / season windows (approx; movable festivals use best-estimate 2026 dates).
# Used only as a secondary hint when no upload explains a spike.
FESTIVALS = [
    ((1, 13), (1, 15), "Makar Sankranti"), ((1, 26), (1, 26), "Republic Day"),
    ((3, 18), (3, 21), "Gudi Padwa"), ((8, 15), (8, 15), "Independence Day"),
    ((9, 12), (9, 17), "Ganesh Chaturthi"), ((10, 18), (10, 22), "Navratri / Dussehra"),
    ((11, 6), (11, 10), "Diwali"), ((12, 24), (12, 26), "Christmas"),
]
SAME_DAY_EVERY_YEAR = {"Makar Sankranti": (1, 14), "Republic Day": (1, 26), "Independence Day": (8, 15), "Christmas": (12, 25)}


def coming(today=None, days=75):
    """{festival: days from now}, only for those on the same date every year: the others move, and a guessed date is worse than none."""
    today = today or _today()
    out = {}
    for name, (m, d) in SAME_DAY_EVERY_YEAR.items():
        day = dt.date(today.year, m, d)
        day = day if day >= today else dt.date(today.year + 1, m, d)
        if (day - today).days <= days:
            out[name] = (day - today).days
    return out


def calendar(today=None):
    """What the writer must know about the date."""
    today = today or _today()
    near = ", ".join(f"{n} on {today + dt.timedelta(days=k):%d %b %Y}, {k} days from now" for n, k in coming(today).items())
    return f"Today is {today:%d %b %Y}." + (f" Coming up: {near}." if near else "")


def age(data):
    """Whole years since the channel or its data began, or None."""
    since = str(((data.get("info") or {}).get("snippet") or {}).get("publishedAt") or (data.get("lifetime") or {}).get("since") or "")[:10]
    try:
        return (_today() - dt.date.fromisoformat(since)).days // 365
    except ValueError:
        return None


def _festival(day):
    try:
        d = pd.Timestamp(day)
    except Exception:
        return ""
    md = (d.month, d.day)
    for a, b, name in FESTIVALS:
        if a <= md <= b:
            return name
    return ""


def _uploads_by_day(data):
    """{date-string: [video titles]} from any dataframe that carries published dates + titles."""
    out = {}
    for key in ("recent", "videos"):
        df = data.get(key)
        if df is None or getattr(df, "empty", True) or "published" not in df:
            continue
        for _, r in df.iterrows():
            d = str(r.get("published", ""))[:10]
            t = str(r.get("title") or r.get("video", ""))
            if len(d) == 10:
                out.setdefault(d, [])
                if t and t not in out[d]:
                    out[d].append(t)
    return out


def _paid_share(data):
    """Share of the period's views that came from YouTube ads."""
    t = data.get("traffic")
    if t is None or getattr(t, "empty", True):
        return 0.0
    return float(t[t.iloc[:, 0].astype(str) == "ADVERTISING"]["views"].sum() / (t["views"].sum() or 1))


def changes(data):
    """How this period compares with the same number of days just before it. Percent, except engagement (points)."""
    def row(k):
        d = data.get(k)
        return None if d is None or getattr(d, "empty", True) else d.iloc[0]

    def organic(k):
        t = data.get(k)
        if t is None or getattr(t, "empty", True):
            return None
        return float(t[t.iloc[:, 0].astype(str) != "ADVERTISING"]["views"].sum())

    def pct(new, old):
        return round((new - old) / old * 100) if old else None
    now, old, out = row("totals"), row("prev_totals"), {}
    if now is None or old is None:
        return out
    out["views"] = pct(now["views"], old["views"])
    out["watch"] = pct(now["estimatedMinutesWatched"], old["estimatedMinutesWatched"])
    er = [(max(r["likes"], 0) + r["comments"] + r["shares"]) / r["views"] * 100 if r["views"] else None for r in (now, old)]
    if None not in er:
        out["engagement"] = round(er[0] - er[1], 2)
    a, b = organic("traffic"), organic("prev_traffic")
    if a is not None and b:
        out["organic"] = pct(a, b)
    return {k: float(v) if k == "engagement" else int(v) for k, v in out.items() if v is not None}


def organic_views(data):
    """Views that did not come from ads, or None when ads are too small a part to matter."""
    if _paid_share(data) < .1:
        return None
    t = data["traffic"]
    return int(t[t.iloc[:, 0].astype(str) != "ADVERTISING"]["views"].sum())


def change_text(v, unit="%"):
    if unit == "%":
        return "same as before" if v == 0 else f"{v:+,}% vs the period before"
    return "same as before" if abs(v) < .01 else f"{v:+.2f} points vs before"


def _paid_by_day(data):
    """{day: share of that day's views that came from ads}, from YouTube's own daily traffic sources."""
    t = data.get("traffic_daily")
    if t is None or getattr(t, "empty", True):
        return {}
    total = t.groupby("day")["views"].sum()
    ads = t[t["insightTrafficSourceType"].astype(str) == "ADVERTISING"].groupby("day")["views"].sum()
    return {str(d)[:10]: float(ads.get(d, 0)) / v for d, v in total.items() if v}


def _cause(day, uploads, ad_heavy=False, paid=None, dip=False):
    """Short cause tag for a peak/dip. Ads come first, because we can see them in the daily numbers; then an upload
    that day or the day before; then a festival. Without daily numbers, ads are only called likely."""
    d = pd.Timestamp(day)
    share = (paid or {}).get(d.strftime("%Y-%m-%d"))
    if dip:
        if share is not None:
            usual = sum(paid.values()) / len(paid)
            return f"few ad views ({share:.0%} of views)" if usual - share >= .15 else "No clear cause"
        return "likely an ad pause" if ad_heavy else "No clear cause"
    if share is not None and share >= .5:
        return f"ads ({share:.0%} of views)"
    for off in (0, -1):
        key = (d + pd.Timedelta(days=off)).strftime("%Y-%m-%d")
        if uploads.get(key):
            t = uploads[key][0]
            return "Upload: " + (t[:28] + "…" if len(t) > 29 else t)
    fest = _festival(day)
    if fest:
        return fest
    return "likely ad push" if ad_heavy and share is None else "No clear cause"


def _peaks_dips(y):
    """Indices of the 2 highest peaks and the 2 sharpest dips (biggest drop vs neighbours),
    each pair kept at least 3 days apart so labels don't collide."""
    y = y.reset_index(drop=True)
    n = len(y)

    def _spread(cands, k=2, gap=3):
        out = []
        for i in cands:
            if all(abs(i - j) >= gap for j in out):
                out.append(i)
            if len(out) == k:
                break
        return out

    peaks = _spread(list(y.sort_values(ascending=False).index))
    drops = {}
    for i in range(1, n - 1):
        drops[i] = max(y[i - 1], y[i + 1]) - y[i]
    ordered = sorted(drops, key=lambda i: drops[i], reverse=True)
    dips = _spread([i for i in ordered if drops[i] > 0])
    return peaks, dips


def _annotated_daily_chart(daily, uploads, color, ad_heavy=False, paid=None):
    x = pd.to_datetime(daily["day"])
    y = daily["views"].astype(float).reset_index(drop=True)
    xd = x.reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(8, 2.9), dpi=160)
    rgb = [c / 255 for c in design.rgb(color)]
    ax.plot(xd, y, color=rgb, linewidth=1.8)
    ax.fill_between(xd, y, color=rgb, alpha=0.12)
    # upload markers
    up_idx = [i for i, d in enumerate(xd) if uploads.get(d.strftime("%Y-%m-%d"))]
    if up_idx:
        ax.scatter([xd[i] for i in up_idx], [y[i] for i in up_idx], s=16, color=design.rgb("#C43A1D"),
                   zorder=5, label="Upload day")
        ax.legend(loc="upper right", fontsize=7, frameon=False)
    peaks, dips = _peaks_dips(y)
    span = (y.max() - y.min()) or 1
    for i in peaks:
        ax.annotate(f"{xd[i]:%d %b} · {_cause(xd[i], uploads, ad_heavy, paid)}", (xd[i], y[i]),
                    xytext=(0, 9), textcoords="offset points", ha="center", fontsize=6.5,
                    color=design.rgb("#C43A1D"), fontweight="bold")
    for n, i in enumerate(dips):
        ax.annotate(f"{xd[i]:%d %b} dip · {_cause(xd[i], uploads, ad_heavy, paid, dip=True)}", (xd[i], y[i]),
                    xytext=(0, -12 - 9 * n), textcoords="offset points", ha="center", fontsize=6.5, color="#555555")
    ax.set_ylim(bottom=-y.max() * (.14 if dips else 0), top=y.max() + span * 0.32)      # room for the dip labels
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color("#cccccc")
    ax.spines["bottom"].set_color("#cccccc")
    ax.tick_params(labelsize=7.5, colors="#555555")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b"))
    ax.grid(axis="y", color="#eeeeee", linewidth=0.8)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def _month_top_videos(data, months):
    """{month-period: [top video titles]} for the given peak months, from any videos dataframe."""
    frames = []
    life = data.get("lifetime") or {}
    for df in (life.get("top"), data.get("videos"), data.get("recent")):
        if df is not None and not getattr(df, "empty", True) and "published" in df:
            frames.append(df[["title", "published"]].assign(views=df["views"] - (df["ad_views"].fillna(0) if "ad_views" in df else 0)) if "title" in df else None)
    frames = [f for f in frames if f is not None]
    if not frames:
        return {}
    allv = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["title"])
    allv["m"] = pd.to_datetime(allv["published"], errors="coerce").dt.to_period("M")
    out = {}
    for m in months:
        sub = allv[allv["m"] == m].sort_values("views", ascending=False)
        out[m] = [str(t) for t in sub["title"].head(3)]
    return out


def _yearly_chart(y):
    x = pd.to_datetime(y["month"])
    hrs, own = y["watch_hours"], organic.hours(y)
    ads = not own.equals(hrs)
    top3 = set(own.nlargest(3).index)
    peak_c = ACCENT
    colors = [[c / 255 for c in design.rgb(peak_c if i in top3 else NAVY)] for i in y.index]
    fig, ax = plt.subplots(figsize=(8, 2.8), dpi=160)
    if ads:
        ax.bar(x.dt.strftime("%b %y"), hrs, color=design.rgb("#C9D6EE"), width=0.7, label="From ads")
    ax.bar(x.dt.strftime("%b %y"), own, color=colors, width=0.7)
    if ads:
        ax.legend(fontsize=7.5, frameon=False, loc="upper right")
    ax.set_title("Monthly watch time (hours) — peak months" + (" without ads" if ads else "") + " highlighted", loc="left", fontsize=10,
                 color=design.rgb("#112A8C"), fontweight="bold")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.spines["left"].set_color("#cccccc")
    ax.spines["bottom"].set_color("#cccccc")
    ax.tick_params(labelsize=7.5, colors="#555555")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", color="#eeeeee", linewidth=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def loyalty(data):
    """Engaged views and subscriber vs non-subscriber split, as plain numbers (empty dict if unavailable)."""
    out = {}
    e = data.get("engaged")
    if e is not None and not e.empty and "engagedViews" in e and e["views"].iloc[0] > 0:
        out["engaged"] = float(e["engagedViews"].iloc[0])
        out["engaged_rate"] = out["engaged"] / float(e["views"].iloc[0])
    ss = data.get("subs_split")
    if ss is not None and not ss.empty and "subscribedStatus" in ss:
        st = ss.set_index(ss["subscribedStatus"].astype(str).str.upper())
        if "SUBSCRIBED" in st.index and st["views"].sum() > 0:
            sub = st.loc["SUBSCRIBED"]
            non = st.loc["UNSUBSCRIBED"] if "UNSUBSCRIBED" in st.index else None
            out["sub_views"] = float(sub["views"]) / float(st["views"].sum())
            out["sub_watch"] = float(sub["estimatedMinutesWatched"]) / max(float(st["estimatedMinutesWatched"].sum()), 1)
            out["sub_avd"] = float(sub["averageViewDuration"])
            out["non_avd"] = float(non["averageViewDuration"]) if non is not None else 0
    return out


def _reach(pdf, data):
    from tools.pitch import reach as _r
    df = data.get("reach")
    t = _r.totals(df)
    if not t:
        return
    if pdf.get_y() > 200:
        pdf.add_page()
    _section(pdf, "Impressions & click-through rate")
    _tiles(pdf, [("Thumbnail impressions", _n(t["impressions"])), ("Click-through rate", f"{t['ctr']:.1f}%"),
                 ("Videos shown", _n(len(df)))])
    full = pdf.w - pdf.l_margin - pdf.r_margin
    _table(pdf, ["Video", "Impressions", "CTR"],
           [[r["title"], _n(r["impressions"]), f"{r['ctr']:.1f}%"] for _, r in df.head(10).iterrows()],
           [full * .66, full * .19, full * .15], ["L", "R", "R"])
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4, "Impressions = times YouTube showed a video's thumbnail (over 1 second, at least half visible). "
                         "CTR = share of impressions that turned into a view.", new_x="LMARGIN", new_y="NEXT")


def _viewer_mix(pdf, data):
    from tools.pitch import studio_import
    sm = studio_import.summary(data.get("studio_viewers") or {})
    if not sm:
        return
    if pdf.get_y() > 200:
        pdf.add_page()
    _section(pdf, "New, casual & regular viewers")
    t = sm["total"]
    _tiles(pdf, [("New viewers", f"{_n(t.get('new'))} ({sm['new_share']:.0%})"),
                 ("Casual viewers", f"{_n(t.get('casual'))} ({sm['casual_share']:.1%})"),
                 ("Regular viewers", f"{_n(t.get('regular'))} ({sm['regular_share']:.1%})")])
    pdf.set_font("Noto", size=8.5)
    pdf.set_text_color(30, 30, 30)
    lines = [f"{sm['new_share']:.0%} of the people who watched were new to the channel - fresh reach for a brand, "
             "not the same audience every time."]
    if sm.get("most_loyal"):
        lines.append(f"Loyal fans' favourite: {sm['most_loyal']['title']} "
                     f"({sm['most_loyal']['returning_share']:.0%} returning viewers).")
    if sm.get("most_new"):
        lines.append(f"Biggest new reach: {sm['most_new']['title']} ({_n(sm['most_new'].get('new'))} new viewers).")
    pdf.multi_cell(0, 4.6, " ".join(lines), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    vids = sm.get("videos", [])[:10]
    if vids:
        full = pdf.w - pdf.l_margin - pdf.r_margin
        _table(pdf, ["Video", "Regular", "Casual", "New", "Returning share"],
               [[v["title"], _n(v.get("regular")), _n(v.get("casual")), _n(v.get("new")),
                 f"{v['returning_share']:.0%}"] for v in vids],
               [full * .52, full * .11, full * .11, full * .11, full * .15], ["L", "R", "R", "R", "R"])
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    per = (data.get("studio_viewers") or {}).get("period")
    pdf.multi_cell(0, 4, "From YouTube Studio" + (f" ({per})" if per else "") + ". New = first time watching in the "
                         "period; casual = watched in 1-5 of the last 12 months; regular = 6 or more months.",
                   new_x="LMARGIN", new_y="NEXT")


def _loyalty(pdf, data):
    lo = loyalty(data)
    if not lo:
        return
    _section(pdf, "Engaged views & audience loyalty")
    tiles = []
    if "engaged" in lo:
        tiles += [("Engaged views", _n(lo["engaged"])), ("Engaged share of views", f"{lo['engaged_rate']:.0%}")]
    if "sub_views" in lo:
        tiles += [("Views from subscribers", f"{lo['sub_views']:.0%}"),
                  ("Watch time from subs", f"{lo['sub_watch']:.0%}")]
    _tiles(pdf, tiles, per_row=min(4, len(tiles)))
    pdf.set_font("Noto", size=8.5)
    pdf.set_text_color(30, 30, 30)
    if "sub_views" in lo:
        pdf.multi_cell(0, 4.6, f"Subscribers watch {_dur(lo['sub_avd'])} per view on average, other viewers "
                               f"{_dur(lo['non_avd'])}. {1 - lo['sub_views']:.0%} of views come from people who "
                               "don't subscribe yet - the channel's reach beyond its loyal base.",
                       new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4, "Engaged views = views that continued past the first few seconds, as counted by YouTube.",
                   new_x="LMARGIN", new_y="NEXT")


def _actions(pdf, data):
    """Diagnosis: 'What to do next' page, replacing the brand Summary."""
    adv = data.get("advice") or {}
    overall = adv.get("overall_actions") or []
    if not overall:
        return
    _section(pdf, "Action points — start here")
    pdf.set_font("Noto", size=9)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4.6, "Priorities for this channel, most important first - from the analytics in this report.",
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    for i, a in enumerate(overall, 1):
        y = pdf.get_y()
        pdf.set_fill_color(*RED)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Noto", "B", 10)
        pdf.rect(pdf.l_margin, y, 7, 7, style="F")
        pdf.set_xy(pdf.l_margin, y + 0.6)
        pdf.cell(7, 6, str(i), align="C")
        pdf.set_xy(pdf.l_margin + 10, y)
        pdf.set_font("Noto", size=9.5)
        pdf.set_text_color(30, 30, 30)
        pdf.multi_cell(pdf.w - pdf.l_margin - pdf.r_margin - 10, 5, str(a), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)


def _strip(pdf, title, rows, metric):
    """A compact one-metric table used inside the video-strategy comparison."""
    full = pdf.w - pdf.l_margin - pdf.r_margin
    pdf.set_font("Noto", "B", 8.5)
    pdf.set_text_color(*NAVY)
    pdf.cell(0, 5, title, new_x="LMARGIN", new_y="NEXT")
    if not rows:
        pdf.set_font("Noto", size=8)
        pdf.set_text_color(*GREY)
        pdf.cell(0, 4.6, "  (none in this period)", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        return
    body = [(i + 1, v["title"], _n(v["views"])) for i, v in enumerate(rows[:10])]
    _table(pdf, ["#", "Video", metric], body, [full * .07, full * .73, full * .20], ["L", "L", "R"], wrap=(1,))
    pdf.ln(1)


def _video_strategy(pdf, data):
    adv = data.get("advice") or {}
    lists = data.get("strategy_lists") or {}
    if not lists:
        return
    _section(pdf, "Video strategy: what to make more of")
    pdf.set_font("Noto", size=8.5)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4.4, "For each format: the best-ever videos, what was uploaded this period, and what got the "
                           "most views this period - compared, so you can see if the uploads match what works.",
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    for label in ("Shorts", "Long-form"):
        grp = lists.get(label) or {}
        if not any(grp.values()):
            continue
        if pdf.get_y() > 210:
            pdf.add_page()
        pdf.set_font("Noto", "B", 11)
        pdf.set_text_color(*RED)
        pdf.cell(0, 7, label, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        _strip(pdf, "Top 10 of all time", grp.get("all_time", []), "Lifetime views")
        _strip(pdf, "Top 10 during this period", grp.get("top_period", []), "Views (period)")
        _strip(pdf, "Top 10 recently uploaded (this period)", grp.get("recent", []), "Views so far")
        a = adv.get(label) or {}
        if a.get("analysis"):
            pdf.set_font("Noto", "B", 9)
            pdf.set_text_color(*NAVY)
            pdf.cell(0, 5.5, "Analysis", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Noto", size=8.8)
            pdf.set_text_color(30, 30, 30)
            pdf.multi_cell(0, 4.6, a["analysis"], new_x="LMARGIN", new_y="NEXT")
            pdf.ln(0.5)
        if a.get("actions"):
            _bullets(pdf, "Action points", a["actions"])
        pdf.ln(2)


def summary_points(data, start, end, voice=None, pitch=False):
    """Plain-language summary built only from the report's own numbers: (tiles, bullets)."""
    tiles, pts = [], []
    stats = (data.get("info") or {}).get("statistics", {})
    period = f"{start:%d %b}–{end:%d %b %Y}"
    u = data.get("usp") or {}
    if u.get("usp"):
        pts.append(("Positioning", u["usp"]))

    t = data.get("totals")
    if t is not None and not t.empty:
        r = t.iloc[0]
        views = r["views"] or 0
        eng = (max(r["likes"], 0) + r["comments"] + r["shares"]) / views * 100 if views else 0
        net = int(r["subscribersGained"] - r["subscribersLost"])
        tiles += [("Views (period)", _n(views)), ("Watch hours", _n(r["estimatedMinutesWatched"] / 60)),
                  ("Engagement rate", f"{eng:.2f}%")]
        pts.append(("Reach", f"{_n(views)} views and {_n(r['estimatedMinutesWatched'] / 60)} watch hours in {period}; "
                             f"{net:+,} net subscribers. Viewers watch {_dur(r['averageViewDuration'])} per view on average."))
        pts.append(("Engagement", f"{eng:.2f}% of views led to a like, comment or share "
                                  f"({_n(max(r['likes'], 0))} likes, {_n(r['comments'])} comments, {_n(r['shares'])} shares)."))
    lo = loyalty(data)
    if lo:
        bits = []
        if "engaged" in lo:
            bits.append(f"{lo['engaged_rate']:.0%} of views were engaged views (watched past the first few seconds)")
        if "sub_views" in lo:
            bits.append(f"subscribers bring {lo['sub_views']:.0%} of views and {lo['sub_watch']:.0%} of watch time")
        txt = "; ".join(bits)
        pts.append(("Loyalty", txt[:1].upper() + txt[1:] + "."))
    if data.get("reach") is not None:
        from tools.pitch import reach as _r
        rt = _r.totals(data["reach"])
        if rt:
            pts.append(("Impressions", f"YouTube showed the videos {_n(rt['impressions'])} times; "
                                 f"{rt['ctr']:.1f}% of those impressions turned into a view."))
    if data.get("studio_viewers"):
        from tools.pitch import studio_import
        sm = studio_import.summary(data["studio_viewers"])
        if sm:
            pts.append(("Audience mix", f"{sm['new_share']:.0%} of viewers were new to the channel, "
                                        f"{sm['casual_share']:.0%} casual and {sm['regular_share']:.1%} regular."))

    tr = data.get("traffic")
    if tr is not None and not tr.empty:
        total = tr["views"].sum() or 1
        src = dict(zip(tr.iloc[:, 0], tr["views"]))
        ads = src.get("ADVERTISING", 0)
        top_src = tr.iloc[0, 0]
        if ads / total >= 0.10:
            pts.append(("Paid vs organic", f"{ads / total:.0%} of views came from YouTube ads (paid promotion); "
                                           f"about {_n(total - ads)} views were organic."))
        else:
            pts.append(("Discovery", f"Most views come from {TRAFFIC_NAMES.get(top_src, str(top_src).title()).lower()} "
                                     f"({src.get(top_src, 0) / total:.0%}); YouTube ads bring {ads / total:.0%}."))

    demo = data.get("demo_in") if data.get("demo_in") is not None and not data.get("demo_in").empty else data.get("demo")
    geo = data.get("geo")
    if demo is not None and not demo.empty:
        g = demo.groupby("gender")["viewerPercentage"].sum()
        a = demo.groupby("ageGroup")["viewerPercentage"].sum().sort_values(ascending=False)
        lead = "women" if g.get("female", 0) >= g.get("male", 0) else "men"
        share = max(g.get("female", 0), g.get("male", 0))
        ages = a.head(2)
        where = " in India" if demo is data.get("demo_in") else ""
        age_txt = " and ".join(_age(x) for x in ages.index)
        line = (f"Mostly {lead} ({share:.0f}%{where}), aged {age_txt} "
                f"({ages.sum():.0f}%{' together' if len(ages) > 1 else ''}).")
        tiles.append((f"{lead.title()} viewers", f"{share:.0f}%"))
        if geo is not None and not geo.empty:
            gt = geo["views"].sum() or 1
            line += f" {geo['views'].iloc[0] / gt:.0%} of views come from {_country(geo['country'].iloc[0])}."
        pts.append(("Audience", line))
    cities = data.get("cities")
    if cities is not None and not cities.empty:
        ct = all_views(data)
        tiles.append(("Top city", str(cities["city"].iloc[0])))
        pts.append(("Top cities", ", ".join(f"{c} ({v / ct:.0%})" for c, v in
                                             zip(cities["city"].head(4), cities["views"].head(4)))
                    + " of all views, as far as YouTube names the city."))

    fm = data.get("formats")
    if fm is not None and not fm.empty:
        ft = fm["views"].sum() or 1
        wt = fm["estimatedMinutesWatched"].sum() or 1
        sh = fm[fm.iloc[:, 0].astype(str).str.upper() == "SHORTS"]
        if not sh.empty:
            sv, sw = sh["views"].iloc[0] / ft, sh["estimatedMinutesWatched"].iloc[0] / wt
            tiles.append(("Views from Shorts", f"{sv:.0%}"))
            pts.append(("Shorts vs long-form", f"Shorts bring {sv:.0%} of views and {sw:.0%} of watch time; "
                                               f"long-form brings the other {1 - sw:.0%} of watch time."))

    y = data.get("yearly")
    if y is not None and not y.empty:
        top = y.loc[organic.hours(y).nlargest(3).index]
        months = ", ".join(pd.to_datetime(top["month"]).dt.strftime("%b %Y"))
        pts.append(("Best time to pitch", f"Watch time{' without ads' if organic.hours(y) is not y['watch_hours'] and not organic.hours(y).equals(y['watch_hours']) else ''} peaks in {months} (last 12 months)."))

    cw = u.get("content_that_works") or []
    if cw:
        pts.append(("What works best", "; ".join(f"{c.get('category')}" + (f" ({c['share_of_top_views_pct']}% of top views)" if c.get("share_of_top_views_pct") else "")
                                                 for c in cw[:3]) + "."))
    rec = data.get("recent")
    if rec is not None and not rec.empty:
        from tools.pitch import recent as _rc
        rec = _rc.settled(rec)          # leave out uploads YouTube hasn't finished counting
        if not rec.empty:
            best = rec.loc[rec["engagement_rate"].idxmax()]
            pts.append(("Latest uploads", f"Last {len(rec)} settled uploads average {rec['engagement_rate'].mean():.2f}% "
                                          f"engagement; best: \u201c{best['title']}\u201d ({best['engagement_rate']:.2f}%)."))

    if voice:
        vs = voice if "summary" not in voice else {"": voice}
        moods = [f"{v.get('sentiment', {}).get('positive', 0)}% positive{' on ' + (k if k == 'Shorts' else k.lower()) if k else ''}"
                 for k, v in vs.items() if v.get("sentiment")]
        signals = [] if data.get("brandfit") else [x for v in vs.values() for x in v.get("brand_signals", [])][:2]
        line = "Comments are " + " and ".join(moods) + "." if moods else ""
        if signals:
            line += " Brand signals: " + "; ".join(signals) + "."
        if line:
            pts.append(("What viewers say", line.strip()))

    rev = data.get("revenue")
    if rev is not None and not rev.empty:
        pts.append(("Revenue", f"Estimated {_money(rev.iloc[0]['estimatedRevenue'])} in the period at a "
                               f"{_money(rev.iloc[0]['cpm'])} CPM."))
    return tiles[:6], pts


def safe_summary(data, start, end, voice=None, pitch=False):
    try:
        return summary_points(data, start, end, voice, pitch)
    except Exception:
        return [], []


def _summary(pdf, data, start, end, voice, pitch=False):
    tiles, pts = safe_summary(data, start, end, voice, pitch)
    if not tiles and not pts:
        return
    _section(pdf, "Summary")
    if tiles:
        _tiles(pdf, tiles, per_row=3 if len(tiles) in (3, 5, 6) else 4)
    w_label = 38
    for label, text in pts:
        if pdf.get_y() > 262:
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_font("Noto", "B", 9)
        pdf.set_text_color(*RED)
        pdf.set_xy(pdf.l_margin, y)
        pdf.multi_cell(w_label, 5, label, new_x="RIGHT", new_y="TOP")
        y_label = pdf.get_y()
        pdf.set_font("Noto", size=9)
        pdf.set_text_color(30, 30, 30)
        pdf.set_xy(pdf.l_margin + w_label, y)
        pdf.multi_cell(0, 5, text, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_y(max(pdf.get_y(), y_label) + 1.8)
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4, "Details, charts and sources follow on the next pages.", new_x="LMARGIN", new_y="NEXT")


def _dedupe(items, limit):
    """Drop repeats, comparing only the category name before any ' - ' / ':' explanation."""
    import re as _re
    out, seen = [], set()
    for x in items:
        k = _re.split(r"\s[-–—]\s|:", str(x))[0].strip().lower()
        if x and k and k not in seen:
            seen.add(k)
            out.append(str(x).strip())
    return out[:limit]


def brand_fit(data, voice=None):
    """(categories, formats) for the pitch's closing page, built from the report's own data."""
    vs = [] if not voice else ([voice] if "summary" in voice else list(voice.values()))
    u = data.get("usp") or {}
    cats = _dedupe([c for v in vs for c in v.get("brand_categories", [])] + list(u.get("best_for_brands", [])), 6)

    formats = []
    fm = data.get("formats")
    sv = 0
    if fm is not None and not fm.empty:
        ft = fm["views"].sum() or 1
        sh = fm[fm.iloc[:, 0].astype(str).str.upper() == "SHORTS"]
        sv = sh["views"].iloc[0] / ft if not sh.empty else 0
    if sv >= 0.25:
        formats.append(("Dedicated Shorts", f"Shorts bring {sv:.0%} of the channel's views - a 30-60 second Short built "
                                            "around the product in use."))
    if sv < 0.9:
        formats.append(("Integration in a long-form video", "A 60-90 second segment inside a full video, where viewers "
                                                            "watch longest."))
    formats.append(("Pinned comment & description link", "A trackable link or code under the video, so the brand can "
                                                          "measure clicks and sales."))
    y = data.get("yearly")
    if y is not None and not y.empty:
        top = y.loc[organic.hours(y).nlargest(3).index]
        months = ", ".join(pd.to_datetime(top["month"]).dt.strftime("%B"))
        formats.append(("Seasonal series", f"A short series timed to the channel's peak months ({months})."))
    return cats, formats


def _closing(pdf, data, voice, title, contact_email, booking_link, prepared_by):
    pdf.add_page()
    _section(pdf, f"Partnering with {title}")
    tiles, _ = safe_summary(data, _today(), _today(), voice, True)
    keep = [t for t in tiles if not t[0].lower().startswith(("views (period)", "watch hours"))]
    if keep:
        _tiles(pdf, keep[:4], per_row=min(4, len(keep[:4])))
    cats, formats = brand_fit(data, voice)
    if data.get("brandfit"):
        cats = []
    if cats:
        _bullets(pdf, "Recommended brand categories", cats)
    if formats:
        pdf.set_font("Noto", "B", 9.5)
        pdf.set_text_color(*NAVY)
        pdf.cell(0, 6, "Integration formats", new_x="LMARGIN", new_y="NEXT")
        for name, why in formats:
            pdf.set_x(pdf.l_margin + 2)
            pdf.set_font("Noto", "B", 8.5)
            pdf.set_text_color(40, 40, 40)
            pdf.multi_cell(0, 4.6, "\u2022  " + name, new_x="LMARGIN", new_y="NEXT")
            pdf.set_x(pdf.l_margin + 6)
            pdf.set_font("Noto", size=8.5)
            pdf.multi_cell(0, 4.6, why, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(0.8)
        pdf.ln(2)
    # call to action
    if pdf.get_y() > 235:
        pdf.add_page()
    pdf.ln(4)
    y = pdf.get_y()
    full = pdf.w - pdf.l_margin - pdf.r_margin
    pdf.set_fill_color(*NAVY)
    pdf.rect(pdf.l_margin, y, full, 34, style="F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(pdf.l_margin, y, 2.2, 34, style="F")
    pdf.set_xy(pdf.l_margin + 8, y + 5)
    pdf.set_font("Noto", "B", 13)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 7, "Let's plan your campaign", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(pdf.l_margin + 8)
    pdf.set_font("Noto", size=9.5)
    pdf.set_text_color(215, 224, 245)
    lines = []
    if contact_email:
        lines.append(f"Email: {contact_email}")
    if booking_link:
        lines.append(f"Book a call: {booking_link}")
    if prepared_by:                       # empty in a white-label report
        lines.append(f"Report prepared with {prepared_by}  ·  pingnetwork.in")
    lines = lines or [f"Get in touch with {title} to get started."]
    pdf.multi_cell(full - 16, 5.2, "\n".join(lines), new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(y + 38)


# ============================= DIAGNOSIS REPORT (10-section layout) =============================
# Section order follows Shweta's developer brief: every table/graph ends with "What this tells us"
# + "Action points". Long-form fully before Shorts. No repetition. Each number appears once.

TRAFFIC_GROUP = {
    "ADVERTISING": "Paid", "YT_SEARCH": "People searching",
    "SHORTS": "YouTube recommending", "SUBSCRIBER": "YouTube recommending",
    "RELATED_VIDEO": "YouTube recommending", "NOTIFICATION": "YouTube recommending",
    "YT_CHANNEL": "YouTube recommending", "END_SCREEN": "YouTube recommending",
    "HASHTAGS": "YouTube recommending", "PLAYLIST": "YouTube recommending",
    "EXT_URL": "Outside YouTube", "NO_LINK_OTHER": "Outside YouTube",
    "NO_LINK_EMBEDDED": "Outside YouTube",
}
REGION_OF = {
    "delhi": "Delhi NCR", "new delhi": "Delhi NCR", "gurugram": "Delhi NCR", "gurgaon": "Delhi NCR",
    "ghaziabad": "Delhi NCR", "noida": "Delhi NCR", "faridabad": "Delhi NCR",
    "mumbai": "Mumbai region", "thane": "Mumbai region", "navi mumbai": "Mumbai region",
}
NA = "Not available from YouTube"


def _num_section(pdf, num, title, sub=""):
    """A numbered section header, e.g. '01  Channel snapshot'."""
    if pdf.get_y() > 245:
        pdf.add_page()
    pdf.ln(4)
    y = pdf.get_y()
    design.behind_heading(pdf, 8)
    pdf.set_font("Noto", "B", 10)
    pdf.set_text_color(*RED)
    pdf.cell(9, 8, f"{num:02d}")
    pdf.set_font("Noto", "B", 14)
    pdf.set_text_color(*NAVY)
    pdf.set_xy(pdf.l_margin + 9, y)
    pdf.cell(0, 8, title, new_x="LMARGIN", new_y="NEXT")
    if sub:
        pdf.set_x(pdf.l_margin + 9)
        pdf.set_font("Noto", size=8.5)
        pdf.set_text_color(*GREY)
        pdf.multi_cell(0, 4.4, sub, new_x="LMARGIN", new_y="NEXT")
    if not design.beside_heading(pdf, y, 8):
        pdf.set_draw_color(*RED)
        pdf.set_line_width(0.6)
        pdf.line(pdf.l_margin, pdf.get_y() + 1, pdf.l_margin + 18, pdf.get_y() + 1)
    pdf.ln(4)


def _heading(pdf, text, color=None):
    pdf.set_font("Noto", "B", 9.5)
    pdf.set_text_color(*(color or NAVY))
    pdf.cell(0, 6, text, new_x="LMARGIN", new_y="NEXT")


def _box(pdf, heading, hcolor, bg, items):
    """A filled callout box (sky / rose) with a coloured heading and bulleted items."""
    items = [str(i) for i in items if i]
    if not items:
        return
    full = pdf.w - pdf.l_margin - pdf.r_margin
    pad = 3.2
    tw = full - 2 * pad
    pdf.set_font("Noto", size=8.5)
    nlines = sum(len(pdf.multi_cell(tw, 4.6, "•  " + it, dry_run=True, output="LINES")) for it in items)
    h = 7 + nlines * 4.6 + pad
    if pdf.get_y() + h > pdf.page_break_trigger:
        pdf.add_page()
    x, y = pdf.l_margin, pdf.get_y()
    pdf.set_fill_color(*bg)
    pdf.rect(x, y, full, h, style="F")
    pdf.set_xy(x + pad, y + pad - 0.5)
    pdf.set_font("Noto", "B", 9.5)
    pdf.set_text_color(*hcolor)
    pdf.cell(0, 5, heading, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Noto", size=8.5)
    pdf.set_text_color(40, 40, 40)
    for it in items:
        pdf.set_x(x + pad)
        pdf.multi_cell(tw, 4.6, "•  " + it, new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(y + h + 2.5)


def _ta(pdf, block):
    """Render a {'tells':[...], 'actions':[...]} block as sky/rose callout boxes."""
    block = block or {}
    tells = [t for t in block.get("tells", []) if t]
    actions = [a for a in block.get("actions", []) if a]
    if not tells and not actions:
        return
    pdf.ln(1)
    _box(pdf, "What this tells us", SKY_INK, SKY, tells)
    _box(pdf, "Action points", RED, ROSE, actions)


def _diag(data, key):
    return (data.get("diag") or {}).get(key) or {}


# ---- Section 1: Channel snapshot --------------------------------------------------------------
def _sec_snapshot(pdf, data, start, end):
    info = data.get("info") or {}
    stats = info.get("statistics", {})
    _num_section(pdf, 1, "Channel snapshot", f"This period · {start:%d %b} – {end:%d %b}")
    t = data.get("totals")
    row = t.iloc[0] if t is not None and not t.empty else None
    lo = loyalty(data)
    period = []
    if row is not None:
        eng = f"{_n(lo['engaged'])}" if "engaged" in lo else "—"
        eng_note = f"{lo['engaged_rate']:.0%} kept watching" if "engaged" in lo else ""
        er = (row["likes"] + row["comments"] + row["shares"]) / max(row["views"], 1) * 100
        ch, org = changes(data), organic_views(data)
        note = {k: change_text(v, "pt" if k == "engagement" else "%") for k, v in ch.items()}
        period = [("Views", _n(row["views"]), note.get("views", "")),
                  ("Watch hours", _n(row["estimatedMinutesWatched"] / 60), note.get("watch", "")),
                  ("Engaged views", eng, eng_note),
                  ("Engagement rate", f"{er:.2f}%", note.get("engagement", ""))]
    fm = data.get("formats")
    shorts_share = ""
    if fm is not None and not fm.empty:
        tot = fm["views"].sum() or 1
        for _, r in fm.iterrows():
            if _format_name(r.iloc[0]) == "Shorts":
                shorts_share = f"{r['views'] / tot:.0%}"
    demo = data.get("demo")
    women = ""
    if demo is not None and not demo.empty:
        f = demo[demo["gender"].astype(str).str.lower() == "female"]["viewerPercentage"].sum()
        if f:
            women = f"{f:.0f}%"
    cities = data.get("cities")
    top_city = cities["city"].iloc[0] if cities is not None and not cities.empty else ""
    row2 = []
    if row is not None and org is not None:
        row2.append(("Views without ads", _n(org), note.get("organic", "")))
    if women:
        row2.append(("Women viewers", women))
    if top_city:
        row2.append(("Top city", top_city))
    if shorts_share:
        row2.append(("Views from Shorts", shorts_share))
    if period:
        _tiles(pdf, period, per_row=4)
    if row2:
        _tiles(pdf, row2, per_row=max(3, len(row2)))
    pdf.ln(1)
    pdf.set_font("Noto", "B", 7.5)
    pdf.set_text_color(*GREY)
    pdf.cell(0, 4, "LIFETIME", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    _tiles(pdf, [("Subscribers", _n(stats.get("subscriberCount"))),
                 ("Total views", _n(stats.get("viewCount"))),
                 ("Videos", _n(stats.get("videoCount")))], per_row=3)


# ---- Section 2: Creator USP -------------------------------------------------------------------
def _sec_usp(pdf, data):
    life = data.get("lifetime")
    if life is None:
        return
    u = data.get("usp") or {}
    _num_section(pdf, 3, "Creator USP", f"Lifetime, since {str(life.get('since', ''))[:4]}")
    full = pdf.w - pdf.l_margin - pdf.r_margin
    if u.get("usp"):
        y = pdf.get_y()
        pdf.set_fill_color(*ROSE)
        pdf.set_font("Noto", "B", 11)
        pdf.set_text_color(*NAVY)
        pdf.set_x(pdf.l_margin + 4)
        pdf.multi_cell(full - 6, 6, u["usp"], fill=True, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(*RED)
        pdf.set_line_width(0.8)
        pdf.line(pdf.l_margin, y, pdf.l_margin, pdf.get_y())
        pdf.ln(3)
    fm = life.get("formats")
    if fm is not None and not fm.empty:
        if pdf.get_y() + 32 > pdf.page_break_trigger:      # keep the heading with its tiles
            pdf.add_page()
        _heading(pdf, "Where lifetime views come from")
        pdf.ln(1)
        total = fm["views"].sum() or 1
        _tiles(pdf, [(_format_name(r.iloc[0]), _n(r["views"]), f"{r['views'] / total:.0%} of lifetime views")
                     for _, r in fm.head(4).iterrows()], per_row=min(4, len(fm)))


# ---- Sections 3 & 4: Long-form / Shorts performance -------------------------------------------
def _proc(v, today):
    try:
        d = (today - dt.date.fromisoformat(v["published"][:10])).days
    except Exception:
        d = 99
    return d < 3 and not v.get("views")


def _fmt_list_table(pdf, rows, cross_titles, shorts, today, metric_label="Views"):
    """One video list as a table. Optional metric columns are shown only when at least one row
    carries real data for them (so the period list, which only has views, drops the empty
    %-viewed / engagement / posted columns instead of printing 0% and blanks). Missing cells
    render as an em dash, never a fake 0."""
    full = pdf.w - pdf.l_margin - pdf.r_margin
    if not rows:
        pdf.set_font("Noto", size=8)
        pdf.set_text_color(*GREY)
        pdf.cell(0, 4.6, "  (none in this period)", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        return
    rows = list(rows[:10])
    proc = {id(v): _proc(v, today) for v in rows}

    def has(key):   # a column earns its place only if some settled row has a real value
        return any((v.get(key) or 0) > 0 and not proc[id(v)] for v in rows)

    def opt(key, fmt):
        def cell(v):
            if proc[id(v)]:
                return "—"
            x = v.get(key)
            return fmt(x) if x else "—"
        return cell

    def seen(v):                                             # the same figure the advice uses: without ads where that was measured
        x = v.get("pct_viewed_without_ads", v.get("pct_viewed"))
        return "—" if proc[id(v)] or not x else f"{round(x)}%"

    def views_cell(v):
        return "Processing" if proc[id(v)] else _n(v["views"])

    # column spec: (header, align, fixed weight | None for the Video column that takes the rest)
    spec = [("#", "L", 0.04, None), ("Video", "L", None, None)]
    if any(_posted(v["published"]) for v in rows):
        spec.append(("Posted", "L", 0.11, lambda v: _posted(v["published"]) or "—"))
    spec.append((metric_label, "R", 0.13, views_cell))
    if any(v.get("ad_views", 0) >= .01 * v["views"] and v["views"] for v in rows):
        spec.append(("No ads", "R", 0.11, lambda v: "—" if proc[id(v)] or "views_without_ads" not in v else _n(v["views_without_ads"])))
    if shorts:
        if has("pct_viewed"):
            spec.append(("% view", "R", 0.09, seen))
        if has("saves"):
            spec.append(("Saves", "R", 0.09, opt("saves", _n)))
        if has("shares"):
            spec.append(("Shares", "R", 0.09, opt("shares", _n)))
    else:
        if has("pct_viewed"):
            spec.append(("% viewed", "R", 0.10, seen))
        if has("engagement"):
            spec.append(("Engage.", "R", 0.10, opt("engagement", lambda x: f"{x:.2f}%")))
        if has("subs"):
            spec.append(("Subs +", "R", 0.09, opt("subs", _n)))
    used = sum(w for _, _, w, _ in spec if w)
    headers = [s[0] for s in spec]
    aligns = [s[1] for s in spec]
    widths = [full * ((1 - used) if w is None else w) for _, _, w, _ in spec]
    body = []
    for i, v in enumerate(rows, 1):
        ads = v["ad_views"] / v["views"] if v.get("views") and "ad_views" in v else 0
        tags = [f"{ads:.0%} of these views came from ads"] if ads >= .3 else []
        tags += [cross_titles[v["title"]]] if v["title"] in cross_titles else []
        title = v["title"] + ("  — " + ". ".join(tags) if tags else "")
        row = []
        for h, _, _, fn in spec:
            row.append(i if h == "#" else title if h == "Video" else fn(v))
        body.append(tuple(row))
    _table(pdf, headers, body, widths, aligns, wrap=(headers.index("Video"),))
    pdf.ln(1)


def _ad_led(pdf, rows):
    """Names the videos whose big numbers were bought, so nobody plans the next upload around them."""
    if not rows:
        return
    _bullets(pdf, "Big numbers because of ads (not used for the advice)",
             [f"{v['title']}: {_n(v['views'])} views {'in this period' if v['counted'] == 'this period' else 'of all time'}, {v['ad_views'] / v['views']:.0%} from ads. "
              f"{_n(v['views_without_ads'])} came without them." for v in rows])


def is_clip(df):
    """Up to a minute long, whatever YouTube called it at the time: no example of a long-form video."""
    return df["length"].fillna(9999) <= 60 if "length" in df else pd.Series(False, index=df.index)


def _posted(s):
    try:
        return dt.date.fromisoformat(str(s)[:10]).strftime("%b %Y")
    except Exception:
        return str(s)[:7]


def _sec_format(pdf, data, label, num):
    lists = (data.get("strategy_lists") or {}).get(label) or {}
    all_time = lists.get("all_time", [])
    top_period = lists.get("top_period", [])
    recent = lists.get("recent", [])
    if not any([all_time, top_period, recent]):
        return
    shorts = label == "Shorts"
    today = _today()
    sub = ("Up to 1 minute, or up to 3 minutes for uploads since 15 October 2024."
           if shorts else
           "Videos longer than a minute. Clips of up to a minute from before YouTube had Shorts are left out.")
    if pdf.get_y() > 215:
        pdf.add_page()
    _num_section(pdf, num, f"{label} performance", sub)
    if shorts:
        pdf.set_font("Noto", size=7.8)
        pdf.set_text_color(*GREY)
        pdf.multi_cell(0, 4, "Saves = times a video was added to a playlist. Shares = times it was sent to someone.",
                       new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
    period_titles = {v["title"] for v in top_period}
    all_titles = {v["title"] for v in all_time}
    _heading(pdf, f"Top {len(all_time)} of all time" if all_time else "Top videos of all time", RED)
    _fmt_list_table(pdf, all_time, {t: "Also top this period" for t in all_titles & period_titles},
                    shorts, today, "Views")
    if pdf.get_y() > 215:
        pdf.add_page()
    _heading(pdf, f"Top {len(top_period)} in this period" if top_period else "Top videos in this period", RED)
    _fmt_list_table(pdf, top_period, {t: "Also an all-time top video" for t in period_titles & all_titles},
                    shorts, today, "Views (period)")
    _ad_led(pdf, lists.get("ad_led"))
    if pdf.get_y() > 215:
        pdf.add_page()
    _heading(pdf, f"Latest {'Shorts' if shorts else 'long-form'} uploads in this period", RED)
    _fmt_list_table(pdf, recent, {}, shorts, today, "Views")
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    pdf.cell(0, 4, "Videos under 3 days old show \u201cProcessing\u201d and are left out of the summary.",
             new_x="LMARGIN", new_y="NEXT")
    if any("ad_views" in v for v in all_time + top_period):
        pdf.cell(0, 4, "The top lists are ranked by views that did not come from ads. % viewed leaves ads out where they were measured.", new_x="LMARGIN", new_y="NEXT")
    # analysis + actions: prefer AI (data['advice'][label]); fall back to data['diag']
    adv = (data.get("advice") or {}).get(label) or {}
    block = _diag(data, "shorts" if shorts else "long_form")
    tells = block.get("tells") or ([adv["analysis"]] if adv.get("analysis") else [])
    actions = block.get("actions") or adv.get("actions", [])
    _ta(pdf, {"tells": tells, "actions": actions})


# ---- Section 5: Audience loyalty --------------------------------------------------------------
def _sec_loyalty(pdf, data):
    lo = loyalty(data)
    if not lo:
        return
    _num_section(pdf, 6, "Do viewers stay, and do subscribers watch?",
                 "Do people keep watching, and do your subscribers show up?")
    tiles = []
    if "engaged" in lo:
        tiles.append(("Kept watching", _n(lo["engaged"]), "Past the first seconds"))
        tiles.append(("% who kept watching", f"{lo['engaged_rate']:.0%}", "Didn't leave right away"))
    if "sub_views" in lo:
        tiles.append(("Subscriber views", f"{lo['sub_views']:.0%}", "Audience that follows you"))
        tiles.append(("Subs' watch time", f"{lo['sub_watch']:.0%}", "Of total watch time"))
    _tiles(pdf, tiles, per_row=max(2, min(4, len(tiles))))
    if pdf.get_y() > 220:          # keep the full-width tile + commentary together on one page
        pdf.add_page()
    if "sub_avd" in lo:
        _tiles(pdf, [("Subscriber vs non-subscriber watch time",
                      f"{_dur(lo['sub_avd'])} vs {_dur(lo['non_avd'])}", "YouTube's own average view duration. It counts views differently from the watch-per-view table under Where viewers come from.")],
               per_row=1)
    block = _diag(data, "loyalty")
    if not block.get("tells"):
        tells = []
        if "engaged" in lo:
            ads = _paid_share(data)
            tells.append(f"{1 - lo['engaged_rate']:.0%} of views stop in the first few seconds."
                         + (f" Ads bring {ads:.0%} of views, and people did not choose those videos." if ads >= .3 else ""))
        if "sub_views" in lo:
            tells.append(f"Subscribers bring only {lo['sub_views']:.0%} of views: they are not seeing or not clicking "
                         "new uploads." if lo["sub_views"] < .1 else f"Subscribers bring {lo['sub_views']:.0%} of views.")
            if lo.get("sub_avd", 0) > lo.get("non_avd", 0):
                tells.append(f"When subscribers do watch, they stay longer ({_dur(lo['sub_avd'])} vs "
                             f"{_dur(lo['non_avd'])} per view). They are the most valuable viewers.")
        block = {"tells": tells,
                 "actions": ["Post a Community post with every new upload to reach subscribers directly.",
                             "Add an end screen and pinned comment linking each Short to its full video.",
                             "Reply to comments on long-form videos, where the loyal viewers are."]}
    _ta(pdf, block)


# ---- Section 6: Trends ------------------------------------------------------------------------
def _sec_trends(pdf, data):
    daily = data.get("daily")
    y = data.get("yearly")
    if (daily is None or daily.empty) and (y is None or y.empty):
        return
    if pdf.get_y() > 180:          # keep the heading with its chart
        pdf.add_page()
    _num_section(pdf, 7, "Trends", "Each graph marks uploads and labels its biggest peaks and dips.")
    tr = data.get("traffic")
    ad_heavy = False
    if tr is not None and not tr.empty:
        tot = tr["views"].sum() or 1
        adv = tr[tr.iloc[:, 0].astype(str) == "ADVERTISING"]["views"].sum()
        ad_heavy = adv / tot > 0.5
    if daily is not None and not daily.empty:
        _heading(pdf, "Daily views")
        pdf.ln(1)
        uploads = _uploads_by_day(data)
        paid = _paid_by_day(data)
        pdf.image(_annotated_daily_chart(daily, uploads, CHART_BLUE, ad_heavy, paid), w=pdf.w - 30)
        pdf.ln(1)
        block = _diag(data, "trends_daily")
        if not block.get("tells"):
            yv = daily["views"].astype(float).reset_index(drop=True)
            xd = pd.to_datetime(daily["day"]).reset_index(drop=True)
            pk, dp = _peaks_dips(yv)
            tells = [f"Biggest peak: {_n(yv[pk[0]])} views on {xd[pk[0]]:%d %b} — {_cause(xd[pk[0]], uploads, ad_heavy, paid)}."]
            if len(pk) > 1:
                tells.append(f"Next peak: {_n(yv[pk[1]])} on {xd[pk[1]]:%d %b} — {_cause(xd[pk[1]], uploads, ad_heavy, paid)}.")
            if dp:
                tells.append(f"Sharpest dip: {_n(yv[dp[0]])} on {xd[dp[0]]:%d %b} — {_cause(xd[dp[0]], uploads, ad_heavy, paid, dip=True)}.")
            block = {"tells": tells,
                     "actions": ["Ads made the biggest peak, so don't plan uploads around it." if _cause(xd[pk[0]], uploads, ad_heavy, paid).startswith("ads") else
                                 "Publish the next long video the day after a peak, when reach is highest.",
                                 "If a peak has no upload behind it, check whether an ad push drove it and for how long."]}
        _ta(pdf, block)
    if y is not None and not y.empty:
        if pdf.get_y() > 185:
            pdf.add_page()
        y = y.reset_index(drop=True)
        _heading(pdf, "Monthly watch hours (last 12 months)")
        pdf.ln(1)
        pdf.image(_yearly_chart(y), w=pdf.w - 30)
        pdf.ln(1)
        months = pd.to_datetime(y["month"])
        hrs = organic.hours(y)
        plain = hrs.equals(y["watch_hours"])
        avg = hrs.mean() or 1
        top = hrs.nlargest(3)
        low_i = hrs.idxmin()
        peaks = ", ".join(f"{months[i]:%b %Y} ({hrs[i] / avg - 1:+.0%})" for i in top.index)
        block = _diag(data, "trends_monthly")
        if not block.get("tells"):
            tells = [f"Strongest months{'' if plain else ', leaving out watch time from ads'}: {peaks} vs the monthly average.",
                     f"Quietest month: {months[low_i]:%b %Y} ({hrs[low_i] / avg - 1:+.0%})."]
            tops = _month_top_videos(data, [m.to_period("M") for m in months[top.index]])
            for m, vids in tops.items():
                if vids:
                    tells.append(f"Among the uploads of {m.strftime('%b %Y')}: " + "; ".join(vids[:2]) + ".")
            block = {"tells": tells,
                     "actions": [f"Keep the strongest video ideas for {months[top.index[0]]:%B} and the other peak months.",
                                 f"Plan extra uploads for {months[low_i]:%B}, the quietest month.",
                                 "Pitch brand deals for the channel's peak season."]}
        _ta(pdf, block)


# ---- Section 7: Where viewers come from -------------------------------------------------------
def _sec_traffic(pdf, data):
    tr = data.get("traffic")
    if tr is None or tr.empty:
        return
    _num_section(pdf, 8, "Where viewers come from",
                 "Grouped into Paid, People searching, YouTube recommending and Outside YouTube.")
    full = pdf.w - pdf.l_margin - pdf.r_margin
    total = tr["views"].sum() or 1
    rows = []
    for s, v, m in zip(tr.iloc[:, 0], tr["views"], tr["estimatedMinutesWatched"]):
        code = str(s)
        grp = TRAFFIC_GROUP.get(code, "")
        name = TRAFFIC_NAMES.get(code, code.replace("_", " ").title())
        if grp:
            name += f"  ({grp})"
        apv = _dur(round(m * 60 / v)) if v else "—"
        rows.append((name, _n(v), f"{v / total:.1%}", _n(m / 60), apv))
    _table(pdf, ["Source", "Views", "Share", "Watch hrs", "Avg watch / view"], rows[:10],
           [full * .40, full * .14, full * .12, full * .14, full * .20], ["L", "R", "R", "R", "R"], wrap=(0,))
    ads = _paid_share(data)
    tells = ["Avg watch per view shows which sources bring real viewers and which bring quick taps."]
    if ads >= .1:
        paid = tr[tr.iloc[:, 0].astype(str) == "ADVERTISING"].iloc[0]
        rest = tr[tr.iloc[:, 0].astype(str) != "ADVERTISING"]
        tells.append(f"Ads bring {ads:.0%} of views but {paid['estimatedMinutesWatched'] / (tr['estimatedMinutesWatched'].sum() or 1):.0%} "
                     f"of watch time. Without ads there were {_n(rest['views'].sum())} views.")
    _ta(pdf, _diag(data, "traffic") or {
        "tells": tells,
        "actions": ["Put the words people search for at the start of every title.",
                    *(["Review ad targeting if the paid avg watch per view is only a few seconds."] if ads >= .1 else []),
                    "Build playlists and end screens so viewers move from one video to the next."]})


# ---- Section 8: Who is watching ---------------------------------------------------------------
def all_views(data):
    """What a city's or region's share is taken from: every view of the period. YouTube names the city of a part of them only,
    so a share of the named ones would make every city look bigger than it is."""
    t, c = data.get("totals"), data.get("cities")
    named = 0 if c is None or c.empty else float(c["views"].sum())
    return max(0 if t is None or t.empty else float(t.iloc[0].get("views", 0) or 0), named) or 1


def _sec_audience(pdf, data):
    geo = data.get("geo")
    cities = data.get("cities")
    demo = data.get("demo")
    if geo is None and cities is None and demo is None:
        return
    _num_section(pdf, 9, "Who is watching", "Countries, regions and who the audience is.")
    full = pdf.w - pdf.l_margin - pdf.r_margin
    tiles = []
    if geo is not None and not geo.empty:
        tot = geo["views"].sum() or 1
        india = geo[geo["country"].astype(str).str.upper() == "IN"]["views"].sum()
        if india:
            tiles.append(("From India", f"{india / tot:.0%}"))
    if demo is not None and not demo.empty:
        f = demo[demo["gender"].astype(str).str.lower() == "female"]["viewerPercentage"].sum()
        piv = demo.pivot_table(index="ageGroup", columns="gender", values="viewerPercentage", aggfunc="sum").fillna(0)
        core = sum(piv.loc[a].sum() for a in piv.index if a in ("age25-34", "age35-44"))
        if f:
            tiles.append(("Women", f"{f / max(f + demo[demo['gender'].astype(str).str.lower()=='male']['viewerPercentage'].sum(),1):.0%}"))
        if core:
            tiles.append(("Aged 25-44", f"{core:.0f}%"))
    if tiles:
        _tiles(pdf, tiles, per_row=max(2, len(tiles)))
    # regions from cities
    if cities is not None and not cities.empty:
        reg = {}
        tot = all_views(data)
        for c, v in zip(cities["city"], cities["views"]):
            r = REGION_OF.get(str(c).lower(), str(c))
            reg[r] = reg.get(r, 0) + v
        top_reg = sorted(reg.items(), key=lambda kv: -kv[1])[:4]
        _heading(pdf, "Regions (share of all views, as far as YouTube names the city)")
        _table(pdf, ["Region", "Share"], [(r, f"{v / tot:.0%}") for r, v in top_reg],
               [full * .5, full * .2], ["L", "R"])
    # single age/gender table (all viewers)
    if demo is not None and not demo.empty:
        piv = demo.pivot_table(index="ageGroup", columns="gender", values="viewerPercentage",
                               aggfunc="sum").fillna(0)
        genders = [g for g in ("female", "male", "user_specified") if g in piv.columns]
        labels = {"female": "Women", "male": "Men", "user_specified": "Other"}
        rows = []
        for age, r in piv.iterrows():
            if r.sum() < 0.1:
                continue
            rows.append([_age(age)] + [f"{r[g]:.1f}%" for g in genders] + [f"{r.sum():.1f}%"])
        n = len(genders) + 2
        if pdf.get_y() + 14 + 6.5 * len(rows) > 272:
            pdf.add_page()
        _heading(pdf, "Age and gender")
        _table(pdf, ["Age group"] + [labels[g] for g in genders] + ["Total"], rows,
               [full / n] * n, ["L"] + ["R"] * (n - 1))
    tells, actions = [], []
    if demo is not None and not demo.empty:
        g = demo.groupby(demo["gender"].astype(str).str.lower())["viewerPercentage"].sum()
        a = demo.groupby("ageGroup")["viewerPercentage"].sum().nlargest(2)
        who = "women" if g.get("female", 0) >= g.get("male", 0) else "men"
        ages = " and ".join(_age(x) for x in sorted(a.index))
        tells.append(f"The core audience is {who} ({g.max():.0f}% of viewers), and {a.sum():.0f}% of viewers are aged {ages}.")
        actions.append(f"Tell brands who is watching in one line: mostly {who}, aged {ages}, with the top two regions named.")
    if cities is not None and not cities.empty:
        if _paid_share(data) >= .3:
            tells.append("City views can concentrate where ads run, not where the strongest content is.")
        actions.append("Check that the language and subtitles suit the largest region.")
    _ta(pdf, _diag(data, "audience") or {"tells": tells, "actions": actions})


# ---- Section 9: Key takeaways -----------------------------------------------------------------
def _sec_summary(pdf, data):
    """Section 2: the whole report in a minute — a plain-language performance summary, then the
    key action points pulled up front (so a reader sees the headline and what to do immediately)."""
    diag = data.get("diag") or {}
    summary = diag.get("summary")
    kt = _diag(data, "key_takeaways")
    working = kt.get("working") or []
    fixing = kt.get("fixing") or []
    nexts = kt.get("next_actions") or [{"text": a} for a in (data.get("advice") or {}).get("overall_actions", [])[:5]]
    if not (summary or working or fixing or nexts):
        return
    _num_section(pdf, 2, "Performance summary",
                 "The whole report in a minute — what's happening on the channel, and what to do about it.")
    if summary:
        paras = summary if isinstance(summary, list) else [summary]
        pdf.set_font("Noto", size=9.5)
        pdf.set_text_color(35, 35, 35)
        for p in paras:
            pdf.multi_cell(0, 5.2, str(p), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1.5)
    if working:
        _box(pdf, "What's working", SKY_INK, SKY, working[:3])
    if fixing:
        _box(pdf, "What needs fixing", RED, ROSE, fixing[:3])
    _key_actions(pdf, data, nexts)
    _checked(pdf, data)


def ads_known(data):
    """Whether YouTube's traffic sources, which hold the ad views, are there."""
    t = data.get("traffic")
    return t is not None and not t.empty


def ads_note(data):
    if not ads_known(data):
        return "YouTube didn't say how many of these views came from ads, so they can't be called organic. "
    a = data.get("ads_checked") or {}
    if not a.get("videos"):
        return ""
    led = a["led"]
    return (f"Ad views were measured for {a['videos']:,} videos and left out when ranking them"
            + (f"; {led} got most of {'its' if led == 1 else 'their'} views from ads. " if led else ". ")
            + "Views that YouTube added later because an ad made a video better known can't be separated. ")


NOT_REVIEWED = "The second reading by AI didn't work this time, so the lines nobody could check were left out. "


def checked_note(data):
    n = (data.get("checks") or {}).get("facts")
    second = "" if (data.get("checks") or {}).get("reviewed", True) else NOT_REVIEWED
    return ads_note(data) + (f"Before this report was released, {n:,} numbers and video titles in the written advice were compared with YouTube's data. "
            f"{second}The advice itself is written by AI, so use your judgement before a big change." if n else "")


def _checked(pdf, data):
    if checked_note(data):
        pdf.set_font("Noto", size=7.5)
        pdf.set_text_color(*GREY)
        pdf.multi_cell(0, 4, checked_note(data), new_x="LMARGIN", new_y="NEXT")


def _key_actions(pdf, data, nexts):
    full = pdf.w - pdf.l_margin - pdf.r_margin
    if nexts:
        if pdf.get_y() > 235:
            pdf.add_page()
        _heading(pdf, "Key action points — do these first", RED)
        pdf.ln(1)
        for i, a in enumerate(nexts[:5], 1):
            tag = a.get("section", "") if isinstance(a, dict) else ""
            txt = str(a.get("text", a) if isinstance(a, dict) else a)
            wide = full - 10 - (34 if tag else 0)
            pdf.set_font("Noto", size=9)
            if pdf.get_y() + 5 * len(pdf.multi_cell(wide, 5, txt, dry_run=True, output="LINES")) > pdf.page_break_trigger:
                pdf.add_page()                               # an action stays in one piece, beside its number
            y = pdf.get_y()
            pdf.set_fill_color(*RED)
            pdf.set_text_color(255, 255, 255)
            pdf.set_font("Noto", "B", 10)
            pdf.rect(pdf.l_margin, y, 7, 7, style="F")
            pdf.set_xy(pdf.l_margin, y + 0.6)
            pdf.cell(7, 6, str(i), align="C")
            pdf.set_xy(pdf.l_margin + 10, y)
            pdf.set_font("Noto", size=9)
            pdf.set_text_color(30, 30, 30)
            pdf.multi_cell(wide, 5, txt, new_x="LMARGIN", new_y="NEXT")
            end = pdf.get_y()                                # before the label at the side moves back up
            if tag:
                pdf.set_xy(pdf.w - pdf.r_margin - 32, y)
                pdf.set_font("Noto", size=7.5)
                pdf.set_text_color(*GREY)
                pdf.multi_cell(32, 4, tag, align="R", new_x="LMARGIN", new_y="NEXT")
            pdf.set_y(max(end, pdf.get_y(), y + 7))
            pdf.ln(2)


# ---- Section 10: Talk to an expert (CTA) ------------------------------------------------------
def _sec_cta(pdf, data, contact_email, booking_link):
    email = contact_email or "contact@pingnetwork.in"
    if pdf.get_y() > 210:
        pdf.add_page()
    pdf.ln(4)
    full = pdf.w - pdf.l_margin - pdf.r_margin
    y = pdf.get_y()
    pdf.set_fill_color(*RED_DEEP)
    pdf.rect(pdf.l_margin, y, full, 54, style="F")
    pdf.set_xy(pdf.l_margin + 6, y + 5)
    pdf.set_font("Noto", "B", 8)
    pdf.set_text_color(143, 220, 255)
    pdf.cell(0, 5, "TALK TO AN EXPERT", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(pdf.l_margin + 6)
    pdf.set_font("Noto", "B", 15)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 9, "You've seen the numbers. Not sure which to act on first?", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(pdf.l_margin + 6)
    pdf.set_font("Noto", size=9)
    pdf.set_text_color(225, 232, 245)
    pdf.multi_cell(full - 12, 4.8, "A report can tell you what's happening; the hard part is knowing which fixes "
                   "actually move the needle, and in what order. On a consultation call, Ping Network's team decodes "
                   "this report with you — what each number means for your channel, which three things to change this "
                   "month, and a clear 90-day plan. YouTube Certified Partner · 12+ years growing Indian channels · "
                   "This is a paid consultation.", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_x(pdf.l_margin + 6)
    pdf.set_font("Noto", "B", 9)
    pdf.set_text_color(*RED_DEEP)
    bx, by = pdf.l_margin + 6, pdf.get_y()
    pdf.set_fill_color(255, 255, 255)
    pdf.rect(bx, by, 52, 8, style="F")
    pdf.set_xy(bx, by + 1)
    link = f"mailto:{email}?subject=Decode my channel report"
    pdf.cell(52, 6, "Book a report decode call", align="C", link=link)
    pdf.set_xy(bx + 56, by + 1)
    pdf.set_font("Noto", size=8)
    pdf.set_text_color(210, 220, 240)
    pdf.cell(0, 6, f"{email} · mcn.pingnetwork.in")
    pdf.set_y(y + 58)


def _brand_fit(pdf, data, brand):
    """Brand Pitch: the brand's #1 question — is this channel a fit for them? Rendered up top."""
    bf = data.get("brandfit")
    if not bf:
        return
    who = brand.strip() if brand and brand.strip() else "your brand"
    verdict = bf.get("verdict") or "Partial fit"
    vcolor = {"strong fit": (31, 138, 76), "partial fit": (201, 148, 33), "possible fit": (201, 148, 33),
              "not a fit": (179, 38, 30)}.get(verdict.lower(), (201, 148, 33))
    _section(pdf, f"Is this channel right for {who}?")
    full = pdf.w - pdf.l_margin - pdf.r_margin
    y = pdf.get_y()
    cw = 36
    pdf.set_fill_color(*vcolor)
    pdf.rect(pdf.l_margin, y, cw, 9, style="F")
    pdf.set_xy(pdf.l_margin, y + 1.6)
    pdf.set_font("Noto", "B", 10)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(cw, 6, verdict.upper(), align="C")
    pdf.set_xy(pdf.l_margin + cw + 4, y)
    pdf.set_font("Noto", "B", 10.5)
    pdf.set_text_color(*NAVY)
    pdf.multi_cell(full - cw - 4, 4.8, bf.get("headline", ""), new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(pdf.get_y(), y + 9) + 3)
    if data.get("fit"):
        _fit_proof(pdf, data["fit"], full)
    decoded = [d for d in bf.get("decoded", []) if isinstance(d, dict)]
    if decoded:
        _table(pdf, ["What the data shows", f"What it means for {who}"],
               [(d.get("metric", ""), d.get("means", "")) for d in decoded],
               [full * 0.38, full * 0.62], ["L", "L"], wrap=(0, 1))
        pdf.ln(1)
    _bullets(pdf, "Why it fits", bf.get("reasons_for", []))
    _bullets(pdf, "Watch-outs for this brand", bf.get("reasons_against", []))
    _bullets(pdf, "Best-matched products", bf.get("best_products", []))
    if data.get("fit"):
        _bullets(pdf, "Video ideas, each built on a video that already worked", [f"{x['text']} Built on '{x['title']}' ({x['views']:,} views without ads)." for x in bf.get("ideas", [])])
        _bullets(pdf, "What viewers wrote, word for word", [f"\u201c{printable(c['text'])}\u201d (on '{c['title']}')" for c in bf.get("quotes", []) if printable(c["text"])])
        _bullets(pdf, "What to know before you decide", [data["fit"]["limitation"]])
        _bullets(pdf, "Next step", [f"Contact {data['fit']['contact']} to plan the campaign for {who}."])
    pdf.ln(1)


def printable(text):
    """A comment for the PDF: without emoji, and only when the report's fonts have all its letters."""
    t = " ".join("".join(c for c in str(text) if unicodedata.category(c) not in ("So", "Sk", "Cs", "Cn") and c not in "\ufe0f\u200d").split())
    return t if t and all(ord(c) < 0x250 or 0x900 <= ord(c) <= 0x97f or 0x1e00 <= ord(c) <= 0x1eff or 0x2010 <= ord(c) <= 0x203a for c in t) else ""


def _fit_proof(pdf, f, full):
    """The measured reasons: claim, number and source. Written by code."""
    from tools.pitch import fit
    pdf.set_font("Noto", size=8.5)
    pdf.set_text_color(40, 40, 40)
    pdf.multi_cell(0, 4.6, fit.measured(f), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    _table(pdf, ["Why", "What was measured", "Source"], [(r["name"], r["finding"], r["source"]) for r in fit.reasons(f)],
           [full * .2, full * .5, full * .3], ["L", "L", "L"], wrap=(0, 1, 2))
    pdf.ln(1)


def plain_summary(data):
    """The written summary from the numbers alone, for when the AI one couldn't be made. Same shape as advise.summarise."""
    row, ch, org, lo = data["totals"].iloc[0], changes(data), organic_views(data), loyalty(data)
    title = ((data.get("info") or {}).get("snippet") or {}).get("title", "This channel")

    def move(k):
        return "" if k not in ch else ", the same as the period before" if ch[k] == 0 else \
            f", {'up' if ch[k] > 0 else 'down'} {abs(ch[k]):,}% on the period before"
    first = f"{title} had {_n(row['views'])} views in this period{move('views')}."
    good, bad = [], []
    if org is not None:
        first += f" Ads brought {_paid_share(data):.0%} of them. Without ads there were {_n(org)} views{move('organic')}."
    vids = [v for x in (data.get("strategy_lists") or {}).values() for v in x.get("top_period", [])]
    led = [v for x in (data.get("strategy_lists") or {}).values() for v in x.get("ad_led", []) if v.get("counted") == "this period"]
    best = max(vids, key=lambda v: v.get("views_without_ads", v["views"]), default=None)
    paid = max((v for v in vids + led if v.get("ad_views", 0) >= .5 * max(v["views"], 1)), key=lambda v: v["views"], default=None)
    second = ""
    if paid:
        second = (f"The most viewed video, '{paid['title']}', got {_n(paid['ad_views'])} of its {_n(paid['views'])} views from ads, "
                  "so its number shows the ad budget more than what viewers chose.")
        bad.append(f"'{paid['title']}' depends on ads: {_n(paid['views_without_ads'])} views came without them.")
    if best and best is not paid:
        good.append(f"'{best['title']}' brought {_n(best.get('views_without_ads', best['views']))} views in this period"
                    + (" without ads." if "ad_views" in best else "."))
    for k, name in (("organic" if org is not None else "views", "Views without ads" if org is not None else "Views"), ("watch", "Watch time")):
        if ch.get(k):
            (good if ch[k] > 0 else bad).append(f"{name} {'rose' if ch[k] > 0 else 'fell'} {abs(ch[k]):,}% on the period before.")
    t = data.get("traffic")
    if t is not None and not t.empty:
        s = t[t.iloc[:, 0].astype(str) == "YT_SEARCH"]["views"].sum() / (t["views"].sum() or 1)
        if s >= .15:
            good.append(f"YouTube search brings {s:.0%} of views, so titles and topics are being found.")
    if lo.get("engaged_rate") is not None:
        (good if lo["engaged_rate"] >= .5 else bad).append(f"{lo['engaged_rate']:.0%} of views went past the first few seconds.")
    if lo.get("sub_views") is not None and lo["sub_views"] < .1:
        bad.append(f"Subscribers bring only {lo['sub_views']:.0%} of views.")
    steps = (data.get("advice") or {}).get("overall_actions", [])[:5]
    return {"summary": [x for x in (first, second) if x],
            "key_takeaways": {"working": good[:3], "fixing": bad[:3], "next_actions": [{"text": str(a)} for a in steps]}}


def report_facts(data, start, end):
    """A compact, JSON-able digest of the whole report — fed to advise.summarise and advise.brand_fit
    so the AI can write a precise summary and judge brand fit from real numbers."""
    f = {"period": f"{start} to {end}"}
    if age(data):
        f["channel_age_years"] = age(data)
    info = (data.get("info") or {}).get("statistics", {})
    t = data.get("totals")
    if t is not None and not t.empty:
        r = t.iloc[0]
        er = (r.get("likes", 0) + r.get("comments", 0) + r.get("shares", 0)) / max(r.get("views", 1), 1) * 100
        f["this_period"] = {"views": int(r.get("views", 0)),
                            "watch_hours": round(r.get("estimatedMinutesWatched", 0) / 60),
                            "engagement_rate_pct": round(er, 2)}
    ch, org = changes(data), organic_views(data)
    if ch:
        f["change_vs_previous_period"] = {f"{k}_{'points' if k == 'engagement' else 'pct'}": v for k, v in ch.items()}
    if org is not None:
        f["views_without_ads"] = org
    f["lifetime"] = {"subscribers": int(info.get("subscriberCount", 0) or 0),
                     "total_views": int(info.get("viewCount", 0) or 0),
                     "videos": int(info.get("videoCount", 0) or 0)}
    lo = loyalty(data)
    if lo:
        f["loyalty"] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in lo.items()
                        if k in ("engaged", "engaged_rate", "sub_views", "sub_watch", "sub_avd", "non_avd")}
    fm = data.get("formats")
    if fm is not None and not fm.empty:
        tot = fm["views"].sum() or 1
        f["format_mix_share"] = {_format_name(r.iloc[0]): round(r["views"] / tot, 3) for _, r in fm.iterrows()}
    sl = data.get("strategy_lists") or {}
    if sl:
        def topn(label, key):
            return [{k: v[k] for k in ("title", "views", "ad_views", "views_without_ads", "pct_viewed_without_ads") if k in v} for v in (sl.get(label, {}).get(key, []) or [])[:5]]
        f["top_longform_all_time"] = topn("Long-form", "all_time")
        f["top_shorts_all_time"] = topn("Shorts", "all_time")
        f["recent_longform_uploads"] = topn("Long-form", "recent")
        f["recent_shorts_uploads"] = topn("Shorts", "recent")
        f["top_longform_this_period"] = topn("Long-form", "top_period")
        f["top_shorts_this_period"] = topn("Shorts", "top_period")
        if any(x.get("ad_led") for x in sl.values()):
            f["big_only_because_of_ads"] = topn("Long-form", "ad_led") + topn("Shorts", "ad_led")
    tr = data.get("traffic")
    if tr is not None and not tr.empty:
        tot = tr["views"].sum() or 1
        src, adv = {}, 0.0
        for s, v in zip(tr.iloc[:, 0], tr["views"]):
            src[TRAFFIC_NAMES.get(str(s), str(s))] = round(v / tot, 3)
            if str(s) == "ADVERTISING":
                adv = v / tot
        f["traffic_share"] = dict(sorted(src.items(), key=lambda kv: -kv[1])[:6])
        f["paid_share"] = round(adv, 3)
    demo = data.get("demo")
    if demo is not None and not demo.empty:
        g = demo["gender"].astype(str).str.lower()
        fem = demo[g == "female"]["viewerPercentage"].sum()
        male = demo[g == "male"]["viewerPercentage"].sum()
        piv = demo.pivot_table(index="ageGroup", columns="gender", values="viewerPercentage",
                               aggfunc="sum").fillna(0)
        core = sum(piv.loc[a].sum() for a in piv.index if a in ("age25-34", "age35-44"))
        f["audience"] = {"women_pct": round(fem / max(fem + male, 1) * 100), "aged_25_44_pct": round(core)}
    geo = data.get("geo")
    if geo is not None and not geo.empty:
        tot = geo["views"].sum() or 1
        f["top_countries_share"] = {str(c): round(v / tot, 3)
                                    for c, v in zip(geo["country"].head(5), geo["views"].head(5))}
    cities = data.get("cities")
    if cities is not None and not cities.empty:
        tot = all_views(data)
        reg = {}
        for c, v in zip(cities["city"], cities["views"]):
            r = REGION_OF.get(str(c).lower(), str(c))
            reg[r] = reg.get(r, 0) + v
        f["regions_share_of_all_views_where_city_is_known"] = {k: round(v / tot, 3) for k, v in sorted(reg.items(), key=lambda kv: -kv[1])[:4]}
    u = data.get("usp") or {}
    if u:
        f["usp_line"] = u.get("usp", "")
        f["content_themes"] = u.get("content_themes") or u.get("brand_signals") or []
        if not (data.get("fit") or data.get("brandfit")):
            f["best_for_brands"] = u.get("best_for_brands") or []
    if data.get("fit"):
        from tools.pitch import fit
        f["fit_check"] = fit.facts(data["fit"])
    return f


def _diagnosis_body(pdf, data, start, end, contact_email, booking_link, voice):
    global _DIAG
    _DIAG = True
    try:
        _sec_snapshot(pdf, data, start, end)
        _sec_summary(pdf, data)          # 2: performance summary + key action points, up front
        _sec_usp(pdf, data)              # 3
        _sec_format(pdf, data, "Long-form", 4)
        _sec_format(pdf, data, "Shorts", 5)
        _sec_loyalty(pdf, data)          # 6
        _sec_trends(pdf, data)           # 7
        _sec_traffic(pdf, data)          # 8
        _sec_audience(pdf, data)         # 9
        if voice:                        # Audience Voice pages (kept per the brief)
            if "summary" in voice:
                _voice(pdf, voice, pitch=False)
            else:
                for label, v in voice.items():
                    _voice(pdf, v, label, False)
        _sec_cta(pdf, data, contact_email, booking_link)   # 10
        return bytes(pdf.output())
    finally:
        _DIAG = False


def build_pdf(data, start, end, prepared_by="Ping Network", voice=None, sections=None, prepared_for="",
              mode="pitch", contact_email="", booking_link="", white=False):
    """mode='pitch' -> brand-facing media kit; mode='diagnosis' -> full internal audit. white=True leaves out Ping's name and logo."""
    pitch = mode != "diagnosis"
    white = white and pitch
    if white:
        prepared_by = ""
    if sections is not None:
        dropped = {k for sec, keys in SECTION_KEYS.items() if sec not in sections for k in keys}
        data = {k: v for k, v in data.items() if k not in dropped}
        if "Audience Voice" not in sections:
            voice = None
    show_glance = sections is None or "Channel at a glance" in sections
    show_summary = sections is None or "Summary" in sections
    show_strategy = sections is None or "Video strategy" in sections
    pdf = _setup()
    info = data.get("info") or {}
    title = info.get("snippet", {}).get("title", "YouTube channel")
    channel_id = info.get("id", "")
    stats = info.get("statistics", {})
    pdf.footer_text = (f"{'' if white else 'Ping Network · '}{title} · YouTube Analytics data, read-only access granted by the channel owner")
    pdf.add_page()

    # ---- cover band
    pdf.set_fill_color(*BLUE)
    pdf.rect(0, 0, pdf.w, 44, style="F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 44, pdf.w, 1.4, style="F")
    design.on_cover(pdf, 44)
    if (mark := design.logo(LOGO)) and not white:
        pdf.set_fill_color(255, 255, 255)
        pdf.rect(pdf.w - 15 - 32, 11, 32, 16, style="F", round_corners=True, corner_radius=2.5)
        pdf.image(mark, x=pdf.w - 15 - 32 + 4, y=13, w=24, h=12, keep_aspect_ratio=True)
    pdf.set_xy(15, 10)
    pdf.set_font("Noto", "B", 9)
    pdf.set_text_color(*DEEP)
    pdf.cell(0, 5, ("" if white else "PING NETWORK  ·  ") + ("BRAND PITCH" if pitch else "CHANNEL DIAGNOSIS"),
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Noto", "B", 20)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 11, _fit(pdf, title, pdf.w - 30 - 38), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Noto", size=9)
    pdf.set_text_color(*DEEP)
    pdf.cell(0, 5, f"Period: {start:%d %b %Y} – {end:%d %b %Y}     Channel ID: {channel_id}",
             new_x="LMARGIN", new_y="NEXT")
    who = " ".join(["Prepared", *([f"for {prepared_for}"] if prepared_for else []), *([f"by {prepared_by}"] if prepared_by else [])])
    pdf.cell(0, 5, f"{who} on {_today():%d %b %Y}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(52)

    if not pitch:
        return _diagnosis_body(pdf, data, start, end, contact_email, booking_link, voice)

    # ---- summary (pitch) / action points (diagnosis)
    if show_summary:
        if pitch:
            _summary(pdf, data, start, end, voice, pitch)
            _checked(pdf, data)
        else:
            _actions(pdf, data)
        if pdf.page_no() == 1 and pdf.get_y() > 150:
            pdf.add_page()

    # ---- brand-fit verdict (the brand's first question, up top)
    if data.get("brandfit"):
        _brand_fit(pdf, data, prepared_for)

    # ---- channel at a glance
    if show_glance:
        _section(pdf, "Channel at a glance (lifetime)")
        _tiles(pdf, [("Subscribers", _n(stats.get("subscriberCount"))),
                     ("Total views", _n(stats.get("viewCount"))),
                     ("Videos", _n(stats.get("videoCount")))], per_row=3)

    # ---- creator USP (lifetime)
    life = data.get("lifetime")
    if life is not None:
        _usp(pdf, life, data.get("usp"), pitch, bool(data.get("brandfit")))
    if not pitch and show_strategy:
        _video_strategy(pdf, data)

    # ---- period performance
    t = data.get("totals")
    if t is not None and not t.empty:
        r = t.iloc[0]
        _section(pdf, "Performance in this period")
        _tiles(pdf, [
            ("Views", _n(r["views"])),
            ("Watch time (hours)", _n(r["estimatedMinutesWatched"] / 60)),
            ("Avg view duration", _dur(r["averageViewDuration"])),
            ("Net subscribers", f"{int(r['subscribersGained'] - r['subscribersLost']):+,}"),
            ("Subscribers gained", _n(r["subscribersGained"])),
            ("Likes", _n(r["likes"])),
            ("Comments", _n(r["comments"])),
            ("Shares", _n(r["shares"])),
        ])
    _loyalty(pdf, data)
    _viewer_mix(pdf, data)
    _reach(pdf, data)

    rev = data.get("revenue")
    if rev is not None and not rev.empty:
        r = rev.iloc[0]
        _section(pdf, "Revenue (estimated, USD)")
        _tiles(pdf, [("Estimated revenue", _money(r["estimatedRevenue"])),
                     ("Ad revenue", _money(r["estimatedAdRevenue"])),
                     ("CPM", _money(r["cpm"])),
                     ("Playback-based CPM", _money(r["playbackBasedCpm"]))])

    # ---- charts
    daily = data.get("daily")
    if daily is not None and not daily.empty:
        if pdf.get_y() > 200:                                # the heading stays with its chart
            pdf.add_page()
        _section(pdf, "Trends")
        pdf.image(_chart(daily, "views", "Daily views", ACCENT), w=pdf.w - 30)
        pdf.ln(2)
        if pdf.get_y() > 215:
            pdf.add_page()
        daily = daily.copy()
        daily["watch_hours"] = daily["estimatedMinutesWatched"] / 60
        pdf.image(_chart(daily, "watch_hours", "Daily watch time (hours)", NAVY), w=pdf.w - 30)
    rd = data.get("revenue_daily")
    if rd is not None and not rd.empty:
        if pdf.get_y() > 215:
            pdf.add_page()
        pdf.ln(2)
        pdf.image(_chart(rd, "estimatedRevenue", "Daily estimated revenue (USD)", (46, 139, 87), money=True),
                  w=pdf.w - 30)

    # ---- 12-month trend
    y = data.get("yearly")
    if y is not None and not y.empty:
        y = y.reset_index(drop=True)
        if pdf.get_y() > 200:
            pdf.add_page()
        _section(pdf, "12-month trend (last 12 full months)")
        pdf.image(_yearly_chart(y), w=pdf.w - 30)
        months = pd.to_datetime(y["month"])
        hrs = organic.hours(y)
        plain = hrs.equals(y["watch_hours"])
        top = hrs.nlargest(3)
        avg = hrs.mean() or 1
        low_i = hrs.idxmin()
        pdf.set_font("Noto", size=9)
        pdf.set_text_color(30, 30, 30)
        peaks = ", ".join(f"{months[i]:%b %Y} ({hrs[i] / avg - 1:+.0%})" for i in top.index)
        pdf.multi_cell(0, 5, f"Peak months by watch time{'' if plain else ' without ads'}: {peaks} vs the monthly average. "
                             f"Quietest month: {months[low_i]:%b %Y} ({hrs[low_i] / avg - 1:+.0%}). "
                             f"Total over 12 months: {_n(y['views'].sum())} views, {_n(y['watch_hours'].sum())} watch hours.",
                       new_x="LMARGIN", new_y="NEXT")

    full = pdf.w - pdf.l_margin - pdf.r_margin

    # ---- traffic sources
    tr = data.get("traffic")
    if tr is not None and not tr.empty:
        _section(pdf, "Where viewers came from")
        total = tr["views"].sum() or 1
        rows = [(TRAFFIC_NAMES.get(s, str(s).replace("_", " ").title()), _n(v), f"{v / total:.1%}",
                 _n(m / 60)) for s, v, m in zip(tr.iloc[:, 0], tr["views"], tr["estimatedMinutesWatched"])][:10]
        _table(pdf, ["Traffic source", "Views", "Share", "Watch hours"], rows,
               [full * .5, full * .18, full * .14, full * .18], ["L", "R", "R", "R"])

    # ---- geography
    geo = data.get("geo")
    if geo is not None and not geo.empty:
        _section(pdf, "Top countries")
        total = geo["views"].sum() or 1
        rows = [(_country(c), _n(v), f"{v / total:.1%}", _n(m / 60))
                for c, v, m in zip(geo["country"], geo["views"], geo["estimatedMinutesWatched"])][:10]
        _table(pdf, ["Country", "Views", "Share of top 25", "Watch hours"], rows,
               [full * .5, full * .18, full * .14, full * .18], ["L", "R", "R", "R"])

    # ---- top cities
    cities = data.get("cities")
    if cities is not None and not cities.empty:
        _section(pdf, "Top cities")
        total = all_views(data)
        rows = [(c, _country(k), _n(v), f"{v / total:.1%}", _n(m / 60))
                for c, k, v, m in zip(cities["city"], cities["country"], cities["views"],
                                      cities["estimatedMinutesWatched"])][:15]
        _table(pdf, ["City", "Country", "Views", "Of all views", "Watch hours"], rows,
               [full * .32, full * .22, full * .15, full * .15, full * .16], ["L", "L", "R", "R", "R"])
        pdf.set_font("Noto", size=7.5)
        pdf.set_text_color(*GREY)
        pdf.cell(0, 5, "YouTube's estimate. It names the city for a part of the views only, and gives no age or gender per city.",
                 new_x="LMARGIN", new_y="NEXT")

    # ---- audience
    for key, sec_title in (("demo", "Audience: all viewers (share of views)"),
                           ("demo_in", "Audience in India (share of India's views)")):
        demo = data.get(key)
        if demo is None or demo.empty:
            continue
        _section(pdf, sec_title)
        piv = demo.pivot_table(index="ageGroup", columns="gender", values="viewerPercentage",
                               aggfunc="sum").fillna(0)
        genders = [g for g in ("female", "male", "user_specified") if g in piv.columns]
        rows = []
        for age, r in piv.iterrows():
            rows.append([_age(age)] + [f"{r[g]:.1f}%" for g in genders] + [f"{r.sum():.1f}%"])
        rows.append(["All ages"] + [f"{piv[g].sum():.1f}%" for g in genders] + [f"{piv.values.sum():.0f}%"])
        labels = {"female": "Female", "male": "Male", "user_specified": "Other"}
        n = len(genders) + 2
        _table(pdf, ["Age group"] + [labels[g] for g in genders] + ["Total"], rows,
               [full / n] * n, ["L"] + ["R"] * (n - 1))

    # ---- shorts vs long-form
    fm = data.get("formats")
    if fm is not None and not fm.empty:
        _section(pdf, "Shorts vs long-form (share of views)")
        total = fm["views"].sum() or 1
        _tiles(pdf, [(f"{_format_name(r.iloc[0])} views",
                      f"{_n(r['views'])}  ({r['views'] / total:.0%})") for _, r in fm.head(4).iterrows()],
               per_row=min(4, len(fm)))

    vids = data.get("videos")
    if vids is not None and not vids.empty:
        fmt = vids["format"] if "format" in vids else pd.Series(["Long-form"] * len(vids), index=vids.index)
        groups = [("Top Shorts in this period", vids[fmt == "Short"]),
                  ("Top long-form videos in this period", vids[(fmt != "Short") & ~is_clip(vids)])]
        for title_, df in groups:
            if df.empty:
                continue
            _section(pdf, title_)
            rows = [(i + 1, r.get("title") or r["video"], _n(r["views"]), _n(r["estimatedMinutesWatched"] / 60),
                     _dur(r["averageViewDuration"]), _dur(r.get("length")), _n(max(0, r["likes"])),
                     _n(r["subscribersGained"]))
                    for i, (_, r) in enumerate(df.head(10).iterrows())]
            if "ad_views" in df and (df["ad_views"].fillna(0) >= .01 * df["views"]).any():      # show it where it changes the picture
                rows = [(*r[:3], _n(x["views"] - x["ad_views"]) if x["ad_views"] == x["ad_views"] else "–", *r[4:]) for r, (_, x) in zip(rows, df.head(10).iterrows())]
                third = "No ads"
            else:
                third = "Watch hrs"
            _table(pdf, ["#", "Video", "Views", third, "Avg view", "Length", "Likes", "Subs +"], rows,
                   [full * .05, full * .39, full * .11, full * .1, full * .08, full * .08, full * .09, full * .1],
                   ["L", "L", "R", "R", "R", "R", "R", "R"])
        pdf.set_font("Noto", size=7.5)
        pdf.set_text_color(*GREY)
        pdf.cell(0, 5, "Shorts = up to 1 minute, or up to 3 minutes since 15 October 2024. Clips of up to a minute from before YouTube had Shorts are left out.", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(3)
    pdf.set_auto_page_break(True, margin=8)       # let the short source note use the bottom margin
    pdf.set_font("Noto", size=7.5)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 4, "Source: YouTube Analytics API. Figures are YouTube's estimates for the period shown and "
                         "may differ slightly from YouTube Studio due to data processing delays (usually 2–3 days).")
    pdf.set_auto_page_break(True, margin=18)
    rec = data.get("recent")
    if rec is not None and not rec.empty:
        _recent(pdf, rec.reset_index(drop=True), data.get("recent_decode"), pitch)
    if voice:
        if "summary" in voice:            # a single analysis
            _voice(pdf, voice, pitch=pitch)
        else:                             # {"Shorts": ..., "Long-form videos": ...}
            for label, v in voice.items():
                _voice(pdf, v, label, pitch)
    if pitch:
        _closing(pdf, data, voice, title, contact_email, booking_link, prepared_by)
    return bytes(pdf.output())

