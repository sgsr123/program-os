#!/usr/bin/env python3
"""Stop: if a status, forecast or RAID skill ran, some answer must carry the S7 grounding line."""
import json
import re

import hooklib

REASON = "Status, forecast or RAID output was given without the S7 grounding line. Add it."


def blocks(entry):
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content or [] if isinstance(b, dict)]


def patterns():
    """(skill names, a typed command, a skill file being read)"""
    import common
    skills = common.load_json(common.ROOT / "config/skills.json")["grounded_skills"]
    names = "|".join(map(re.escape, skills))
    return (skills, re.compile(r"^\s*/(%s)\b|<command-name>/?(%s)</command-name>" % (names, names)),
            re.compile(r"(^|[/\\])skills[/\\](%s)[/\\]SKILL\.md$" % names))


def main(event):
    if event.get("stop_hook_active") or not event.get("transcript_path"):
        return 0
    skills, typed, read = patterns()
    ran = grounded = False
    with open(event["transcript_path"], encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except ValueError:
                continue        # the last line may still be being written
            if not isinstance(entry, dict):
                continue
            for b in blocks(entry):
                if entry.get("type") == "assistant":
                    if b.get("type") == "text" and "📎 Program:" in b.get("text", ""):
                        grounded = True
                    if b.get("type") == "tool_use":
                        inp = b.get("input") or {}
                        ran |= b.get("name") == "Skill" and str(inp.get("skill", "")).split(":")[-1] in skills
                        ran |= b.get("name") == "Read" and bool(read.search(str(inp.get("file_path", ""))))
                elif entry.get("type") == "user" and b.get("type") == "text":
                    ran |= bool(typed.search(b.get("text", "")))
    if ran and not grounded:
        print(json.dumps({"decision": "block", "reason": REASON}))
    return 0


if __name__ == "__main__":
    hooklib.run(main)
