#!/usr/bin/env python3
"""Where the story loses people: the retention curve read against the transcript.

yt_retention tells you WHERE viewers leave (a timestamp); the transcript tells
you WHAT was being said there. This lines them up: for every concentrated exit
and every rewatch peak it shows the words around that moment, and it measures
the first 30 seconds (the hook) on its own.

  python3 tools/analyze_storytelling.py --video ID

Needs the authorised channel's retention and a transcript (cached captions or
local whisper, see yt_transcript.py). Offline: --retention-json and
--transcript-json take files instead.

It reports what happened and what was said at that point. It does NOT say why
people left: a drop under a configuration step is a lead, not a diagnosis, and
one video proves nothing about a pattern. Compare several videos before calling
something a habit.
"""
import json
from pathlib import Path

from lib import base  # noqa: F401
from lib import cache, yt_data
from lib import yt_analytics as ya
from lib.contract import (DATA_DIR, EXIT_NO_DATA, SOURCE_DERIVED, ToolError, emit,
                          envelope, main, parser)

TOOL = "analyze_storytelling"
DROP = 1.5       # % of the audience lost between two consecutive points
PEAK = 0.5       # % gained back between two consecutive points (a rewatch)
WINDOW_S = 12    # seconds of transcript shown either side of a moment


def _clock(s: float) -> str:
    s = int(round(s))
    return f"{s // 60}:{s % 60:02d}"


def words_at(segments: list[dict], t: float, window: int = WINDOW_S) -> str:
    """The transcript within `window` seconds of t. Segments carry their start `t`."""
    near = [s["text"] for s in segments if t - window <= s["t"] <= t + window]
    return " ".join(near).strip()


def cross(points: list[dict], segments: list[dict], duration_s: float,
          drop: float = DROP, peak: float = PEAK) -> dict:
    """`points`: [{ratio 0..1, audience_pct}] ordered by ratio."""
    ev, prev = [], None
    for pt in points:
        t = pt["ratio"] * duration_s
        if prev is not None:
            delta = pt["audience_pct"] - prev["audience_pct"]
            if -delta >= drop:
                ev.append({"kind": "exit", "at_s": round(t), "moment": _clock(t),
                           "audience_lost_pts": round(-delta, 2),
                           "audience_left_pct": pt["audience_pct"],
                           "words": words_at(segments, t)})
            elif delta >= peak:
                ev.append({"kind": "rewatch", "at_s": round(t), "moment": _clock(t),
                           "audience_gained_pts": round(delta, 2),
                           "words": words_at(segments, t)})
        prev = pt
    ev.sort(key=lambda e: -(e.get("audience_lost_pts") or e.get("audience_gained_pts")))

    # The hook: how much of the audience survives the first 30 seconds.
    hook = None
    if duration_s and points:
        at30 = min(points, key=lambda p: abs(p["ratio"] * duration_s - 30))
        hook = {"audience_at_30s_pct": at30["audience_pct"],
                "lost_in_first_30s_pts": round(points[0]["audience_pct"]
                                               - at30["audience_pct"], 2),
                "opening_words": words_at(segments, 15, 15)}
    return {"duration": _clock(duration_s), "hook": hook,
            "exits": [e for e in ev if e["kind"] == "exit"][:8],
            "rewatches": [e for e in ev if e["kind"] == "rewatch"][:5],
            "points_analysed": len(points)}


def run():
    p = parser(__doc__)
    p.add_argument("--video", required=True)
    p.add_argument("--days", type=int, default=365)
    p.add_argument("--drop", type=float, default=DROP)
    p.add_argument("--retention-json", help="file with the raw retention rows")
    p.add_argument("--transcript-json", help="file with {segments:[{t,text}]}")
    p.add_argument("--duration-s", type=float, help="needed with --retention-json")
    args = p.parse_args()

    if args.retention_json:
        rows = json.loads(Path(args.retention_json).read_text())
        duration = args.duration_s
        if not duration:
            raise ToolError("--duration-s is required with --retention-json.", EXIT_NO_DATA)
    else:
        rows, _ = cache.memo("own_analytics", f"yt_retention_raw:{args.video}:{args.days}",
                             lambda: ya.retention(args.video, args.days), not args.no_cache)
        meta = yt_data.video_stats([args.video])
        duration = meta[0]["duration_s"] if meta else 0
    if not rows or not duration:
        raise ToolError(f"No retention data or duration for {args.video}.", EXIT_NO_DATA,
                        "Too new, too few views, or not on the authorised channel.")
    points = [{"ratio": r["elapsedVideoTimeRatio"],
               "audience_pct": round(r["audienceWatchRatio"] * 100, 2)} for r in rows]

    if args.transcript_json:
        seg = json.loads(Path(args.transcript_json).read_text())
        segments = seg["segments"] if isinstance(seg, dict) else seg
    else:
        saved = next((f for f in (DATA_DIR / "transcripts").glob(f"{args.video}.*.json")), None)
        if not saved:
            raise ToolError("No transcript for this video.", EXIT_NO_DATA,
                            f"Run `python3 tools/yt_transcript.py --video {args.video}` first.")
        segments = json.loads(saved.read_text(encoding="utf-8"))["segments"]

    data = cross(points, segments, duration, args.drop)
    env = envelope(TOOL, SOURCE_DERIVED, {"video_id": args.video, **data},
                   {"drop": args.drop}, False, notes=[
        "Retention is real (YouTube Analytics); the transcript is real; the "
        "alignment is computed. What it does NOT give is the reason people left.",
        "An exit is >= the drop threshold of audience in one point (1% of the "
        "video). Shorter videos have coarser points.",
        "One video is one case. A pattern needs the same signature in several.",
        "Words are the transcript within +/-12 s of the moment; auto-captions "
        "can be wrong, and what was SHOWN on screen is not in the transcript.",
    ])
    emit(env, args, lambda e: base.md_header(e) + "\n" + base.md_table(
        e["data"]["exits"], ["moment", "audience_lost_pts", "audience_left_pct", "words"]))


if __name__ == "__main__":
    main(TOOL, run)
