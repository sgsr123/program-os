---
name: status-trueup
description: Evidence-backed program status for one audience. Use when asked for status, a weekly update, "where are we", "are we on track", or a RAG for a program.
execution_mode: standard
side_effects: local
quality_gates: [decision_named, every_done_has_evidence, denominator_stated, not_covered_listed, forecast_attached]
triggers: [status, weekly update, where are we, are we on track, RAG]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill status-trueup --program <slug> --audience <audience>`. Apply it
- `programs/<slug>/charter.json`, the latest file in `programs/<slug>/status/`
- `identity/voice.md` (the row for this audience)
- After step 3: `programs/<slug>/cache/<date>/status-pack.json`. No other data source.

## Steps

1. **Freshness.** Run `python3 scripts/freshness_check.py --program <slug>`. If it exits 1, stop and
   offer: [A] the charter is still right (set `last_reviewed` to today), [B] refresh it now with
   `/program-onboard`, [C] override. On [C], append to `operations/audit-log.jsonl`
   (`date, action, target, reason, by`) and put `⚠️ CONTEXT UNVERIFIED` on every heading.
2. **Pull.** For each id in the charter's `sources`, run that source's `pull` command from
   `config/sources.json`. For a connector source, first call the tracker tool recorded there for
   this agent, page to the end, and save the raw responses. If a pull fails, use the last snapshot
   and say so in the first paragraph.
3. **Analyse.** Run `python3 scripts/status_pack.py --program <slug>`.
4. **Read what changed.** Compare with the last status file: dates, RAG, claimed items, new risks.
5. **Choose the decision** this report serves: the one thing the audience can do that would change
   the outcome most. Look at late blockers, claimed-done items and RAID items with no owner first.
6. **Write** the file. Every number comes from the pack; do no arithmetic of your own. Count only
   items labelled `done` as done, and call `claimed` items claimed, with their keys. The pack's
   `rag.suggested` is a rule. You may report another colour if you say why in the same line.

## Gates

| Gate | Pass when |
|---|---|
| `decision_named` | The first section after the grounding line is one decision, with who decides and by when |
| `every_done_has_evidence` | Items reported as done equal `evidence.counts.done`; every claimed item is named or counted as claimed |
| `denominator_stated` | The text says how many of how many in-scope issues have full history |
| `not_covered_listed` | `## Not covered` holds every entry of the pack's `not_covered` |
| `forecast_attached` | P50, P85 and P95, the committed date, the odds of meeting it, the stability, and the forecast id appear |

## Output

`programs/<slug>/status/<snapshot date>-<audience>.md`:

```markdown
<grounding line from the pack>

# <Program> status, <snapshot date>

Audience: <audience>
RAG: <green|amber|red> (<the reason, in one line>)

## Decision needed
## Forecast
## What is done, and what is only claimed
## Risks and blockers
## Asks
## Not covered
```

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill status-trueup --program <slug> --output <output file> --gates '<json>' --summary '<one line>'`
3. Save any correction, decision or preference that a fresh session would need (S8):
   `python3 scripts/learn.py save --category <category> --fact '<fact>'`, with `--skill`, `--program` or `--audience`
   when it applies only there.
4. In chat, start with the grounding line, then give the path and three lines at most.
