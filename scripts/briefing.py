#!/usr/bin/env python3
"""The session briefing: what needs attention, in under 40 lines. Both agents run this.

  python3 scripts/briefing.py
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import forecast_score  # noqa: E402
import freshness_check  # noqa: E402
import learn  # noqa: E402
import outbox  # noqa: E402
import raid_check  # noqa: E402

SHOW = 3          # examples per heading
MAX_LINES = 38


def some(items, text):
    out = ["  - " + text(i)[:150] for i in items[:SHOW]]
    if len(items) > SHOW:
        out.append("  - and %d more" % (len(items) - SHOW))
    return out


def program_lines(slug, cal):
    prog, now = common.program_dir(slug), common.program_now(slug)
    today = now.date().isoformat()
    lines = ["%s (as of %s)" % (slug, common.display_time(now))]

    def section(items, title, text):
        if items:
            lines.append("- %d %s" % (len(items), title))
            lines.extend(some(items, text))
    acts = [a for a in common.active(common.read_jsonl(prog / "actions.jsonl"))
            if a.get("status", "open") == "open" and a.get("due") and a["due"] < today]
    section(acts, "overdue actions", lambda a: "%s %s, due %s: %s" % (a["id"], a["owner"] or "NO OWNER", a["due"], a["text"]))
    raid = raid_check.check(common.read_jsonl(prog / "raid.jsonl"), now)
    late = {r["id"]: r for r in raid["past_trigger"] + raid["past_due"]}
    section(list(late.values()), "RAID items past their trigger or due date",
            lambda r: "%s %s: %s" % (r["id"], r["owner"] or "NO OWNER", r["title"]))
    due = [f for f in common.last_per_id(common.read_jsonl(prog / "forecasts.jsonl")) if forecast_score.is_due(f, cal.last_complete(now))]
    section(due, "forecasts ready to score", lambda f: "%s, P95 was %s" % (f["id"], f["p95"]))
    if (prog / "charter.json").exists():
        fr = freshness_check.freshness(slug)
        if fr["stale"]:
            lines.append("- STALE charter: last reviewed %s; confirm or refresh before reporting" % (fr["last_reviewed"] or "never"))
    else:
        lines.append("- no charter yet; run /program-onboard")
    if len(lines) == 1:
        lines.append("- nothing overdue")
    return lines


def build():
    cal = common.Calendar.load()
    state = common.load_json(common.ROOT / "operations/session-state.json", {"summary": "No skill has run yet."})
    head = ["Program OS briefing", "Last session: %s" % str(state.get("summary", ""))[:300]]
    head += ["  - open: " + str(w)[:150] for w in state.get("open_work", [])[:SHOW]]
    waiting = [e for e in outbox.entries() if e["status"] == "proposed"]
    if waiting:
        head.append("- %d outbox items wait for approval" % len(waiting))
        head += some(waiting, lambda e: "%s %s: %s" % (e["id"], e["target"], e["summary"]))
    ideas = learn.suggestions()
    if ideas:
        head.append("- %d suggestions from how you work: accept, reject or snooze each" % len(ideas))
        head += ["  - %s %s" % (n["id"], n["text"]) for n in ideas[:SHOW]]
    slugs = common.programs()
    if not slugs:
        return head + ["No programs yet. Run /program-onboard."]
    body = []
    for s in slugs:
        try:
            body += program_lines(s, cal)
        except common.CheckError as e:
            body.append("%s: could not be read: %s" % (s, e))
    lines = head + body
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES - 1] + ["(%d more lines; ask for one program by name)" % (len(lines) - MAX_LINES + 1)]
    return lines


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    print("\n".join(build()))


if __name__ == "__main__":
    common.run_main(main)
