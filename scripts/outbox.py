#!/usr/bin/env python3
"""The queue for anything other people would see. Nothing outward runs without an approved entry.

  python3 scripts/outbox.py propose --tool Bash --target origin --summary "Push the build branch" --payload "git push origin build/program-os"
  python3 scripts/outbox.py list
  python3 scripts/outbox.py approve O-001      only after the person has said yes to this entry
  python3 scripts/outbox.py executed O-001
  python3 scripts/outbox.py reject O-001

For a shell command, --tool is Bash and --payload is the exact command: the approval covers that text only.
"""
import argparse
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

MOVES = {"approved": ("proposed",), "executed": ("approved",), "rejected": ("proposed", "approved")}


def path():
    return common.ROOT / "operations/outbox.jsonl"


def entries():
    return common.last_per_id(common.read_jsonl(path()))


def payload_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def propose(tool, target, summary, payload):
    return common.append_jsonl(path(), {
        "created": common.fmt_utc(common.utc_now()), "tool": tool, "target": target, "summary": summary,
        "payload_hash": payload_hash(payload), "status": "proposed", "approved_at": "", "executed_at": ""}, "O")


def move(entry_id, status):
    now = common.fmt_utc(common.utc_now())
    entry = next((e for e in entries() if e["id"] == entry_id), None)
    if not entry:
        raise common.CheckError("no outbox entry %s" % entry_id)
    if entry["status"] not in MOVES[status]:
        raise common.CheckError("%s is %s, so it cannot become %s" % (entry_id, entry["status"], status))
    stamp = {"approved": {"approved_at": now}, "executed": {"executed_at": now}}.get(status, {})
    return common.append_jsonl(path(), dict(entry, status=status, _supersedes=now, **stamp))


SHELL = ("Bash", "PowerShell", "bash", "powershell")       # Claude Code's names, then Copilot's. In Copilot both guards run


def approval_for(tool, command=None, minutes=30):
    """An approved, unexecuted entry for this tool from the last `minutes`. A command must match exactly."""
    now = common.utc_now()
    names = SHELL if tool in SHELL else (tool,)
    for e in entries():
        if e["status"] != "approved" or e["tool"] not in names or not e.get("approved_at"):
            continue
        age = (now - common.parse_utc(e["approved_at"])).total_seconds()
        if 0 <= age <= minutes * 60 and (command is None or e["payload_hash"] == payload_hash(command)):
            return e
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("propose")
    p.add_argument("--tool", required=True, help="exact tool name on the agent that will make the call")
    p.add_argument("--target", required=True)
    p.add_argument("--summary", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--payload", help="the exact content or command")
    g.add_argument("--payload-file")
    sub.add_parser("list")
    for name in ("approve", "executed", "reject"):
        sub.add_parser(name).add_argument("id")
    args = ap.parse_args()
    if args.cmd == "propose":
        body = args.payload if args.payload is not None else Path(args.payload_file).read_text(encoding="utf-8")
        e = propose(args.tool, args.target, args.summary, body)
    elif args.cmd == "list":
        for e in entries():
            if e["status"] in ("proposed", "approved"):
                print("%s %-8s %s -> %s: %s" % (e["id"], e["status"], e["tool"], e["target"], e["summary"]))
        return 0
    else:
        e = move(args.id, {"approve": "approved", "executed": "executed", "reject": "rejected"}[args.cmd])
    print("%s %s: %s" % (e["id"], e["status"], e["summary"]))


if __name__ == "__main__":
    common.run_main(main)
