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


def test_every_tool_has_a_creator_name():
    assert set(S.CREATOR_NAMES) == set(S.TOOLS)
    app = (Path(S.__file__).parents[1] / "static" / "app.js").read_text(encoding="utf-8")
    assert all(f"name: '{n}'" in app for n in S.CREATOR_NAMES.values())
