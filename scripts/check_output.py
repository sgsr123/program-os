#!/usr/bin/env python3
"""Check that a status or memo file carries what every report must: grounding line, audience, Not covered.

  python3 scripts/check_output.py programs/fixture/status/2026-06-19-director.md
  python3 scripts/check_output.py --staged        staged files under programs/*/status and programs/*/memos
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

GROUNDING = re.compile(
    r"^📎 Program: \S+ \((fresh|stale)\) \| Tracker: (?:✅|⚠️) [^|]*\(\d+/\d+ issues\)[^|]* \| Code/deploy: (?:✅|⚠️ [^|]+) "
    r"\| Forecast: [^|]+ \| Memory: (?:\d+ entries|⚠️ not checked) \| Not covered: .+$", re.M)
MARK = "⚠️ CONTEXT UNVERIFIED"
REPORT = re.compile(r"^programs/[^/]+/(status|memos)/[^/]+\.md$")


def problems(text):
    out = []
    m = GROUNDING.search(text)
    if not m:
        out.append("no grounding line in the S7 form (copy it from status-pack.json)")
    if not re.search(r"^\W*Audience:?\W*\s*\w+", text, re.M | re.I):
        out.append("no \"Audience:\" line")
    section = re.search(r"^#+ .*Not covered.*\n((?:(?!#+ ).*\n?)*)", text, re.M | re.I)
    if not section:
        out.append("no \"Not covered\" section")
    elif not section.group(1).strip():
        out.append("the \"Not covered\" section is empty")
    if m and m.group(1) == "stale":
        bare = [h for h in re.findall(r"^#+ .*$", text, re.M) if MARK not in h]
        if bare:
            out.append("the charter is stale, so every heading needs \"%s\"; missing on: %s" % (MARK, "; ".join(bare[:3])))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--staged", action="store_true")
    args = ap.parse_args()
    if args.staged:
        texts = [(p, common.staged_bytes(p).decode("utf-8")) for p in common.staged_files() if REPORT.match(p)]
    elif args.files:
        texts = [(f, Path(f).read_text(encoding="utf-8")) for f in args.files]
    else:
        raise common.CheckError("name a file, or use --staged")
    bad = [(p, problem) for p, t in texts for problem in problems(t)]
    for p, problem in bad:
        print("%s: %s" % (p, problem), file=sys.stderr)
    print("check_output: %d files, %d problems" % (len(texts), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    common.run_main(main)
