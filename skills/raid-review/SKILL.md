---
name: raid-review
description: Review the risk log and propose risks the data already shows. Use when asked about risks, issues, assumptions, the RAID log, "what could go wrong now", or what needs escalating.
execution_mode: standard
side_effects: local
quality_gates: [owner_trigger_due_on_every_item]
triggers: [risks, RAID log, issues, what needs escalating, what are we worried about]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill raid-review --program <slug>`. Apply it
- What was decided or tried before: `python3 scripts/knowledge.py search '<topic>' --program <slug>`. Open the source
  before you rely on a match
- `programs/<slug>/raid.jsonl` through `python3 scripts/lib/common.py show programs/<slug>/raid.jsonl`
- `programs/<slug>/cache/<date>/status-pack.json` (run `python3 scripts/status_pack.py --program <slug>` if it is missing)
- `network/stakeholders.json` and `programs/<slug>/stakeholders.json`

## Steps

1. Run `python3 scripts/raid_check.py --program <slug> --gate`. Exit 1 means the gate fails; the
   output still lists everything.
2. For each item past its trigger date, find out from the owning source whether the trigger
   happened. If it did, the risk is now an issue: set `became_issue_date`.
3. Look for risks the log does not have, in the pack: aging work (`flow.aging_wip`), unstable
   throughput (`forecast.stability`), late blockers and cycles (`dependencies`), claimed-done items
   (`evidence.claimed`). If `programs/<slug>/cache/system-map.json` exists, add its `proposed_risks`. Skip one that an existing item already covers.
   Then run `python3 scripts/program_types.py check --program <slug>`. For each entry in `risks_not_considered`, look where
   `look` says. Propose it only if you find something there, and quote what you found. The rest are questions for me, not risks.
4. Write each proposal with a title, a trigger someone could observe, a trigger date, a due date and
   a proposed owner from the stakeholder files. Do not log a proposal until I accept it. Then append
   it: `python3 scripts/lib/common.py append programs/<slug>/raid.jsonl '<json>' --id-prefix R`.
   When I accept or turn one down, record it: `python3 scripts/learn.py choice --program <slug> --kind risk
   --item '<item>' --answer <accepted|rejected>`, where the item is one of: aging work, unstable team, late
   blocker, cycle, claimed done, other. For a risk from the code, use the `item` that `system_map.py` gave it.
   For a usual risk, put `program type: <risk id>` in `source`. If I say it does not apply, put my reason in the charter:
   `ruled_out: {"<risk id>": "<reason>"}`. If an item in the log already covers it, append that item again with the id
   added to its `source`.
5. To change an item, append a full record with the same `id`, the new `updated` time and
   `"_supersedes": "<UTC now>"`.
6. "No risks" is a claim about the world. If you say it, name everywhere you looked (S3).

## Gates

| Gate | Pass when |
|---|---|
| `owner_trigger_due_on_every_item` | `raid_check.py --gate` exits 0. On the fixture it must fail on exactly the items in `fixtures/expected.json` |

## Output

`programs/<slug>/memos/<snapshot date>-raid-review.md`: grounding line; `Audience:`; the decision
(who takes the unowned items, or what to escalate); items that break the gate; past trigger or due;
proposed risks with the evidence for each; usual risks nobody has considered yet; median lead time with its n; `## Not covered`.

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill raid-review --program <slug> --output <output file> --gates '<json>' --summary '<one line>'`
3. Save any correction, decision or preference that a fresh session would need (S8):
   `python3 scripts/learn.py save --category <category> --fact '<fact>'`, with `--skill`, `--program` or `--audience`
   when it applies only there.
