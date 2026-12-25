#!/usr/bin/env python3
"""Replay the forecast on closed epics and report how often the actual finish fell inside P50 and P85.

  python3 scripts/backtest.py --history fixtures/history
  python3 scripts/backtest.py --program my-program --epics programs/my-program/closed-epics.json

The epics file: {"epics": [{"epic", "team", "baseline_start", "committed_finish", "actual_finish"}]}.
Replay points sit at 25%, 50% and 75% of the PLANNED duration. Placing them by the actual
duration would use the outcome to choose the as-of date.
"""
import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import forecast  # noqa: E402

FRACTIONS = (0.25, 0.5, 0.75)


def replay_days(epic, cal):
    """As-of dates for one epic. Points on or after the actual finish have nothing left to forecast."""
    start = common.parse_date(epic["baseline_start"])
    planned = cal.count(start, common.parse_date(epic["committed_finish"])) - 1
    points = [cal.add(start, int(math.floor(f * planned + 0.5))) for f in FRACTIONS]
    return [p for p in points if p < common.parse_date(epic["actual_finish"])]


def backtest(issues, epics, cal, trials=forecast.TRIALS, seed=42, window=60):
    points, skipped = [], 0
    for e in epics:
        mine = [i for i in issues if i["team"] == e["team"]]
        days = replay_days(e, cal)
        skipped += len(FRACTIONS) - len(days)
        for d in days:
            as_of = cal.end_of(d)
            known = common.truncate(mine, as_of)
            late = [i["key"] for i in known if any(common.parse_utc(t["at"]) > as_of for t in i["transitions"])]
            if late:
                raise common.CheckError("later data leaked into the replay at %s: %s" % (d, late[:5]))
            f = forecast.when(known, as_of, cal, teams=[e["team"]], epics=[e["epic"]], trials=trials, seed=seed, window=window)
            if not f["remaining_items"]:
                skipped += 1
                continue
            points.append({"epic": e["epic"], "as_of": common.fmt_utc(as_of), "remaining": f["remaining_items"], "p50": f["p50"],
                           "p85": f["p85"], "actual": e["actual_finish"], "hit_p50": bool(f["p50"]) and e["actual_finish"] <= f["p50"],
                           "hit_p85": bool(f["p85"]) and e["actual_finish"] <= f["p85"],
                           "insufficient_history": f["insufficient_history"]})
    n = len(points)
    return {"epics": len(epics), "n": n, "skipped_after_finish": skipped,
            "p50_hit_rate": round(sum(p["hit_p50"] for p in points) / n, 4) if n else None,
            "p85_hit_rate": round(sum(p["hit_p85"] for p in points) / n, 4) if n else None,
            "insufficient_history_points": sum(p["insufficient_history"] for p in points), "points": points}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--history", help="folder with issues.jsonl and epics.json")
    ap.add_argument("--program", help="use this program's latest snapshot")
    ap.add_argument("--epics", help="closed epics file (with --program)")
    ap.add_argument("--trials", type=int, default=forecast.TRIALS)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--window-days", type=int, default=60)
    ap.add_argument("--points", action="store_true", help="print every replay point")
    args = ap.parse_args()
    if args.history:
        issues, epics = common.read_jsonl(Path(args.history) / "issues.jsonl"), Path(args.history) / "epics.json"
        cal = common.Calendar()
    elif args.program and args.epics:
        issues, epics, cal = common.Snapshot(args.program).all_issues, args.epics, common.Calendar.load()
    else:
        raise common.CheckError("give --history, or --program with --epics")
    out = backtest(issues, common.load_json(epics)["epics"], cal, args.trials, args.seed, args.window_days)
    if not args.points:
        out.pop("points")
    common.print_json(out)


if __name__ == "__main__":
    common.run_main(main)
