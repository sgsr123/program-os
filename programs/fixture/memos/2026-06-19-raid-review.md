📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (473/474 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 0 entries | Not covered: 1 quarantined, unconnected sources (6), dependency waits

# Fixture RAID review, 2026-06-19

Audience: director

## Decision needed

Eli Novak names an owner for R-003 and R-007 this week. R-007 has the highest impact in the log, and
R-003 has already passed its trigger date. Nobody is working on either.

## Items that fail the check

| Item | What is missing | Dates |
|---|---|---|
| R-003 Second reviewer for security sign-off is not named | Owner | Trigger date 2026-06-12 has passed; due 2026-06-30 |
| R-007 Partner API contract is not yet signed | Owner | Trigger and due date 2026-07-02 |

The other 6 open items have an owner, a trigger and a due date. No item is past its due date, and none
has gone 14 days without a change.

## Risks the data shows that the log does not

These are proposals. None is logged until you accept it.

1. **Bravo's interface work arrives too late for alpha.** BRAVO-76 is needed by 2026-06-22, and its P85
   finish is 2026-06-30. Trigger: BRAVO-76 is not in progress on 2026-06-22. Proposed owner: Ben Okafor.
2. **Three items wait on each other in a circle**: ALPHA-73, BRAVO-77, CHARLIE-324. Trigger: all three are
   still open and linked on 2026-06-26. Proposed owner: Dana Brooks.
3. **Charlie does not recover its earlier rate.** It finishes 1.53 items per working day, down from 2.87.
   Trigger: the 30-day rate is still below 2.0 on 2026-07-03. Proposed owner: Chen Li.
4. **Old work hides a problem.** ALPHA-62, ALPHA-63, BRAVO-68 and CHARLIE-311 have been in progress for 25 to
   32 working days; their teams' P85 is 6 to 8. Trigger: any of them is still in progress on 2026-06-26.
   Proposed owners: the three team leads.
5. **Finished work may not be live.** Four items are Done with no merge or no production deploy: ALPHA-26,
   ALPHA-36, BRAVO-48, CHARLIE-281. Trigger: any still has no deploy record on 2026-06-24. Proposed owners:
   the three team leads.

## Lead time

Two items became issues. They were logged a median of 24 days before they did (n = 2, too few to call a trend).

## Not covered

- CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json
- The forecast uses throughput only; it does not model waiting on dependencies
- Sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
- Risks raised only in mail, chat or meetings that have not been debriefed
