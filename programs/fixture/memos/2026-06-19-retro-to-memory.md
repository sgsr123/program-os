📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (473/474 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 1 entries | Not covered: 1 quarantined, unconnected sources (6), dependency waits

# Fixture retro: epics ALPHA-E1 and BRAVO-E1, 2026-06-19

Audience: team

## The one change to make

Do not report an item as done until `evidence_check.py` finds its merge and its production deploy. Four Done
items in this program have neither or only one.

## How good the forecasts were

| Forecast | Made as of | P50 | P85 | Actual | Inside P50 | Inside P85 |
|---|---|---|---|---|---|---|
| F-004, ALPHA-E1 | 2026-03-06 | 2026-03-25 | 2026-04-02 | 2026-03-26 | no | yes |
| F-005, BRAVO-E1 | 2026-03-06 | 2026-03-18 | 2026-03-24 | 2026-03-18 | yes | yes |

The mean Brier score is 0.05 (n = 2; 0 is perfect). Two forecasts are too few to judge calibration. Both were
replayed for this retro from the data known on 2026-03-06; nobody relied on them at the time.

## What surprised us

- Charlie's rate halved in week 16. The stability check shows it, but the team said so only in the 2026-06-18
  sync.
- Two risks became issues, a median of 24 days after they were logged (n = 2).

## Prevention logged

Run the evidence check before every status, and name claimed items by key.

## Heuristic candidate

"When a team loses people, forecast from its rate since the change, and call the forecast unstable until 90
working days have passed." One confirmation so far; it needs three and your approval.

## Not covered

- CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json
- The forecast uses throughput only; it does not model waiting on dependencies
- Sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
- What the people who did the work think: this is a synthetic program
