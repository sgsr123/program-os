# Program OS

Program OS helps a technical program manager answer four questions with evidence: what is really done, when will
the rest finish, what could go wrong, and what needs deciding. It is plain files in git. Python scripts work out
the numbers. An AI agent (Claude Code, or GitHub Copilot agent mode in VS Code) reads the numbers and writes the
prose. Without either agent, every file is still readable and every script still runs.

New here? Open [docs/program-os-explained.html](docs/program-os-explained.html) in a browser for an animated
walkthrough. Its examples come from the `fixture` program as of 2026-06-19.

## Set up

You need Python 3.9 or later and git. Nothing to install. On Windows, use `py -3` where this page says `python3`.

```bash
python3 scripts/install_git_hooks.py
```

```bash
python3 scripts/make_fixtures.py --seed 42 --install
```

```bash
python3 scripts/verify_build.py
```

The first command turns on the commit checks for this clone. The second sets up a synthetic program, `fixture`, whose
answers are known. The third proves that everything works.

Then open the folder in your agent and run `/session-boot`. To add a real program, run `/program-onboard`.

## The ten skills

`/program-onboard`, `/status-trueup`, `/forecast`, `/raid-review`, `/dependency-map`, `/meeting-debrief`,
`/steerco-prep`, `/premortem`, `/retro-to-memory`, `/session-boot`. Each is one file, `skills/<name>/SKILL.md`. You
can also just ask: "are we on track?" routes to `/status-trueup`.

## The scripts

Every script takes `--help`, prints JSON or plain text, and exits non-zero when a check fails.

### Get data in

| Script | What it does | Example |
|---|---|---|
| `sources/csv_import.py` | Imports any tracker's CSV export. A plain export has no history, so it gives status but no forecast | `python3 scripts/sources/csv_import.py --program my-program --csv export.csv --map "key=Issue key,status=Status,title=Summary,team=Team,created=Created"` |
| `sources/jira_rest.py` | Pulls issues with full history from Jira. Reads `JIRA_BASE_URL`, `JIRA_EMAIL` and `JIRA_TOKEN` from the environment or `.env` | `python3 scripts/sources/jira_rest.py --program my-program --jql "project = ABC"` |
| `sources/connector_normalize.py` | Turns raw responses that an agent saved from a connector into the common format | `python3 scripts/sources/connector_normalize.py --program fixture --source fixture-tracker --quarantine-unmapped` |
| `sources/ships_git.py` | Records merges and deploys, and links them to issues | `python3 scripts/sources/ships_git.py --program my-program --repo ../service --deploy-tags "v*"` |

### Work out the numbers

| Script | What it does | Example |
|---|---|---|
| `status_pack.py` | Runs everything below for one program, into one file | `python3 scripts/status_pack.py --program fixture` |
| `flow_metrics.py` | Throughput, cycle time, aging work, arrivals, cumulative flow | `python3 scripts/flow_metrics.py --program fixture` |
| `forecast.py` | When the open scope finishes, or how much finishes by a date, with odds | `python3 scripts/forecast.py --program fixture --team alpha` |
| `backtest.py` | Replays the forecast on closed epics and counts the hits | `python3 scripts/backtest.py --history fixtures/history` |
| `forecast_score.py` | Scores past forecasts against what happened | `python3 scripts/forecast_score.py --program fixture` |
| `evidence_check.py` | Compares Done in the tracker with merges and deploys | `python3 scripts/evidence_check.py --program fixture` |
| `deps_graph.py` | Cycles, critical path, late blockers between teams | `python3 scripts/deps_graph.py --program fixture` |
| `raid_check.py` | Risks with no owner, trigger or date, or past due | `python3 scripts/raid_check.py --program fixture` |
| `meeting_extract.py` | Marked decisions, actions and risks in a transcript | `python3 scripts/meeting_extract.py fixtures/transcript.md --program fixture` |

### Keep it honest

| Script | What it does | Example |
|---|---|---|
| `briefing.py` | What needs attention now, in under 40 lines | `python3 scripts/briefing.py` |
| `freshness_check.py` | Charters that nobody has reviewed lately | `python3 scripts/freshness_check.py` |
| `outbox.py` | The approval queue for anything other people would see | `python3 scripts/outbox.py list` |
| `lib/common.py` | Appends a record to a ledger, or shows one | `python3 scripts/lib/common.py show programs/fixture/raid.jsonl` |
| `jsonl_check.py` | Every ledger parses and matches its schema | `python3 scripts/jsonl_check.py` |
| `check_jsonl_append.py` | No staged ledger changes an old line | `python3 scripts/check_jsonl_append.py` |
| `check_output.py` | A report has its grounding line, audience and gaps | `python3 scripts/check_output.py programs/fixture/status/2026-06-19-director.md` |
| `check_secrets.py` | No tokens or home-directory paths in staged files | `python3 scripts/check_secrets.py --all` |
| `sync_surfaces.py` | Regenerates both agents' files from the shared source | `python3 scripts/sync_surfaces.py --check` |
| `install_git_hooks.py` | Turns on the commit checks | `python3 scripts/install_git_hooks.py` |
| `make_fixtures.py` | Regenerates the synthetic program | `python3 scripts/make_fixtures.py --seed 42` |
| `verify_build.py` | Runs every check on the build | `python3 scripts/verify_build.py` |

## Rules worth knowing

- **Ledgers only grow.** To change a record, append one with the same `id` and a `_supersedes` time. The last record
  per `id` wins. A commit that changes an old line is refused.
- **An unknown status name stops the import.** Add it to `config/status-map.json`.
- **Edit the source, not the copies.** Change `RULES.md` or `skills/`, then run `sync_surfaces.py`.
- **Holidays matter.** Add them to `config/calendar.json`, or the forecast counts them as working days.
- **Secrets go in `.env`**, which git ignores.

## What the numbers do not know

The forecast resamples each team's recent throughput. It does not model waiting on dependencies, holidays you have not
listed, or a change that has not happened yet. When a team's recent rate differs from its earlier rate by more than half
again, the forecast says `unstable`. Read that word before you read the date.

## License

MIT. See [LICENSE](LICENSE).
