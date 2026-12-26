---
type: "Program"
title: "fixture"
description: "Replace the synthetic checkout service without interrupting orders"
stale_after: "2026-06-29"
sources: [{"id": "charter", "resource": "programs/fixture/charter.json", "last_modified": "2026-06-15"}]
generated: {"by": "program-os/1.0", "at": "2026-12-26T02:37:48Z"}
x-content: "475b6d049343c752"
---

Replace the synthetic checkout service without interrupting orders

# Outcomes

- Checkout error rate at or below 0.5% for 14 days after launch
- 95th percentile checkout time under 800 ms
- The old service is switched off

# Scope and commitment

- **Teams:** alpha, bravo, charlie
- **Audiences:** director, steerco
- **Done means:** merge, deploy:prod
- **Tracker query:** epic in (ALPHA-E1, ALPHA-E2, BRAVO-E1, BRAVO-E2, CHARLIE-E1, CHARLIE-E2) or label = fixture-program
- **Committed finish:** 2026-07-17
- **Baseline:** 440 items on 2026-01-05
