#!/usr/bin/env python3
"""List the marked decisions, actions and risks in a transcript or notes file, each with its source line.

  python3 scripts/meeting_extract.py fixtures/transcript.md --program fixture

Reads only marked lines:  Decision: <text>   Risk: <text>   Action: <owner> — <text> — due <YYYY-MM-DD>
It writes nothing. The meeting-debrief skill adds unmarked items and labels them as found by reading.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

LINE = re.compile(r"^[\s>*\-+\[\]xX]*\**(Decision|Action|Risk):\**\s*(.*)$", re.I)
SEPARATOR = re.compile(r"\s+[—–-]+\s+")
DUE = re.compile(r"^due:?\s+(\S+)", re.I)


def parse_action(text, people):
    parts = [p.strip() for p in SEPARATOR.split(" " + text)]
    due = ""
    if len(parts) > 1 and DUE.match(parts[-1]):
        due = DUE.match(parts.pop()).group(1).rstrip(".")
    owner, body = (parts[0], " — ".join(parts[1:])) if len(parts) > 1 else ("", parts[0])
    flags = []
    if not owner:
        flags.append("no owner")
    elif owner not in people:
        flags.append("owner not in stakeholders")
    if not due:
        flags.append("no due date")
    elif not re.match(r"^\d{4}-\d{2}-\d{2}$", due):
        flags.append("due date is not YYYY-MM-DD")
    return {"owner": owner, "text": body, "due": due, "flags": flags}


def extract(text, people):
    out = {"decisions": [], "actions": [], "risks": []}
    for n, line in enumerate(text.splitlines(), 1):
        m = LINE.match(line)
        if not m:
            continue
        kind, body = m.group(1).lower(), m.group(2).strip()
        item = parse_action(body, people) if kind == "action" else {"text": body, "flags": []}
        out[kind + "s"].append(dict(item, source_quote=line.strip(), line=n, found_by="script"))
    out["flagged"] = [a for a in out["actions"] if a["flags"]]
    return out


def known_people(program=None):
    files = [common.ROOT / "network/stakeholders.json"]
    if program:
        files.append(common.program_dir(program) / "stakeholders.json")
    return {p["name"] for f in files for p in common.load_json(f, {"people": []})["people"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--program", help="also use programs/<slug>/stakeholders.json")
    args = ap.parse_args()
    common.print_json(extract(Path(args.file).read_text(encoding="utf-8"), known_people(args.program)))


if __name__ == "__main__":
    common.run_main(main)
