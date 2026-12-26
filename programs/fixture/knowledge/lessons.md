---
type: "Reference"
title: "Lessons and failures"
description: "1 lessons, 1 failures"
sources: [{"id": "learnings", "resource": "programs/fixture/memory/learnings.jsonl"}, {"id": "failures", "resource": "programs/fixture/memory/failures.jsonl"}]
generated: {"by": "program-os/1.0", "at": "2026-12-26T02:37:48Z"}
x-content: "6f2f6ae9bd08b6dd"
---

# Lessons

- Team charlie finishes about 1.5 items per working day since week 16, down from about 3. Plan at the lower rate.

# Failures

- 2026-06-19: Four items were marked Done with no merge or no production deploy: ALPHA-26, ALPHA-36, BRAVO-48, CHARLIE-281 **Prevention:** Run evidence_check.py before every status, and report claimed items by key
