# Ping Audience Voice (prototype)

Paste a YouTube video link, get a one-page report on what the audience is saying: the headline takeaway, overall sentiment, main themes, questions, requests, complaints, praise, next-video ideas and action items. Every item links back to real example comments.

```
YouTube Data API v3  ──>  comments (up to --max)  ──>  Claude (claude-opus-5-5, structured JSON)  ──>  HTML report
```

## Try it without any keys

```bash
pip install -r requirements.txt
python -m yt_feedback --demo --offline
# -> reports/DEMO0000001.html
```

`--demo` uses 38 made-up comments in `sample/comments.json`; `--offline` also uses the pre-written analysis in `sample/analysis.json`, so nothing calls an API.

## Run it on a real video

1. **YouTube key.** In Google Cloud Console, create a project, enable **YouTube Data API v3**, then go to *APIs & Services > Credentials > Create credentials > API key*. Restrict the key to that API.
2. **Anthropic key.** At console.anthropic.com, go to *Settings > API keys* and create one.
3. Copy `.env.example` to `.env` in this folder and paste both keys there. `.env` is git-ignored; do not paste keys in chat or commit them.
4. Run:

```bash
python -m yt_feedback "https://www.youtube.com/watch?v=VIDEO_ID"
python -m yt_feedback VIDEO_ID --max 1000 --order time --language Hindi --json
```

| Option | What it does |
|---|---|
| `--max N` | Comments to fetch (default 500, includes replies) |
| `--order relevance\|time` | Top comments, or newest first |
| `--no-replies` | Only top-level comments |
| `--language X` | Language the report is written in |
| `--json` | Also save the raw analysis next to the HTML |
| `--demo` | Use the sample comments (still calls Claude unless `--offline`) |

## Whole-channel report: "Brand-ready audience profile"

In the web app, choose **My whole channel**. The creator signs in with the Google account that owns the channel (read-only access to YouTube and YouTube Analytics; the app never sees their password), then clicks **Get my channel report**. The app reads the channel's **latest 20 public videos** and the top comments on each (25/50/100, default 50), plus 90 days of private YouTube Analytics, and Claude turns it into a profile a creator can send to sponsors:

audience snapshot and demographics (age, gender, countries, subscribers vs not, devices), overall sentiment, a video leaderboard by engagement with the mood of each video's comments, audience interests, brands and products viewers mention, sponsor categories that fit (with evidence), a ready-to-send sponsor pitch, brand-safety notes, what works, and next steps. Downloadable as a branded PDF.

Why the latest 20 videos: brands pay for the audience a creator has today, and recent videos show that best. It also keeps each report fast and cheap (about $0.50 of Claude at the default, about 25 YouTube quota units).

**Setup (once):** in Google Cloud, enable *YouTube Analytics API*, set up the OAuth consent screen (External; scopes `youtube.readonly` and `yt-analytics.readonly`; add test users), and create a *Web application* OAuth client whose redirect URI is the app's address. Then add to Streamlit Secrets:

```
GOOGLE_CLIENT_ID = "..."
GOOGLE_CLIENT_SECRET = "..."
GOOGLE_REDIRECT_URI = "https://your-app.streamlit.app"
```

Until Google verifies the app, only listed test users (up to 100) can sign in. Small channels may get no demographics (YouTube hides them below a privacy threshold); the report then says so.

### Stored reports, automatic 30-day refresh, privacy

- **Database (optional, Supabase free tier):** run `db/schema.sql` in Supabase's SQL editor, then add `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` (the *service_role* key) to Streamlit Secrets. Tables: `channel_reports` (full reports, deleted after 30 days unless refreshed), `creators` (opted-in channels with an encrypted Google refresh key), `report_trends` (Ping's own scores per report, the monthly history). Brand-facing fields are built in one place, `brand_card()` in `yt_feedback/storage.py`, and stored as one JSON column, so they can change without a database change.
- **Automatic refresh:** add `TOKEN_KEY` (make one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`) to Streamlit Secrets *and* GitHub repository secrets, together with `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `ANTHROPIC_API_KEY`. `.github/workflows/refresh-reports.yml` runs `scripts/refresh_reports.py` daily; it rebuilds reports 28+ days old, and deletes a creator's data if their access is gone. While the Google app is in Testing mode, refresh keys expire after 7 days, so refreshes only work after Google verification.
- **Privacy:** `PRIVACY.md`, shown publicly at `?page=privacy` (no password). Set `PRIVACY_POLICY_URL` if you host it elsewhere (Google's review needs it on a domain you own). Follows YouTube API policies: 30-day refresh-or-delete, deletion on request, links to YouTube ToS and Google Privacy Policy.

Files: `yt_feedback/google_auth.py` (OAuth web flow with a signed state, no extra libraries), `yt_feedback/channel.py` (channel, videos, comments, Analytics), `yt_feedback/channel_analyze.py` (prompt + schema), `yt_feedback/channel_report.py` / `channel_pdf.py` (HTML and PDF), `sample/channel*.json` (made-up demo), `tests/test_channel_offline.py`.

## Paywall and real running costs

- **Paywall (Razorpay monthly plan):** when `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` are in Secrets, the channel report is paid. Each channel gets `FREE_PREVIEWS_PER_MONTH` (default 1) free previews per 30 days (headline, mood, niche, top 3 interests, no downloads). The monthly plan, `MONTHLY_PRICE_INR` (default ₹499) a month, includes `REPORTS_PER_MONTH` (default 4) full reports with PDF. It is a Razorpay Subscription (UPI AutoPay, cards, netbanking e-mandate), renewed automatically until the creator cancels in the app (cancel takes effect at the end of the paid month). The app makes the Razorpay plan itself for the current price (a new price makes a new plan; existing subscribers keep theirs). No webhook is needed: the app asks Razorpay for the subscription's status at sign-in and every few seconds while the creator signs up in the other tab. A failed renewal ("pending") keeps access while Razorpay retries. Creators don't need `APP_PASSWORD`; the one-video tool still does. `PAYWALL = "off"` turns it off. Step-by-step setup: [SETUP_PAYMENTS.md](SETUP_PAYMENTS.md).
- **Cost log:** every report (channel, monthly refresh, one video) writes a row to `report_costs` with the real Claude tokens and dollar cost and the YouTube units used. The team page `?page=costs` (asks for `APP_PASSWORD`) shows the average cost per channel report and what's left from each sale. Prices per model are in `yt_feedback/costs.py`.

## Costs and limits (estimates)

- **YouTube:** free quota is 10,000 units/day. Each page of 100 comment threads costs 1 unit, so 500 comments is about 6 units. Quota is not the bottleneck for one creator.
- **Claude:** at $4 / $20 per million input/output tokens, 500 comments is roughly 20–30k input tokens plus a few thousand output, around **$0.15–0.30 per report**. A real run prints actual token counts in the report footer.
- The public API only returns up to the replies YouTube includes inline (about 5 per thread); full reply chains would need extra calls.

## Files

- `yt_feedback/youtube.py` – URL parsing, video info, paginated comment fetch, friendly errors (comments disabled, quota used up).
- `yt_feedback/analyze.py` – prompt + Pydantic schema; one Claude call returns validated JSON. Comment text is treated as untrusted data (the prompt says never to follow instructions in comments). Server-side model fallback is enabled in case of a refusal.
- `yt_feedback/report.py` – self-contained HTML report, light and dark mode.
- `tests/test_offline.py` – mocked YouTube and Claude calls; run `python tests/test_offline.py`.

## Prototype guesses to revisit

- One Claude call per video. Fine up to a few thousand comments; very large videos would need chunking.
- Effort is `medium` for cost; raise to `high` in `analyze.py` if the themes feel shallow.
- Percentages and mention counts are the model's estimates, not exact counts.

