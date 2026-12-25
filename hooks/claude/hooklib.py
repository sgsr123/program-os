"""Shared by the Claude Code hooks. Every hook fails open: its own errors never lock the session."""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts/lib"))
sys.path.insert(0, str(REPO / "scripts"))


def run(fn):
    """fn(event) returns an exit code (0 allows, 2 blocks). Anything unexpected allows."""
    code = 0
    try:
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
        event = json.loads(sys.stdin.read())
        if isinstance(event, dict):
            code = 2 if fn(event) == 2 else 0
    except Exception as e:
        print("hook error, allowed: %s: %s" % (type(e).__name__, e), file=sys.stderr)
    sys.exit(code)


def block(reason):
    print(reason, file=sys.stderr)
    return 2
