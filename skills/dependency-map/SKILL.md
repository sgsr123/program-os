---
name: dependency-map
description: Map what blocks what, the critical path and the asks between teams. Use when asked about dependencies, blockers, the critical path, "what are we waiting on", or who is blocking whom.
execution_mode: standard
side_effects: local
quality_gates: [every_cross_team_blocker_has_owner_and_need_by, cycles_reported]
triggers: [dependencies, blockers, critical path, what are we waiting on, who is blocking whom]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill dependency-map --program <slug>`. Apply it
- `programs/<slug>/dependencies.jsonl`, `programs/<slug>/charter.json`
- `network/stakeholders.json` and `programs/<slug>/stakeholders.json`

## Steps

1. Pull the program's sources if the snapshot is older than today (`status-trueup`, step 2).
2. Run `python3 scripts/deps_graph.py --program <slug>`.
3. Report every cycle first. A cycle has no finish date until someone removes a link, so name the
   link to remove and who can decide it.
4. Report the critical path in order, with its P85 finish.
5. For each entry in `late_edges`, write the ask: who needs what, from whom, by when, and the
   blocker's P85 finish.
6. For each entry in `cross_team_incomplete`, ask the blocking team's lead for an owner and a date.
   When you get them, append a record to `dependencies.jsonl`
   (`id, from_issue, to_issue, from_team, to_team, link_type, need_by, owner, status, source`).
7. If `in_register_not_in_tracker` is not empty, the register and the tracker disagree. Say which.
8. If `programs/<slug>/cache/system-map.json` exists, list each edge there whose `tracker` is "no link": the code
   depends on another team and the tracker does not say so. If it does not exist, put code dependencies under
   `## Not covered` and offer `/system-map`.
9. "Nothing is blocked" needs S3: name the link types and boards that were read.

## Gates

| Gate | Pass when |
|---|---|
| `every_cross_team_blocker_has_owner_and_need_by` | `cross_team_incomplete` is empty. On the fixture it must fail on exactly the three cycle items in `fixtures/expected.json` |
| `cycles_reported` | Every list in `cycles` is in the output, with the link to remove |

## Output

`programs/<slug>/memos/<snapshot date>-dependency-map.md`: grounding line; `Audience:`; the decision;
cycles; critical path; a table of cross-team asks (from, to, need by, P85 finish, owner);
`## Not covered`.

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill dependency-map --program <slug> --output <output file> --gates '<json>' --summary '<one line>'`
3. Save any correction, decision or preference that a fresh session would need (S8):
   `python3 scripts/learn.py save --category <category> --fact '<fact>'`, with `--skill`, `--program` or `--audience`
   when it applies only there.
