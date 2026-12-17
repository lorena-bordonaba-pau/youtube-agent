# Agent instructions (for any coding agent)

This repository is a YouTube data coach. Its operating contract is
[`CLAUDE.md`](CLAUDE.md): read it first and follow it, whichever agent you are.
It was written for Claude Code, but the part that matters is not Claude-specific.

What is portable:

- **The tools** (`tools/*.py`) are plain Python scripts. Each prints a JSON
  envelope with a `source` field and exits with the codes in
  `tools/lib/contract.py`. Catalogue and commands: [`TOOLS.md`](TOOLS.md).
- **The honesty rules**: measure before opining, cite only figures and IDs that
  a tool returned, label every figure by its `source`, and never present a
  heuristic as data or a score as a CTR prediction. Limits: [`LIMITS.md`](LIMITS.md).
- **The procedures** are in `.claude/skills/*/SKILL.md`: ordinary Markdown
  that lists the commands to run in order. Read them as runbooks.
- **Memory** is the Markdown in `memory/`, indexed by `memory/MEMORY.md`.

What is Claude Code only: the `/commands` in `.claude/commands/`, the hooks in
`.claude/settings.json` and the subagents in `.claude/agents/`. Without them,
open the matching `SKILL.md` and follow it by hand.

No credentials? `python3 tools/demo.py` creates an invented channel so you can
run the tools end to end. It is fictional and proves nothing about YouTube.

An MCP server exposing the tools is not provided.
