"""One definition of "performance", shared by every tool that needs one.

Before this module, `yt_outliers_channels` compared a video to the MEAN of its
channel and `competitor_board` compared it to the MEDIAN, so the same video
could be an outlier in one tool and invisible in the other. Everything that
asks "how far above normal is this?" now goes through here.

Definitions (all `derived`, computed over API data):

* baseline        median of the channel's views. The median, not the mean: one
                  viral video drags a mean up and hides itself.
* relative perf.  views / baseline. 3.0 means three times the channel's usual.
* concentration   share of a total held by the top N items.
* weighted CTR    sum(impressions * ctr) / sum(impressions): the CTR of the
                  pooled impressions. The simple mean answers a different
                  question and is reported separately, never under the same name.
"""
from __future__ import annotations

import re
import statistics
from typing import Callable, Iterable, Sequence

# Below this many videos a baseline is an anecdote, not a baseline.
MIN_BASELINE_SAMPLE = 8


# --- baseline and relative performance -------------------------------------

def median(values: Iterable[float]) -> float:
    vals = [v for v in values if v is not None]
    return statistics.median(vals) if vals else 0


def baseline(views: Iterable[float]) -> float:
    """The channel's usual: the median of its views."""
    return median(views)


def relative(views: float, base: float, digits: int = 2) -> float | None:
    """views / baseline, or None when there is no baseline to compare with."""
    return round(views / base, digits) if base else None


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, q in [0, 1]. Empty input gives 0."""
    if not values:
        return 0
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def weighted_percentile(values: Sequence[float], weights: Sequence[float],
                        q: float) -> float:
    """Weighted percentile (step interpolation), q in [0, 1].

    Used so a channel that uploads daily does not count thirty times more than
    one that uploaded once: each video carries 1 / (videos from its channel).
    """
    pairs = sorted((v, w) for v, w in zip(values, weights) if w > 0)
    if not pairs:
        return 0
    total = sum(w for _, w in pairs)
    target, acc = q * total, 0.0
    for v, w in pairs:
        acc += w
        if acc >= target:
            return v
    return pairs[-1][0]


# --- concentration ---------------------------------------------------------

def concentration(views_desc: Sequence[float], total: float,
                  tops: Sequence[int] = (1, 2, 5, 10, 20)) -> dict:
    """Share of `total` held by the top N videos, as percentages.

    `views_desc` must be sorted descending. `total` MUST be the whole channel
    over the same period; dividing by the top-20 sum instead (the old
    behaviour) hides everything outside the top 20 and overstates dependence.
    Capped at 100 because the two numbers come from different reports.
    """
    if not total:
        return {f"top{n}_pct": None for n in tops}
    return {f"top{n}_pct": min(100.0, round(sum(views_desc[:n]) / total * 100, 1))
            for n in tops}


# --- CTR -------------------------------------------------------------------

def ctr_summary(rows: Sequence[dict]) -> dict:
    """Mean and impression-weighted CTR over rows with `ctr_pct`/`impressions`.

    A CTR of 0 is a real result and is kept. A missing CTR (None) is excluded
    and counted in `missing`. The weighted figure is only computed over rows
    that have both CTR and impressions, and says how many that is.
    """
    with_ctr = [r for r in rows if r.get("ctr_pct") is not None]
    both = [r for r in with_ctr if r.get("impressions")]
    imp = sum(r["impressions"] for r in both)
    return {
        "videos_with_ctr": len(with_ctr),
        "videos_missing_ctr": len(rows) - len(with_ctr),
        "simple_mean_ctr_pct": round(
            sum(r["ctr_pct"] for r in with_ctr) / len(with_ctr), 2)
        if with_ctr else None,
        "weighted_ctr_pct": round(
            sum(r["impressions"] * r["ctr_pct"] for r in both) / imp, 2)
        if imp else None,
        "weighted_over_videos": len(both),
        "total_impressions": imp or None,
    }


# --- age, confidence -------------------------------------------------------

def freshness(days: int | None) -> str | None:
    if days is None:
        return None
    return "hot" if days <= 30 else "warm" if days <= 90 else "cold"


def confidence(n_videos: int, n_channels: int = 1,
               min_videos: int = MIN_BASELINE_SAMPLE) -> str:
    """low / medium / high from how much evidence stands behind a figure."""
    if n_videos < min_videos or (n_channels < 2 and n_videos < 3 * min_videos):
        return "low"
    if n_videos >= 3 * min_videos and n_channels >= 5:
        return "high"
    return "medium"


# --- outliers --------------------------------------------------------------

def flag_outliers(items: Sequence[dict], min_ratio: float = 2.0, *,
                  views_key: str = "views",
                  exclude: Callable[[dict], bool] | None = None) -> tuple[float, list[dict]]:
    """Return (baseline, items clearing `min_ratio`) with `ratio` set on each.

    `exclude` removes items from the BASELINE only (e.g. ad-bought views); they
    still get a ratio. Every item gets `ratio` and `baseline_n`.
    """
    pool = [i[views_key] for i in items if not (exclude and exclude(i))]
    base = baseline(pool)
    out = []
    for i in items:
        i["ratio"] = relative(i[views_key], base)
        i["baseline_n"] = len(pool)
        if i["ratio"] is not None and i["ratio"] >= min_ratio:
            out.append(i)
    return base, out


# --- locale-aware number parsing (YouTube Studio CSV exports) --------------

_MISSING = {"", "-", "—", "–", "n/a", "na", "null", "none", "nan"}


def parse_number(raw, kind: str = "float") -> float | None:
    """Parse a number as exported by Studio in ANY locale. None if absent.

    kind="int"   counts (impressions, views). A lone separator followed by
                 exactly three digits is a thousands separator ("1.234" and
                 "1,234" are both 1234); otherwise it is a decimal mark.
    kind="pct"   percentages. A lone separator is ALWAYS a decimal mark: a CTR
                 does not have thousands ("5,3%" and "5.3%" are both 5.3).
    kind="float" like pct, but a lone separator followed by exactly three
                 digits is ambiguous; it is read as a decimal mark.

    With both separators present, the last one is the decimal mark
    ("12.345,67" and "12,345.67" are both 12345.67). Repeated separators of the
    same kind are thousands ("1.234.567"). A missing value is None, never 0:
    "no data" and "zero" are different facts.
    """
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if s.lower() in _MISSING:
        return None
    neg = s.startswith("-") or s.startswith("−")
    s = re.sub(r"[^\d,.]", "", s)
    if not re.search(r"\d", s):
        return None
    dots, commas = s.count("."), s.count(",")
    if dots and commas:
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        thou = "," if dec == "." else "."
        s = s.replace(thou, "").replace(dec, ".")
    elif dots or commas:
        sep = "." if dots else ","
        n = dots or commas
        tail = s.rsplit(sep, 1)[1]
        if n > 1:
            s = s.replace(sep, "")          # 1.234.567: thousands
        elif kind == "int" and len(tail) == 3:
            s = s.replace(sep, "")          # 1.234 impressions: thousands
        else:
            s = s.replace(sep, ".")         # decimal mark
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v
