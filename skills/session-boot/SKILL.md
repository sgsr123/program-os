---
name: session-boot
description: Start or resume a working session. Runs the health checks, reloads the saved state and names the open work. Use at the start of a chat, after the history was compacted or summarised, or when asked "where were we".
execution_mode: standard
side_effects: local
quality_gates: [checks_run]
triggers: [start of a session, after a compaction, where were we, what needs my attention]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill session-boot --program <slug>`. Apply it
- `operations/session-state.json`
- `RULES.md`, if it is not in your context already

## Steps

1. Run the briefing: `python3 scripts/briefing.py`.
2. Run the health checks: `python3 scripts/jsonl_check.py`, `python3 scripts/freshness_check.py` and
   `python3 scripts/sync_surfaces.py --check`.
3. Run `git config core.hooksPath`. If it does not print `hooks/git`, run `python3 scripts/install_git_hooks.py`.
4. If `config/sources.json` still says `"unprobed"` for this agent, say so. `/program-onboard`, step 1, fixes it.
5. Read `BUILD-STATE.md`. If a step is unchecked, name it.
6. Pick the program in `session-state.json`, or the first one in `portfolio/portfolio.json`. Get its grounding
   line with `python3 scripts/status_pack.py --program <slug>`.
7. If the briefing lists suggestions, show each one with its evidence and ask: accept, reject or snooze? Then run
   `python3 scripts/learn.py answer <id> <answer>`. Never answer for me.
8. Name the open work in order of what is most overdue, and suggest the one thing to do first. Start nothing.

## Gates

| Gate | Pass when |
|---|---|
| `checks_run` | All four commands in steps 1 and 2 ran, and each non-zero exit is reported |

## Output

`programs/<slug>/memos/<snapshot date>-session-boot.md`, under 25 lines, replaced each time: grounding line;
`Audience: team`; what to do first; check results; open work; `## Not covered`. Say the same in chat.

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill session-boot --program <slug> --output <output file> --gates '<json>' --summary '<keep the last summary>' --open-work '<item>'`,
   with `--open-work` once per item. This replaces the saved state, so carry over what is still open.
