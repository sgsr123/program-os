#!/usr/bin/env python3
"""Flow metrics from issue history: throughput, cycle time, aging work, cumulative flow, arrivals.

  python3 scripts/flow_metrics.py --program fixture
  python3 scripts/flow_metrics.py --program fixture --as-of 2026-06-01T00:00:00Z --series
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

MIN_TEAM_SAMPLE = 20   # below this, a team's own P85 cycle time is noise; use all teams'


def daily_counts(times, days, cal):
    """How many of these times fall on each day; weekend work counts on the next working day."""
    c = Counter(cal.roll_forward(t.date()) for t in times)
    return [c[d] for d in days]


def window_days(issues, as_of, cal, size):
    """The last `size` complete working days, never starting before the first finished item."""
    finishes = [t for t in map(common.finished_at, issues) if t and t <= common.parse_utc(as_of)]
    end = cal.last_complete(as_of)
    if not finishes or cal.roll_forward(min(finishes).date()) > end:
        return []
    start = max(cal.roll_forward(min(finishes).date()), cal.add(end, -(size - 1)))
    return cal.days(start, end)


def throughput(issues, as_of, cal, size):
    """(working days in the window, items finished on each)."""
    days = window_days(issues, as_of, cal, size)
    return days, daily_counts([t for t in map(common.finished_at, issues) if t], days, cal)


def cycle_days(issue, cal):
    """First start to last finish in working days, both ends counted. None if either is missing."""
    start, end = common.started_at(issue), common.finished_at(issue)
    if not start or not end:
        return None
    return max(1, cal.count(start.date(), end.date()))


def cycle_times(issues, cal):
    pairs = [(i, cycle_days(i, cal)) for i in issues if i["category"] == "done"]
    values = [c for _, c in pairs if c is not None]
    return {"n": len(values), "p50": common.percentile(values, 50), "p85": common.percentile(values, 85),
            "p95": common.percentile(values, 95), "done_without_a_measured_cycle": len(pairs) - len(values),
            "reopened": [i["key"] for i, c in pairs if c is not None and common.reopens(i)]}


def aging_wip(issues, as_of, cal):
    """Items in progress for longer than the P85 cycle time of their team."""
    everyone = cycle_times(issues, cal)
    by_team = {t: cycle_times([i for i in issues if i["team"] == t], cal) for t in {i["team"] for i in issues}}
    today = common.parse_utc(as_of).date()
    wip, out, unknown = [i for i in issues if i["category"] == "in_progress"], [], []
    for i in wip:
        start = common.started_at(i)
        basis = by_team[i["team"]] if by_team[i["team"]]["n"] >= MIN_TEAM_SAMPLE else everyone
        if not start or basis["p85"] is None:
            unknown.append(i["key"])
            continue
        age = cal.count(start.date(), today)
        if age > basis["p85"]:
            out.append({"key": i["key"], "title": i["title"], "team": i["team"], "age_days": age, "p85_days": basis["p85"], "p85_n": basis["n"]})
    return {"in_progress": len(wip), "items": sorted(out, key=lambda r: (-r["age_days"], r["key"])), "age_unknown": unknown}


def cumulative_flow(issues, as_of, cal):
    """Issues in each category at the end of every working day."""
    if not issues:
        return []
    end, first = cal.last_complete(as_of), cal.roll_forward(min(common.parse_utc(i["created"]) for i in issues).date())
    delta = {}
    for i in issues:
        cat = i["transitions"][0]["from_cat"] if i["transitions"] else i["category"]
        d = cal.roll_forward(common.parse_utc(i["created"]).date())
        delta.setdefault(d, Counter())[cat] += 1
        for t in i["transitions"]:
            d = cal.roll_forward(common.parse_utc(t["at"]).date())
            delta.setdefault(d, Counter())[t["to_cat"]] += 1
            delta[d][t["from_cat"]] -= 1
    out, now = [], Counter()
    for d in cal.days(first, end):
        for cat, n in delta.get(d, {}).items():
            now[cat] += n
        out.append(dict({"date": d.isoformat()}, **{c: now[c] for c in common.CATEGORIES}))
    return out


def metrics(issues, as_of, cal, window=60, series=False):
    issues = common.truncate(issues, as_of)
    teams = {}
    for team in sorted({i["team"] for i in issues}):
        mine = [i for i in issues if i["team"] == team]
        days, counts = throughput(mine, as_of, cal, window)
        arrivals = daily_counts([common.parse_utc(i["created"]) for i in mine], days, cal)
        teams[team] = {
            "throughput": {"window_working_days": len(days), "from": days[0].isoformat() if days else "",
                           "to": days[-1].isoformat() if days else "", "finished_in_window": sum(counts),
                           "per_working_day": round(sum(counts) / len(days), 3) if days else None,
                           "days_with_a_finish": sum(1 for c in counts if c)},
            "arrivals_per_working_day": round(sum(arrivals) / len(days), 3) if days else None,
            "cycle_time_days": cycle_times(mine, cal),
            "open": sum(1 for i in mine if i["category"] != "done")}
    out = {"as_of": common.fmt_utc(as_of), "issues": len(issues), "full_history": sum(1 for i in issues if i["history_complete"]),
           "done_without_finish_date": sum(1 for i in issues if i["category"] == "done" and not common.finished_at(i)),
           "by_category": {c: sum(1 for i in issues if i["category"] == c) for c in common.CATEGORIES},
           "cycle_time_days": cycle_times(issues, cal), "aging_wip": aging_wip(issues, as_of, cal), "teams": teams}
    if series:
        out["cumulative_flow"] = cumulative_flow(issues, as_of, cal)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--as-of", help="UTC time (default: the snapshot's pull time)")
    ap.add_argument("--window-days", type=int, default=60)
    ap.add_argument("--series", action="store_true", help="include the cumulative-flow series")
    args = ap.parse_args()
    snap = common.Snapshot(args.program)
    common.print_json(metrics(snap.issues, args.as_of or snap.pulled_at, common.Calendar.load(), args.window_days, args.series))


if __name__ == "__main__":
    common.run_main(main)
