#!/usr/bin/env python3
"""A fictional channel to try the harness without Google Cloud, OAuth or keys.

Generates, under data/demo/, a made-up Spanish-language channel about gluten-free
baking and eight made-up channels around it: a competitor board, two readings of
every video a week apart (so the trend radar has something to measure), channel
snapshots, Studio CTR observations and a few newsletter conversions.

EVERYTHING IS INVENTED. The channels, titles, numbers and IDs describe no real
channel or video, and nothing here is evidence about YouTube. It exists so that
topic_tam, trend_radar, market_gaps, history, goals and score_packaging can be
run end to end and their output read.

Nothing outside data/demo/ is touched: the demo uses its own database and config
through YT_AGENT_DB and YT_AGENT_CONFIG, which this tool prints for you to copy.
"""
import json
import random
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from lib import base  # noqa: F401
from lib import database
from lib.contract import DATA_DIR, SOURCE_CONFIG, emit, envelope, main, parser

TOOL = "demo"
OUT = DATA_DIR / "demo"

CHANNELS = [  # key, title, subs, home?
    ("demo_panadera", "Demo: La Panadera Sin Gluten", 42000, True),
    ("demo_celiaca", "Demo: Celíaca en Casa", 18000, True),
    ("demo_harina", "Demo: Harinas y Más", 9000, True),
    ("demo_glutenfree_us", "Demo: Gluten Free Kitchen", 380000, False),
    ("demo_bakers_uk", "Demo: Bake It Free", 150000, False),
    ("demo_coeliac_au", "Demo: Coeliac Cook", 64000, False),
    ("demo_mia", "Demo: Mi Cocina Fácil", 25000, True),  # your own channel
]
TOPICS_ES = ["pan de molde sin gluten", "masa madre sin gluten", "harinas sin gluten",
             "pizza sin gluten", "bizcocho sin gluten", "primeros pasos con la celiaquía"]
TOPICS_EN = ["gluten free sourdough", "gluten free bread without eggs",
             "gluten free pizza dough", "gluten free flour blend", "celiac first month"]
FRAMES_ES = ["Cómo hacer {t} que no se desmorona", "{t}: el error que todos cometen",
             "Probé {t} durante una semana", "{t} para principiantes"]
FRAMES_EN = ["How I make {t} that actually works", "{t}: the mistake everyone makes",
             "I tested {t} for a week", "{t} for beginners"]


def build(out: Path, seed: int = 7) -> dict:
    rnd = random.Random(seed)
    if out.exists():
        shutil.rmtree(out)
    (out / "board" / "ch").mkdir(parents=True)
    now = datetime.now(timezone.utc)
    channels, all_videos, n = [], [], 0
    for key, title, subs, home in CHANNELS:
        base_views = int(subs * rnd.uniform(0.05, 0.25))
        vids = []
        for i in range(rnd.randint(9, 14)):
            topic = rnd.choice(TOPICS_ES if home else TOPICS_EN)
            frame = rnd.choice(FRAMES_ES if home else FRAMES_EN)
            age = rnd.randint(3, 170)
            boost = rnd.choice([1, 1, 1, 1.2, 2.5, 4]) if topic in (
                "gluten free sourdough", "masa madre sin gluten") else rnd.choice([0.6, 0.8, 1, 1, 1.3])
            views = int(base_views * boost * rnd.uniform(0.7, 1.3))
            n += 1
            vids.append({"id": f"demo_{n:06d}", "ch": key, "title": frame.format(t=topic),
                         "published_at": (now - timedelta(days=age)).isoformat(timespec="seconds"),
                         "views": views, "ratio": None, "vph": round(views / (age * 24), 1),
                         "lpk": round(rnd.uniform(15, 30), 1), "like_share": 1.0, "paid": False,
                         "ad_suspect": False, "duration": "12:30", "thumb": None})
        med = sorted(v["views"] for v in vids)[len(vids) // 2]
        for v in vids:
            v["ratio"] = round(v["views"] / med, 2)
        own = key == "demo_mia"
        channels.append({"key": key, "ref": key, "channel_id": key, "handle": f"@{key}",
                         "title": title, "subs": subs, "avatar": None, "median_views": med,
                         "median_lpk": 22.0, "n_videos": len(vids), "own": own})
        (out / "board" / "ch" / f"{key}.json").write_text(json.dumps(vids, ensure_ascii=False))
        all_videos += vids
    (out / "board" / "index.json").write_text(json.dumps({
        "generated_at": now.isoformat(timespec="seconds"), "source": "derived", "lang": "es",
        "window_days": 183, "min_seconds": 181, "ad_like_share": 0.3, "channels": channels,
        "_fictional": True}, ensure_ascii=False))
    (out / "config.json").write_text(json.dumps({
        "language": "es", "region": "es", "outlier_playlist_id": None,
        "channel_context": "FICTIONAL demo channel about gluten-free baking.",
        "discovery": {"min_ratio": 3.0, "min_views": 5000, "max_days": 180,
                      "min_duration_s": 240}}, indent=2))

    # Two readings a week apart: the second grows, sourdough faster.
    db = out / "youtube.db"
    con = database.connect(db)
    old, new = (now - timedelta(days=7)).isoformat(timespec="seconds"), now.isoformat(timespec="seconds")
    for v in all_videos:
        grow = 1.25 if "gluten free sourdough" in v["title"].lower() or "masa madre" in v["title"].lower() else rnd.uniform(1.01, 1.08)
        for at, factor in ((old, 1 / grow), (new, 1.0)):
            database.add_video_observations(con, [{
                "channel_key": v["ch"], "video_id": v["id"], "title": v["title"],
                "published_at": v["published_at"], "views": int(v["views"] * factor),
                "own": v["ch"] == "demo_mia"}], at)
    for i, d in enumerate((60, 30, 0)):
        database.add_snapshot(con, {"date": (now - timedelta(days=d)).strftime("%Y-%m-%d"),
            "taken_at": (now - timedelta(days=d)).isoformat(timespec="seconds"),
            "channel_id": "demo_mia", "window_days": 28, "top_days": 90,
            "subs": 25000 + i * 400, "views": 30000 + i * 3000, "net_subs": 400, "channel": "Demo"})
    mine = [v for v in all_videos if v["ch"] == "demo_mia"]
    for v in mine[:4]:
        database.add_studio_observations(con, [{
            "video_id": v["id"], "ctr_pct": round(rnd.uniform(3, 8), 1),
            "impressions": rnd.randint(8000, 60000), "period_end": now.strftime("%Y-%m-%d"),
            "content_version": "original"}])
    database.add_conversion(con, mine[0]["id"], "newsletter", 150, "demo")
    database.add_conversion(con, mine[1]["id"], "newsletter", 20, "demo")
    return {"videos": len(all_videos), "channels": len(channels), "own_videos": len(mine),
            "own_video_ids": [v["id"] for v in mine[:2]], "dir": str(out)}


def run():
    p = parser(__doc__)
    p.add_argument("--out", default=str(OUT))
    args = p.parse_args()
    out = Path(args.out)
    info = build(out)
    env_vars = f"YT_AGENT_DB={out}/youtube.db YT_AGENT_CONFIG={out}/config.json"
    data = {**info, "fictional": True, "try": [
        f"{env_vars} python3 tools/topic_tam.py --board {out}/board --topic 'Sourdough::sourdough|masa madre' --md",
        f"{env_vars} python3 tools/trend_radar.py --topic 'Sourdough::sourdough|masa madre' --topic 'Pizza::pizza' --md",
        f"{env_vars} python3 tools/market_gaps.py --board {out}/board --concept 'Bread without eggs::without eggs|sin huevo' --md",
        f"{env_vars} python3 tools/history.py --md snapshots",
        f"{env_vars} python3 tools/goals.py --md report",
        "python3 tools/score_packaging.py --title 'Cómo hacer pan sin gluten que no se desmorona' --thumb-text 'Sin migas' --pillar-terms 'pan,gluten'"]}
    emit(envelope(TOOL, SOURCE_CONFIG, data, {"seed": 7}, False, notes=[
        "FICTIONAL DATA. Nothing here describes a real channel or video and it is "
        "not evidence about YouTube.",
        "Copy the commands in `try` (they set YT_AGENT_DB and YT_AGENT_CONFIG so the "
        "demo never mixes with your real data)."]), args,
        lambda e: "\n".join(e["data"]["try"]))


if __name__ == "__main__":
    main(TOOL, run)
