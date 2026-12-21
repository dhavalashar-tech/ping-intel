# Suggested Feed Matcher (v0.4)

Ping Network internal tool for any channel Ping optimises (IFN, Dr Ramdasi and others). It checks whether our video shows up in a target video's suggested feed. It finds the topic and packaging gaps, suggests edits, and tracks whether the target starts sending us views.

## Setup (about 10 minutes)

1. Install Python 3.10 or newer.
2. In this folder, run:
   ```
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   source .venv/bin/activate     # Mac
   pip install -r requirements.txt
   ```
3. Get the keys:
   - **YouTube Data API key**: Google Cloud Console → new project → enable "YouTube Data API v3" → Credentials → API key.
   - **Anthropic API key**: console.anthropic.com → API keys.
4. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and paste both keys in. You can also paste them into the app's sidebar.
5. Run:
   ```
   streamlit run app.py
   ```
   It opens at http://localhost:8501.

## Channels

Add one `[channels.<name>]` block per channel in your secrets (see `.streamlit/secrets.toml.example`). Then pick the channel in the sidebar under **Working on**. Experiments and rank history are kept separately for each channel. To try a channel that isn't set up yet, choose **Other channel…** and type its handle.

YouTube Analytics access works per channel:

- **Channels linked to Ping's CMS:** a single sign-in with the CMS account covers all of them. Set `analytics_ids = "contentOwner==<CMS id>"`.
- **Channels outside the CMS:** the channel owner adds your Google account as a manager. You then run `get_refresh_token.py` once, choose that channel at sign-in, and put the token in that channel's `refresh_token`.

The AI also follows health-content rules: no cure claims or fear hooks, in line with NMC guidelines for doctors.

## Using it

**1 · Analyse**

1. Paste our IFN video link and the target video link.
2. Click **Run analysis**.

The tool shows:

- whether our video, or any IFN video, already appears in the target's suggested feed
- the two videos side by side (title, length, chapters, tags and more)
- what YouTube suggests next to the target, and what those videos have in common
- topic gaps: terms the target and its neighbours use that we don't
- **what viewers say:** the most-used words and most-liked questions in the comments on both videos, and words the target's viewers use that ours don't
- AI-recommended titles, description, chapters, tags, thumbnail ideas and end-screen plan, from **Claude, Gemini or both** side by side

Then log the experiment once the changes are live.

**2 · Search rank**

1. In the sidebar, add our channel handle (e.g. `@indiafoodnetwork`).
2. Use the three sections of this tab:
   - **Keyword ideas** shows what people type into YouTube search (autocomplete). It's free.
   - **Rank check** shows where IFN appears for up to 30 keywords. Choose *Live search page* (free) or *Data API* (100 units per keyword). Results are saved, so you can watch the rank move over time.
   - **Real search terms** shows the actual searches that brought viewers to a video or to the channel. It needs YouTube Analytics (below).

   - **Search demand (Google Trends)** compares up to 5 wordings ("butter chicken" or "murgh makhani") on YouTube or Google search, by state, with related and rising searches. Google rate-limits it, so retry after a minute if it fails.
   - **Website searches (Search Console)** shows the Google searches bringing people to the channel's website, with clicks, impressions and position. It uses the same Google sign-in as Analytics.

Quickest wins: searches that already bring views, but where we rank low.

**3 · Track experiments**

1. In YouTube Studio, go to Analytics → Advanced mode.
2. Filter to our video and choose Traffic source: Suggested videos.
3. Export a CSV for the 14 days **before** the change and another for the 14 days **after** it.
4. Upload both CSVs. The tool shows whether the target video started sending us views.

With YouTube Analytics connected, click **Pull before/after** instead. The tool fetches the 14 days on either side of the change date automatically.

## APIs used

| API | Key needed | Cost |
| --- | --- | --- |
| YouTube Data API v3 (details, comments, search) | `YOUTUBE_API_KEY` | free, 10,000 units/day |
| YouTube Analytics API | Google sign-in (below) | free |
| Search Console API | same Google sign-in | free |
| Google Trends (pytrends, unofficial) | none | free, rate-limited |
| YouTube autocomplete + transcripts | none | free |
| Claude (Anthropic) | `ANTHROPIC_API_KEY` | paid per use |
| Gemini (Google AI) | `GEMINI_API_KEY` from aistudio.google.com | free tier, then paid |

## YouTube Analytics + Search Console (optional, recommended)

This unlocks the real search terms and the automatic before/after pull. Set it up once:

1. In Google Cloud Console, use the same project as your YouTube key. Open APIs & Services → Library and enable **YouTube Analytics API** and **Google Search Console API**.
2. Open the OAuth consent screen, choose External, and add your Google account as a Test user.
3. Open Credentials → Create credentials → OAuth client ID → **Desktop app**. Download the JSON and save it as `scripts/client_secret.json`.
4. On your laptop, run:
   ```
   pip install google-auth-oauthlib
   python scripts/get_refresh_token.py
   ```
   Sign in with the Google account that manages IFN, or Ping's CMS.
5. Paste the printed lines into your secrets. Use `YT_ANALYTICS_IDS = "channel==MINE"` for a channel you manage directly, or `"contentOwner==<CMS id>"` for the CMS.

Never commit `client_secret.json`, because it's in `.gitignore`.

## Good to know

- The feed check reads YouTube's public, logged-out watch page; no official API exists for this. Keep runs low (3 per target), use it internally, and expect occasional breakage if YouTube changes its page layout. The app shows an error if it can't read the feed.
- The logged-out feed is a general picture. Each signed-in viewer sees their own personalised feed, so the Studio traffic data in tab 2 is the real proof.
- The guardrail flags any AI suggestion that names another creator or channel. Never put competitor names in our metadata.
- Data API quota: one analysis uses about 3–5 units, and one API rank check uses 100 units per keyword. The free limit is 10,000 units a day.
- Ranks from the live page are logged-out and general. Signed-in viewers see personalised results.

## Files

- `app.py`: the Streamlit app
- `sfm/youtube.py`: video IDs, metadata, transcripts
- `sfm/feed.py`: Feed Observer
- `sfm/analysis.py`: Gap Analyser
- `sfm/ai.py`: Recommendation Engine (Claude) and guardrail
- `sfm/search.py`: keyword ideas and rank checks
- `sfm/analytics.py`: YouTube Analytics API
- `sfm/tracker.py`: Experiment Tracker and rank history (SQLite)
- `scripts/get_refresh_token.py`: one-time Google sign-in for Analytics
- `tests/`: run with `python -m pytest`

## Next (v1)

- Move storage to Google Sheets, so it survives Streamlit Cloud restarts
- Schedule the feed check daily for active experiments
- Target Picker, Reverse Match and Gap Spotter modes

