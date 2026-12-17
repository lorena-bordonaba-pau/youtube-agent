---
description: What should I record now? Ideas from real outliers, emerging trends and gaps in your language. Runs the competitor-ideation skill.
---

Run the `competitor-ideation` skill, following its execution order exactly.
Focus, if the user gave one: $ARGUMENTS

After the ideation, if the board has been synced at least twice, cross it with
`python3 tools/trend_radar.py` (what is growing) and `python3 tools/market_gaps.py`
(what works abroad and not yet in your language). Both are heuristics: say so.
