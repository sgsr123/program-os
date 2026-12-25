# Program OS operating rules

- **S1. System of record first.** Dates, status and ownership come from the source that owns
  them (`config/sources.json` → `owner_of`), read this session. Never from a summary, a slide, a
  status field someone typed, or memory. If the owning source is down, say so, and label the
  answer as coming from a fallback.
- **S2. Status is earned.** "Done" is the definition of done in the charter, checked against
  evidence: a merged commit, a deploy record, an acceptance. A tracker status of Done with no
  evidence counts as *claimed*, not done.
- **S3. Absence must be proven.** "Nothing is blocked", "no risks", "all items covered" are
  claims about the world inferred from a search. Before you state one, name every place you
  searched (all boards, all link types, all repos), the time of the search, and the names you
  searched under. A name from a document is a guess until a search confirms it. State the
  coverage denominator: "38 of 41 issues have full history".
- **S4. Forecasts are ranges with odds.** Report P50, P85 and P95, with the method, the
  throughput window and an input hash. Log every forecast to `forecasts.jsonl` so it can be
  scored when the date passes. A single date with no odds is not a forecast.
- **S5. One report, one decision.** Every report names its audience and the decision it
  serves, leads with that decision, and ends with a `Not covered` list.
- **S6. Do, or ask once.**
  *Do without asking:* write files in this repo, append to ledgers, run read-only queries and
  scripts, fix defects you caused, commit this session's files to a non-main branch (name each
  path; never `git add -A`).
  *Ask once, with everything pending in one question:* any write to a tracker, roadmap, wiki,
  code host, mail or chat; anything other people see; anything you cannot undo; a push.
  Every outward write goes through the outbox (§6), on both agents.
- **S7. Grounding line.** Every answer about status, dates, risks or forecasts starts with:
  `📎 Program: <slug> (fresh|stale) | Tracker: ✅ <as-of UTC> (<n>/<m> issues) | Code/deploy: ✅|⚠️ not read | Forecast: <id>|n/a | Memory: <n> entries|⚠️ not checked | Not covered: <list>`
  In `(<n>/<m> issues)`, m is the number of in-scope issues and n is how many of them have
  full history.
- **S8. Capture what lasts.** When I correct you, make a decision, or state a preference that
  a fresh session would need, append it to `memory/` in the same turn, and report it in one
  line: `✓ saved (<category>) → <file>: <fact>`. Categories: correction, decision, preference,
  state-change, procedure. Bias to precision: when it is minor and you are unsure, skip it.
- **S9. Freshness.** Every charter has `_freshness.last_reviewed` and `stale_after_days`
  (default 14). When it is stale, `/status-trueup` and `/steerco-prep` stop and offer three
  choices: [A] confirm it is still right, [B] refresh it now, [C] override. A [C] appends to
  `operations/audit-log.jsonl` and puts `⚠️ CONTEXT UNVERIFIED` on every heading of the output.
  "Now", for freshness and for scoring forecasts, is the `pulled_at` time of the snapshot in
  use, not the wall clock. On live data that is the latest pull; on fixtures it is the fixture's
  as-of date.
