#!/usr/bin/env python3
"""Dependency graph of open work: cycles, critical path, cross-team edges, blockers that will be late.

  python3 scripts/deps_graph.py --program fixture

Edges come from the issues' own links (direction already read from the link type's wording) and
from dependencies.jsonl, which also holds need_by and owner. Only edges between two open issues count.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import flow_metrics  # noqa: E402


def edges_from_links(issues):
    out = set()
    for i in issues:
        for l in i["links"]:
            if l["type"] == "blocks":
                out.add((i["key"], l["other"]) if l["direction"] == "outward" else (l["other"], i["key"]))
    return out


def find_cycles(nodes, succ):
    """One cycle per strongly connected group, plus every node that sits in such a group. Iterative DFS."""
    index, low, stack, on, groups, counter = {}, {}, [], set(), [], [0]
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(succ[root]))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            node, it = work[-1]
            step = next(it, None)
            if step is None:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    group = []
                    while True:
                        n = stack.pop()
                        on.discard(n)
                        group.append(n)
                        if n == node:
                            break
                    if len(group) > 1 or node in succ[node]:
                        groups.append(set(group))
            elif step not in index:
                index[step] = low[step] = counter[0]
                counter[0] += 1
                stack.append(step)
                on.add(step)
                work.append((step, iter(succ[step])))
            elif step in on:
                low[node] = min(low[node], index[step])
    cycles = []
    for g in groups:      # walk inside the group until a node repeats
        path, node = [], min(g)
        while node not in path:
            path.append(node)
            node = min(n for n in succ[node] if n in g)
        ring = path[path.index(node):]
        k = ring.index(min(ring))
        cycles.append(ring[k:] + ring[:k])
    return sorted(cycles), set().union(*groups) if groups else set()


def analyse(issues, register, as_of, cal):
    by_key = {i["key"]: i for i in issues}
    alias = {old: i["key"] for i in issues for old in i.get("previous_keys", [])}

    def name(k):
        return alias.get(k, k)
    opened = {k for k, i in by_key.items() if i["category"] != "done"}
    linked = {(name(a), name(b)) for a, b in edges_from_links(issues)}
    reg = {(name(r["from_issue"]), name(r["to_issue"])): r for r in common.active(register)}
    edges = sorted(e for e in linked | set(reg) if e[0] in opened and e[1] in opened)
    # an open issue that points at something this pull did not read
    outside = sorted({k for e in linked | set(reg) for k in e if k not in by_key and (e[0] in opened or e[1] in opened)})
    succ, pred = {k: [] for k in sorted(opened)}, {k: [] for k in sorted(opened)}
    for a, b in edges:
        succ[a].append(b)
        pred[b].append(a)
    cycles, in_cycle = find_cycles(sorted(opened), succ)

    everyone = flow_metrics.cycle_times(issues, cal)
    kinds = {t: flow_metrics.cycle_times([i for i in issues if i["type"] == t], cal) for t in {i["type"] for i in issues}}

    def typical(issue, p):
        return kinds[issue["type"]][p] or everyone[p]
    base, today = cal.last_complete(as_of), common.parse_utc(as_of).date()

    order, done = [], set()       # topological order of the nodes that no cycle holds up
    ready = [k for k in sorted(opened) if not pred[k]]
    while ready:
        k = ready.pop(0)
        order.append(k)
        done.add(k)
        ready += [n for n in succ[k] if n not in done and all(p in done for p in pred[n]) and n not in ready]

    best, came, offset = {}, {}, {}
    for k in order:
        i = by_key[k]
        prev = max(pred[k], key=lambda p: (best[p], p), default=None)
        best[k], came[k] = (typical(i, "p50") or 1) + (best[prev] if prev else 0), prev
        p85, start = typical(i, "p85"), common.started_at(i)
        if p85 is None or any(offset[p] is None for p in pred[k]):
            offset[k] = None
            continue
        age = cal.count(start.date(), today) if i["category"] == "in_progress" and start else 0
        offset[k] = max([offset[p] for p in pred[k]] or [0]) + max(0, p85 - age)
    path = []
    if best:
        k = max(sorted(best), key=lambda n: best[n])
        while k:
            path.insert(0, k)
            k = came[k]
    finish = {k: (cal.add(base, offset[k]).isoformat() if offset.get(k) is not None else None) for k in sorted(opened)}

    def describe(e):
        r = reg.get(e, {})
        return {"from": e[0], "to": e[1], "from_team": by_key[e[0]]["team"], "to_team": by_key[e[1]]["team"],
                "need_by": r.get("need_by", ""), "owner": r.get("owner", ""), "blocker_p85_finish": finish[e[0]],
                "on_critical_path": e in set(zip(path, path[1:])), "in_cycle": e[0] in in_cycle and e[1] in in_cycle}
    full = [describe(e) for e in edges]
    cross = [e for e in full if e["from_team"] != e["to_team"]]
    late = [e for e in full if e["need_by"] and (e["blocker_p85_finish"] is None or e["need_by"] < e["blocker_p85_finish"])]
    incomplete = [dict(e, missing=[f for f in ("owner", "need_by") if not e[f]]) for e in cross if not (e["owner"] and e["need_by"])]
    return {"as_of": common.fmt_utc(as_of), "open_issues": len(opened), "open_edges": full, "cycles": cycles,
            "critical_path": {"keys": path, "median_days": best[path[-1]] if path else 0, "p85_finish": finish[path[-1]] if path else None},
            "cross_team_edges": cross, "late_edges": late, "cross_team_incomplete": incomplete, "finish_p85": finish,
            "held_up_by_a_cycle": sorted(k for k in opened if k not in done),
            "in_register_not_in_tracker": [r["id"] for e, r in reg.items() if e not in linked], "links_outside_snapshot": outside,
            "cycle_time_basis": {t: {"p50": c["p50"], "p85": c["p85"], "n": c["n"]} for t, c in sorted(kinds.items())}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    args = ap.parse_args()
    snap = common.Snapshot(args.program)
    common.print_json(analyse(snap.issues, snap.ledger("dependencies"), snap.pulled_at, common.Calendar.load()))


if __name__ == "__main__":
    common.run_main(main)
