#!/usr/bin/env python3
"""Ingest a YouTube Studio CSV export to get CTR and impressions.

CTR and impressions are NOT in YouTube's public API: only in Studio. This is
the only way to validate the title rubric against real outcomes.

How to export it:
  YouTube Studio > Analytics > Advanced mode > Videos tab >
  select metrics (Impressions, Impressions click-through rate) > Export > CSV.
"""
import csv
import json
from datetime import datetime
from pathlib import Path

from lib import base  # noqa: F401
from lib import performance
from lib.contract import (DATA_DIR, EXIT_NO_DATA, SOURCE_API, ToolError, emit,
                          main, parser, envelope)

TOOL = "ingest_studio_csv"
DESTINO = DATA_DIR / "history" / "studio_ctr.json"
# Append-only: one line per video per import. `studio_ctr.json` keeps only the
# latest value per video (what the rubric validation reads); this file keeps
# every observation, so "what happened after I changed the thumbnail?" can be
# answered by comparing two periods of the same video.
OBSERVACIONES = DATA_DIR / "history" / "studio_ctr_observations.jsonl"

# Studio exports its headers in the account language, so each field lists the
# spellings we have seen. Add yours if your export is in another language:
# matching is case-insensitive and partial.
ALIAS = {
    "video": ["content", "video", "contenido", "vídeo"],
    "title": ["video title", "título del vídeo", "titulo del video"],
    "impressions": ["impressions", "impresiones"],
    "ctr": ["impressions click-through rate (%)", "impressions ctr (%)",
            "porcentaje de clics de las impresiones",
            "ctr de las impresiones (%)"],
    "views": ["views", "visualizaciones"],
    "mean_duration": ["average view duration",
                      "duración media de las visualizaciones"],
}


def find_column(fields: list[str], key: str) -> str | None:
    norm = {c.strip().lower(): c for c in fields}
    for alias in ALIAS[key]:
        if alias in norm:
            return norm[alias]
    for alias in ALIAS[key]:  # partial match as a fallback
        for k, original in norm.items():
            if alias in k:
                return original
    return None


def num(v, kind: str = "float") -> float | None:
    """Locale-aware parse; None when the cell is empty or not a number.

    Kept as a thin wrapper so callers read naturally; the rules live in
    lib/performance.parse_number (and are tested there).
    """
    return performance.parse_number(v, kind)


def _int(v: float | None) -> int | None:
    return None if v is None else int(round(v))


def run():
    p = parser(__doc__)
    p.add_argument("--csv", required=True, help="path to the CSV exported from Studio")
    p.add_argument("--channel-id", default="",
                   help="channel the export belongs to (kept on every observation)")
    p.add_argument("--period-start", default="", help="YYYY-MM-DD, the export's start date")
    p.add_argument("--period-end", default="", help="YYYY-MM-DD, the export's end date")
    p.add_argument("--note", default="",
                   help="what the video looked like at the time, e.g. "
                        "'thumbnail v2' (the content version this period covers)")
    args = p.parse_args()

    path = Path(args.csv).expanduser()
    if not path.exists():
        raise ToolError(f"No exists {path}", EXIT_NO_DATA, __doc__.strip())

    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ToolError(f"{path} is empty.", EXIT_NO_DATA)

    fields = list(rows[0].keys())
    col_video = find_column(fields, "video")
    col_ctr = find_column(fields, "ctr")
    if not col_video or not col_ctr:
        raise ToolError(
            "The CSV has no recognisable video or CTR column. "
            f"Columnas encontradas: {fields}", EXIT_NO_DATA,
            "Export including the Impressions and CTR metrics.")

    col_imp = find_column(fields, "impressions")
    col_tit = find_column(fields, "title")
    col_vis = find_column(fields, "views")

    registros = []
    ahora = datetime.now().isoformat(timespec="seconds")
    for row in rows:
        vid = (row.get(col_video) or "").strip()
        # Studio includes a "Total" row that is not a video.
        if not vid or vid.lower() in ("total", "totals"):
            continue
        registros.append({
            "video_id": vid,
            "title": row.get(col_tit, "").strip() if col_tit else None,
            # None = the cell was empty. It is NOT a CTR of 0.
            "ctr_pct": num(row.get(col_ctr), "pct"),
            "impressions": _int(num(row.get(col_imp), "int")) if col_imp else None,
            "views": _int(num(row.get(col_vis), "int")) if col_vis else None,
        })

    if not registros:
        raise ToolError("No video row found in the CSV.", EXIT_NO_DATA)

    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    previo = {}
    if DESTINO.exists():
        previo = {r["video_id"]: r for r in json.loads(
            DESTINO.read_text(encoding="utf-8"))["videos"]}
    previo.update({r["video_id"]: r for r in registros})
    # Videos with no CTR sort last; a CTR of 0 sorts as the 0 it is.
    ordenados = sorted(previo.values(),
                       key=lambda r: (r["ctr_pct"] is None, -(r["ctr_pct"] or 0)))
    DESTINO.write_text(json.dumps(
        {"origin": str(path), "videos": ordenados}, ensure_ascii=False, indent=2),
        encoding="utf-8")

    with open(OBSERVACIONES, "a", encoding="utf-8") as fh:
        for r in registros:
            fh.write(json.dumps({
                "imported_at": ahora, "channel_id": args.channel_id or None,
                "period_start": args.period_start or None,
                "period_end": args.period_end or None,
                "content_version": args.note or None, **r,
            }, ensure_ascii=False) + "\n")

    resumen = performance.ctr_summary(registros)
    conocidos = [r for r in ordenados if r["ctr_pct"] is not None]
    env = envelope(TOOL, SOURCE_API, {
        "ingested": len(registros),
        "running_total": len(ordenados),
        **resumen,
        "best": conocidos[0] if conocidos else None,
        "worst": conocidos[-1] if conocidos else None,
        "saved_to": str(DESTINO),
        "observations_appended_to": str(OBSERVACIONES),
    }, {"csv": str(path), "channel_id": args.channel_id or None,
        "period": [args.period_start or None, args.period_end or None]},
        False, notes=[
        "CTR and impressions are real Studio data, not estimates.",
        "`weighted_ctr_pct` is the CTR of the pooled impressions "
        "(sum(impressions x ctr) / sum(impressions)): the channel's real CTR. "
        "`simple_mean_ctr_pct` weights every video equally, so a tiny video "
        "counts as much as a huge one. They answer different questions: say "
        "which one you quote.",
        "A CTR of 0 is kept (it is a result); an empty cell is excluded and "
        "counted in `videos_missing_ctr`.",
        "Numbers are parsed in both Spanish (5,3 / 1.234) and English formats.",
        "`running_total` and `best`/`worst` merge exports of different periods "
        "(latest value per video wins). For before/after comparisons use "
        "`studio_ctr_observations.jsonl`, which keeps every import.",
        "With this you can now check score_titles.py against real CTR and "
        "set `validated_against_ctr: true` in the rubric.",
    ])
    emit(env, args, lambda e: base.md_header(e) + "\n" + base.md_table(
        [{"field": k, "value": v} for k, v in e["data"].items()
         if not isinstance(v, dict)]))


if __name__ == "__main__":
    main(TOOL, run)
