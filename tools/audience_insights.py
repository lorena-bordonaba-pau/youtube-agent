#!/usr/bin/env python3
"""What the audience asks, asks for and objects to, from the comments.

Reads the top-level comments of your videos (commentThreads.list: 1 quota unit
per page of 100) and sorts them with plain pattern rules into: questions,
requests for content, objections, buying signals, technical level, and the
tools your audience names. Counts and examples; no identities: author names are
never stored, @mentions, links and e-mails are stripped from the examples.

  python3 tools/audience_insights.py --video ID [--video ID ...] [--max 200]
  python3 tools/audience_insights.py --recent 5            # your last 5 videos
  python3 tools/audience_insights.py --from-file comments.json   # offline

The classification is a HEURISTIC over words (Spanish and English): a comment
can match several buckets and sarcasm is invisible. The counts say what is
mentioned and how often, not how many distinct people. Read the examples before
quoting a number.
"""
import json
import re
from collections import Counter
from pathlib import Path

from lib import base  # noqa: F401
from lib import auth, cache, yt_data
from lib.contract import (EXIT_NO_DATA, SOURCE_API, SOURCE_HEURISTIC, ToolError,
                          emit, envelope, main, parser)

TOOL = "audience_insights"

_Q = re.compile(r"[?¿]|^\s*(how|what|why|where|which|can|does|is there|cómo|como|qué|"
                r"que|por qué|porque|dónde|donde|cuál|cual|se puede|hay)\b", re.I)
_REQUEST = re.compile(
    r"\b(haz(me)?|hagan|podrías|podrias|puedes|puedes hacer|me gustaría|me gustaria|"
    r"quiero ver|ojalá|ojala|siguiente vídeo|siguiente video|próximo vídeo|"
    r"tutorial (de|sobre)|could you|can you (make|do|show)|please (make|do|show)|"
    r"would love|next video|do a (video|tutorial)|tutorial (on|about))\b", re.I)
_OBJECTION = re.compile(
    r"(no funciona|no me funciona|no entiendo|muy caro|demasiado (caro|rápido|rapido|"
    r"largo|lento|complicado)|confus|se queda corto|clickbait|doesn'?t work|not working|"
    r"don'?t understand|too (expensive|fast|slow|long|complicated)|confusing|"
    r"waste of time|misleading)", re.I)
_BUY = re.compile(
    r"\b(precio|cuánto cuesta|cuanto cuesta|cuánto vale|dónde (lo )?compro|donde (lo )?compro|"
    r"curso|mentoría|mentoria|enlace|price|pricing|how much|where can i (buy|get)|"
    r"course|link|discount|descuento)\b", re.I)
_BEGINNER = re.compile(r"(sin programar|sin código|sin codigo|no[- ]?code|principiante|"
                       r"desde cero|beginner|from scratch|non[- ]technical|no sé programar)", re.I)
_TECH = re.compile(r"\b(api|python|docker|webhook|mcp|json|sdk|github|repo|"
                   r"typescript|javascript|sql|endpoint|prompt chaining)\b", re.I)
_STOP = set("""a al con de del el en es la las lo los me mi muy no para por que qué se si su
un una y the to of in it is you i and for on that this with my can how do does what why are
be have has as at or an but if so your como cómo hay puedo puede hacer vídeo video""".split())


def clean(text: str) -> str:
    """Remove what could identify a person or a page."""
    text = re.sub(r"https?://\S+|www\.\S+", "[url]", text)
    text = re.sub(r"\S+@\S+\.\S+", "[email]", text)
    text = re.sub(r"@[\w.\-]+", "@user", text)
    return re.sub(r"\s+", " ", text).strip()


def _terms(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-záéíóúñü0-9\-]{3,}", text.lower()) if w not in _STOP]
    return [f"{a} {b}" for a, b in zip(words, words[1:])]


def analyse(comments: list[dict], tools: list[str] | None = None) -> dict:
    """`comments`: dicts with `text` and optionally `replies` (reply count)."""
    buckets = {"questions": [], "requests": [], "objections": [], "buying_signals": []}
    level = Counter()
    tool_hits = Counter()
    q_terms = Counter()
    for c in comments:
        t = clean(c.get("text") or "")
        if not t:
            continue
        rec = {"text": t[:200], "replies": c.get("replies")}
        if _Q.search(t):
            buckets["questions"].append(rec)
            q_terms.update(set(_terms(t)))
        if _REQUEST.search(t):
            buckets["requests"].append(rec)
        if _OBJECTION.search(t):
            buckets["objections"].append(rec)
        if _BUY.search(t):
            buckets["buying_signals"].append(rec)
        if _BEGINNER.search(t):
            level["beginner_signals"] += 1
        if _TECH.search(t):
            level["technical_signals"] += 1
        for name in tools or []:
            if re.search(rf"\b{re.escape(name)}\b", t, re.I):
                tool_hits[name] += 1
    unanswered = [q for q in buckets["questions"] if q["replies"] == 0]
    n = len([c for c in comments if (c.get("text") or "").strip()])
    return {
        "comments_analysed": n,
        "counts": {k: len(v) for k, v in buckets.items()},
        "questions_without_reply": len(unanswered),
        "recurring_question_terms": [{"term": t, "comments": k}
                                     for t, k in q_terms.most_common(10) if k >= 2],
        "level": dict(level) or None,
        "tools_mentioned": dict(tool_hits.most_common()) or None,
        "examples": {k: v[:5] for k, v in buckets.items()},
        "unanswered_examples": unanswered[:5],
        "confidence": "low" if n < 50 else "medium" if n < 300 else "high",
    }


def fetch(yt, video_id: str, limit: int) -> list[dict]:
    out, token = [], None
    while len(out) < limit:
        resp = yt.commentThreads().list(
            part="snippet", videoId=video_id, maxResults=min(100, limit - len(out)),
            order="relevance", textFormat="plainText", pageToken=token).execute()
        for it in resp.get("items", []):
            s = it["snippet"]["topLevelComment"]["snippet"]
            # Only the text and the reply count survive: no author, no id.
            out.append({"text": s.get("textDisplay", ""),
                        "replies": it["snippet"].get("totalReplyCount")})
        token = resp.get("nextPageToken")
        if not token:
            break
    return out


def run():
    p = parser(__doc__)
    p.add_argument("--video", action="append", default=[])
    p.add_argument("--recent", type=int, help="your last N videos")
    p.add_argument("--max", type=int, default=200, help="comments per video")
    p.add_argument("--tools", default="",
                   help="comma-separated tool names to count, e.g. 'Claude,n8n,Zapier'")
    p.add_argument("--from-file", help="JSON list of strings or {text, replies}")
    args = p.parse_args()
    names = [t.strip() for t in args.tools.split(",") if t.strip()]

    if args.from_file:
        raw = json.loads(Path(args.from_file).read_text(encoding="utf-8"))
        comments = [{"text": r} if isinstance(r, str) else r for r in raw]
        src, hit, vids = SOURCE_HEURISTIC, False, ["file"]
    else:
        ids = list(args.video)
        if args.recent:
            ids += [v["video_id"] for v in yt_data.channel_videos(None, args.recent)]
        if not ids:
            raise ToolError("Give --video, --recent or --from-file.", EXIT_NO_DATA)
        yt = auth.youtube()
        comments, hit = [], True
        for vid in ids:
            got, h = cache.memo("search_query", f"{TOOL}:{vid}:{args.max}",
                                lambda v=vid: fetch(yt, v, args.max), not args.no_cache)
            hit = hit and h
            comments += got
        src, vids = SOURCE_HEURISTIC, ids
    if not comments:
        raise ToolError("No comments found.", EXIT_NO_DATA,
                        "Comments may be off, or the videos too new.")
    data = analyse(comments, names)
    data["videos"] = vids
    env = envelope(TOOL, src, data, {"max_per_video": args.max}, hit, notes=[
        "Comments come from the YouTube API, but the SORTING is our own pattern "
        "rules: counts are a heuristic, not measured demand.",
        "A count is mentions, not distinct people. Read the examples before "
        "quoting a number, and quote it as 'N comments ask…'.",
        "Fetched by relevance, so the first comments over-represent popular ones.",
        "No author names or ids are stored or shown; links, e-mails and @mentions "
        "are stripped from the examples.",
    ])
    emit(env, args, lambda e: base.md_header(e) + "\n" + base.md_table(
        [{"bucket": k, "comments": v} for k, v in e["data"]["counts"].items()]))


if __name__ == "__main__":
    main(TOOL, run)
