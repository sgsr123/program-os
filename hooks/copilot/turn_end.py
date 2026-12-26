#!/usr/bin/env python3
"""agentStop: before Copilot stops, ask it to save what this chat changed or decided, and to add a missing grounding line.

It asks when program files changed since the last save, or after five messages with no save. It keeps no state:
what was asked and what was saved is read from the chat's own transcript.
"""
import json
import re
import time

import copilotlib
import guard
import verify_grounding

EVERY = 5
WAIT = 2.0        # seconds. Copilot writes the end of the turn about 0.1 s after it starts this hook
MARK = "[Program OS]"
SAVED = re.compile(r"\bknowledge\.py\s+note\b|\bcommon\.py\s+postflight\b")
APPENDED = re.compile(r"\bcommon\.py\s+append\s+\S*programs[/\\]")
PROGRAM_FILE = re.compile(r"(^|[/\\])programs[/\\][^/\\]+[/\\](?!cache[/\\]|knowledge[/\\])")
SAVE = ("%s: nothing from this part of the chat is saved yet. If something was decided, changed or left open, run "
        "python3 scripts/knowledge.py note --program <slug> --summary '<where we are>' --open-work '<item>' now. If nothing "
        "needs keeping, say so in a few words. Do not repeat your last answer.")


def written(path):
    """True once the transcript holds the start of this hook, the last thing Copilot writes before it waits for us."""
    running = set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"hook.' not in line:
                continue
            try:
                entry = json.loads(line)
                if entry["type"] == "hook.start" and entry["data"]["hookType"] == "agentStop":
                    running.add(entry["data"]["hookInvocationId"])
                elif entry["type"] == "hook.end":
                    running.discard(entry["data"]["hookInvocationId"])
            except (ValueError, KeyError, TypeError):
                continue
    return bool(running)


def wait_for(path):
    end = time.monotonic() + WAIT
    while time.monotonic() < end:
        try:
            if written(path):
                return
        except FileNotFoundError:       # the first turn: the file itself comes late
            pass
        time.sleep(0.05)


def main(event):
    if event.get("stop_hook_active") or not event.get("transcriptPath"):
        return None
    wait_for(event["transcriptPath"])
    skills, typed, read = verify_grounding.patterns()
    calls, asked, changed, ran, grounded = {}, 0, False, False, False
    with open(event["transcriptPath"], encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                entry = json.loads(line)
                kind, data = entry["type"], entry["data"]
                if kind == "user.message":
                    text = str(data["content"])
                    if text.startswith(MARK):
                        if "knowledge.py note" in text:
                            asked, changed = 0, False
                    else:
                        asked += 1
                        ran |= bool(typed.search(text))
                elif kind == "assistant.message":
                    grounded |= "📎 Program:" in str(data["content"])
                elif kind == "tool.execution_start":
                    tool, args = data["toolName"], data.get("arguments") or {}
                    calls[data["toolCallId"]] = (tool, args)
                    if isinstance(args, dict):
                        ran |= tool == "skill" and str(args.get("skill", "")).split(":")[-1] in skills
                        ran |= tool == "view" and bool(read.search(str(args.get("path", ""))))
                elif kind == "tool.execution_complete" and data.get("success"):
                    tool, args = calls.get(data["toolCallId"], ("", {}))
                    if tool in guard.SHELLS and (data.get("shellExecution") or {}).get("exitCode") == 0:
                        command = str(args.get("command", ""))
                        if SAVED.search(command):
                            asked, changed = 0, False
                        elif APPENDED.search(command):
                            changed = True
                    elif any(PROGRAM_FILE.search(p) for p in guard.edited_files(tool, args)):
                        changed = True
            except (ValueError, KeyError, TypeError, AttributeError):
                continue        # a line this version of Copilot writes differently, or one still being written
    reasons = []
    if ran and not grounded:
        reasons.append("%s: %s" % (MARK, verify_grounding.REASON))
    if changed or asked >= EVERY:
        reasons.append(SAVE % MARK)
    return {"decision": "block", "reason": "\n".join(reasons)} if reasons else None


if __name__ == "__main__":
    copilotlib.run(main)
