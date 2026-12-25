📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (473/474 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 0 entries | Not covered: 1 quarantined, unconnected sources (6), dependency waits

# Program sync debrief, 2026-06-18

Audience: team

## Answer still needed

Who runs the rollback drill? A-005 is due 2026-06-25, and nobody took it.

## Decisions

| Id | Decision | Approver |
|---|---|---|
| D-001 | "Bravo takes the interface story before any new work." | Not stated in the meeting |
| D-002 | "Report the date as a range with odds, not a single day." | Not stated in the meeting |

## Actions

| Id | Owner | Action | Due |
|---|---|---|---|
| A-001 | Ben Okafor | Start the interface story and post the draft contract | 2026-06-22 |
| A-002 | Asha Rao | List what alpha can build against a stub | 2026-06-23 |
| A-003 | Chen Li | Re-plan the reporting work at the current rate | 2026-06-24 |
| A-004 | Dana Brooks | Send the steering committee the pre-read | 2026-06-26 |
| A-005 | **nobody** | Decide who runs the rollback drill | 2026-06-25 |
| A-006 | Ben Okafor | Rehearse the schema migration and record the time | 2026-06-30 |

## Risks

- R-009: "Charlie cannot absorb the reporting work at its current rate." Owner: Chen Li.
- R-010: "The maintenance window is not confirmed." Owner: Ben Okafor.

The meeting gave no trigger, date or score for either. The debrief proposed them; the owners should check.

## Found by reading, not logged

- Ben: "Nobody has confirmed the maintenance window with the data center yet. I should chase that." This is
  not a commitment yet. Ask Ben whether to log it, and for what date.
- Chen: "Our throughput fell after two people moved. I do not expect it to come back this quarter." This explains
  the unstable forecast. It is a reason to plan at the current rate.

## Not covered

- CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json
- The forecast uses throughput only; it does not model waiting on dependencies
- Sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
- Anything said outside the transcript, `fixtures/transcript.md`
