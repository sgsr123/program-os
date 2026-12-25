📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (473/474 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 0 entries | Not covered: 1 quarantined, unconnected sources (6), dependency waits

# Fixture program charter, 2026-06-19

Audience: director

## Decision needed

Eli Novak confirms that this charter is right, above all the definition of done and the committed
date. Every later status and forecast is judged against them.

## Goal and outcomes

Replace the synthetic checkout service without interrupting orders.

- Checkout error rate at or below 0.5% for 14 days after launch
- 95th percentile checkout time under 800 ms
- The old service is switched off

An item is done when it is merged and deployed to production.

## Scope

474 issues are in scope, and 473 of them have full history. They come from six epics and the label
`fixture-program`. The epics alone and the label alone each find the same 473 issues; no issue is
linked to an epic without also being in it. Teams: alpha, bravo, charlie.

## Sources

| Source | Owns | State |
|---|---|---|
| fixture-tracker | Status history, issue links | Reachable, sample in `fixtures/raw/tracker.json` |
| fixture-git | Merges, deploys | Reachable, sample in `fixtures/raw/git-merges.log` |

## Baseline

Taken 2026-01-05: committed finish 2026-07-17, 440 items.

## Not covered

- CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json
- The forecast uses throughput only; it does not model waiting on dependencies
- Sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
- The outcomes have no data source yet, so nobody can report progress against them
