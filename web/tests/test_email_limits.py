"""Limits for single people: they win over the normal ones, for that person only."""
import pytest

from web.tests.test_web import H, server, signed_in  # noqa: F401  first: it sets the test settings
from web.server import main, store
from web.server import settings as S


@pytest.fixture(autouse=True)
def clean(server):  # noqa: F811
    store.set_setting("email_limits", {})
    store.set_setting("limits", {})
    store.set_setting("access", {"mode": "open", "invited": []})
    yield
    store.set_setting("email_limits", {})
    store.set_setting("access", {"mode": "team", "invited": []})


def save(c, people):
    signed_in(c, "boss@pingnetwork.in")
    return c.put("/intel/api/admin/email-limits", json={"people": people}, headers=H)


def limit(c, email, tool, hd="", **head):
    signed_in(c, email, hd)
    return c.get("/intel/api/me", headers=head).json()["usage"][tool]["limit"]


def test_one_person_gets_their_own_limit(server):  # noqa: F811
    r = save(server, {" Vip@Gmail.com ": {"audience": 10, "diagnosis": 0}, "staff@pingnetwork.in": {"pitch": 2}, "boss@pingnetwork.in": {"pitch": 1}})
    assert r.status_code == 200, r.text
    assert {p["email"]: p["role"] for p in r.json()["people"]} == {"vip@gmail.com": "creator", "staff@pingnetwork.in": "team", "boss@pingnetwork.in": "admin"}
    normal = S.DEFAULT_LIMITS["creator"]
    assert limit(server, "vip@gmail.com", "audience") == 10 and limit(server, "vip@gmail.com", "diagnosis") == 0
    assert limit(server, "vip@gmail.com", "pitch") == normal["pitch"] and limit(server, "other@gmail.com", "audience") == normal["audience"]
    assert limit(server, "staff@pingnetwork.in", "pitch", "pingnetwork.in") == 2
    assert limit(server, "boss@pingnetwork.in", "pitch", "pingnetwork.in") is None                       # an admin is never limited
    assert limit(server, "boss@pingnetwork.in", "pitch", "pingnetwork.in", **{"x-view-as": "creator"}) == normal["pitch"]


def test_the_limit_really_stops_a_run(server):  # noqa: F811
    save(server, {"vip@gmail.com": {"ranks": 2}})
    u = {"email": "vip@gmail.com", "role": "creator"}
    for n in range(2):
        store.start_job(u["email"], "matcher", str(n), main.limit_for(u, "ranks"), "ranks")
    with pytest.raises(store.LimitReached):
        store.start_job(u["email"], "matcher", "3", main.limit_for(u, "ranks"), "ranks")
    assert next(p for p in save(server, {"vip@gmail.com": {"ranks": 3}}).json()["people"])["used"]["ranks"] == 2
    store.start_job(u["email"], "matcher", "3", main.limit_for(u, "ranks"), "ranks")                      # raised in the middle of the month


@pytest.mark.parametrize("people", [{"nobody": {"pitch": 1}}, {"a@x.com": {"pitch": -1}}, {"a@x.com": {}}, {"a@x.com": {"other": 1}}, {"a@x.com": {"pitch": 1}, "A@x.com": {"pitch": 2}}, {"a@x.com;b@x.com": {"pitch": 1}}])
def test_a_wrong_list_changes_nothing(server, people):  # noqa: F811
    save(server, {"ok@x.com": {"pitch": 4}})
    assert save(server, people).status_code >= 400 and store.email_limits() == {"ok@x.com": {"pitch": 4}}


def test_only_admins_change_them(server):  # noqa: F811
    for email, hd in (("staff@pingnetwork.in", "pingnetwork.in"), ("c@gmail.com", "")):
        signed_in(server, email, hd)
        assert server.put("/intel/api/admin/email-limits", json={"people": {"c@gmail.com": {"pitch": 99}}}, headers=H).status_code == 403


def test_the_line_in_the_settings_is_read_back():
    assert S.email_limits(" A@x.com:audience=10,diagnosis=0 ; b@x.com:fit=3;") == {"a@x.com": {"audience": 10, "diagnosis": 0}, "b@x.com": {"fit": 3}}
    assert S.email_limits("") == {} and S.email_limits("junk;a@x.com:audience=x,other=3,pitch=-1") == {}
