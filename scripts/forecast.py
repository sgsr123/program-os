#!/usr/bin/env python3
"""Monte Carlo forecast from daily throughput. Logs each forecast to programs/<slug>/forecasts.jsonl.

When will the open scope finish (every team that owns open scope; the program ends with the last):
  python3 scripts/forecast.py --program fixture
One team, with scope still arriving:
  python3 scripts/forecast.py --program fixture --team alpha --scope-growth
How many items a team finishes by a date:
  python3 scripts/forecast.py --program fixture --team charlie --how-many-by 2026-07-17
Try something without logging it:
  python3 scripts/forecast.py --program fixture --as-of 2026-06-01T00:00:00Z --no-log
"""
import argparse
import bisect
import itertools
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import flow_metrics  # noqa: E402

TRIALS = 10000
MIN_ACTIVE_DAYS = 20
HORIZON = 500      # working days, about two years; a trial that runs longer has no date


def stability(team_issues, as_of, cal):
    """Compare the last 30 working days' mean daily throughput with the 60 before."""
    days, counts = flow_metrics.throughput(team_issues, as_of, cal, 100000)
    if not days:
        return "unknown", "no finished items yet"
    if len(days) < 90:
        return "unknown", "only %d working days of history; the check needs 90" % len(days)
    recent, before = sum(counts[-30:]) / 30.0, sum(counts[-90:-30]) / 60.0
    lo, hi = sorted((recent, before))
    text = "%.2f items per working day in the last 30, %.2f in the 60 before" % (recent, before)
    return ("unstable" if hi > 0 and (lo == 0 or hi / lo > 1.5) else "stable"), text


def _trial_days(pool, remaining, trials, rng, arrivals=None):
    """Working days to finish, one per trial. None if nothing in the window was ever finished."""
    if remaining <= 0:
        return [0] * trials
    if not sum(pool):
        return None
    out = []
    if arrivals is None:
        chunk = int(remaining * len(pool) / sum(pool) * 1.3) + 10
        for _ in range(trials):
            days, left = 0, remaining
            while True:
                run = list(itertools.accumulate(rng.choices(pool, k=chunk)))
                if run[-1] >= left:
                    out.append(days + bisect.bisect_left(run, left) + 1)
                    break
                days, left = days + chunk, left - run[-1]
        return out
    for _ in range(trials):
        left, days, found = remaining, 0, None
        while found is None and days <= HORIZON:
            net = itertools.accumulate(a - b for a, b in zip(rng.choices(arrivals, k=50), rng.choices(pool, k=50)))
            for n, change in enumerate(net, 1):
                if left + change <= 0:
                    found = days + n
                    break
            days, left = days + 50, left + change
        out.append(found or HORIZON + 1)
    return out


def _percentiles(days, base, cal):
    def date(p):
        n = common.percentile(days, p)
        return "" if n > HORIZON else (cal.add(base, n).isoformat() if n else base.isoformat())
    return {"p50": date(50), "p85": date(85), "p95": date(95)}


def in_scope(issue, epics, scope_keys):
    return (not epics or issue["epic"] in epics) and (scope_keys is None or issue["key"] in scope_keys)


def when(issues, as_of, cal, teams=None, epics=None, scope_keys=None, trials=TRIALS, seed=42, window=60,
         scope_growth=False, committed=None):
    """Forecast the finish of the open scope. Throughput is each owning team's own, over all its work."""
    issues = common.truncate(issues, as_of)      # nothing after as_of is visible below this line
    scope = [i for i in issues if in_scope(i, epics, scope_keys) and (not teams or i["team"] in teams)]
    remaining = [i for i in scope if i["category"] != "done"]
    owners = sorted(set(teams or []) | {i["team"] for i in remaining})
    base = cal.last_complete(as_of)
    joint, by_team, reasons, stuck = [0] * trials, {}, [], []
    for team in owners:
        mine = [i for i in issues if i["team"] == team]
        left = sum(1 for i in remaining if i["team"] == team)
        days, pool = flow_metrics.throughput(mine, as_of, cal, window)
        arrivals = None
        if scope_growth and days:
            arrivals = flow_metrics.daily_counts([common.parse_utc(i["created"]) for i in scope if i["team"] == team], days, cal)
        label, why = stability(mine, as_of, cal)
        result = _trial_days(pool, left, trials, random.Random("%d/%s" % (seed, team)), arrivals)
        window_start = days[0] if days else base
        elsewhere = [i for i in mine if not in_scope(i, epics, scope_keys) and
                     (i["category"] != "done" or (common.finished_at(i) and common.finished_at(i).date() >= window_start))]
        by_team[team] = dict(
            {"remaining_items": left, "window_working_days": len(days), "days_with_a_finish": sum(1 for c in pool if c),
             "per_working_day": round(sum(pool) / len(days), 3) if days else 0, "stability": label, "stability_reason": why,
             "insufficient_history": sum(1 for c in pool if c) < MIN_ACTIVE_DAYS, "shared_throughput": bool(elsewhere)},
            **(_percentiles(result, base, cal) if result else {"p50": "", "p85": "", "p95": ""}))
        if left:
            reasons.append("%s: %s" % (team, why))
        if result is None and left:
            stuck.append("%s has open items and no finished items in the window" % team)
        elif result and common.percentile(result, 50) > HORIZON:
            stuck.append("%s: new items (%.2f per working day) keep up with finished items (%.2f), so most trials never close the scope"
                         % (team, sum(arrivals) / len(days), sum(pool) / len(days)))
        joint = None if result is None or joint is None else [max(a, b) for a, b in zip(joint, result)]
    live = [t for t in by_team.values() if t["remaining_items"]] or list(by_team.values())
    labels = {t["stability"] for t in live}
    out = {"as_of": common.fmt_utc(as_of), "remaining_items": len(remaining), "method": "mc-when", "trials": trials, "seed": seed,
           "window_days": window, "scope_growth": scope_growth}
    out.update(_percentiles(joint, base, cal) if joint else {"p50": "", "p85": "", "p95": ""})
    out.update({"committed_date": committed or "", "p_committed": None,
                "stability": "unstable" if "unstable" in labels else ("unknown" if "unknown" in labels or not labels else "stable"),
                "stability_reason": "; ".join(reasons), "no_date_reason": "; ".join(stuck),
                "insufficient_history": any(t["insufficient_history"] for t in live),
                "shared_throughput": any(t["shared_throughput"] for t in live), "by_team": by_team})
    if committed and joint:
        allowed = cal.count(cal.add(base, 1), common.parse_date(committed))
        out["p_committed"] = round(sum(1 for d in joint if d <= allowed) / float(trials), 4)
    return out


def how_many(issues, as_of, cal, team, target, trials=TRIALS, seed=42, window=60):
    """Items the team finishes by target. P85 is the count reached in at least 85% of trials."""
    mine = [i for i in common.truncate(issues, as_of) if i["team"] == team]
    days, pool = flow_metrics.throughput(mine, as_of, cal, window)
    if not days:
        raise common.CheckError("team %s has no finished items to forecast from" % team)
    base = cal.last_complete(as_of)
    n = cal.count(cal.add(base, 1), common.parse_date(target))
    if n < 1:
        raise common.CheckError("the target date is not after %s" % base)
    rng = random.Random("%d/%s" % (seed, team))
    totals = [sum(rng.choices(pool, k=n)) for _ in range(trials)]
    label, why = stability(mine, as_of, cal)
    return {"as_of": common.fmt_utc(as_of), "remaining_items": sum(1 for i in mine if i["category"] != "done"),
            "method": "mc-howmany", "trials": trials, "seed": seed, "window_days": window, "scope_growth": False,
            "p50": common.percentile(totals, 50), "p85": common.percentile(totals, 15), "p95": common.percentile(totals, 5),
            "committed_date": "", "target_date": target, "stability": label, "stability_reason": why,
            "insufficient_history": sum(1 for c in pool if c) < MIN_ACTIVE_DAYS, "shared_throughput": False}


def log(snap, result, team, epics):
    """Append to forecasts.jsonl, unless this exact forecast is already there. Returns it with its id."""
    record = {k: v for k, v in result.items() if k != "by_team"}
    record.update({"program": snap.slug, "scope_query": snap.charter.get("scope_query", ""), "team": team or "",
                   "epics": sorted(epics or []), "input_hash": snap.hash, "scored_date": "", "actual_date": "", "hit_p50": None, "hit_p85": None})
    path = snap.program / "forecasts.jsonl"
    same = ("as_of", "scope_query", "team", "epics", "method", "trials", "seed", "window_days", "scope_growth", "input_hash",
            "committed_date", "target_date", "p50", "p85", "p95")
    for old in common.read_jsonl(path):
        if all(old.get(k) == record.get(k) for k in same):
            return dict(result, id=old["id"], input_hash=snap.hash)
    return dict(result, id=common.append_jsonl(path, record, "F")["id"], input_hash=snap.hash)


def for_program(snap, cal, team=None, epics=None, as_of=None, write=True, **kw):
    as_of = common.fmt_utc(as_of or snap.pulled_at)
    if team and not any(i["team"] == team for i in snap.issues):
        raise common.CheckError("no in-scope issue belongs to team \"%s\"; teams are: %s"
                                % (team, ", ".join(sorted({i["team"] for i in snap.issues}))))
    committed = kw.pop("committed", None) or (snap.charter.get("baseline") or {}).get("committed_finish")
    result = when(snap.all_issues, as_of, cal, [team] if team else None, epics, {i["key"] for i in snap.issues},
                  committed=committed, **kw)
    return log(snap, result, team, epics) if write else dict(result, id="not logged", input_hash=snap.hash)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--team", help="forecast only this team's open scope")
    ap.add_argument("--epic", action="append", help="limit the scope to this epic (repeatable)")
    ap.add_argument("--how-many-by", metavar="DATE", help="count of items finished by DATE instead of a finish date (needs --team)")
    ap.add_argument("--as-of", help="UTC time (default: the snapshot's pull time)")
    ap.add_argument("--committed", help="committed date (default: the charter's)")
    ap.add_argument("--window-days", type=int, default=60)
    ap.add_argument("--trials", type=int, default=TRIALS)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--scope-growth", action="store_true", help="also sample new items arriving")
    ap.add_argument("--no-log", action="store_true")
    args = ap.parse_args()
    snap, cal = common.Snapshot(args.program), common.Calendar.load()
    if args.how_many_by:
        if not args.team:
            raise common.CheckError("--how-many-by needs --team")
        result = how_many(snap.all_issues, args.as_of or snap.pulled_at, cal, args.team, args.how_many_by,
                          args.trials, args.seed, args.window_days)
        result = result if args.no_log else log(snap, result, args.team, None)
    else:
        result = for_program(snap, cal, args.team, args.epic, args.as_of, not args.no_log, trials=args.trials, seed=args.seed,
                             window=args.window_days, scope_growth=args.scope_growth, committed=args.committed)
    common.print_json(result)


if __name__ == "__main__":
    common.run_main(main)
