"""The design step: off by default, changes the look only, and never costs anyone a report."""
import base64
import io
import json
import time

import pytest
from pypdf import PdfReader

from web.tests.test_web import H, creator, server, signed_in  # noqa: F401  first: it sets the test settings
from tools.engine import design, manager
from web.server import jobs, store
from web.server.engines import samples

MINE = {"name": "Board template", "cover": "#203A2F", "main": "#1C3A5E", "accent": "#B5441F", "heading": "band", "cover_style": "side", "square": True}


def png(size=(300, 100), kind="PNG"):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", size, (200, 30, 90)).save(out, kind)
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def ready(name="midnight", **k):
    return {"on": True, "template": name, "own": None, **k}


@pytest.mark.parametrize("name", [*design.READY, "own"])
@pytest.mark.parametrize("kind", samples.KINDS)
def test_every_template_says_the_same_and_looks_different(name, kind):
    s = ready(name, own={**json.loads(json.dumps(design.own(MINE))), "logo": design.logo_png(png())})
    assert samples.problem(kind, s) == ""
    a, b = samples.pdf(kind, {}), samples.pdf(kind, s)
    look = lambda x: PdfReader(io.BytesIO(x)).pages[0].get_contents().get_data()  # noqa: E731
    assert look(a) != look(b)


def test_ready_templates_follow_the_rules_for_own_ones():
    for t in design.READY.values():
        design.own({**t, **{k: design.hexa(t[k]) for k in ("cover", "main", "accent")}})
        table = design._table(t)
        assert design.contrast(table[design.NIGHT], t["cover"]) >= 4.5 and design.contrast(table[196, 58, 29], design.WHITE) >= 4.5 and design.contrast(t["main"], table[236, 245, 253]) >= 4.5


def test_nothing_changes_while_no_template_is_on():
    assert design.rgb((17, 42, 140)) == (17, 42, 140) and design.rgb("#112A8C") == "#112A8C"
    design.offer(lambda: pytest.fail("drawn although it is off"))
    assert design.apply(b"pdf", {"on": False}) == (b"pdf", None)
    design.clear()
    assert design.apply(b"pdf", ready()) == (b"pdf", None) and design.apply(None, ready()) == (None, None)


def test_a_changed_word_a_lost_page_or_a_crash_keeps_the_approved_pdf():
    from fpdf import FPDF

    def make(*pages):
        p = FPDF()
        p.set_font("Helvetica", size=12)
        for t in pages:
            p.add_page()
            p.cell(0, 10, t)
        return bytes(p.output())
    good = make("9 comments", "end")
    for bad in (lambda: make("8 comments", "end"), lambda: make("9 comments"), lambda: make("9 comments", ""), lambda: 1 / 0, lambda: b"junk"):
        design.offer(bad)
        out, why = design.apply(good, ready())
        assert out == good and why
    design.offer(lambda: good)
    assert design.apply(good, ready("gone")) == (good, "no template was chosen")
    assert design.rgb((17, 42, 140)) == (17, 42, 140)                # nothing is left switched on afterwards


@pytest.mark.parametrize("k,v,say", [("cover", "#FFEE00", "too light"), ("main", "#88AAFF", "too light"), ("accent", "#FFFFFF", "too light"), ("cover", "red", "#112A8C"), ("heading", "x", "Choose"), ("cover_style", None, "Choose")])
def test_unreadable_templates_are_refused(k, v, say):
    with pytest.raises(design.Unusable, match=say):
        design.own({**MINE, k: v})


def test_only_real_pictures_become_a_logo():
    assert base64.b64decode(design.logo_png(png(kind="JPEG"))).startswith(b"\x89PNG")
    for bad in ("", "data:image/png;base64,aGVsbG8=", "data:image/svg+xml;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode(), png((10, 10)), png((3000, 100)), "x" * 40):
        with pytest.raises(design.Unusable):
            design.logo_png(bad)


def test_the_switch_is_for_admins_and_starts_off(server):  # noqa: F811
    body = {"on": True, "template": "own", "own": {**MINE, "logo": png()}}
    c = creator(server, 1)
    assert c.put("/intel/api/admin/design", json=body, headers=H).status_code == 403 and c.get("/intel/api/admin/design/sample/audience.pdf").status_code == 403
    boss = signed_in(server, "boss@pingnetwork.in")
    d = boss.get("/intel/api/admin").json()["design"]
    assert d["on"] is False and not d["has_own"]
    assert boss.put("/intel/api/admin/design", json={"on": True, "template": "own"}, headers=H).status_code == 400
    assert boss.put("/intel/api/admin/design", json={**body, "own": {**MINE, "cover": "#FFFF00"}}, headers=H).status_code == 400 and store.design()["on"] is False
    d = boss.put("/intel/api/admin/design", json=body, headers=H).json()
    assert d["on"] and d["has_logo"] and d["own"]["cover"] == "#203A2F" and "logo" not in d["own"]
    assert boss.get("/intel/api/admin/design/sample/pitch.pdf").content.startswith(b"%PDF") and boss.get("/intel/api/admin/design/sample/other.pdf").status_code == 404
    keep = {**MINE, "logo": None}
    assert boss.put("/intel/api/admin/design", json={"on": False, "template": "own", "own": keep}, headers=H).json()["has_logo"]              # kept
    assert not boss.put("/intel/api/admin/design", json={"on": False, "template": "own", "own": {**keep, "logo": ""}}, headers=H).json()["has_logo"]


def test_a_template_that_fails_its_sample_stays_off(server, monkeypatch):  # noqa: F811
    boss = signed_in(server, "boss@pingnetwork.in")
    monkeypatch.setattr(samples, "problem", lambda kind, s: "the text on page 1 was not the same" if kind == "pitch" else "")
    r = boss.put("/intel/api/admin/design", json={"on": True, "template": "plum"}, headers=H)
    assert r.status_code == 400 and "stays off" in r.text and store.design() == {"on": False, "template": "plum", "own": None}


def run(tool="audience", draw=None):
    std = samples.pdf("audience", {})

    def fn(say):
        design.offer(draw or (lambda: samples._draw("audience")))
        return {"kind": "x", "title": "T"}, std, "a.pdf"
    j = jobs.submit({"email": "boss@pingnetwork.in"}, tool, "t", None, fn)
    for _ in range(300):
        if store.get_job(j)["status"] in ("done", "failed"):
            break
        time.sleep(.05)
    return store.get_job(j), std


def test_real_runs_follow_the_switch(server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(manager, "inspect", lambda *a: [])
    j, std = run()
    assert j["status"] == "done" and j["pdf"] == std and store.get_setting("design_log", None) is None
    store.set_setting("design", ready("forest"))
    j, std = run()
    assert j["status"] == "done" and j["pdf"] != std and design.differs(std, j["pdf"]) == "" and store.get_setting("design_log", {})["used"] == 1
    j, std = run(draw=lambda: 1 / 0)
    log = store.get_setting("design_log", {})
    assert j["status"] == "done" and j["pdf"] == std and log["kept"] == 1 and "failed" in log["last"]["why"]


def test_white_label_stays_without_a_logo():
    from web.server.engines import channels
    from web import make_samples as made
    s = ready("own", own={**design.own(MINE), "logo": design.logo_png(png())})
    data = samples._numbers()
    white = design.draw_with(design.template(s), lambda: channels.build(dict(data), made.START, made.END, "pitch", {}, {"brand": "B", "white": True}))
    plain = channels.build(dict(data), made.START, made.END, "pitch", {}, {"brand": "B", "white": True})
    assert design.differs(plain, white) == "" and len(PdfReader(io.BytesIO(white)).pages[0].images) == len(PdfReader(io.BytesIO(plain)).pages[0].images)


# ---------- a look suggested by another AI ----------
LOOK = {"name": "Royal", "cover": "#302060", "main": "#281850", "accent": "#C04020", "heading": "bar", "cover_style": "side", "square": True}


def test_another_ai_gets_the_wish_only_and_its_looks_are_checked():
    seen = []

    def ask(p):
        seen.append(p)
        return {"looks": [LOOK, {**LOOK, "name": "Pale", "cover": "#FFEE00", "main": "#99CCFF", "accent": "#FFFFFF", "heading": "wild", "square": "yes"}, {"name": "x"}, None, 5, {**LOOK, "cover": "red"}]}, "Gemini"
    looks, who = design.suggest("  dark {green}  please ", ask)
    assert who == "Gemini" and [x["name"] for x in looks] == ["Royal", "Pale"] and seen == [design.SUGGEST.format(headings=json.dumps(list(design.HEADINGS)), covers=json.dumps(list(design.COVERS)), wish='"dark {green} please"')]
    assert looks[1]["heading"] == "line" and looks[1]["square"] is False
    for x in looks:
        design.own(x)
    for bad in ({}, None, {"looks": "no"}, {"looks": [{}]}):
        with pytest.raises(design.Unusable):
            design.suggest("dark green", lambda p: (bad, "Gemini"))
    with pytest.raises(design.Unusable):
        design.suggest(" ", lambda p: pytest.fail("asked without a wish"))


def test_suggesting_is_for_admins_and_saves_nothing(server, monkeypatch):  # noqa: F811
    from tools.engine import ai
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setattr(ai, "second", lambda p, usage=None: ({"looks": [LOOK]}, "Gemini"))
    assert creator(server, 1).post("/intel/api/admin/design/suggest", json={"text": "dark"}, headers=H).status_code == 403
    boss = signed_in(server, "boss@pingnetwork.in")
    r = boss.post("/intel/api/admin/design/suggest", json={"text": "dark green"}, headers=H).json()
    assert r == {"looks": [{**LOOK}], "by": "Gemini"} and store.get_setting("design", None) is None
    monkeypatch.setattr(ai, "second", lambda p, usage=None: 1 / 0)
    assert boss.post("/intel/api/admin/design/suggest", json={"text": "dark green"}, headers=H).status_code == 400
