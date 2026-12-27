"""What one run really spent on AI. Every call reports its tokens here; the run's own meter adds them up, also from helper threads."""
from __future__ import annotations

import contextvars
import threading

_now: contextvars.ContextVar[dict | None] = contextvars.ContextVar("ai_meter", default=None)
_lock = threading.Lock()


def start() -> dict:
    m: dict = {}
    _now.set(m)
    return m


def current() -> dict | None:
    return _now.get()


def join(m: dict | None) -> None:
    """A helper thread counts for the run that started it."""
    _now.set(m)


def add(model: str, tin: int, tout: int) -> None:
    m = _now.get()
    if m is not None:
        with _lock:
            u = m.setdefault(model, {"calls": 0, "input": 0, "output": 0})
            u["calls"] += 1
            u["input"] += int(tin or 0)
            u["output"] += int(tout or 0)


def total(m: dict) -> dict:
    """{calls, input, output, usd, unpriced}. usd covers Claude at list price; unpriced is the tokens of any other AI."""
    from yt_feedback import costs
    out = {"calls": 0, "input": 0, "output": 0, "usd": 0.0, "unpriced": 0}
    for model, u in m.items():
        for k in ("calls", "input", "output"):
            out[k] += u[k]
        if model.startswith("claude"):
            out["usd"] += costs.ai_cost_usd({"model": model, "input_tokens": u["input"], "output_tokens": u["output"]})
        else:
            out["unpriced"] += u["input"] + u["output"]
    out["usd"] = round(out["usd"], 4)
    return out
