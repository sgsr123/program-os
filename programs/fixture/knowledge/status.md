---
type: "Program Status"
title: "Last computed status"
description: "As of 2026-06-19, suggested RAG red"
sources: [{"id": "status-pack", "resource": "programs/fixture/cache/2026-06-19/status-pack.json", "last_modified": "2026-06-19T18:00:00Z"}]
generated: {"by": "program-os/1.0", "at": "2026-12-26T02:37:48Z"}
x-content: "d6f728f54c122e6a"
---

This is a record of the last run, not the status now. For the status, run `/status-trueup`.

- **As of:** 2026-06-19T18:00:00Z
- **Suggested RAG:** red (P50 2026-07-24 is after the committed 2026-07-17; 4 aging items (limit 3); 4 items are Done without evidence; 1 dependency cycles; 1 blockers whose P85 finish is after the need-by date; 1 RAID items past their trigger date; throughput is unstable)
- **Items left:** 35
- **Forecast F-001:** P50 2026-07-24, P85 2026-08-03, P95 2026-08-10, unstable
- **Committed:** 2026-07-17
- **Not covered:** CHARLIE-321 is left out of every number: status "Parked" is not in config/status-map.json; the forecast uses throughput only; it does not model waiting on dependencies; sources not connected: github, todoist, gmail, google-calendar, google-drive, claude-docs
