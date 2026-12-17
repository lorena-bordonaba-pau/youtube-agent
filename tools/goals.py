#!/usr/bin/env python3
"""Judge videos by what they do for the business, not only by views.

A video with 50,000 views and 20 newsletter sign-ups can be worth less than one
with 8,000 and 150. This records the conversions you measure elsewhere (GA4,
your newsletter platform, Stripe, your CRM) against each video and reports them
per 1,000 views.

  record  --video ID --goal newsletter --value 150 --source "ConvertKit, UTM"
  report  [--goal newsletter]
  utm     --video ID --url https://example.com/x [--goal newsletter]

The tool does not connect to those services: you bring the number, with its
source. Attribution through UTMs is partial (people who type the URL later are
invisible), so a conversion count is a floor, not the truth.
"""
from urllib.parse import urlencode, urlparse, urlunparse, parse_qsl

from lib import base  # noqa: F401
from lib import database
from lib.contract import SOURCE_CONFIG, SOURCE_DERIVED, ToolError, EXIT_NO_DATA, emit, envelope, main, parser

TOOL = "goals"


def utm(url: str, video_id: str, goal: str = "") -> str:
    """The link to put in a video's description, tagged so it can be attributed."""
    u = urlparse(url)
    q = dict(parse_qsl(u.query))
    q.update({"utm_source": "youtube", "utm_medium": "video", "utm_campaign": video_id})
    if goal:
        q["utm_content"] = goal
    return urlunparse(u._replace(query=urlencode(q)))


def report(con, goal: str | None = None) -> list[dict]:
    """Per video and goal: total conversions, views reading, conversions per 1,000 views."""
    agg: dict[tuple, dict] = {}
    for c in database.conversions(con, goal):
        a = agg.setdefault((c["video_id"], c["goal"]), {
            "video_id": c["video_id"], "goal": c["goal"], "total": 0.0, "sources": set()})
        a["total"] += c["value"]
        if c["source"]:
            a["sources"].add(c["source"])
    rows = []
    for a in agg.values():
        views = database.latest_views(con, a["video_id"])
        rows.append({"video_id": a["video_id"], "goal": a["goal"], "total": a["total"],
                     "views_known": views,
                     "per_1k_views": round(a["total"] / views * 1000, 2) if views else None,
                     "sources": sorted(a["sources"])})
    return sorted(rows, key=lambda r: (r["per_1k_views"] is None, -(r["per_1k_views"] or 0)))


def run():
    p = parser(__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--video", required=True)
    r.add_argument("--goal", required=True)
    r.add_argument("--value", type=float, required=True)
    r.add_argument("--source", default="")
    r.add_argument("--period-start")
    r.add_argument("--period-end")
    rp = sub.add_parser("report")
    rp.add_argument("--goal")
    u = sub.add_parser("utm")
    u.add_argument("--video", required=True)
    u.add_argument("--url", required=True)
    u.add_argument("--goal", default="")
    args = p.parse_args()

    if args.cmd == "utm":
        emit(envelope(TOOL, SOURCE_CONFIG, {"url": utm(args.url, args.video, args.goal)},
                      {"cmd": "utm"}), args, lambda e: e["data"]["url"])
    con = database.connect()
    if args.cmd == "record":
        database.add_conversion(con, args.video, args.goal, args.value, args.source,
                                args.period_start, args.period_end)
        emit(envelope(TOOL, SOURCE_CONFIG, {"recorded": vars(args) | {"cmd": None}},
                      {"cmd": "record"}, notes=["The value is what you passed in, "
                      "from the source you named; it is not verified here."]), args,
             lambda e: "recorded")
    rows = report(con, args.goal)
    if not rows:
        raise ToolError("No conversions recorded.", EXIT_NO_DATA,
                        "Use `goals.py record` first.")
    emit(envelope(TOOL, SOURCE_DERIVED, rows, {"goal": args.goal}, notes=[
        "`per_1k_views` divides by the last views reading we hold for the video "
        "(from the board or monitor); without one it is null, not 0.",
        "UTM attribution is partial: treat totals as a floor.",
        "A video outperforming another per 1,000 views is not proof that its "
        "content caused it: audience and topic differ."]), args,
        lambda e: base.md_header(e) + "\n" + base.md_table(e["data"]))


if __name__ == "__main__":
    main(TOOL, run)
