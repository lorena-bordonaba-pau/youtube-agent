#!/usr/bin/env python3
"""TAM and expected views for a video topic, from the competitor board's data.

For each topic (a regex over titles) it measures, over the board's 6-month
window: how many videos and channels covered it, the views it moved (the
topic's TAM proxy), and how far above their own channel's median those videos
landed. Then it projects that multiplier onto YOUR channel's median to give a
floor, an expected and a ceiling. No API calls: run competitor_board.py first.
"""
from lib import base  # noqa: F401
from lib import performance, yt_data
import json
import re
import statistics
from pathlib import Path

from lib.contract import (DATA_DIR, EXIT_NO_DATA, EXIT_USAGE, SOURCE_HEURISTIC,
                          ToolError, emit, envelope, main, parser)

TOOL = "topic_tam"
BOARD = DATA_DIR / "reports" / "competitor_board"

# How much a view in a bigger foreign market is worth in yours: views abroad
# are not reachable as-is. 1.0 means no penalty. Measure your own over time and
# set it as `discovery.market_factor` in config/config.json; --market-factor
# overrides it for one run.
MARKET_FACTOR = 1.0

# Rough language call on a title, per language: accents and function words.
# Good enough to split a market, not to label a video. A language missing here
# cannot be split, and every video counts as home.
_WORDS = {
    "es": r"[ñáéíóú¿¡]|\b(de|que|con|para|tu|tus|cómo|como|el|la|los|las|y|en|por|sin|mi)\b",
    "pt": r"[ãõçáéíóúâê]|\b(de|que|com|para|seu|sua|como|o|os|as|e|em|por|sem|meu|não)\b",
    "fr": r"[àâçéèêëîïôûù]|\b(de|que|avec|pour|ton|ta|tes|comment|le|la|les|et|en|par|sans|mon)\b",
    "de": r"[äöüß]|\b(der|die|das|und|mit|für|dein|deine|wie|ein|eine|ohne|mein|nicht)\b",
    "it": r"[àèéìòù]|\b(di|che|con|per|tuo|tua|come|il|lo|la|gli|le|e|in|senza|mio)\b",
}


# English function words, to tell "clearly English" from "no signal at all".
_EN = (r"\b(the|to|how|with|my|i|you|your|is|are|and|for|of|in|this|that|what|"
       r"why|from|on|it|new|just|will|can|best|vs|using|build|built|made)\b")


def language_of(title: str, language: str | None) -> str:
    """"home", "foreign" or "unknown" for a title, relative to the creator's language.

    Only claims "foreign" on positive evidence of English; a title with no
    function words at either side ("Agentes IA: tutorial completo") is
    "unknown", not foreign. English channels and languages not listed have no
    split: everything is home.
    """
    pattern = _WORDS.get((language or "en")[:2])
    if pattern is None:
        return "home"
    native = len(re.findall(pattern, title, re.I))
    english = len(re.findall(_EN, title, re.I))
    if native >= 2 or native > english:
        return "home"
    if english >= 2 and english > native:
        return "foreign"
    return "unknown"


def is_home(title: str, language: str | None) -> bool:
    """Back-compat boolean: only a clearly foreign title is not home. Unknown
    titles are treated as home here; `measure` reports them separately."""
    return language_of(title, language) != "foreign"


def matches(title: str, pattern: str) -> bool:
    """`a && b` means both regexes must match."""
    return all(re.search(p.strip(), title, re.I) for p in pattern.split("&&"))


# A video younger than this has not finished moving: its ratio is not final.
MIN_AGE_DAYS = 14
# Fewer independent channels than this and the "market" is one creator's habit.
MIN_CHANNELS = 3
MIN_VIDEOS = 5


def _age_days(v: dict) -> int | None:
    from datetime import datetime, timezone
    try:
        pub = datetime.fromisoformat(v["published_at"].replace("Z", "+00:00"))
    except (KeyError, ValueError, AttributeError):
        return None
    return (datetime.now(timezone.utc) - pub).days


def measure(videos: list[dict], pattern: str, own_median: float,
            market_factor: float, own_videos: list[dict] | None = None,
            language: str | None = "es", min_age_days: int = MIN_AGE_DAYS) -> dict:
    hits = [v for v in videos if matches(v["title"], pattern)]
    langs = {id(v): language_of(v["title"], language) for v in hits}
    home = [v for v in hits if langs[id(v)] == "home"]
    foreign = [v for v in hits if langs[id(v)] == "foreign"]
    unknown = [v for v in hits if langs[id(v)] == "unknown"]
    home_views = sum(v["views"] for v in home)
    foreign_views = sum(v["views"] for v in foreign)

    # Videos still maturing are left out of the ratio stats (a 3-day-old video
    # sits below its final ratio). Videos with no date are kept.
    def mature(v):
        a = _age_days(v)
        return a is None or a >= min_age_days
    rated = [v for v in hits if v.get("ratio") and mature(v)]
    immature = sum(1 for v in hits if v.get("ratio") and not mature(v))
    ratios = [v["ratio"] for v in rated]
    # Prefer the creator's own market; fall back to everything, saying so.
    basis_vids = [v for v in rated if langs[id(v)] == "home"]
    basis = "home_language"
    if len({v["ch"] for v in basis_vids}) < MIN_CHANNELS or len(basis_vids) < MIN_VIDEOS:
        basis_vids, basis = rated, "all_languages"
    # Each channel weighs the same however much it uploads.
    per_ch: dict[str, int] = {}
    for v in basis_vids:
        per_ch[v["ch"]] = per_ch.get(v["ch"], 0) + 1
    b_ratios = [v["ratio"] for v in basis_vids]
    b_weights = [1 / per_ch[v["ch"]] for v in basis_vids]
    n_ch = len(per_ch)

    out = {
        "videos": len(hits),
        "channels": len({v["ch"] for v in hits}),
        "videos_home": len(home),
        "videos_foreign": len(foreign),
        "videos_language_unknown": len(unknown),
        "videos_immature_excluded": immature,
        # TAM proxy: what the topic moved in 6 months. Foreign views scaled
        # down to the creator's market; titles with no language signal are
        # left out rather than guessed (see videos_language_unknown).
        "tam_views_6m": int(home_views + foreign_views / market_factor),
        "views_home_6m": home_views,
        "views_foreign_6m": foreign_views,
        "median_views": int(statistics.median([v["views"] for v in hits])) if hits else 0,
        "median_ratio": round(statistics.median(ratios), 2) if ratios else None,
        "share_2x": round(sum(r >= 2 for r in ratios) / len(ratios), 2) if ratios else None,
        "top": [{"title": v["title"], "video_id": v["id"], "ratio": v["ratio"],
                 "views": v["views"]}
                for v in sorted(hits, key=lambda v: -(v.get("ratio") or 0))[:3]],
    }
    # Your own track record on the topic beats any market projection.
    mine = [v for v in (own_videos or []) if matches(v["title"], pattern)]
    out["own"] = {
        "videos": len(mine),
        "median_views": int(statistics.median([v["views"] for v in mine])) if mine else None,
        "best": max(({"title": v["title"], "video_id": v["id"], "views": v["views"]}
                     for v in mine), key=lambda x: x["views"], default=None),
    }
    if len(b_ratios) >= MIN_VIDEOS and n_ch >= MIN_CHANNELS and own_median:
        wm = performance.weighted_percentile(b_ratios, b_weights, 0.5)
        out["expected"] = {
            # p25 / p90 of the channel-weighted ratios. NOT hard bounds: a
            # single video can land outside them.
            "floor": int(own_median * performance.weighted_percentile(
                b_ratios, b_weights, 0.25)),
            "mid": int(own_median * wm),
            "ceiling": int(own_median * performance.weighted_percentile(
                b_ratios, b_weights, 0.9)),
            "ratio_basis": basis,
            "videos_used": len(b_ratios),
            "channels_used": n_ch,
            "confidence": performance.confidence(len(b_ratios), n_ch, MIN_VIDEOS),
        }
    else:
        out["expected"] = None
        out["expected_blocked_by"] = (
            f"needs >= {MIN_VIDEOS} mature videos from >= {MIN_CHANNELS} "
            f"independent channels; has {len(b_ratios)} from {n_ch}")
    return out


def run():
    p = parser(__doc__)
    p.add_argument("--topic", action="append", required=True,
                   help='"Name::regex" (repeatable). Join regexes with && to '
                        'require all of them, e.g. "Hermes::hermes && agent"')
    p.add_argument("--market-factor", type=float,
                   help="overrides `discovery.market_factor` in config.json")
    p.add_argument("--board", default=str(BOARD))
    args = p.parse_args()

    cfg = yt_data.load_config()
    language = cfg.get("language")
    factor = args.market_factor or (cfg.get("discovery") or {}).get(
        "market_factor") or MARKET_FACTOR

    board = Path(args.board)
    if not (board / "index.json").exists():
        raise ToolError("No competitor board data.", EXIT_NO_DATA,
                        "Run tools/competitor_board.py first.")
    index = json.loads((board / "index.json").read_text())
    own = next((c for c in index["channels"] if c.get("own") and not c.get("error")), None)
    videos, own_videos = [], []
    for f in (board / "ch").glob("*.json"):
        for v in json.loads(f.read_text()):
            if own and v["ch"] == own["key"]:
                own_videos.append(v)
            elif not v.get("ad_suspect"):
                videos.append(v)

    topics = []
    for t in args.topic:
        if "::" not in t:
            raise ToolError(f"Bad --topic {t!r}.", EXIT_USAGE, 'Use "Name::regex".')
        name, pattern = t.split("::", 1)
        topics.append({"topic": name.strip(), "pattern": pattern.strip(),
                       **measure(videos, pattern, own["median_views"] if own else 0,
                                 factor, own_videos, language)})

    env = envelope(TOOL, SOURCE_HEURISTIC, {
        "board_generated_at": index["generated_at"],
        "window_days": index["window_days"],
        "own_median_views": own["median_views"] if own else None,
        "topics": topics,
    }, {"market_factor": factor, "language": language}, notes=[
        "`tam_views_6m` = views the topic moved in the window across the board's "
        "channels, foreign-language views divided by the market factor. A proxy "
        "of market size within the channels you track, not of all YouTube.",
        "`expected` = your channel's median × the topic's 25th / 50th / 90th "
        "percentile ratio, each channel weighted equally (a channel that uploads "
        "daily does not outvote one that uploaded once). `floor` / `ceiling` are "
        "p25 / p90, NOT bounds: a video can land outside them. It assumes your "
        "channel responds to the topic like the average tracked channel: an "
        "ESTIMATE, not a prediction. Declare it so.",
        f"No projection with fewer than {MIN_VIDEOS} mature videos from "
        f"{MIN_CHANNELS} independent channels. Videos under {MIN_AGE_DAYS} days "
        "old are left out of the ratios (they have not finished moving).",
        "`expected.ratio_basis` says whether the ratios come from titles in your "
        "language or, when those are too few, from all languages. In the second "
        "case the confidence is only as good as the cross-language assumption.",
        "The language split is a heuristic on the title's words. A title with "
        "no clear signal is `videos_language_unknown`, never assumed foreign.",
        "`market_factor` only scales the TAM proxy. The ratios are each "
        "channel against its OWN median, so they are already size-neutral; the "
        "factor is deliberately not applied to them.",
        "`own` = your videos on the topic in the same window. When you have them, "
        "they beat the market projection: quote both.",
    ])

    def md(e):
        d = e["data"]
        rows = []
        for t in d["topics"]:
            x = t["expected"] or {}
            rows.append({"topic": t["topic"], "videos": t["videos"],
                         "channels": t["channels"], "home": t["videos_home"],
                         "tam_views_6m": t["tam_views_6m"],
                         "median_ratio": t["median_ratio"], "share_2x": t["share_2x"],
                         "conf": x.get("confidence"), "floor": x.get("floor"), "mid": x.get("mid"),
                         "ceiling": x.get("ceiling"), "own_n": t["own"]["videos"],
                         "own_median": t["own"]["median_views"]})
        return "\n".join([base.md_header(e),
                          f"\nYour median: **{d['own_median_views']}** views\n",
                          base.md_table(rows)])

    emit(env, args, md)


if __name__ == "__main__":
    main(TOOL, run)
