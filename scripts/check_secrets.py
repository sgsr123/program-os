#!/usr/bin/env python3
"""Flag token-shaped strings, values from .env, and absolute home-directory paths.

  python3 scripts/check_secrets.py            staged files
  python3 scripts/check_secrets.py --all      every file git tracks or would add

A finding names the file, line and kind. The matched text is never printed.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

PATTERNS = [
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{18,}"),
    ("AWS key id", r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    ("Slack token", r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}"),
    ("Atlassian token", r"\bATATT[A-Za-z0-9_=-]{20,}"),
    ("API key", r"\bsk-[A-Za-z0-9_-]{20,}"),
    ("Google API key", r"\bAIza[A-Za-z0-9_-]{30,}"),
    ("JSON web token", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\."),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("assigned secret", r"(?i)(?:token|secret|passwd|password|api_?key)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9/+_=-]{16,}[\"']"),
    ("home directory path", r"(?<![\w.])/(?:Users|home)/[A-Za-z0-9._-]+/|\b[A-Za-z]:\\+Users\\+[A-Za-z0-9._-]+"),
]
COMPILED = [(name, re.compile(p)) for name, p in PATTERNS]


def findings(text, env_values):
    """[(line number, kind)]"""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        out += [(n, name) for name, p in COMPILED if p.search(line)]
        out += [(n, "value from .env") for v in env_values if v in line]
    return out


def is_env_file(path):
    name = Path(path).name
    return (name == ".env" or name.startswith(".env.")) and name != ".env.example"


def is_private(path):
    return Path(path).as_posix().startswith("memory/private/")


def env_values():
    p = common.ROOT / ".env"
    if not p.exists():
        return []
    vals = [m.group(1).strip().strip("'\"") for m in re.finditer(r"^\s*(?:export\s+)?\w+\s*=(.*)$", p.read_text(encoding="utf-8"), re.M)]
    return [v for v in vals if len(v) >= 8 and not v.startswith("http")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    if args.all:
        listed = common.git("ls-files", "-co", "--exclude-standard", "-z").stdout.decode("utf-8").split("\0")
        files = [(p, (common.ROOT / p).read_bytes()) for p in sorted(set(listed)) if p and (common.ROOT / p).is_file()]
    else:
        files = [(p, common.staged_bytes(p)) for p in common.staged_files()]
    values, bad = env_values(), []
    for path, data in files:
        if is_env_file(path) or is_private(path):
            bad.append("%s: this file must never be committed" % path)
        if b"\0" not in data:
            bad += ["%s:%d: %s" % (path, n, kind) for n, kind in findings(data.decode("utf-8", "replace"), values)]
    for b in bad:
        print(b, file=sys.stderr)
    print("check_secrets: %d files, %d problems" % (len(files), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    common.run_main(main)
