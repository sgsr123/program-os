#!/usr/bin/env python3
"""Kinds of program: what to ask at the start, which risks are usual, and what done should mean.

  python3 scripts/program_types.py list
  python3 scripts/program_types.py ask --types migration,compliance
  python3 scripts/program_types.py check --program my-program      what nobody has answered or considered yet

The charter holds `types`, `type_answers` {question id: answer} and `ruled_out` {risk id, or done.<need>: reason}.
A usual risk counts as considered when a RAID record names its id in `source`, or when `ruled_out` gives a reason.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

ID = re.compile(r"[a-z][a-z-]*\.[a-z0-9-]+")


def merged(names):
    """One list of questions, risks and done-entries for these types, in the order they were named."""
    known = common.load_json(common.ROOT / "config/program-types.json")["types"]
    for n in names:
        if n not in known:
            raise common.CheckError("unknown program type \"%s\"; choose from %s, or add it to config/program-types.json" % (n, ", ".join(known)))
    chosen = [known[n] for n in dict.fromkeys(names)]
    return {"types": list(dict.fromkeys(names)), "definition_of_done": list(dict.fromkeys(d for t in chosen for d in t["definition_of_done"])),
            "done_notes": [t["done_note"] for t in chosen], "questions": [q for t in chosen for q in t["questions"]],
            "risks": [r for t in chosen for r in t["risks"]]}


def given(charter, field):
    """Only entries that hold real text: an empty reason is not a reason."""
    return {k: str(v).strip() for k, v in (charter.get(field) or {}).items() if str(v or "").strip()}


def check(slug):
    prog = common.program_dir(slug)
    charter = common.load_json(prog / "charter.json")
    want = merged(charter.get("types") or [])
    answers, out = given(charter, "type_answers"), given(charter, "ruled_out")
    logged = {}
    for r in common.last_per_id(common.read_jsonl(prog / "raid.jsonl")):
        for i in ID.findall(str(r.get("source") or "")):
            logged.setdefault(i, r["id"])
    ids = [r["id"] for r in want["risks"]]
    result = {"program": slug, "types": want["types"],
              "questions_unanswered": [q for q in want["questions"] if q["id"] not in answers],
              "risks_not_considered": [r for r in want["risks"] if r["id"] not in logged and r["id"] not in out],
              "risks_in_log": {i: logged[i] for i in ids if i in logged},
              "risks_ruled_out": {i: out[i] for i in ids if i in out and i not in logged},
              "done_narrower_by": [d for d in want["definition_of_done"] if d not in (charter.get("definition_of_done") or []) and "done." + d not in out]}
    if not want["types"]:
        result["note"] = "The charter names no type, so no usual risks were checked. Add `types` to the charter, or say so under Not covered."
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("ask").add_argument("--types", required=True, help="one or more, separated by commas")
    sub.add_parser("check").add_argument("--program", required=True)
    args = ap.parse_args()
    if args.cmd == "list":
        types = common.load_json(common.ROOT / "config/program-types.json")["types"]
        common.print_json([{"type": n, "when": t["when"]} for n, t in types.items()])
    elif args.cmd == "ask":
        common.print_json(merged([t.strip() for t in args.types.split(",") if t.strip()]))
    else:
        common.print_json(check(args.program))


if __name__ == "__main__":
    common.run_main(main)
