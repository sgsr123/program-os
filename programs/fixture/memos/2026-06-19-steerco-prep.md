📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (473/474 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 0 entries | Not covered: 1 quarantined, unconnected sources (6), dependency waits

# Decision memo: the checkout launch date, 2026-06-19

Audience: steerco

## The decision

Do we keep the committed 2026-07-17 by launching with less, or keep the full scope and move the date?
Eli Novak decides, by 2026-06-26.

## Recommendation

Keep the full scope and move the commitment to 2026-08-03. That is the date we make 85 times in 100. Cutting
scope to hold 17 July means dropping about a third of alpha's and bravo's open work, and part of what is
left sits in one chain of four items that itself ends after 17 July at P85.

## Options

| Option | What it costs | What it gains | Odds |
|---|---|---|---|
| Change nothing: full scope, 2026-07-17 | A likely miss, announced late | No decision needed today | 21% |
| Cut scope, hold 2026-07-17 | Alpha drops 5 of 12 open items, bravo 3 of 10 | The public date stands | 85% for each team alone; lower for both together |
| **Full scope, commit to 2026-08-03** | 17 days of delay | Everything ships; one date change | 85% |
| Full scope, commit to 2026-08-10 | 24 days of delay | The safest date | 95% |

Moving people to bravo or alpha is not costed here. Two people already moved out of charlie, and its rate fell
from 2.87 to 1.53 items per working day.

## Forecast

P50 2026-07-24, P85 2026-08-03, P95 2026-08-10, against the committed 2026-07-17. Forecast F-001; the scope
option uses F-002 and F-003. The forecast is unstable because of charlie, which does not set the date.

All of these odds assume that no new work is added. Alpha and bravo are now receiving work faster than they
finish it, so either date also needs a freeze on new scope.

## What would change this

- The items to cut turn out to be independent of the BRAVO-76 chain, and the business can launch without them.
- BRAVO-76 does not start on 2026-06-22. Then 2026-08-03 is also at risk.

## Not covered

- CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json
- The forecast uses throughput only; it does not model waiting on dependencies
- Sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
- What a delay costs the business; nobody has given a figure
- Which items could be cut; the product owner has not been asked
