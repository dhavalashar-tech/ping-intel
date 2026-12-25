"""Buying one extra run with Razorpay Payment Links.

The person pays on Razorpay's own page, so no card or UPI details ever reach this app. A run is added only after this server
asks Razorpay and hears "paid" for the exact amount, never because the browser says so.
"""
from __future__ import annotations

import secrets
import time

import requests

from . import settings as S, store
from .jobs import ToolError

API = "https://api.razorpay.com/v1/"
OPEN_FOR = 24 * 3600


def test_mode() -> bool:
    return S.RAZORPAY_KEY_ID.startswith("rzp_test_")


def ready() -> bool:
    """Real money needs its own switch, so a live key pasted by mistake does nothing."""
    return bool(S.RAZORPAY_KEY_ID and S.RAZORPAY_KEY_SECRET) and (test_mode() or S.PAYMENTS_LIVE)


def call(method: str, path: str, body: dict | None = None) -> dict:
    try:
        r = requests.request(method, API + path, json=body, auth=(S.RAZORPAY_KEY_ID, S.RAZORPAY_KEY_SECRET), timeout=20)
        d = r.json()
    except (requests.RequestException, ValueError):
        raise ToolError("Razorpay didn't answer. Please try again in a minute.") from None
    if r.status_code == 401:
        raise ToolError("Razorpay didn't accept this app's keys. An admin can check them.")
    if not r.ok or not isinstance(d, dict):
        why = (d.get("error") or {}).get("description", "") if isinstance(d, dict) else ""
        raise ToolError(f"Razorpay couldn't do that: {why[:200] or r.status_code}")
    return d


def start(u: dict, tool: str) -> dict:
    """The payment page for one extra run. An unpaid page from the last day is used again."""
    if not ready() or tool not in S.PRICES:
        raise ToolError("Extra runs aren't on sale yet.")
    price = S.PRICES[tool]
    if old := store.open_payment(u["email"], tool, price * 100, time.time() - OPEN_FOR + 3600):
        return {"url": old["url"]}
    ref = "pi_" + secrets.token_hex(12)
    name = "My Media Kit" if tool == "pitch" else S.TOOLS[tool]
    d = call("POST", "payment_links", {
        "amount": price * 100, "currency": "INR", "accept_partial": False, "reference_id": ref, "expire_by": int(time.time()) + OPEN_FOR,
        "description": f"PING Intel: one extra {name} run", "customer": {"name": (u.get("name") or "")[:50] or "Creator", "email": u["email"]},
        "notify": {"sms": False, "email": False}, "reminder_enable": False, "notes": {"tool": tool}})
    if not str(d.get("short_url", "")).startswith("https://"):
        raise ToolError("Razorpay didn't send a payment page. Please try again.")
    store.add_payment(d["id"], ref, u["email"], tool, price * 100, d["short_url"], test_mode())
    return {"url": d["short_url"]}


def check(u: dict) -> list[str]:
    """Asks Razorpay about this person's unpaid pages. Returns the tools that were just paid for."""
    done = []
    if not ready():
        return done
    for p in store.unpaid(u["email"], time.time() - 3 * OPEN_FOR):
        d = call("GET", f"payment_links/{p['id']}")
        if (d.get("status") == "paid" and d.get("reference_id") == p["ref"] and d.get("currency") == "INR"
                and d.get("amount") == p["amount"] and int(d.get("amount_paid") or 0) >= p["amount"]):
            pid = next((x.get("payment_id", "") for x in d.get("payments") or [] if isinstance(x, dict)), "")
            if store.mark_paid(p["id"], pid):
                done.append(p["tool"])
        elif d.get("status") in ("expired", "cancelled"):
            store.close_payment(p["id"])
    return done
