#!/usr/bin/env python3
"""Market gaps: what works abroad that your language has not covered yet.

For each concept it compares, over the competitor board's window:
  abroad   videos in another language (clearly foreign titles) that beat their
           own channel's median by --min-ratio, from independent channels
  home     videos in your language on the same concept, and how many of them
           did well

A gap = strong evidence abroad AND little or no supply at home. No API calls:
run competitor_board.py first.

HOW CONCEPTS ARE MATCHED: by regex over titles, so write the concept in the
languages you care about ("agents.*marketing|agentes.*marketing"). This is
lexical, NOT semantic: it will miss a video that expresses the idea with other
words, and no embedding model runs here. A gap is a lead to check by hand
(search the idea in your language), never a verdict.
"""
import json
import statistics
from pathlib import Path

from lib import base  # noqa: F401
from lib import performance, yt_data
from lib.contract import (DATA_DIR, EXIT_NO_DATA, EXIT_USAGE, SOURCE_HEURISTIC,
                          ToolError, emit, envelope, main, parser)
from topic_tam import _age_days, language_of, matches, MIN_AGE_DAYS

TOOL = "market_gaps"
BOARD = DATA_DIR / "reports" / "competitor_board"
MIN_ABROAD_CHANNELS = 2
MAX_HOME_SUPPLY = 2


def assess(videos: list[dict], pattern: str, language: str | None,
           min_ratio: float = 2.0) -> dict:
    hits = [v for v in videos if matches(v["title"], pattern)]
    langs = {id(v): language_of(v["title"], language) for v in hits}

    def mature(v):
        a = _age_days(v)
        return a is None or a >= MIN_AGE_DAYS
    abroad = [v for v in hits if langs[id(v)] == "foreign"]
    home = [v for v in hits if langs[id(v)] == "home"]
    unknown = [v for v in hits if langs[id(v)] == "unknown"]
    strong = [v for v in abroad if (v.get("ratio") or 0) >= min_ratio and mature(v)]
    home_strong = [v for v in home if (v.get("ratio") or 0) >= min_ratio]
    ch_strong = {v["ch"] for v in strong}
    is_gap = (len(strong) >= 2 and len(ch_strong) >= MIN_ABROAD_CHANNELS
              and len(home) <= MAX_HOME_SUPPLY and not home_strong)
    why = []
    if len(ch_strong) < MIN_ABROAD_CHANNELS:
        why.append(f"strong abroad on {len(ch_strong)} channel(s); needs "
                   f">= {MIN_ABROAD_CHANNELS}")
    if len(home) > MAX_HOME_SUPPLY:
        why.append(f"{len(home)} videos already in your language")
    if home_strong:
        why.append("your language already has a video that beat its channel")
    if unknown:
        why.append(f"{len(unknown)} title(s) with no language signal were not counted "
                   "either way: check them by hand")
    pick = lambda vs: [{"title": v["title"], "video_id": v["id"], "channel": v["ch"],
                        "ratio": v["ratio"], "views": v["views"]}
                       for v in sorted(vs, key=lambda v: -(v.get("ratio") or 0))[:3]]
    return {
        "gap": is_gap,
        "abroad_strong": len(strong), "abroad_channels": len(ch_strong),
        "abroad_total": len(abroad), "home_videos": len(home),
        "home_strong": len(home_strong), "language_unknown": len(unknown),
        "abroad_median_ratio": round(statistics.median(
            [v["ratio"] for v in strong]), 2) if strong else None,
        "confidence": performance.confidence(len(strong), len(ch_strong), 3),
        "caveats": why,
        "abroad_examples": pick(strong), "home_examples": pick(home),
    }


def run():
    p = parser(__doc__)
    p.add_argument("--concept", action="append", required=True,
                   help='"Name::regex" (repeatable), written for every language '
                        'you want to match')
    p.add_argument("--min-ratio", type=float, default=2.0)
    p.add_argument("--board", default=str(BOARD))
    args = p.parse_args()

    cfg = yt_data.load_config()
    language = cfg.get("language")
    if (language or "en")[:2] == "en":
        raise ToolError("Your language is English.", EXIT_NO_DATA,
                        "Gaps are measured against another market. Set `language` "
                        "in config/config.json to the language you publish in.")
    board = Path(args.board)
    if not (board / "index.json").exists():
        raise ToolError("No competitor board data.", EXIT_NO_DATA,
                        "Run tools/competitor_board.py first.")
    index = json.loads((board / "index.json").read_text())
    own = next((c for c in index["channels"] if c.get("own") and not c.get("error")), None)
    videos = []
    for f in (board / "ch").glob("*.json"):
        for v in json.loads(f.read_text()):
            if not (own and v["ch"] == own["key"]) and not v.get("ad_suspect"):
                videos.append(v)

    concepts = []
    for c in args.concept:
        if "::" not in c:
            raise ToolError(f"Bad --concept {c!r}.", EXIT_USAGE, 'Use "Name::regex".')
        name, pattern = c.split("::", 1)
        concepts.append({"concept": name.strip(), "pattern": pattern.strip(),
                         **assess(videos, pattern.strip(), language, args.min_ratio)})
    concepts.sort(key=lambda c: (not c["gap"], -c["abroad_strong"]))
    env = envelope(TOOL, SOURCE_HEURISTIC, {
        "board_generated_at": index["generated_at"], "language": language,
        "concepts": concepts}, {"min_ratio": args.min_ratio}, False, notes=[
        "LEXICAL match on titles (regex), not semantic: ideas phrased with other "
        "words are missed. Treat a gap as a lead to verify by searching the idea "
        "in your language.",
        "Language is a heuristic on title words; titles with no signal are "
        "counted as `language_unknown`, never as abroad.",
        "Only the channels on your board are covered: no gap here means none "
        "among them, not none on YouTube.",
        "The adaptation (what you add that the reference video does not) is "
        "editorial judgement; no tool measures it.",
    ])
    emit(env, args, lambda e: base.md_header(e) + "\n" + base.md_table(
        [{k: c[k] for k in ("concept", "gap", "abroad_strong", "abroad_channels",
                            "home_videos", "home_strong", "confidence")}
         for c in e["data"]["concepts"]]))


if __name__ == "__main__":
    main(TOOL, run)
