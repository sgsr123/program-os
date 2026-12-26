📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (473/474 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 1 entries | Not covered: 1 quarantined, unconnected sources (6), dependency waits

# Session boot, 2026-06-19

Audience: team

## Do first

Name an owner for R-003. It passed its trigger date on 2026-06-12. R-007 and A-005 have no owner either.

## Checks

The ledgers, the charter's freshness and the generated files all pass. The git hook is installed.

## Open work

- Five proposed risks from the RAID review wait for a yes or no
- The Copilot tool names in config/sources.json are still unprobed
- BUILD-STATE.md: step 9 is not finished (two-agent parity check, live backtest)

## Not covered

- CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json
- The forecast uses throughput only; it does not model waiting on dependencies
- Sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
