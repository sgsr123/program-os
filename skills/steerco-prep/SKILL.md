---
name: steerco-prep
description: Write a one-page decision memo for a steering committee, with options, trade-offs, forecast odds and a recommendation. Use when asked to prepare a steerco, a pre-read, a decision memo, or an escalation to leadership.
execution_mode: standard
side_effects: local
quality_gates: [one_decision_per_memo, options_include_do_nothing, forecast_attached]
triggers: [steerco, steering committee, pre-read, decision memo, escalate to leadership]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill steerco-prep --program <slug>`. Apply it
- What was decided or tried before: `python3 scripts/knowledge.py search '<topic>' --program <slug>`. Open the source
  before you rely on a match
- `programs/<slug>/charter.json`, `decisions.jsonl`, the latest file in `programs/<slug>/status/`
- `network/stakeholders.json` and `programs/<slug>/stakeholders.json` (who may decide this)
- `identity/voice.md`, the steerco row
- `programs/<slug>/cache/<date>/status-pack.json`, after step 2

## Steps

1. **Freshness.** Run `python3 scripts/freshness_check.py --program <slug>`. If it exits 1, stop and
   offer [A] confirm, [B] refresh, [C] override, exactly as `status-trueup` step 1 does.
2. Pull the sources, then run `python3 scripts/status_pack.py --program <slug>`.
3. **Find the one decision.** It must be something this committee can decide and the program cannot.
   Two decisions need two memos.
4. **Write the options.** Always include doing nothing, with its odds. Give each option what it costs, what
   it gains, and its forecast. For a scope option, find what fits by the date with
   `python3 scripts/forecast.py --program <slug> --team <team> --how-many-by <date>`. Do not combine
   odds in your head. If no script gives a number, say that it is not known.
5. **Recommend one**, with the reason, what would change your mind, and the date by which waiting becomes
   its own decision.
6. After the meeting, append the outcome to `decisions.jsonl`, with this memo's path in `source`.

## Gates

| Gate | Pass when |
|---|---|
| `one_decision_per_memo` | The memo has one `## The decision` section, and it holds one question |
| `options_include_do_nothing` | One option is to change nothing, with its odds |
| `forecast_attached` | P50, P85, P95, the committed date, the odds and the forecast id appear |

## Output

`programs/<slug>/memos/<snapshot date>-steerco-prep.md`, one page: grounding line; `Audience: steerco`;
`## The decision`; `## Recommendation`; `## Options` (table); `## Forecast`; `## What would change this`;
`## Not covered`.

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill steerco-prep --program <slug> --output <output file> --gates '<json>' --summary '<one line>'`
3. Save any correction, decision or preference that a fresh session would need (S8):
   `python3 scripts/learn.py save --category <category> --fact '<fact>'`, with `--skill`, `--program` or `--audience`
   when it applies only there.
