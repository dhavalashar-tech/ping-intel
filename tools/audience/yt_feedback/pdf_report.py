"""Build a shareable, multi-page PDF of an Audience Voice report (fpdf2, pure Python)."""
from __future__ import annotations

import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from fpdf import FPDF

try:
    from tools.engine import design
except ImportError:                                          # run on its own, from its own folder
    import sys
    sys.path.append(str(Path(__file__).resolve().parents[3]))
    from tools.engine import design

from .analyze import FeedbackReport, Item
from .youtube import Comment

FONTS = Path(__file__).resolve().parent / "fonts"

# ---- Branding: change these, or set them as Streamlit secrets / environment variables ----
LOGO = Path(os.getenv("PING_LOGO", Path(__file__).resolve().parent / "assets" / "ping-logo.png"))
WEBSITE_URL = os.getenv("PING_WEBSITE_URL", "https://mcn.pingnetwork.in/")
CONTACT_URL = os.getenv("PING_CONTACT_URL", "https://mcn.pingnetwork.in/contact/")
BRAND = "Ping Network Creator Suite"
CTA_LABEL = "Join the network"
KAACHING_URL = os.getenv("PING_KAACHING_URL", "https://kaaching.pingnetwork.in/")

# Palette (RGB)
INK = (24, 32, 44)
MUTED = (93, 102, 118)
LINE = (225, 228, 235)
SOFT = (244, 245, 248)
COVER = (66, 148, 248)     # Ping blue
DEEP = (4, 18, 71)         # small text on the cover
CORAL = (255, 104, 73)
ACCENT = (17, 42, 140)     # navy
ACCENT_SOFT = (236, 245, 253)
POS = (35, 135, 90)
NEU = (154, 161, 173)
NEG = (201, 68, 59)
SENT_COLOR = {"positive": POS, "negative": NEG, "mixed": (191, 130, 20), "neutral": NEU}

# Characters no bundled font can draw (emoji, pictographs, variation selectors).
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0000FE00-\U0000FE0F\U0001F900-\U0001F9FF\U0000200D\U000020E3]+"
)


# Fonts for scripts that the two main ones can't draw. Each is loaded only when a report holds such a letter.
_MORE = [(re.compile(f"[{r}]"), name, f, b) for r, name, f, b in (
    ("\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufefe", "arabic", "Vazirmatn-Regular.ttf", "Vazirmatn-Bold.ttf"),
    ("\u0a80-\u0aff", "gujarati", "NotoSansGujarati-Regular.ttf", "NotoSansGujarati-Bold.ttf"), ("\u0b00-\u0b7f", "odia", "NotoSansOriya-Regular.ttf", "NotoSansOriya-Bold.ttf"),
    ("\u0c00-\u0c7f", "telugu", "NotoSansTelugu-Regular.ttf", "NotoSansTelugu-Bold.ttf"), ("\u0c80-\u0cff", "kannada", "NotoSansKannada-Regular.ttf", "NotoSansKannada-Bold.ttf"),
    ("\u0d80-\u0dff", "sinhala", "NotoSansSinhala-Regular.ttf", "NotoSansSinhala-Bold.ttf"), ("\u0e00-\u0e7f", "thai", "NotoSansThai-Regular.ttf", "NotoSansThai-Bold.ttf"),
    ("\u1100-\u11ff\u3130-\u318f\uac00-\ud7af", "hangul", "NanumGothic-Regular.ttf", "NanumGothic-Regular.ttf"),
    ("\u2e80-\u312f\u3190-\u9fff\uf900-\ufaff\uff00-\uffef", "cjk", "DroidSansFallbackFull.ttf", "DroidSansFallbackFull.ttf"))]
CANT_PRINT = "This comment uses letters that the PDF can't print."


@lru_cache(maxsize=None)
def _drawable() -> frozenset[int]:
    from fontTools.ttLib import TTFont
    return frozenset(c for f in {"DejaVuSans.ttf", "FreeSans.ttf", *(m[2] for m in _MORE)} for c in TTFont(FONTS / f, lazy=True).getBestCmap())


def unprintable(text: str) -> str:
    """The letters in it that no font of the PDF has. The PDF would leave them out without a word."""
    return "".join(ch for ch in clean(text) if unicodedata.category(ch)[0] in "LMN" and ord(ch) not in _drawable())


def _plain_letters(text: str) -> str:
    """Fancy lettering such as 𝓵𝓸𝓿𝓮 as ordinary letters, when no font has it."""
    return text if text.isascii() else "".join(ch if ord(ch) in _drawable() else unicodedata.normalize("NFKC", ch) for ch in text)


def shown(text: str, n: int = 260) -> str:
    """A comment as the PDF prints it, or a plain word that it can't."""
    t = _short(text, n)
    return CANT_PRINT if unprintable(t) else t


def clean(text: str) -> str:
    text = _plain_letters(_EMOJI.sub("", str(text or "")))
    return re.sub(r"\s+", " ", text).strip()


def _display_url(url: str) -> str:
    return re.sub(r"^https?://", "", url).rstrip("/")


def _short(text: str, n: int) -> str:
    t = clean(text)
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


class _PDF(design.Look, FPDF):
    def __init__(self, video_title: str):
        super().__init__(format="A4", unit="mm")
        self.video_title = video_title
        self.add_font("body", "", str(FONTS / "DejaVuSans.ttf"))
        self.add_font("body", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
        self.add_font("indic", "", str(FONTS / "FreeSans.ttf"))
        self.add_font("indic", "B", str(FONTS / "FreeSansBold.ttf"))
        self.set_fallback_fonts(["indic"], exact_match=False)
        self.more: list[str] = []
        try:
            self.set_text_shaping(True)  # needs uharfbuzz; joins Devanagari/Tamil letters correctly
        except Exception:
            pass
        self.set_margins(18, 20, 18)
        self.c_margin = 0  # no hidden cell padding: text, numbers, boxes and rules share one left edge
        self.set_auto_page_break(True, margin=22)
        self.alias_nb_pages()

    def normalize_text(self, text):
        """Every text that is printed passes here: load the font for its script before it is needed."""
        for letters, name, regular, bold in _MORE:
            if name not in self.fonts and letters.search(text or ""):
                self.add_font(name, "", str(FONTS / regular))
                self.add_font(name, "B", str(FONTS / bold))
                self.more.append(name)
                self.set_fallback_fonts([*self.more, "indic"], exact_match=False)
                if name == "arabic":                         # joined letters must come from one font, so the main ones hand over this script
                    for f in ("body", "bodyB", "indic", "indicB"):
                        for c in [c for c in self.fonts[f].cmap if letters.match(chr(c))]:
                            del self.fonts[f].cmap[c]
        return super().normalize_text(text)

    def _render_styled_text_line(self, *args, **kwargs):
        """fpdf2 2.9 forgets to choose a font again after a line that used a second one (Hindi in an English line, say), and what follows is invisible.
        So the font is chosen anew for every line."""
        self.current_font_is_set_on_page = False
        return super()._render_styled_text_line(*args, **kwargs)

    def output(self, *args, **kwargs):
        """Signs drawn apart from their letter (as in Hindi) carry no letter of their own, and a PDF reader shows their inner number instead. Call them "nothing"."""
        for font in self.fonts.values():
            ids = getattr(getattr(font, "subset", None), "_char_id_per_glyph", None)
            for glyph in [g for g in ids or {} if g is not None and g.unicode == ()]:
                glyph.unicode = (0x200B,)
            if ids:
                font.subset._char_id_per_glyph = dict(ids.items())
        return super().output(*args, **kwargs)

    def logo_width(self, h: float) -> float:
        if src := design.logo(LOGO):
            from PIL import Image
            with Image.open(src) as im:
                return h * im.width / im.height
        self.set_font("body", "B", h * 2.4)
        return self.get_string_width("PING")

    def logo(self, x: float, y: float, h: float, dark: bool = False) -> float:
        """Draw the Ping logo (or a text placeholder) with its top-left at x, y. Returns its width."""
        if src := design.logo(LOGO):
            info = self.image(src, x, y, h=h, link=WEBSITE_URL)
            return float(info.rendered_width)
        self.set_font("body", "B", h * 2.4)
        self.set_text_color(*((255, 255, 255) if dark else ACCENT))
        w = self.get_string_width("PING")
        self.set_xy(x, y)
        self.cell(w, h, "PING", link=WEBSITE_URL)
        return w

    def header(self):
        if self.page_no() == 1:
            return
        top = 9
        lw = self.logo(self.l_margin, top - 0.5, 6.5)
        self.set_font("body", "", 7.5)
        self.set_text_color(*MUTED)
        self.set_xy(self.l_margin + lw + 6, top)
        self.cell(self.cw - lw - 6, 5.5, _short(f"Comment Analyzer report  ·  {self.video_title}", 95), align="R")
        self.set_draw_color(*LINE)
        self.set_line_width(0.2)
        self.line(self.l_margin, top + 8, self.w - self.r_margin, top + 8)
        self.set_y(top + 13)

    def footer(self):
        y = self.h - 14
        self.set_draw_color(*LINE)
        self.set_line_width(0.2)
        self.line(self.l_margin, y, self.w - self.r_margin, y)
        self.set_xy(self.l_margin, y + 2.5)
        self.set_font("body", "", 7.5)
        self.set_text_color(*MUTED)
        lead = f"{BRAND}  ·  "
        self.cell(self.get_string_width(lead), 5, lead)
        self.set_text_color(*ACCENT)
        site = _display_url(WEBSITE_URL)
        self.cell(self.get_string_width(site), 5, site, link=WEBSITE_URL)
        self.set_text_color(*MUTED)
        self.set_xy(self.l_margin, y + 2.5)
        self.cell(self.cw, 5, f"Page {self.page_no()} of {{nb}}", align="R")

    # ---- building blocks ----
    @property
    def cw(self) -> float:
        return self.w - self.l_margin - self.r_margin

    def h2(self, text: str):
        if self.get_y() > self.h - 50:
            self.add_page()
        self.ln(4)
        y = self.get_y()
        design.behind_heading(self, 8)
        self.set_font("body", "B", 13)
        self.set_text_color(*INK)
        self.cell(0, 8, text, new_x="LMARGIN", new_y="NEXT", align="L")
        if not design.beside_heading(self, y, 8):
            self.set_draw_color(*CORAL)
            self.set_line_width(0.6)
            self.line(self.l_margin, self.get_y(), self.l_margin + 14, self.get_y())
            self.set_line_width(0.2)
        self.ln(3)

    def para(self, text: str, size: float = 10, color=INK, bold=False, h: float = 5.2):
        self.set_font("body", "B" if bold else "", size)
        self.set_text_color(*color)
        self.multi_cell(0, h, clean(text), new_x="LMARGIN", new_y="NEXT", align="L")

    def quote(self, text: str, likes: int | None = None, link: str = ""):
        if self.get_y() > self.h - 32:
            self.add_page()                                  # the line beside a quote can't cross a page
        t = shown(text)
        if not t:
            return
        x0, y0 = self.get_x(), self.get_y()
        self.set_x(x0 + 4)
        self.set_font("body", "", 8.8)
        self.set_text_color(*MUTED)
        tail = f"   · {likes:,} like{'' if likes == 1 else 's'}" if likes else ""
        width = self.w - self.r_margin - (x0 + 4)
        self.multi_cell(width, 4.6, f"“{t}”{tail}" if t != CANT_PRINT else t + tail, new_x="LMARGIN", new_y="NEXT", align="L")
        if link:
            self.set_x(x0 + 4)
            self.set_font("body", "", 7.6)
            self.set_text_color(*ACCENT)
            self.cell(self.get_string_width("Open on YouTube"), 4, "Open on YouTube", link=link, new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*LINE)
        self.set_line_width(0.8)
        self.line(x0 + 1, y0 + 0.5, x0 + 1, self.get_y() - 0.5)
        self.set_line_width(0.2)
        self.ln(1)


def _quotes(pdf: _PDF, ids: list[str], lookup: dict[str, Comment], n: int = 1):
    x = pdf.get_x()
    for cid in ids[:n]:
        c = lookup.get(cid)
        if c:
            pdf.set_x(x)
            pdf.quote(c.text, c.likes)


def _stat(pdf: _PDF, x: float, y: float, w: float, value: str, label: str):
    pdf.set_fill_color(*SOFT)
    pdf.rect(x, y, w, 19, style="F", round_corners=True, corner_radius=2)
    pdf.set_xy(x + 4, y + 3)
    pdf.set_font("body", "B", 15)
    pdf.set_text_color(*INK)
    pdf.cell(w - 8, 7, value)
    pdf.set_xy(x + 4, y + 11)
    pdf.set_font("body", "", 7.8)
    if (wide := pdf.get_string_width(label.upper())) > w - 6:
        pdf.set_font("body", "", 7.8 * (w - 6) / wide)          # a long label gets smaller letters, so it stays inside its tile
    pdf.set_text_color(*MUTED)
    pdf.cell(w - 8, 5, label.upper())


def _items_section(pdf: _PDF, title: str, items: list[Item], lookup: dict[str, Comment], empty: str):
    pdf.h2(title)
    if not items:
        pdf.para(empty, 9.5, MUTED)
        return
    for i, it in enumerate(items, 1):
        if pdf.get_y() > pdf.h - 35:
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_font("body", "B", 10)
        pdf.set_text_color(*ACCENT)
        pdf.cell(7, 5.2, f"{i}.")
        pdf.set_text_color(*INK)
        pdf.set_font("body", "", 10)
        mentions = f"  (~{it.mentions} mention{'s' if it.mentions != 1 else ''})"
        pdf.set_xy(pdf.l_margin + 7, y)
        pdf.multi_cell(pdf.cw - 7, 5.2, clean(it.text) + mentions, new_x="LMARGIN", new_y="NEXT", align="L")
        pdf.set_x(pdf.l_margin + 7)
        _quotes(pdf, it.example_ids, lookup, 1)
        pdf.ln(1)


def _advice(pdf: _PDF, text: str):
    """A counted suggestion has a title, how to do it, and its count in small print. An estimated one is a single paragraph."""
    title, *rest = text.split("\n")
    left = pdf.l_margin
    pdf.set_left_margin(left + 7)
    pdf.set_x(left + 7)
    pdf.para(title, 10, bold=bool(rest), h=5.4)
    for n, x in enumerate(rest, 1):
        last = n == len(rest)
        pdf.para(x, 8.2 if last else 9.8, MUTED if last else INK, h=4.4 if last else 5)
    pdf.set_left_margin(left)
    pdf.set_x(left)


def _cover(pdf: _PDF, video: dict, title: str):
    # ---- cover band: logo chip + website on top, then label, title, meta ----
    lm = pdf.l_margin
    pdf.set_fill_color(*COVER)
    pdf.rect(0, 0, pdf.w, 200, style="F")  # trimmed below once the content height is known
    chip_h = 14
    pdf.set_fill_color(255, 255, 255)
    logo_h = chip_h - 6
    chip_w = min(pdf.logo_width(logo_h), 70) + 8
    pdf.rect(lm, 12, chip_w, chip_h, style="F", round_corners=True, corner_radius=2)
    pdf.logo(lm + 4, 12 + 3, logo_h)
    site = _display_url(WEBSITE_URL)
    pdf.set_font("body", "", 8.5)
    pdf.set_text_color(*DEEP)
    pdf.set_xy(lm, 12)
    pdf.cell(pdf.cw, chip_h, site, align="R", link=WEBSITE_URL)
    pdf.set_xy(lm, 31)
    pdf.set_font("body", "B", 8.5)
    pdf.set_text_color(*DEEP)
    pdf.cell(0, 5, "COMMENT ANALYZER REPORT", new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.ln(1.5)
    pdf.set_font("body", "B", 18)
    pdf.set_text_color(255, 255, 255)
    pdf.multi_cell(0, 8.5, _short(title, 140), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.ln(1.5)
    pdf.set_font("body", "", 9)
    pdf.set_text_color(*DEEP)
    bits = [clean(video.get("channel", ""))]
    if video.get("views"):
        bits.append(f"{int(video['views']):,} views")
    if video.get("published_at"):
        bits.append("published " + str(video["published_at"])[:10])
    bits.append("report " + datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y"))
    pdf.multi_cell(0, 5, "  ·  ".join(b for b in bits if b), new_x="LMARGIN", new_y="NEXT", align="L")
    band_bottom = pdf.get_y() + 9
    pdf.set_fill_color(255, 255, 255)
    pdf.rect(0, band_bottom, pdf.w, 200 - band_bottom + 1, style="F")
    design.on_cover(pdf, band_bottom)
    pdf.set_y(band_bottom + 9)


def _contact(pdf: _PDF):
    # ---- contact box ----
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
    pdf.cell(pdf.cw - 50, 6, "Want help growing your channel?")
    pdf.set_xy(pdf.l_margin + 6, y0 + 11.5)
    pdf.set_font("body", "", 9.5)
    pdf.set_text_color(*MUTED)
    lead = "Join the Ping Network:  "
    pdf.cell(pdf.get_string_width(lead), 6, lead)
    pdf.set_text_color(*ACCENT)
    pdf.set_font("body", "B", 9.5)
    contact = _display_url(CONTACT_URL)
    pdf.cell(pdf.get_string_width(contact), 6, contact, link=CONTACT_URL)
    btn_w = 40
    bx = pdf.w - pdf.r_margin - btn_w - 5
    pdf.set_fill_color(*ACCENT)
    pdf.rect(bx, y0 + 7, btn_w, 10, style="F", round_corners=True, corner_radius=2)
    pdf.set_xy(bx, y0 + 7)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("body", "B", 9)
    pdf.cell(btn_w, 10, CTA_LABEL, align="C", link=CONTACT_URL)
    pdf.set_y(y0 + 24)


def render_pdf(video: dict, report: FeedbackReport, lookup: dict[str, Comment], usage: dict | None = None) -> bytes:
    title = clean(video.get("title", "")) or "YouTube video"
    if getattr(report, "counted", 0):
        from . import counted_pdf
        return counted_pdf.render(video, report, lookup)
    pdf = _PDF(title)
    pdf.set_title(f"Comment Analyzer report: {title}")
    pdf.set_author("Ping Network Creator Suite")
    pdf.add_page()

    _cover(pdf, video, title)

    # ---- key numbers ----
    s = report.sentiment
    tot = max(s.positive_pct + s.neutral_pct + s.negative_pct, 1)
    p = round(100 * s.positive_pct / tot)
    n = round(100 * s.neutral_pct / tot)
    g = max(0, 100 - p - n) if s.positive_pct + s.neutral_pct + s.negative_pct else 0
    gap = 4
    w = (pdf.cw - 3 * gap) / 4
    y = pdf.get_y()
    stats = [
        (f"{len(lookup):,}", "comments read"),
        (f"{p}%", "positive"),
        (str(len(report.questions)), "question topics"),
        (str(len(report.requests)), "request topics"),
    ]
    for i, (v, l) in enumerate(stats):
        _stat(pdf, pdf.l_margin + i * (w + gap), y, w, v, l)
    pdf.set_y(y + 25)
    pdf.para("Estimated report: one AI read all comments at once and estimated the shares. Nothing here was counted.", 9, NEG)
    pdf.ln(2)

    # ---- headline + summary ----
    y0 = pdf.get_y()
    pdf.set_font("body", "B", 11.5)
    lines = pdf.multi_cell(pdf.cw - 10, 6, clean(report.headline), dry_run=True, output="LINES", align="L")
    y1 = y0 + 8 + 6 * len(lines)
    pdf.set_fill_color(*ACCENT_SOFT)
    pdf.rect(pdf.l_margin, y0, pdf.cw, y1 - y0, style="F", round_corners=True, corner_radius=2)
    pdf.set_fill_color(*ACCENT)
    pdf.rect(pdf.l_margin, y0, 1.4, y1 - y0, style="F")
    pdf.set_xy(pdf.l_margin + 5, y0 + 4)
    pdf.set_font("body", "B", 11.5)
    pdf.set_text_color(*INK)
    pdf.multi_cell(pdf.cw - 10, 6, clean(report.headline), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.set_y(y1 + 4)
    for x in report.summary.split("\n"):
        pdf.para(x, 10)

    # ---- sentiment ----
    pdf.h2("Overall mood")
    pdf.para(s.mood, 10)
    pdf.ln(2)
    x, y, bw = pdf.l_margin, pdf.get_y(), pdf.cw
    for pct, col in ((p, POS), (n, NEU), (g, NEG)):
        if pct:
            pdf.set_fill_color(*col)
            pdf.rect(x, y, bw * pct / 100, 6, style="F")
            x += bw * pct / 100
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

    # ---- themes ----
    pdf.h2("What people are talking about")
    if not report.themes:
        pdf.para("No topic came up clearly.", 9.5, MUTED)
    for t in report.themes:
        if pdf.get_y() > pdf.h - 40:
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_font("body", "B", 10.5)
        pdf.set_text_color(*INK)
        side = 45
        pdf.cell(pdf.cw - side, 6, _short(t.name, 60))
        col = SENT_COLOR.get(t.sentiment, NEU)
        pdf.set_font("body", "", 8)
        pdf.set_text_color(*col)
        pdf.cell(side, 6, f"{t.sentiment}  ·  ~{t.share_pct}% of comments", align="R", new_x="LMARGIN", new_y="NEXT")
        share = min(max(t.share_pct, 0), 100) / 100
        pdf.set_fill_color(*LINE)
        pdf.rect(pdf.l_margin, pdf.get_y() + 0.5, pdf.cw, 1.8, style="F")
        pdf.set_fill_color(*ACCENT)
        pdf.rect(pdf.l_margin, pdf.get_y() + 0.5, pdf.cw * share, 1.8, style="F")
        pdf.ln(4)
        pdf.para(t.summary, 9.5)
        _quotes(pdf, t.example_ids, lookup, 1)
        pdf.ln(2)

    # ---- lists ----
    _items_section(pdf, "Questions viewers are asking", report.questions, lookup, "No recurring questions.")
    _items_section(pdf, "What viewers are requesting", report.requests, lookup, "No clear requests.")
    _items_section(pdf, "Complaints and criticism", report.complaints, lookup, "No notable complaints.")
    _items_section(pdf, "What viewers loved", report.praise, lookup, "No standout praise.")

    # ---- most-liked comments (real data, not AI) ----
    top = sorted((c for c in lookup.values() if not c.is_reply and not c.is_owner and re.search(r"\w", clean(c.text))), key=lambda c: c.likes, reverse=True)[:5]
    if top:
        pdf.h2("Most-liked comments")
        for c in top:
            if pdf.get_y() > pdf.h - 30:
                pdf.add_page()
            pdf.quote(c.text, c.likes)

    # ---- next steps ----
    pdf.h2("Next video ideas")
    for i, idea in enumerate(report.video_ideas, 1):
        if pdf.get_y() > pdf.h - 30:
            pdf.add_page()
        pdf.set_font("body", "B", 10)
        pdf.set_text_color(*ACCENT)
        y = pdf.get_y()
        pdf.cell(7, 5.4, f"{i}.")
        pdf.set_xy(pdf.l_margin + 7, y)
        _advice(pdf, idea)
        pdf.ln(0.5)

    pdf.h2("Action plan")
    for a in report.action_items:
        if pdf.get_y() > pdf.h - 25:
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_draw_color(*MUTED)
        pdf.set_line_width(0.3)
        pdf.rect(pdf.l_margin + 0.2, y + 1.1, 3.2, 3.2)
        pdf.set_line_width(0.2)
        pdf.set_xy(pdf.l_margin + 7, y)
        _advice(pdf, a)
        pdf.ln(1)

    _contact(pdf)

    # ---- method ----
    pdf.ln(6)
    total = video.get("comment_count") or 0
    of_all = f" of the video's {total:,}" if total > len(lookup) else ""
    note = (
        f"How this report was made: {len(lookup):,}{of_all} public comments were read with the YouTube Data API and "
        "analysed by Ping's AI. " + "Percentages and mention counts are AI estimates; "
        + "quotes and like counts are taken directly from YouTube."
    )
    pdf.para(note, 8, MUTED, h=4.2)

    return bytes(pdf.output())

