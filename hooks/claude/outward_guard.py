#!/usr/bin/env python3
"""PreToolUse on connector tools, Bash and PowerShell: nothing outward runs without an approved outbox entry.

It reads command text, so it stops mistakes, not someone hiding a command (a script file that
pushes, for example). The rule in RULES.md S6 covers those.
"""
import re
import shlex

import hooklib

OPERATORS = set(";&|(){}\n")
WRAPPERS = {"sudo", "command", "env", "exec", "nohup", "time", "xargs", "then", "do", "else", "!", "{"}
CURL_WRITE = re.compile(r"^(--data.*|--json.*|--form.*|--upload-file.*|--request=(?!GET|HEAD).+|-[a-zA-Z]*[dFT].*|-X(?!GET$|HEAD$).+)$")
WEB = {"invoke-restmethod", "irm", "invoke-webrequest", "iwr"}
WEB_OPTION = re.compile(r"-(uri|me|b|h|o\w*f|inf|use)", re.I)      # tells PowerShell's own curl from the real one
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


def segments(command, powershell=False):
    """The simple commands inside a shell line, as word lists. Raises ValueError on broken quoting."""
    escape = "`" if powershell else "\\"
    lex = shlex.shlex(command.replace(escape + "\n", " "), posix=True, punctuation_chars=";&|()\n" + "{}" * powershell)
    lex.escape = escape
    lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
    out, cur = [], []
    for tok in lex:
        if tok and set(tok) <= OPERATORS:
            out.append(cur)
            cur = []
        else:
            cur.append(tok)
    return [s for s in out + [cur] if s]


def web_writes(args):
    """Invoke-RestMethod and Invoke-WebRequest. PowerShell accepts any clear start of an option's name."""
    method, body = None, False
    for a, after in zip(args, args[1:] + [""]):
        name, _, value = a.lower().partition(":")
        if len(name) > 2 and ("-method".startswith(name) or "-custommethod".startswith(name)):
            method = (value or after).upper()
        body = body or len(name) > 2 and any(o.startswith(name) for o in ("-body", "-infile", "-form"))
    return method not in ("GET", "HEAD") if method else body


def segment_writes(seg, powershell=False):
    if powershell and seg and seg[0].startswith("$"):       # $r = git ...
        seg = seg[2:] if seg[1:2] == ["="] else [seg[0].partition("=")[2]] + seg[1:]
    while seg and (re.match(r"^\w+=", seg[0]) or seg[0] in WRAPPERS):
        seg = seg[1:]
    if not seg:
        return False
    prog, args = re.sub(r"\.(exe|cmd|bat)$", "", re.split(r"[\\/]", seg[0])[-1].lower()), seg[1:]
    if prog in ("bash", "sh", "zsh", "eval"):
        return any(command_writes(a) for a in args if not a.startswith("-"))
    if prog in ("powershell", "pwsh"):
        at = next((n for n, a in enumerate(args, 1) if len(a) > 1 and "-command".startswith(a.lower())), None)
        return command_writes(" ".join(args[at:] if at else [a for a in args if a[0] != "-"]), True)
    if prog in ("iex", "invoke-expression", "cmd"):
        return command_writes(" ".join(a for a in args if a[:1] not in ("-", "/")), True)
    if prog in ("start-process", "saps", "start", "wsl"):       # the program may follow other options
        rest = " ".join(a for a in args if a[:1] != "-").replace(",", " ").split()
        return any(segment_writes(rest[n:], powershell) for n in range(len(rest)))
    if prog == "send-mailmessage":
        return True
    if prog in WEB or powershell and prog in ("curl", "wget") and any(WEB_OPTION.match(a) for a in args):
        return web_writes(args)
    if prog == "git":
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in ("-C", "-c", "--git-dir", "--work-tree") else args[1:]
        return bool(args) and args[0].lower() == "push"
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


def command_writes(command, powershell=False):
    inside = r"\$\(([^()]*)\)" + ("" if powershell else r"|`([^`]*)`")
    hidden = [next(filter(None, m.groups()), "") for m in re.finditer(inside, re.sub(r"'[^']*'", "''", command))]
    if any(command_writes(h, powershell) for h in hidden):
        return True
    try:
        return any(segment_writes(s, powershell) for s in segments(command, powershell))
    except ValueError:      # quoting we cannot read: judge the raw text, on the safe side
        return bool(re.search(r"\bgit\b[^\n;&|]*\bpush\b|\bcurl\b[^\n]*(-X\s*(POST|PUT|PATCH|DELETE)|--data)"
                              r"|\bgh(\.exe)?\s+(pr|issue)\s+(create|merge|comment|review|edit|close)|-Method[\s:]+(POST|PUT|PATCH|DELETE)", command, re.I))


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
    if tool in ("Bash", "PowerShell"):
        command = event["tool_input"]["command"]
        if not command_writes(command, tool == "PowerShell"):
            return 0
    elif not tool.startswith("mcp__") or not tool_writes(tool, cfg):
        return 0
    if outbox.approval_for(tool, command, cfg.get("approval_minutes", 30)):
        return 0
    return hooklib.block(reason(tool, command))


if __name__ == "__main__":
    hooklib.run(main)
