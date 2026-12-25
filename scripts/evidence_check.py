#!/usr/bin/env python3
"""Compare what the tracker says with what the merge, deploy and acceptance records show.

  python3 scripts/evidence_check.py --program fixture
  python3 scripts/evidence_check.py --program fixture --reported-rag green --keys

Labels: done, claimed (Done, evidence missing), shipped but open, open, not covered (a source was not read).
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import flow_metrics  # noqa: E402

LABELS = ("done", "claimed", "shipped but open", "open", "not covered")
RAG = re.compile(r"^\W*RAG:?\W*\s*(green|amber|red)\b", re.I | re.M)


def parse_need(need):
    kind, _, env = need.partition(":")
    if kind not in ("merge", "deploy", "accept"):
        raise common.CheckError("definition_of_done entry \"%s\" is not checkable; use merge, deploy:<env> or accept" % need)
    return kind, env


def verdict(issue, ships, dod, coverage):
    """ships: every ship record. Evidence older than the last reopen proves the earlier attempt, not this one."""
    refs = {issue["key"]} | set(issue.get("previous_keys", []))
    since = max(common.reopens(issue), default=None)
    mine = [s for s in ships if s["ref"] in refs and (since is None or common.parse_utc(s["at"]) >= since)]
    missing, unread = [], []
    for need in dod:
        kind, env = parse_need(need)
        if any(s["kind"] == kind and (not env or s.get("env") == env) for s in mine):
            continue
        (missing if coverage.get(kind) == "covered" else unread).append(need)
    if issue["category"] == "done":
        label = "claimed" if missing else ("not covered" if unread else "done")
    else:
        label = "open" if missing or unread else "shipped but open"
    return {"key": issue["key"], "team": issue["team"], "title": issue["title"], "label": label, "missing": missing, "not_read": unread}


def coverage_for(snap, ships):
    """Which kinds of evidence were read. Without a coverage file, a kind with any record counts as read."""
    cov = {k: "covered" if any(s["kind"] == k for s in ships) else "not covered" for k in ("merge", "deploy", "accept")}
    saved = common.load_json(snap.program / "cache/ships-coverage.json", {"gaps": []})
    cov.update({k: saved[k] for k in ("merge", "deploy", "accept") if k in saved})
    return cov, saved


def reported_rag(program, before=None):
    """The RAG line in the latest status file (dated before `before`, when given)."""
    files = sorted(p for p in (program / "status").glob("????-??-??-*.md") if before is None or p.name[:10] < before)
    for p in reversed(files):
        m = RAG.search(p.read_text(encoding="utf-8"))
        if m:
            return {"rag": m.group(1).lower(), "file": p.name}
    return {"rag": None, "file": None}


def check(snap, cal, rag=None, p85=None):
    dod = snap.charter.get("definition_of_done") or []
    if not dod:
        raise common.CheckError("the charter has no definition_of_done")
    ships = snap.ledger("ships")
    cov, saved = coverage_for(snap, ships)
    by_ref = {}
    for s in ships:
        by_ref.setdefault(s["ref"], []).append(s)
    verdicts = [verdict(i, [s for k in [i["key"]] + i.get("previous_keys", []) for s in by_ref.get(k, [])], dod, cov) for i in snap.issues]
    groups = {l: [v for v in verdicts if v["label"] == l] for l in LABELS}
    aging = flow_metrics.aging_wip(snap.issues, snap.pulled_at, cal)["items"]
    limit, committed = snap.charter.get("aging_wip_threshold", 3), (snap.charter.get("baseline") or {}).get("committed_finish")
    flags = []
    if groups["claimed"]:
        flags.append({"kind": "claimed_done", "detail": "%d items are Done in the tracker with evidence missing" % len(groups["claimed"]),
                      "keys": [v["key"] for v in groups["claimed"]]})
    if rag == "green" and len(aging) > limit:
        flags.append({"kind": "green_with_aging_wip", "detail": "reported green with %d aging items (limit %d)" % (len(aging), limit),
                      "keys": [a["key"] for a in aging]})
    if rag == "green" and p85 and committed and p85 > committed:
        flags.append({"kind": "green_with_late_p85", "detail": "reported green with P85 %s after the committed %s" % (p85, committed), "keys": []})
    return {"as_of": common.fmt_utc(snap.pulled_at), "definition_of_done": dod, "coverage": cov, "coverage_detail": saved,
            "counts": {l: len(groups[l]) for l in LABELS}, "claimed": sorted(groups["claimed"], key=lambda v: v["key"]),
            "shipped_but_open": groups["shipped but open"], "not_covered": [v["key"] for v in groups["not covered"]],
            "reported_rag": rag, "watermelon_flags": flags, "done_keys": sorted(v["key"] for v in groups["done"])}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--reported-rag", choices=["green", "amber", "red"], help="default: the RAG line in the latest status file")
    ap.add_argument("--p85", help="P85 finish date (default: the last whole-program forecast in forecasts.jsonl)")
    ap.add_argument("--keys", action="store_true", help="also list every item whose Done is evidenced")
    args = ap.parse_args()
    snap = common.Snapshot(args.program)
    whole = [f for f in snap.ledger("forecasts") if f["method"] == "mc-when" and not f.get("team") and not f.get("epics")]
    p85 = args.p85 or (whole[-1]["p85"] if whole else None)
    out = check(snap, common.Calendar.load(), args.reported_rag or reported_rag(snap.program)["rag"], p85)
    if not args.keys:
        out.pop("done_keys")
    common.print_json(out)


if __name__ == "__main__":
    common.run_main(main)
