#!/usr/bin/env python3
"""Experiment log: what the agent recommended, what it expected, what happened.

Closes the loop between a decision and its outcome. Before publishing, register
the hypothesis and the numbers you expect; after 7 and 28 days, record what the
channel actually measured. `summary` then answers the question that matters
about the coach itself: how often did its recommendations beat the channel's
usual, and how far off were its forecasts?

  add      register a hypothesis before publishing
  measure  record the actual numbers for a window (7d, 28d...)
  list     show the log
  summary  recommendation hit rate and forecast error

Everything lives in data/history/experiments.json (local, git-ignored). The
tool measures nothing by itself: the actuals come from yt_video_stats.py /
yt_video_analytics.py / Studio, passed in by the caller.

An experiment is NOT a causal test. One video that beats the baseline after a
new title does not show the title did it (topic, timing and traffic moved too).
`summary` reports hit rates and errors, never causes.
"""
import json
import os
import statistics
from datetime import datetime

from lib import base  # noqa: F401
from lib.contract import (DATA_DIR, EXIT_NO_DATA, SOURCE_CONFIG,
                          SOURCE_DERIVED, ToolError, emit, envelope, main, parser)

TOOL = "experiments"
LOG = DATA_DIR / "history" / "experiments.json"
METRICS = ("views", "ctr_pct", "retention_30s_pct")


def _load() -> list[dict]:
    if not LOG.exists():
        return []
    return json.loads(LOG.read_text(encoding="utf-8"))


def _save(items: list[dict]) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    tmp = LOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, LOG)  # atomic: a crash cannot leave half a log


def _next_id(items: list[dict]) -> str:
    n = max((int(i["id"].split("-")[1]) for i in items), default=0) + 1
    return f"EXP-{n:03d}"


def _get(items: list[dict], exp_id: str) -> dict:
    for i in items:
        if i["id"] == exp_id:
            return i
    raise ToolError(f"No experiment {exp_id}.", EXIT_NO_DATA,
                    "Run `experiments.py list` for the ids.")


def _expected_views(e: dict, window: str):
    return (e.get("expected") or {}).get(f"views_{window}")


def summarise(items: list[dict], window: str = "7d") -> dict:
    """Hit rate and forecast error over experiments measured in `window`.

    hit        actual views >= the channel baseline recorded at registration
    forecast   |actual - expected| / actual, over those that stated an expectation
    """
    rows = []
    for e in items:
        actual = (e.get("actual") or {}).get(window, {}).get("views")
        base_v = e.get("baseline_views")
        if actual is None:
            continue
        exp_v = _expected_views(e, window)
        rows.append({
            "id": e["id"], "actual": actual, "baseline": base_v, "expected": exp_v,
            "hit": (actual >= base_v) if base_v else None,
            "abs_pct_error": (round(abs(actual - exp_v) / actual * 100, 1)
                              if exp_v is not None and actual else None),
        })
    judged = [r for r in rows if r["hit"] is not None]
    errs = [r["abs_pct_error"] for r in rows if r["abs_pct_error"] is not None]
    n = len(judged)
    return {
        "window": window,
        "registered": len(items),
        "pending": sum(1 for e in items if e.get("status") == "pending"),
        "measured": len(rows),
        "judged_vs_baseline": n,
        "hits": sum(r["hit"] for r in judged),
        "hit_rate_pct": round(sum(r["hit"] for r in judged) / n * 100, 1) if n else None,
        "median_forecast_error_pct": round(statistics.median(errs), 1) if errs else None,
        "forecasts_scored": len(errs),
        "confidence": ("low" if n < 10 else "medium" if n < 30 else "high"),
        "rows": rows,
    }


def run():
    p = parser(__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="register a hypothesis before publishing")
    a.add_argument("--topic", required=True)
    a.add_argument("--hypothesis", required=True,
                   help="what you expect to happen, and why")
    a.add_argument("--title", default="")
    a.add_argument("--thumbnail", default="", help="thumbnail text / concept")
    a.add_argument("--pillar", default="")
    a.add_argument("--video-id", default="", help="once it is published")
    a.add_argument("--baseline-views", type=float,
                   help="the channel's usual views at this age (e.g. the median "
                        "of recent videos at 7 days). Without it no hit/miss "
                        "can be judged later.")
    a.add_argument("--expect-views-7d", type=float)
    a.add_argument("--expect-views-28d", type=float)
    a.add_argument("--expect-ctr", type=float, help="expected CTR, %%")
    a.add_argument("--expect-retention-30s", type=float, help="expected, %%")

    m = sub.add_parser("measure", help="record actual numbers for a window")
    m.add_argument("id")
    m.add_argument("--window", required=True, choices=["24h", "7d", "28d"])
    m.add_argument("--views", type=float, required=True)
    m.add_argument("--ctr", type=float)
    m.add_argument("--retention-30s", type=float)
    m.add_argument("--video-id", default="")
    m.add_argument("--note", default="",
                   help="what else changed (topic, timing, traffic source)")

    ls = sub.add_parser("list", help="show the log")
    ls.add_argument("--status", choices=["pending", "measured", "all"], default="all")

    sm = sub.add_parser("summary", help="hit rate and forecast error")
    sm.add_argument("--window", choices=["24h", "7d", "28d"], default="7d")

    args = p.parse_args()
    items = _load()

    if args.cmd == "add":
        e = {
            "id": _next_id(items), "created": datetime.now().isoformat(timespec="seconds"),
            "topic": args.topic, "hypothesis": args.hypothesis,
            "title": args.title, "thumbnail_text": args.thumbnail,
            "pillar": args.pillar, "video_id": args.video_id or None,
            "baseline_views": args.baseline_views,
            "expected": {k: v for k, v in {
                "views_7d": args.expect_views_7d, "views_28d": args.expect_views_28d,
                "ctr_pct": args.expect_ctr,
                "retention_30s_pct": args.expect_retention_30s}.items() if v is not None},
            "actual": {}, "status": "pending",
        }
        items.append(e)
        _save(items)
        env = envelope(TOOL, SOURCE_CONFIG, e, {"cmd": "add"}, False, notes=[
            "Your own record of what was expected, not a measurement.",
            "Measure it at 24h, 7d and 28d with `experiments.py measure`."])
        emit(env, args, lambda x: f"Registered {e['id']}: {e['topic']}")

    elif args.cmd == "measure":
        e = _get(items, args.id)
        if args.video_id:
            e["video_id"] = args.video_id
        e.setdefault("actual", {})[args.window] = {
            k: v for k, v in {"views": args.views, "ctr_pct": args.ctr,
                              "retention_30s_pct": args.retention_30s,
                              "measured_at": datetime.now().isoformat(timespec="seconds"),
                              "note": args.note or None}.items() if v is not None}
        e["status"] = "measured"
        _save(items)
        env = envelope(TOOL, SOURCE_CONFIG, e, {"cmd": "measure"}, False, notes=[
            "The figures are whatever you passed in; take them from "
            "yt_video_stats / yt_video_analytics / Studio and cite that source.",
            "A result is not a cause. Note what else changed."])
        emit(env, args, lambda x: f"Recorded {args.window} for {e['id']}")

    elif args.cmd == "list":
        shown = [i for i in items if args.status == "all" or i.get("status") == args.status]
        env = envelope(TOOL, SOURCE_CONFIG, shown, {"status": args.status}, False)
        emit(env, args, lambda x: base.md_header(x) + "\n" + base.md_table(
            [{"id": i["id"], "topic": i["topic"], "status": i["status"],
              "video_id": i.get("video_id")} for i in shown]))

    else:
        s = summarise(items, args.window)
        env = envelope(TOOL, SOURCE_DERIVED, s, {"window": args.window}, False, notes=[
            "`hit_rate_pct` = share of measured experiments whose views reached "
            "the baseline you registered. It says how often the recommendations "
            "landed above the channel's usual, NOT that the recommendation "
            "caused it.",
            "`median_forecast_error_pct` = median |actual - expected| / actual.",
            "Below 10 judged experiments the rate is an anecdote "
            "(`confidence: low`): do not draw conclusions yet."])
        emit(env, args, lambda x: base.md_header(x) + "\n" + base.md_table(
            [{"field": k, "value": v} for k, v in s.items() if k != "rows"]))


if __name__ == "__main__":
    main(TOOL, run)
