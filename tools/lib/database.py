"""Local SQLite store for everything that has a history.

One file, `data/history/youtube.db` (git-ignored with the rest of your channel's
data). It replaces the flat files that were overwritten or could not be
queried: snapshots, Studio CTR observations and, as of this version, a time
series of competitor videos (the raw material for a trend radar: growth needs
two measurements of the same video).

Rules:
* Append-only. A new measurement is a new row; nothing is overwritten, so
  "what happened after I changed the thumbnail?" is a query, not a guess.
* Every row says WHEN it was observed and, where it applies, for which channel
  and period. A figure without those cannot be compared with another.
* Legacy `snapshots.jsonl` / `studio_ctr_observations.jsonl` are imported once
  and left untouched on disk.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from .contract import DATA_DIR

# YT_AGENT_DB points the whole harness at another database (the demo uses it,
# so fictional data can never mix with a real channel's).
DEFAULT_DB_PATH = DATA_DIR / "history" / "youtube.db"
DB_PATH = Path(os.environ.get("YT_AGENT_DB") or DEFAULT_DB_PATH)
LEGACY_SNAPSHOTS = DATA_DIR / "history" / "snapshots.jsonl"
LEGACY_OBSERVATIONS = DATA_DIR / "history" / "studio_ctr_observations.jsonl"

SCHEMA_VERSION = 1

_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS snapshots (
    id           INTEGER PRIMARY KEY,
    channel_id   TEXT,               -- NULL only for legacy rows
    taken_at     TEXT NOT NULL,
    period_end   TEXT,
    window_days  INTEGER,
    top_days     INTEGER,
    subs         INTEGER,
    views        INTEGER,
    net_subs     INTEGER,
    payload      TEXT NOT NULL       -- the full summary as JSON
);
CREATE INDEX IF NOT EXISTS ix_snap ON snapshots(channel_id, window_days, top_days, taken_at);

CREATE TABLE IF NOT EXISTS studio_observations (
    id              INTEGER PRIMARY KEY,
    imported_at     TEXT NOT NULL,
    channel_id      TEXT,
    period_start    TEXT,
    period_end      TEXT,
    video_id        TEXT NOT NULL,
    title           TEXT,
    ctr_pct         REAL,            -- NULL = not in the export, NOT zero
    impressions     INTEGER,
    views           INTEGER,
    content_version TEXT             -- e.g. "thumbnail v2"
);
CREATE INDEX IF NOT EXISTS ix_obs ON studio_observations(video_id, imported_at);

CREATE TABLE IF NOT EXISTS video_observations (
    id           INTEGER PRIMARY KEY,
    observed_at  TEXT NOT NULL,
    channel_key  TEXT NOT NULL,      -- handle or channel id, as the source calls it
    video_id     TEXT NOT NULL,
    title        TEXT,
    published_at TEXT,
    views        INTEGER NOT NULL,
    own          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_vobs ON video_observations(video_id, observed_at);

CREATE TABLE IF NOT EXISTS conversions (
    id          INTEGER PRIMARY KEY,
    recorded_at TEXT NOT NULL,
    video_id    TEXT NOT NULL,
    goal        TEXT NOT NULL,       -- newsletter, sales, leads, subs...
    value       REAL NOT NULL,       -- how many (or how much money)
    source      TEXT,                -- where the figure came from (GA4, Stripe, CRM...)
    period_start TEXT,
    period_end   TEXT
);
CREATE INDEX IF NOT EXISTS ix_conv ON conversions(video_id, goal);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path) if path else DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p)
    con.row_factory = sqlite3.Row
    con.executescript(_DDL)
    con.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),))
    con.commit()
    # Legacy flat files belong to the real channel: never pour them into the
    # demo database or any other.
    if p.resolve() == DEFAULT_DB_PATH.resolve():
        import_legacy(con)
    return con


def _lines(path: Path):
    if not path.exists():
        return
    for l in path.read_text(encoding="utf-8").splitlines():
        if l.strip():
            try:
                yield json.loads(l)
            except json.JSONDecodeError:
                continue


def import_legacy(con: sqlite3.Connection) -> None:
    """One-off, idempotent import of the flat files this DB replaces."""
    if con.execute("SELECT 1 FROM meta WHERE key='legacy_imported'").fetchone():
        return
    for s in _lines(LEGACY_SNAPSHOTS):
        _insert_snapshot(con, s, s.get("taken_at") or s.get("date") or now())
    for o in _lines(LEGACY_OBSERVATIONS):
        _insert_obs(con, o)
    con.execute("INSERT INTO meta VALUES ('legacy_imported', ?)", (now(),))
    con.commit()


# --- snapshots -------------------------------------------------------------

def _insert_snapshot(con, s: dict, taken_at: str) -> None:
    con.execute(
        "INSERT INTO snapshots (channel_id, taken_at, period_end, window_days, top_days,"
        " subs, views, net_subs, payload) VALUES (?,?,?,?,?,?,?,?,?)",
        (s.get("channel_id"), taken_at, s.get("period_end") or s.get("date"),
         s.get("window_days"), s.get("top_days"), s.get("subs"), s.get("views"),
         s.get("net_subs"), json.dumps(s, ensure_ascii=False)))


def add_snapshot(con, summary: dict) -> None:
    _insert_snapshot(con, summary, summary.get("taken_at") or now())
    con.commit()


def _snap(row) -> dict:
    return json.loads(row["payload"])


def last_comparable_snapshot(con, channel_id: str, window_days: int,
                             top_days: int) -> tuple[dict | None, int]:
    """Latest snapshot with the same channel and windows, and how many others
    were skipped. Legacy rows without a channel never match."""
    row = con.execute(
        "SELECT payload FROM snapshots WHERE channel_id=? AND window_days=? AND top_days=?"
        " ORDER BY taken_at DESC, id DESC LIMIT 1",
        (channel_id, window_days, top_days)).fetchone()
    total = con.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
    matching = con.execute(
        "SELECT COUNT(*) FROM snapshots WHERE channel_id=? AND window_days=? AND top_days=?",
        (channel_id, window_days, top_days)).fetchone()[0]
    return (_snap(row) if row else None), total - matching


def snapshots(con, channel_id: str | None = None, limit: int = 50) -> list[dict]:
    q, a = "SELECT payload FROM snapshots", []
    if channel_id:
        q += " WHERE channel_id=?"
        a.append(channel_id)
    q += " ORDER BY taken_at DESC, id DESC LIMIT ?"
    return [_snap(r) for r in con.execute(q, (*a, limit))]


def latest_snapshot(con) -> tuple[dict | None, int]:
    row = con.execute("SELECT payload FROM snapshots ORDER BY taken_at DESC, id DESC LIMIT 1").fetchone()
    return (_snap(row) if row else None), con.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]


# --- Studio observations ---------------------------------------------------

def _insert_obs(con, o: dict) -> None:
    con.execute(
        "INSERT INTO studio_observations (imported_at, channel_id, period_start, period_end,"
        " video_id, title, ctr_pct, impressions, views, content_version)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (o.get("imported_at") or now(), o.get("channel_id"), o.get("period_start"),
         o.get("period_end"), o["video_id"], o.get("title"), o.get("ctr_pct"),
         o.get("impressions"), o.get("views"), o.get("content_version")))


def add_studio_observations(con, rows: list[dict]) -> int:
    for o in rows:
        _insert_obs(con, o)
    con.commit()
    return len(rows)


def ctr_history(con, video_id: str) -> list[dict]:
    """Every import of one video, oldest first: compare periods and versions."""
    return [dict(r) for r in con.execute(
        "SELECT imported_at, period_start, period_end, content_version, ctr_pct,"
        " impressions, views FROM studio_observations WHERE video_id=?"
        " ORDER BY COALESCE(period_end, imported_at), id", (video_id,))]


# --- competitor time series ------------------------------------------------

def add_video_observations(con, rows: list[dict], observed_at: str | None = None) -> int:
    at = observed_at or now()
    con.executemany(
        "INSERT INTO video_observations (observed_at, channel_key, video_id, title,"
        " published_at, views, own) VALUES (?,?,?,?,?,?,?)",
        [(at, r["channel_key"], r["video_id"], r.get("title"), r.get("published_at"),
          int(r["views"]), 1 if r.get("own") else 0) for r in rows])
    con.commit()
    return len(rows)


def view_growth(con, video_id: str) -> list[dict]:
    """Views over time for one video, with the change since the previous reading."""
    out, prev = [], None
    for r in con.execute("SELECT observed_at, views FROM video_observations"
                         " WHERE video_id=? ORDER BY observed_at, id", (video_id,)):
        out.append({"observed_at": r["observed_at"], "views": r["views"],
                    "delta": None if prev is None else r["views"] - prev})
        prev = r["views"]
    return out


# --- business goals --------------------------------------------------------

def add_conversion(con, video_id: str, goal: str, value: float, source: str = "",
                   period_start: str | None = None, period_end: str | None = None) -> None:
    con.execute("INSERT INTO conversions (recorded_at, video_id, goal, value, source,"
                " period_start, period_end) VALUES (?,?,?,?,?,?,?)",
                (now(), video_id, goal, value, source or None, period_start, period_end))
    con.commit()


def conversions(con, goal: str | None = None) -> list[dict]:
    q, a = "SELECT * FROM conversions", []
    if goal:
        q += " WHERE goal=?"
        a.append(goal)
    return [dict(r) for r in con.execute(q + " ORDER BY id", a)]


def latest_views(con, video_id: str) -> int | None:
    """Last views reading we hold for a video, from any source we track."""
    r = con.execute("SELECT views FROM video_observations WHERE video_id=?"
                    " ORDER BY observed_at DESC, id DESC LIMIT 1", (video_id,)).fetchone()
    return r["views"] if r else None
