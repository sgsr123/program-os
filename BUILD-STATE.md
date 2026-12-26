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
| Copilot hooks | Wired in `.github/hooks/program-os.json`. Real events were captured on 2026-12-25 from Copilot runtime 1.0.114, the one inside VS Code 1.148.0, run offline with a stand-in model (`tests/data/copilot-events.json`). That runtime also runs `.claude/settings.json` and sets `CLAUDE_PROJECT_DIR`, so the Claude hooks run there too. The older "Local" harness was not tried; leave `chat.useClaudeHooks` off |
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
- Session state moved into each program (`sessions.jsonl`, `open-work.jsonl`). Before, one shared file held it, so a second program or skill erased it. Added `knowledge.py`: OKF 0.3 pages and search. `learn.py recall` shows at most 25 lessons and counts the rest. Copilot hooks and program types came next (below).
- Copilot hooks. Before them, a ledger edit and a connector write both went through in Copilot, and the briefing was dropped. In the real runtime the finished hooks load the briefing once, refuse both with the reason, let an approved command through, ask for a save after a program file changes and not after a save, and send back a status with no grounding line. Defect found there and fixed: Copilot writes the end of the transcript about 0.1 s after it starts the end-of-turn hook, so the hook now waits for it.
- Program types (`config/program-types.json`, `program_types.py`): five kinds, more than one allowed. The questions and risks are written from general practice and have not been tried on a real program.
- Search index (`lib/search_index.py`): SQLite, rebuilt from the files, gives the same answers in the same order as reading every file (tested on random edits). With 20 simulated programs (about 30,000 entries) all-program search takes 0.25 s, before about 3 s; the first build takes 3 s and the file is 29 MB.
- Question set (`search_eval.py`, 32 questions, written before any was tried). Word search has the right record in the top five for 20 of 32, and for 3 of 14 asked in other words. A throwaway trial of meaning search on the same questions, with `bge-base-en-v1.5` running locally in Ollama and no Qdrant, had 25 of 32 and 11 of 14, but found only 1 of 5 ids; both merged by rank had 27 of 32, 9 of 14 and 5 of 5. Small and synthetic: 104 entries, and the questions were written by the agent that built the search. 
- Meaning search (`lib/embeddings.py`, `config/search.json`): embeddings from Ollama on this machine, kept in the same SQLite file and synced with it. No Qdrant: comparing every entry is fast enough. Shown as a second list, not merged into the word matches, so "no match" stays true. Questions with the right record in the top five, by word, by meaning, in either list: all 52: 34, 44, 49; the 20 held back: 14, 19, 19. "Either" shows up to ten results, so it is not a like-for-like score.
- Speed with 30,021 simulated entries in 20 programs: about 2 s for all programs, 0.6 s for one, 0.6 s by words only (3 s, 0.8 s and 0.8 s on Python 3.9). The file is 146 MB. The model embedded about 150 entries a second (2,447 in 16 s, measured); the rest of that test used made-up vectors, so it measures speed and not accuracy.

- Windows, prepared but not yet run there. Hooks start through `hooks/run.sh`, called as a git alias, because git brings its own `sh`: one command works from `sh`, Git Bash and PowerShell. With no working Python the outward guard refuses. The guard reads PowerShell commands (`tests/test_windows.py`) and watches Claude Code's PowerShell tool. Scripts write the same line endings everywhere, and JSON arguments may come from `@<file>`. Tested with PowerShell 7 on a Mac and in Copilot's own runtime on a Mac. `.github/workflows/tests.yml` runs all checks on Windows and Linux once pushed.

## Pending (step 9 and §7c)

- **Live hook check.** Restart Claude Code in this folder and trust the project hooks. The briefing should appear at the start.
- **Two-agent parity.** Claude Code's half is done. In VS Code, on this branch, run `/session-boot` then `/status-trueup` for
  `fixture` in Copilot agent mode. Compare `programs/fixture/cache/2026-06-19/status-pack.json` with the one here, apart from
  `memory_entries`, the count in the grounding line, and record ids.
- **Copilot hooks in the VS Code window.** Open this folder, trust it, pick "Copilot" as the session target and start a chat. Ask
  "what does the briefing say?" before typing any command. Not tried: a real model's reply to the save request, and Windows.
  Known limit, seen in the real runtime: when Copilot summarises a long chat, the briefing is lost and no hook puts it back.
  The Copilot instructions tell the agent to run `/session-boot` then.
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
