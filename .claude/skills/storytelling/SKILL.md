---
name: storytelling
description: Where a video loses its audience and what was being said at that moment, from the retention curve and the transcript. Triggered by "why do people leave this video", "where does the story drop", "review my hook", "analyse the narrative". In Spanish, "por qué se va la gente de este vídeo", "dónde cae la narrativa", "revisa mi hook", "analiza la narrativa".
---

# Storytelling

## WHEN

Diagnosing where and why a published video loses viewers, or checking how the first 30 seconds hold.

## EXECUTION ORDER

1. **Resolve the video.** "My last video" is `python3 tools/yt_recent_videos.py`; do not ask.
2. **The transcript** (cached if it exists)
   `python3 tools/yt_transcript.py --video ID`
3. **Retention crossed with the words**
   `python3 tools/analyze_storytelling.py --video ID`
   It lists concentrated exits and rewatch peaks, each with the transcript around
   that second, plus how much of the audience survives the first 30 seconds.
4. **Look at the video, not only the words.** What was on screen at those moments
   (a demo, a configuration step, a cut) is not in the transcript. If you cannot
   see it, say the cause is not established.
5. **One video is one case.** Before calling something a habit, repeat steps 2-3
   on two or three more videos and look for the same signature.

## SOURCES

`youtube_api` for the retention curve and the transcript, `derived` for the alignment.

## THIS SKILL'S LIMITS

- It shows what happened and what was said; **it does not say why viewers left.**
- Auto-captions can be wrong. Short videos have coarser curve points.

## OUTPUT

The hook's retention, the 3-5 biggest exits and the rewatch peaks, each with its timestamp and words, and 1-2 hypotheses to test in the next script, labelled as hypotheses.
