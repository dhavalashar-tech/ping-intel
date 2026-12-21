# Ping Pitch

An internal Ping Network tool. The team enters a **YouTube channel ID + the channel owner's email**. The owner gets a link,
signs in with Google and approves **read-only** access. After that, the team can see the channel's analytics at any time,
without asking the owner again.

This is a **working prototype** (Python + Streamlit). The developer can either deploy it as is, or treat it as the spec
and rebuild the same flow inside **Kaaching**, reusing Kaaching's verified Google OAuth app.

---

## 1. How it works

```
Team member                     Tool                              Channel owner                 Google
-----------                     ----                              -------------                 ------
Add channel ID + owner email ─► save channel (status: pending)
                                create invite token (7 days, single use)
                                show link / email it ───────────► opens /?invite=TOKEN
                                                                  clicks "Continue with Google" ─► consent screen
                                                                                                  (picks account + channel,
                                                                                                   ticks boxes, Allow)
                                ◄──────────────────────────────── redirect /?code=…&state=TOKEN ◄┘
                                exchange code → refresh token
                                channels.list(mine=true)
                                approved channel == entered ID?
                                  NO  → revoke token, ask to retry with the right account
                                  YES → encrypt + store refresh token, status: connected
Open channel → dashboard ◄───── YouTube Analytics API (channel==MINE), refreshed with stored token
```

**The checks built in:**
- The invite token is the OAuth `state`. A callback is accepted only for a valid, unused, unexpired invite.
- The channel the owner approves must match the channel ID the team entered. If it doesn't match, the token is revoked immediately and nothing is stored.
- If the owner unticks a required permission, the connection is rejected and the owner is asked to retry.
- Refresh tokens are encrypted at rest (Fernet / AES-128-CBC + HMAC).
- If the owner later removes access, the next data load gets `invalid_grant`. The tool then marks the channel **Access removed**.
- When a channel is removed from the tool, its token is revoked with Google.

## 2. Data the team sees

| Section | API call (YouTube Analytics v2, `ids=channel==MINE`) |
|---|---|
| Lifetime subs / views / videos | Data API v3 `channels.list(part=statistics, mine=true)` |
| Period KPIs | `views, estimatedMinutesWatched, averageViewDuration, subscribersGained, subscribersLost, likes, comments, shares` |
| Daily trend | same metrics, `dimensions=day` |
| Top 25 videos | `dimensions=video, sort=-views` + `videos.list` for titles |
| Traffic sources | `dimensions=insightTrafficSourceType` |
| Top countries | `dimensions=country` |
| Age & gender | `viewerPercentage`, `dimensions=ageGroup,gender` |
| Revenue (optional) | `estimatedRevenue, estimatedAdRevenue, cpm, playbackBasedCpm, monetizedPlaybacks` |

The daily data and the top videos can be downloaded as CSV. Results are cached for 1 hour per channel and date range.
There is also a "Refresh data" button.

## 3. Google OAuth scopes requested

| Scope | Why | Required |
|---|---|---|
| `openid`, `userinfo.email` | record which Google account approved (audit) | yes |
| `youtube.readonly` | identify the channel, lifetime stats, video titles | yes |
| `yt-analytics.readonly` | analytics reports | yes |
| `yt-analytics-monetary.readonly` | revenue | only if "Also ask for revenue data" is ticked |

> ⚠️ **Check against Kaaching's verification.** A verified app may use only the scopes that Google verified. If
> Kaaching was verified without `yt-analytics.readonly` or `yt-analytics-monetary.readonly`, adding them needs a
> verification update in Google Cloud Console → OAuth consent screen. Until then, owners will see the
> "unverified app" warning for those scopes.

## 4. Setup (developer)

### 4a. Google Cloud (Kaaching's project)
1. Go to **APIs & Services → Library** and make sure **YouTube Data API v3** and **YouTube Analytics API** are enabled.
2. Go to **Credentials** and open Kaaching's OAuth client. It must be of type **Web application**. Add an
   **Authorized redirect URI** that exactly matches `APP_BASE_URL` + `/`, e.g. `https://connect.pingnetwork.in/`.
3. Go to **OAuth consent screen → Authorized domains**. The app's domain must be listed there. Host it on a
   `pingnetwork.in` subdomain (recommended). A `*.streamlit.app` URL would need a new authorized domain and may trigger re-review.
4. Confirm the scopes in section 3 are on the consent screen's verified list.

### 4b. Run locally
```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # fill in values
streamlit run app.py
```
To test locally, add `http://localhost:8501/` as a redirect URI and set `APP_BASE_URL = "http://localhost:8501"`.

### 4c. Deploy
- The app **must be publicly reachable**, because channel owners open it without a Ping login. Team screens are
  protected by `TEAM_PASSWORD`.
- On Streamlit Community Cloud, the app must be set to **public**. Private apps put a Streamlit login wall in front
  of owners and can drop the `?code=` parameter.
- For production, host it on a custom domain (Cloud Run, Render, a VM, or Streamlit behind `connect.pingnetwork.in`).

## 5. What to change for production

| Prototype | Production |
|---|---|
| SQLite file (`ping_connect.db`) | Postgres / Supabase. Streamlit Cloud's disk is wiped on redeploy, **which would lose every connection**. `db.py` has a small function set to re-implement. |
| One shared `TEAM_PASSWORD` | Google Workspace sign-in limited to `@pingnetwork.in` (Streamlit `st.login` or Kaaching's existing auth), plus a per-user "added by" |
| Data pulled live, cached 1 hour | Nightly job that stores daily stats per channel, so history builds up and pages load instantly |
| Encryption key in secrets | Cloud KMS / secret manager. Back up the key, because losing it loses all connections |
| No audit log | Log who opened which channel's data, and when |
| Email via mailto / optional SMTP | Send from a shared Ping mailbox with branded HTML; reminder after 3 days if still pending |

**Quota:** the YouTube Data API default is 10,000 units/day. `channels.list` and `videos.list` cost 1 unit each. The
Analytics API has its own, larger quota. A full dashboard load uses about 3 Data-API units, so this is not a concern at Ping's scale.

**Policy:** to stay within YouTube API Services Terms, show owners what is collected (the landing page does this),
honour revocation, keep the privacy policy URL on the consent screen current, and don't keep data longer than needed.
If you add the nightly stored-stats job, check the current data-storage and deletion rules in the YouTube API
Services Developer Policies. Among other things, stored data must be deleted when an owner revokes access.

## 6. Rebuilding inside Kaaching instead
Kaaching already has the Google sign-in, verified client and token storage. Inside Kaaching, the new pieces are:
1. A table `channel_invites(token, channel_id, owner_email, include_revenue, expires_at, used_at)`.
2. A team screen: add channel ID + owner email → create invite → copy / email the link.
3. An owner landing page `/connect?invite=TOKEN` → Kaaching's existing OAuth start, with `state=TOKEN` and `login_hint=owner_email`.
4. In Kaaching's OAuth callback: if `state` is an invite token, run the **channel-match check** (section 1) and link the stored token to that invite's channel.
5. A team dashboard reading the reports in section 2.

## 7. Files
| File | What it does |
|---|---|
| `app.py` | Streamlit UI and routing (`?invite=` owner page, `?code=&state=` callback, team dashboard) |
| `google_oauth.py` | Auth URL, code exchange, revoke, credential builder |
| `youtube_data.py` | Data API + Analytics API calls |
| `db.py` | SQLite storage + token encryption |
| `.streamlit/secrets.toml.example` | All settings |

## Self-serve creators (`/?connect`)

Any creator can connect their own channel without an invite:

1. `https://<app>/?connect` shows the public page with **Continue with Google**.
2. The OAuth `state` is a signed, 1-hour token (`self.<nonce>.<ts>.<hmac>`, signed with `TOKEN_ENCRYPTION_KEY`),
   so no database row is needed and forged links are rejected.
3. After Google redirects back, every channel on the chosen account is saved as connected
   (`added_by = "Self sign-up"`; team-added details are kept if the channel already exists).
4. The creator lands on their own dashboard (same `dashboard()` as the team, limited to their channel(s)),
   with Sign out and **Disconnect and delete my data** (revokes the Google token and deletes the row).
   Signing in again uses the same button.
5. Self-serve sign-ups don't ask for the revenue scope.
6. AI analyses (Audience Voice, USP, last-10 decoding) are capped per channel per day for creators:
   `CREATOR_AI_DAILY_LIMIT` in Secrets (default 6). The team is not capped. Usage is in the `ai_usage` table.

Every self sign-up uses one of the unverified app's 100 lifetime Google user seats until the app is verified.

## Impressions & click-through rate (`reach.py`)

Thumbnail impressions and CTR come from the **YouTube Reporting API** (report type `channel_reach_basic_a1`).
Enable **YouTube Reporting API** in the Google Cloud project (same project as the OAuth client). The first time a
channel's dashboard is opened, the tool creates the reach-report job for that channel; YouTube then writes one file
per day (first files usually within 1-2 days). The tool downloads and sums them for the selected date range.
The live Analytics API is tried first in case it supports `videoThumbnailImpressions` for the project.

