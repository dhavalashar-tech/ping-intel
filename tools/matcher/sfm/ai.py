"""Recommendation Engine: turns the gap analysis into concrete edits using Claude."""
from __future__ import annotations

import json
import re

DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"  # change in the sidebar if Google has a newer one

SYSTEM = """You are a YouTube packaging strategist at Ping Network, a YouTube MCN.
Goal: help OUR video become a relevant suggested-video candidate next to a TARGET video, by matching topic,
audience intent and packaging quality — never by imitation or deception.

Hard rules:
- Never put the name of another creator, channel or brand that the video isn't actually about into our title,
  description, tags or thumbnail text. That breaks YouTube's misleading-metadata policy.
- Everything you suggest must be true to what our video actually contains (use the transcript).
- Be specific to these two videos. No generic YouTube advice.
- Keep titles under 70 characters.
- Health or medical channels: no cure claims, guarantees, before/after promises or fear-based hooks; keep it
  educational and accurate (Indian NMC rules restrict how doctors may advertise).

Reply with ONLY one valid JSON object (no markdown, no comments, no trailing commas) with these keys:
- "diagnosis": string, 2-3 sentences on why YouTube may not see our video as a close match to the target today
- "titles": list of exactly 3 objects, each {"title": string, "why": string}
- "description_first_lines": string, the first 2-3 lines of a rewritten description (what shows above "more")
- "chapters": list of strings like "0:00 Intro", only if timings can be inferred from the transcript, else []
- "tags": list of 8-15 topic tags
- "thumbnail": list of 2-4 concrete thumbnail directions
- "spoken_keywords_next_time": list of phrases to say early in future videos
- "end_screen_and_playlist": string
- "priority": list of 3-5 changes, highest impact first"""


def _clip(s: str, n: int) -> str:
    s = s or ""
    return s if len(s) <= n else s[:n] + " …[cut]"


def build_prompt(ours: dict, target: dict, ours_tx: str, target_tx: str,
                 gaps: list[dict], profile: dict, compare_rows: list[dict], niche: str = "",
                 ours_comments: dict | None = None, target_comments: dict | None = None,
                 trend_note: str = "") -> str:
    def vblock(label, v, tx):
        return (
            f"## {label}\nTitle: {v.get('title')}\nChannel: {v.get('channel')}\n"
            f"Duration: {round(v.get('duration_s', 0) / 60, 1)} min | Views: {v.get('views')} | Age: {v.get('age_days')} days\n"
            f"Tags: {', '.join(v.get('tags', [])[:30])}\n"
            f"Description:\n{_clip(v.get('description', ''), 1500)}\n"
            f"Transcript (start):\n{_clip(tx, 3500) or '(no captions available)'}\n"
        )

    gap_lines = "\n".join(
        f"- {g['term']} (in target: {g['in_target'] or 'no'}, neighbours using: {g['neighbours_using_%']}%)" for g in gaps
    ) or "(none found)"
    cmp_lines = "\n".join(f"- {r['Check']}: ours {r['Ours']} vs target {r['Target']}" for r in compare_rows)
    prof = json.dumps(profile, ensure_ascii=False, default=str) if profile else "(feed not observed)"
    return (
        (f"Our channel's niche: {niche}\n\n" if niche else "")
        + vblock("OUR VIDEO", ours, ours_tx)
        + "\n" + vblock("TARGET VIDEO", target, target_tx)
        + f"\n## Packaging comparison\n{cmp_lines}\n"
        + f"\n## Terms the target and its suggested-feed neighbours use that we don't\n{gap_lines}\n"
        + f"\n## Profile of videos YouTube currently suggests next to the target\n{prof}\n"
        + _comments_block("Viewer comments on OUR video", ours_comments)
        + _comments_block("Viewer comments on the TARGET video", target_comments)
        + (f"\n## Google Trends (YouTube search interest)\n{trend_note}\n" if trend_note else "")
    )


def _comments_block(label: str, c: dict | None) -> str:
    if not c or not c.get("count"):
        return ""
    words = ", ".join(f"{t['term']} ({t['comments_using']})" for t in c["top_terms"][:15])
    qs = "\n".join(f"- {_clip(q, 200)}" for q in c["top_questions"][:6])
    return f"\n## {label} ({c['count']} comments)\nMost-used words: {words}\nTop questions:\n{qs}\n"


def _parse_json(text: str) -> dict:
    """Read the model's JSON, repairing common slips (code fences, // comments, trailing commas)."""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("Model reply had no JSON object.")
    raw = m.group(0)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    fixed = re.sub(r'(?m)(?<!:)//[^\n"]*$', "", raw)        # // comments at line ends
    fixed = re.sub(r",\s*([}\]])", r"\1", fixed)          # trailing commas
    return json.loads(fixed)


def recommend(prompt: str, api_key: str, model: str = DEFAULT_MODEL) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model=model,
        max_tokens=2500,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    return _parse_json(text)


_STR_LIST = {"type": "ARRAY", "items": {"type": "STRING"}}
GEMINI_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "diagnosis": {"type": "STRING"},
        "titles": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "title": {"type": "STRING"}, "why": {"type": "STRING"}}, "required": ["title", "why"]}},
        "description_first_lines": {"type": "STRING"},
        "chapters": _STR_LIST,
        "tags": _STR_LIST,
        "thumbnail": _STR_LIST,
        "spoken_keywords_next_time": _STR_LIST,
        "end_screen_and_playlist": {"type": "STRING"},
        "priority": _STR_LIST,
    },
    "required": ["diagnosis", "titles", "description_first_lines", "tags", "thumbnail", "priority"],
}


def recommend_gemini(prompt: str, api_key: str, model: str = DEFAULT_GEMINI_MODEL) -> dict:
    """Same task, answered by Google's Gemini (REST API, key from aistudio.google.com).

    Asks Gemini for strict JSON via a response schema; retries once if the reply still can't be read.
    """
    import time

    import requests

    def post_with_backoff(body: dict):
        """Google returns 503/429 when a model is overloaded: wait 3s, 8s, 20s and retry before giving up."""
        r = None
        for wait in (3, 8, 20, None):
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": api_key}, json=body, timeout=120,
            )
            if r.status_code not in (429, 500, 503) or wait is None:
                return r
            time.sleep(wait)
        return r

    def call(with_schema: bool) -> str:
        cfg = {"responseMimeType": "application/json", "maxOutputTokens": 8192}
        if with_schema:
            cfg["responseSchema"] = GEMINI_SCHEMA
        r = post_with_backoff({
            "systemInstruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": cfg,
        })
        if r.status_code in (429, 503):
            raise RuntimeError(f"Gemini model '{model}' is overloaded right now (error {r.status_code}). "
                               "Wait a few minutes and run again, or try another model name in the sidebar.")
        if r.status_code == 400 and with_schema and "schema" in r.text.lower():
            return call(False)  # model doesn't accept a schema: fall back to plain JSON mode
        if r.status_code != 200:
            raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
        cand = (r.json().get("candidates") or [{}])[0]
        parts = cand.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text.strip():
            raise RuntimeError(f"Gemini returned no text (finish reason: {cand.get('finishReason', 'unknown')}).")
        return text

    last_err: Exception | None = None
    for _ in range(2):
        try:
            return _parse_json(call(True))
        except (ValueError, json.JSONDecodeError) as e:
            last_err = e
    raise RuntimeError(f"Gemini's answer couldn't be read after a retry ({last_err}). Try Run analysis again.")


def guardrail_check(rec: dict, banned_names: list[str]) -> list[str]:
    """Flag any suggestion that mentions another creator/channel name."""
    flat = json.dumps(rec, ensure_ascii=False).lower()
    hits = []
    for name in {n.strip() for n in banned_names if n and len(n.strip()) >= 4}:
        if name.lower() in flat:
            hits.append(name)
    return sorted(hits)

