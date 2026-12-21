"""Razorpay monthly plan for the paywall: ₹499 a month gives a channel a set number of full reports.

Uses Razorpay Subscriptions, called with plain `requests`. The creator approves the monthly payment
once on Razorpay's own page (UPI AutoPay, cards, or netbanking e-mandate) and Razorpay charges them
every month until they cancel. The app needs no webhook: it asks Razorpay for the plan's status when
the creator signs in.

Test keys (rzp_test_...) take pretend payments; live keys (rzp_live_...) take real money once
Razorpay has approved the account and switched on Subscriptions.

Docs: https://razorpay.com/docs/api/payments/subscriptions/
"""
from __future__ import annotations

import time

import requests

API = "https://api.razorpay.com/v1"
TOTAL_MONTHS = 120   # Razorpay needs a number of billing cycles; 10 years means "until cancelled"
LINK_MINUTES = 60    # an unused sign-up link stops working after this long

# Statuses that mean the channel has paid for the current month.
# "pending" = this month's charge failed and Razorpay is retrying: keep access during the retries.
ACCESS = {"active", "authenticated", "pending"}
NOT_STARTED = {"created"}


class PaymentError(RuntimeError):
    pass


class Razorpay:
    def __init__(self, key_id: str, key_secret: str):
        self.key_id, self.key_secret = key_id, key_secret

    @property
    def test_mode(self) -> bool:
        return self.key_id.startswith("rzp_test_")

    def _call(self, method: str, path: str, json=None, params=None) -> dict:
        try:
            r = requests.request(method, f"{API}/{path}", json=json, params=params,
                                 auth=(self.key_id, self.key_secret), timeout=20)
        except requests.RequestException as e:
            raise PaymentError(f"couldn't reach Razorpay ({e.__class__.__name__})") from e
        if r.status_code == 401:
            raise PaymentError("Razorpay didn't accept the app's keys. Check RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.")
        if r.status_code >= 300:
            try:
                msg = r.json()["error"]["description"]
            except Exception:
                msg = r.text[:200]
            raise PaymentError(f"Razorpay error {r.status_code}: {msg}")
        return r.json()

    def monthly_plan(self, amount_inr: int) -> str:
        """The id of this app's monthly plan at this price. Made in Razorpay the first time it's needed,
        so changing MONTHLY_PRICE_INR simply makes a new plan (existing subscribers keep their price)."""
        key = f"audience-voice-monthly-{int(amount_inr)}"
        skip = 0
        while True:
            page = self._call("GET", "plans", params={"count": 100, "skip": skip}).get("items") or []
            for p in page:
                if (p.get("notes") or {}).get("key") == key:
                    return p["id"]
            if len(page) < 100:
                break
            skip += 100
        plan = self._call("POST", "plans", json={
            "period": "monthly", "interval": 1,
            "item": {"name": "Audience Voice monthly plan", "amount": int(amount_inr) * 100, "currency": "INR",
                     "description": "Brand-ready audience profile reports for your YouTube channel"},
            "notes": {"key": key},
        })
        return plan["id"]

    def create_subscription(self, plan_id: str, channel_id: str, channel_title: str) -> dict:
        """Returns Razorpay's subscription: its `id`, `short_url` (the page to sign up on) and `status`."""
        return self._call("POST", "subscriptions", json={
            "plan_id": plan_id,
            "total_count": TOTAL_MONTHS,
            "quantity": 1,
            "customer_notify": True,  # Razorpay emails/SMSes receipts and renewal notices
            "expire_by": int(time.time()) + LINK_MINUTES * 60,
            "notes": {"channel_id": channel_id[:250], "channel": (channel_title or "")[:250]},
        })

    def fetch_subscription(self, sub_id: str) -> dict:
        return self._call("GET", f"subscriptions/{sub_id}")

    def cancel(self, sub_id: str) -> dict:
        """Stops renewal at the end of the month already paid for."""
        return self._call("POST", f"subscriptions/{sub_id}/cancel", json={"cancel_at_cycle_end": 1})


def fee_inr(price_inr: float, fee_pct: float) -> float:
    """Razorpay's cut of one payment (its fee plus 18% GST on the fee, given together as fee_pct)."""
    return round(price_inr * fee_pct / 100, 2)

