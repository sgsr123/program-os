#!/usr/bin/env python3
"""List programs whose charter is overdue for review. Exits 1 if any is stale.

  python3 scripts/freshness_check.py
  python3 scripts/freshness_check.py --program fixture

"Now" is each program's latest pull, not the wall clock (S9).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402


def freshness(slug):
    charter = common.load_json(common.program_dir(slug) / "charter.json")
    f = charter.get("_freshness") or {}
    limit, now = f.get("stale_after_days", 14), common.program_now(slug)
    if not f.get("last_reviewed"):
        return {"program": slug, "stale": True, "last_reviewed": "", "days_since_review": None, "days_stale": None, "stale_after_days": limit}
    days = (now.date() - common.parse_date(f["last_reviewed"])).days
    return {"program": slug, "stale": days > limit, "last_reviewed": f["last_reviewed"], "days_since_review": days,
            "days_stale": max(0, days - limit), "stale_after_days": limit}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program")
    args = ap.parse_args()
    slugs = [args.program] if args.program else [p for p in common.programs() if (common.ROOT / "programs" / p / "charter.json").exists()]
    rows = [freshness(s) for s in slugs]
    out = {"checked": len(rows), "stale": [r for r in rows if r["stale"]], "fresh": [r for r in rows if not r["stale"]]}
    common.print_json(out)
    return 1 if out["stale"] else 0


if __name__ == "__main__":
    common.run_main(main)
