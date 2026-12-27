"""Brand suggestions: the built-in list and the backup lookup. No internet."""
import json
import shutil
import subprocess

import pytest
import requests

from web.tests.test_web import H, creator, server, signed_in  # noqa: F401, I001  (first: it sets the test settings)
from web.server import brands, main, settings as S, store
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


def test_website_addresses():
    ok = {"www.Brand.com": "https://www.brand.com", "http://brand.co.in/shop?x=1": "https://brand.co.in", " brand.shop ": "https://brand.shop"}
    assert {k: brands.website(k) for k in ok} == ok
    for bad in ("brand", "javascript:alert(1)", "ftp://brand.com", "http://127.0.0.1", "localhost", "https://a@brand.com", "br and.com", "https://", "http://[::1"):
        assert brands.website(bad) == "", bad


def test_asking_can_be_closed_for_creators(server, monkeypatch):  # noqa: F811
    assert S.BRAND_REQUESTS is True                                    # open unless it is switched off
    monkeypatch.setattr(S, "BRAND_REQUESTS", False)
    c = creator(server)
    r = c.post("/intel/api/brands/request", json={"name": "Closed", "website": "closed.com"}, headers=H)
    assert r.status_code == 403 and c.get("/intel/api/me").json()["ask_brands"] is False and c.get("/intel/api/brands/added").status_code == 200
    assert "Closed" not in [x["name"] for x in store.brand_requests()]
    signed_in(c)
    assert c.get("/intel/api/me").json()["ask_brands"] is True


def test_a_request_is_checked_and_then_everyone_can_pick_the_brand(server):  # noqa: F811
    with store.db() as con:
        con.execute("DELETE FROM brand_requests")
    ask = lambda c, name="Zorvex", site="www.zorvex.in": c.post("/intel/api/brands/request", json={"name": name, "website": site}, headers=H)  # noqa: E731
    c = creator(server)
    assert ask(c).status_code == 200 and ask(c, "zorvex").status_code == 400 and ask(c, "Other", "nothing").status_code == 400
    for n in range(4):
        assert ask(c, f"More {n}").status_code == 200
    assert "five" in ask(c, "One too many").json()["detail"]
    assert c.get("/intel/api/brands/added").json()["mine"][-1]["status"] == "new" and "brands" not in c.get("/intel/api/me").json()
    rid = next(r["id"] for r in store.brand_requests() if r["name"] == "Zorvex")
    yes = {"status": "added", "name": "Zorvex", "sells": "steel bottles", "topics": "bottle, Tiffin,bottle", "adults": ""}
    assert c.post(f"/intel/api/admin/brands/{rid}", json=yes, headers=H).status_code == 403                    # a creator can't approve
    signed_in(c, "second@pingnetwork.in")
    assert ask(c).status_code == 200                                                                           # somebody else wants it too
    signed_in(c, "boss@pingnetwork.in")
    assert c.get("/intel/api/me").json()["brands"] == 5
    assert c.post(f"/intel/api/admin/brands/{rid}", json={**yes, "topics": " , "}, headers=H).status_code == 400
    assert c.post(f"/intel/api/admin/brands/{rid}", json=yes, headers=H).status_code == 200
    assert c.post("/intel/api/admin/brands/nope", json=yes, headers=H).status_code == 404
    assert c.get("/intel/api/me").json()["brands"] == 4
    signed_in(c, "second@pingnetwork.in")
    d = c.get("/intel/api/brands/added").json()
    assert d["added"] == [{"name": "Zorvex", "sells": "steel bottles", "topics": "bottle, tiffin", "adults": ""}] and [m["status"] for m in d["mine"]] == ["added"]
    assert "already in" in ask(c).json()["detail"]
    signed_in(c, "boss@pingnetwork.in")
    c.post(f"/intel/api/admin/brands/{rid}", json={"status": "declined", "note": "Closed company"}, headers=H)
    mine = [r for r in store.brand_requests() if r["id"] == rid][0]
    assert mine["status"] == "declined" and mine["note"] == "Closed company" and mine["name"] == "Zorvex"
