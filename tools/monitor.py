#!/usr/bin/env python3
"""Watch your recent uploads: record their views, and review a new one.

  snapshot [--recent 10]       store a reading of your latest videos (history)
  review --video ID [--lookback 8]
                               compare a new video with YOUR previous uploads
                               at the SAME AGE (cumulative views by day N)

`review` is the "I just published, is it working?" check. It does not use a
niche benchmark: it takes your last N long videos, looks at their views over
their first N days (YouTube Analytics daily data) and places the new one in
that range. The verdict is one of:

  too_early      under 2 days old: nothing to judge
  within_range   between your usual low and high at this age
  below_range    under your previous low at this age: investigate packaging first
  above_range    over your previous high

A verdict is a place in YOUR range, not a diagnosis. With fewer than 4 previous
videos the range is too narrow to mean anything and the verdict is withheld.
Run `snapshot` on a schedule (daily is plenty) so history accumulates.
"""
from datetime import datetime, timezone

from lib import base  # noqa: F401
from lib import database, yt_data
from lib import yt_analytics as ya
from lib.contract import (EXIT_NO_DATA, SOURCE_API, SOURCE_DERIVED, ToolError, emit,
                          envelope, main, parser)

TOOL = "monitor"
MIN_PAST = 4


def cum_views(daily: list[dict], published: datetime, age_days: int) -> int:
    """Views in the first `age_days` days after publication, from daily rows."""
    total = 0
    for r in daily:
        d = datetime.fromisoformat(r["day"]).replace(tzinfo=timezone.utc)
        if 0 <= (d - published.replace(hour=0, minute=0, second=0, microsecond=0)).days < age_days:
            total += r["views"]
    return total


def verdict(age_days: int, new_cum: int, past: list[int]) -> dict:
    if age_days < 2:
        return {"verdict": "too_early", "reason": "under 2 days old: nothing to judge yet"}
    if len(past) < MIN_PAST:
        return {"verdict": None, "reason": f"only {len(past)} comparable previous videos "
                                           f"(needs {MIN_PAST}): range too narrow"}
    s = sorted(past)
    lo, hi = s[0], s[-1]
    mid = s[len(s) // 2]
    v = "below_range" if new_cum < lo else "above_range" if new_cum > hi else "within_range"
    return {"verdict": v, "your_range_at_this_age": {"low": lo, "median": mid, "high": hi},
            "vs_median": round(new_cum / mid, 2) if mid else None,
            "reason": f"{new_cum} views vs {lo}-{hi} for your previous {len(past)} videos"}


def run():
    p = parser(__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--recent", type=int, default=10)
    r = sub.add_parser("review")
    r.add_argument("--video", required=True)
    r.add_argument("--lookback", type=int, default=8)
    r.add_argument("--min-seconds", type=int, default=181)
    args = p.parse_args()

    if args.cmd == "snapshot":
        vids = yt_data.channel_videos(None, args.recent)
        stats = yt_data.video_stats([v["video_id"] for v in vids])
        ch = yt_data.channel_info()["channel_id"]
        n = database.add_video_observations(database.connect(), [
            {"channel_key": ch, "video_id": s["video_id"], "title": s["title"],
             "published_at": s["published_at"], "views": s["views"], "own": True}
            for s in stats])
        emit(envelope(TOOL, SOURCE_API, {"videos_recorded": n}, {"recent": args.recent},
                      notes=["One reading per video; run it on a schedule so the "
                             "history has more than one point."]), args, lambda e: f"{n} readings")

    own = yt_data.channel_videos(None, args.lookback + 10)
    stats = {s["video_id"]: s for s in yt_data.video_stats([v["video_id"] for v in own]
                                                           + [args.video])}
    if args.video not in stats:
        raise ToolError(f"Video {args.video} not found.", EXIT_NO_DATA)
    new = stats[args.video]
    pub = datetime.fromisoformat(new["published_at"].replace("Z", "+00:00"))
    age = (datetime.now(timezone.utc) - pub).days
    daily = ya.video(args.video, max(age + 2, 3))
    new_cum = cum_views(daily, pub, age)
    past = []
    for v in own:
        s = stats.get(v["video_id"])
        if not s or s["video_id"] == args.video or s["duration_s"] < args.min_seconds:
            continue
        ppub = datetime.fromisoformat(s["published_at"].replace("Z", "+00:00"))
        if ppub >= pub or (datetime.now(timezone.utc) - ppub).days < age + 1:
            continue
        past.append(cum_views(ya.video(s["video_id"], (datetime.now(timezone.utc) - ppub).days + 2),
                              ppub, age))
        if len(past) >= args.lookback:
            break
    out = {"video_id": args.video, "title": new["title"], "age_days": age,
           "views_first_days": new_cum, "previous_videos_used": len(past),
           **verdict(age, new_cum, past)}
    emit(envelope(TOOL, SOURCE_DERIVED, out, {"lookback": args.lookback}, False, notes=[
        "The range is YOUR previous long videos over their first N days "
        "(YouTube Analytics daily views). A place in the range is not a diagnosis.",
        "A new video's early days depend on subscribers notified, time of day and "
        "topic; a 'below_range' is a prompt to look at packaging, not proof."]),
         args, lambda e: f"{e['data']['verdict']}: {e['data']['reason']}")


if __name__ == "__main__":
    main(TOOL, run)
