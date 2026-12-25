#!/usr/bin/env python3
"""PreToolUse on Write and Edit: an existing ledger can only be appended to.

It cannot see `sed -i` or `>` in Bash. The git pre-commit hook catches those.
"""
from pathlib import Path

import hooklib


def main(event):
    import check_jsonl_append
    import common
    path = event.get("tool_input", {}).get("file_path", "")
    if not path.endswith(".jsonl") or not Path(path).exists() or (common.ROOT / ".allow-jsonl-rewrite").exists():
        return 0
    try:
        rel = Path(path).resolve().relative_to(common.ROOT.resolve()).as_posix()
    except ValueError:
        return 0        # not in this repo
    if not check_jsonl_append.is_ledger(rel):
        return 0
    return hooklib.block("%s is append-only. Use: python3 scripts/lib/common.py append %s '<json>'. To amend a record, append "
                         "one with the same id and \"_supersedes\"." % (rel, rel))


hooklib.run(main)
