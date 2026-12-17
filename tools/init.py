#!/usr/bin/env python3
"""Harness status at session start. Run from the SessionStart hook.

Prints what the agent needs to know BEFORE its first reply: whether there are
credentials, whether the voice profile is populated, when the channel was last
measured. Without this, it finds out halfway through an answer.

It never fails: if something goes wrong it reports it as a notice. A hook that
crashes blocks the session from starting.
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import auth, cache, database  # noqa: E402
from lib.contract import (BASE_DIR, CONFIG_DIR, DATA_DIR,  # noqa: E402
                          MEMORY_DIR)

# Lower runs first. NEEDS_CREDENTIALS items are hidden while credentials are
# the blocker, because they cannot be actioned yet.
PRIORITY_CREDENTIALS = 1
PRIORITY_CONFIG = 2
PRIORITY_NEEDS_CREDENTIALS = 3
PRIORITY_OPTIONAL = 4



def dias_desde(date: str) -> int | None:
    try:
        return (datetime.now() - datetime.strptime(date, "%Y-%m-%d")).days
    except Exception:  # noqa: BLE001
        return None


def main() -> None:
    lines = ["=== YouTube coach harness ==="]
    warnings = []

    # Credentials
    try:
        est = auth.status()
        lines.append(f"Credentials: {'OK' if est['ok'] else 'NO'} — {est['reason']}")
        if not est["ok"]:
            warnings.append((PRIORITY_CREDENTIALS, est.get("hint", "")))
    except Exception as e:  # noqa: BLE001
        lines.append(f"Credentials: could not verify ({e})")

    # Last channel snapshot
    # (a fresh clone has no database yet: do not create one just to look)
    last, n_snaps = None, 0
    if database.DB_PATH.exists() or database.LEGACY_SNAPSHOTS.exists():
        try:
            last, n_snaps = database.latest_snapshot(database.connect())
        except Exception as e:  # noqa: BLE001
            lines.append(f"Last snapshot: unreadable ({e})")
    if last:
        try:
            d = dias_desde(last["date"])
            freshness = "today" if d == 0 else f"{d} days ago"
            lines.append(
                f"Last snapshot: {last['date']} ({freshness}) — "
                f"{last['subs']} subs, {last['views']} views/"
                f"{last['window_days']}d · {n_snaps} snapshots in total")
            if d is not None and d > 14:
                warnings.append((PRIORITY_NEEDS_CREDENTIALS,
                                 "Channel data is more than 2 weeks old: run "
                                 "`python3 tools/yt_report.py` before quoting "
                                 "figures."))
        except Exception as e:  # noqa: BLE001
            lines.append(f"Last snapshot: unreadable ({e})")
    else:
        lines.append("Last snapshot: none yet")
        warnings.append((PRIORITY_NEEDS_CREDENTIALS,
                         "No baseline yet. Run `python3 tools/yt_report.py` "
                         "to get your own data."))

    # Voice profile — the scripting skill depends on it
    voz = MEMORY_DIR / "voice_profile.md"
    if voz.exists():
        body = voz.read_text(encoding="utf-8").split("---", 2)[-1].strip()
        words = len(body.split())
        # The placeholder explains how to fill it and runs ~160 words, so
        # counting length alone would give a false "populated". The explicit
        # marker wins.
        populated = "NOT POPULATED" not in body.upper() and words > 150
        lines.append(f"Voice profile: {'populated' if populated else 'EMPTY'} "
                      f"({words} words)")
        if not populated:
            warnings.append((PRIORITY_NEEDS_CREDENTIALS,
                             "The voice profile is empty. The scripting skill "
                             "must build it from real transcripts before "
                             "writing, not invent it."))
    else:
        lines.append("Voice profile: does not exist")

    # Strategy stage — the order is kickoff, then competitors, then ideas.
    # Each flow is started by the creator; this only says which one is next.
    strategy = MEMORY_DIR / "strategy.md"
    text = strategy.read_text(encoding="utf-8") if strategy.exists() else ""
    stage = next((l.split("**Stage:**", 1)[1].strip() for l in text.splitlines()
                  if l.startswith("**Stage:**")), "")
    if not text or "NOT POPULATED" in text.upper() or stage in ("", "not started"):
        lines.append("Strategy: NOT STARTED")
        warnings.append((PRIORITY_CONFIG,
                         "No strategy yet. Run `/kickoff`: it asks what the "
                         "channel sells and who it is for, in plain words, and "
                         "writes the strategy. Everything else builds on it."))
    elif stage == "strategy":
        lines.append("Strategy: written — pillars PROVISIONAL")
        warnings.append((PRIORITY_NEEDS_CREDENTIALS,
                         "Pillars not backed by the market yet. Run "
                         "`/competitors` to map who already wins with your "
                         "audience and validate each channel."))
    else:
        lines.append(f"Strategy: {stage}")

    # Memory freshness — nothing writes memory on its own, so the nudge lives
    # here: SessionStart is the one hook whose output reaches the agent. The
    # journal is the file that goes stale first: it only grows if someone
    # records what each video did against what was predicted.
    try:
        files = [f for f in MEMORY_DIR.glob("*.md") if f.name != "MEMORY.md"]
        empty = sum("NOT POPULATED" in f.read_text(encoding="utf-8").upper()
                    for f in files)
        journal = MEMORY_DIR / "conversation_journal.md"
        age = ((datetime.now() - datetime.fromtimestamp(journal.stat().st_mtime)).days
               if journal.exists() else None)
        lines.append(f"Memory: {len(files)} files, {empty} not populated · "
                     f"journal last updated "
                     f"{'never' if age is None else f'{age} days ago'}")
        if age is None or age > 14:
            warnings.append((PRIORITY_OPTIONAL,
                             "The history journal has not been updated in over "
                             "2 weeks. Before this session ends, offer "
                             "`/remember` to record outcomes and stable "
                             "learnings (nothing is written without a yes)."))
    except Exception as e:  # noqa: BLE001
        lines.append(f"Memory: unreadable ({e})")

    # Real CTR from Studio — without it the rubrics stay unvalidated
    ctr = DATA_DIR / "history" / "studio_ctr.json"
    if ctr.exists():
        try:
            n = len(json.loads(ctr.read_text(encoding="utf-8"))["videos"])
            lines.append(f"Studio CTR: {n} videos ingested")
        except Exception:  # noqa: BLE001
            lines.append("Studio CTR: file unreadable")
    else:
        lines.append("Studio CTR: not ingested — the scoring rubrics remain "
                      "UNVALIDATED against real CTR")

    # Initial configuration — the step people skip and the one that hurts
    # most. A harness with no identity filled in gives textbook advice, which
    # is exactly what this project exists not to do.
    unconfigured = []
    contract = BASE_DIR / "CLAUDE.md"
    if contract.exists() and "[CHANNEL TOPIC]" in contract.read_text(encoding="utf-8"):
        unconfigured.append("section 1 of CLAUDE.md (channel identity)")
    channel_cfg = CONFIG_DIR / "config.json"
    if channel_cfg.exists():
        try:
            if not json.loads(channel_cfg.read_text(encoding="utf-8")).get("channel_context"):
                unconfigured.append("`channel_context` in config/config.json")
        except Exception:  # noqa: BLE001
            unconfigured.append("config/config.json (unreadable)")
    if unconfigured:
        lines.append("Configuration: NOT PERSONALISED")
        warnings.append((PRIORITY_CONFIG,
            "INSTALLATION NOT PERSONALISED. Still to fill in: "
            + "; ".join(unconfigured)
            + ". Until that is done the agent does not know what your "
              "channel is about and will give generic advice. `/kickoff` "
              "fills them in."))
    else:
        lines.append("Configuration: personalised")

    # Image provider — the visual branch needs a live one
    prov_cfg = CONFIG_DIR / "image_providers.json"
    if prov_cfg.exists():
        try:
            pc = json.loads(prov_cfg.read_text(encoding="utf-8"))
            provider = pc.get("provider")
            if provider == "fal":
                has_key = bool(os.environ.get(
                    pc["fal"].get("key_env", "FAL_KEY"), "").strip())
                lines.append(f"Image: fal.ai provider — "
                              f"{'key OK' if has_key else 'NO KEY'}")
                if not has_key:
                    warnings.append(
                        (PRIORITY_OPTIONAL,
                         "No FAL_KEY: the visual branch only works in "
                         "--dry-run. Put FAL_KEY in your .env (see "
                         ".env.example) and start a new session."))
                no_slug = [k for k in ("generate", "edit")
                            if not pc["fal"]["models"].get(k)]
                if no_slug:
                    warnings.append(
                        (PRIORITY_OPTIONAL,
                         f"Unresolved model slugs: {', '.join(no_slug)}. The "
                         "gpt-image-2 fallback will be used; to use another "
                         "model, write its slug in "
                         "config/image_providers.json."))
            else:
                lines.append(f"Image: provider {provider} (via MCP) — "
                              "the tool returns the call, it does not generate")
        except Exception:  # noqa: BLE001
            lines.append("Image: configuration unreadable")

    # Cache
    try:
        c = cache.status()
        lines.append(f"Cache: {c['entries']} entries {c['families'] or ''}")
    except Exception:  # noqa: BLE001
        pass

    # Ordered by dependency, and anything blocked by an earlier step is
    # hidden: telling someone to run yt_report.py before they have
    # credentials sends them straight into exit code 2.
    if warnings:
        ordered = sorted((w for w in warnings if w), key=lambda w: w[0])
        blocked = any(p == PRIORITY_CREDENTIALS for p, _ in ordered)
        shown = [t for p, t in ordered
                 if not (blocked and p == PRIORITY_NEEDS_CREDENTIALS)]
        if shown:
            lines.append("\nNext steps:")
            lines += [f"  {i}. {t}" for i, t in enumerate(shown, 1)]

    lines.append(f"\nContract: {BASE_DIR / 'CLAUDE.md'} · "
                  f"Tools: {BASE_DIR / 'TOOLS.md'} · "
                  f"Limits: {BASE_DIR / 'LIMITS.md'}")
    print("\n".join(lines))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 — a hook must never break the session
        print(f"[init] Could not build the status line: {e}")
