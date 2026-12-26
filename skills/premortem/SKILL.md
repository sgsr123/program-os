---
name: premortem
description: Imagine the milestone has already failed, work out why, and log each cause as a risk with a trigger. Use at the start of a milestone or release, or when asked for a premortem or "how could this fail".
execution_mode: standard
side_effects: local
quality_gates: [each_cause_has_trigger]
triggers: [premortem, how could this fail, milestone kickoff, start of a release]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill premortem --program <slug>`. Apply it
- What was decided or tried before: `python3 scripts/knowledge.py search '<topic>' --program <slug>`. Open the source
  before you rely on a match
- `programs/<slug>/charter.json`, and the active records in `raid.jsonl`
- `memory/failures.jsonl`, `programs/<slug>/memory/failures.jsonl` if it exists, `memory/heuristics.json`
- `programs/<slug>/cache/<date>/status-pack.json` (run `python3 scripts/status_pack.py --program <slug>` if it is missing)

## Steps

1. State the scene: "It is three months later and this milestone failed. Why?"
2. Write causes from three directions: what the data already shows (the pack), what has gone wrong
   before (`failures.jsonl`), and what no system would show (people, vendors, decisions). If people are
   available, ask them first, before they see your list. After that, run
   `python3 scripts/program_types.py check --program <slug>` and use `risks_not_considered` to find what everyone missed.
3. Drop causes that the RAID log already holds. Name the item that covers each.
4. Keep at most seven. For each: the cause, a trigger someone could observe, the date to look, an owner
   from the stakeholder files, impact and likelihood.
5. Append each as a RAID record with `roam: open` and `source: "premortem <date>"`. If it came from a usual risk, add its
   id: `"premortem <date>; program type: <risk id>"`. If I say one does not apply, put my reason in the charter's `ruled_out`:
   `python3 scripts/lib/common.py append programs/<slug>/raid.jsonl '<json>' --id-prefix R`.
   A cause with no observable trigger is not logged. Rewrite it or drop it.
6. Name the one action that would remove the most risk this week.

## Gates

| Gate | Pass when |
|---|---|
| `each_cause_has_trigger` | Every record added has a non-empty `trigger`, `trigger_date`, `owner` and `due_date`; `python3 scripts/raid_check.py --program <slug>` lists none of the new ids under a fault |

## Output

`programs/<slug>/memos/<snapshot date>-premortem.md`: grounding line; `Audience:`; the one action to
take; the causes with trigger, date and owner; causes already covered; `## Not covered`.

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill premortem --program <slug> --output <output file> --gates '<json>' --summary '<one line>'`
3. Save any correction, decision or preference that a fresh session would need (S8):
   `python3 scripts/learn.py save --category <category> --fact '<fact>'`, with `--skill`, `--program` or `--audience`
   when it applies only there.
