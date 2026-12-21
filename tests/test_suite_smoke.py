from pathlib import Path
APP = Path(__file__).resolve().parent.parent / "app.py"
from streamlit.testing.v1 import AppTest
from cryptography.fernet import Fernet

PASSWORD = "local-test-only-123456"
PAGES = ["tools/audience/app.py","tools/reupload/app.py","tools/matcher/app.py","tools/pitch/app.py"]

def setup():
    at = AppTest.from_file(APP, default_timeout=30)
    at.secrets["suite"] = {"team_password": PASSWORD}
    at.secrets["pitch"] = {
        "APP_BASE_URL": "https://example.invalid/ping-pitch",
        "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "TEAM_PASSWORD": "local-test-team-123456",
        "google": {"client_id": "test", "client_secret": "test"},
        "DB_PATH": "ping_intel_test.db",
    }
    return at

def test_fail_closed():
    at = AppTest.from_file(APP).run()
    assert not at.exception
    assert any("not configured" in e.value for e in at.error)

def test_no_unauthorized_tool_access():
    at = setup().run()
    for path in PAGES:
        at.switch_page(path).run()
        assert not at.exception
        assert any(x.label == "Team password" for x in at.text_input)
        assert "_intel_team_unlocked" not in at.session_state

def test_navigation():
    at = setup().run()
    at.text_input[0].input("wrong-password")
    at.button[0].click().run()
    assert any("Incorrect password" in e.value for e in at.error)
    at.text_input[0].input(PASSWORD)
    at.button[0].click().run()
    assert {x.value for x in at.subheader} >= {"Audience Voice Notes","Reupload Finder","Suggested Feed Matcher","PING Pitch"}
    for path in PAGES:
        at.switch_page(path).run()
        assert not at.exception, (path, [x.message for x in at.exception])
    next(b for b in at.button if b.label == "Sign out").click().run()
    assert any(x.label == "Team password" for x in at.text_input)
