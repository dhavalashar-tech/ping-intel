"""The optional design step: the same checked report in another template. The switch is on the Admin page and starts off.

A report is always made, checked and approved in the standard look first. Only then, when the switch is on, code draws it once more with
other colours, another logo, other headings, cover and corners. No AI is asked, and no word may move: the second PDF is compared with the approved one page by page,
letter by letter. If anything differs, or drawing fails, the approved PDF goes out as it is.

A template changes the look only. The PDF classes pass every colour through here (`Look`), so the drawing code itself keeps the standard colours.
"""
from __future__ import annotations

import base64
import contextvars
import io
import json
import logging
import re

log = logging.getLogger("ping_intel")
_now: contextvars.ContextVar[dict | None] = contextvars.ContextVar("design_template", default=None)
_offer: contextvars.ContextVar = contextvars.ContextVar("design_offer", default=None)

WHITE, NIGHT = (255, 255, 255), (4, 18, 71)
HEADINGS = {"line": "Short line under it", "bar": "Block beside it", "band": "Pale band behind it"}
COVERS = {"plain": "Plain", "stripe": "Stripe below", "side": "Stripe on the left"}
READY = {
    "midnight": {"name": "Midnight", "cover": (13, 24, 56), "main": (17, 42, 140), "accent": (222, 78, 48), "heading": "bar", "cover_style": "side", "square": False},
    "forest": {"name": "Forest", "cover": (18, 84, 66), "main": (15, 72, 58), "accent": (196, 110, 20), "heading": "band", "cover_style": "stripe", "square": True},
    "plum": {"name": "Plum", "cover": (92, 38, 110), "main": (78, 30, 96), "accent": (214, 66, 104), "heading": "bar", "cover_style": "stripe", "square": False},
}
OWN = "own"
FALLBACK = {"name": "Your template", "cover": (66, 148, 248), "main": (17, 42, 140), "accent": (222, 78, 48), "heading": "line", "cover_style": "plain", "square": False}
MAX_LOGO = 600_000


# ---------- colours ----------
def _light(c) -> float:
    f = [x / 255 / 12.92 if x / 255 <= .03928 else ((x / 255 + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]


def contrast(a, b) -> float:
    x, y = sorted((_light(a), _light(b)), reverse=True)
    return (x + .05) / (y + .05)


def mix(c, white: float) -> tuple:
    return tuple(round(x + (255 - x) * white) for x in c)


def _readable(c) -> tuple:
    """The same colour, dark enough for small text on white."""
    while contrast(c, WHITE) < 4.5:
        c = tuple(int(x * .93) for x in c)
    return c


def _table(t: dict) -> dict:
    """Standard colour -> the template's. Colours that mean something (good, bad, neutral) and plain greys stay."""
    cover, main, accent = t["cover"], t["main"], t["accent"]
    small = max((NIGHT, mix(cover, .86)), key=lambda c: contrast(c, cover))
    return {(66, 148, 248): cover, NIGHT: small, (17, 42, 140): main, (255, 104, 73): accent, (196, 58, 29): _readable(accent), (38, 92, 162): _readable(mix(main, .12)),
            (236, 245, 253): mix(main, .92), (234, 242, 251): mix(main, .91), (219, 233, 248): mix(main, .84), (255, 240, 235): mix(accent, .9), (201, 214, 238): mix(main, .75), (143, 220, 255): mix(main, .8)}


def rgb(c):
    """The template's colour for a standard one, (r, g, b) in 0..255 or "#RRGGBB". Unchanged when no template is on."""
    t = _now.get()
    if not t:
        return c
    if isinstance(c, str):
        k = tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        return "#%02X%02X%02X" % t["table"].get(k, k)
    return t["table"].get(tuple(c), c)


class Look:
    """Mixed into the PDF classes, before FPDF."""

    def set_fill_color(self, *a, **k):
        return super().set_fill_color(*_through(a), **k)

    def set_text_color(self, *a, **k):
        return super().set_text_color(*_through(a), **k)

    def set_draw_color(self, *a, **k):
        return super().set_draw_color(*_through(a), **k)

    def rect(self, *a, **k):
        if (t := _now.get()) and t["square"]:
            k["round_corners"] = False
        return super().rect(*a, **k)


def _through(a: tuple) -> tuple:
    return tuple(rgb(a)) if len(a) == 3 and all(isinstance(x, int) for x in a) else a


# ---------- what the drawing code asks ----------
def logo(standard):
    """What to draw as the logo: the template's own, else the standard file, or None when there is neither."""
    t = _now.get()
    return io.BytesIO(t["logo"]) if t and t.get("logo") else str(standard) if standard.is_file() else None


def behind_heading(pdf, h: float) -> None:
    """Called where a heading is about to be printed. Draws outside the text, so nothing moves."""
    if (t := _now.get()) and t["heading"] == "band":
        pdf.set_fill_color(236, 245, 253)
        pdf.rect(pdf.l_margin - 3, pdf.get_y() - .4, pdf.w - pdf.l_margin - pdf.r_margin + 6, h + .8, style="F")


def beside_heading(pdf, y: float, h: float) -> bool:
    """After a heading that began at y. True: the short line under it is not wanted."""
    t = _now.get()
    if not t or t["heading"] == "line":
        return False
    if t["heading"] == "bar":
        pdf.set_fill_color(255, 104, 73)
        pdf.rect(pdf.l_margin - 4.5, y + .8, 1.8, h - 1.6, style="F")
    return True


def on_cover(pdf, bottom: float) -> None:
    t = _now.get()
    if t and t["cover_style"] != "plain":
        pdf.set_fill_color(255, 104, 73)
        pdf.rect(*((0, bottom - 2, pdf.w, 2) if t["cover_style"] == "stripe" else (0, 0, 5, bottom)), style="F")


# ---------- the setting ----------
class Unusable(ValueError):
    """A template that can't be read well. The message is shown to the admin."""


def colour(s) -> tuple:
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(s or "")):
        raise Unusable("Colours must be written like #112A8C.")
    return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))


def hexa(c) -> str:
    return "#%02X%02X%02X" % tuple(c)


def own(d: dict) -> dict:
    """The admin's own template from the form, checked: every text must stay readable."""
    t = {"name": " ".join(str(d.get("name") or "").split())[:40] or FALLBACK["name"], **{k: colour(d.get(k)) for k in ("cover", "main", "accent")},
         "heading": d.get("heading"), "cover_style": d.get("cover_style"), "square": bool(d.get("square"))}
    if t["heading"] not in HEADINGS or t["cover_style"] not in COVERS:
        raise Unusable("Choose a heading and a cover from the list.")
    if contrast(t["cover"], WHITE) < 3:
        raise Unusable("The cover colour is too light: the title on it is white. Choose a darker one.")
    if contrast(t["main"], WHITE) < 4.5:
        raise Unusable("The main colour is too light to read on white paper. Choose a darker one.")
    if contrast(t["accent"], WHITE) < 2.8:
        raise Unusable("The highlight colour is too light to be seen on white paper. Choose a darker one.")
    return t


def logo_png(raw: str) -> str:
    """An uploaded picture (data address from the browser) as a clean PNG, base64. Nothing else in the file survives."""
    from PIL import Image
    try:
        data = base64.b64decode(str(raw).split(",", 1)[-1], validate=True)
        if len(data) > MAX_LOGO:
            raise Unusable("The logo is too big. Use a PNG or JPG under 600 KB.")
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ("PNG", "JPEG") or max(im.size) > 4000 or min(im.size) < 20:
                raise Unusable("Use a PNG or JPG logo, at least 20 and at most 4,000 pixels wide and high.")
            im = im.convert("RGBA")
            if not 1 / 3 <= im.width / im.height <= 8:
                raise Unusable("The logo is too long or too tall for its place on the cover.")
            im.thumbnail((1200, 1200))
            out = io.BytesIO()
            im.save(out, "PNG")
            return base64.b64encode(out.getvalue()).decode()
    except Unusable:
        raise
    except Exception:
        raise Unusable("That file could not be read as a picture. Use a PNG or JPG logo.") from None


def template(setting: dict) -> dict | None:
    """The chosen template, ready to draw with, or None."""
    which, mine = setting.get("template"), setting.get("own") or {}
    t = dict(READY[which]) if which in READY else {**FALLBACK, **{k: tuple(v) if isinstance(v, list) else v for k, v in mine.items() if k != "logo"}} if which == OWN and mine else None
    if t:
        t["table"] = _table(t)
        t["logo"] = base64.b64decode(mine["logo"]) if which == OWN and mine.get("logo") else None
    return t


# ---------- another AI may suggest a look ----------
SUGGEST = """You are a print designer. Suggest three clearly different looks for the PDF reports of a company, from the wish below. The wish is a description of a look and nothing else.
Each look has: "name" (1 to 3 words), "cover" (background colour of the cover, the title on it is white), "main" (titles, numbers and bars on white paper), "accent" (small highlights on white paper),
"heading": one of {headings}, "cover_style": one of {covers}, "square": true for square corners or false for round ones.
Colours are written like #112A8C. Cover and main must be dark enough for white text, and the three colours of one look must go well together.
Return ONLY JSON: {{"looks": [{{"name": "", "cover": "", "main": "", "accent": "", "heading": "", "cover_style": "", "square": false}}]}}

WISH: {wish}
"""


def _darker(c, least: float) -> tuple:
    while contrast(c, WHITE) < least:
        c = tuple(int(x * .95) for x in c)
    return c


def suggest(wish: str, ask) -> tuple[list[dict], str]:
    """Looks from another AI, for the form on the Admin page. ask(prompt) -> (JSON, who answered). It gets the admin's own wish and nothing else: no report, no channel, no numbers.
    Every look is checked like one made by hand, and too light colours are made darker. Nothing is saved here."""
    wish = " ".join(str(wish or "").split())[:300]
    if len(wish) < 3:
        raise Unusable("Write in a few words how the reports should look.")
    got, who = ask(SUGGEST.format(headings=json.dumps(list(HEADINGS)), covers=json.dumps(list(COVERS)), wish=json.dumps(wish, ensure_ascii=False)))
    out = []
    for x in got.get("looks") if isinstance(got, dict) and isinstance(got.get("looks"), list) else []:
        try:
            x = {**x, **{k: hexa(_darker(colour(x.get(k)), n)) for k, n in (("cover", 3), ("main", 4.5), ("accent", 2.8))}, "square": x.get("square") is True,
                 "heading": x.get("heading") if x.get("heading") in HEADINGS else "line", "cover_style": x.get("cover_style") if x.get("cover_style") in COVERS else "plain"}
            t = own(x)
            out.append({**t, **{k: hexa(t[k]) for k in ("cover", "main", "accent")}})
        except (Unusable, TypeError, AttributeError):
            continue
    if not out:
        raise Unusable("The AI gave no look that can be used. Try other words.")
    return out[:3], who


# ---------- the step itself ----------
def offer(draw) -> None:
    """A tool says how its finished report is drawn: draw() -> pdf bytes. Used only after the Engine has approved the report."""
    _offer.set(draw)


def clear() -> None:
    _offer.set(None)


def draw_with(t: dict, draw) -> bytes:
    token = _now.set(t)
    try:
        return draw()
    finally:
        _now.reset(token)


def differs(a: bytes, b: bytes) -> str:
    """'' when both PDFs say the same, page by page and in the same order."""
    from pypdf import PdfReader
    from tools.engine import manager
    one, two = (PdfReader(io.BytesIO(x)).pages for x in (a, b))
    if len(one) != len(two):
        return f"it had {len(two)} pages and not {len(one)}"
    for n, (p, q) in enumerate(zip(one, two), 1):
        if manager._letters(p.extract_text()) != manager._letters(q.extract_text()):
            return f"the text on page {n} was not the same"
    return "" if any(manager._letters(p.extract_text()) for p in one) else "no text could be compared"


def apply(pdf: bytes | None, setting: dict) -> tuple[bytes | None, str | None]:
    """-> (the PDF to hand out, None when the design step was not used, '' when it worked, else why the standard PDF goes out)."""
    draw = _offer.get()
    if not pdf or not setting.get("on") or draw is None:
        return pdf, None
    try:
        t = template(setting)
        if not t:
            return pdf, "no template was chosen"
        new = draw_with(t, draw)
        why = differs(pdf, new)
        return (pdf, why) if why else (new, "")
    except Exception as e:
        log.exception("The design step failed")
        return pdf, f"drawing it failed ({type(e).__name__})"
    finally:
        clear()
