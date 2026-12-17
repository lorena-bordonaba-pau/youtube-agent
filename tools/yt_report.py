#!/usr/bin/env python3
"""Full channel report, plus a snapshot appended to the history.

Every run appends a line to data/history/snapshots.jsonl, which is what
makes comparing across dates possible. Without that history, "is it going up?"
has no answer the tools can give.

A snapshot is only compared with an earlier one for the SAME channel and the
SAME windows (--days and --top-days). A 90-day run against a 28-day run is not
a drop, it is two different questions.
"""
import json
from datetime import datetime
from pathlib import Path

from lib import base  # noqa: F401
from lib import cache, performance, yt_data
from lib import yt_analytics as ya
from lib.contract import DATA_DIR, SOURCE_API, emit, main, parser, envelope
from yt_traffic import LABELS

TOOL = "yt_report"
SNAPSHOTS = DATA_DIR / "history" / "snapshots.jsonl"


def _snapshots() -> list[dict]:
    if not SNAPSHOTS.exists():
        return []
    out = []
    for l in SNAPSHOTS.read_text(encoding="utf-8").splitlines():
        if l.strip():
            try:
                out.append(json.loads(l))
            except json.JSONDecodeError:
                continue
    return out


def snapshot_previo(channel_id: str, days: int, top_days: int) -> tuple[dict | None, int]:
    """Latest snapshot comparable with this run, and how many were skipped.

    Comparable = same channel_id, same window_days and same top_days. Old
    snapshots written before those fields existed are skipped, not guessed at.
    """
    todos = _snapshots()
    comparables = [s for s in todos
                   if s.get("channel_id") == channel_id
                   and s.get("window_days") == days
                   and s.get("top_days") == top_days]
    return (comparables[-1] if comparables else None), len(todos) - len(comparables)


def run():
    p = parser(__doc__)
    p.add_argument("--days", type=int, default=28)
    p.add_argument("--top-days", type=int, default=90)
    p.add_argument("--no-snapshot", action="store_true",
                   help="do not append to the history")
    args = p.parse_args()

    use_cache = not args.no_cache

    # One cheap call, never cached: the channel id keys every cache entry, so
    # switching accounts can never serve another channel's numbers.
    info = yt_data.channel_info()
    channel_id = info["channel_id"]
    cache_hits: dict[str, bool] = {}

    def f(name, fn, *windows):
        key = f"{TOOL}:{channel_id}:{name}:" + ":".join(str(w) for w in windows)
        value, hit = cache.memo("own_analytics", key, fn, use_cache)
        cache_hits[name] = hit
        return value

    days = f("days", lambda: ya.channel(args.days), args.days)
    top = f("top", lambda: ya.top_videos(args.top_days, 20), args.top_days)
    # Same window as `top`, so the concentration denominator is the whole
    # channel over the period the top videos were ranked in.
    days_top = f("days_top", lambda: ya.channel(args.top_days), args.top_days)
    traffic = f("traffic", lambda: ya.traffic(args.days), args.days)
    demo = f("demo", lambda: ya.demographics(args.top_days), args.top_days)
    geo = f("geo", lambda: ya.geography(args.top_days, 10), args.top_days)

    titulos = {s["video_id"]: s["title"]
               for s in yt_data.video_stats([t["video_id"] for t in top])}
    for t in top:
        t["title"] = titulos.get(t["video_id"], "?")

    views = sum(d["views"] for d in days)
    minutes = sum(d["estimatedMinutesWatched"] for d in days)
    net_subs = sum(d["subscribersGained"] - d["subscribersLost"] for d in days)
    likes = sum(d["likes"] for d in days)
    comentarios = sum(d["comments"] for d in days)

    total_trafico = sum(t["views"] for t in traffic) or 1
    for t in traffic:
        t["fuente"] = LABELS.get(t["insightTrafficSourceType"],
                                    t["insightTrafficSourceType"])
        t["pct"] = round(t["views"] / total_trafico * 100, 1)

    # Concentration: share of the WHOLE channel's views (same period as the
    # ranking) held by the top N videos. The previous version divided by the
    # top-20 sum, which left the rest of the catalogue out of the denominator
    # and made a diversified channel look dependent on two videos.
    total_top_window = sum(d["views"] for d in days_top)
    top_views = [t["views"] for t in top]  # already sorted by -views
    conc = performance.concentration(top_views, total_top_window)
    top20_sum = sum(top_views) or 1
    within_top20 = round(sum(top_views[:2]) / top20_sum * 100, 1)

    summary = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "channel": info["title"],
        "subs": info["subscribers"],
        "total_videos": info["total_videos"],
        "window_days": args.days,
        "views": views,
        "minutes_watched": minutes,
        "net_subs": net_subs,
        "likes_pct": round(likes / views * 100, 2) if views else 0,
        "comments_pct": round(comentarios / views * 100, 2) if views else 0,
        "top_window_days": args.top_days,
        "channel_views_top_window": total_top_window,
        "concentration_top1_pct": conc["top1_pct"],
        "concentration_top2_pct": conc["top2_pct"],
        "concentration_top5_pct": conc["top5_pct"],
        "concentration_top10_pct": conc["top10_pct"],
        "concentration_top20_pct": conc["top20_pct"],
        "top2_share_within_top20_pct": within_top20,
        "top_mean_retention": round(
            sum(t.get("averageViewPercentage", 0) for t in top) / len(top), 1)
        if top else 0,
    }

    previo, skipped = snapshot_previo(channel_id, args.days, args.top_days)
    delta = None
    if previo:
        delta = {k: round(summary[k] - previo[k], 2)
                 for k in ("subs", "views", "net_subs", "concentration_top2_pct")
                 if isinstance(previo.get(k), (int, float))
                 and isinstance(summary.get(k), (int, float))}
        delta["since"] = previo["date"]
        delta["window_days"] = args.days

    # What gets stored carries enough to know later what it measured.
    summary.update({"channel_id": channel_id, "top_days": args.top_days,
                    "taken_at": datetime.now().isoformat(timespec="seconds"),
                    "period_end": datetime.now().strftime("%Y-%m-%d")})
    if not args.no_snapshot:
        SNAPSHOTS.parent.mkdir(parents=True, exist_ok=True)
        with open(SNAPSHOTS, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(summary, ensure_ascii=False) + "\n")

    env = envelope(TOOL, SOURCE_API, {
        "summary": summary,
        "change_since_last_snapshot": delta,
        "top_videos": top,
        "exceptional_retention": [t for t in top
                                  if t.get("averageViewPercentage", 0) > 40],
        "traffic": traffic,
        "demographics": demo[:8],
        "geography": geo,
    }, {"days": args.days, "top_days": args.top_days, "channel_id": channel_id},
        any(cache_hits.values()), notes=[
        "Aggregates (%, net, concentration) are computed (source: derived).",
        f"`cache_hit` is true if ANY section came from cache; per section: "
        f"{json.dumps(cache_hits)}. Cached sections are up to 6 h old.",
        f"`concentration_topN_pct` = views of the top N videos / ALL channel "
        f"views, both over the last {args.top_days} days. "
        "`top2_share_within_top20_pct` is the old figure (share inside the "
        "top 20 only): it says how top-heavy the top 20 is, NOT how dependent "
        "the channel is.",
        "`views`, `net_subs` use the --days window; concentration uses "
        "--top-days. They are different periods on purpose; each says which.",
        ("No earlier snapshot has the same channel and windows "
         f"(days={args.days}, top_days={args.top_days}); no change is shown "
         f"rather than compare unlike periods. {skipped} snapshot(s) skipped."
         if not previo else
         f"Compared with the snapshot of {previo['date']} (same channel and "
         "windows)."),
        "Does NOT include CTR or impressions: they are not in the public API. "
        "For those you need ingest_studio_csv.py.",
    ])

    def md(e):
        d = e["data"]
        r = d["summary"]
        out = [base.md_header(e),
               f"\n# {r['channel']} — {r['date']}\n",
               f"{yt_data.fmt(r['subs'])} subs · {r['total_videos']} videos\n",
               "\n## Estado general\n",
               base.md_table([{"metric": k, "value": v} for k, v in r.items()]),
               ]
        if d["change_since_last_snapshot"]:
            out += ["\n## Change since the previous snapshot\n",
                    base.md_table([{"metric": k, "delta": v} for k, v in
                                   d["change_since_last_snapshot"].items()])]
        out += ["\n## Top videos\n",
                base.md_table(d["top_videos"][:10],
                              ["title", "views", "averageViewPercentage",
                               "subscribersGained"]),
                "\n## Trafico\n",
                base.md_table(d["traffic"], ["fuente", "views", "pct"]),
                "\n## Audiencia\n", base.md_table(d["demographics"]),
                "\n## Geografia\n",
                base.md_table(d["geography"], ["country", "views", "viewsPercent"])]
        return "\n".join(out)

    emit(env, args, md)


if __name__ == "__main__":
    main(TOOL, run)
