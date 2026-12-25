#!/usr/bin/env python3
"""Score forecasts whose P95 date has passed, by appending scored records. Prints calibration.

  python3 scripts/forecast_score.py --program fixture

"Passed" is judged against the snapshot's pull time, not the wall clock.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402


def due_date(rec):
    return rec.get("target_date") if rec["method"] == "mc-howmany" else rec.get("p95")


def is_due(rec, today):
    d = due_date(rec)
    return not rec.get("scored_date") and bool(d) and common.parse_date(d) <= today


def score(rec, issues, now):
    """The scored copy of one forecast record."""
    as_of = common.parse_utc(rec["as_of"])
    epics = rec.get("epics") or []
    mine = [i for i in issues if (not rec.get("team") or i["team"] == rec["team"]) and (not epics or i["epic"] in epics)]
    out = dict(rec, scored_date=now.date().isoformat(), _supersedes=common.fmt_utc(common.utc_now()))
    if rec["method"] == "mc-howmany":
        done = [common.finished_at(i) for i in mine]
        out["actual_count"] = sum(1 for t in done if t and t > as_of and t.date().isoformat() <= rec["target_date"])
        out["hit_p50"], out["hit_p85"] = out["actual_count"] >= rec["p50"], out["actual_count"] >= rec["p85"]
        return out
    scope = []
    for i in mine:
        then = common.truncate_issue(i, as_of)
        if (then is not None and then["category"] != "done") or (
                then is None and rec.get("scope_growth") and i["created"][:10] <= rec["p95"]):
            scope.append(i)
    finishes = [common.finished_at(i) for i in scope]
    finished = bool(finishes) and all(finishes)
    out["actual_date"] = max(finishes).date().isoformat() if finished else ""
    out["hit_p50"] = finished and out["actual_date"] <= rec["p50"]
    out["hit_p85"] = finished and out["actual_date"] <= rec["p85"]
    committed = rec.get("committed_date")
    if committed and rec.get("p_committed") is not None and (finished or committed <= now.date().isoformat()):
        met = finished and out["actual_date"] <= committed
        out["brier"] = round((rec["p_committed"] - (1.0 if met else 0.0)) ** 2, 4)
    return out


def calibration(records):
    groups = {}
    for r in records:
        if r.get("scored_date"):
            groups.setdefault((r.get("program", ""), r.get("window_days")), []).append(r)
    out = []
    for (program, window), rs in sorted(groups.items(), key=str):
        briers = [r["brier"] for r in rs if r.get("brier") is not None]
        out.append({"program": program, "window_days": window, "n": len(rs),
                    "p50_hit_rate": round(sum(bool(r["hit_p50"]) for r in rs) / len(rs), 3),
                    "p85_hit_rate": round(sum(bool(r["hit_p85"]) for r in rs) / len(rs), 3),
                    "brier_mean": round(sum(briers) / len(briers), 4) if briers else None, "brier_n": len(briers)})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    args = ap.parse_args()
    snap, cal = common.Snapshot(args.program), common.Calendar.load()
    today = cal.last_complete(snap.pulled_at)
    path = snap.program / "forecasts.jsonl"
    current = common.last_per_id(common.read_jsonl(path))
    scored = []
    for rec in current:
        if is_due(rec, today):
            scored.append(common.append_jsonl(path, score(rec, snap.issues, snap.pulled_at)))
    current = common.last_per_id(common.read_jsonl(path))
    common.print_json({
        "as_of": common.fmt_utc(snap.pulled_at),
        "scored_now": [{k: r.get(k) for k in ("id", "team", "epics", "as_of", "p50", "p85", "actual_date", "actual_count", "hit_p50", "hit_p85", "brier")} for r in scored],
        "not_due": [r["id"] for r in current if not r.get("scored_date")], "calibration": calibration(current)})


if __name__ == "__main__":
    common.run_main(main)
