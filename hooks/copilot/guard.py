#!/usr/bin/env python3
"""preToolUse: ledgers only grow, and nothing outward runs without an approved outbox entry.

Copilot names a connector tool <server>-<tool>, and passes a patch as plain text. The Claude hooks also
run in Copilot, but they know neither, so without this file both cases go through.
"""
import re

import copilotlib
import guard_jsonl
import outward_guard

SHELLS = ("bash", "powershell")
PATCHED = re.compile(r"^\*\*\* (?:Update File|Delete File|Add File|Move to): (.+?)\s*$", re.M)


def edited_files(tool, args):
    if tool == "apply_patch":
        return PATCHED.findall(args if isinstance(args, str) else str((args or {}).get("input", "")))
    if tool in ("create", "edit", "str_replace_editor") and isinstance(args, dict):
        return [str(args.get("path") or "")]
    return []


def tool_writes(tool, cfg):
    if tool in cfg.get("deny_tools", {}):
        return True
    if tool in cfg.get("allow_tools", {}) or tool in cfg.get("copilot_own_tools", []):
        return False
    server, _, name = tool.rpartition("-")       # a hyphen may also be inside the tool's own name, so judge both sides
    verbs = set(cfg["write_verbs"])
    if verbs & set(outward_guard.words(server)):
        return True
    parts = outward_guard.words(name)
    return bool(parts) and parts[0] not in cfg["read_verbs"] and bool(verbs & set(parts))


def main(event):
    import common
    import outbox
    tool, args = event.get("toolName"), event.get("toolArgs")
    if not isinstance(tool, str):
        return None
    why = next(filter(None, map(guard_jsonl.refusal, edited_files(tool, args))), None)
    if not why:
        cfg = common.load_json(common.ROOT / "config/outward-tools.json")
        command = None
        if tool in SHELLS:
            command = args["command"]
            if not outward_guard.command_writes(command, tool == "powershell"):
                return None
        elif not tool_writes(tool, cfg):
            return None
        if outbox.approval_for(tool, command, cfg.get("approval_minutes", 30)):
            return None
        why = outward_guard.reason(tool, command)
    return {"permissionDecision": "deny", "permissionDecisionReason": why}


if __name__ == "__main__":
    copilotlib.run(main)
