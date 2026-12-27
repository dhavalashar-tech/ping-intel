"""The Engine's own calls to AI: Claude labels and writes, Gemini reads it a second time. Counts tokens, so costs are measured."""
from __future__ import annotations

import logging
import os
import threading
import time

import requests

from tools.engine import meter
from tools.pitch import voice

log = logging.getLogger("ping_intel")
LABELLER = os.environ.get("ENGINE_LABEL_MODEL") or "claude-haiku-5-5"
WRITER = os.environ.get("ENGINE_WRITER_MODEL") or "claude-opus-5-5"          # the model Audience Notes already writes with
CHECKER = os.environ.get("ENGINE_CHECK_MODEL") or "claude-sonnet-5-5"        # reads second when Gemini isn't set up or is down
_lock = threading.Lock()


def _count(usage: dict | None, model: str, tin: int, tout: int) -> None:
    meter.add(model, tin, tout)
    if usage is not None:
        with _lock:
            u = usage.setdefault(model, {"calls": 0, "input": 0, "output": 0})
            u["calls"] += 1
            u["input"] += tin
            u["output"] += tout


def claude(prompt: str, model: str, usage: dict | None = None, room: int = 16000, effort: str = "low") -> dict:
    """One question, one JSON answer. Asks again when Claude is busy or the answer can't be read."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise RuntimeError("The Claude key is not set.")
    for attempt in range(3):
        try:
            r = requests.post(voice.API_URL, timeout=400, headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                              json={"model": model, "max_tokens": room, "output_config": {"effort": effort}, "messages": [{"role": "user", "content": prompt}]})
            if r.status_code != 200:
                raise RuntimeError(f"Claude API error {r.status_code}: {r.text[:300]}")
            d = r.json()
            u = d.get("usage") or {}
            _count(usage, model, u.get("input_tokens", 0), u.get("output_tokens", 0))
            if d.get("stop_reason") == "max_tokens":
                raise ValueError("Claude's answer was cut off")
            return voice.read_json("".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text"))
        except (ValueError, requests.RequestException):
            if attempt == 2:
                raise
        except RuntimeError as e:
            if attempt == 2 or not any(f"error {c}" in str(e) for c in (429, 500, 502, 503, 504, 529)):
                raise
            time.sleep(8 * (attempt + 1))
    raise RuntimeError("Claude didn't answer")


def gemini(prompt: str, usage: dict | None = None) -> dict:
    """The same Gemini key and backup models that Reupload Finder uses."""
    from reupload_finder import gemini as g
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise g.GeminiError("GEMINI_API_KEY is not set.")
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 32768, "temperature": 0}}
    last: Exception = g.GeminiError("Gemini didn't answer")
    for model in [g.MODEL, *[m for m in g.BACKUP_MODELS if m != g.MODEL][:2]]:
        try:
            one: dict = {}
            d = voice.read_json(g.post(body, key, model, one, timeout=240))
            _count(usage, model, one.get("input_tokens", 0), one.get("output_tokens", 0))
            return d
        except (ValueError, requests.RequestException) as e:
            last = e
        except g.GeminiError as e:
            last = e
            if not (e.busy or g._unknown_model(e)):
                break
    raise last


def second(prompt: str, usage: dict | None = None) -> tuple[dict, str]:
    """A reader who didn't write it. Gemini when its key is set, else another Claude model. Raises when neither answers."""
    if os.environ.get("GEMINI_API_KEY", "").strip():
        try:
            return gemini(prompt, usage), "Gemini"
        except Exception as e:
            log.warning("Gemini couldn't read it, Claude does: %s", type(e).__name__)
    return claude(prompt, CHECKER, usage), "Claude"
