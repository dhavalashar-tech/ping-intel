"""Version 2: the public page's free runs and prices come from the same place as the real limits, and creators see the tools by their new names."""
from pathlib import Path

from web.tests.test_web import H, server, signed_in  # noqa: F401  first: it sets the test settings
from web.server import settings as S
from web.server import store


def test_the_home_page_never_promises_something_else(server):  # noqa: F811
    server.cookies.clear()
    me = server.get("/intel/api/me").json()
    assert me["user"] is None and me["offer"]["free"] == store.limits()["creator"] and me["offer"]["open"] is (store.access()["mode"] == "open")
    signed_in(server, "boss@pingnetwork.in", "pingnetwork.in")
    assert "offer" not in server.get("/intel/api/me").json()


def test_one_name_per_tool_everywhere():
    app = (Path(S.__file__).parents[1] / "static" / "app.js").read_text(encoding="utf-8")
    assert all(f"name: '{n}'" in app for n in S.TOOLS.values())
    old = ("PING Intel", "Channel Diagnosis", "Audience Voice", "Feed Matcher", "Media Kit", "Check-up")
    assert not [o for o in old if o in app or any(o in x for x in S.SOLD.values())]


def test_the_home_page_has_every_tool_and_no_prices_of_its_own():
    app = (Path(S.__file__).parents[1] / "static" / "app.js").read_text(encoding="utf-8")
    front = app[app.index("const FRONT = {"):app.index("function accessNote()")]
    assert all(f"\n  {t}: {{ category:" in front for t in ("audience", "diagnosis", "pitch", "reupload", "matcher"))
    assert "₹" not in front and "Illustrative data" in front and "Sign in with Google" in front


def test_every_tool_page_says_what_it_is_for_under_its_name():
    app = (Path(S.__file__).parents[1] / "static" / "app.js").read_text(encoding="utf-8")
    uses = app[app.index("const USES = {"):app.index("const isCreator")]
    assert all(f"\n  {t}: [" in uses for t in S.TOOLS)


def test_every_tool_says_what_it_does_and_what_it_does_not():
    app = (Path(S.__file__).parents[1] / "static" / "app.js").read_text(encoding="utf-8")
    rules = app[app.index("const RULES = {"):app.index("function rules(")]
    assert all(f"\n  {t}: [[" in rules for t in S.TOOLS) and "doesn\\'t remove spam yet" in rules      # take the note out only when the whole-channel report leaves spam out too


def test_a_creators_page_shows_their_name_and_their_own_channels():
    app = (Path(S.__file__).parents[1] / "static" / "app.js").read_text(encoding="utf-8")
    desk = app[app.index("function desk() {"):app.index("function fillWish(")]
    assert "${hello()}, ${firstName()}" in desk and "if (own) channels()" in desk and "wanted = x.channel_id" in desk
