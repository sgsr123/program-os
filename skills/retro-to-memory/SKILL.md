---
name: retro-to-memory
description: Close out a milestone. Scores its forecasts, records what was learned and what failed with a prevention, and proposes heuristics. Use after a milestone, release or incident closes, or when asked for a retro or lessons learned.
execution_mode: standard
side_effects: local
quality_gates: [forecasts_scored, at_least_one_prevention]
triggers: [retro, lessons learned, close the milestone, score the forecasts, how good were our forecasts]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill retro-to-memory --program <slug>`. Apply it
- `programs/<slug>/forecasts.jsonl`, `raid.jsonl`, `decisions.jsonl`, and the milestone's status files
- `memory/failures.jsonl`, `programs/<slug>/memory/failures.jsonl` if it exists, `memory/heuristics.json`

## Steps

1. Pull the program's sources, so that the actual dates are in the snapshot.
2. Run `python3 scripts/forecast_score.py --program <slug>`. It appends scored records and prints the calibration.
3. Compare what we said with what happened: forecast against finish; risks that became issues, and how early
   we logged them (`raid_check.py`, `lead_time_days`); issues that no risk had named.
4. Append to `programs/<slug>/memory/failures.jsonl`: `date, what_happened, root_cause, impact, prevention, tags`. A prevention
   changes a check, a gate or a habit. "Be more careful" is not a prevention.
5. Save what a fresh session would need: `python3 scripts/learn.py save --category <category> --fact '<fact>'
   --why '<why>' --program <slug>`. It stays on this machine; add `--shared` only if I say others may read it.
6. Add heuristic candidates to `heuristics.json`:
   `{rule, context, enforcement, last_validated, status: "candidate", confirmations: 1}`. If this case
   confirms an existing one, add 1 to its `confirmations`. At 3, ask me whether to make it `active`. Never
   activate one yourself.
7. If the harness itself was wrong (a stale charter, a rule that misfired), append a claim to
   `operations/feedback.jsonl` with `status: open`. Do not change the target.

For the fixture program, append failures and learnings to `programs/fixture/memory/` with `common.py append`,
never to `memory/`.

## Gates

| Gate | Pass when |
|---|---|
| `forecasts_scored` | `forecast_score.py` exits 0, and every forecast for this milestone whose P95 has passed has a `scored_date` |
| `at_least_one_prevention` | At least one new `failures.jsonl` record has a non-empty `prevention` |

## Output

`programs/<slug>/memos/<snapshot date>-retro-to-memory.md`: grounding line; `Audience:`; the one change to
make; forecast scores with n; what surprised us; preventions; heuristic candidates; `## Not covered`.

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill retro-to-memory --program <slug> --output <output file> --gates '<json>' --summary '<one line>'`
3. Save any correction, decision or preference that a fresh session would need (S8):
   `python3 scripts/learn.py save --category <category> --fact '<fact>'`, with `--skill`, `--program` or `--audience`
   when it applies only there.
