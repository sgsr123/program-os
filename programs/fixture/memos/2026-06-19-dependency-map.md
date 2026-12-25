📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (473/474 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 0 entries | Not covered: 1 quarantined, unconnected sources (6), dependency waits

# Fixture dependency map, 2026-06-19

Audience: team

## Decision needed

Ben Okafor: does BRAVO-76 start on Monday 2026-06-22, ahead of any other bravo work? The longest chain of open
work waits on it.

## One circle, which nobody can finish

ALPHA-73 blocks BRAVO-77, BRAVO-77 blocks CHARLIE-324, and CHARLIE-324 blocks ALPHA-73. None of the three has a
finish date until one link is removed. Suggested link to remove: CHARLIE-324 blocks ALPHA-73, because charlie
has the most capacity to deliver against a stub. Chen Li and Asha Rao decide.

## Critical path

| Order | Item | P85 finish |
|---|---|---|
| 1 | BRAVO-76 | 2026-06-30 |
| 2 | ALPHA-72 | 2026-07-09 |
| 3 | ALPHA-71 | 2026-07-20 |
| 4 | ALPHA-70 | 2026-07-29 |

At the median pace this chain takes 16 working days. At P85 it ends after the committed 2026-07-17.

## Asks between teams

| From | To | Need by | Blocker's P85 finish | Owner |
|---|---|---|---|---|
| BRAVO-76 (bravo) | ALPHA-72 (alpha) | 2026-06-22 | 2026-06-30, too late | Ben Okafor |
| ALPHA-73 (alpha) | BRAVO-77 (bravo) | **not set** | none, in the circle | **none** |
| BRAVO-77 (bravo) | CHARLIE-324 (charlie) | **not set** | none, in the circle | **none** |
| CHARLIE-324 (charlie) | ALPHA-73 (alpha) | **not set** | none, in the circle | **none** |

Read: "blocks" links in the fixture tracker, from both ends, and dependencies.jsonl. The two agree. There are 7
links between open items, and 4 of them cross teams.

## Not covered

- CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json
- The forecast uses throughput only; it does not model waiting on dependencies
- Sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
- Dependencies on people or vendors outside the tracker
