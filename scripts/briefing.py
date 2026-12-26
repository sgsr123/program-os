#!/usr/bin/env python3
"""The session briefing: what needs attention, in under 40 lines. Both agents run this.

  python3 scripts/briefing.py
  python3 scripts/briefing.py --program my-program        pick up one program where you left it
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
import program_types  # noqa: E402
import raid_check  # noqa: E402

SHOW = 3          # examples per heading
MAX_LINES = 38


def some(items, text):
    out = ["  - " + text(i)[:150] for i in items[:SHOW]]
    if len(items) > SHOW:
        out.append("  - and %d more" % (len(items) - SHOW))
    return out


def left_off(slug, show=SHOW):
    """Where the last session on this program stopped."""
    last, work = common.last_session(slug), common.open_work(slug)
    out = ["Last session (%s, %s): %s" % (slug, last["date"][:10], last["summary"][:300])] if last else ["%s: no session is recorded yet" % slug]
    out += ["  - open: %s %s" % (w["id"], w["text"][:150]) for w in work[:show]]
    return out + (["  - and %d more in programs/%s/knowledge/open-work.md" % (len(work) - show, slug)] if len(work) > show else [])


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
        try:
            kind = program_types.check(slug)
            if kind["risks_not_considered"] or kind["questions_unanswered"]:
                lines.append("- %s: %d usual risks not considered, %d starting questions unanswered" % (
                    ", ".join(kind["types"]), len(kind["risks_not_considered"]), len(kind["questions_unanswered"])))
        except common.CheckError as e:
            lines.append("- %s" % e)
    else:
        lines.append("- no charter yet; run /program-onboard")
    if len(lines) == 1:
        lines.append("- nothing overdue")
    return lines


def build(program=None):
    """Every program, the current one first, or only the one named."""
    cal = common.Calendar.load()
    if program:
        return ["Program OS briefing"] + left_off(program, 20) + program_lines(program, cal) + ["Its pages: programs/%s/knowledge/index.md" % program]
    state = common.load_json(common.ROOT / "operations/session-state.json", {"summary": "No skill has run yet."})
    slugs, current = common.programs(), state.get("program")
    if current in slugs:
        head = ["Program OS briefing"] + left_off(current)
    else:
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
    if not slugs:
        return head + ["No programs yet. Run /program-onboard."]
    parts, quiet = {}, []
    for s in slugs:
        try:
            parts[s] = program_lines(s, cal)
            waiting = len(common.open_work(s))
            if waiting and s != current:
                parts[s].insert(1, "- %d open items from your last session on it" % waiting)
        except common.CheckError as e:
            parts[s] = ["%s: could not be read: %s" % (s, e)]
        if s != current and parts[s][1:] == ["- nothing overdue"]:
            quiet.append(s)
    order = sorted((s for s in slugs if s not in quiet), key=lambda s: (s != current, -len(parts[s]), s))
    body = [line for s in order for line in parts[s]]
    if quiet:
        head.append(("- nothing overdue in: " + ", ".join(quiet))[:300])
    lines = head + body
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES - 1] + ["(%d more lines; see one with briefing.py --program <slug>)" % (len(lines) - MAX_LINES + 1)]
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", help="only this program, with all its open work")
    print("\n".join(build(ap.parse_args().program)))


if __name__ == "__main__":
    common.run_main(main)
