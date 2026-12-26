#!/usr/bin/env python3
"""How often does search find the right record? Asks questions whose answers are known, and counts.

  python3 scripts/search_eval.py
  python3 scripts/search_eval.py --program my-program --questions programs/my-program/search-questions.json

The file holds {"questions": [{"group": "other words", "ask": "supplier paperwork", "expect": ["R-004"]}]}. `expect` lists the
records that answer it; any one is a hit. Write your own from things you really looked for, before you try them.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import search_index  # noqa: E402

TOP = 5


def evaluate(questions, slug):
    """Counts for word matches, for the closest in meaning, and for either: a search shows five of each."""
    groups, misses, notes = {}, [], []
    for q in questions:
        found = search_index.search(q["ask"], [slug], False, meaning=True, limit=TOP)
        notes.append(found.note)
        by_word, by_meaning = [any(d["id"] in q["expect"] for d in hits[:TOP]) for hits in (found.hits, found.near)]
        for name in (q["group"], "all"):
            g = groups.setdefault(name, {"questions": 0, "by_word": 0, "by_meaning": 0, "either": 0})
            g["questions"] += 1
            g["by_word"] += by_word
            g["by_meaning"] += by_meaning
            g["either"] += by_word or by_meaning
        if not (by_word or by_meaning):
            misses.append({"ask": q["ask"], "expect": q["expect"]})
    groups["all"] = groups.pop("all")
    return {"program": slug, "in_the_first": TOP, "note": notes[-1], "groups": groups, "missed": misses}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", default="fixture")
    ap.add_argument("--questions", default=str(common.ROOT / "fixtures/search-questions.json"))
    args = ap.parse_args()
    questions = common.load_json(Path(args.questions)).get("questions") or []
    if not questions:
        raise common.CheckError("%s holds no questions" % args.questions)
    known = {d["id"] for _, place, p in search_index.files([args.program]) for d in search_index.read(place, p).values()}
    lost = sorted({i for q in questions for i in q["expect"]} - known)
    if lost:
        raise common.CheckError("no such record in %s: %s" % (args.program, ", ".join(lost)))
    common.print_json(evaluate(questions, args.program))


if __name__ == "__main__":
    common.run_main(main)
