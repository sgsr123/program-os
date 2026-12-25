#!/usr/bin/env python3
"""Normalise raw connector responses into the canonical issue model.

The agent calls the tracker connector and saves each raw JSON response, unchanged, in
programs/<slug>/cache/<date>/raw/. Field paths come from the source's field_map in
config/sources.json, so no connector's field names are built in.

  python3 scripts/sources/connector_normalize.py --program fixture --source fixture-tracker --quarantine-unmapped
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import common  # noqa: E402
import normalize  # noqa: E402


def dig(obj, path, default=None):
    """Follow a dotted path; an empty path or a missing step gives the default."""
    if not path:
        return default
    for part in path.split("."):
        if isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        elif isinstance(obj, dict) and part in obj:
            obj = obj[part]
        else:
            return default
    return default if obj is None else obj


def normalize_one(raw, fm, phrases, status_map, source_id, pulled_at):
    history = dig(raw, fm.get("history"))
    entries = history or []
    changes = [{"at": dig(h, fm["history_at"]), "from": dig(h, fm["history_from"]), "to": dig(h, fm["history_to"])}
               for h in entries
               if not fm.get("history_field") or dig(h, fm["history_field"]) == fm.get("history_field_value", "status")]
    total = dig(raw, fm.get("history_total"))
    links = []
    for l in dig(raw, fm.get("links"), []):
        for side in ("inward", "outward"):
            other = dig(l, fm.get("link_%s_key" % side))
            if other:
                links.append(normalize.link(side, other, dig(l, fm.get("link_type_name"), ""), dig(l, fm.get("link_type_inward"), ""),
                                            dig(l, fm.get("link_type_outward"), ""), phrases))
    status = dig(raw, fm["status"])
    category = status_map.category(status, dig(raw, fm.get("status_category")))
    trans = normalize.transitions(changes, status_map)
    agrees = not trans or trans[-1]["to"] == status
    return {
        "key": dig(raw, fm["key"]), "type": dig(raw, fm["type"], ""), "title": dig(raw, fm["title"], ""),
        "team": dig(raw, fm.get("team"), ""), "epic": dig(raw, fm.get("epic"), ""), "status": status, "category": category,
        "created": common.fmt_utc(dig(raw, fm["created"])), "transitions": trans, "links": links,
        "labels": list(dig(raw, fm.get("labels"), [])),
        "fix_versions": [v["name"] if isinstance(v, dict) else v for v in dig(raw, fm.get("fix_versions"), [])],
        "source": source_id, "pulled_at": pulled_at,
        "history_complete": history is not None and agrees and (total is None or len(entries) >= total)}


def normalize_pages(pages, source, status_map, quarantine, phrases=None, pulled_at=None):
    fm = source["field_map"]
    pulled = common.fmt_utc(pulled_at or dig(pages[0], fm.get("pulled_at")) or common.utc_now())
    issues, held, total = [], [], None
    for page in pages:
        total = dig(page, fm.get("total"), total)
        for raw in (dig(page, fm.get("records"), []) if fm.get("records") else page):
            try:
                issues.append(normalize_one(raw, fm, phrases or {}, status_map, source["id"], pulled))
            except normalize.UnmappedStatus as e:
                if not quarantine:
                    raise normalize.UnmappedStatus("%s: %s" % (dig(raw, fm["key"]), e))
                held.append({"key": dig(raw, fm["key"]), "epic": dig(raw, fm.get("epic"), ""), "reason": str(e)})
    fetched = len(issues) + len(held)
    gaps = normalize.count_gap(fetched, total) + normalize.unread_link_gaps(issues)
    return issues, {"pulled_at": pulled, "source": source["id"], "reported_total": total, "fetched": fetched,
                    "quarantined": held, "gaps": gaps}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--source", required=True, help="source id in config/sources.json")
    ap.add_argument("--raw", help="a raw file or a folder of them (default: the source's file, else cache/<latest>/raw)")
    ap.add_argument("--pulled-at", help="UTC time of the pull, when the raw data does not carry it")
    ap.add_argument("--quarantine-unmapped", action="store_true",
                    help="leave out issues with an unmapped status and list them, instead of failing")
    args = ap.parse_args()
    cfg = common.load_json(common.ROOT / "config/sources.json")
    source = next((s for s in cfg["sources"] if s["id"] == args.source), None)
    if not source or "field_map" not in source:
        raise common.CheckError("source %s has no field_map in config/sources.json" % args.source)
    if args.raw:
        raw = Path(args.raw)
    elif source.get("access") == "file":
        raw = common.ROOT / source["tool_or_endpoint"]
    else:
        found = sorted(common.program_dir(args.program).glob("cache/????-??-??/raw"))
        if not found:
            raise common.CheckError("no raw responses saved under programs/%s/cache/<date>/raw" % args.program)
        raw = found[-1]
    files = sorted(raw.glob("*.json")) if raw.is_dir() else [raw]
    if not files:
        raise common.CheckError("no .json files in %s" % common.rel(raw))
    pages = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    sm = normalize.StatusMap.load()
    issues, meta = normalize_pages(pages, source, sm, args.quarantine_unmapped, cfg.get("link_phrases", {}), args.pulled_at)
    normalize.write_snapshot(args.program, issues, meta)
    sm.save()
    for c in sm.conflicts:
        print("status map conflict: " + c)


if __name__ == "__main__":
    common.run_main(main)
