"""Runs each analysis in the background so the page never waits on one long request."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from . import settings as S  # noqa: F401  (puts the tools on the path)
from . import store
from tools.engine import design, manager, meter

log = logging.getLogger("ping_intel")
pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="job")


class ToolError(Exception):
    """A problem the person can act on. The message is shown as written."""


class Held(ToolError, manager.SendBack):
    """The Engine didn't let the report out: it is redone once before the person is told."""


def explain(e: Exception) -> str:
    import anthropic
    from google.auth.exceptions import RefreshError
    from reupload_finder.youtube import YouTubeError as RY
    from yt_feedback.youtube import YouTubeError as AY
    if isinstance(e, json.JSONDecodeError):
        return "The AI's answer couldn't be read this time. Please run it again."
    if isinstance(e, (ToolError, manager.SendBack, AY, RY, ValueError)):
        return str(e)
    if isinstance(e, RefreshError):
        return "The channel owner has removed Ping's access, or it expired. Send a new invite link to reconnect."
    if isinstance(e, anthropic.AuthenticationError):
        return "The Claude key was not accepted. An admin can check it on the Admin page."
    if isinstance(e, anthropic.RateLimitError):
        return "Claude is busy or the account hit its limit. Wait a minute and try again."
    if isinstance(e, anthropic.APIError):
        return "Claude didn't answer this time. Please try again."
    if isinstance(e, RuntimeError) and "key=" not in str(e):
        return str(e)
    return "Something went wrong on the server. An admin can find the details in the server log."


def submit(user: dict, tool: str, title: str, limit: int | None, fn: Callable, quota: str = "") -> str:
    """fn(say) -> (result dict, pdf bytes or None, pdf file name). say(text, fraction) updates the progress bar."""
    jid = store.start_job(user["email"], tool, title, limit, quota)

    def run():
        spent, status = meter.start(), "failed"
        design.clear()
        try:
            result, pdf, name = manager.publish(tool, fn, lambda text, frac: store.job_step(jid, text, frac),
                                                lambda d: store.add_decision(jid, d))
            pdf, why = design.apply(pdf, store.design())          # approved already: only the look can change
            if why is not None:
                store.design_log(tool, why)
            if result.get("title"):
                store.job_title(jid, result["title"])
            store.job_done(jid, result, pdf, name)
            status = "done"
        except Exception as e:
            log.exception("job %s (%s) failed", jid, tool)
            store.job_failed(jid, explain(e))
        finally:
            if tool == "pitch":                                # the other tools' own AI calls don't report here yet
                try:
                    store.add_cost(jid, quota or tool, status, meter.total(spent))
                except Exception:
                    log.exception("The cost of job %s could not be saved", jid)
    pool.submit(run)
    return jid
