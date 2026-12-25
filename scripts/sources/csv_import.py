#!/usr/bin/env python3
"""Import a tracker CSV export. Works with any tracker, and with no connector at all.

  python3 scripts/sources/csv_import.py --program my-program --csv export.csv \\
      --map "key=Issue key,type=Issue Type,title=Summary,team=Team,epic=Epic,status=Status,created=Created"

A plain export has no history, so issues get history_complete:false and no throughput can be
read from them. If the export has start and finish columns, map started= and finished= as well;
the two moves they imply are recorded, still as incomplete history.
"""
import argparse
import csv
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import common  # noqa: E402
import normalize  # noqa: E402

FORMATS = ("%d/%b/%y %I:%M %p", "%d/%b/%Y %H:%M", "%b %d, %Y", "%Y/%m/%d", "%Y-%m-%d %H:%M")


def parse_when(text, fmt=None):
    if fmt:
        return common.fmt_utc(dt.datetime.strptime(text, fmt))
    try:
        return common.fmt_utc(text.strip().replace(" ", "T", 1) if text[:4].isdigit() and "-" in text else text)
    except ValueError:
        for f in FORMATS:
            try:
                return common.fmt_utc(dt.datetime.strptime(text.strip(), f))
            except ValueError:
                pass
    raise common.CheckError("cannot read the date \"%s\"; pass --date-format" % text)


def import_rows(rows, columns, status_map, pulled_at, quarantine, date_format=None):
    issues, held = [], []
    for row in rows:
        def get(field):
            return (row.get(columns[field]) or "").strip() if field in columns else ""
        try:
            category = status_map.category(get("status"), get("status_category"))
        except normalize.UnmappedStatus as e:
            if not quarantine:
                raise normalize.UnmappedStatus("%s: %s" % (get("key"), e))
            held.append({"key": get("key"), "epic": get("epic"), "reason": str(e)})
            continue
        trans = []
        if get("started") and category != "todo":
            trans.append({"at": parse_when(get("started"), date_format), "from": "", "to": "", "from_cat": "todo", "to_cat": "in_progress"})
        if get("finished") and category == "done":
            trans.append({"at": parse_when(get("finished"), date_format), "from": "", "to": get("status"),
                          "from_cat": "in_progress" if trans else "todo", "to_cat": "done"})
        links = [{"type": "blocks", "direction": d, "other": k.strip()}
                 for f, d in (("blocks", "outward"), ("blocked_by", "inward")) for k in get(f).replace(";", ",").split(",") if k.strip()]
        issues.append({
            "key": get("key"), "type": get("type"), "title": get("title"), "team": get("team"), "epic": get("epic"),
            "status": get("status"), "category": category,
            "created": parse_when(get("created"), date_format) if get("created") else pulled_at,
            "transitions": trans, "links": links, "labels": [x.strip() for x in get("labels").replace(",", ";").split(";") if x.strip()],
            "fix_versions": [x.strip() for x in get("fix_versions").split(";") if x.strip()],
            "source": "csv", "pulled_at": pulled_at, "history_complete": False})
    return issues, held


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--map", required=True, help="field=Column name, comma-separated; key and status are required. Other fields: "
                    "type,title,team,epic,created,labels,fix_versions,status_category,started,finished,blocks,blocked_by")
    ap.add_argument("--pulled-at", help="UTC time of the export (default: now)")
    ap.add_argument("--date-format", help="strptime format, when dates are not ISO 8601")
    ap.add_argument("--quarantine-unmapped", action="store_true")
    args = ap.parse_args()
    columns = dict(p.split("=", 1) for p in args.map.split(","))
    if not {"key", "status"} <= set(columns):
        raise common.CheckError("--map needs at least key= and status=")
    with open(args.csv, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows, header = list(reader), reader.fieldnames or []
    missing = [c for c in columns.values() if c not in header]
    if missing:
        raise common.CheckError("the CSV has no column named: %s" % ", ".join(missing))
    pulled = common.fmt_utc(args.pulled_at or common.utc_now())
    sm = normalize.StatusMap.load()
    issues, held = import_rows(rows, columns, sm, pulled, args.quarantine_unmapped, args.date_format)
    gaps = ["CSV export: status history was not available"]
    if "created" not in columns:
        gaps.append("CSV export: no created column, so arrival rates cannot be read")
    normalize.write_snapshot(args.program, issues, {
        "pulled_at": pulled, "source": "csv", "reported_total": len(rows), "fetched": len(rows), "quarantined": held, "gaps": gaps})
    sm.save()


if __name__ == "__main__":
    common.run_main(main)
