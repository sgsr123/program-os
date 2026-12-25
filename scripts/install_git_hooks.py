#!/usr/bin/env python3
"""Turn on the pre-commit checks for this clone. Safe to run again.

  python3 scripts/install_git_hooks.py
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    hook = common.ROOT / "hooks/git/pre-commit"
    if not hook.exists():
        raise common.CheckError("hooks/git/pre-commit is missing")
    os.chmod(str(hook), 0o755)
    common.git("config", "core.hooksPath", "hooks/git")
    print("git hooks: core.hooksPath = hooks/git")


if __name__ == "__main__":
    common.run_main(main)
