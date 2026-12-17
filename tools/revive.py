#!/usr/bin/env python3
"""Which published videos deserve a second look, and what to test first.

Crosses your own analytics (views, retention, subscribers per 1,000 views) with
the Studio CTR you ingested, and compares each video with YOUR channel's medians
over the same window. It produces HYPOTHESES TO TEST, never a cause:

  many impressions + low CTR            test another thumbnail or title
  good retention + low CTR              the content holds, the packaging may not
  high CTR + low retention              the promise may not match the content
  views above median + few subs         look at who arrives and at the call to action

Needs `ingest_studio_csv.py` for the CTR rules; without it only the subscriber
rule can run, and the output says so. Videos under 30 days old are left out:
they have not finished moving.
"""
import json
import statistics

from lib import base  # noqa: F401
from lib import cache, yt_data
from lib import yt_analytics as ya
from lib.contract import DATA_DIR, EXIT_NO_DATA, SOURCE_DERIVED, ToolError, emit, envelope, main, parser

TOOL = "revive"
MIN_AGE = 30
CTR_FILE = DATA_DIR / "history" / "studio_ctr.json"


def _med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def diagnose(rows: list[dict], ctr: dict[str, dict]) -> dict:
    """`rows`: video_id, title, views, averageViewPercentage, subscribersGained, age_days."""
    rows = [r for r in rows if (r.get("age_days") is None or r["age_days"] >= MIN_AGE)
            and r.get("views")]
    for r in rows:
        r["subs_per_1k"] = round(r.get("subscribersGained", 0) / r["views"] * 1000, 2)
        c = ctr.get(r["video_id"]) or {}
        r["ctr_pct"], r["impressions"] = c.get("ctr_pct"), c.get("impressions")
    m = {"views": _med(r["views"] for r in rows),
         "retention": _med(r.get("averageViewPercentage") for r in rows),
         "subs_per_1k": _med(r["subs_per_1k"] for r in rows),
         "ctr": _med(r["ctr_pct"] for r in rows),
         "impressions": _med(r["impressions"] for r in rows)}
    out = []
    for r in rows:
        hyp = []
        ctr_v, ret = r["ctr_pct"], r.get("averageViewPercentage")
        if ctr_v is not None and m["ctr"]:
            low, high = ctr_v < 0.75 * m["ctr"], ctr_v >= 1.15 * m["ctr"]
            if low and r["impressions"] and m["impressions"] and r["impressions"] >= m["impressions"]:
                hyp.append("Many impressions and CTR well below your median: test another "
                           "thumbnail or title.")
            if ctr_v < 0.9 * m["ctr"] and ret and m["retention"] and ret >= 1.15 * m["retention"]:
                hyp.append("Retention is high but CTR is low: the content holds people; "
                           "the packaging may be what limits it.")
            if high and ret and m["retention"] and ret < 0.85 * m["retention"]:
                hyp.append("CTR is high but retention is low: check that the promise matches "
                           "what the video delivers.")
        if (m["subs_per_1k"] and r["views"] >= m["views"]
                and r["subs_per_1k"] < 0.5 * m["subs_per_1k"]):
            hyp.append("Views above your median but few subscribers per 1,000 views: "
                       "look at who arrives and at the call to action.")
        if hyp:
            out.append({"video_id": r["video_id"], "title": r.get("title"),
                        "views": r["views"], "retention_pct": ret, "ctr_pct": ctr_v,
                        "impressions": r["impressions"], "subs_per_1k": r["subs_per_1k"],
                        "age_days": r.get("age_days"), "hypotheses": hyp})
    return {"videos_considered": len(rows), "medians": m,
            "ctr_rules_ran": m["ctr"] is not None, "candidates": out}


def run():
    p = parser(__doc__)
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--limit", type=int, default=50)
    args = p.parse_args()

    def fetch():
        rows = ya.top_videos(args.days, args.limit)
        meta = {s["video_id"]: s for s in yt_data.video_stats([r["video_id"] for r in rows])}
        from datetime import datetime, timezone
        for r in rows:
            s = meta.get(r["video_id"], {})
            r["title"] = s.get("title", "?")
            try:
                r["age_days"] = (datetime.now(timezone.utc) - datetime.fromisoformat(
                    s["published_at"].replace("Z", "+00:00"))).days
            except (KeyError, ValueError):
                r["age_days"] = None
        return rows
    rows, hit = cache.memo("own_analytics", f"{TOOL}:{args.days}:{args.limit}", fetch,
                           not args.no_cache)
    if not rows:
        raise ToolError("No video analytics in this window.", EXIT_NO_DATA)
    ctr = {}
    if CTR_FILE.exists():
        ctr = {v["video_id"]: v for v in json.loads(CTR_FILE.read_text())["videos"]}
    data = diagnose(rows, ctr)
    notes = ["Hypotheses to test, not causes: one metric never explains a video.",
             "Medians are YOUR channel's over the same window; a niche benchmark is "
             "not used. Videos under 30 days old are excluded."]
    if not data["ctr_rules_ran"]:
        notes.append("NO CTR data: only the subscriber rule ran. Ingest a Studio CSV "
                     "(ingest_studio_csv.py) to unlock the packaging rules.")
    emit(envelope(TOOL, SOURCE_DERIVED, data, {"days": args.days}, hit, notes=notes), args,
         lambda e: base.md_header(e) + "\n" + base.md_table(
             e["data"]["candidates"], ["title", "views", "ctr_pct", "retention_pct", "subs_per_1k"]))


if __name__ == "__main__":
    main(TOOL, run)
