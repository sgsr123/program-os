"""Shared by the Copilot hooks. They reuse the Claude hooks' rules, so there is one set of them.

Copilot reads one JSON object from stdout. Exit code 0 always: for preToolUse, any other code refuses the
tool, and an error in a hook must never lock the chat. Input shapes come from tests/data/copilot-events.json.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "claude"))
import hooklib  # noqa: E402


def run(fn):
    """fn(event) returns the object to answer with, or None for no opinion."""
    def answer(event):
        out = fn(event)
        if out:
            print(json.dumps(out, ensure_ascii=False))
        return 0
    hooklib.run(answer)
