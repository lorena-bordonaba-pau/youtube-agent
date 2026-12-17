#!/usr/bin/env python3
"""Trend radar: which topics are GROWING among the channels you track.

Competitor outliers tell you what already worked. This looks for what is
starting to: it compares two or more readings of the same videos (the board
stores one per sync in data/history/youtube.db), so it needs the board synced
at least twice, days apart. With a single reading it says so and stops: growth
cannot be inferred from one point.

Per topic it measures, over the window:
  growth       views gained by videos already tracked in the first reading
  velocity     gained views per day, and whether the second half of the window
               was faster than the first (acceleration)
  supply       independent channels and NEW videos per week (saturation)
  home gap     share of the supply that is in your language

`opportunity` is our own ranking (heuristic), not a forecast. A topic with one
channel behind it is flagged: that is a creator's habit, not a trend.
"""
import re
import statistics
from datetime import datetime, timedelta

from lib import base  # noqa: F401
from lib import database, performance, yt_data
from lib.contract import (EXIT_NO_DATA, EXIT_USAGE, SOURCE_HEURISTIC, ToolError,
                          emit, envelope, main, parser)

TOOL = "trend_radar"
MIN_CHANNELS = 3


def _t(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).replace(tzinfo=None)


def load(con, days: int, include_own: bool = False) -> list[dict]:
    """Observations in the window, one list of readings per video."""
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    rows = con.execute(
        "SELECT * FROM video_observations WHERE observed_at >= ?"
        + ("" if include_own else " AND own=0") + " ORDER BY observed_at, id",
        (since,)).fetchall()
    by: dict[str, dict] = {}
    for r in rows:
        v = by.setdefault(r["video_id"], {
            "video_id": r["video_id"], "ch": r["channel_key"], "title": r["title"] or "",
            "published_at": r["published_at"], "readings": []})
        v["readings"].append((r["observed_at"], r["views"]))
    return list(by.values())


def measure(videos: list[dict], pattern: str, language: str | None,
            window_days: int) -> dict:
    from topic_tam import matches, language_of
    hits = [v for v in videos if matches(v["title"], pattern)]
    repeated = [v for v in hits if len(v["readings"]) >= 2]
    gained, vel_first, vel_second, per_video = 0, [], [], []
    for v in repeated:
        (t0, v0), (t1, v1) = v["readings"][0], v["readings"][-1]
        span = max((_t(t1) - _t(t0)).total_seconds() / 86400, 1e-9)
        gained += v1 - v0
        per_video.append({"video_id": v["video_id"], "title": v["title"],
                          "gained": v1 - v0, "per_day": round((v1 - v0) / span, 1)})
        # acceleration needs a midpoint reading
        if len(v["readings"]) >= 3:
            mid = len(v["readings"]) // 2
            (tm, vm) = v["readings"][mid]
            s1 = max((_t(tm) - _t(t0)).total_seconds() / 86400, 1e-9)
            s2 = max((_t(t1) - _t(tm)).total_seconds() / 86400, 1e-9)
            vel_first.append((vm - v0) / s1)
            vel_second.append((v1 - vm) / s2)
    span_days = None
    if repeated:
        firsts = min(_t(v["readings"][0][0]) for v in repeated)
        lasts = max(_t(v["readings"][-1][0]) for v in repeated)
        span_days = round((lasts - firsts).total_seconds() / 86400, 1)

    # supply: videos PUBLISHED in the last 30 days vs the 30 before
    now = datetime.now()
    def pub(v):
        try:
            return _t(v["published_at"])
        except (TypeError, ValueError):
            return None
    recent = [v for v in hits if pub(v) and (now - pub(v)).days <= 30]
    before = [v for v in hits if pub(v) and 30 < (now - pub(v)).days <= 60]
    channels = {v["ch"] for v in hits}
    langs = [language_of(v["title"], language) for v in hits]
    home = sum(l == "home" for l in langs)
    acceleration = None
    if vel_first and vel_second and statistics.median(vel_first) > 0:
        acceleration = round(statistics.median(vel_second) / statistics.median(vel_first), 2)
    out = {
        "videos": len(hits), "channels": len(channels),
        "videos_with_2_readings": len(repeated), "span_days": span_days,
        "views_gained": gained,
        "views_per_day": round(gained / span_days, 1) if span_days else None,
        "acceleration": acceleration,
        "new_videos_30d": len(recent), "new_videos_prev_30d": len(before),
        "supply_change": ("up" if len(recent) > len(before) else
                          "down" if len(recent) < len(before) else "flat"),
        "home_language_share": round(home / len(hits), 2) if hits else None,
        "top_movers": sorted(per_video, key=lambda x: -x["gained"])[:3],
    }
    reasons = []
    if not repeated:
        reasons.append("no video in this topic has two readings yet")
    if len(channels) < MIN_CHANNELS:
        reasons.append(f"only {len(channels)} channel(s): a habit, not a trend")
    out["confidence"] = "low" if reasons else performance.confidence(
        len(repeated), len(channels), 5)
    out["caveats"] = reasons
    out["opportunity"] = _opportunity(out) if not reasons else None
    return out


def _opportunity(m: dict) -> int:
    """0-100 ranking: momentum plus room in your language. Own heuristic."""
    momentum = min(50, (m["views_per_day"] or 0) / 200)           # 10k views/day saturates
    accel = 15 if (m["acceleration"] or 0) > 1.2 else 0
    room = 20 * (1 - (m["home_language_share"] or 0))             # little home supply = gap
    saturation = 15 if m["supply_change"] == "down" else 5 if m["supply_change"] == "flat" else 0
    return max(0, min(100, round(momentum + accel + room + saturation)))


def run():
    p = parser(__doc__)
    p.add_argument("--topic", action="append", required=True,
                   help='"Name::regex" (repeatable; && requires all, as in topic_tam)')
    p.add_argument("--days", type=int, default=45, help="window of readings to use")
    p.add_argument("--include-own", action="store_true")
    args = p.parse_args()

    if not database.DB_PATH.exists():
        raise ToolError("No history yet.", EXIT_NO_DATA,
                        "Sync the competitor board (competitor_board.py) at "
                        "least twice, days apart.")
    con = database.connect()
    videos = load(con, args.days, args.include_own)
    if not videos:
        raise ToolError("No video readings in this window.", EXIT_NO_DATA,
                        "Sync the competitor board first.")
    readings = {len(v["readings"]) for v in videos}
    cfg = yt_data.load_config()
    topics = []
    for t in args.topic:
        if "::" not in t:
            raise ToolError(f"Bad --topic {t!r}.", EXIT_USAGE, 'Use "Name::regex".')
        name, pattern = t.split("::", 1)
        topics.append({"topic": name.strip(), **measure(videos, pattern.strip(),
                                                         cfg.get("language"), args.days)})
    topics.sort(key=lambda t: (t["opportunity"] is None, -(t["opportunity"] or 0)))
    env = envelope(TOOL, SOURCE_HEURISTIC, {
        "tracked_videos": len(videos), "max_readings_per_video": max(readings),
        "topics": topics,
    }, {"days": args.days}, False, notes=[
        "OWN RANKING, not a forecast. `opportunity` blends views/day, "
        "acceleration, supply trend and room in your language.",
        "Growth is measured between readings of the same videos. A topic whose "
        "videos have one reading has no growth figure, only a caveat.",
        "Fewer than 3 independent channels: flagged, never scored.",
        "Views gained include what a channel's own audience brings; a topic "
        "growing on one big channel is not market demand.",
    ])
    emit(env, args, lambda e: base.md_header(e) + "\n" + base.md_table(
        [{k: t.get(k) for k in ("topic", "videos", "channels", "views_per_day",
                                 "acceleration", "supply_change", "confidence",
                                 "opportunity")} for t in e["data"]["topics"]]))


if __name__ == "__main__":
    main(TOOL, run)
