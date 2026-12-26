---
name: forecast
description: Finish-date or item-count forecast with odds, and what would move it. Use when asked "when will it be done", "will we make the date", "how much can we finish by", or for a forecast or confidence level.
execution_mode: standard
side_effects: local
quality_gates: [backtest_passed_for_this_program_or_fixtures, stability_stated]
triggers: [forecast, when will it be done, will we make the date, how much by a date, confidence in the date]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill forecast --program <slug> --audience <audience>`. Apply it
- `programs/<slug>/charter.json` (`baseline`), `programs/<slug>/forecasts.jsonl`
- `identity/voice.md`

## Steps

1. Pull the program's sources if the snapshot is older than today (`status-trueup`, step 2).
2. Run the forecast that matches the question:
   - Whole program: `python3 scripts/forecast.py --program <slug>`
   - One team or epic: add `--team <team>` or `--epic <key>`
   - A count by a date: `--team <team> --how-many-by <date>`
3. Run it again with `--scope-growth --no-log`. The gap between the two is the cost of new scope.
4. Run the backtest: `python3 scripts/backtest.py --program <slug> --epics programs/<slug>/closed-epics.json`,
   or `python3 scripts/backtest.py --history fixtures/history` when the program has no closed epics.
   Say which one it was: a fixture backtest proves the method, not this team.
5. If the result says `unstable`, `unknown`, `insufficient_history` or `shared_throughput`, say so
   beside the date, with the reason. With `insufficient_history`, also recommend a range from
   comparable closed work.
6. Explain which team sets the date (`by_team`) and the two or three things that would move it.

## Gates

| Gate | Pass when |
|---|---|
| `backtest_passed_for_this_program_or_fixtures` | With 30 or more replay points: P85 hit rate from 0.70 to 0.95. With fewer, record `warning` and the n |
| `stability_stated` | The text gives the stability label and its reason |

## Output

`programs/<slug>/memos/<snapshot date>-forecast.md`: grounding line with this forecast's id; `Audience:`;
the answer in one sentence; the P50, P85, P95 table; the odds of the committed date; method, window
and input hash; what would move it; the backtest with its n; `## Not covered`.

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill forecast --program <slug> --output <output file> --gates '<json>' --summary '<one line>'`
3. Save any correction, decision or preference that a fresh session would need (S8):
   `python3 scripts/learn.py save --category <category> --fact '<fact>'`, with `--skill`, `--program` or `--audience`
   when it applies only there.
