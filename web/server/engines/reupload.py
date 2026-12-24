"""Reupload Finder: scan, then hand confirmed copies to Ping Shield."""
from __future__ import annotations

import anthropic
from reupload_finder import captions, cases, gemini, pipeline, transcript_service
from reupload_finder.youtube import YouTubeClient, extract_video_id

from .. import settings as S, store
from ..jobs import ToolError
from ..settings import env
from . import check


def scan(url: str, first_platform: str, first_date: str, skip: list[str], languages: str, transcript: str):
    extract_video_id(url)
    owner = captions.parse(transcript) if transcript.strip() else None
    opts = pipeline.ScanOptions(first_platform=first_platform, first_date=first_date, exclude_channels=skip,
                                search_languages=languages or "Hindi and English")

    def run(say):
        if not env("YOUTUBE_API_KEY"):
            raise ToolError("This tool needs the YouTube key. An admin can see what's missing on the Admin page.")
        ai = anthropic.Anthropic() if env("ANTHROPIC_API_KEY") else None
        gem = gemini.make_fallback(env("GEMINI_API_KEY"), usage={}) if env("GEMINI_API_KEY") else None
        svc = transcript_service.make_service(env("YT_TRANSCRIPT_IO_TOKEN")) if env("YT_TRANSCRIPT_IO_TOKEN") else None
        deps = pipeline.Deps(yt=YouTubeClient(env("YOUTUBE_API_KEY")), ai_client=ai, gemini=gem, transcript_service=svc)
        n = len(pipeline.STEPS)
        res = pipeline.scan(url, deps, opts, owner_transcript=owner, progress=lambda i, msg: say(msg, (i + .5) / n))
        d = res.to_dict()
        check.safely(lambda: check.copies(d))
        notes = []
        if ai is None:
            notes.append("The Claude key is missing, so this scan searched by title only and has no AI verdicts.")
        if d["transcript_source"] == "none":
            notes.append("Your video's transcript couldn't be read, so spoken words were not compared. "
                         "Paste the transcript under More options for a stronger scan.")
        return {**d, "title": d["original"]["title"], "notes": notes}, None, ""
    return run


def results_csv(result: dict, review: dict) -> str:
    return cases.results_csv(pipeline.ScanResult.from_dict(result), review.get("decisions", {}))


def make_case(job: dict, result: dict, review: dict, contact: dict) -> dict:
    res = pipeline.ScanResult.from_dict(result)
    decisions = review.get("decisions", {})
    confirmed = [m.id for m in res.matches if decisions.get(m.id) == "yes"]
    if not confirmed:
        raise ToolError("Mark at least one match as a copy first.")
    c = cases.Contact(contact["name"], contact["email"], contact["phone"], contact["channel"], contact["note"], True)
    cid = cases.new_case_id()
    text, csv = cases.summary(cid, res, confirmed, c), cases.team_csv(cid, res, confirmed, c, review.get("opened", []))
    cases.save(cid, res, confirmed, c, S.DATA_DIR / "cases")
    try:
        emailed = cases.email_team(cid, text, c.email, attachment_csv=csv)
    except Exception:
        emailed = False
    store.add_case(id=cid, job=job["id"], email=job["email"], title=res.original["title"], copies=len(confirmed),
                   emailed=int(emailed), summary=text, csv=csv)
    return {"id": cid, "emailed": emailed, "summary": text}
