"""Sample reports with made-up numbers, for looking at a design template. No AI, no YouTube, no real channel."""
from __future__ import annotations

import copy
import json
from functools import lru_cache

from yt_feedback import channel_pdf, youtube
from yt_feedback.channel_analyze import ChannelProfile

from tools.engine import design

from .. import settings as S
from . import channels

KINDS = ("audience", "diagnosis", "pitch")


@lru_cache(maxsize=1)
def _numbers() -> dict:
    """Made up at random once, so that every drawing has the same ones."""
    from web import make_samples as made
    return made.channel_data()


def _draw(kind: str) -> bytes:
    if kind == "audience":
        box = S.REPO / "tools" / "audience" / "sample"
        raw = json.loads((box / "channel.json").read_text(encoding="utf-8"))
        profile = ChannelProfile.model_validate(json.loads((box / "channel_profile.json").read_text(encoding="utf-8")))
        return channel_pdf.render_channel_pdf(raw["channel"], raw["videos"], profile, {f"c{n}": youtube.Comment(**c) for n, c in enumerate(raw["comments"], 1)}, raw["analytics"])
    from web import make_samples as made
    return channels.build(copy.deepcopy(_numbers()), made.START, made.END, kind, {}, {"brand": "Sample brand"} if kind == "pitch" else {})


def pdf(kind: str, setting: dict) -> bytes:
    t = design.template(setting)
    return design.draw_with(t, lambda: _draw(kind)) if t else _draw(kind)


def problem(kind: str, setting: dict) -> str:
    """'' when the sample says the same in the template as in the standard look."""
    try:
        return design.differs(_draw(kind), pdf(kind, setting))
    except Exception as e:
        return f"drawing it failed ({type(e).__name__})"
