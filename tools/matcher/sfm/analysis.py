"""Gap Analyser: compares our video with the target and its suggested-feed neighbours."""
from __future__ import annotations

import re
import statistics
from collections import Counter

STOP = set("""
a about above after again against all am an and any are as at be because been before being below between both but by
can could did do does doing down during each few for from further had has have having he her here hers herself him
himself his how i if in into is it its itself just me more most my myself no nor not now of off on once only or other
our ours ourselves out over own same she should so some such than that the their theirs them themselves then there
these they this those through to too under until up very was we were what when where which while who whom why will
with you your yours yourself yourselves also get got make made like one two us let lets im dont will can just really
video videos channel subscribe watch comment comments share link links follow instagram facebook twitter website
http https www com youtube youtu shorts amp
hai ka ki ke ko se me mein aur ye yeh wo woh hi bhi toh to na nahi kya kaise jo
""".split())

CHAPTER_RE = re.compile(r"(?m)^\s*\(?\d{1,2}:\d{2}(?::\d{2})?\)?\s*[-–—:]?\s*\S")
HASHTAG_RE = re.compile(r"#\w+")


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Zऀ-ॿ]+", (text or "").lower())
    return [w for w in words if len(w) > 2 and w not in STOP]


def terms(text: str) -> Counter:
    """Unigrams + bigrams."""
    t = tokens(text)
    c = Counter(t)
    c.update(f"{a} {b}" for a, b in zip(t, t[1:]))
    return c


def video_text(v: dict, transcript: str = "") -> str:
    return " ".join([v.get("title", ""), " ".join(v.get("tags", [])), v.get("description", ""), transcript])


def has_chapters(description: str) -> bool:
    return len(CHAPTER_RE.findall(description or "")) >= 3


def basic_compare(ours: dict, target: dict) -> list[dict]:
    """Side-by-side packaging facts."""
    def row(name, f):
        return {"Check": name, "Ours": f(ours), "Target": f(target)}

    return [
        row("Title length (chars)", lambda v: len(v.get("title", ""))),
        row("Duration (min)", lambda v: round(v.get("duration_s", 0) / 60, 1)),
        row("Description length (chars)", lambda v: len(v.get("description", ""))),
        row("Chapters in description", lambda v: "yes" if has_chapters(v.get("description", "")) else "no"),
        row("Tags", lambda v: len(v.get("tags", []))),
        row("Hashtags", lambda v: len(HASHTAG_RE.findall(v.get("description", "")))),
        row("Age (days)", lambda v: v.get("age_days")),
        row("Views", lambda v: v.get("views")),
        row("Like rate (%)", lambda v: round(100 * v["likes"] / v["views"], 2) if v.get("views") else None),
        row("Audio language", lambda v: v.get("language") or "not set"),
    ]


def keyword_gaps(ours_text: str, target_text: str, neighbour_texts: list[str], top: int = 25) -> list[dict]:
    """Terms the target and its neighbourhood use that our video doesn't.

    Score = (in target ? 2 : 0) + share of neighbours using the term * 5 + log-ish target frequency.
    """
    ours = terms(ours_text)
    tgt = terms(target_text)
    neigh_docs = [set(terms(t)) for t in neighbour_texts if t]
    n = len(neigh_docs) or 1
    df: Counter = Counter()
    for d in neigh_docs:
        df.update(d)
    candidates = set(tgt) | {t for t, c in df.items() if c / n >= 0.2}
    rows = []
    for term in candidates:
        if term in ours:
            continue
        share = df[term] / n
        in_target = term in tgt
        if not in_target and share < 0.2:
            continue
        score = (2 if in_target else 0) + share * 5 + min(tgt[term], 5) * 0.3
        rows.append({
            "term": term,
            "in_target": "yes" if in_target else "",
            "neighbours_using_%": round(100 * share),
            "score": round(score, 2),
        })
    rows.sort(key=lambda r: -r["score"])
    return rows[:top]


def shared_terms(ours_text: str, target_text: str, top: int = 15) -> list[str]:
    o, t = terms(ours_text), terms(target_text)
    common = [(k, t[k]) for k in t if k in o]
    common.sort(key=lambda kv: -kv[1])
    return [k for k, _ in common[:top]]


def neighbourhood_profile(neighbours: list[dict]) -> dict:
    """Summary of what YouTube puts next to the target (from Data API metadata)."""
    if not neighbours:
        return {}
    durs = [v["duration_s"] / 60 for v in neighbours if v.get("duration_s")]
    ages = [v["age_days"] for v in neighbours if v.get("age_days") is not None]
    title_lens = [len(v.get("title", "")) for v in neighbours]
    chans = Counter(v.get("channel", "") for v in neighbours)
    title_terms: Counter = Counter()
    for v in neighbours:
        title_terms.update(set(tokens(v.get("title", ""))))
    return {
        "videos": len(neighbours),
        "median_duration_min": round(statistics.median(durs), 1) if durs else None,
        "median_age_days": int(statistics.median(ages)) if ages else None,
        "median_title_len": int(statistics.median(title_lens)) if title_lens else None,
        "share_with_chapters_%": round(100 * sum(has_chapters(v.get("description", "")) for v in neighbours) / len(neighbours)),
        "top_channels": chans.most_common(8),
        "common_title_words": title_terms.most_common(15),
    }


def find_our_presence(observed: list[dict], our_video_id: str, our_channel: str) -> dict:
    """Is our video, or any video from our channel, already in the target's feed?"""
    exact = [v for v in observed if v["video_id"] == our_video_id]
    same_channel = [
        v for v in observed
        if our_channel and v.get("channel", "").strip().lower() == our_channel.strip().lower()
    ]
    return {"exact": exact, "same_channel": same_channel}

