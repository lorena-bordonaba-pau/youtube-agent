#!/usr/bin/env python3
"""Score a title AND its thumbnail text as one unit: the packaging.

On YouTube nobody sees a title or a thumbnail, they see the pair. This scores
the pair on what a script can measure and leaves open what only judgement can:

  measured here                       initial weight
    promise clarity (title rubric)        20 %
    complementarity (title vs thumb)      20 %
    differentiation (vs tracked titles)   15 %
    audience relevance (pillar terms)     15 %
  left to you / the agent                 initial weight
    curiosity                             15 %
    coherence with the actual content     15 %

The weights are an INITIAL HYPOTHESIS, not calibrated against CTR. The total is
computed over the measured dimensions only and renormalised, and `coverage`
says how much of the weight that is (70 % at most): a packaging "85" here is
85 of what could be measured, never a prediction of clicks.

  python3 tools/score_packaging.py --title "..." --thumb-text "..." \\
      [--board-titles-from data/reports/competitor_board] [--pillar-terms "agentes,marketing"]
"""
import json
import re
from pathlib import Path

from lib import base  # noqa: F401
from lib.contract import (DATA_DIR, SOURCE_HEURISTIC, ToolError, emit, envelope,
                          main, parser)
import score_titles as st

TOOL = "score_packaging"
WEIGHTS = {"promise_clarity": 20, "complementarity": 20, "differentiation": 15,
           "audience_relevance": 15, "curiosity": 15, "content_coherence": 15}
OPEN = ("curiosity", "content_coherence")
_STOP = set("""a al con de del el en es la las lo los me mi muy no para por que se si su un
una y the to of in it is you i and for on that this with my your how""".split())


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-záéíóúñü0-9]+", text.lower())
            if len(w) >= 2 and w not in _STOP}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def complementarity(title: str, thumb: str) -> dict:
    """High when the thumbnail ADDS words instead of repeating the title."""
    t, h = tokens(title), tokens(thumb)
    words = len(thumb.split())
    if not h:
        return {"score": 40, "reasons": ["no thumbnail text: the title carries "
                "everything, which can be a choice, but nothing complements it"]}
    overlap = jaccard(t, h)
    score, reasons = 100, []
    if overlap > 0.5:
        score -= 50
        reasons.append(f"thumbnail repeats {round(overlap * 100)}% of the title's words")
    elif overlap > 0.25:
        score -= 20
        reasons.append(f"some overlap ({round(overlap * 100)}%) between thumb and title")
    if words > 4:
        score -= 25
        reasons.append(f"{words} words on the thumbnail: over 4 is hard to read on a phone")
    if not reasons:
        reasons.append("the thumbnail text adds words the title does not use")
    return {"score": max(0, score), "overlap": round(overlap, 2), "reasons": reasons}


def differentiation(title: str, others: list[str]) -> dict:
    if not others:
        return {"score": None, "reasons": ["no tracked titles to compare with: "
                                           "sync the competitor board"]}
    t = tokens(title)
    sims = sorted(((jaccard(t, tokens(o)), o) for o in others), reverse=True)[:3]
    best = sims[0][0]
    return {"score": round((1 - min(1, best * 1.5)) * 100),
            "closest": [{"title": o, "similarity": round(s, 2)} for s, o in sims if s > 0],
            "reasons": [f"closest tracked title shares {round(best * 100)}% of its words"]}


def relevance(title: str, thumb: str, terms: list[str]) -> dict:
    if not terms:
        return {"score": None, "reasons": ["no pillar terms given (--pillar-terms)"]}
    present = tokens(title + " " + thumb)
    hit = [t for t in terms if tokens(t) & present]
    return {"score": round(len(hit) / len(terms) * 100), "matched": hit,
            "reasons": [f"{len(hit)} of {len(terms)} pillar terms appear in the pair"]}


def score(title: str, thumb: str, others: list[str], terms: list[str],
          rubric: dict) -> dict:
    t = st.puntuar(title, rubric)
    dims = {
        "promise_clarity": {"score": t["score"],
                            "reasons": ["title rubric (config/rubrics/titles.yaml)"]},
        "complementarity": complementarity(title, thumb),
        "differentiation": differentiation(title, others),
        "audience_relevance": relevance(title, thumb, terms),
    }
    for k in OPEN:
        dims[k] = {"score": None, "reasons": ["left open: needs judgement"]}
    measured = {k: d for k, d in dims.items() if d["score"] is not None}
    w = sum(WEIGHTS[k] for k in measured)
    total = round(sum(d["score"] * WEIGHTS[k] for k, d in measured.items()) / w) if w else None
    for k, d in dims.items():
        d["weight_pct"] = WEIGHTS[k]
    return {"title": title, "thumbnail_text": thumb, "packaging_score": total,
            "coverage_pct": w, "dimensions": dims,
            "open_dimensions": [k for k in OPEN],
            "not_measured_no_data": [k for k, d in dims.items()
                                     if d["score"] is None and k not in OPEN]}


def _board_titles(board: Path) -> list[str]:
    out = []
    for f in (board / "ch").glob("*.json"):
        out += [v["title"] for v in json.loads(f.read_text()) if not v.get("ad_suspect")]
    return out


def run():
    p = parser(__doc__)
    p.add_argument("--title", required=True)
    p.add_argument("--thumb-text", default="", help="the words ON the thumbnail ('' if none)")
    p.add_argument("--board-titles-from", default=str(DATA_DIR / "reports" / "competitor_board"))
    p.add_argument("--pillar-terms", default="", help="comma-separated")
    args = p.parse_args()
    board = Path(args.board_titles_from)
    others = _board_titles(board) if (board / "ch").exists() else []
    terms = [t.strip() for t in args.pillar_terms.split(",") if t.strip()]
    data = score(args.title, args.thumb_text, others, terms, st.cargar_rubrica())
    env = envelope(TOOL, SOURCE_HEURISTIC, data, {"tracked_titles": len(others)}, False,
                   notes=[
        "OWN RUBRIC, not measured data and not a CTR prediction. Weights are an "
        "initial hypothesis until validated against Studio CTR.",
        f"`coverage_pct` is the weight actually measured ({data['coverage_pct']}%); "
        "curiosity and coherence with the content are yours to judge.",
        "Differentiation compares WORDS with the titles you track, not ideas.",
        "Never write that this packaging 'will work': say how it compares with "
        "real videos that did, and name them."])
    emit(env, args, lambda e: base.md_header(e) + "\n" + base.md_table(
        [{"dimension": k, "score": d["score"], "weight_pct": d["weight_pct"],
          "why": "; ".join(d["reasons"])} for k, d in e["data"]["dimensions"].items()]))


if __name__ == "__main__":
    main(TOOL, run)
