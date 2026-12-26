# Program OS

Program OS helps a technical program manager answer four questions with evidence: what is really done, when will
the rest finish, what could go wrong, and what needs deciding. It is plain files in git. Python scripts work out
the numbers. An AI agent (Claude Code, or GitHub Copilot agent mode in VS Code) reads the numbers and writes the
prose. Without either agent, every file is still readable and every script still runs.

New here? Open [docs/program-os-explained.html](docs/program-os-explained.html) in a browser for an animated
walkthrough. Its examples come from the `fixture` program as of 2026-06-19.

## Set up

You need Python 3.9 or later and git. Nothing to install.

**On Windows** you also need [Git for Windows](https://git-scm.com/downloads/win) and Python from python.org. Use `py -3` where
this page says `python3`. The hooks find Python themselves, and if there is none, the approval guard refuses commands instead
of letting them through. This is tested with PowerShell on a Mac, but **has not been run on Windows yet**.
`.github/workflows/tests.yml` runs every check on Windows and Linux after each push.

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

Open the repository folder itself, not a folder above or inside it, and trust it when asked. Otherwise the hooks do not run.

## What runs by itself

| When | What happens | Claude Code | Copilot |
|---|---|---|---|
| A chat starts | The briefing goes into the chat | yes | yes |
| Before a tool runs | An outward call with no approval, or an edit to an old ledger line, is refused | yes | yes |
| A turn ends | A status with no grounding line is sent back | yes | yes |
| A turn ends | If program files changed, or after five messages, the agent is asked to save | no | yes |
| A commit | The commit checks | yes | yes |

The Copilot hooks need the harness named "Copilot" in VS Code's session target list, and macOS or Linux. If no briefing
appears, they are not running: type `/session-boot`. Type it too after Copilot summarises a long chat, because the
summary drops the briefing. The hooks stop mistakes, not someone hiding a command inside a script.

## Connect your tools

There are two ways in, and you can mix them. Either way, Program OS only reads, unless you approve a write in the outbox.

**With MCP.** Add the server to your agent, sign in, then run `/program-onboard`. It lists the tools it finds, makes one
read-only call and maps the fields. For Jira and Confluence Cloud in Claude Code, run this, then `/mcp` to sign in:

```bash
claude mcp add --transport http --scope project atlassian https://mcp.atlassian.com/v1/mcp/authv2
```

For Copilot, put the same server in `.vscode/mcp.json`, and never put a key in that file:

```json
{"servers": {"atlassian": {"type": "http", "url": "https://mcp.atlassian.com/v1/mcp/authv2"}}}
```

**With an API key.** Copy the template, fill in your keys in an editor, then test them:

```bash
cp .env.example .env
```

```bash
python3 scripts/check_connections.py
```

| Tool | With MCP | With a key in `.env` |
|---|---|---|
| Jira Cloud and Data Center | Yes (the Atlassian server is Cloud only) | `sources/jira_rest.py`, with full history |
| Confluence Cloud and Data Center | Yes (Cloud only) | `sources/confluence_rest.py` saves pages as text for `/meeting-debrief` |
| Helix ALM (Perforce ALM) | No official server found | `sources/helix_alm.py`, with full history from workflow events |
| GitHub merges | No: use the `gh` command | `sources/ships_git.py --gh owner/name`, with `GH_TOKEN` or your `gh` sign-in |
| Any other git host | No | `sources/ships_git.py --repo` reads a local clone. It misses squash merges |
| Other trackers | Yes, if the tool has an MCP server | `sources/rest_pull.py`, for JSON APIs that answer GET requests. Not GraphQL, so not Linear |

A forecast needs each issue's status history. `jira_rest.py` and `helix_alm.py` always read it. Other tools give it only if their answer
includes it; without it you get status but no forecast.

Git ignores `.env`, and the commit check refuses it and any value inside it. A key is sent only to the host you set.

## The eleven skills

`/program-onboard`, `/status-trueup`, `/forecast`, `/raid-review`, `/dependency-map`, `/meeting-debrief`,
`/steerco-prep`, `/premortem`, `/retro-to-memory`, `/session-boot`, `/system-map`. Each is one file, `skills/<name>/SKILL.md`. You
can also just ask: "are we on track?" routes to `/status-trueup`.

## Kinds of program

`/program-onboard` asks what kind of program it is: `new-product`, `migration`, `platform`, `compliance` or `maintenance`.
One program can be more than one. Each kind brings its own starting questions, usual risks and suggested definition of done.

Usual risks are prompts to think about. None enters the risk log until you accept it, and each one stays on the list until
it is in the log or you give a reason to rule it out. They come from general delivery practice, not from measured data, so
edit `config/program-types.json` to fit your organisation.

## Understand the code behind a program

Give `/system-map` your local git clones and your architecture diagram. It finds the components, who owns and changes
them, and what depends on what. Then it lists where the diagram, the code and the tracker disagree, and proposes risks.

- **Code:** package files and imports for Python, JavaScript, TypeScript, Go, Java, Kotlin, C#, C and C++, plus Cargo
  path dependencies. Each dependency comes with the file and line it was seen on.
- **Diagrams:** Mermaid flowcharts and C4, PlantUML, and draw.io. The agent can copy an image into Mermaid for you to
  confirm, and the result says that an AI read it.
- **Not covered:** calls over a network, shared databases, test results, and code that is not in a git clone.

It changes nothing in your repositories, and the map stays in the program's folder, which git ignores.

## Picking up where you left off

Each program keeps its own place, so you can switch between programs, chats and agents without losing it. After every
skill, a script saves the session and rebuilds the program's pages in `programs/<slug>/knowledge/`: the goal, where you
left off, one page per risk and decision, people, the system map, lessons and a log. Start with its `index.md`.

- **To resume:** `/session-boot`, or `python3 scripts/briefing.py --program my-program`.
- **To find something:** `python3 scripts/knowledge.py search "sandbox quota"` looks in every program's records, reports,
  notes and lessons. If nothing matches, it lists where it looked. Filter with `--kind`, `--owner`, `--due-by` and
  `--open`, for example `search --owner Asha --open --due-by 2026-07-01`. `--history` adds older versions of a record.
- **To stop half way:** ask the agent to save where you are. In Copilot a hook also asks it to. In both agents, a short
  chat that changed no program file and ran no skill is not saved unless you ask.
- **Your own pages** go in `knowledge/notes/`. If you edit a generated page, your version is moved there, not lost.

The pages follow the [Open Knowledge Format](https://github.com/open-knowledge-format/open-knowledge-format) 0.3, so other
tools can read them. They are a copy: the ledgers stay the record, and private lessons are left out.

### The search index

Search keeps a SQLite copy of the files in `.index/`, which git ignores. SQLite comes with Python, so there is nothing to
install. The files stay the record: every search first re-reads whatever changed, including your own edits and a
`git pull`. If the code that reads the files changes, the index rebuilds itself. If the index is damaged it is made
again, and if it is locked the files are read instead. You can delete `.index/` at any time.

### Searching by meaning

"Supplier paperwork" can find "Vendor certificate renewal slips" when [Ollama](https://ollama.com) is running on your
machine. This is optional. Start Ollama, get the model once, and fill the index:

```bash
ollama pull hf.co/CompendiumLabs/bge-base-en-v1.5-gguf
python3 scripts/knowledge.py index
```

- The embeddings sit in the same SQLite file. Each search embeds new or changed text first, for about three seconds at
  most, and says how much is left.
- Matches on your words come first. The entries closest in meaning follow under their own heading, because something is
  always closest, even when nothing is related. "No match" still means that no record holds your words.
- Your text goes only to Ollama on this machine. An address elsewhere, or a model that Ollama runs in its cloud, is refused.
- Without Ollama, search works by words and says so. `--words-only` leaves meaning out, and `config/search.json` names the
  model or switches it off.

`search_eval.py` asks 52 questions about the sample program. The right record is in the top five by word for 34, by meaning
for 44, and in one of the two lists for 49. On the 20 kept back while the design was chosen, that is 14, 19 and 19. The
sample is small and the questions were written by the agent that built the search, so measure your own: write
`programs/<slug>/search-questions.json` in the same form as `fixtures/search-questions.json`.

## How it learns from you

- **It remembers.** Say "directors don't want issue keys" and it saves that. Every skill reads what applies before it writes.
- **It notices.** It compares each report as written with the version you kept, and looks at the risks you turn down, the
  checks that keep failing and the skills you run together. Three cases in the last five make a pattern.
- **It suggests.** The briefing shows up to three suggestions with their evidence. Accept, reject or snooze each one.
  A rejected one does not come back.

Accepting saves a preference, which `python3 scripts/learn.py forget L-001` undoes. It never changes a rule, a check, a
skill or a number, and it never suggests dropping the decision or the "Not covered" list. What it learns stays in
`memory/private/`, which git ignores, so back that folder up yourself. Save with `--shared` to commit a lesson instead.

## The scripts

Every script takes `--help`, prints JSON or plain text, and exits non-zero when a check fails.

### Get data in

| Script | What it does | Example |
|---|---|---|
| `sources/csv_import.py` | Imports any tracker's CSV export. A plain export has no history, so it gives status but no forecast | `python3 scripts/sources/csv_import.py --program my-program --csv export.csv --map "key=Issue key,status=Status,title=Summary,team=Team,created=Created"` |
| `sources/jira_rest.py` | Pulls issues with full history from Jira. Reads `JIRA_BASE_URL`, `JIRA_EMAIL` and `JIRA_TOKEN` from the environment or `.env` | `python3 scripts/sources/jira_rest.py --program my-program --jql "project = ABC"` |
| `sources/connector_normalize.py` | Turns raw responses that an agent saved from a connector into the common format | `python3 scripts/sources/connector_normalize.py --program fixture --source fixture-tracker --quarantine-unmapped` |
| `sources/helix_alm.py` | Pulls issues with full history from Helix ALM (Perforce ALM), by saved filter | `python3 scripts/sources/helix_alm.py --program my-program --filter "Release 5" --team-field Component` |
| `sources/confluence_rest.py` | Saves Confluence pages as text, by page id or search | `python3 scripts/sources/confluence_rest.py --program my-program --page 123456` |
| `sources/rest_pull.py` | Pulls issues from any JSON REST API with a key, as set in `config/sources.json` | `python3 scripts/sources/rest_pull.py --program my-program --source gitlab` |
| `check_connections.py` | Tries each key in `.env` with one read-only call | `python3 scripts/check_connections.py` |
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
| `system_map.py` | Components, owners and dependencies in the code, compared with the diagram and the tracker | `python3 scripts/system_map.py --program my-program --repo ../service --diagram ../service/docs/arch.mmd` |
| `raid_check.py` | Risks with no owner, trigger or date, or past due | `python3 scripts/raid_check.py --program fixture` |
| `meeting_extract.py` | Marked decisions, actions and risks in a transcript | `python3 scripts/meeting_extract.py fixtures/transcript.md --program fixture` |

### Keep it honest

| Script | What it does | Example |
|---|---|---|
| `knowledge.py` | Builds each program's pages, searches everything, and saves where you stopped | `python3 scripts/knowledge.py search "quota" --program fixture` |
| `search_eval.py` | How often search finds the right record, on questions with known answers | `python3 scripts/search_eval.py` |
| `learn.py` | Remembers what you say, notices what you repeat, suggests what to change | `python3 scripts/learn.py suggest` |
| `briefing.py` | What needs attention now, in under 40 lines | `python3 scripts/briefing.py` |
| `program_types.py` | Questions, usual risks and definition of done for each kind of program, and what is still open | `python3 scripts/program_types.py check --program my-program` |
| `freshness_check.py` | Charters that nobody has reviewed lately | `python3 scripts/freshness_check.py` |
| `outbox.py` | The approval queue for anything other people would see | `python3 scripts/outbox.py list` |
| `lib/common.py` | Appends a record to a ledger, or shows one | `python3 scripts/lib/common.py show programs/fixture/raid.jsonl` |
| `jsonl_check.py` | Every ledger parses and matches its schema | `python3 scripts/jsonl_check.py` |
| `check_jsonl_append.py` | No staged ledger changes an old line | `python3 scripts/check_jsonl_append.py` |
| `check_output.py` | A report has its grounding line, audience and gaps | `python3 scripts/check_output.py programs/fixture/status/2026-06-19-director.md` |
| `check_secrets.py` | No tokens, home-directory paths or real program details in staged files | `python3 scripts/check_secrets.py --all` |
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
- **Real programs stay on your machine.** Git ignores every folder in `programs/` except the sample. The commit check
  refuses their files, and any new line that holds a real program's name, issue keys or people. It cannot catch text
  that names none of these. Nothing backs these files up for you, so back up `programs/` and `memory/private/` yourself.
  Shared files such as `operations/session-state.json` will show as changed; leave them uncommitted.

## What the numbers do not know

The forecast resamples each team's recent throughput. It does not model waiting on dependencies, holidays you have not
listed, or a change that has not happened yet. When a team's recent rate differs from its earlier rate by more than half
again, the forecast says `unstable`. Read that word before you read the date.

## License

MIT. See [LICENSE](LICENSE).
