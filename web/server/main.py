"""PING Intel web app: API, sign-in and the website itself.   uvicorn web.server.main:app"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, settings as S, store
from .auth import admin_user, current_user, staff
from .engines import audience, channels, matcher, reupload
from . import brands, drive, pay
from .engines import samples
from .jobs import ToolError, submit
from tools.engine import design
from tools.pitch import db as pitch_db, fit

REGION = Literal["IN", "AE", "US", "GB"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init()
    channels.init()
    stop = threading.Event()

    def janitor():
        while not stop.wait(6 * 3600):
            store.cleanup()
    threading.Thread(target=janitor, daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="PING Intel", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
STATIC = S.WEB / "static"

CSP = ("default-src 'self'; media-src 'self' blob:; img-src 'self' data: https://i.ytimg.com https://*.ggpht.com https://*.googleusercontent.com; "
       "style-src 'self' 'unsafe-inline'; frame-src https://www.youtube-nocookie.com; frame-ancestors 'self'; "
       "form-action 'self'; base-uri 'self'; object-src 'none'")


@app.middleware("http")
async def guard(request: Request, call_next):
    # Works whether or not the proxy in front removes "/intel" from the address.
    if S.ROOT and (request.scope["path"] == S.ROOT or request.scope["path"].startswith(S.ROOT + "/")):
        request.scope["path"] = request.scope["path"][len(S.ROOT):] or "/"
    # Another website can't make a visitor's browser send this header, so it can't act in their name.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-ping-intel") != "1":
        return JSONResponse({"detail": "Request refused."}, 403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = CSP
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if S.SECURE:
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.scope["path"].startswith(("/api", "/oauth", "/connect")):
        r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(ToolError)
async def tool_error(_, e: ToolError):
    return JSONResponse({"detail": str(e)}, 400)


@app.exception_handler(ValueError)
async def value_error(_, e: ValueError):
    return JSONResponse({"detail": "Check the link: it doesn't look like a YouTube video."
                         if "video id" in str(e) else "Something in the form isn't right. Check it and try again."}, 400)


def cookie(r: Response, name: str, value: str, age: int) -> None:
    r.set_cookie(name, value, max_age=age, httponly=True, secure=S.SECURE, samesite="lax", path=S.ROOT or "/")


# ---------- sign-in ----------
def go_google(request: Request, kind: str, data: dict, url) -> str:
    browser = request.cookies.get(auth.BROWSER) or secrets.token_urlsafe(24)
    request.state.browser = browser
    return url(store.new_state(browser, kind, data))


@app.get("/oauth/login")
def login(request: Request):
    auth.need_google()
    r = RedirectResponse(go_google(request, "login", {}, auth.login_url), 303)
    cookie(r, auth.BROWSER, request.state.browser, 3600)
    return r


def message(code: str) -> RedirectResponse:
    return RedirectResponse(f"{S.ROOT}/{code}", 303)


@app.get("/oauth/callback")
def callback(request: Request, state: str = "", code: str = "", error: str = ""):
    st = store.take_state(state, request.cookies.get(auth.BROWSER, ""))
    if not st:
        return message("#signin-expired")
    kind, data = st
    if error or not code:
        return message("#signin-cancelled")
    try:
        tok = auth.exchange(code)
        if kind == "login":
            who = auth.identity(tok.get("id_token", ""))
            if not auth.role_of(who["email"], who["hd"]):
                return message("#no-access")
            store.save_user(**who)
            r = message("#home")
            cookie(r, auth.COOKIE, store.new_session(who["email"]), store.SESSION_DAYS * 86400)
            return r
        if kind == "invite":
            inv = pitch_db.get_invite(data["token"])
            if not pitch_db.invite_usable(inv):
                return message("#invite-used")
            for ch in channels.finish_connect(tok, inv["channel_id"]):
                channels.save_connection(ch)
            pitch_db.use_invite(data["token"])
            return message("#connected")
        me = current_user(request)                      # kind == "self": a signed-in creator's own channel
        for ch in channels.finish_connect(tok, None):
            channels.save_connection(ch, "Self sign-up")
            store.add_member(ch["id"], me["email"])
        return message("#diagnosis")
    except ToolError as e:
        return HTMLResponse(page(notice=str(e)), 400)
    except (RuntimeError, ValueError):
        return message("#signin-failed")


@app.post("/api/logout")
def logout(request: Request):
    store.end_session(request.cookies.get(auth.COOKIE, ""))
    r = JSONResponse({"ok": True})
    r.delete_cookie(auth.COOKIE, path=S.ROOT or "/")
    return r


@app.post("/api/dev-login")
def dev_login():
    if not S.DEV_LOGIN:
        raise HTTPException(404)
    email = f"developer@{S.TEAM_DOMAIN}"
    S.ADMIN_EMAILS.add(email)
    store.save_user(email, "Developer", "", S.TEAM_DOMAIN)
    r = JSONResponse({"ok": True})
    cookie(r, auth.COOKIE, store.new_session(email), 86400)
    return r


def limit_for(u: dict, tool: str) -> int | None:
    if tool in S.PAID_ONLY or u["role"] == "admin":
        return 0 if tool in S.PAID_ONLY else None
    own = {} if u.get("viewing") else store.email_limits().get(u["email"].lower(), {})       # an admin looking around sees a normal creator's limits
    return own.get(tool, store.limits()[u["role"]][tool])


def may_ask(u: dict) -> bool:
    return staff(u) or S.BRAND_REQUESTS


@app.get("/api/me")
def me(request: Request):
    base = {"tools": S.QUOTAS, "google": bool(S.GOOGLE_CLIENT_ID and S.GOOGLE_CLIENT_SECRET), "dev": S.DEV_LOGIN}
    try:
        u = current_user(request)
    except HTTPException:
        # what the public home page says about free runs and prices, so it can never promise something else than the app gives
        return {**base, "user": None, "offer": {"open": store.access()["mode"] == "open", "free": store.limits()["creator"], "prices": S.PRICES if pay.ready() else {}}}
    used = store.used(u["email"])
    if u["role"] == "creator" and pay.ready():
        base |= {"prices": S.PRICES, "pay_test": pay.test_mode(), "waiting": {p["tool"]: p["url"] for p in store.unpaid(u["email"], time.time() - pay.OPEN_FOR)}}
    if u["role"] == "creator":
        base["paid"] = store.paid_runs(u["email"])
    base["ask_brands"] = may_ask(u)
    if u["role"] == "admin":
        base["brands"] = store.waiting_brands()                  # brand requests to look at
    quotas = [*S.QUOTAS, *(q for q in S.PAID_ONLY if u["role"] == "creator" and pay.sells(q))]
    return {**base, "user": {k: u[k] for k in ("email", "name", "picture", "role", "viewing")}, **store.month_words(),
            "usage": {t: {"used": used.get(t, 0), "limit": limit_for(u, t)} for t in quotas}}


# ---------- extra runs ----------
class Buy(BaseModel):
    tool: Literal["audience", "audience_channel", "reupload", "matcher", "pitch", "pitch_white", "fit", "diagnosis"]


@app.post("/api/pay")
def buy(b: Buy, u=Depends(current_user)):
    if u["role"] != "creator":
        raise ToolError("Only creators buy runs. Ask an admin if you need more.")
    if store.used(u["email"]).get(b.tool, 0) < limit_for(u, b.tool) or store.paid_runs(u["email"]).get(b.tool):
        raise ToolError("You still have a run left. Use that one first.")
    pay.check(u)                                       # an earlier page may have been paid in the meantime
    if store.paid_runs(u["email"]).get(b.tool):
        return {"paid": [b.tool]}
    return pay.start(u, b.tool)


@app.post("/api/pay/check")
def buy_check(u=Depends(current_user)):
    return {"paid": pay.check(u)}


# ---------- running a tool ----------
def run(u: dict, tool: str, title: str, fn, quota: str = "") -> dict:
    quota = quota or tool
    if store.running(u["email"]) >= 3:
        raise HTTPException(429, "You already have three runs in progress. Wait for one to finish.")
    try:
        return {"job": submit(u, tool, title, limit_for(u, quota), fn, quota)}
    except store.LimitReached:
        if u["role"] == "creator" and pay.sells(quota):
            raise HTTPException(429, f"This needs a paid run (₹{S.PRICES[quota]:,}). Open the tool's page to buy one.")
        raise HTTPException(429, f"You've used all your {S.QUOTAS[quota] if staff(u) else S.CREATOR_NAMES.get(quota, S.QUOTAS[quota])}{'' if quota in ('ranks', 'fit') else ' runs'} for this month. They reset on the 1st. "
                                 "Need more? Write to partner.support@pingnetwork.in.")


def allowed_channel(u: dict, cid: str) -> dict:
    channels.need()
    row = pitch_db.get_channel(cid)
    if not row or not (staff(u) or cid in store.member_channels(u["email"])):
        raise HTTPException(404, "That channel wasn't found.")
    return row


class VideoNotes(BaseModel):
    url: str = Field(max_length=300)
    max_comments: int = Field(500, ge=50, le=2000)
    language: str = Field("English", max_length=30, pattern=r"^[A-Za-z ]+$")


@app.post("/api/audience/video")
def audience_video(b: VideoNotes, u=Depends(current_user)):
    return run(u, "audience", b.url, audience.video(b.url, b.max_comments, b.language))


class ChannelNotes(BaseModel):
    channel_id: str
    language: str = Field("English", max_length=30, pattern=r"^[A-Za-z ]+$")


@app.post("/api/audience/channel")
def audience_channel(b: ChannelNotes, u=Depends(current_user)):
    row = allowed_channel(u, b.channel_id)
    if row["status"] != "connected":
        raise ToolError("This channel isn't connected yet.")
    paid = u["role"] == "creator" and pay.sells("audience_channel")
    return run(u, "audience", row["channel_title"], audience.channel(channels.creds(row), b.language), "audience_channel" if paid else "")


class Scan(BaseModel):
    url: str = Field(max_length=300)
    first_platform: Literal["YouTube", "Instagram", "Facebook", "TikTok", "My website", "Other"] = "YouTube"
    first_date: date | None = None
    skip: str = Field("", max_length=500)
    languages: str = Field("Hindi and English", max_length=80)
    transcript: str = Field("", max_length=400_000)


@app.post("/api/reupload/scan")
def reupload_scan(b: Scan, u=Depends(current_user)):
    fn = reupload.scan(b.url, b.first_platform, b.first_date.isoformat() if b.first_date else "",
                       [x.strip() for x in b.skip.split(",") if x.strip()], b.languages, b.transcript)
    return run(u, "reupload", b.url, fn)


class Match(BaseModel):
    ours: str = Field(max_length=300)
    target: str = Field(max_length=300)
    niche: str = Field("", max_length=120)
    region: REGION = "IN"
    runs: int = Field(3, ge=1, le=5)


@app.post("/api/matcher/analyse")
def matcher_analyse(b: Match, u=Depends(current_user)):
    return run(u, "matcher", b.ours, matcher.analyse(b.ours, b.target, b.niche, b.region, b.runs))


class Ranks(BaseModel):
    channel: str = Field(min_length=2, max_length=100)
    keywords: list[str] = Field(min_length=1, max_length=30)
    region: REGION = "IN"


@app.post("/api/matcher/ranks")
def matcher_ranks(b: Ranks, u=Depends(current_user)):
    kws = [k.strip()[:100] for k in b.keywords if k.strip()]
    if not kws:
        raise ToolError("Add at least one keyword.")
    return run(u, "matcher", f"Search rank: {b.channel}", matcher.ranks(b.channel, kws, b.region), "ranks")


_recent: dict[str, deque] = defaultdict(deque)


@app.get("/api/matcher/ideas")
def matcher_ideas(seed: str, region: REGION = "IN", u=Depends(current_user)):
    q, now = _recent[u["email"]], time.time()
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= 10:
        raise HTTPException(429, "That's a lot of searches in a minute. Wait a moment and try again.")
    q.append(now)
    return {"ideas": matcher.ideas(seed.strip()[:100], region) if seed.strip() else []}


def owner_of(u: dict) -> str | None:
    return None if staff(u) else u["email"]


class Experiment(BaseModel):
    job: str
    change_date: date
    summary: str = Field(min_length=3, max_length=1000)


@app.get("/api/matcher/experiments")
def experiments(u=Depends(current_user)):
    return {"experiments": matcher.experiments(owner_of(u))}


@app.post("/api/matcher/experiments")
def experiment_add(b: Experiment, u=Depends(current_user)):
    j = own_job(b.job, u)
    res = json.loads(j["result"] or "{}")
    if res.get("kind") != "analysis":
        raise ToolError("Open a finished analysis first.")
    return {"id": matcher.add_experiment(res, b.change_date, b.summary, u["email"])}


@app.post("/api/matcher/experiments/{eid}/csv")
def experiment_csv(eid: int, label: Literal["before", "after"] = Form(), file: UploadFile = File(), u=Depends(current_user)):
    data = file.file.read(2_000_001)
    if len(data) > 2_000_000:
        raise ToolError("That file is too big. A Studio export is usually under 1 MB.")
    return {"rows": matcher.upload(eid, label, data, owner_of(u))}


AGE = Literal["13-17", "18-24", "25-34", "35-44", "45-54", "55-64", "65-"]


class FitIn(BaseModel):
    channel_id: str
    brand: str = Field(min_length=2, max_length=80)
    about: str = Field(min_length=3, max_length=300)
    topics: str = Field(min_length=2, max_length=600)          # words that viewers use for the brand's products
    age_from: AGE = "13-17"
    age_to: AGE = "65-"
    gender: Literal["any", "female", "male"] = "any"
    countries: str = Field("", max_length=60, pattern=r"^([A-Z]{2}(,[A-Z]{2})*)?$")          # empty: sells everywhere
    restricted: Literal["", "alcohol", "tobacco", "gambling", "adult"] = ""
    competitors: str = Field("", max_length=300)
    price: str = Field("", max_length=80)
    goal: str = Field("", max_length=200)
    trouble: bool = False


_asked: dict[str, deque] = defaultdict(deque)


@app.get("/api/brands")
def brand_search(q: str = "", u=Depends(current_user)):
    """For a brand that isn't in the page's own list. Suggestions only: the person can always type everything."""
    q, now, mine = q.strip()[:60], time.time(), _asked[u["email"]]
    while mine and mine[0] < now - 60:
        mine.popleft()
    if len(q) < 3 or len(mine) >= 30:
        return {"brands": []}
    mine.append(now)
    return {"brands": brands.look_up(q)}


class BrandAsk(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    website: str = Field(min_length=4, max_length=200)


@app.get("/api/brands/added")
def brands_added(u=Depends(current_user)):
    """Brands that Ping added after a request, and what became of this person's own requests."""
    return {"added": store.added_brands(), "mine": [{k: r[k] for k in ("name", "website", "status", "note")} for r in store.brand_requests(u["email"])[:10]]}


@app.post("/api/brands/request")
def brand_ask(b: BrandAsk, u=Depends(current_user)):
    if not may_ask(u):
        raise HTTPException(403, "Brand requests aren't open yet. You can type the brand and fill in the rest yourself.")
    name, site = " ".join(b.name.split()), brands.website(b.website)
    if len(name) < 2:
        raise ToolError("Write the brand's name.")
    if not site:
        raise ToolError("That doesn't look like a website address. Example: www.brand.com")
    why = store.ask_brand(u["email"], name, site)
    if why:
        raise ToolError({"added": f"{name} is already in the suggestions. Type its name in the Brand box.", "waiting": f"You already asked for {name}. We're checking it.",
                         "many": "You have five brands waiting already. Please wait until we've checked them."}[why])
    return {"ok": True}


class BrandAnswer(BaseModel):
    status: Literal["added", "declined"]
    name: str = Field("", max_length=80)
    sells: str = Field("", max_length=200)
    topics: str = Field("", max_length=600)
    adults: Literal["", "alcohol", "tobacco", "gambling", "adult"] = ""
    note: str = Field("", max_length=200)


@app.post("/api/admin/brands/{rid}")
def brand_answer(rid: str, b: BrandAnswer, u=Depends(admin_user)):
    name, sells, topics = " ".join(b.name.split()), " ".join(b.sells.split()), ", ".join(fit.split(b.topics))
    if b.status == "added" and (len(name) < 2 or len(sells) < 3 or not topics):
        raise ToolError("Fill in the name, what the brand sells and the words viewers use for it.")
    if not store.answer_brand(rid, b.status, name, sells, topics, b.adults, b.note.strip()):
        raise HTTPException(404, "That request wasn't found.")
    return {"ok": True}


@app.post("/api/fit")
def fit_check(b: FitIn, u=Depends(current_user)):
    row = allowed_channel(u, b.channel_id)
    ages = list(fit.AGES[fit.AGES.index(b.age_from):fit.AGES.index(b.age_to) + 1])
    if not ages:
        raise ToolError("The youngest age has to come before the oldest.")
    topics, countries = fit.split(b.topics), [x for x in dict.fromkeys(b.countries.split(",")) if x]
    if not topics or not b.brand.strip() or not b.about.strip():
        raise ToolError("Fill in the brand, what it sells and the words viewers use for it.")
    if len(ages) == len(fit.AGES) and b.gender == "any" and not countries:
        raise ToolError("Say who the brand wants to reach: pick a country, an age group or a gender. Otherwise every channel would fit.")
    brief = {"brand": b.brand.strip(), "about": b.about.strip(), "topics": topics, "ages": ages, "gender": b.gender, "countries": countries, "restricted": b.restricted,
             "competitors": fit.split(b.competitors, 10), "price": b.price.strip(), "goal": b.goal.strip(), "trouble": b.trouble}
    return run(u, "pitch", f"Fit check: {row['channel_title'] or b.channel_id} and {brief['brand']}", channels.fit_check(row, brief), "fit")


def passed_fit(jid: str, u: dict, cid: str) -> dict:
    """The person's own finished check for this channel. Without a yes there is no brand pitch, for the team too."""
    j = own_job(jid, u)
    f = json.loads(j["result"] or "{}")
    if f.get("kind") != "fit" or f["channel"]["id"] != cid:
        raise ToolError("Run the fit check for this channel and brand first.")
    if f["verdict"] not in fit.PASS:
        raise ToolError(f"The fit check said \"{f['verdict']}\", so no pitch is made for {f['brand']}.")
    return f


class ReportIn(BaseModel):
    channel_id: str
    mode: Literal["pitch", "diagnosis"]
    start: date
    end: date
    brand: str = Field("", max_length=80)              # only to refuse a pitch that skipped the check: the brand comes from the check itself
    fit: str = Field("", max_length=40)                # the finished fit check
    contact: str = Field("", max_length=120)
    booking: str = Field("", max_length=200)
    revenue: bool = False
    white: bool = False                                # a pitch without Ping's name or logo


@app.post("/api/report")
def report(b: ReportIn, u=Depends(current_user)):
    row = allowed_channel(u, b.channel_id)
    if not (b.start < b.end <= date.today()) or (b.end - b.start) > timedelta(days=1100):
        raise ToolError("Pick a start date before the end date, up to three years apart.")
    white = b.white and b.mode == "pitch"
    if white and not staff(u) and not pay.sells("pitch_white"):
        raise ToolError("Reports without Ping branding aren't on sale yet.")
    opts = b.model_dump(include={"contact", "booking", "revenue"}) | {"white": white}
    if b.mode == "pitch" and (b.fit or b.brand.strip()):
        if not b.fit:
            raise ToolError("Run the fit check for this brand first. The pitch opens from its result.")
        f = passed_fit(b.fit, u, b.channel_id)
        opts |= {"fit": f, "brand": f["brand"], "about": f["brief"]["about"], "revenue": False}          # a brand never sees what the creator earns
    return run(u, b.mode, row["channel_title"] or b.channel_id, channels.make(row, b.mode, b.start, b.end, opts), "pitch_white" if white and not staff(u) else "")


# ---------- channels ----------
@app.get("/api/channels")
def channel_list(u=Depends(current_user)):
    if not channels.ready:
        return {"channels": [], "ready": False}
    mine = store.member_channels(u["email"])
    return {"ready": True, "channels": [channels.public(r) for r in pitch_db.list_channels() if staff(u) or r["channel_id"] in mine]}


class Invite(BaseModel):
    channel_id: str = Field(min_length=2, max_length=200)          # an ID, an @handle or a link
    owner_email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=200)
    note: str = Field("", max_length=200)
    revenue: bool = False


@app.post("/api/channels/invite")
def channel_invite(b: Invite, u=Depends(current_user)):
    if not staff(u):
        raise HTTPException(403, "Only the Ping team can invite channels.")
    channels.need()
    auth.need_google()
    cid, title = channels.find(b.channel_id)
    old = pitch_db.get_channel(cid)
    if old and old["status"] == "connected":
        raise ToolError("This channel is already connected.")
    pitch_db.upsert_channel(cid, b.owner_email, u["email"], b.note)
    return {"link": S.INVITE_URL + pitch_db.create_invite(cid, b.revenue), "channel": title or cid}


@app.post("/api/channels/connect")
def channel_connect(request: Request, u=Depends(current_user)):
    """A signed-in person connects their own channel."""
    channels.need()
    auth.need_google()
    r = JSONResponse({"url": go_google(request, "self", {}, lambda s: auth.connect_url(s, False, u["email"]))})
    cookie(r, auth.BROWSER, request.state.browser, 3600)
    return r


@app.delete("/api/channels/{cid}")
def channel_delete(cid: str, u=Depends(current_user)):
    row = allowed_channel(u, cid)
    if u["role"] == "team" and row["added_by"] != u["email"] and cid not in store.member_channels(u["email"]):
        raise HTTPException(403, "Only an admin or the person who added this channel can remove it.")
    channels.disconnect(row)
    store.forget_channel(cid)
    drive.forget(cid)
    return {"ok": True}


def usable_invite(token: str) -> dict:
    inv = pitch_db.get_invite(token) if channels.ready else None
    if not pitch_db.invite_usable(inv):
        raise HTTPException(404, "This link has expired or was already used. Ask your Ping Network contact for a new one.")
    return inv


@app.get("/api/invite/{token}")
def invite_info(token: str):
    inv = usable_invite(token)
    return {"channel_id": inv["channel_id"], "revenue": bool(inv["include_revenue"])}


@app.post("/api/invite/{token}")
def invite_start(token: str, request: Request):
    inv = usable_invite(token)
    auth.need_google()
    row = pitch_db.get_channel(inv["channel_id"]) or {}
    r = JSONResponse({"url": go_google(request, "invite", {"token": token},
                                       lambda s: auth.connect_url(s, bool(inv["include_revenue"]), row.get("owner_email")))})
    cookie(r, auth.BROWSER, request.state.browser, 3600)
    return r


# ---------- results ----------
def own_job(jid: str, u: dict) -> dict:
    j = store.get_job(jid)
    if not j or j["email"] != u["email"]:
        raise HTTPException(404, "That report wasn't found. Reports are kept for "
                                 f"{S.RETENTION_DAYS} days.")
    return j


@app.get("/api/jobs")
def jobs(tool: str | None = None, u=Depends(current_user)):
    return {"jobs": store.list_jobs(u["email"], tool), "days": S.RETENTION_DAYS}


@app.get("/api/jobs/{jid}")
def job(jid: str, u=Depends(current_user)):
    j = own_job(jid, u)
    return {**{k: j[k] for k in ("id", "tool", "title", "status", "step", "progress", "error", "created")}, "has_pdf": j["pdf"] is not None,
            "result": json.loads(j["result"]) if j["result"] else None, "review": json.loads(j["review"]) if j["review"] else None}


@app.delete("/api/jobs/{jid}")
def job_delete(jid: str, u=Depends(current_user)):
    if own_job(jid, u)["status"] in ("queued", "running"):
        raise ToolError("Wait for this run to finish before deleting it.")
    store.delete_job(jid)
    return {"ok": True}


def download(data, name: str, kind: str) -> Response:
    return Response(data, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def hand_over(u: dict, j: dict, told: bool, name: str, kind: str, data: bytes) -> Response:
    """Send the file. Ping keeps a copy only when the page told a creator so next to the button (told=1).
    An admin's download from the creator view counts too, so the flow can be shown."""
    if told and u["role"] != "team":
        ch = json.loads(j["result"] or "{}").get("channel")
        store.keep_copy(j, ch.get("id", "") if isinstance(ch, dict) else "", name, kind, data)
        drive.send(j["id"])
    return download(data, name, kind)


@app.get("/api/jobs/{jid}/pdf")
def job_pdf(jid: str, told: bool = False, u=Depends(current_user)):
    j = own_job(jid, u)
    if not j["pdf"]:
        raise HTTPException(404, "This report has no PDF.")
    return hand_over(u, j, told, j["pdf_name"].encode("ascii", "ignore").decode(), "application/pdf", j["pdf"])


class Review(BaseModel):
    decisions: dict[str, Literal["yes", "no"]] = Field(max_length=200)
    opened: list[str] = Field(max_length=200)


def scan_job(jid: str, u: dict) -> tuple[dict, dict, dict]:
    j = own_job(jid, u)
    if j["tool"] != "reupload" or not j["result"]:
        raise ToolError("Open a finished scan first.")
    return j, json.loads(j["result"]), json.loads(j["review"] or "{}")


@app.put("/api/jobs/{jid}/review")
def job_review(jid: str, b: Review, u=Depends(current_user)):
    scan_job(jid, u)
    store.save_review(jid, b.model_dump())
    return {"ok": True}


@app.get("/api/jobs/{jid}/csv")
def job_csv(jid: str, told: bool = False, u=Depends(current_user)):
    j, res, review = scan_job(jid, u)
    return hand_over(u, j, told, "reupload-matches.csv", "text/csv", reupload.results_csv(res, review).encode("utf-8-sig"))


class Case(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=200)
    phone: str = Field("", max_length=40)
    channel: str = Field("", max_length=120)
    note: str = Field("", max_length=2000)
    owns_rights: Literal[True]


@app.post("/api/jobs/{jid}/case")
def job_case(jid: str, b: Case, u=Depends(current_user)):
    return reupload.make_case(*scan_job(jid, u), b.model_dump())


# ---------- admin ----------
@app.get("/api/admin")
def admin(u=Depends(admin_user)):
    store.cleanup()
    return {"keys": S.key_status(), "limits": store.limits(), "email_limits": email_limits_view(), "access": store.access(), "people": [
        {**p, "role": auth.role_of(p["email"], p["hd"])} for p in store.usage_table()],
        "payments": store.list_payments(), "costs": store.list_costs(), "brands": store.brand_requests(), "cases": store.list_cases(), "decisions": store.list_decisions(), "copies": store.list_copies(), "drive": drive.ready(), "folder": store.get_setting("drive_folder", ""),
        "design": design_view(), "days": S.RETENTION_DAYS, "redirect": S.REDIRECT_URI, "domain": S.TEAM_DOMAIN}


def email_limits_view() -> list[dict]:
    """Who has limits of their own, what they used, and whether they can sign in at all."""
    hd = {p["email"]: p["hd"] for p in store.usage_table()}
    return [{"email": e, "limits": x, "used": store.used(e), "role": auth.role_of(e, hd.get(e, e.rpartition("@")[2]))} for e, x in sorted(store.email_limits().items())]


class EmailLimits(BaseModel):
    people: dict[str, dict[Literal["audience", "reupload", "matcher", "pitch", "diagnosis", "ranks", "fit"], int]] = Field(max_length=500)


@app.put("/api/admin/email-limits")
def admin_email_limits(b: EmailLimits, u=Depends(admin_user)):
    out = {}
    for email, x in b.people.items():
        e = email.strip().lower()
        if not re.fullmatch(r"[^@\s:;,=]+@[^@\s:;,=]+\.[^@\s:;,=]+", e) or len(e) > 200:
            raise ToolError(f"This isn't an email address: {email.strip()[:80] or 'empty'}")
        if e in out:
            raise ToolError(f"{e} is in the list twice.")
        if any(n < 0 or n > 100000 for n in x.values()):
            raise ToolError("Limits must be 0 or more.")
        if not x:
            raise ToolError(f"Give {e} a limit for at least one tool, or remove the row.")
        out[e] = x
    store.set_setting("email_limits", out)
    return {"people": email_limits_view()}


def design_view() -> dict:
    """The design switch for the Admin page. The logo itself stays on the server."""
    d = store.design()
    mine = d["own"] or {}
    show = lambda t: {**t, **{k: design.hexa(t[k]) for k in ("cover", "main", "accent")}}  # noqa: E731
    return {"on": d["on"], "template": d["template"], "ready": {k: show(t) for k, t in design.READY.items()}, "own": show({**design.FALLBACK, **{k: v for k, v in mine.items() if k != "logo"}}),
            "has_own": bool(mine), "has_logo": bool(mine.get("logo")), "headings": design.HEADINGS, "covers": design.COVERS, "log": store.get_setting("design_log", None)}


class OwnDesign(BaseModel):
    name: str = Field("", max_length=80)
    cover: str = Field(max_length=7)
    main: str = Field(max_length=7)
    accent: str = Field(max_length=7)
    heading: str = Field(max_length=10)
    cover_style: str = Field(max_length=10)
    square: bool = False
    logo: str | None = Field(None, max_length=900_000)          # a new picture; None keeps the one there is, "" takes it away


class DesignIn(BaseModel):
    on: bool
    template: str = Field(max_length=20)
    own: OwnDesign | None = None


@app.put("/api/admin/design")
def design_save(b: DesignIn, u=Depends(admin_user)):
    """Turns the design step on or off. Before it goes on, three sample reports are drawn in the template and compared with the standard ones."""
    d = store.design()
    if b.template not in design.READY and b.template != design.OWN:
        raise ToolError("Choose a template from the list.")
    mine = d["own"]
    if b.own:
        try:
            made = design.own(b.own.model_dump())
            pic = (mine or {}).get("logo") if b.own.logo is None else design.logo_png(b.own.logo) if b.own.logo else None
        except design.Unusable as e:
            raise ToolError(str(e)) from None
        mine = {**made, **({"logo": pic} if pic else {})}
    if b.template == design.OWN and not mine:
        raise ToolError("Fill in your template first.")
    new = {"on": b.on, "template": b.template, "own": mine}
    if b.on:
        for kind in samples.KINDS:
            if why := samples.problem(kind, new):
                store.set_setting("design", {**new, "on": False})
                raise ToolError(f"The template is saved but stays off: in the {kind} sample, {why}.")
    store.set_setting("design", new)
    return design_view()


class Wish(BaseModel):
    text: str = Field(max_length=300)


@app.post("/api/admin/design/suggest")
def design_suggest(b: Wish, u=Depends(admin_user)):
    """Another AI suggests looks from the admin's words. It is sent those words only, never anything about a creator."""
    from tools.engine import ai
    if not (S.env("GEMINI_API_KEY") or S.env("ANTHROPIC_API_KEY")):
        raise ToolError("An AI key is needed for this. You can still choose the colours yourself.")
    try:
        looks, who = design.suggest(b.text, ai.second)
    except design.Unusable as e:
        raise ToolError(str(e)) from None
    except Exception:
        raise ToolError("The AI didn't answer this time. Try again, or choose the colours yourself.") from None
    return {"looks": looks, "by": who}


@app.get("/api/admin/design/sample/{kind}.pdf")
def design_sample(kind: str, u=Depends(admin_user)):
    """A sample report with made-up numbers in the saved template, also while the switch is off."""
    if kind not in samples.KINDS:
        raise HTTPException(404, "There is no such sample.")
    return download(samples.pdf(kind, store.design()), f"Design-sample-{kind}.pdf", "application/pdf")


@app.post("/api/admin/test-keys")
def test_keys(u=Depends(admin_user)):
    """One tiny real call per key, so 'set' and 'working' aren't confused."""
    import anthropic
    import requests
    out = {}
    if S.env("YOUTUBE_API_KEY"):
        try:
            r = requests.get("https://www.googleapis.com/youtube/v3/i18nLanguages",
                             params={"part": "snippet", "key": S.env("YOUTUBE_API_KEY")}, timeout=15)
            out["youtube"] = "Working" if r.ok else f"Refused by Google ({r.status_code})"
        except requests.RequestException:
            out["youtube"] = "Couldn't reach Google"
    if S.env("ANTHROPIC_API_KEY"):
        try:
            anthropic.Anthropic(max_retries=0, timeout=15).models.list(limit=1)
            out["anthropic"] = "Working"
        except anthropic.AuthenticationError:
            out["anthropic"] = "Key not accepted"
        except anthropic.APIError:
            out["anthropic"] = "Couldn't reach Claude"
    if S.env("GEMINI_API_KEY"):
        from reupload_finder.gemini import GeminiError
        from tools.engine import ai
        try:
            ai.gemini('Return ONLY this JSON: {"ok": true}')
            out["gemini"] = "Working"
        except GeminiError as e:                             # Google's own words: a used-up limit, a wrong key, an unknown model
            out["gemini"] = str(e).replace(S.env("GEMINI_API_KEY"), "(key)")[:220]
        except Exception:
            out["gemini"] = "Couldn't reach Gemini"
    if S.RAZORPAY_KEY_ID or S.RAZORPAY_KEY_SECRET:
        try:
            if not pay.ready():
                raise ToolError("Both keys are needed, and live keys also need PAYMENTS_LIVE")
            pay.call("GET", "payments?count=1")
            out["razorpay"] = "Working"
        except ToolError as e:
            out["razorpay"] = str(e)
    if S.env("DRIVE_COPY_URL") or S.env("DRIVE_COPY_KEY"):
        try:
            if not drive.ready():
                raise RuntimeError("The address must start with https://script.google.com/, and the key must be there too")
            drive.call("ping")
            out["drive"] = "Working"
        except RuntimeError as e:
            out["drive"] = str(e)
    return out


@app.post("/api/admin/test-reading")
def test_reading(u=Depends(admin_user)):
    """The 64 made-up test comments read by the real AI. Costs a few cents. The marks are for this small hard set only."""
    from tools.engine import bench
    if not S.env("ANTHROPIC_API_KEY"):
        raise ToolError("The Claude key is needed for this test.")
    r = bench.live()
    p, s = r["points"], r["second_reader"] or {}
    return {**r, "claims": bench.claims_gate(), "lines": [
        f"Sorting (real, spam, order to an AI): {r['sorting']['right']} of {r['sorting']['of']} right",
        *(f"{name}: {p[k]['found_right']} points found, {p[k]['missed']} missed, {p[k]['found_wrong']} wrongly added" for k, name in (("en", "English"), ("hi", "Hindi"), ("mr", "Marathi"), ("hinglish", "Roman Hindi")) if k in p),
        f"Mood: {r['mood']['right']} of {r['mood']['of']} right",
        f"Requests counted exactly: {sum(x['expected'] == x['got'] for x in r['requests'].values())} of {len(r['requests'])} topics",
        f"Second reader: {s.get('by') or 'did not answer'}, disputed {s.get('disputed', 0)} of {s.get('checked', 0)}"]}


Limits = dict[Literal["audience", "reupload", "matcher", "pitch", "diagnosis", "ranks", "fit"], int]


class AdminIn(BaseModel):
    limits: dict[Literal["team", "creator"], Limits]
    mode: Literal["team", "open"]
    invited: list[str] = Field(max_length=1000)


@app.put("/api/admin")
def admin_save(b: AdminIn, u=Depends(admin_user)):
    if any(n < 0 or n > 100000 for r in b.limits.values() for n in r.values()):
        raise ToolError("Limits must be 0 or more.")
    store.set_setting("limits", b.limits)
    store.set_setting("access", {"mode": b.mode, "invited": sorted({e.strip().lower() for e in b.invited if "@" in e})})
    return {"ok": True}


@app.get("/api/admin/cases/{cid}.csv")
def admin_case(cid: str, u=Depends(admin_user)):
    c = store.get_case(cid)
    if not c:
        raise HTTPException(404, "Case not found.")
    return download(c["csv"].encode("utf-8-sig"), f"{c['id']}.csv", "text/csv")


@app.get("/api/admin/copies/{jid}")
def admin_copy(jid: str, u=Depends(admin_user)):
    c = store.get_copy(jid)
    if not c:
        raise HTTPException(404, "That copy wasn't found.")
    return download(c["data"], c["name"], c["kind"])


@app.delete("/api/admin/copies/{jid}")
def admin_copy_delete(jid: str, u=Depends(admin_user)):
    try:
        drive.delete(jid)
    except RuntimeError as e:
        raise ToolError(f"Nothing was removed. {e}. Try again.")
    store.delete_copy(jid)
    return {"ok": True}


@app.post("/api/admin/copies/{jid}/drive")
def admin_copy_send(jid: str, u=Depends(admin_user)):
    drive.send(jid)
    return {"ok": True}


# ---------- the website ----------
def page(notice: str = "") -> str:
    from html import escape
    return (STATIC / "index.html").read_text(encoding="utf-8").replace("{{ROOT}}", escape(S.ROOT)).replace("{{NOTICE}}", escape(notice, quote=True))


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
@app.get("/connect/{token}", response_class=HTMLResponse)
def index(token: str = ""):
    return page()


app.mount("/", StaticFiles(directory=STATIC), name="static")
