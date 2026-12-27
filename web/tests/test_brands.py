"""Brand suggestions: the built-in list and the backup lookup. No internet."""
import json
import shutil
import subprocess

import pytest
import requests

from web.tests.test_web import server, signed_in  # noqa: F401, I001  (first: it sets the test settings)
from web.server import brands, main, settings as S
from web.server.main import FitIn
from tools.pitch import fit


class Reply:
    def __init__(self, found):
        self.found = found

    def raise_for_status(self):
        pass

    def json(self):
        return {"search": self.found}


FOUND = [{"id": "Q1", "label": "Zorvex", "description": "Indian manufacturer of steel bottles"}, {"id": "Q2", "label": "Zorvex", "description": "family name"},
         {"id": "Q3", "label": "Zorvex Hill", "description": "village in Norway"}, {"id": "Q4", "label": "Zorvex Records", "description": "record label company"},
         {"id": "Q5", "label": "ZORVEX", "description": "clothing brand"}, {"id": "Q6", "label": "Zorvex Air"}]


@pytest.fixture(autouse=True)
def fresh():
    brands._seen.clear()
    main._asked.clear()


def test_only_businesses_are_suggested_and_asked_once(monkeypatch):
    asked = []
    monkeypatch.setattr(brands.requests, "get", lambda *a, **k: asked.append(k["params"]["search"]) or Reply(FOUND))
    assert brands.look_up(" zorvex ") == [{"name": "Zorvex", "sells": "Indian manufacturer of steel bottles"}]
    brands.look_up("ZORVEX")
    assert asked == ["zorvex"]


def test_no_answer_is_no_suggestion_and_is_tried_again(monkeypatch):
    monkeypatch.setattr(brands.requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError()))
    assert brands.look_up("zorvex") == []
    monkeypatch.setattr(brands.requests, "get", lambda *a, **k: Reply(FOUND))
    assert brands.look_up("zorvex")


def test_the_route_needs_sign_in_and_has_a_limit(server, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(brands, "look_up", lambda q: asked.append(q) or [{"name": "Z", "sells": "brand"}])
    server.cookies.clear()
    assert server.get("/intel/api/brands?q=zorvex").status_code == 401
    c = signed_in(server)
    assert c.get("/intel/api/brands?q=zo").json() == {"brands": []} and not asked
    for _ in range(35):
        assert c.get("/intel/api/brands?q=zorvex").status_code == 200
    assert len(asked) == 30


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_every_built_in_brand_fits_the_form():
    js = "global.window={};require(process.argv[1]);const B=window.BRANDS;console.log(JSON.stringify({list:B.list.map(b=>({...b,topics:B.topics(b.lists)})),tata:B.find('tata').map(b=>b.name),loreal:B.find('loreal').map(b=>b.name),spices:B.find('spices').length}))"
    d = json.loads(subprocess.run(["node", "-e", js, str(S.WEB / "static/brands.js")], capture_output=True, text=True, check=True).stdout)
    assert len(d["list"]) > 300 and len({b["key"] for b in d["list"]}) == len(d["list"])
    for b in d["list"]:
        FitIn(channel_id="x", brand=b["name"], about=b["sells"], topics=b["topics"], restricted=b["adults"])
        assert len(fit.split(b["topics"])) == len(b["topics"].split(", ")) >= 3, b["name"]
        assert "undefined" not in b["topics"]
    assert "Tata Sampann" in d["tata"] and "Tata Motors" in d["tata"] and d["loreal"] == ["L'Oréal"] and d["spices"] >= 5
    assert all(b["adults"] == "alcohol" for b in d["list"] if set(b["lists"]) & {"beer", "spirit"})
