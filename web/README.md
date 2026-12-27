# PING Intel web app

The website version of the suite, made to sit with mcn.pingnetwork.in. It is not Streamlit. It reuses the engines in `tools/`; the Streamlit suite (`app.py`) still works and is separate.

| Tool | Uses |
|---|---|
| PING Pitch, Channel Diagnosis | `tools/pitch` (report, prompts, storage) |
| Audience Voice Notes | `tools/audience/yt_feedback` |
| Suggested Feed Matcher | `tools/matcher/sfm` |
| Reupload Finder | `tools/reupload/reupload_finder` |

## Put it live

mcn.pingnetwork.in is WordPress, which can't run Python. The app needs a small server of its own (1 to 2 GB RAM, with a disk that is kept between restarts). Two ways to join them:

- **Recommended: `intel.pingnetwork.in`**, like `kaaching.pingnetwork.in`. Add a DNS record for the server, then add a menu link in WordPress.
- **`mcn.pingnetwork.in/intel`**: the WordPress web server forwards `/intel/` to this app. Set `BASE_URL=https://mcn.pingnetwork.in/intel`. Example for nginx: `location /intel/ { proxy_pass http://APP_SERVER:8000; proxy_set_header Host $host; client_max_body_size 5m; }`

Steps:

1. `cp web/.env.example web/.env` and fill it in on the server.
2. `docker build -f web/Dockerfile -t ping-intel .`
3. `docker run -d --restart unless-stopped --env-file web/.env -v ping_intel_data:/data -p 127.0.0.1:8000:8000 ping-intel`
4. Put HTTPS in front (nginx or Caddy) for the address in `BASE_URL`. Sign-in cookies only work over HTTPS.
5. In Google Cloud, open the OAuth client and add the redirect address `BASE_URL/oauth/callback`. Enable YouTube Data API v3, YouTube Analytics API and YouTube Reporting API.
6. Sign in as an admin, open **Admin**, press **Test YouTube and Claude keys**, and set the monthly limits.
7. Back up the `/data` volume and `TOKEN_ENCRYPTION_KEY`. Without that key, connected channels must be connected again.

Until Google verifies the OAuth app, channel owners see an "unverified app" warning and Google limits it to 100 people in total.

## Rules built in

- Ping team: Google accounts in the `TEAM_DOMAIN` Workspace. Creators: only invited emails, unless an admin opens it to everyone.
- Admins can press **Creator view** to see and use the suite exactly as a creator does, with a creator's limits. The server applies the creator's rules while it is on.
- Monthly limits per person and tool, changed on the Admin page. Failed runs aren't counted. Admins have no limit.
- Each person sees only their own reports. Connected channels are visible to the whole Ping team; a creator sees only their own.
- When a creator downloads a PDF or CSV, an admin-only copy is kept under Admin, Creator reports. The page tells the creator above the button; without that line (`told=1`) no copy is made. To also keep them in Google Drive, set up `web/drive_copy.gs` (steps below). Copies are deleted `RETENTION_DAYS` after the report was made, when the channel is removed, or by an admin. Get legal advice on whether private analytics need explicit consent before opening this to real creators, and add it to the privacy policy.
- Reports are deleted after `RETENTION_DAYS`. YouTube's API policy limits how long its data may be stored without refreshing, so check it before raising this.
- Channel access is view-only and stored encrypted. Removing a channel also revokes it with Google.

## Not moved over yet

Google Trends, Search Console and automatic before/after analytics (Feed Matcher); the Studio "new, casual and regular viewers" upload and choosing report sections (Pitch); Razorpay plans (Audience Voice). They still work in the old tools.

## Develop

```
pip install -r web/requirements.txt pytest httpx
DEV_LOGIN=1 uvicorn web.server.main:app --reload     # http://localhost:8000, no Google needed on your own machine
python -m pytest web/tests                            # fake Google, YouTube and AI
python web/make_samples.py                            # rebuild the sample reports
python web/make_preview.py                            # one-file preview with sample data
```

## Streamlit version for showing the Director

`director/streamlit_app.py` runs this same app inside Streamlit. On share.streamlit.io create an app from this repo, branch `web-suite`, main file `director/streamlit_app.py`, Python 3.13, with these Secrets:

```toml
YOUTUBE_API_KEY = ""
ANTHROPIC_API_KEY = ""
ADMIN_EMAILS = "you@gmail.com"          # commas between several
INVITED_EMAILS = "someone@gmail.com"    # who else may sign in
# ACCESS = "open"                       # or let any Google account in, with creator limits
# EMAIL_LIMITS = "a@x.com:audience=10,diagnosis=2"   # runs a month for single people; the Admin page writes this line for you
# DEMO_PASSWORD = ""                    # optional shared backup password, signs in as admin
# RAZORPAY_KEY_ID = "rzp_test_..."      # optional, lets creators buy an extra run. Test keys only here
# RAZORPAY_KEY_SECRET = ""
# RUN_PRICES = "audience=75,audience_channel=100,diagnosis=250,pitch=1000,pitch_white=1200,fit=100"   # rupees, these are the defaults

[auth]
redirect_uri = "https://YOUR-APP.streamlit.app/oauth2callback"
cookie_secret = "a long random text"
client_id = ""
client_secret = ""
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

In the Google Cloud OAuth client add two redirect addresses: `https://YOUR-APP.streamlit.app/oauth2callback` (signing in) and `https://YOUR-APP.streamlit.app` (connecting channels). Reports, usage counts, Admin page changes and connected channels are lost when Streamlit restarts the app, so this is for demos only.

## Google Drive copies of creator reports

1. Signed in as the Ping account that should own the files, open script.google.com, New project, and paste `web/drive_copy.gs`.
2. Services, add **Drive API**. This lets it delete for good instead of using the bin.
3. Choose `setup`, press Run, and allow access. The log shows the folder and `DRIVE_COPY_KEY`.
4. Deploy, New deployment, Web app. Execute as **Me**, access **Anyone**. Copy the address that ends in `/exec`.
5. Put both in the server's settings or Streamlit Secrets (above the first `[section]`): `DRIVE_COPY_URL` and `DRIVE_COPY_KEY`. Restart, then press Test the keys on the Admin page.

"Anyone" only means the app can reach it without a Google sign-in; requests without the key are refused. The script deletes copies 30 days after the report was made, every night, even if the app is off.

## The brand fit check

`tools/pitch/fit.py` decides whether a channel suits a brand, with code only. Weights, limits and the verdict rules are at the top of that file and in `decide()`. A brand pitch opens only from a finished check that said Strong fit or Possible fit (`passed_fit` in `web/server/main.py`), so nobody pays for a pitch after a no. A check costs YouTube quota but no AI. The Admin page shows what checks and pitches really spent on Claude (`tools/engine/meter.py`).

Known gaps: words are matched as written, so topics in another language must be typed in; the paid promotion label only exists where the creator set it; strikes and disputes are what the person says; views by country, age and gender include people reached by ads.

## Brand suggestions

`web/static/brands.js` holds the brands that the fit check suggests, one line each: name, what it sells, word lists, 18+ kind, other names. Add a brand by adding a line. When it knows fewer than three matches, `web/server/brands.py` asks Wikidata (free, no key; the server needs to reach www.wikidata.org). Typing any other brand by hand always works.

Creators and the Ping team can ask for a missing brand with its website. `BRAND_REQUESTS=0` closes this for creators. An admin checks it on the Admin page; an approved brand joins the suggestions for everyone at once. Requests and added brands live in the database, so on Streamlit they are lost at a restart: use Copy the added brands and put them into `brands.js`.

## The check before a report is released

`tools/pitch/verify.py` (rules) and `web/server/engines/check.py` (the other tools) compare the AI's text with the data it came from, have wrong lines corrected, check again and take out what still fails. It costs one to three extra Claude calls per report. `INFO` logs under `ping_intel` say why a line was removed: if the same reason keeps coming back, turn it into a rule there and add a test. Known gaps: a percentage that is real but belongs to another video, "about how many comments" counts (the AI's estimate), and whether advice is good advice.
