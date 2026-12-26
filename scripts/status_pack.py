#!/usr/bin/env python3
"""Run every analysis for one program and write cache/<date>/status-pack.json.

  python3 scripts/status_pack.py --program fixture

Skills write prose from this file. No number in a report may come from anywhere else.
The same inputs give the same bytes, on any machine and with either agent.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import deps_graph  # noqa: E402
import evidence_check  # noqa: E402
import flow_metrics  # noqa: E402
import forecast  # noqa: E402
import freshness_check  # noqa: E402
import raid_check  # noqa: E402


def scope_facts(snap):
    epics, labels = set(snap.charter.get("in_scope_epics") or []), set(snap.charter.get("scope_labels") or [])
    held = [q for q in snap.meta["quarantined"] if not (epics or labels) or not q.get("epic") or q["epic"] in epics]
    full = sum(1 for i in snap.issues if i["history_complete"])
    union = {i["key"] for i in snap.issues}
    return {"in_scope": len(snap.issues) + len(held), "full_history": full, "read_but_out_of_scope": len(snap.all_issues) - len(snap.issues),
            "quarantined": held, "found_by": {m: len(ks) for m, ks in snap.scope_methods.items()},
            "missed_by_method_alone": {m: sorted(union - ks)[:20] for m, ks in snap.scope_methods.items() if ks and union - ks}}


def suggest_rag(pack, charter):
    """A rule, not a judgment. The writer may disagree with it, and must then say why."""
    f, committed, red, amber = pack["forecast"], pack["charter"]["committed_finish"], [], []
    if not f["p50"]:
        amber.append("no forecast is possible from the finished work so far")
    elif committed and f["p50"] > committed:
        red.append("P50 %s is after the committed %s" % (f["p50"], committed))
    elif committed and f["p85"] > committed:
        amber.append("P85 %s is after the committed %s" % (f["p85"], committed))
    if not committed:
        amber.append("the charter has no committed finish date")
    n, limit = len(pack["flow"]["aging_wip"]["items"]), charter.get("aging_wip_threshold", 3)
    if n > limit:
        amber.append("%d aging items (limit %d)" % (n, limit))
    for count, text in ((pack["evidence"]["counts"]["claimed"], "items are Done without evidence"),
                        (len(pack["dependencies"]["cycles"]), "dependency cycles"),
                        (len(pack["dependencies"]["late_edges"]), "blockers whose P85 finish is after the need-by date"),
                        (len(pack["raid"]["past_trigger"]), "RAID items past their trigger date")):
        if count:
            amber.append("%d %s" % (count, text))
    if f["stability"] == "unstable":
        amber.append("throughput is unstable")
    return {"suggested": "red" if red else ("amber" if amber else "green"), "reasons": red + amber or ["no rule fired"]}


def gaps(snap, pack):
    """(full sentences for the report, short labels for the grounding line)."""
    full, short = [], []
    for q in pack["scope"]["quarantined"]:
        full.append("%s is left out of every number: %s" % (q["key"], q["reason"]))
    if pack["scope"]["quarantined"]:
        short.append("%d quarantined" % len(pack["scope"]["quarantined"]))
    capped = len(snap.issues) - pack["scope"]["full_history"]
    if capped:
        full.append("%d of %d issues lack full history, so they are missing from throughput or cycle time" % (capped, len(snap.issues)))
        short.append("%d without full history" % capped)
    full += list(snap.meta.get("gaps", []))
    cov = pack["evidence"]["coverage"]
    for need in pack["evidence"]["definition_of_done"]:
        if cov.get(need.partition(":")[0]) != "covered":
            full.append("no source for \"%s\" was read, so it could not be checked" % need)
            short.append(need)
    detail = pack["evidence"]["coverage_detail"]
    full += list(detail.get("gaps", []))
    for k, text in (("merges_without_key", "merges name no issue key"), ("deploys_without_key", "deploys match no merge")):
        if detail.get(k):
            full.append("%d %s" % (detail[k], text))
    if pack["dependencies"]["links_outside_snapshot"]:
        full.append("linked issues that this pull did not read: " + ", ".join(pack["dependencies"]["links_outside_snapshot"][:10]))
    full.append("the forecast uses throughput only; it does not model waiting on dependencies")
    away = [s["id"] for s in common.load_json(common.ROOT / "config/sources.json")["sources"] if not s["reachable"]]
    if away:
        full.append("sources not connected: " + ", ".join(away))
        short.append("unconnected sources (%d)" % len(away))
    short.append("dependency waits")
    return full, short


def build(snap, cal):
    charter = snap.charter
    fresh = freshness_check.freshness(snap.slug)
    f = forecast.for_program(snap, cal)
    deps = deps_graph.analyse(snap.issues, snap.ledger("dependencies"), snap.pulled_at, cal)
    # compare with the report BEFORE this snapshot: a report written from this pack must not change the pack
    before = evidence_check.reported_rag(snap.program, before=snap.pulled_at.date().isoformat())
    ev = evidence_check.check(snap, cal, before["rag"], f["p85"])
    ev.pop("done_keys")
    today = snap.pulled_at.date().isoformat()
    actions = [a for a in common.active(snap.ledger("actions")) if a.get("status", "open") == "open"]
    memory = sum(1 for p in (common.PRIVATE / "learnings.jsonl", common.ROOT / "memory/learnings.jsonl", snap.program / "memory/learnings.jsonl")
                 for r in common.read_jsonl(p) if r.get("status") != "archived" and r.get("program") in ("", None, snap.slug))
    pack = {
        "program": snap.slug, "as_of": common.fmt_utc(snap.pulled_at), "input_hash": snap.hash,
        "charter": {"goal": charter.get("goal", ""), "committed_finish": (charter.get("baseline") or {}).get("committed_finish", ""),
                    "baseline": charter.get("baseline"), "audiences": charter.get("audiences", []), "freshness": fresh},
        "scope": scope_facts(snap), "flow": flow_metrics.metrics(snap.issues, snap.pulled_at, cal), "forecast": f,
        "evidence": ev, "previous_report": before, "dependencies": deps,
        "raid": raid_check.check(snap.ledger("raid"), snap.pulled_at),
        "actions": {"open": len(actions), "overdue": [a for a in actions if a.get("due") and a["due"] < today]},
        "memory_entries": memory}
    pack["rag"] = suggest_rag(pack, charter)
    pack["not_covered"], short = gaps(snap, pack)
    needs = [n.partition(":")[0] for n in ev["definition_of_done"]]
    unread = [n for n in needs if ev["coverage"].get(n) != "covered"]
    code = "✅" if not unread else ("⚠️ not read" if len(unread) == len(needs) else "⚠️ %s not read" % ", ".join(unread))
    pack["grounding_line"] = (
        "📎 Program: %s (%s) | Tracker: ✅ %s (%d/%d issues) | Code/deploy: %s | Forecast: %s | Memory: %d entries | Not covered: %s"
        % (snap.slug, "stale" if fresh["stale"] else "fresh", snap.pulled_at.strftime("%Y-%m-%d %H:%M UTC"),
           pack["scope"]["full_history"], pack["scope"]["in_scope"], code, f["id"], memory, ", ".join(short) or "nothing known"))
    return pack


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    args = ap.parse_args()
    snap = common.Snapshot(args.program)
    pack = build(snap, common.Calendar.load())
    out = snap.dir / "status-pack.json"
    common.write_json(out, pack)
    print("wrote %s" % common.rel(out))
    print(pack["grounding_line"])
    print("suggested RAG: %s (%s)" % (pack["rag"]["suggested"], "; ".join(pack["rag"]["reasons"])))


if __name__ == "__main__":
    common.run_main(main)
