---
name: learnings
description: What has been learned about this channel, with the evidence behind each lesson and how sure we are. Triggered by "what have we learned", "what works on my channel", "how good are your recommendations", "review the experiments". In Spanish, "qué hemos aprendido", "qué funciona en mi canal", "qué tal van tus recomendaciones", "revisa los experimentos".
---

# Learnings

## WHEN

Reviewing validated lessons, the experiment log and the agent's own track record.

## EXECUTION ORDER

1. **Read the files, do not recall them:** `memory/MEMORY.md` and `memory/learnings/`.
2. **The track record**
   `python3 tools/experiments.py summary --window 7d`
   Hit rate against the baseline registered beforehand and the median forecast error.
   Below 10 judged experiments, say it is an anecdote.
3. **The measured history behind a lesson**
   `python3 tools/history.py snapshots` and `python3 tools/history.py ctr --video ID`.
4. **Re-test each lesson against what exists now.** Count videos that support and
   contradict it; a lesson with contradictions is downgraded, not quietly kept.
5. **Propose, do not write.** Memory changes go through `/remember`.

## SOURCES

`config` for the experiment log and memory files, `derived` for the summaries.

## THIS SKILL'S LIMITS

- A hit is a result above the registered baseline; it is not proof the recommendation caused it.
- Lessons start as `hypothesis` and are promoted only with evidence.

## OUTPUT

Lessons grouped by status (hypothesis / supported / contradicted), each with its evidence counts and last validation date, then the agent's own hit rate and forecast error with their confidence.
