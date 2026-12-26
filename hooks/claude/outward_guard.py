#!/usr/bin/env python3
"""PreToolUse on connector tools and Bash: nothing outward runs without an approved outbox entry.

It reads command text, so it stops mistakes, not someone hiding a command (a script file that
pushes, for example). The rule in RULES.md S6 covers those.
"""
import re
import shlex

import hooklib

OPERATORS = set(";&|()\n")
WRAPPERS = {"sudo", "command", "env", "exec", "nohup", "time", "xargs", "then", "do", "else", "!", "{"}
CURL_WRITE = re.compile(r"^(--data.*|--json.*|--form.*|--upload-file.*|--request=(?!GET|HEAD).+|-[a-zA-Z]*[dFT].*|-X(?!GET$|HEAD$).+)$")
GH_WRITE = {"pr": {"create", "merge", "comment", "review", "close", "edit", "ready", "reopen"},
            "issue": {"create", "comment", "edit", "close", "reopen", "delete", "transfer"},
            "release": {"create", "edit", "delete", "upload"}, "repo": {"create", "delete", "edit", "rename", "archive"},
            "workflow": {"run", "enable", "disable"}, "gist": {"create", "edit", "delete"}}


def words(name):
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return [w.lower() for w in re.split(r"[\s_\-]+", spaced) if w]


def tool_writes(tool, cfg):
    if tool in cfg.get("deny_tools", {}):
        return True
    if tool in cfg.get("allow_tools", {}):
        return False
    parts = words(tool.rsplit("__", 1)[-1])
    if not parts or parts[0] in cfg["read_verbs"]:
        return False
    return any(w in cfg["write_verbs"] for w in parts)


def segments(command):
    """The simple commands inside a shell line, as word lists. Raises ValueError on broken quoting."""
    lex = shlex.shlex(command.replace("\\\n", " "), posix=True, punctuation_chars=";&|()\n")
    lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
    out, cur = [], []
    for tok in lex:
        if tok and set(tok) <= OPERATORS:
            out.append(cur)
            cur = []
        else:
            cur.append(tok)
    return [s for s in out + [cur] if s]


def segment_writes(seg):
    while seg and (re.match(r"^\w+=", seg[0]) or seg[0] in WRAPPERS):
        seg = seg[1:]
    if not seg:
        return False
    prog, args = seg[0].rsplit("/", 1)[-1], seg[1:]
    if prog in ("bash", "sh", "zsh", "eval"):
        return any(command_writes(a) for a in args if not a.startswith("-"))
    if prog == "git":
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in ("-C", "-c", "--git-dir", "--work-tree") else args[1:]
        return args[:1] == ["push"]
    if prog == "curl":
        return any(CURL_WRITE.match(a) for a in args) or any(
            a in ("-X", "--request") and b.upper() not in ("GET", "HEAD") for a, b in zip(args, args[1:]))
    if prog == "gh":
        if args[:1] == ["api"]:
            method = next((b.upper() for a, b in zip(args, args[1:]) if a in ("-X", "--method")), None)
            fields = any(re.match(r"^(-f|-F|--field|--raw-field|--input|-X.+|--method=.+)", a) for a in args)
            return method not in (None, "GET") or (fields and method != "GET")
        return len(args) > 1 and args[1] in GH_WRITE.get(args[0], ())
    return False


def command_writes(command):
    hidden = [m.group(1) or m.group(2) for m in re.finditer(r"\$\(([^()]*)\)|`([^`]*)`", re.sub(r"'[^']*'", "''", command))]
    if any(command_writes(h) for h in hidden):
        return True
    try:
        return any(segment_writes(s) for s in segments(command))
    except ValueError:      # quoting we cannot read: judge the raw text, on the safe side
        return bool(re.search(r"\bgit\b[^\n;&|]*\bpush\b|\bcurl\b[^\n]*(-X\s*(POST|PUT|PATCH|DELETE)|--data)"
                              r"|\bgh\s+(pr|issue)\s+(create|merge|comment|review|edit|close)", command))


def reason(tool, command):
    return (
        "This would change something outside the repo, and no approved outbox entry covers it. Run: python3 scripts/outbox.py propose "
        "--tool %s --target <where> --summary <what> --payload <exact %s>. Show it to me. After I say yes, run outbox.py approve <id>, "
        "make this call, then outbox.py executed <id>. If the tool only reads, add its exact name to allow_tools in "
        "config/outward-tools.json." % (tool, "command" if command else "content"))


def main(event):
    import common
    import outbox
    tool = event.get("tool_name", "")
    cfg = common.load_json(common.ROOT / "config/outward-tools.json")
    command = None
    if tool == "Bash":
        command = event["tool_input"]["command"]
        if not command_writes(command):
            return 0
    elif not tool.startswith("mcp__") or not tool_writes(tool, cfg):
        return 0
    if outbox.approval_for(tool, command, cfg.get("approval_minutes", 30)):
        return 0
    return hooklib.block(reason(tool, command))


if __name__ == "__main__":
    hooklib.run(main)
