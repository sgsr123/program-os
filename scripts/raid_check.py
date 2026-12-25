#!/usr/bin/env python3
"""Check a program's RAID log for items nobody could act on.

  python3 scripts/raid_check.py --program fixture
  python3 scripts/raid_check.py --program fixture --gate      exit 1 if any item lacks an owner, trigger or due date
"""
import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

UNTOUCHED_DAYS = 14


def check(records, now):
    today = common.parse_utc(now).date()
    everything = common.active(records)
    items = [r for r in everything if r.get("roam") != "resolved"]

    def past(value):
        return bool(value) and common.parse_date(value) < today

    def brief(rs):
        return [{k: r.get(k, "") for k in ("id", "type", "title", "owner", "trigger", "trigger_date", "due_date", "impact", "likelihood")} for r in rs]
    no_owner = [r for r in items if not str(r.get("owner") or "").strip()]
    no_trigger = [r for r in items if not str(r.get("trigger") or "").strip()]
    no_due = [r for r in items if not r.get("due_date")]
    lead = [(common.parse_date(r["became_issue_date"]) - common.parse_date(r["raised_date"])).days for r in everything if r.get("became_issue_date")]
    top = sorted((r for r in items if r["type"] in ("risk", "issue")),
                 key=lambda r: (-int(r.get("impact") or 0) * int(r.get("likelihood") or 0), r["id"]))
    return {"as_of": common.fmt_utc(now), "open_items": len(items), "no_owner": brief(no_owner), "no_trigger": brief(no_trigger),
            "no_due_date": brief(no_due), "past_due": brief(r for r in items if past(r.get("due_date"))),
            "past_trigger": brief(r for r in items if past(r.get("trigger_date")) and not r.get("became_issue_date")),
            "untouched": brief(r for r in items if (today - common.parse_date(r.get("updated") or r["raised_date"])).days >= UNTOUCHED_DAYS),
            "top": brief(top[:5]), "gate_failures": sorted({r["id"] for r in no_owner + no_trigger + no_due}),
            "lead_time_days": {"n": len(lead), "median": statistics.median(lead) if lead else None}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--gate", action="store_true")
    args = ap.parse_args()
    out = check(common.read_jsonl(common.program_dir(args.program) / "raid.jsonl"), common.program_now(args.program))
    common.print_json(out)
    return 1 if args.gate and out["gate_failures"] else 0


if __name__ == "__main__":
    common.run_main(main)
