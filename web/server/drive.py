"""Sends Ping's copies of creator reports to a private Google Drive folder, through the script in web/drive_copy.gs."""
from __future__ import annotations

import base64
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import settings as S, store

log = logging.getLogger("ping_intel")
pool = ThreadPoolExecutor(2, thread_name_prefix="drive")
_one = threading.Lock()          # keeps save and delete for the same report in order


def ready() -> bool:
    return S.env("DRIVE_COPY_URL").startswith("https://script.google.com/") and bool(S.env("DRIVE_COPY_KEY"))


def call(action: str, **k) -> dict:
    """Raises RuntimeError with words an admin can act on. Never includes the key."""
    try:
        r = requests.post(S.env("DRIVE_COPY_URL"), json={"action": action, "key": S.env("DRIVE_COPY_KEY"), **k}, timeout=60)
    except requests.RequestException:
        raise RuntimeError("Couldn't reach Google") from None
    try:
        d = r.json()
    except ValueError:
        raise RuntimeError("Google asked for a sign-in. Deploy the script with access set to Anyone") from None
    if not d.get("ok"):
        raise RuntimeError({"key": "Key not accepted"}.get(d.get("error"), "The Drive script had an error"))
    if d.get("folder"):
        store.set_setting("drive_folder", d["folder"])
    return d


def _keep_trying(action: str, **k) -> dict | None:
    for wait in (2, 10, 0):
        try:
            return call(action, **k)
        except RuntimeError as e:
            log.warning("Drive %s: %s", action, e)
            time.sleep(wait)
    return None


def _send(jid: str) -> None:
    with _one:
        c = store.get_copy(jid)
        if not c:
            return
        d = _keep_trying("save", job=jid, email=c["email"], channel=c["channel_id"], name=c["name"], kind=c["kind"],
                         made=int(c["made"] * 1000), data=base64.b64encode(c["data"]).decode())
        store.copy_sent(jid, d["url"] if d else "", bool(d))


def send(jid: str) -> None:
    """In the background, so the creator's download never waits for Drive."""
    if ready():
        pool.submit(_send, jid)


def _drop(action: str, **k) -> None:
    with _one:
        _keep_trying(action, **k)


def delete(jid: str) -> None:
    """Now, not later: the admin should know whether it worked."""
    if ready():
        with _one:
            call("delete", job=jid)


def forget(channel_id: str) -> None:
    if ready() and channel_id:
        pool.submit(_drop, "forget", channel=channel_id)
