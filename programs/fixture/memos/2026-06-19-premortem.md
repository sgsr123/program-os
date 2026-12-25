📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (473/474 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 0 entries | Not covered: 1 quarantined, unconnected sources (6), dependency waits

# Fixture premortem, 2026-06-19

Audience: team

It is three months later and the checkout launch failed. Why?

## The one action to take

Dana Brooks: name who runs the rollback drill, and when (A-005). It is the cheapest cause to remove, and it has
the worst outcome.

## Causes logged

| Id | Why we failed | Trigger to watch | Look on | Owner |
|---|---|---|---|---|
| R-011 | New scope kept arriving faster than alpha and bravo finished it | Items created outnumber items finished | 2026-07-03 | Dana Brooks |
| R-012 | The old service could not be switched off, because a caller was missed | It still receives requests after the last known caller moved | 2026-07-10 | Chen Li |
| R-013 | The launch failed and could not be rolled back in time | The drill has no date or runner | 2026-06-26 | Dana Brooks |

The owners are proposals. They have not been asked.

## Already in the log

- The partner contract was never signed: R-007, no owner.
- Security sign-off had no reviewer: R-003, no owner, past its trigger date.
- The migration overran its window: R-002 and R-010.
- Charlie could not take on more work: R-009.

## Not covered

- CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json
- The forecast uses throughput only; it does not model waiting on dependencies
- Sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
- What the teams themselves fear: nobody was asked, because this is a synthetic program
- Past failures: the failure log was empty when this ran
