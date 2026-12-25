# Build state

**Agent running this build:** Claude Code (desktop app), model Claude Opus 5.6
**Mode:** fixtures
**Branch:** `build/program-os`

Resume here: continue from the first unchecked step. Steps are those of §9 of the build prompt.

## Environment (probed 2026-12-25)

| Item | Found |
|---|---|
| Python | `python3` is 3.13.5; `/usr/bin/python3` is 3.9.6, used to test the 3.9 minimum. Command recorded for hooks, tasks and pre-commit: `python3` |
| git | 2.35.1; the folder was empty, so `git init` was run |
| gh | installed and signed in |
| VS Code | 1.148.0 with the bundled Copilot extension |
| Prompt key | `agent: agent`. Confirmed in VS Code's bundled customization docs, so nothing to confirm |
| Copilot hooks | VS Code 1.148 documents agent hooks and can load `.claude/settings.json`. None are wired for Copilot, because no real event has been captured. The Claude hooks fail open on events they do not recognise |
| Connectors (Claude) | Gmail, Google Calendar, Google Drive, Todoist, Claude Docs. No issue tracker, roadmap, wiki or chat connector |
| Connectors (Copilot) | unprobed; `/program-onboard` fills this in |

## Interview answers

1. Folder: this folder. 2. Role: TPM; weekly to a director, monthly to a steering committee (default).
3. Programs: none yet. 4. Done = merged and deployed to production. 5. Friday, monthly (default).
6. Monday to Friday, no holidays (default). 7. No closed epics given, so backtest on fixtures only.
8. UTC display (default).

## Steps

- [x] 1. Phase 0: environment, interview, `config/sources.json`
- [x] 2. Layout, `CLAUDE.md`, `RULES.md`, schemas
- [x] 3. `scripts/lib/common.py`, `make_fixtures.py`
- [x] 4. Adapters and analysis scripts
- [ ] 5. Check scripts, `sync_surfaces.py`, git pre-commit hook
- [ ] 6. Claude hooks, `.vscode/tasks.json`
- [ ] 7. The ten skills, each run on fixtures
- [ ] 8. `verify_build.py` exits 0
- [ ] 9. Two-agent parity check; live backtest

## Log

- Steps 1–2: probe and interview recorded; every JSONL starts with its `_schema` line.
- Step 3: `python3 -m unittest tests.test_common tests.test_make_fixtures` exits 0; fixtures are byte-identical on Python 3.9.6 and 3.13.5.
- Step 4: 76 tests exit 0 on Python 3.13.5 and 3.9.6; the fixture pipeline writes a status pack; repeated runs give the same bytes.

## Decisions made during the build

- Most connector tools were judged read or write by name (`judged_by: name`); the six ambiguous
  ones were judged by description. Anything unclear went in the deny list, so the cost of a
  wrong guess is one extra approval.
- A program forecast is the latest finish across its teams, trial by trial. One pooled throughput
  would assume that any team can finish any item.
- Evidence dated before an issue's last reopen does not count for its current Done.
- `status_pack.py` compares against the last report dated before the snapshot, so writing a report
  never changes the pack, and both agents get the same bytes.
- An identical forecast is logged once, so re-running a status does not skew the calibration.

## Blocked

None.
