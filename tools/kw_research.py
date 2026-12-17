#!/usr/bin/env python3
"""Keyword research by PROXY. It does not give real search volume.

YouTube does not publish search volume for free. This combines three signals:
  1. DEMAND      — YouTube autocomplete: how many variants it suggests and
                   how early the keyword appears.
  2. COMPETITION — search.list: median views at the top, age, and the size of
                   the channels ranking there.
  3. FIELD       — cross-check with yt_search_terms: if a term already brings
                   you REAL traffic, that beats any estimate.

The result is a RELATIVE RANKING among the keywords compared, marked as
`heuristic`. It must never be presented as search volume.
"""
import json
import statistics
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from lib import base  # noqa: F401
from lib import cache, yt_data
from lib.contract import SOURCE_HEURISTIC, emit, main, parser, envelope

# Language/region for autocomplete and transcription. Set `language` and
# `region` in config/config.json; they default to English.
def _locale():
    try:
        import json as _j
        c = _j.loads((CONFIG_DIR / "config.json").read_text(encoding="utf-8"))
        return c.get("language", "en"), c.get("region", "us")
    except Exception:  # noqa: BLE001 — a missing config must not break the tool
        return "en", "us"


LANG, REGION = _locale()

TOOL = "kw_research"
ABC = "abcdefghijklmnopqrstuvwxyz"


def fetch_suggestions(q: str, hl: str = LANG, gl: str = REGION) -> dict:
    """One autocomplete call, with an honest status.

    success      the call worked and returned suggestions
    no_results   the call worked and there were none (a real signal)
    rate_limited the source refused us (HTTP 429/403): says nothing about demand
    unavailable  network or parsing failure: says nothing about demand

    An empty list used to mean all four. A dead connection read as "nobody
    searches this".
    """
    url = ("https://suggestqueries.google.com/complete/search"
           f"?client=firefox&ds=yt&hl={hl}&gl={gl}&q={urllib.parse.quote(q)}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            items = json.loads(r.read().decode("utf-8", errors="replace"))[1]
    except urllib.error.HTTPError as e:
        return {"status": "rate_limited" if e.code in (403, 429) else "unavailable",
                "items": [], "error": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001 — network/JSON failure: report, do not hide
        return {"status": "unavailable", "items": [], "error": type(e).__name__}
    return {"status": "success" if items else "no_results", "items": items}


def suggestions(q: str, hl: str = LANG, gl: str = REGION) -> list[str]:
    """Back-compat: just the items. Prefer fetch_suggestions()."""
    return fetch_suggestions(q, hl, gl)["items"]


def _rollup(statuses: list[str]) -> str:
    """Overall status of several calls."""
    bad = [s for s in statuses if s in ("unavailable", "rate_limited")]
    if not bad:
        return "success" if "success" in statuses else "no_results"
    if len(bad) == len(statuses):
        return "rate_limited" if "rate_limited" in bad else "unavailable"
    return "partial"


def demanda(kw: str, deep: bool) -> dict:
    """Demand signal: the variants YouTube suggests for the keyword.

    When the source fails the score is None, not 0: unknown is not "no demand".
    """
    first = fetch_suggestions(kw)
    todas = list(first["items"])
    statuses = [first["status"]]
    if deep:
        for letra in ABC:
            r = fetch_suggestions(f"{kw} {letra}")
            todas.extend(r["items"])
            statuses.append(r["status"])
    status = _rollup(statuses)
    failed = sum(s in ("unavailable", "rate_limited") for s in statuses)
    unicas = sorted({s for s in todas if kw.lower() in s.lower()})
    # The exact keyword coming back first signals genuine search intent.
    exacta = bool(first["items"]) and first["items"][0].strip().lower() == kw.strip().lower()
    out = {
        "demand_status": status,
        "calls": len(statuses),
        "calls_failed": failed,
        "variants": len(unicas),
        "suggestions": unicas[:40],
        "is_exact_suggestion": exacta,
        "demand_score": min(100, round(len(unicas) * 2.5 + (20 if exacta else 0))),
    }
    if status in ("unavailable", "rate_limited"):
        out["demand_score"] = None
        out["demand_note"] = ("Suggestion source failed; demand is UNKNOWN, "
                              "not zero. Retry later.")
    elif status == "partial":
        out["demand_note"] = (f"{failed} of {len(statuses)} calls failed; the "
                              "score is a lower bound.")
    return out


def competitors(kw: str, use_cache: bool) -> dict:
    """Competition signal: how hard the top of the results is."""
    payload_data, _ = cache.memo(
        "search_query", f"{TOOL}:comp:{kw}",
        lambda: yt_data.search(kw, 10, duration="any"), use_cache)
    if not payload_data:
        return {"results": 0, "competition_score": 0, "median_views": 0}

    views = [d["views"] for d in payload_data]
    median = statistics.median(views)
    ahora = datetime.now(timezone.utc)
    antiguedades = []
    for d in payload_data:
        try:
            pub = datetime.fromisoformat(d["published_at"].replace("Z", "+00:00"))
            antiguedades.append((ahora - pub).days)
        except Exception:  # noqa: BLE001
            pass
    median_age_days = statistics.median(antiguedades) if antiguedades else 0

    # High median views = hard. Old results = a gap worth refreshing.
    dureza = min(100, median / 1000)
    freshness = max(0, 40 - median_age_days / 18)  # older than ~2 years ⇒ 0
    return {
        "results": len(payload_data),
        "median_views": int(median),
        "max_views": max(views),
        "median_age_days": int(median_age_days),
        "top3": [{"title": d["title"], "channel_title": d["channel_title"],
                  "views": d["views"], "published_at": d["published_at"]}
                 for d in sorted(payload_data, key=lambda x: x["views"], reverse=True)[:3]],
        "competition_score": round(dureza),
        "age_gap_bonus": round(freshness),
    }


def run():
    p = parser(__doc__)
    p.add_argument("--kw", required=True, help="keyword, or several separated by ';'")
    p.add_argument("--deep", action="store_true",
                   help="expand with the alphabet (26 more autocomplete calls)")
    p.add_argument("--no-competition", action="store_true",
                   help="skip search.list and save 100 quota units per keyword")
    args = p.parse_args()

    keywords = [k.strip() for k in args.kw.split(";") if k.strip()]
    out = []
    for kw in keywords:
        d = demanda(kw, args.deep)
        c = ({} if args.no_competition
             else competitors(kw, not args.no_cache))
        # Opportunity = high demand, low competition, plus the age gap. With no
        # demand reading there is no opportunity score either.
        if d["demand_score"] is None:
            opp = None
        else:
            oportunidad = (d["demand_score"] - c.get("competition_score", 0) * 0.6
                           + c.get("age_gap_bonus", 0))
            opp = max(0, min(100, round(oportunidad)))
        out.append({
            "keyword": kw,
            "opportunity_score": opp,
            **d, **c,
        })

    out.sort(key=lambda x: (x["opportunity_score"] is None,
                            -(x["opportunity_score"] or 0)))
    env = envelope(TOOL, SOURCE_HEURISTIC, out,
                {"kw": keywords, "deep": args.deep}, False,
                notes=[
                    "`demand_status`: success / no_results / partial / "
                    "unavailable / rate_limited. Only no_results means 'nothing "
                    "suggested'. unavailable and rate_limited mean the source "
                    "failed: demand is unknown, and the keyword must NOT be "
                    "reported as having no demand.",
                    "NOT search volume. It is a relative ranking among the keywords "
                    "compared within this same run.",
                    "Comparing two runs with different keywords is not valid.",
                    "For REAL, verified demand use `yt_search_terms.py`: those are "
                    "terms people actually reached the channel through.",
                ])
    emit(env, args, lambda e: base.md_header(e) + "\n" + base.md_table(
        e["data"], ["keyword", "opportunity_score", "demand_status", "demand_score",
                    "variants",
                    "competition_score", "median_views", "median_age_days"]))


if __name__ == "__main__":
    main(TOOL, run)
