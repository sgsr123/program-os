#!/usr/bin/env python3
"""Fail if a staged JSONL file changes or drops a line that HEAD already has.

  python3 scripts/check_jsonl_append.py

Generated files are exempt: fixtures/ and programs/*/cache/.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

EXEMPT = re.compile(r"^(fixtures/|programs/[^/]+/cache/)")


def is_ledger(path):
    """path is relative to the repo root, with forward slashes."""
    return path.endswith(".jsonl") and not EXEMPT.match(path)


def is_append(old, new):
    old = old.replace(b"\r\n", b"\n")
    if old and not old.endswith(b"\n"):
        old += b"\n"
    new = new.replace(b"\r\n", b"\n")
    return (new if new.endswith(b"\n") else new + b"\n").startswith(old)


def problems():
    if common.git("rev-parse", "--verify", "-q", "HEAD", check=False).returncode:
        return []           # the first commit has nothing to preserve
    out = []
    for p in filter(is_ledger, common.staged_files("DMT")):
        old = common.git("show", "HEAD:" + p).stdout
        new = common.git("show", ":" + p, check=False)
        if new.returncode:
            out.append("%s: a ledger cannot be deleted or renamed; archive its records instead" % p)
        elif not is_append(old, new.stdout):
            out.append("%s: an existing line was changed or removed; append a record with \"_supersedes\" instead" % p)
    return out


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    bad = problems()
    for b in bad:
        print(b, file=sys.stderr)
    print("check_jsonl_append: %d problems" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    common.run_main(main)
