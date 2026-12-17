#!/usr/bin/env python3
"""Query the local history database (data/history/youtube.db).

  snapshots [--channel-id UC…]   channel snapshots, newest first
  ctr --video ID                 every Studio import of one video, oldest first
  growth --video ID              views of a tracked competitor video over time
  info                           what the database holds

Read-only. Everything here was written by other tools (yt_report,
ingest_studio_csv, competitor_board); this one only reads, so it costs no quota.
A difference between two rows is a difference, not a cause: say what else
changed before attributing it to a new title or thumbnail.
"""
from lib import base  # noqa: F401
from lib import database
from lib.contract import SOURCE_DERIVED, ToolError, EXIT_NO_DATA, emit, envelope, main, parser

TOOL = "history"


def run():
    p = parser(__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshots")
    s.add_argument("--channel-id")
    s.add_argument("--limit", type=int, default=20)
    c = sub.add_parser("ctr")
    c.add_argument("--video", required=True, help="video id")
    g = sub.add_parser("growth")
    g.add_argument("--video", required=True, help="video id")
    sub.add_parser("info")
    args = p.parse_args()

    if not database.DB_PATH.exists() and not database.LEGACY_SNAPSHOTS.exists():
        raise ToolError("No history yet.", EXIT_NO_DATA,
                        "Run yt_report.py, ingest_studio_csv.py or "
                        "competitor_board.py first.")
    con = database.connect()
    notes = []
    if args.cmd == "snapshots":
        data = database.snapshots(con, args.channel_id, args.limit)
        notes.append("Only snapshots with the same channel_id, window_days and "
                     "top_days are comparable with each other.")
    elif args.cmd == "ctr":
        data = database.ctr_history(con, args.video)
        notes.append("CTR values come from Studio exports (real data). Rows "
                     "from different periods or content versions are different "
                     "measurements: compare periods of similar length.")
    elif args.cmd == "growth":
        data = database.view_growth(con, args.video)
        if len(data) < 2:
            notes.append("Fewer than 2 readings: no growth can be computed yet. "
                         "Re-run competitor_board.py later.")
    else:
        data = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("snapshots", "studio_observations", "video_observations")}
        data["path"] = str(database.DB_PATH)
    env = envelope(TOOL, SOURCE_DERIVED, data, {"cmd": args.cmd}, False, notes=notes)
    emit(env, args, lambda e: base.md_header(e) + "\n" + base.md_table(
        e["data"] if isinstance(e["data"], list)
        else [{"field": k, "value": v} for k, v in e["data"].items()]))


if __name__ == "__main__":
    main(TOOL, run)
