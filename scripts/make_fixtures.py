#!/usr/bin/env python3
"""Generate the synthetic program with known answers (fixtures/) from a seed.

  python3 scripts/make_fixtures.py --seed 42                 write fixtures/
  python3 scripts/make_fixtures.py --seed 42 --install       also set up programs/fixture from it

Same seed, same bytes. Never edit this file to move a backtest result.
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import random
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

PROGRAM_START = dt.date(2026, 1, 5)     # a Monday; working day 0
DAYS = 120                              # 24 working weeks
REGIME_DAY = 75                         # first day of week 16
RATES = {"alpha": 0.6, "bravo": 0.5, "charlie": 3.0}
CHARLIE_AFTER = 1.5
WARMUP_DAYS = 40                        # 8 weeks
EPICS_PER_TEAM = 6
CAL = common.Calendar()
AS_OF = common.fmt_utc(CAL.end_of(CAL.add(PROGRAM_START, DAYS - 1)))
MEDIAN_DAYS = {"Story": 4.0, "Task": 3.0, "Bug": 2.0}
PEOPLE = {"alpha": "Asha Rao", "bravo": "Ben Okafor", "charlie": "Chen Li"}
LINK = {"name": "Blocks", "inward": "is blocked by", "outward": "blocks"}


def day(n):
    """Date of working day n (0 = program start; negative = before it)."""
    return PROGRAM_START if n == 0 else CAL.add(PROGRAM_START, n)


def at(n, hour, minute=0):
    return common.fmt_utc(dt.datetime.combine(day(n), dt.time(hour, minute), common.UTC))


def poisson(rng, rate):
    limit, k, p = math.exp(-rate), 0, rng.random()
    while p > limit:
        k += 1
        p *= rng.random()
    return k


def pick_type(rng):
    r = rng.random()
    return "Story" if r < 0.6 else ("Task" if r < 0.8 else "Bug")


def cycle_days(rng, kind):
    """Log-normal cycle time in working days, counting both ends, 1 to 15."""
    z = math.sqrt(-2 * math.log(1 - rng.random())) * math.cos(2 * math.pi * rng.random())
    return max(1, min(15, int(round(MEDIAN_DAYS[kind] * math.exp(0.5 * z)))))


def raw_issue(key, kind, title, team, epic, created, moves, labels=("fixture-program",)):
    """moves: [(time, status name)] starting from To Do."""
    entries, cur = [], "To Do"
    for when, name in moves:
        entries.append({"at": when, "field": "status", "from": cur, "to": name})
        cur = name
    return {"key": key, "fields": {
        "issuetype": {"name": kind}, "summary": title, "team": team, "epic": epic,
        "status": {"name": cur}, "created": created, "labels": list(labels), "fixVersions": [], "issuelinks": []},
        "changelog": {"total": len(entries), "entries": entries}}


def link(blocker, blocked):
    blocker["fields"]["issuelinks"].append({"type": LINK, "outwardIssue": {"key": blocked["key"]}})
    blocked["fields"]["issuelinks"].append({"type": LINK, "inwardIssue": {"key": blocker["key"]}})


# ---------- the active program ----------

def active_program(seed):
    issues, done_info = [], []
    opened = {t: [] for t in RATES}
    for team in ("alpha", "bravo", "charlie"):
        rng = random.Random("%d/%s/active" % (seed, team))
        n = 0

        def key():
            return "%s-%d" % (team.upper(), n)

        def epic(d):
            return "%s-E%d" % (team.upper(), 1 if d < 60 else 2)

        for d in range(DAYS):
            rate = CHARLIE_AFTER if team == "charlie" and d >= REGIME_DAY else RATES[team]
            for _ in range(poisson(rng, rate)):
                n += 1
                kind = pick_type(rng)
                c = cycle_days(rng, kind)
                start = d - (c - 1)
                created = start - int(rng.random() * 20)
                moves = [(at(start, 9), "In Progress")]
                reopened = c >= 4 and rng.random() < 0.12
                if reopened:
                    moves += [(at(d - 2, 15), "Done"), (at(d - 1, 10), "Reopened"), (at(d - 1, 11), "In Progress")]
                elif c >= 2 and rng.random() < 0.7:
                    moves.append((at(d, 9, 30), "In Review"))
                moves.append((at(d, 15), "Done"))
                item = raw_issue(key(), kind, "%s work item %d" % (team, n), team, epic(d), at(created, 8), moves)
                issues.append(item)
                done_info.append((item, d))
        # open work: 4 aging items in all, some fresh work in progress, and a backlog
        aging = {"alpha": 2, "bravo": 1, "charlie": 1}[team]
        fresh = {"alpha": 2, "bravo": 2, "charlie": 4}[team]
        todo = {"alpha": 8, "bravo": 7, "charlie": 9}[team]
        for i in range(aging + fresh + todo):
            n += 1
            kind = "Story" if i >= aging + fresh else pick_type(rng)
            if i < aging:
                start = DAYS - 1 - (24 + int(rng.random() * 8))
            elif i < aging + fresh:
                start = DAYS - 1
            else:
                start = None
            created = (start if start is not None else DAYS - 1) - 1 - int(rng.random() * 25)
            moves = [(at(start, 9), "In Progress")] if start is not None else []
            item = raw_issue(key(), kind, "%s open item %d" % (team, n), team, epic(DAYS), at(created, 8), moves)
            issues.append(item)
            opened[team].append((item, "aging" if i < aging else ("fresh" if i < aging + fresh else "todo")))
    return issues, done_info, opened


def build(seed):
    issues, done_info, opened = active_program(seed)
    rng = random.Random("%d/plants" % seed)
    todo = {t: [i for i, k in v if k == "todo"] for t, v in opened.items()}

    # three-issue cycle across teams, no need_by anywhere
    cycle = [todo["alpha"].pop(), todo["bravo"].pop(), todo["charlie"].pop()]
    for a, b in zip(cycle, cycle[1:] + cycle[:1]):
        link(a, b)
    # the critical path: bravo -> alpha -> alpha -> alpha, with a cross-team first edge
    chain = [todo["bravo"].pop(), todo["alpha"].pop(), todo["alpha"].pop(), todo["alpha"].pop()]
    for a, b in zip(chain, chain[1:]):
        link(a, b)
    short = [todo["charlie"].pop(), todo["charlie"].pop()]
    link(*short)
    # finished links across teams, so that direction and done blockers get exercised
    for _ in range(10):
        (a, da), (b, db) = (done_info[int(rng.random() * len(done_info))] for _ in range(2))
        if a is not b and a["fields"]["team"] != b["fields"]["team"]:
            link(*((a, b) if da <= db else (b, a)))
    # one item with a workflow status that nobody mapped
    parked = todo["charlie"].pop()
    parked["fields"]["status"]["name"] = "Parked"
    parked["changelog"]["entries"].append({"at": at(DAYS - 3, 9), "field": "status", "from": "To Do", "to": "Parked"})
    parked["fields"]["created"] = at(DAYS - 10, 8)
    parked["changelog"]["total"] = 1

    # watermelons: Done in the tracker, with no merge (2) or merged but never deployed (2)
    by_team = {t: [(i, d) for i, d in done_info if i["fields"]["team"] == t and 30 <= d < DAYS - 2] for t in RATES}
    picks = []
    for t in ("alpha", "bravo", "charlie", "alpha"):
        pool = [x for x in by_team[t] if x[0]["key"] not in {p["key"] for p in picks}]
        picks.append(pool[int(rng.random() * len(pool))][0])
    no_merge = {picks[0]["key"], picks[1]["key"]}
    no_deploy = {picks[2]["key"], picks[3]["key"]}

    merges, deploys = [], []
    for item, d in done_info:
        k = item["key"]
        if k in no_merge:
            continue
        sha = hashlib.sha1(("%d/%s" % (seed, k)).encode()).hexdigest()
        merges.append((at(d, 13), sha, "Merge branch 'feature/%s-work' into main" % k))
        if k not in no_deploy:
            deploys.append({"sha": sha, "env": "prod", "at": at(d, 14, 30)})
    merges.sort()
    deploys.sort(key=lambda r: (r["at"], r["sha"]))

    blocker, blocked = chain[0]["key"], chain[1]["key"]
    dependencies = [{"id": "DEP-001", "from_issue": blocker, "to_issue": blocked, "from_team": "bravo",
                     "to_team": "alpha", "link_type": "blocks", "need_by": day(DAYS).isoformat(),
                     "status": "open", "source": "alpha team planning, 2026-06-15", "owner": PEOPLE["bravo"]}]
    raid = raid_items()
    expected = {
        "seed": seed, "as_of": AS_OF,
        "watermelons": sorted(no_merge | no_deploy),
        "watermelons_no_merge": sorted(no_merge), "watermelons_no_deploy": sorted(no_deploy),
        "true_done": sorted(i["key"] for i, _ in done_info if i["key"] not in no_merge | no_deploy),
        "cycle": sorted(i["key"] for i in cycle),
        "critical_path": [i["key"] for i in chain],
        "late_blocker": {"from": blocker, "to": blocked, "need_by": day(DAYS).isoformat()},
        "aging_wip": sorted(i["key"] for v in opened.values() for i, kind in v if kind == "aging"),
        "raid_no_owner": ["R-003", "R-007"], "raid_past_trigger": ["R-003"],
        "unmapped": {"status": "Parked", "issue": parked["key"]},
        "actions": {"total": 6, "no_owner": ["Decide who runs the rollback drill"]},
        "decisions": 2, "transcript_risks": 2,
        "regime_change": {"team": "charlie", "as_of": at(105, 0), "stability": "unstable"},
        "expected_gate_failures": {
            "raid-review": {"owner_trigger_due_on_every_item": ["R-003", "R-007"]},
            "dependency-map": {"every_cross_team_blocker_has_owner_and_need_by": sorted(i["key"] for i in cycle)},
            "meeting-debrief": {"no_action_without_owner_and_due": ["Decide who runs the rollback drill"]}},
    }
    tracker = {"exported_at": AS_OF, "total": len(issues), "issues": issues}
    return tracker, merges, deploys, dependencies, raid, expected


def raid_items():
    base = {"type": "risk", "impact": 3, "likelihood": 3, "roam": "owned", "became_issue_date": None,
            "source": "program review, 2026-06-12", "updated": "2026-06-15T10:00:00Z", "status": "active"}

    def item(n, title, owner, raised, trigger, trigger_date, due, **kw):
        return dict(base, id="R-%03d" % n, title=title, owner=owner, raised_date=raised, trigger=trigger,
                    trigger_date=trigger_date, due_date=due, **kw)
    a, b, c = PEOPLE["alpha"], PEOPLE["bravo"], PEOPLE["charlie"]
    return [
        item(1, "Payment sandbox quota runs out during load tests", a, "2026-05-04", "Sandbox returns quota errors", "2026-07-06", "2026-07-03"),
        item(2, "Schema migration takes longer than the maintenance window", b, "2026-05-11", "Rehearsal exceeds 45 minutes", "2026-07-08", "2026-07-07", impact=4),
        item(3, "Second reviewer for security sign-off is not named", "", "2026-05-18", "No reviewer booked", "2026-06-12", "2026-06-30", impact=4),
        item(4, "Vendor certificate renewal slips", c, "2026-03-02", "Renewal ticket still open", "2026-07-10", "2026-07-10", type="issue", became_issue_date="2026-04-01"),
        item(5, "Mobile release freeze overlaps the launch week", a, "2026-05-25", "Freeze calendar published", "2026-07-13", "2026-07-10", impact=2),
        item(6, "Search index rebuild needs a capacity increase", b, "2026-04-06", "Queue depth stays above 10,000", "2026-07-01", "2026-06-30", type="issue", became_issue_date="2026-04-24"),
        item(7, "Partner API contract is not yet signed", "", "2026-06-01", "No signature by the trigger date", "2026-07-02", "2026-07-02", impact=5),
        item(8, "Support team has no runbook for the new flow", c, "2026-06-08", "Runbook review missed", "2026-07-06", "2026-07-06", impact=2),
    ]


TRANSCRIPT = """# Program sync, 2026-06-18

Attendees: Asha Rao, Ben Okafor, Chen Li, Dana Brooks

Asha: Alpha still waits for the bravo interface before the next three stories can start.
Ben: We can take it next, but it was not planned for this week.

Decision: Bravo takes the interface story before any new work.
Action: Ben Okafor — Start the interface story and post the draft contract — due 2026-06-22
Action: Asha Rao — List what alpha can build against a stub — due 2026-06-23

Chen: Our throughput fell after two people moved. I do not expect it to come back this quarter.

Risk: Charlie cannot absorb the reporting work at its current rate.
Action: Chen Li — Re-plan the reporting work at the current rate — due 2026-06-24

Dana: The steering committee will ask about the date.

Decision: Report the date as a range with odds, not a single day.
Action: Dana Brooks — Send the steering committee the pre-read — due 2026-06-26
Action: — Decide who runs the rollback drill — due 2026-06-25

Ben: Nobody has confirmed the maintenance window with the data center yet. I should chase that.

Risk: The maintenance window is not confirmed.
Action: Ben Okafor — Rehearse the schema migration and record the time — due 2026-06-30
"""


# ---------- the closed history, for the backtest ----------

def history(seed):
    streams, last = {}, 0
    for team in ("alpha", "bravo"):
        rng = random.Random("%d/%s/history" % (seed, team))
        sizes = [12 + int(rng.random() * 13) for _ in range(EPICS_PER_TEAM)]
        items, epics = [], []
        idx, count, start, d = 0, 0, WARMUP_DAYS - 1, 0
        while idx < EPICS_PER_TEAM:
            for _ in range(poisson(rng, RATES[team])):
                if d < WARMUP_DAYS or idx >= EPICS_PER_TEAM:
                    items.append((None, None, d))
                    continue
                items.append((idx, start, d))
                count += 1
                if count == sizes[idx]:
                    epics.append((idx, sizes[idx], start, d))
                    idx, count, start = idx + 1, 0, d
            d += 1
        streams[team] = (rng, items, epics)
        last = max(last, d)
    offset = -(last + 2)          # the whole history ends before the active program starts

    issues, plan = [], []
    for team, (rng, items, epics) in streams.items():
        for idx, size, s, f in epics:
            planned = math.ceil(size / RATES[team] - 1e-9)
            plan.append({"epic": "%s-H%d" % (team.upper(), idx + 1), "team": team, "size": size,
                         "baseline_start": day(offset + s).isoformat(),
                         "committed_finish": day(offset + s + planned).isoformat(),
                         "actual_finish": day(offset + f).isoformat()})
        for n, (idx, s, d) in enumerate(items, 1):
            kind = pick_type(rng)
            start = d - (cycle_days(rng, kind) - 1)
            if s is None:
                created = start - int(rng.random() * 10)
            else:                 # the epic's size is fixed when it is planned
                created = s - int(rng.random() * 5)
                start = max(start, created)
            entry = [("To Do", "todo", "In Progress", "in_progress", at(offset + start, 9)),
                     ("In Progress", "in_progress", "Done", "done", at(offset + d, 15))]
            issues.append({
                "key": "%s-%d" % (team.upper()[0] + "H", n), "type": kind, "title": "%s closed item %d" % (team, n),
                "team": team, "epic": "" if idx is None else "%s-H%d" % (team.upper(), idx + 1),
                "status": "Done", "category": "done", "created": at(offset + created, 8),
                "transitions": [{"at": w, "from": a, "to": b, "from_cat": ac, "to_cat": bc} for a, ac, b, bc, w in entry],
                "links": [], "labels": [], "fix_versions": [], "source": "fixture-history", "pulled_at": AS_OF,
                "history_complete": True})
    return issues, plan


# ---------- writing ----------

def charter():
    return {
        "goal": "Replace the synthetic checkout service without interrupting orders",
        "outcomes": ["Checkout error rate at or below 0.5% for 14 days after launch",
                     "95th percentile checkout time under 800 ms", "The old service is switched off"],
        "scope_query": "epic in (ALPHA-E1, ALPHA-E2, BRAVO-E1, BRAVO-E2, CHARLIE-E1, CHARLIE-E2) or label = fixture-program",
        "in_scope_epics": ["ALPHA-E1", "ALPHA-E2", "BRAVO-E1", "BRAVO-E2", "CHARLIE-E1", "CHARLIE-E2"],
        "scope_labels": ["fixture-program"],
        "teams": ["alpha", "bravo", "charlie"], "audiences": ["director", "steerco"],
        "sources": ["fixture-tracker", "fixture-git"],
        "definition_of_done": ["merge", "deploy:prod"],
        "aging_wip_threshold": 3,
        "baseline": {"date": PROGRAM_START.isoformat(), "committed_finish": "2026-07-17", "scope_count": 440},
        "_freshness": {"last_reviewed": "2026-06-15", "stale_after_days": 14}}


def write(out, seed):
    out = Path(out)
    tracker, merges, deploys, deps, raid, expected = build(seed)
    issues, plan = history(seed)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "raw/tracker.json").write_text(
        '{"exported_at": %s, "total": %d, "issues": [\n%s\n]}\n' % (
            json.dumps(tracker["exported_at"]), tracker["total"],
            ",\n".join(json.dumps(i) for i in tracker["issues"])), encoding="utf-8")
    (out / "raw/git-merges.log").write_text(
        "".join("%s\x1f%s\x1f%s\n" % (sha, when, subject) for when, sha, subject in merges), encoding="utf-8")
    (out / "raw/deploys.json").write_text(
        "[\n%s\n]\n" % ",\n".join(json.dumps(r) for r in deploys), encoding="utf-8")
    common.write_jsonl(out / "raid.jsonl", raid, "raid")
    common.write_jsonl(out / "dependencies.jsonl", deps, "dependency")
    (out / "transcript.md").write_text(TRANSCRIPT, encoding="utf-8")
    common.write_json(out / "charter.json", charter())
    common.write_json(out / "stakeholders.json", {"people": [
        {"name": n, "role": "%s team lead" % t, "decision_rights": "team scope"} for t, n in PEOPLE.items()]
        + [{"name": "Dana Brooks", "role": "program manager", "decision_rights": "program scope below the committed date"},
           {"name": "Eli Novak", "role": "director, steering committee chair", "decision_rights": "date, scope and staffing"}]})
    common.write_jsonl(out / "history/issues.jsonl", issues, "issue")
    common.write_json(out / "history/epics.json", {"epics": plan})
    common.write_json(out / "expected.json", expected)
    return expected


def install(fixtures, root):
    """Set up programs/fixture: create what is missing, then pull. Never overwrites a ledger."""
    prog = Path(root) / "programs" / "fixture"
    prog.mkdir(parents=True, exist_ok=True)
    for name in ("charter.json", "stakeholders.json", "raid.jsonl", "dependencies.jsonl"):
        if not (prog / name).exists():
            (prog / name).write_bytes((Path(fixtures) / name).read_bytes())
    for name in ("decisions", "actions", "forecasts", "ships"):
        common.ensure_ledger(prog / (name + ".jsonl"))
    for name in ("learnings", "failures"):
        common.ensure_ledger(prog / "memory" / (name + ".jsonl"))
    here = Path(__file__).resolve().parent
    for cmd in (["sources/connector_normalize.py", "--program", "fixture", "--source", "fixture-tracker",
                 "--raw", str(Path(fixtures) / "raw/tracker.json"), "--quarantine-unmapped"],
                ["sources/ships_git.py", "--program", "fixture", "--log-file", str(Path(fixtures) / "raw/git-merges.log"),
                 "--deploys", str(Path(fixtures) / "raw/deploys.json")]):
        r = subprocess.run([sys.executable, str(here / cmd[0])] + cmd[1:])
        if r.returncode:
            raise common.CheckError("%s failed" % cmd[0])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(common.ROOT / "fixtures"))
    ap.add_argument("--install", action="store_true", help="also set up programs/fixture and pull its snapshot")
    args = ap.parse_args()
    exp = write(args.out, args.seed)
    print("fixtures: seed %d, %d evidenced done, %d watermelons, as of %s"
          % (args.seed, len(exp["true_done"]), len(exp["watermelons"]), exp["as_of"]))
    if args.install:
        install(args.out, common.ROOT)


if __name__ == "__main__":
    common.run_main(main)
