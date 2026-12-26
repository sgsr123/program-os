#!/usr/bin/env python3
"""PreToolUse on Write and Edit: an existing ledger can only be appended to.

It cannot see `sed -i` or `>` in Bash. The git pre-commit hook catches those.
"""
from pathlib import Path

import hooklib


def refusal(path):
    """Why this file may not be edited, or None."""
    import check_jsonl_append
    import common
    if not path.endswith(".jsonl") or not Path(path).exists() or (common.ROOT / ".allow-jsonl-rewrite").exists():
        return None
    try:
        rel = Path(path).resolve().relative_to(common.ROOT.resolve()).as_posix()
    except ValueError:
        return None     # not in this repo
    if not check_jsonl_append.is_ledger(rel):
        return None
    return ("%s is append-only. Use: python3 scripts/lib/common.py append %s '<json>'. To amend a record, append "
                         "one with the same id and \"_supersedes\"." % (rel, rel))


def main(event):
    why = refusal(event.get("tool_input", {}).get("file_path", ""))
    return hooklib.block(why) if why else 0


if __name__ == "__main__":
    hooklib.run(main)
