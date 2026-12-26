---
name: program-onboard
description: Set up a program. Interviews for the charter, connects its sources, pulls the first snapshot and takes the baseline. Use when asked to onboard, add or set up a program, connect a tracker or repository, or refresh a stale charter.
execution_mode: interactive
side_effects: local
quality_gates: [definition_of_done_is_checkable, scope_query_returns_items, sources_reachable_or_gap_stated]
triggers: [onboard a program, set up a program, connect Jira or another tracker, refresh the charter]
---

## Context to load

- What I have told you before: `python3 scripts/learn.py recall --skill program-onboard --program <slug>`. Apply it
- `config/sources.json`, `config/status-map.json`, `config/calendar.json`, `config/outward-tools.json`
- `network/stakeholders.json`, and `programs/<slug>/charter.json` if it exists
- `fixtures/charter.json` as the shape of a finished charter

## Steps

1. **Probe this agent's tools, if that has not been done.** Where a `tools` entry in
   `config/sources.json` says `"unprobed"` for this agent, list your own connector tools, record
   the exact names, and read each tool's description. Put every tool that writes into `deny_tools`
   in `config/outward-tools.json`, with `"judged_by": "description"` or `"name"`. Never add a tool
   you did not find.
2. **Ask everything in one message**, with a default for each: goal; measurable outcomes; the
   tracker query that defines the program; epics and labels in scope; teams; audiences; definition
   of done; committed finish date; which systems hold the tracker, code and deploys; closed epics
   with planned and actual dates (for the backtest). Write people into `programs/<slug>/stakeholders.json`,
   which git ignores, never into `network/stakeholders.json`.
3. **Make the definition of done checkable.** Allowed entries: `merge`, `deploy:<env>`, `accept`.
   If the answer is anything else ("QA is happy"), ask what record would prove it.
4. **Connect each source.** Make one read-only call, save a sample in
   `programs/<slug>/cache/samples/`, and write the source's entry in `config/sources.json` with a
   `pull` command. Pick the adapter:
   - With an API key: ask the person to copy `.env.example` to `.env` and fill it in themselves. Never ask for a
     key in chat, and never open `.env`. Then run `python3 scripts/check_connections.py`.
     Jira: `scripts/sources/jira_rest.py`. Helix ALM: `scripts/sources/helix_alm.py`, where
     `scope_query` is the name of a saved filter. Confluence: `scripts/sources/confluence_rest.py`. Any other JSON API:
     write an `api` block and a `field_map`, then run `scripts/sources/rest_pull.py`.
   - No connector and no key yet: show "Connect your tools" in `README.md`. The person adds the MCP server.
   - A tracker connector: save every raw response page in `programs/<slug>/cache/<date>/raw/`, page to
     the end, write the source's `field_map`, then run `scripts/sources/connector_normalize.py`.
   - Anything else: `scripts/sources/csv_import.py`.
   - Merges and deploys: `scripts/sources/ships_git.py`.
   A source you cannot reach stays in the file with `"reachable": false` and the reason in `gap`.
5. **Write `programs/<slug>/charter.json`**, with `_freshness.last_reviewed` set to today.
6. **Pull**, using each source's `pull` command. An unmapped status stops the pull: ask which
   category it belongs to and add it to `config/status-map.json`. Use `--quarantine-unmapped` only
   when nobody can answer now.
7. **Prove the scope.** Run `python3 scripts/status_pack.py --program <slug>` and read `scope`.
   Show the issues that epics, labels or links alone would have missed, and ask whether they belong.
8. **Take the baseline**: `{date, committed_finish, scope_count}`, with `scope_count` from the pack.
   Set it once. If the commitment changes later, record a decision; do not edit the baseline quietly.
9. Add the program to `portfolio/portfolio.json`. If closed epics were given, write
   `programs/<slug>/closed-epics.json` and run
   `python3 scripts/backtest.py --program <slug> --epics programs/<slug>/closed-epics.json`.
10. If I have local clones of the code or an architecture diagram, offer `/system-map`.

On fixtures: `fixtures/charter.json` holds the interview answers, and
`python3 scripts/make_fixtures.py --install` does steps 4 to 6.

## Gates

| Gate | Pass when |
|---|---|
| `definition_of_done_is_checkable` | `python3 scripts/evidence_check.py --program <slug>` exits 0 |
| `scope_query_returns_items` | `scope.in_scope` in the pack is above 0, and the snapshot has no count gap |
| `sources_reachable_or_gap_stated` | Every id in the charter's `sources` is reachable with a sample, or has a `gap` |

## Output

`programs/<slug>/memos/<snapshot date>-program-onboard.md`: the grounding line from the pack;
`Audience:`; the decision (is this charter right?); goal and outcomes; scope with counts; the source
table with gaps; the baseline; `## Not covered`.

## Post-flight

1. `python3 scripts/check_output.py <output file>`. Fix what fails.
2. `python3 scripts/lib/common.py postflight --skill program-onboard --program <slug> --output <output file> --gates '<json>' --summary '<one line>'`
3. Save any correction, decision or preference that a fresh session would need (S8):
   `python3 scripts/learn.py save --category <category> --fact '<fact>'`, with `--skill`, `--program` or `--audience`
   when it applies only there.
