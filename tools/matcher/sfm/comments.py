"""YouTube comments (Data API commentThreads, 1 unit per 100 comments): what viewers actually say."""
from __future__ import annotations

import html
import re
from collections import Counter

import requests

from .analysis import terms
from .youtube import API

QUESTION_RE = re.compile(r"\?|\b(how|what|which|why|can|kya|kaise|kaun|kitna)\b", re.I)


def fetch(video_id: str, api_key: str, max_comments: int = 200) -> list[dict]:
    """Top-level comments, most relevant first. Returns [] if comments are off."""
    out, token = [], None
    while len(out) < max_comments:
        params = {"part": "snippet", "videoId": video_id, "maxResults": 100, "order": "relevance",
                  "textFormat": "plainText", "key": api_key}
        if token:
            params["pageToken"] = token
        r = requests.get(f"{API}/commentThreads", params=params, timeout=20)
        if r.status_code == 403 and "commentsDisabled" in r.text:
            return []
        if r.status_code != 200:
            raise RuntimeError(f"YouTube comments error {r.status_code}: {r.text[:200]}")
        j = r.json()
        for it in j.get("items", []):
            s = it["snippet"]["topLevelComment"]["snippet"]
            out.append({"text": html.unescape(s.get("textDisplay", "")), "likes": s.get("likeCount", 0)})
        token = j.get("nextPageToken")
        if not token:
            break
    return out[:max_comments]


def summarize(comments: list[dict], top: int = 20) -> dict:
    """Most-used viewer words/phrases and the most-liked questions."""
    c: Counter = Counter()
    for cm in comments:
        c.update(set(terms(cm["text"])))  # count each term once per comment
    questions = sorted(
        (cm for cm in comments if QUESTION_RE.search(cm["text"]) and 15 <= len(cm["text"]) <= 300),
        key=lambda cm: -cm["likes"],
    )[:10]
    return {
        "count": len(comments),
        "top_terms": [{"term": t, "comments_using": n} for t, n in c.most_common(top)],
        "top_questions": [q["text"] for q in questions],
        "text": " ".join(cm["text"] for cm in comments),
    }

