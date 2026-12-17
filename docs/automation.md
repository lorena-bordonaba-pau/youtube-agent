# Running the agent on a schedule

Nothing in this repository runs by itself. If you want the proactive behaviour
(daily readings, a weekly scan, a check 24 hours after publishing), set it up
yourself with a scheduled task in Claude Code, `cron` or any scheduler. These
are suggestions, not defaults, and every one of them spends YouTube API quota.

| When | What | Command | Quota |
|---|---|---|---|
| Daily | Store a reading of your latest videos | `python3 tools/monitor.py snapshot --recent 10` | low |
| Weekly (e.g. Monday) | Sync the board, so `trend_radar` has two readings | `python3 tools/competitor_board.py --list competitors` | medium |
| Weekly (Friday) | Channel snapshot | `python3 tools/yt_report.py` | low |
| 24 h, 7 d and 28 d after a publish | Place the video in your own range, then record it | `python3 tools/monitor.py review --video ID` then `python3 tools/experiments.py measure EXP-001 --window 7d --views N` | low |
| Monthly | Review pillars and lessons | `/pillars`, `/learnings` | low |

Notes:

- Start with the daily `snapshot` and the weekly board sync: they build the
  history everything else needs. Add the rest once those work.
- A scheduled run that fails (expired token, quota) must fail loudly. Every
  tool exits with a code from `tools/lib/contract.py`: `2` is credentials, `3`
  is quota.
- A scheduled message is only as good as its inputs. Do not let it announce a
  "trend" from a single reading; `trend_radar` already refuses to.
