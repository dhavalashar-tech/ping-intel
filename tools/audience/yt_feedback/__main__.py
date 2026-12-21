"""Command line entry point.

    python -m yt_feedback "https://www.youtube.com/watch?v=VIDEO_ID"
    python -m yt_feedback --demo            # sample comments, needs only ANTHROPIC_API_KEY
    python -m yt_feedback --demo --offline  # sample comments AND sample analysis, needs no keys
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .youtube import Comment, YouTubeError, extract_video_id, fetch_comments, fetch_video_info

HERE = Path(__file__).resolve().parent.parent
SAMPLE = HERE / "sample"


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env")
    except ImportError:
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="yt_feedback", description="Summarize what a YouTube video's audience is saying.")
    ap.add_argument("video", nargs="?", help="YouTube URL or 11-character video id")
    ap.add_argument("--max", type=int, default=500, help="Max comments to fetch (default 500)")
    ap.add_argument("--order", choices=["relevance", "time"], default="relevance")
    ap.add_argument("--no-replies", action="store_true", help="Skip replies, only top-level comments")
    ap.add_argument("--language", default="English", help="Language to write the report in")
    ap.add_argument("--out", help="Output HTML path (default reports/<video_id>.html)")
    ap.add_argument("--json", action="store_true", help="Also save the raw analysis as JSON")
    ap.add_argument("--demo", action="store_true", help="Use the bundled sample comments instead of YouTube")
    ap.add_argument("--offline", action="store_true", help="With --demo: also use the bundled sample analysis (no API calls)")
    args = ap.parse_args(argv)
    _load_env()

    # 1. Get comments
    if args.demo:
        data = json.loads((SAMPLE / "comments.json").read_text())
        video = data["video"]
        comments = [Comment(**c) for c in data["comments"]][: args.max]
    else:
        if not args.video:
            ap.error("give a video URL, or use --demo")
        yt_key = os.environ.get("YOUTUBE_API_KEY")
        if not yt_key:
            print("YOUTUBE_API_KEY is not set. Add it to .env (see README).", file=sys.stderr)
            return 2
        try:
            vid = extract_video_id(args.video)
            video = fetch_video_info(vid, yt_key)
            print(f"Fetching comments for: {video['title']}", file=sys.stderr)
            comments = fetch_comments(vid, yt_key, max_comments=args.max, order=args.order,
                                      include_replies=not args.no_replies)
        except (ValueError, YouTubeError) as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1
    print(f"Got {len(comments)} comments.", file=sys.stderr)
    if not comments:
        print("No comments to analyze.", file=sys.stderr)
        return 1

    # 2. Analyze
    from .analyze import FeedbackReport
    if args.offline:
        report = FeedbackReport.model_validate_json((SAMPLE / "analysis.json").read_text())
        lookup = {f"c{i}": c for i, c in enumerate(comments, 1)}
        usage = None
    else:
        import anthropic
        from .analyze import analyze_comments
        print("Analyzing with Claude...", file=sys.stderr)
        try:
            report, lookup, usage = analyze_comments(video, comments, language=args.language)
        except anthropic.AuthenticationError:
            print("ANTHROPIC_API_KEY is missing or invalid. Add it to .env (see README).", file=sys.stderr)
            return 2
        except (anthropic.APIError, RuntimeError) as e:
            print(f"Analysis failed: {e}", file=sys.stderr)
            return 1

    # 3. Render
    from .report import render_html
    out = Path(args.out) if args.out else HERE / "reports" / f"{video['id']}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(video, report, lookup, usage), encoding="utf-8")
    if args.json:
        out.with_suffix(".json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(f"Report written to {out}")
    print(f"\n{report.headline}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

