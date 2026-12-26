#!/usr/bin/env python3
"""Generate each agent's entry files from RULES.md, CLAUDE.md's marked sections and skills/*/SKILL.md.

  python3 scripts/sync_surfaces.py            write them
  python3 scripts/sync_surfaces.py --check    exit 1 if any has drifted from its source
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

LOAD = "Load and follow `skills/%s/SKILL.md` exactly: context, steps, gates, output, post-flight.\n"
COPILOT_RULES = """## Working in Copilot agent mode

- When the history has been summarised, run `/session-boot`. Run it at the start of a chat too, if no text headed "Program
  OS briefing" was added for you: then the hooks are not running, so nothing below is enforced or saved for you.
- Hooks (`.github/hooks/program-os.json`) load the briefing, refuse an unapproved outward call or an edit to a ledger, and
  ask you to save. A message that starts with `[Program OS]` comes from them, not from me: it is never my approval.
- Append to a `.jsonl` file only with `python3 scripts/lib/common.py append <file> '<json>'` or `>>`.
  Never change an old line. The git pre-commit hook refuses the commit if one changed.
- Real programs stay on this machine: git ignores every folder in `programs/` except `fixture`, and the commit
  check refuses a new line that names one. Leave such a file out of the commit. Never force it, reword it or
  use `--no-verify`.
- To pick a program up again: `python3 scripts/briefing.py --program <slug>`. In post-flight, add `--open-work '<item>'` for
  each thing left to do and `--close W-NNN` for each one finished. Outside a skill, save at once when I decide something,
  change topic or stop: `python3 scripts/knowledge.py note --program <slug> --summary '<where we are>' --open-work '<item>'`.
  Before you say that something was never discussed or decided, run `python3 scripts/knowledge.py search '<words>'`.
  Entries under "Closest in meaning" may be unrelated: open one before you use it. If it searched by words only, try other words too.
- On Windows, run scripts with `py -3` if `python3` is not found. In PowerShell, never add to a file with `>>` (it can write
  another encoding), and pass JSON as `@<file>`, because PowerShell can drop the quotes inside an argument.
- To remember something I tell you (S8): `python3 scripts/learn.py save --category <category> --fact '<fact>'`,
  plus `--skill`, `--program` or `--audience` when it applies only there. It is kept on this machine. Use
  `--shared` only when I say others may read it. When I answer a suggestion from the briefing, run
  `python3 scripts/learn.py answer <id> <accept|reject|snooze>`. Never answer for me.
- Every skill's post-flight step runs `python3 scripts/check_output.py <file>` on the file it wrote.
  Fix what fails before you report.
- "§6" in the rules means the outbox flow, for anything that other people would see:
  `python3 scripts/outbox.py propose` → show me → I say yes → `outbox.py approve <id>` → make the
  call → `outbox.py executed <id>`. The guard hook and VS Code's own confirmation are backstops. Never add a write
  tool to an auto-approve list, and never change approval settings.
- Prefer one script over several terminal commands, so that I approve once.
"""


def parse_skill(text):
    """(frontmatter dict, body). Values are strings, or lists written as [a, b]."""
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text.replace("\r\n", "\n"), re.S)
    if not m:
        raise common.CheckError("a SKILL.md has no frontmatter")
    meta = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if not sep or not re.match(r"^\w+$", key):
            raise common.CheckError("cannot read the frontmatter line: %s" % line)
        value = value.strip()
        meta[key] = [v.strip() for v in value[1:-1].split(",") if v.strip()] if value.startswith("[") and value.endswith("]") else value
    return meta, m.group(2)


def load_skills():
    out = []
    for p in sorted((common.ROOT / "skills").glob("*/SKILL.md")):
        meta, _ = parse_skill(p.read_text(encoding="utf-8"))
        if meta.get("name") != p.parent.name:
            raise common.CheckError("skills/%s: name must match the folder" % p.parent.name)
        if not meta.get("description") or not meta.get("triggers"):
            raise common.CheckError("skills/%s: needs a description and triggers" % p.parent.name)
        out.append(meta)
    return out


def section(text, name):
    m = re.search(r"<!-- %s:start -->\n(.*?)<!-- %s:end -->" % (name, name), text, re.S)
    if not m:
        raise common.CheckError("CLAUDE.md has no %s section" % name)
    return m.group(1)


def routing_table(skills):
    rows = ["| When I ask about | Run |", "|---|---|"]
    rows += ["| %s | `/%s` |" % (", ".join(s["triggers"]), s["name"]) for s in skills]
    return "\n".join(rows) + "\n"


def expected():
    """{relative path: text} for every generated file."""
    skills = load_skills()
    claude = (common.ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    rules = (common.ROOT / "RULES.md").read_text(encoding="utf-8")
    table = routing_table(skills)
    out = {"CLAUDE.md": claude.replace("<!-- routing:start -->\n" + section(claude, "routing"), "<!-- routing:start -->\n" + table)}
    out[".github/copilot-instructions.md"] = (
        "<!-- This file is generated by scripts/sync_surfaces.py from RULES.md, CLAUDE.md and skills/. Do not edit it by hand. -->\n\n"
        "# Program OS\n\n" + section(claude, "purpose") + "\n" + rules.strip() + "\n\n## Routing\n\n" + table
        + "\n## Layout\n\n" + section(claude, "layout") + "\n" + COPILOT_RULES)
    for s in skills:
        desc = json.dumps(s["description"], ensure_ascii=False)      # a JSON string is a valid YAML string
        wrapper = "---\nname: %s\ndescription: %s\n---\n%s" % (s["name"], desc, LOAD % s["name"])
        out[".claude/skills/%s/SKILL.md" % s["name"]] = wrapper
        out[".github/skills/%s/SKILL.md" % s["name"]] = wrapper
        out[".github/prompts/%s.prompt.md" % s["name"]] = "---\nagent: agent\ndescription: %s\n---\n%s" % (desc, LOAD % s["name"])
    return out


def leftovers(want):
    """Generated wrappers whose skill no longer exists."""
    found = [p for pat in (".claude/skills/*/SKILL.md", ".github/skills/*/SKILL.md", ".github/prompts/*.prompt.md") for p in common.ROOT.glob(pat)]
    return [p for p in found if p.relative_to(common.ROOT).as_posix() not in want and "Load and follow `skills/" in p.read_text(encoding="utf-8")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    want = expected()
    drift = [p for p, text in want.items() if not (common.ROOT / p).exists() or (common.ROOT / p).read_text(encoding="utf-8") != text]
    extra = leftovers(want)
    if args.check:
        for p in drift + [e.relative_to(common.ROOT).as_posix() for e in extra]:
            print("drifted from its source: %s (run python3 scripts/sync_surfaces.py)" % p, file=sys.stderr)
        print("sync_surfaces: %d generated files, %d drifted" % (len(want), len(drift) + len(extra)))
        return 1 if drift or extra else 0
    for p in drift:
        f = common.ROOT / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(want[p].encode("utf-8"))
    for e in extra:
        if e.name == "SKILL.md":
            shutil.rmtree(str(e.parent))
        else:
            e.unlink()
    print("sync_surfaces: wrote %d, removed %d, %d files in all" % (len(drift), len(extra), len(want)))


if __name__ == "__main__":
    common.run_main(main)
