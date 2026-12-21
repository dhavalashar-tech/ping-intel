"""Suggested Feed Matcher — Ping Network internal tool (v0).

Run:  streamlit run app.py
"""
from __future__ import annotations

import os
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from sfm import ai, analysis, analytics, comments, feed, profiles, search, searchconsole, tracker, trends, youtube



from suite_config import tool_secret, section

def secret(name: str) -> str:
    return tool_secret("matcher", name)


@st.cache_resource
def db():
    return tracker.connect(os.getenv("SFM_DB", "feed_matcher.db"))


# ---------------- Sidebar ----------------
with st.sidebar:
    st.header("Settings")
    yt_key = secret("YOUTUBE_API_KEY")
    claude_key = secret("ANTHROPIC_API_KEY")
    model = st.text_input("Claude model", value=secret("CLAUDE_MODEL") or ai.DEFAULT_MODEL)
    gemini_key = secret("GEMINI_API_KEY")
    gemini_model = st.text_input("Gemini model", value=secret("GEMINI_MODEL") or ai.DEFAULT_GEMINI_MODEL)
    region = st.selectbox("Region", ["IN", "AE", "US", "GB"], index=0)
    st.divider()
    st.subheader("Channel")
    try:
        PROFILES = profiles.load(section("matcher"))
    except Exception:
        PROFILES = {}
    choice = st.selectbox("Working on", list(PROFILES) + ["__other__"],
                          format_func=lambda k: PROFILES[k]["name"] if k in PROFILES else "Other channel…")
    prof = PROFILES.get(choice, {})
    our_channel_in = st.text_input("Channel handle or ID", value=prof.get("handle") or secret("OUR_CHANNEL") or "",
                                   placeholder="@indiafoodnetwork", key=f"handle-{choice}")
    niche = st.text_input("Niche (helps the AI)", value=prof.get("niche", ""), key=f"niche-{choice}",
                          placeholder="e.g. Indian recipes, orthopaedic surgery")
    site_url = st.text_input("Website in Search Console (optional)", value=prof.get("site_url", ""),
                             key=f"site-{choice}", placeholder="sc-domain:example.com or https://example.com/")
    channel_key = prof.get("key") or (our_channel_in.strip().lower() or "other")
    st.divider()
    st.subheader("YouTube Analytics (optional)")
    g_id = secret("GOOGLE_CLIENT_ID")
    g_secret = secret("GOOGLE_CLIENT_SECRET")
    g_refresh = prof.get("refresh_token") or secret("GOOGLE_REFRESH_TOKEN")
    ya_ids = st.text_input("Report IDs", value=prof.get("analytics_ids") or secret("YT_ANALYTICS_IDS") or "channel==MINE",
                           key=f"ids-{choice}",
                           help="channel==MINE for the signed-in channel, or contentOwner==<CMS id> for any CMS-linked channel")
    analytics_on = bool(g_id and g_secret and g_refresh)
    st.caption("✅ Connected" if analytics_on else "Not connected. See README → YouTube Analytics.")
    st.caption("API keys are configured server-side by the workspace administrator.")


def ga_token():
    return analytics.access_token(g_id, g_secret, g_refresh)


@st.cache_data(ttl=86400, show_spinner=False)
def our_channel_info(handle_or_id: str, key: str):
    return search.resolve_channel(handle_or_id, key) if handle_or_id and key else None

st.title("🎯 Suggested Feed Matcher")
st.caption("Ping Network · internal · get our videos suggested and found")

def render_rec(res: dict) -> None:
    if res.get("error"):
        st.error(f"AI step failed: {res['error']}")
        return
    rec = res["rec"]
    if res.get("flagged"):
        st.warning("⚠️ Guardrail: these suggestions mention another creator or channel. Remove them before using: "
                   + ", ".join(res["flagged"]))
    st.markdown(f"**Diagnosis:** {rec.get('diagnosis', '')}")
    st.markdown("**Do these first:**")
    for i, p in enumerate(rec.get("priority", []), 1):
        st.markdown(f"{i}. {p}")
    st.markdown("**Title options**")
    for t in rec.get("titles", []):
        st.markdown(f"- **{t.get('title')}** — {t.get('why')}")
    st.markdown("**Description, first lines**")
    st.code(rec.get("description_first_lines", ""), language=None)
    if rec.get("chapters"):
        st.markdown("**Chapters**")
        st.code("\n".join(rec["chapters"]), language=None)
    st.markdown("**Tags:** " + ", ".join(rec.get("tags", [])))
    st.markdown("**Thumbnail**")
    for t in rec.get("thumbnail", []):
        st.markdown(f"- {t}")
    st.markdown("**Say these early in future videos:** " + ", ".join(rec.get("spoken_keywords_next_time", [])))
    st.markdown(f"**End screen & playlist:** {rec.get('end_screen_and_playlist', '')}")


tab_analyse, tab_search, tab_track = st.tabs(["1 · Analyse", "2 · Search rank", "3 · Track experiments"])

# ---------------- Analyse ----------------
with tab_analyse:
    c1, c2 = st.columns(2)
    our_url = c1.text_input("Our video", placeholder="https://www.youtube.com/watch?v=...")
    target_url = c2.text_input("Target video (e.g. niche leader)", placeholder="https://www.youtube.com/watch?v=...")

    o1, o2, o3 = st.columns(3)
    do_feed = o1.checkbox("Observe target's suggested feed", value=True)
    runs = o2.slider("Feed observation runs", 1, 5, 3, help="Each run loads the target page once, with a pause. Keep it low.")
    do_comments = o3.checkbox("Read viewer comments", value=True, help="Up to 200 per video, about 4 quota units.")
    engines_available = [e for e, k in (("Claude", claude_key), ("Gemini", gemini_key)) if k]
    engines = st.multiselect("AI recommendations from", ["Claude", "Gemini"], default=engines_available,
                             help="Pick both to compare two AI opinions side by side.")

    if st.button("Run analysis", type="primary"):
        our_id, target_id = youtube.extract_video_id(our_url), youtube.extract_video_id(target_url)
        if not (our_id and target_id):
            st.error("Couldn't read a video ID from one of the links.")
            st.stop()
        if not yt_key:
            st.error("Add a YouTube Data API key in the sidebar.")
            st.stop()

        with st.status("Working…", expanded=True) as status:
            st.write("Fetching video details…")
            info = youtube.get_videos([our_id, target_id], yt_key)
            if our_id not in info or target_id not in info:
                st.error("One of the videos wasn't found (private, deleted or wrong link).")
                st.stop()
            ours, target = info[our_id], info[target_id]

            st.write("Fetching transcripts…")
            ours_tx, target_tx = youtube.get_transcript(our_id), youtube.get_transcript(target_id)

            ours_c = target_c = None
            comments_err = ""
            if do_comments:
                st.write("Reading viewer comments…")
                try:
                    ours_c = comments.summarize(comments.fetch(our_id, yt_key))
                    target_c = comments.summarize(comments.fetch(target_id, yt_key))
                except Exception as e:
                    comments_err = str(e)

            observed = {"runs_ok": 0, "errors": [], "videos": []}
            neighbours: list[dict] = []
            if do_feed:
                st.write(f"Observing the target's suggested feed ({runs} run(s))…")
                bar = st.progress(0.0)
                observed = feed.observe(target_id, runs=runs, gl=region, progress=bar.progress)
                ids = [v["video_id"] for v in observed["videos"][:25]]
                if ids:
                    st.write("Fetching neighbour details…")
                    meta = youtube.get_videos(ids, yt_key)
                    neighbours = [meta[i] for i in ids if i in meta]

            st.write("Analysing gaps…")
            ours_text = analysis.video_text(ours, ours_tx)
            target_text = analysis.video_text(target, target_tx)
            gaps = analysis.keyword_gaps(ours_text, target_text, [analysis.video_text(n) for n in neighbours])
            compare_rows = analysis.basic_compare(ours, target)
            profile = analysis.neighbourhood_profile(neighbours)
            presence = analysis.find_our_presence(observed["videos"], our_id, ours["channel"])

            viewer_gaps = []
            if target_c and target_c["count"]:
                viewer_gaps = analysis.keyword_gaps(ours_text + " " + (ours_c or {}).get("text", ""),
                                                    target_c["text"], [], top=15)

            results: dict[str, dict] = {}
            prompt = ai.build_prompt(ours, target, ours_tx, target_tx, gaps, profile, compare_rows, niche=niche,
                                     ours_comments=ours_c, target_comments=target_c)
            banned = [target["channel"]] + [n["channel"] for n in neighbours if n["channel"] != ours["channel"]]
            for engine in engines:
                key = claude_key if engine == "Claude" else gemini_key
                if not key:
                    results[engine] = {"error": f"No {engine} key in the sidebar."}
                    continue
                st.write(f"Asking {engine} for recommendations…")
                try:
                    r = (ai.recommend(prompt, key, model=model) if engine == "Claude"
                         else ai.recommend_gemini(prompt, key, model=gemini_model))
                    results[engine] = {"rec": r, "flagged": ai.guardrail_check(r, banned)}
                except Exception as e:
                    results[engine] = {"error": str(e)}
            rec = next((v["rec"] for v in results.values() if v.get("rec")), None)
            status.update(label="Done", state="complete")

        st.session_state["last"] = dict(ours=ours, target=target, rec=rec)

        # ---- Headline: are we already there?
        st.subheader("Are we already in the target's suggested feed?")
        if not do_feed:
            st.info("Feed not observed this time.")
        elif observed["runs_ok"] == 0:
            st.warning("Couldn't read the suggested feed. " + " · ".join(observed["errors"][:2]))
        elif presence["exact"]:
            v = presence["exact"][0]
            st.success(f"✅ Yes. Our video appeared in {v['seen']}/{observed['runs_ok']} runs, best position #{v['best_position']}.")
        elif presence["same_channel"]:
            names = ", ".join(f"“{v['title']}” (#{v['best_position']})" for v in presence["same_channel"][:3])
            st.info(f"Not this video, but other {ours['channel']} videos showed up: {names}")
        else:
            st.error(f"❌ Not yet. {len(observed['videos'])} videos showed up across {observed['runs_ok']} run(s); none from {ours['channel']}.")

        # ---- Side by side
        st.subheader("Side by side")
        a, b = st.columns(2)
        for col, v, label in ((a, ours, "Ours"), (b, target, "Target")):
            with col:
                st.markdown(f"**{label}: [{v['title']}]({v['url']})**  \n{v['channel']}")
                if v["thumbnail"]:
                    st.image(v["thumbnail"], width="stretch")
        st.dataframe(pd.DataFrame(compare_rows).astype(str), hide_index=True, width="stretch")
        if not ours_tx:
            st.caption("No captions found for our video. Upload captions in Studio: it helps YouTube understand the topic.")

        # ---- Neighbourhood
        if do_feed and observed["videos"]:
            st.subheader("What YouTube suggests next to the target")
            if profile:
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Median length", f"{profile['median_duration_min']} min")
                m2.metric("Median age", f"{profile['median_age_days']} days")
                m3.metric("Median title length", profile["median_title_len"])
                m4.metric("With chapters", f"{profile['share_with_chapters_%']}%")
                st.caption("Common title words: " + ", ".join(w for w, _ in profile["common_title_words"]))
            df = pd.DataFrame(observed["videos"])[
                ["best_position", "avg_position", "seen_pct", "title", "channel", "views_text", "length_text", "video_id"]
            ]
            df["is_ours"] = df["video_id"] == our_id
            st.dataframe(df, hide_index=True, width="stretch")

        # ---- Gaps
        st.subheader("Topic gaps")
        st.caption("Terms the target and its neighbours use that our title, tags, description and captions don't.")
        if gaps:
            st.dataframe(pd.DataFrame(gaps), hide_index=True, width="stretch")
        else:
            st.write("No clear gaps found.")
        st.caption("Already shared: " + ", ".join(analysis.shared_terms(ours_text, target_text)))

        # ---- Viewer comments
        if do_comments:
            st.subheader("What viewers say")
            if comments_err:
                st.warning(f"Couldn't read comments: {comments_err}")
            else:
                cc1, cc2 = st.columns(2)
                for col, label, c in ((cc1, "Our video", ours_c), (cc2, "Target video", target_c)):
                    with col:
                        st.markdown(f"**{label}** · {c['count'] if c else 0} comments")
                        if c and c["count"]:
                            st.caption("Most-used words: " + ", ".join(t["term"] for t in c["top_terms"][:12]))
                            for q in c["top_questions"][:4]:
                                st.markdown(f"- _{q[:160]}_")
                        else:
                            st.caption("No comments (or comments are off).")
                if viewer_gaps:
                    st.caption("Words the target's viewers use that our video and its comments don't: "
                               + ", ".join(g["term"] for g in viewer_gaps))
                st.caption("Unanswered viewer questions on the target video make good ideas for chapters or a follow-up video.")

        # ---- AI
        st.subheader("Recommended changes")
        if not results:
            st.write("AI recommendations are off. Add a Claude or Gemini key in the sidebar to turn them on.")
        else:
            for engine, tab in zip(results, st.tabs(list(results))):
                with tab:
                    render_rec(results[engine])

    # ---- Log experiment
    last = st.session_state.get("last")
    if last:
        st.divider()
        st.subheader("Log this as an experiment")
        with st.form("log"):
            change_date = st.date_input("Date the changes went live", value=date.today())
            summary = st.text_area("What did you change?", placeholder="New title, chapters added, new thumbnail…")
            if st.form_submit_button("Save experiment"):
                eid = tracker.add_experiment(db(), last["ours"]["id"], last["ours"]["title"],
                                             last["target"]["id"], last["target"]["title"], change_date, summary,
                                             channel=channel_key)
                st.success(f"Saved as experiment #{eid}. Upload Studio exports in the Track tab.")

# ---------------- Search rank ----------------
with tab_search:
    st.markdown("Where our channel shows up when people **search**, and which searches already bring viewers.")
    chan = None
    if our_channel_in and yt_key:
        try:
            chan = our_channel_info(our_channel_in, yt_key)
        except Exception as e:
            st.error(str(e))
    if chan:
        st.caption(f"Our channel: **{chan['title']}** ({chan['id']})")
    else:
        st.info("Add our channel handle (e.g. @indiafoodnetwork) and the YouTube key in the sidebar.")

    # --- Keyword ideas
    st.subheader("Keyword ideas")
    k1, k2 = st.columns([3, 1])
    seed = k1.text_input("Seed keyword", value="butter chicken")
    deep = k2.checkbox("Deep (a–z)", value=False, help="Also checks 'seed a', 'seed b'… about 27 lookups.")
    if st.button("Get ideas"):
        bar = st.progress(0.0)
        ideas = search.keyword_ideas(seed, deep=deep, gl=region, progress=bar.progress)
        st.session_state["ideas"] = ideas
    ideas = st.session_state.get("ideas") or []
    if ideas:
        st.caption("From YouTube's search autocomplete. Higher 'hits' = the phrase came up across more lookups.")
        st.dataframe(pd.DataFrame(ideas), hide_index=True, width="stretch")

    # --- Rank check
    st.subheader("Rank check")
    default_kw = "\n".join(i["keyword"] for i in ideas[:10]) if ideas else "butter chicken\nbutter chicken recipe\nrestaurant style butter chicken"
    kw_text = st.text_area("Keywords (one per line)", value=default_kw, height=150)
    m1, m2 = st.columns(2)
    method = m1.radio("Method", ["live", "api"], horizontal=True,
                      format_func=lambda m: "Live search page (free)" if m == "live" else "Data API (100 units each)")
    keywords = [k.strip() for k in kw_text.splitlines() if k.strip()][:30]
    if method == "api":
        m2.caption(f"Uses about {len(keywords) * 100:,} of your 10,000 daily units.")
    else:
        m2.caption("Reads the logged-out results page, with a short pause between keywords.")
    if st.button("Check ranks", type="primary", disabled=not chan):
        bar = st.progress(0.0)
        rows = search.check_keywords(keywords, method, chan["id"], chan["title"], api_key=yt_key,
                                     gl=region, progress=bar.progress)
        tracker.save_rank_checks(db(), rows, method, region, channel=channel_key)
        df = pd.DataFrame(rows)
        found = df["our_best_position"].notna().sum()
        st.metric("Keywords where we appear", f"{found} / {len(df)}")
        st.dataframe(df, hide_index=True, width="stretch")

    hist = tracker.rank_history(db(), channel_key)
    if not hist.empty:
        with st.expander("Rank history"):
            pick = st.selectbox("Keyword", sorted(hist.keyword.unique()))
            h = hist[hist.keyword == pick][["checked_at", "method", "position", "video_title"]]
            st.dataframe(h, hide_index=True, width="stretch")
            hp = h.dropna(subset=["position"])
            if len(hp) > 1:
                st.line_chart(hp.set_index("checked_at")["position"])
                st.caption("Lower is better (1 = top result).")

    # --- Real search terms
    st.subheader("Real search terms bringing viewers")
    if not analytics_on:
        st.info("Connect YouTube Analytics (README → YouTube Analytics) to see the actual searches behind our views.")
    else:
        a1, a2, a3 = st.columns([3, 1, 1])
        vid_in = a1.text_input("Video (leave empty for the whole channel)", placeholder="https://www.youtube.com/watch?v=...")
        days = a2.selectbox("Period", [7, 28, 90], index=1, format_func=lambda d: f"Last {d} days")
        a3.write("")
        if a3.button("Fetch"):
            try:
                end = date.today() - timedelta(days=1)
                start = end - timedelta(days=days - 1)
                tok = ga_token()
                vid = youtube.extract_video_id(vid_in) if vid_in else None
                if vid:
                    terms_rows = analytics.traffic_detail(tok, ya_ids, vid, "YT_SEARCH", start, end)
                    mix = analytics.traffic_by_type(tok, ya_ids, vid, start, end)
                    st.dataframe(pd.DataFrame(terms_rows).rename(columns={"source": "search_term"}),
                                 hide_index=True, width="stretch")
                    st.caption("Where this video's views come from:")
                    st.bar_chart(pd.DataFrame(mix).set_index("source_type")["views"])
                else:
                    st.dataframe(pd.DataFrame(analytics.channel_search_terms(tok, ya_ids, start, end)),
                                 hide_index=True, width="stretch")
                st.caption("Tip: terms that already bring views but where we rank low are the quickest wins. "
                           "Paste them into the rank check above.")
            except Exception as e:
                st.error(str(e))

    # --- Google Trends
    st.subheader("Search demand (Google Trends)")
    st.caption("Compare wordings before you pick a title. Values are relative interest, 0–100, not search counts.")
    t1, t2, t3 = st.columns([3, 1, 1])
    trend_terms = t1.text_input("Up to 5 terms, comma separated", value="butter chicken, murgh makhani, chicken makhani")
    tf_label = t2.selectbox("Period", list(trends.TIMEFRAMES), index=1)
    on_youtube = t3.toggle("YouTube search", value=True, help="Off = Google web search")
    if st.button("Compare demand"):
        try:
            with st.spinner("Asking Google Trends…"):
                tr = trends.compare(trend_terms.split(","), geo=region, timeframe=trends.TIMEFRAMES[tf_label],
                                    youtube=on_youtube)
            if tr["over_time"].empty:
                st.info("Not enough search volume for these terms.")
            else:
                best = max(tr["averages"], key=tr["averages"].get)
                st.success(f"Most searched: **{best}** (average {tr['averages'][best]} vs "
                           + ", ".join(f"{k} {v}" for k, v in tr["averages"].items() if k != best) + ")")
                st.line_chart(tr["over_time"])
                if not tr["by_region"].empty:
                    st.caption("By state/region (relative):")
                    st.dataframe(tr["by_region"].head(15), width="stretch")
            first = [t.strip() for t in trend_terms.split(",") if t.strip()][0]
            rq = trends.related_queries(first, geo=region, timeframe=trends.TIMEFRAMES[tf_label], youtube=on_youtube)
            r1, r2 = st.columns(2)
            if rq["top"] is not None:
                r1.caption(f"Top searches related to “{first}”")
                r1.dataframe(rq["top"].head(15), hide_index=True, width="stretch")
            if rq["rising"] is not None:
                r2.caption("Rising fast")
                r2.dataframe(rq["rising"].head(15), hide_index=True, width="stretch")
        except Exception as e:
            st.warning(f"Google Trends didn't answer ({str(e)[:150]}). It rate-limits often, so try again in a minute.")

    # --- Search Console
    st.subheader("Website searches (Search Console)")
    if not analytics_on:
        st.info("Uses the same Google sign-in as YouTube Analytics. Connect it first (README).")
    else:
        try:
            sites = searchconsole.list_sites(ga_token())
        except Exception as e:
            sites = []
            st.warning(f"Couldn't list Search Console sites: {str(e)[:200]}. If you signed in before this "
                       "feature existed, run scripts/get_refresh_token.py again.")
        if sites:
            default_site = site_url if site_url in sites else sites[0]
            sc1, sc2, sc3 = st.columns([2, 2, 1])
            site = sc1.selectbox("Site", sites, index=sites.index(default_site))
            contains = sc2.text_input("Only searches containing (optional)", value="")
            sc_days = sc3.selectbox("Days", [28, 90], key="sc_days")
            if st.button("Fetch website searches"):
                try:
                    end = date.today() - timedelta(days=3)  # Search Console data lags ~2-3 days
                    rows = searchconsole.top_queries(ga_token(), site, end - timedelta(days=sc_days - 1), end,
                                                     contains=contains.strip())
                    if rows:
                        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
                        st.caption("High impressions with a low CTR or position 5–20 = searches worth a "
                                   "matching video. Link the page and the video to each other.")
                    else:
                        st.info("No search data for this period.")
                except Exception as e:
                    st.error(str(e))
        elif analytics_on:
            st.caption("No Search Console sites found for this Google account.")


# ---------------- Track ----------------
with tab_track:
    exps = tracker.list_experiments(db(), channel_key)
    if exps.empty:
        st.info("No experiments for this channel yet. Run an analysis and log it first.")
    else:
        st.dataframe(exps[["id", "change_date", "our_title", "target_title", "change_summary"]],
                     hide_index=True, width="stretch")
        eid = st.selectbox("Experiment", exps["id"].tolist(),
                           format_func=lambda i: f"#{i} · {exps.loc[exps.id == i, 'our_title'].iloc[0][:60]}")
        exp = exps[exps.id == eid].iloc[0]
        st.markdown(
            "**How to export:** YouTube Studio → Analytics → *Advanced mode* → filter to our video → "
            "*Traffic source: Suggested videos* → set the date range → Export → CSV. "
            "Export 14 days **before** the change and 14 days **after** it."
        )
        if analytics_on:
            if st.button("Pull before/after from YouTube Analytics", type="primary"):
                try:
                    cd = date.fromisoformat(str(exp.change_date)[:10])
                    yesterday = date.today() - timedelta(days=1)
                    windows = {"before": (cd - timedelta(days=14), cd - timedelta(days=1)),
                               "after": (cd, min(cd + timedelta(days=13), yesterday))}
                    tok = ga_token()
                    for label, (s0, s1) in windows.items():
                        if s1 < s0:
                            st.info(f"No '{label}' data yet: the window hasn't started.")
                            continue
                        rows = analytics.traffic_detail(tok, ya_ids, exp.our_video_id, "RELATED_VIDEO", s0, s1)
                        tracker.save_snapshot(db(), int(eid), label, tracker.snapshot_from_rows(rows))
                        st.success(f"{label}: {s0} to {s1}, {len(rows)} source videos.")
                except Exception as e:
                    st.error(str(e))
            st.caption("Or upload Studio CSVs instead:")
        u1, u2 = st.columns(2)
        for col, label in ((u1, "before"), (u2, "after")):
            f = col.file_uploader(f"CSV — {label}", type="csv", key=f"{eid}-{label}")
            if f is not None:
                try:
                    df = tracker.parse_studio_csv(f.getvalue())
                    tracker.save_snapshot(db(), int(eid), label, df)
                    col.success(f"Saved {len(df)} source rows ({label}).")
                except Exception as e:
                    col.error(str(e))

        res = tracker.compare(db(), int(eid), exp.target_video_id, exp.target_title)
        if res["has_before"] and res["has_after"]:
            k1, k2, k3 = st.columns(3)
            k1.metric("Views from suggested videos", int(res["after_total_suggested_views"]),
                      delta=f"{res['suggested_views_change_%']}%" if res["suggested_views_change_%"] is not None else None)
            k2.metric("Views from the target video", int(res["after_target_views"]),
                      delta=int(res["after_target_views"] - res["before_target_views"]))
            k3.metric("Source videos sending views", res["after_sources"],
                      delta=res["after_sources"] - res["before_sources"])
            if res["target_now_sending_views"]:
                st.success("🎯 The target video started sending us views after the change.")
            elif res["after_target_present"]:
                st.info("The target was already sending views before the change. Compare the numbers above.")
            else:
                st.warning("The target video isn't sending views yet. Refine and test again.")
        else:
            st.caption("Upload both CSVs to see the result.")

