# PING Intel — integrated internal staging suite

This separate project combines the current four PING Streamlit app codebases, not URL launchers. Run one entrypoint, navigate between the tools in the sidebar, and retain the existing tool-specific authentication and roles. The original repositories and deployed applications are not changed.

## Deployment (private/internal only)
1. Create a new private Streamlit Community Cloud app from this repository, branch `main`, entrypoint `app.py`, Python 3.12.
2. Copy the **structure** in `.streamlit/secrets.toml.example` into the new app’s Advanced settings > Secrets. Fill a new strong `[suite].team_password` (at least 12 characters), then add the staging API credentials. Do not commit populated secrets. Shared YouTube, Anthropic and Gemini keys live under `[shared]`.
3. Use independent test credentials, OAuth client(s), encryption keys and storage. Never connect staging to production databases, payment credentials or live email systems. Audience Voice billing is disabled in this pilot. Both app-level logins and the shared team gate are retained.
4. In Google Cloud Console register the **exact** new OAuth redirect URLs: `https://YOUR-STAGING-SITE.streamlit.app/audience-voice` and `https://YOUR-STAGING-SITE.streamlit.app/ping-pitch`. Set audience’s `GOOGLE_REDIRECT_URI` and pitch’s `APP_BASE_URL` to those values. Existing production redirect URIs should remain unchanged. Test OAuth callbacks using staging test channels before enabling actual creator use. If redirects restart the Streamlit session, you may need to re-enter the suite password before the OAuth code expires.
5. Verify the new app stays private, test report generation and permissions with dedicated test channels, then plan creator rollout.

## Source structure
- `app.py`: dashboard, shared team gate, native Streamlit navigation.
- `tools/audience/`: Audience Voice reports, creator Google OAuth, existing report engines and sample data.
- `tools/reupload/`: Reupload Finder search, matching, manual copy review and existing sample scans.
- `tools/matcher/`: Suggested Feed Matcher, internal analytics and experiment tracking.
- `tools/pitch/`: PING Pitch / Channel Connect, Google OAuth, brand pitch and channel diagnosis PDFs.
- `suite_config.py`: namespaced tool configuration.
- `tests/test_suite_smoke.py`: app navigation and login smoke tests.

## Security and current scope
This is not a public, multi-tenant SaaS yet. Suggested Feed Matcher was built for internal channel analytics and stored shared channel profiles. A mandatory team password gates every page; app-specific `authed` session flags were separated to prevent one tool's login from unlocking Pitch team administration. Configured API keys are no longer pre-filled in Suggested Feed Matcher browser widgets. Public creator rollout requires per-user identity, channel-level authorization, encrypted tenant-specific token storage, durable database and report ownership, rate limiting, audit logging, billing and deletion/retention workflows. Do not remove the existing Google OAuth or role checks. The local SQLite storage used in legacy tools is not durable storage on Community Cloud. 

## Run locally
```sh
python -m pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
# Edit secrets.toml locally; never commit it.
streamlit run app.py
python -m pytest -q tests/test_suite_smoke.py
```

The smoke tests use fake credentials, not live API calls. Full live OAuth, analytics, payment and email workflows are not verified. Original upstream tests and documentation are retained for reference; they may require standalone app config or adaptation to the suite. 
