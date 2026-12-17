---
name: revive
description: Published videos worth a second look and what to test first (thumbnail, title, promise or call to action). Triggered by "which old videos can I improve", "what should I fix", "revive my videos", "why isn't this video converting". In Spanish, "qué vídeos antiguos puedo mejorar", "qué arreglo", "recupera mis vídeos", "por qué este vídeo no convierte".
---

# Revive

## WHEN

Looking for growth inside the existing catalogue before making something new.

## EXECUTION ORDER

1. **Is there real CTR?** `data/history/studio_ctr.json` exists only if a Studio CSV was ingested.
   If not, say the packaging rules cannot run and offer `ingest_studio_csv.py`.
2. **Candidates**
   `python3 tools/revive.py --days 90`
   Each candidate carries hypotheses compared with the channel's OWN medians.
3. **Cross-check one candidate before recommending it**
   `python3 tools/yt_retention.py --video ID` (where do they leave?) and, if CTR is
   the suspect, `python3 tools/history.py ctr --video ID` (was it already changed?).
4. **If a thumbnail or title test is proposed**, register it so the result can be
   judged later: `python3 tools/experiments.py add --topic ... --hypothesis ... --baseline-views N`.

## SOURCES

`derived` (medians and rules over `youtube_api` analytics and Studio CTR).

## THIS SKILL'S LIMITS

- Hypotheses to test, never causes: no single metric explains a video.
- Videos under 30 days old are excluded; a video still moving cannot be judged.

## OUTPUT

At most five videos, each with the number that flagged it, one hypothesis and the first thing to test, and the experiment id if one was registered.
