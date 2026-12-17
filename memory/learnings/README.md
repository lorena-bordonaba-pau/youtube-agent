# Learnings

One file per field (`titles.md`, `thumbnails.md`, `storytelling.md`, `topics.md`),
created when there is something to put in them. **On a fresh install this folder
is empty, and that is correct.**

Each learning carries its evidence, so it can be re-tested and retired:

```yaml
learning: Thumbnails with fewer elements get a higher CTR on AI tutorials.
evidence:
  videos_analysed: 24
  supporting: 17
  contradicting: 7
confidence: medium        # low (<10 videos) | medium | high (30+ and consistent)
applies_to: [tutorials, long_form]
last_validated: 2026-12-01
status: hypothesis        # hypothesis | supported | contradicted | retired
```

(The numbers above are illustrative, not data about any channel.)

Rules:
- A learning starts as `hypothesis`. It becomes `supported` only with evidence
  from real videos, and it says which ones.
- When new data contradicts it, change `status` and add the counts: do not
  delete it and do not quietly keep citing it.
- `last_validated` older than ~3 months means: re-check before quoting it.
- Written through `/remember`, which proposes and writes only what you approve.
