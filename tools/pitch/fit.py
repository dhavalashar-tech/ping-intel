"""Does this channel suit this brand? Scored by code from YouTube's own data, with no AI, so a check costs next to nothing.

Five parts add up to 100: audience 35, content 25, demand in the comments 20, recent performance 15, earlier sponsors 5.
A part without data is shown as "not available" and the rest is rescaled; no number is ever filled in. Some findings mean
no whatever the score is. The weights and limits below are starting points: change them here once real results are in.
"""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd

STRONG, POSSIBLE, NO, UNKNOWN = "Strong fit", "Possible fit", "Not recommended", "Not enough data"
PASS = (STRONG, POSSIBLE)                    # only these may become a pitch
AT_STRONG, AT_POSSIBLE = 70, 50
WEIGHTS = {"audience": 35, "content": 25, "demand": 20, "performance": 15, "sponsors": 5}
NAMES = {"audience": "Audience match", "content": "Content match", "demand": "Audience demand", "performance": "Recent performance", "sponsors": "Sponsor record"}
MIN_AUDIENCE = 12                            # out of 35
MIN_PLACE = .5                               # at least half the views must come from where the brand sells
MAX_MINORS = .1                              # 18+ products: no more than this share of viewers under 18
FULL_AGE, FULL_ONE_GENDER, FULL_PLACE = .6, .4, .7          # shares that earn full marks
FULL_CONTENT, FULL_DEMAND = .4, .08
MIN_VIEWS, MIN_COMMENTS, MIN_UPLOADS = 1000, 30, 5

AGES = ("13-17", "18-24", "25-34", "35-44", "45-54", "55-64", "65-")
PLACES = {"AE": "the UAE", "IN": "India", "US": "the United States", "GB": "the United Kingdom", "CA": "Canada", "VN": "Vietnam", "SA": "Saudi Arabia",
          "QA": "Qatar", "KW": "Kuwait", "OM": "Oman", "BH": "Bahrain"}
RESTRICTED = {"alcohol": "alcohol", "tobacco": "tobacco or vaping", "gambling": "betting or gambling", "adult": "another product for adults only"}

# For a "no": what else the channel's own videos would suit. English words and the common Hindi ones.
CATEGORIES = {
    "Food and spices": "recipe, cooking, masala, food, dish, snack, breakfast, curry, biryani, street food, रेसिपी, खाना",
    "Kitchen appliances and cookware": "kitchen, cookware, mixer, air fryer, pressure cooker, oven, tawa, kadhai",
    "Beauty and skincare": "makeup, skincare, skin care, beauty, lipstick, hair care, serum, मेकअप",
    "Fashion and jewellery": "fashion, outfit, saree, dress, jewellery, jewelry, lehenga, kurti, styling, साड़ी",
    "Fitness and sports": "workout, fitness, gym, yoga, exercise, mma, cricket, football, योग",
    "Banking and investing": "finance, investing, stock market, mutual fund, tax, trading, loan, insurance, economy",
    "Education and online courses": "exam, study, online course, tutorial, lesson, interview tips, पढ़ाई",
    "Phones and gadgets": "smartphone, phone, unboxing, laptop, gadget, tech review, camera, earbuds",
    "Gaming": "gameplay, gaming, game, minecraft, free fire, bgmi, esports",
    "Travel and hotels": "travel, trip, hotel, itinerary, flight, road trip, beach",
    "Parenting and baby care": "baby, parenting, pregnancy, toddler, newborn, mom life",
    "Children's toys and learning": "kids, children, nursery rhyme, cartoon, toy, bedtime story, बच्चे",
    "Home decor and furniture": "home decor, interior, furniture, diy, organisation, organization, room makeover",
    "Cars and bikes": "car, bike, motorcycle, scooter, test drive, mileage",
    "Music and audio": "song, music, remix, live concert, playlist, dj, गाना",
    "Devotional and festive": "bhajan, aarti, mantra, puja, devotional, prayer, rosary, festival, भजन, आरती",
}


# ---------- words ----------
_W = r"[\w\u0900-\u0dff]"                    # Indian vowel signs belong to the word


def split(text: str, most: int = 25) -> list[str]:
    out = []
    for x in re.split(r"[,\n;]+", text or ""):
        x = " ".join(x.split()).strip(" #").casefold()
        if len(x) >= 2 and x not in out:
            out.append(x)
    return out[:most]


def pattern(words: list[str]):
    """Whole words only: 'tea' is not in 'team'. One plural s or es is allowed for either side."""
    def one(w):
        stem = w[:-1] if re.fullmatch(r"[a-z ]{4,}[^s]s", w) else w
        return re.sub(r"(\\ )+", r"\\s+", re.escape(stem)) + ("(?:s|es)?" if re.search(r"[a-z]$", stem) else "")
    return re.compile(rf"(?<!{_W})(?:{'|'.join(one(w) for w in sorted(words, key=len, reverse=True))})(?!{_W})", re.I)


def pct(x: float) -> str:
    v = 100 * x
    return "under 1%" if 0 < v < 1 else f"{v:.0f}%"


def _median(s) -> float:
    s = pd.to_numeric(s, errors="coerce").dropna()
    return float(s.median()) if len(s) else 0.0


def _own(df) -> pd.Series:
    """Views without ads where YouTube told us, and nothing where it didn't."""
    return pd.to_numeric(df["own_views"], errors="coerce") if df is not None and "own_views" in df else pd.Series(dtype=float)


def _day(d) -> str:
    d = dt.date.fromisoformat(str(d)[:10])
    return f"{d.day} {d:%b %Y}"


def _and(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


# ---------- the five parts ----------
def _part(key, points=None, finding="", source="", **numbers) -> dict:
    known = points is not None
    return {"key": key, "name": NAMES[key], "max": WEIGHTS[key], "known": known, "points": round(max(0.0, min(points, WEIGHTS[key])), 1) if known else None,
            "finding": finding, "source": source if known else "", "numbers": {k: round(float(v), 4) for k, v in numbers.items()}}


def who(brief: dict) -> str:
    """The brand's customer in words: 'women aged 25 to 44'."""
    ages, g = brief["ages"], {"female": "women", "male": "men"}.get(brief["gender"], "viewers")
    if len(ages) == len(AGES):
        return g
    first, last = ages[0].split("-")[0], ages[-1].split("-")[1]
    return f"{g} aged {first} to {last}" if last else f"{g} aged {first} and over"


def audience(d: dict, brief: dict) -> tuple[dict, float | None]:
    """-> (the part, share of views from where the brand sells). Age and place are multiplied: the right age in the wrong country buys nothing."""
    share, place, said = 1.0, None, []
    narrow = len(brief["ages"]) < len(AGES) or brief["gender"] != "any"
    demo, geo, views = d.get("demo"), d.get("geo"), float(d["views"])
    numbers = {}
    if narrow:
        if demo is None or demo.empty or not demo["viewerPercentage"].sum():
            return _part("audience", finding="YouTube hasn't shared enough about the age and gender of these viewers."), None
        ok = demo["ageGroup"].astype(str).str.removeprefix("age").isin(brief["ages"])
        if brief["gender"] != "any":
            ok &= demo["gender"].astype(str).str.lower() == brief["gender"]
        s = float(demo[ok]["viewerPercentage"].sum() / demo["viewerPercentage"].sum())
        share *= min(1.0, s / (FULL_AGE if brief["gender"] == "any" else FULL_ONE_GENDER))
        where = f" in {PLACES.get(d['demo_place'], d['demo_place'])}" if d.get("demo_place") else ""
        said.append(f"{pct(s)} of viewers{where} are {who(brief).removeprefix('viewers ')}")
        numbers["viewers_the_brand_wants"] = s
    if brief["countries"]:
        if geo is None or geo.empty or not views:
            return _part("audience", finding="YouTube hasn't shared which countries these views came from."), None
        place = min(1.0, float(geo[geo["country"].isin(brief["countries"])]["views"].sum()) / views)
        share *= min(1.0, place / FULL_PLACE)
        said.append(f"{pct(place)} of views come from {_and(PLACES.get(c, c) for c in brief['countries'])}")
        numbers["views_where_the_brand_sells"] = place
    return _part("audience", WEIGHTS["audience"] * share, _and(said) + ".", d["source"], **numbers), place


def _matched(videos: pd.DataFrame, words) -> pd.Series:
    return videos["text"].astype(str).str.contains(words, regex=True)


def content(d: dict, words) -> tuple[dict, pd.DataFrame]:
    v = d.get("videos")
    if v is None or v.empty or not _own(v).sum() > 0:
        return _part("content", finding="YouTube didn't say which views of the videos came without ads."), pd.DataFrame()
    v = v[_own(v).notna()]
    hit = _matched(v, words)
    s = float(_own(v)[hit].sum() / _own(v).sum())
    n = int(hit.sum())
    return _part("content", WEIGHTS["content"] * min(1.0, s / FULL_CONTENT),
                 f"{pct(s)} of the views without ads on the {len(v)} most viewed videos measured came from {n} {'video' if n == 1 else 'videos'} about the brand's topics." if n else
                 f"None of the {len(v)} most viewed videos measured is about the brand's topics.",
                 d["source"], views_on_topic=s, videos_on_topic=n, videos_measured=len(v)), v[hit]


def _comments(d: dict) -> list[dict]:
    """Real, different comments. A text pasted many times counts once, and a link is usually spam."""
    seen, out = set(), []
    for c in d.get("comments") or []:
        t = " ".join(str(c["text"]).split())
        k = re.sub(r"\W+", "", t).casefold() or t
        if k and k not in seen and not re.search(r"https?://|www\.", t, re.I):
            seen.add(k)
            out.append({**c, "text": t})
    return out


def demand(d: dict, words) -> tuple[dict, list[dict]]:
    cs = _comments(d)
    if len(cs) < MIN_COMMENTS:
        return _part("demand", finding=f"Only {len(cs)} comments could be read. That is too few to judge." if cs else "No comments could be read."), []
    hit = [c for c in cs if words.search(c["text"])]
    asks = sum("?" in c["text"] for c in hit)
    s = len(hit) / len(cs)
    return _part("demand", WEIGHTS["demand"] * min(1.0, s / FULL_DEMAND),
                 (f"{len(hit)} of {len(cs)} comments mention the brand's topics" + (f", and {asks} of them ask a question." if asks else ".")) if hit else
                 f"None of the {len(cs)} comments read mentions the brand's topics.",
                 "Public YouTube comments on the top and latest videos, the most relevant first", comments_on_topic=len(hit), comments_read=len(cs), comments_asking=asks), hit


def _main_format(r: pd.DataFrame) -> pd.DataFrame:
    """Shorts and long videos can't be compared with each other: use the kind this channel uploads most."""
    return r[r["format"] == r["format"].mode().iloc[0]] if not r.empty else r


def performance(d: dict) -> dict:
    r = d.get("recent")
    none = _part("performance", finding="There are too few uploads to compare the latest ones with.")
    if r is None or r.empty or "own_views" not in r:
        return none
    r = _main_format(r[~r["processing"].astype(bool) & _own(r).notna()]).sort_values("published", ascending=False)
    new, old = r.head(10), r.iloc[10:]
    if len(old) < MIN_UPLOADS:
        return none
    a, b = _median(_own(new)), _median(_own(old))
    if not b:
        return none
    held = pd.to_numeric(r["own_pct_viewed"] if "own_pct_viewed" in r else pd.Series(float("nan"), index=r.index), errors="coerce").fillna(r["averageViewPercentage"])
    ha, hb = _median(held[new.index]), _median(held[old.index])
    points = WEIGHTS["performance"] * (.6 * min(1.0, a / b) + .4 * min(1.0, ha / hb if hb else 0))
    kind = {"Short": "Shorts", "Long-form": "long videos", "Live": "live streams"}.get(str(new["format"].iloc[0]), "videos")
    return _part("performance", points, f"The latest {len(new)} {kind} have a middle value of {a:,.0f} views without ads, against {b:,.0f} for the {len(old)} before them. "
                 f"Viewers watched {ha:.0f}% of each, against {hb:.0f}%.", f"YouTube Analytics, uploads since {_day(old['published'].min())}",
                 latest_views=a, earlier_views=b, latest_pct_viewed=ha, earlier_pct_viewed=hb)


def sponsors(d: dict) -> dict:
    r = d.get("recent")
    none = _part("sponsors", finding="No video among the latest uploads is marked as a paid promotion.")
    if r is None or r.empty or "own_views" not in r or "paid" not in r:
        return none
    r = r[~r["processing"].astype(bool) & _own(r).notna()]
    r = _main_format(r)
    yes, rest = r[r["paid"].astype(bool)], r[~r["paid"].astype(bool)]
    if yes.empty or len(rest) < MIN_UPLOADS or not _median(_own(rest)):
        return none if yes.empty else _part("sponsors", finding="There are too few other uploads to compare the sponsored ones with.")
    a, b = _median(_own(yes)), _median(_own(rest))
    return _part("sponsors", WEIGHTS["sponsors"] * min(1.0, a / b), f"{len(yes)} {'upload' if len(yes) == 1 else 'uploads'} marked as a paid promotion had a middle value of {a:,.0f} views without ads, "
                 f"against {b:,.0f} for the others.", "YouTube Analytics and YouTube's paid promotion label", sponsored_views=a, other_views=b, sponsored_videos=len(yes))


# ---------- the answer ----------
def rivals(d: dict, brief: dict) -> tuple[list[str], list[str]]:
    """Competitors in uploads of the last 90 days -> (reasons to say no, things to check)."""
    r, stop, look = d.get("recent"), [], []
    if r is None or r.empty or "desc" not in r:
        return stop, look
    since = (dt.date.fromisoformat(d["end"]) - dt.timedelta(days=90)).isoformat()
    r = r[r["published"].astype(str).str[:10] >= since]
    for name in brief["competitors"]:
        w = pattern([name])
        hit = r[(r["title"].astype(str) + " " + r["desc"].astype(str)).str.contains(w, regex=True)]
        if hit.empty:
            continue
        paid = hit[hit["paid"].astype(bool)]
        t = (paid if not paid.empty else hit).iloc[0]["title"]
        (stop if not paid.empty else look).append(
            f"The competitor {name} appears in a paid promotion from the last 90 days: '{t}'." if not paid.empty else
            f"The competitor {name} is mentioned in a recent video: '{t}'. Check that no deal is running.")
    return stop, look


def suggestions(d: dict, brief: dict, most: int = 3) -> list[dict]:
    """Up to three kinds of brand that the channel's own views support better."""
    v = d.get("videos")
    if v is None or v.empty or not _own(v).sum() > 0:
        return []
    v, out, mine = v[_own(v).notna()], [], pattern(brief["topics"])
    for name, words in CATEGORIES.items():
        if mine.search(words):
            continue                                           # the brand's own category
        hit = v[_matched(v, pattern(split(words)))]
        s = float(_own(hit).sum() / _own(v).sum()) if len(hit) else 0.0
        if s >= .1 and len(hit) >= 2:
            best = hit.loc[_own(hit).idxmax()]
            out.append({"category": name, "share": s, "why": f"{pct(s)} of the views without ads came from {len(hit)} videos on this, led by '{best['title']}'."})
    return [{k: x[k] for k in ("category", "why")} for x in sorted(out, key=lambda x: -x["share"])[:most]]


def total(parts: list[dict]) -> int | None:
    known = [p for p in parts if p["known"]]
    return round(100 * sum(p["points"] for p in known) / sum(p["max"] for p in known)) if known else None


def decide(parts: list[dict], blocks: list[str]) -> str:
    """The rules, in one place. The Engine asks the same question again before a result goes out."""
    by = {p["key"]: p for p in parts}
    if blocks:
        return NO
    if not (by["audience"]["known"] and by["content"]["known"]):
        return UNKNOWN
    if by["audience"]["points"] < MIN_AUDIENCE:
        return NO
    s = total(parts)
    return STRONG if s >= AT_STRONG else POSSIBLE if s >= AT_POSSIBLE else NO


def check(d: dict, brief: dict) -> dict:
    """d: views, source, start, end, videos, recent, demo, demo_place, geo, comments, ads_share. brief: brand, about, topics, ages, gender, countries,
    restricted, competitors, trouble, goal, price."""
    words = pattern(brief["topics"])
    aud, place = audience(d, brief)
    con, on_topic = content(d, words)
    dem, cs = demand(d, words)
    parts = [aud, con, dem, performance(d), sponsors(d)]
    blocks, notes = [], []
    if place is not None and place < MIN_PLACE:
        blocks.append(f"Most viewers are outside the places this brand sells: only {pct(place)} of views come from {_and(PLACES.get(c, c) for c in brief['countries'])}.")
    missing = float(d["views"]) < MIN_VIEWS
    if missing:
        notes.append(f"The channel had fewer than {MIN_VIEWS:,} views in these 12 months.")
    if brief["restricted"]:
        demo = d.get("demo_all")
        what = RESTRICTED[brief["restricted"]]
        if demo is None or demo.empty or not demo["viewerPercentage"].sum():
            missing = True
            notes.append(f"The brand sells {what}, and YouTube hasn't shared how many viewers are under 18.")
        else:
            young = float(demo[demo["ageGroup"].astype(str) == "age13-17"]["viewerPercentage"].sum() / demo["viewerPercentage"].sum())
            if young > MAX_MINORS:
                blocks.append(f"The brand sells {what}, and {pct(young)} of viewers are aged 13 to 17.")
            else:
                notes.append(f"Advertising {what} is restricted or banned in many countries. Check the law before you go further.")
    if brief["trouble"]:
        blocks.append("You said the channel has a strike, a legal dispute or bad press at the moment.")
    stop, look = rivals(d, brief)
    blocks, notes = blocks + stop, notes + look
    if d.get("ads_share", 0) >= .3:
        notes.append(f"Ads brought {pct(d['ads_share'])} of the views in these 12 months. The audience figures include the people those ads reached.")
    verdict = UNKNOWN if missing and not blocks else decide(parts, blocks)
    score = None if verdict == UNKNOWN else total(parts)
    known = sorted((p for p in parts if p["known"]), key=lambda p: (p["points"] / p["max"], p["max"]))
    if verdict == UNKNOWN:
        why = next((p["finding"] for p in parts[:2] if not p["known"]), notes[0] if notes else "Too little is known about this channel.")
    elif blocks:
        why = blocks[0]
    elif verdict == STRONG:
        why = known[-1]["finding"]
    else:
        why = ("The weakest point: " if verdict == POSSIBLE else "") + known[0]["finding"]
    vids = []
    if len(on_topic):
        ok = on_topic[(on_topic["own_views"] / on_topic["views"].clip(lower=1)) >= .7]             # nothing that ads made big
        vids = [{"video": str(r["video"]), "title": str(r["title"]), "views": int(r["views"]), "ad_views": int(r["views"] - r["own_views"]), "own_views": int(r["own_views"])}
                for _, r in ok.sort_values("own_views", ascending=False).head(12).iterrows()]
    quotable = [c for c in sorted(cs, key=lambda c: -c["likes"]) if 12 <= len(c["text"]) <= 220 and not re.search(r"@\w|\d{7,}", c["text"])]      # nobody's name, no phone number
    return {
        "kind": "fit", "verdict": verdict, "score": score, "why": why, "parts": parts, "blocks": blocks, "cautions": notes, "missing": missing,
        "suggestions": suggestions(d, brief) if verdict == NO else [], "brief": brief, "customer": who(brief), "start": d["start"], "end": d["end"],
        "videos": vids, "comments": [{"text": c["text"], "likes": int(c["likes"]), "title": c.get("video_title", "")} for c in quotable[:20]]}


def reasons(f: dict, n: int = 3) -> list[dict]:
    """The strongest measured points, each with its number and where it comes from. No AI writes these."""
    best = sorted((p for p in f["parts"] if p["known"] and p["points"] >= .5 * p["max"]), key=lambda p: -p["points"] / p["max"] - p["max"] / 1000)
    return [{"name": p["name"], "finding": p["finding"], "source": p["source"]} for p in best[:n]]


def measured(f: dict) -> str:
    """The score with what stands behind it, so 100 of 100 from three parts doesn't look like five."""
    n = sum(p["known"] for p in f["parts"])
    left = [p["name"].lower() for p in f["parts"] if not p["known"]]
    return f"Fit score: {f['score']} of 100, measured from {_day(f['start'])} to {_day(f['end'])}. It shows how well the audience and the topics match the brand, not how a campaign will do." + (f" It rests on {n} of 5 parts: {_and(left)} could not be measured." if left else "")


def limitation(f: dict) -> str:
    """One honest weak point for the brand to know."""
    if f["cautions"]:
        return f["cautions"][0]
    known = min((p for p in f["parts"] if p["known"]), key=lambda p: p["points"] / p["max"])
    return known["finding"] if known["points"] < .8 * known["max"] else next((p["finding"] for p in f["parts"] if not p["known"]), known["finding"])


def facts(f: dict) -> dict:
    """What the writer and the checker may use from the check."""
    return {"verdict": f["verdict"], "score_out_of_100": f["score"], "period": f"{f['start']} to {f['end']}", "brand_wants": f["customer"],
            **{p["key"]: {"finding": p["finding"], **p["numbers"]} for p in f["parts"] if p["known"]}, "cautions": f["cautions"]}


def problems(r: dict) -> list[str]:
    """The Engine's own look at a finished check: the score and the verdict must follow from the parts."""
    out, want = [], UNKNOWN if r["missing"] and not r["blocks"] else decide(r["parts"], r["blocks"])
    if r["verdict"] != want:
        out.append("the verdict did not follow from the score")
    if r["score"] != (None if want == UNKNOWN else total(r["parts"])):
        out.append("the score was not the sum of its parts")
    if {p["key"]: p["max"] for p in r["parts"]} != WEIGHTS:
        out.append("a part of the score was missing")
    return out
