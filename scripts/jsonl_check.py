#!/usr/bin/env python3
"""Check every JSONL file: a valid _schema first line, every line parses, required fields present, ids not reused.

  python3 scripts/jsonl_check.py                  every .jsonl in the repo
  python3 scripts/jsonl_check.py programs/fixture/raid.jsonl
  python3 scripts/jsonl_check.py --staged
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402


def problems(text, name):
    lines, out, seen = text.splitlines(), [], set()
    try:
        schema = json.loads(lines[0])
        kind = schema["_schema"]
        required = schema["_required"]
    except (IndexError, ValueError, KeyError, TypeError):
        return ["%s: line 1 is not a _schema line" % name]
    if kind not in common.SCHEMAS:
        return ["%s: unknown schema \"%s\"" % (name, kind)]
    want = common.FILE_SCHEMAS.get(Path(name).name)
    if want and want != kind:
        out.append("%s: has schema %s, expected %s" % (name, kind, want))
    lost = sorted(set(common.SCHEMAS[kind]["_required"]) - set(required))
    if lost:
        out.append("%s: the schema line no longer requires %s" % (name, ", ".join(lost)))
    for n, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            out.append("%s:%d does not parse" % (name, n))
            continue
        missing = [f for f in required if f not in rec]
        if missing:
            out.append("%s:%d is missing %s" % (name, n, ", ".join(missing)))
        if "_supersedes" in rec:
            try:
                common.parse_utc(rec["_supersedes"])
            except ValueError:
                out.append("%s:%d _supersedes is not a UTC time" % (name, n))
        rid = rec.get("id")
        if rid is not None:
            if rid in seen and "_supersedes" not in rec and rec.get("status") != "archived" and kind != "outbox":
                out.append("%s:%d repeats id %s without _supersedes" % (name, n, rid))
            seen.add(rid)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--staged", action="store_true")
    args = ap.parse_args()
    if args.staged:
        texts = [(p, common.staged_bytes(p).decode("utf-8")) for p in common.staged_files() if p.endswith(".jsonl")]
    else:
        files = [Path(f) for f in args.files] or [p for p in sorted(common.ROOT.rglob("*.jsonl")) if ".git" not in p.parts]
        texts = [(common.rel(p), p.read_text(encoding="utf-8")) for p in files]
    bad = [problem for p, t in texts for problem in problems(t, p)]
    for b in bad:
        print(b, file=sys.stderr)
    print("jsonl_check: %d files, %d problems" % (len(texts), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    common.run_main(main)
