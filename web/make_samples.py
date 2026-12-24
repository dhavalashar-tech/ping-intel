"""Builds the sample reports shown without signing in. Everything here is invented and marked as a sample.

The numbers and texts are made up, but they go through the real code, so a sample looks exactly like a real report.
Run:  python web/make_samples.py
"""
import datetime as dt
import json
import os
import random
import shutil
import sys
from pathlib import Path

os.environ["PING_INTEL_NO_ENV_FILE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd  # noqa: E402
from web.server import settings as S  # noqa: E402
from web.server.engines import audience, channels, matcher  # noqa: E402
from tools.pitch import advise  # noqa: E402
from yt_feedback import analyze, channel_analyze, pdf_report, youtube  # noqa: E402

OUT = S.WEB / "static" / "samples"
TOOLS = S.REPO / "tools"
rnd = random.Random(7)


def save(name, payload, pdf=None):
    payload["sample"] = True
    (OUT / f"{name}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    if pdf:
        (OUT / f"{name}.pdf").write_bytes(pdf)


def audience_sample():
    d = json.loads((TOOLS / "audience/sample/comments.json").read_text())
    comments = [youtube.Comment(**c) for c in d["comments"]]
    rep = analyze.FeedbackReport.model_validate_json((TOOLS / "audience/sample/analysis.json").read_text())
    lookup = {f"c{i}": c for i, c in enumerate(comments, 1)}
    save("audience", audience.video_payload(d["video"], rep, lookup, len(comments)), pdf_report.render_pdf(d["video"], rep, lookup))


def reupload_sample():
    d = json.loads((TOOLS / "reupload/sample/demo_scan.json").read_text())
    for v in [d["original"]] + [m["video"] for m in d["matches"]]:
        v["thumbnail"] = "samples/" + Path(v["thumbnail"]).name
        shutil.copy(TOOLS / "reupload/sample/thumbs" / Path(v["thumbnail"]).name, OUT)
    save("reupload", {**d, "title": d["original"]["title"], "notes": []})


def vid(i, title, channel, views, mins, age, desc, tags, likes=None):
    return {"id": i, "title": title, "channel": channel, "channel_id": "UC" + channel, "url": "", "thumbnail": "", "views": views,
            "likes": likes or views // 40, "comments": views // 400, "duration_s": int(mins * 60), "age_days": age, "description": desc,
            "tags": tags, "language": "hi", "category_id": "26", "published": ""}


def matcher_sample():
    ours = vid("sampleours1", "Butter Chicken Recipe | Demo Kitchen", "Demo Kitchen", 21400, 6.2, 74,
               "Easy butter chicken at home. Subscribe for more.", ["butter chicken", "recipe", "chicken curry"])
    target = vid("sampletarg1", "Restaurant Style Butter Chicken: smoky dhungar gravy at home", "Tandoor Tales", 4180000, 14.5, 410,
                 "Restaurant style butter chicken with cashew gravy, kasuri methi and charcoal dhungar.\n0:00 Marinade\n2:10 Tomato cashew gravy\n6:40 Smoky dhungar\n9:30 Plating with garlic naan",
                 ["restaurant style butter chicken", "murgh makhani", "dhungar", "cashew gravy", "kasuri methi", "garlic naan"])
    names = [("Murgh Makhani like a dhaba, no oven", "Highway Dhaba Kitchen"), ("Garlic naan on tawa, soft every time", "Tawa Diaries"),
             ("Cashew gravy base for 5 restaurant style curries", "Batch Cook Bharat"), ("Smoky dhungar trick explained", "Spice Lab Demo"),
             ("Paneer butter masala, restaurant style gravy", "Tandoor Tales"), ("Chicken tikka without tandoor", "Tawa Diaries"),
             ("Dal makhani, slow cooked, restaurant style", "Highway Dhaba Kitchen"), ("5 mistakes that split your makhani gravy", "Spice Lab Demo")]
    near = [vid(f"neighbour{i:02d}", t, c, rnd.randint(3, 60) * 100000, rnd.uniform(8, 17), rnd.randint(60, 700),
                f"{t}. Restaurant style cashew gravy, kasuri methi, marinade tips.\n0:00 Marinade\n3:00 Gravy\n8:00 Serve",
                ["restaurant style", "cashew gravy", "kasuri methi"]) for i, (t, c) in enumerate(names)]
    seen = [{"video_id": n["id"], "title": n["title"], "channel": n["channel"], "views_text": f"{n['views'] / 1e5:.0f} lakh views",
             "length_text": f"{n['duration_s'] // 60}:{n['duration_s'] % 60:02d}", "published_text": "", "seen": 3 if i < 5 else 2,
             "seen_pct": 100 if i < 5 else 67, "avg_position": i + 1.3, "best_position": i + 1} for i, n in enumerate(near)]
    rec = {"diagnosis": "YouTube reads this video as a quick basic recipe, while the target sits in a cluster about restaurant style, smoky gravy. "
                        "Your video does show the cashew gravy and the dhungar step, but the title, description and first minute never say so.",
           "priority": ["Put 'restaurant style' and the smoky dhungar step in the title, because the video already shows both.",
                        "Rewrite the first two description lines around the cashew gravy, and add chapters.",
                        "Change the thumbnail to a close-up of the gravy with visible smoke.",
                        "Group it in a playlist with your garlic naan and dal makhani videos."],
           "titles": [{"title": "Restaurant Style Butter Chicken at Home, with Smoky Dhungar", "why": "Matches the words the target's viewers already follow, and stays true to your video."},
                      {"title": "Butter Chicken with Silky Cashew Gravy (No Tandoor)", "why": "Leads with the gravy, which is the most common topic next to the target."},
                      {"title": "Why Restaurant Butter Chicken Tastes Smoky, and How to Do It", "why": "Answers the question viewers ask most under the target video."}],
           "description_first_lines": "Restaurant style butter chicken at home: silky cashew tomato gravy, kasuri methi and a two minute dhungar for the smoky finish. No tandoor or oven needed.",
           "chapters": ["0:00 Marinade", "1:20 Cashew tomato gravy", "3:45 Dhungar", "5:10 Serving"],
           "tags": ["restaurant style butter chicken", "murgh makhani", "cashew gravy", "dhungar", "kasuri methi", "butter chicken without tandoor"],
           "thumbnail": ["Close-up of the gravy being poured, smoke clearly visible.", "One short text: Smoky at home.", "Drop the full-plate wide shot; it looks small on a phone."],
           "spoken_keywords_next_time": ["restaurant style gravy", "smoky dhungar", "cashew paste"],
           "end_screen_and_playlist": "Point the end screen to your garlic naan video and put both in a 'Restaurant style at home' playlist."}
    said = lambda n, terms, qs: {"count": n, "top_terms": [{"term": t, "comments_using": 9} for t in terms], "top_questions": qs, "text": " ".join(terms)}  # noqa: E731
    out = matcher.build(ours, target, "marinate chicken yogurt butter tomato", "charcoal smoky dhungar cashew gravy kasuri methi restaurant style marinade",
                        said(48, ["easy", "tasty", "butter", "tomato"], ["Can I use less butter?"]),
                        said(200, ["smoky", "charcoal", "cashew", "restaurant", "naan"],
                             ["How do I get the smoky taste without charcoal?", "What can I use instead of cashew?", "Can I freeze the gravy?"]),
                        {"runs_ok": 3, "errors": [], "videos": seen}, near, "Indian recipes", {"Claude": lambda p: rec})
    save("matcher", {**out, "kind": "analysis"})


START, END = dt.date(2026, 11, 1), dt.date(2026, 11, 28)


def channel_data():
    F = pd.DataFrame
    days = [START + dt.timedelta(days=i) for i in range(28)]
    views = [int(41000 + 9000 * ((i % 7) in (5, 6)) + rnd.randint(-5000, 5000) + (52000 if i == 17 else 21000 if i == 18 else 0)) for i in range(28)]
    tv = sum(views)
    mins = int(tv * 2.35)
    long = [("Dal makhani, slow cooked overnight", 164000, 782), ("One pot rajma for hostel kitchens", 121000, 540), ("Soft tawa naan without yeast", 98000, 471),
            ("Dabba plan: 5 lunches, one hour", 86000, 903), ("Kadhi that never splits", 52000, 496)]
    short = [("Peel garlic in 20 seconds", 248000, 21), ("Chai that doesn't boil over", 131000, 34), ("Leftover rice cutlets", 74000, 48), ("Green chutney that stays green", 61000, 40)]
    vids = F([{"video": f"smplvid{i:04d}", "title": t, "format": "Long-form" if s > 180 else "Short", "length": s, "views": v,
               "estimatedMinutesWatched": int(v * (4.1 if s > 180 else .4)), "averageViewDuration": 246 if s > 180 else 24, "likes": v // 28,
               "subscribersGained": v // 310} for i, (t, v, s) in enumerate(sorted(long + short, key=lambda x: -x[1]))])
    pub = [f"{dt.date(2025, 3, 4) + dt.timedelta(days=23 * i)}" for i in range(len(vids))]
    life = vids.assign(views=vids["views"] * 6, published=pub, comments=vids["views"] // 60, shares=vids["views"] // 50,
                       averageViewPercentage=[62, 44, 58, 41, 47, 39, 66, 61, 36][:len(vids)], engagement_rate=[5.4, 4.8, 5.1, 4.4, 4.9, 4.2, 6.0, 5.6, 4.1][:len(vids)])
    ups = [("Dabba plan: 5 lunches, one hour", 903, "2026-11-26"), ("Leftover rice cutlets", 48, "2026-11-23"), ("Soft tawa naan without yeast", 471, "2026-11-20"),
           ("Kitchen tour after 3 years", 640, "2026-11-18"), ("Green chutney that stays green", 40, "2026-11-15"), ("Kadhi that never splits", 496, "2026-11-12"),
           ("My new mixer, first look", 380, "2026-11-10"), ("Chai that doesn't boil over", 34, "2026-11-07"), ("One pot rajma for hostel kitchens", 540, "2026-11-05"), ("Q&A: your cooking questions", 1210, "2026-11-02")]
    rv = [86000, 74000, 98000, 9400, 61000, 52000, 11800, 131000, 121000, 7600]
    rec = F([{"video": f"smplrec{i:04d}", "title": t, "length": s, "format": "Long-form" if s > 180 else "Short", "published": p, "views": v, "likes": v // 27,
              "comments": v // 170, "shares": v // 90, "estimatedMinutesWatched": v * 3, "averageViewDuration": min(s, 230), "averageViewPercentage": pc,
              "subscribersGained": v // 330, "engagement_rate": e, "watch_hours": v / 20, "processing": False}
             for i, ((t, s, p), v, pc, e) in enumerate(zip(ups, rv, [41, 61, 47, 22, 66, 44, 25, 62, 43, 17], [5.0, 5.5, 5.2, 2.4, 5.9, 4.6, 2.9, 5.8, 5.1, 2.2]))])
    months = pd.date_range("2025-12-01", "2026-11-01", freq="MS").strftime("%Y-%m")
    mv = [610, 640, 655, 720, 700, 690, 745, 810, 930, 1090, 1210, tv // 1000]
    ages = [("age18-24", 11, 9), ("age25-34", 24, 14), ("age35-44", 17, 8), ("age45-54", 8, 4), ("age55-64", 3, 2)]
    demo = F([{"ageGroup": a, "gender": g, "viewerPercentage": x} for a, f, m in ages for g, x in (("female", f), ("male", m))])
    cities = [("Mumbai", "IN", .21), ("Delhi", "IN", .17), ("Pune", "IN", .12), ("Bengaluru", "IN", .11), ("Dubai", "AE", .08), ("Lucknow", "IN", .06)]
    return {
        "info": {"id": "UCsampleDemoKitchen00000", "snippet": {"title": "Demo Kitchen (sample data)", "customUrl": "@demokitchen", "country": "IN", "publishedAt": "2023-02-01T00:00:00Z", "thumbnails": {}},
                 "statistics": {"subscriberCount": "286000", "viewCount": "31450000", "videoCount": "412"}},
        "totals": F([{"views": tv, "estimatedMinutesWatched": mins, "averageViewDuration": 141, "subscribersGained": 4310, "subscribersLost": 520, "likes": tv // 29, "comments": tv // 190, "shares": tv // 95}]),
        "prev_totals": F([{"views": int(tv * .89), "estimatedMinutesWatched": int(mins * .93), "likes": int(tv * .89) // 31, "comments": int(tv * .89) // 200, "shares": int(tv * .89) // 98}]),
        "engaged": F([{"views": tv, "engagedViews": int(tv * .74)}]),
        "subs_split": F([{"subscribedStatus": "UNSUBSCRIBED", "views": int(tv * .81), "estimatedMinutesWatched": int(mins * .69), "averageViewDuration": 120},
                         {"subscribedStatus": "SUBSCRIBED", "views": int(tv * .19), "estimatedMinutesWatched": int(mins * .31), "averageViewDuration": 230}]),
        "daily": F({"day": [d.isoformat() for d in days], "views": views, "estimatedMinutesWatched": [int(v * 2.35) for v in views], "subscribersGained": [v // 310 for v in views], "subscribersLost": [18] * 28}),
        "videos": vids,
        "formats": F([{"creatorContentType": "SHORTS", "views": int(tv * .49), "estimatedMinutesWatched": int(mins * .11)}, {"creatorContentType": "VIDEO_ON_DEMAND", "views": int(tv * .51), "estimatedMinutesWatched": int(mins * .89)}]),
        "traffic": F([{"insightTrafficSourceType": s, "views": int(tv * p), "estimatedMinutesWatched": int(mins * p)} for s, p in (("SHORTS", .38), ("YT_SEARCH", .24), ("RELATED_VIDEO", .19), ("SUBSCRIBER", .13), ("EXT_URL", .04), ("PLAYLIST", .02))]),
        "traffic_daily": F([{"day": d.isoformat(), "insightTrafficSourceType": s, "views": int(v * p)} for d, v in zip(days, views) for s, p in (("SHORTS", .6), ("YT_SEARCH", .4))]),
        "geo": F([{"country": c, "views": int(tv * p), "estimatedMinutesWatched": int(mins * p)} for c, p in (("IN", .78), ("AE", .09), ("US", .05), ("GB", .03), ("CA", .02))]),
        "demo": demo, "demo_in": demo.copy(),
        "cities": F([{"city": c, "country": k, "views": int(tv * .5 * p), "estimatedMinutesWatched": int(mins * .5 * p), "averageViewDuration": 140} for c, k, p in cities]),
        "yearly": F({"month": months, "views": [m * 1000 for m in mv], "estimatedMinutesWatched": [m * 2300 for m in mv], "subscribersGained": [m * 3 for m in mv], "watch_hours": [m * 2300 / 60 for m in mv]}),
        "lifetime": {"since": "2023-02-01", "top": life, "formats": F([{"creatorContentType": "SHORTS", "views": 14100000, "estimatedMinutesWatched": 5100000, "subscribersGained": 71000}, {"creatorContentType": "VIDEO_ON_DEMAND", "views": 17350000, "estimatedMinutesWatched": 61000000, "subscribersGained": 215000}]),
                     "totals": F([{"views": 31450000, "estimatedMinutesWatched": 66100000, "subscribersGained": 286000, "likes": 1100000, "comments": 160000, "shares": 330000}])},
        "recent": rec,
        "usp": {"usp": "The practical home cook for small kitchens: everyday Indian food that works with one stove, one pot and little time.",
                "strengths": [{"title": "Everyday problems, solved fast", "evidence": "The garlic peeling Short is the top video of all time."}, {"title": "Long videos hold attention", "evidence": "The dal makhani video keeps viewers for over four minutes on average."}, {"title": "Older videos still work", "evidence": "Videos from 2025 are still among this period's top ten."}],
                "content_that_works": [{"category": "One pot meals and dabba planning", "share_of_top_views_pct": 38, "why": "Two of the top four long videos.", "examples": ["One pot rajma for hostel kitchens"]}, {"category": "Quick kitchen fixes", "share_of_top_views_pct": 34, "why": "Short, searchable and shared often.", "examples": ["Peel garlic in 20 seconds"]}],
                "formats": "Shorts bring new viewers; long videos bring almost all of the watch time.",
                "best_for_brands": ["Cookware: viewers ask which pot and tawa is used", "Spices and staples: every recipe names its masalas", "Storage and lunch boxes: the dabba series"],
                "watch_outs": ["Vlogs and Q&A get under a tenth of the views of recipes."]},
    }


VOICE = {"summary": "Viewers thank the channel for food they can really make on a weekday. Many cook in small or shared kitchens and ask for exact pots, quantities and swaps.",
         "languages": "Mostly Hindi and Hinglish, some English", "sentiment": {"positive": 71, "neutral": 21, "negative": 8},
         "themes": [{"theme": "It worked first time", "share_pct": 31, "summary": "Viewers report back after cooking.", "example": "Made this in my PG kitchen, everyone asked for more."},
                    {"theme": "Which pot is that?", "share_pct": 18, "summary": "Repeated questions about cookware.", "example": "Please share the link for the kadhai."},
                    {"theme": "Swaps for missing ingredients", "share_pct": 14, "summary": "Asks for replacements.", "example": "What if I don't have kasuri methi?"}],
         "questions": ["Which kadhai is this?", "Can I halve the quantity?", "How long does it keep in the fridge?"], "content_requests": ["More dabba plans", "Millet rotis", "Diabetic friendly lunches"],
         "complaints": ["Music is loud in some Shorts"], "brand_signals": ["Kadhai and tawa: viewers ask for links", "Lunch boxes: asked under the dabba plan", "Ready masalas: which brand is used"],
         "brand_categories": ["Cookware", "Spices and masalas", "Lunch boxes and storage"], "unanswered_highlights": [{"comment": "Which kadhai is this? It never sticks.", "likes": 214, "why": "A product question with many likes."}],
         "stats": {"comments_read": 642, "videos": 10, "unanswered": 488, "reply_rate": 24}}


def channel_samples():
    d = channel_data()
    d["recent_decode"] = {"videos": [], "takeaways": ["Recipe uploads average about nine times the views of vlogs, the mixer video and the Q&A."],
                          "brand_takeaways": ["Viewers ask for the exact cookware used, mostly under one pot recipes."], "comments_read": 402}
    brand = {"brand": "Demo Cookware (sample)", "contact": "contact@pingnetwork.in"}
    d["strategy_lists"] = advise.build_lists(d["lifetime"]["top"], d["videos"], d["recent"], START, END)
    pitch = {**{k: v for k, v in d.items() if k != "strategy_lists"}, "brandfit": {"verdict": "Strong fit", "headline": "The viewers are already asking which pot is in the video.",
             "decoded": [{"metric": "63% of viewers are 25 to 44", "means": "The age when people set up and upgrade a kitchen."}, {"metric": "63% women, 37% men", "means": "Fits a home cookware buyer, with a real share of men who cook."},
                         {"metric": "Cookware questions are the second biggest comment theme", "means": "Interest is there before any ad runs."}],
             "reasons_for": ["Pots and tawas are on screen in every long video.", "One pot recipes show the product in use, not only in hand."],
             "reasons_against": ["About a fifth of views come from outside India, so check where you deliver."], "best_products": ["Non-stick kadhai", "Tawa", "Pressure cooker"]}}
    voices = {"Long-form videos": VOICE}
    save("pitch", channels.screen(pitch, START, END, "pitch", voices, brand, []), channels.build(pitch, START, END, "pitch", voices, brand))
    lists = advise.build_lists(d["lifetime"]["top"], d["videos"], d["recent"], START, END)
    diag = {**d, "strategy_lists": lists,
            "advice": {"Shorts": {"analysis": "Quick fixes win every time: 'Peel garlic in 20 seconds' leads both all time and this month.", "actions": ["Post two quick-fix Shorts a week, each solving one kitchen problem.", "Link each Short to the matching long recipe."]},
                       "Long-form": {"analysis": "Recipes and dabba plans work. 'Kitchen tour', 'My new mixer' and the Q&A together brought under 30,000 views.", "actions": ["Make the dabba plan a weekly series.", "Move tours and Q&A to a live stream or Community posts."]},
                       "overall_actions": ["Turn the dabba plan into a weekly series."]},
            "diag": {"summary": ["Demo Kitchen had a strong November. Views have grown for five months, with a one-day jump to about 90,000 on 18 November.",
                                 "The weak spot is subscribers: they bring only 19% of views, although they watch almost twice as long as everyone else. Three of the last ten uploads were not recipes, and those got the fewest views."],
                     "key_takeaways": {"working": ["Dal makhani, slow cooked overnight: 164,000 views in the period.", "74% of views go past the first few seconds.", "Search brings 24% of views, so titles are doing their job."],
                                       "fixing": ["Subscribers bring only 19% of views.", "76% of the comments we read have no reply.", "The Q&A held viewers for just 17% of its length."],
                                       "next_actions": [{"text": "Publish the dabba plan every Sunday evening, starting this week.", "section": "Long-form"}, {"text": "Reply to the kadhai question and pin the answer. It has 214 likes.", "section": "Audience"},
                                                        {"text": "Stop uploading tours and Q&A as videos for 60 days, then compare.", "section": "Uploads"}, {"text": "Lower the music in Shorts; viewers mention it often.", "section": "Shorts"}]}}}
    save("diagnosis", channels.screen(diag, START, END, "diagnosis", voices, {}, []), channels.build(diag, START, END, "diagnosis", voices, {}))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for f in (audience_sample, reupload_sample, matcher_sample, channel_samples):
        f()
        print("made", f.__name__)
    print(*(f"{p.name} {p.stat().st_size // 1024} KB" for p in sorted(OUT.iterdir())), sep="\n")
