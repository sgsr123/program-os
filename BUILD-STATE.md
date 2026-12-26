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
| Copilot hooks | VS Code 1.148 documents agent hooks and can load `.claude/settings.json`. None are wired for Copilot, because no real event has been captured. `chat.useClaudeHooks` is off by default. Leave it off: VS Code does not set `CLAUDE_PROJECT_DIR`, so the hook command would not find its script, exit 2, and block every call |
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
- [x] 5. Check scripts, `sync_surfaces.py`, git pre-commit hook
- [x] 6. Claude hooks, `.vscode/tasks.json`
- [x] 7. The ten skills, each run on fixtures
- [x] 8. `verify_build.py` exits 0
- [ ] 9. Two-agent parity check; live backtest. **Pending**: both need something outside this session (see below)

## Log

- Steps 1–2: probe and interview recorded; every JSONL starts with its `_schema` line.
- Step 3: `python3 -m unittest tests.test_common tests.test_make_fixtures` exits 0; fixtures are byte-identical on Python 3.9.6 and 3.13.5.
- Step 4: 76 tests exit 0 on Python 3.13.5 and 3.9.6; the fixture pipeline writes a status pack; repeated runs give the same bytes.
- Step 5: `tests.test_checks` exits 0; `install_git_hooks.py` run, so every commit from here goes through the hook.
- Step 6: `tests.test_claude_hooks` exits 0 (10 read names pass; 10 write names, 5 commands and 16 disguised commands are blocked). Hooks load at session start, so they are live only after a restart in this folder.
- Step 7: all ten skills ran on the fixture program; outputs in `programs/fixture/`. Three gates failed, on exactly the planted faults: `raid-review` (R-003, R-007), `dependency-map` (the three cycle items), `meeting-debrief` (A-005, no owner).
- Defect found and fixed in step 7: a scope-growth forecast with no finish date gave a blank with no reason. It now says which team takes in work faster than it finishes it.
- Step 8: `python3 scripts/verify_build.py` exits 0 on Python 3.13.5 and 3.9.6. Pooled backtest over 345 points: P85 84.3%, P50 59.7%; regime change found on 10 of 10 seeds. A copy with three planted defects failed 4 of 10 checks. A fresh clone gave the same `status-pack.json` bytes.
- After step 9: added API-key connections (`confluence_rest.py`, `rest_pull.py`, `check_connections.py`, `.env.example`). The Jira Data Center and Confluence Data Center adapters have read Atlassian's public sites without a key. No signed-in call, no Cloud site and no MCP tracker has been tried yet.
- Added `helix_alm.py` for Helix ALM (Perforce ALM), written from the published 2026.2 API schema and tested only against a fake. It has never read a real server.
- Added `learn.py`: remember, notice and suggest, kept in `memory/private/` (ignored by git). Self-changes to skills and forecast calibration are left out on purpose. Its patterns have been tested only on simulated use.
- Real programs are ignored by git and refused by the commit check (`check_secrets.py`), because the repository is public.
- Added `/system-map` (`system_map.py`, `lib/diagrams.py`): code and diagrams. Test cases and test results are a later step. Tried on two real Python repositories; the other languages and all diagrams are tested only on small planted examples.
- Session state moved into each program (`sessions.jsonl`, `open-work.jsonl`). Before, one shared file held it, so a second program or skill erased it. Added `knowledge.py`: OKF 0.3 pages and search. `learn.py recall` shows at most 25 lessons and counts the rest. Copilot hooks and program types are later steps.

## Pending (step 9 and §7c)

- **Live hook check.** Restart Claude Code in this folder and trust the project hooks. The briefing should appear at the start.
- **Two-agent parity.** Claude Code's half is done. In VS Code, on this branch, run `/session-boot` then `/status-trueup` for
  `fixture` in Copilot agent mode. Compare `programs/fixture/cache/2026-06-19/status-pack.json` with the one here, apart from
  `memory_entries`, the count in the grounding line, and record ids.
- **Copilot tool names.** `/program-onboard` step 1, run in Copilot.
- **Live backtest, known answer, shadow run, behaviour over time.** These need a real program. Ten or more closed epics for the backtest.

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
- The `.allow-jsonl-rewrite` file opens only the Claude edit guard. The pre-commit hook has no escape
  hatch, so a deliberate migration needs a person to run `git commit --no-verify`.
- Items that `meeting-debrief` finds by reading, and risks that `raid-review` proposes, are listed and not
  logged until accepted. Marked lines are logged at once.
- `session-boot` writes one short memo per snapshot, because every skill must write to `status/` or `memos/`.

## Blocked

None.
