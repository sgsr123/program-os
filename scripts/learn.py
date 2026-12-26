#!/usr/bin/env python3
"""Learn how you work: remember what you say, notice what you repeat, suggest what to change.

  python3 scripts/learn.py save --category preference --fact "No issue keys" --skill status-trueup --audience director
  python3 scripts/learn.py recall --skill status-trueup --program my-program --audience director
  python3 scripts/learn.py choice --program my-program --kind risk --item "aging work" --answer rejected
  python3 scripts/learn.py suggest
  python3 scripts/learn.py answer S-1a2b3c accept
  python3 scripts/learn.py forget L-001

What it learns stays in memory/private/, which git ignores. It never edits a rule, a skill or a number: an accepted
suggestion becomes a saved preference, which you can forget. A pattern needs three cases out of the last five.
The sample program does not count.
"""
import argparse
import datetime as dt
import hashlib
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402

CATEGORIES = ("correction", "decision", "preference", "state-change", "procedure")
NEED, LAST = 3, 5
RECALL = 25                     # lessons read before a skill writes; the closest and newest come first
KEEP = ("not covered", "decision", "the decision")      # S3 and S5 require these sections
QUIET_SKILLS = ("session-boot", "program-onboard")      # run at fixed moments, so they say nothing about habits
SAMPLE = "fixture"


def private(name):
    return common.PRIVATE / name


# ---------- remember ----------

def lessons(program=None):
    """[(record, file)] still in force: private, shared, then the program's own."""
    files = [private("learnings.jsonl"), common.ROOT / "memory/learnings.jsonl"]
    if program:
        files.append(common.ROOT / "programs" / program / "memory/learnings.jsonl")     # may not exist yet, when onboarding
    out = []
    for f in files:
        recs = common.read_jsonl(f)
        last = common.last_per_id([r for r in recs if r.get("id")])
        out += [(r, f) for r in [r for r in recs if not r.get("id")] + list(last) if r.get("status") != "archived"]
    return out


def save(category, fact, why="", program="", skill="", audience="", shared=False):
    """(record, file, whether it is new)"""
    f = common.ROOT / "memory/learnings.jsonl" if shared else private("learnings.jsonl")
    want = {"category": category, "fact": fact.strip(), "program": program, "skill": skill, "audience": audience}
    if not want["fact"]:
        raise common.CheckError("--fact is empty")
    for r, where in lessons():
        if where == f and all(r.get(k, "") == v for k, v in want.items()):
            return r, f, False
    rec = dict(want, date=common.fmt_utc(common.utc_now()), why=why, status="active")
    return common.append_jsonl(f, rec, "LS" if shared else "L"), f, True


def recall(skill, program, audience=""):
    def fits(r):
        return (r.get("program") or program) == program and (r.get("skill") or skill) == skill and (
            not audience or (r.get("audience") or audience) == audience)
    found, seen = [], set()
    for r in reversed([r for r, _ in lessons(program) if fits(r)]):     # of two that say the same, keep the newer
        text = re.sub(r"\W+", " ", r["fact"]).strip().lower()
        if text not in seen:
            seen.add(text)
            found.append(r)

    def closeness(r):
        return sum(bool(r.get(k)) for k in ("program", "skill", "audience")), r["category"] in ("correction", "preference"), r["date"]
    return sorted(found, key=closeness, reverse=True)


# ---------- notice ----------

def heads(text):
    return {re.sub(r"[\W\d]+", " ", h).strip().lower(): h.strip() for h in re.findall(r"^#{2,}\s+(.+)$", text, re.M)}


def edits(draft, final, key_pattern):
    """{change: (what happened, the preference it suggests)} between what was written and what the person kept."""
    a, b, out = heads(draft), heads(final), {}
    for h in a:
        if h not in b and not h.startswith(KEEP):
            out["cut " + h] = ('cut the "%s" section from' % a[h], 'Leave out the "%s" section' % a[h])
    for h in b:
        if h not in a:
            out["add " + h] = ('added a "%s" section to' % b[h], 'Add a "%s" section' % b[h])
    # A cut section takes its keys, tables and words with it. Judge the rest only on what was kept.
    draft = "".join(p for p in re.split(r"(?m)^(?=#{2,}\s)", draft) if not set(heads(p)) - set(b))
    keys = [len(set(re.findall(r"\b(?:%s)\b" % key_pattern, t))) for t in (draft, final)]
    if keys[0] >= 2 and keys[1] == 0:
        out["no keys"] = ("removed every issue key from", "Leave out issue keys; describe the item instead")
    tables = [bool(re.search(r"^\|[\s:|-]+\|\s*$", t, re.M)) for t in (draft, final)]
    if tables == [True, False]:
        out["no tables"] = ("removed the tables from", "Use sentences or bullets, not tables")
    if len(final.split()) <= 0.7 * len(draft.split()):
        out["shorter"] = ("cut at least 30% of the words from", "Write about a third less")
    return out


def note(key, text, lesson, seen, of, skill="", audience="", category="preference"):
    return {"id": "S-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:6], "key": key, "text": text, "lesson": lesson,
            "seen": seen, "of": of, "skill": skill, "audience": audience, "category": category}


def from_edits():
    pattern = common.load_json(common.ROOT / "config/sources.json").get("key_pattern") or r"[A-Z][A-Z0-9]+-\d+"
    groups, root = defaultdict(list), common.PRIVATE / "drafts"
    for d in root.glob("*/programs/*/*/*.md"):
        skill, rel = d.relative_to(root).parts[0], Path(*d.relative_to(root).parts[1:])
        final = common.ROOT / rel
        if rel.parts[1] == SAMPLE or not final.exists():
            continue
        draft = d.read_text(encoding="utf-8")
        m = re.search(r"^\W*Audience:?\W*\s*([\w-]+)", draft, re.M | re.I)
        groups[(skill, m.group(1).lower() if m else "")].append((rel.name, edits(draft, final.read_text(encoding="utf-8"), pattern)))
    out = []
    for (skill, audience), reports in groups.items():
        recent = [e for _, e in sorted(reports, key=lambda r: r[0])[-LAST:]]
        for change in sorted({c for e in recent for c in e}):
            hits = [e[change] for e in recent if change in e]
            if len(hits) >= NEED:
                did, lesson = hits[-1]
                kind = ("%s reports" % audience) if audience else "reports"
                out.append(note("edit:%s:%s:%s" % (skill, audience, change),
                                "You %s %d of the last %d %s from /%s. %s from now on?" % (did, len(hits), len(recent), kind, skill, lesson),
                                lesson + ".", len(hits), len(recent), skill, audience))
    return out


def from_choices():
    groups = defaultdict(list)
    for c in common.read_jsonl(private("choices.jsonl")):
        if c.get("program") != SAMPLE:
            groups[(c["kind"], c["item"])].append(c["answer"])
    out = []
    for (kind, item), answers in groups.items():
        recent = answers[-LAST:]
        if recent.count("rejected") >= NEED and "accepted" not in recent:
            out.append(note("choice:%s:%s" % (kind, item),
                            'You turned down %d of the last %d "%s" %s proposals. Give them one line each instead of a full entry?'
                            % (recent.count("rejected"), len(recent), item, kind),
                            'Give a proposed %s of kind "%s" one line, last in the list. Still show it.' % (kind, item),
                            recent.count("rejected"), len(recent), "raid-review" if kind == "risk" else ""))
    return out


def from_gates():
    """A gate counts once a day, by its last result, so that reruns do not make a pattern."""
    days = defaultdict(dict)
    for g in common.read_jsonl(common.ROOT / "operations/gate-results.jsonl"):
        if g.get("program") != SAMPLE and g["result"] in ("pass", "fail"):
            days[(g["skill"], g["gate"])][g["date"][:10]] = g["result"]
    out = []
    for (skill, gate), by_day in days.items():
        recent = [by_day[d] for d in sorted(by_day)][-LAST:]
        if recent.count("fail") >= NEED:
            out.append(note("gate:%s:%s" % (skill, gate),
                            'The check "%s" failed on %d of the last %d days you ran /%s. Look at it first next time?'
                            % (gate, recent.count("fail"), len(recent), skill),
                            'Start with what the check "%s" needs, and say what keeps breaking it. Do not relax the check.' % gate,
                            recent.count("fail"), len(recent), skill, category="procedure"))
    return out


def from_habits():
    weeks = defaultdict(lambda: defaultdict(list))      # weekday -> week -> skills, in order
    for u in common.read_jsonl(common.ROOT / "operations/skill-usage.jsonl"):
        if u.get("program") != SAMPLE and u["skill"] not in QUIET_SKILLS:
            when = common.parse_utc(u["date"]).astimezone()     # the person's own weekday
            weeks[when.strftime("%A")][when.isocalendar()[:2]].append(u["skill"])
    out = []
    for day, by_week in weeks.items():
        recent = [by_week[w] for w in sorted(by_week)][-LAST:]
        usual = [s for s in dict.fromkeys(s for w in recent for s in w) if sum(s in w for w in recent) >= NEED]
        together = sum(all(s in w for s in usual) for w in recent)
        if len(usual) >= 2 and together >= NEED:
            names = ", ".join("/" + s for s in usual)
            out.append(note("habit:%s:%s" % (day, "+".join(sorted(usual))),
                            "On %ss you ran %s together in %d of the last %d weeks. Offer them as one step?" % (day, names, together, len(recent)),
                            "On %ss, offer to run %s one after the other." % (day, names), together, len(recent), "session-boot", category="procedure"))
    return out


# ---------- suggest ----------

def suggestions():
    """Patterns with no answer yet, strongest first."""
    answers = {a["id"]: a for a in common.last_per_id(common.read_jsonl(private("suggestions.jsonl")))}
    today = common.utc_now().date().isoformat()

    def open_(n):
        a = answers.get(n["id"])
        return a is None or (a["answer"] == "snooze" and a.get("until", "") <= today)
    found = [n for f in (from_edits, from_choices, from_gates, from_habits) for n in f() if open_(n)]
    return sorted(found, key=lambda n: (-n["seen"] / n["of"], -n["seen"], n["key"]))


def answer(sid, what, days):
    n = next((s for s in suggestions() if s["id"] == sid), None)
    if n is None:
        raise common.CheckError("no open suggestion %s; run python3 scripts/learn.py suggest" % sid)
    now = common.utc_now()
    rec = {"id": sid, "date": common.fmt_utc(now), "key": n["key"], "text": n["text"], "answer": what,
           "until": (now.date() + dt.timedelta(days=days)).isoformat() if what == "snooze" else ""}
    ledger = private("suggestions.jsonl")
    if any(r["id"] == sid for r in common.read_jsonl(ledger)):
        rec["_supersedes"] = rec["date"]
    common.append_jsonl(ledger, rec)
    if what != "accept":
        return "%s: %s" % (sid, "will not be suggested again" if what == "reject" else "back on " + rec["until"])
    saved, f, _ = save(n["category"], n["lesson"], "accepted %s: %s" % (sid, n["text"]), "", n["skill"], n["audience"])
    return "✓ saved (%s) → %s: %s\nUndo with: python3 scripts/learn.py forget %s" % (n["category"], common.rel(f), n["lesson"], saved["id"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("save", help="remember one fact")
    s.add_argument("--category", required=True, choices=CATEGORIES)
    s.add_argument("--fact", required=True)
    for f in ("why", "program", "skill", "audience"):
        s.add_argument("--" + f, default="", help="" if f == "why" else "only for this %s (default: all)" % f)
    s.add_argument("--shared", action="store_true", help="save in memory/learnings.jsonl, which is committed and may be public")
    r = sub.add_parser("recall", help="what you have said that applies now")
    r.add_argument("--skill", required=True)
    r.add_argument("--program", required=True)
    r.add_argument("--audience", default="")
    r.add_argument("--all", action="store_true", help="every lesson that applies, not only the closest %d" % RECALL)
    f = sub.add_parser("forget", help="stop applying a saved fact")
    f.add_argument("id")
    c = sub.add_parser("choice", help="record that a proposal was accepted or turned down")
    c.add_argument("--program", required=True)
    c.add_argument("--kind", required=True, help="for example risk")
    c.add_argument("--item", required=True, help="the kind of proposal, worded the same way each time")
    c.add_argument("--answer", required=True, choices=("accepted", "rejected"))
    g = sub.add_parser("suggest", help="patterns that have no answer yet")
    g.add_argument("--limit", type=int, default=3)
    a = sub.add_parser("answer", help="answer a suggestion")
    a.add_argument("id")
    a.add_argument("what", choices=("accept", "reject", "snooze"))
    a.add_argument("--days", type=int, default=14, help="how long to snooze (default 14)")
    args = ap.parse_args()
    if args.cmd == "save":
        rec, path, new = save(args.category, args.fact, args.why, args.program, args.skill, args.audience, args.shared)
        print("%s (%s) → %s: %s" % ("✓ saved" if new else "already saved", rec["category"], common.rel(path), rec["fact"]))
    elif args.cmd == "recall":
        found = recall(args.skill, args.program, args.audience)
        for x in found if args.all else found[:RECALL]:
            print("- %s%s%s" % (x["id"] + " " if x.get("id") else "", "[for %s] " % x["audience"] if x.get("audience") else "", x["fact"]))
        if len(found) > RECALL and not args.all:
            print("%d more apply and are not shown. See them with --all, and retire old ones with forget." % (len(found) - RECALL))
        print("These never override RULES.md, a gate or a number from a script." if found else "nothing saved applies here")
    elif args.cmd == "forget":
        hit = next(((x, p) for x, p in lessons() if x.get("id") == args.id), None)
        if hit is None:
            raise common.CheckError("no saved fact %s" % args.id)
        common.append_jsonl(hit[1], dict(hit[0], status="archived", _supersedes=common.fmt_utc(common.utc_now())))
        print("forgotten: %s %s" % (args.id, hit[0]["fact"]))
    elif args.cmd == "choice":
        common.append_jsonl(private("choices.jsonl"), {"date": common.fmt_utc(common.utc_now()), "program": args.program, "kind": args.kind.strip().lower(),
                                                       "item": args.item.strip().lower(), "answer": args.answer})
        print("noted: %s %s %s" % (args.kind, args.item, args.answer))
    elif args.cmd == "suggest":
        for n in suggestions()[:args.limit] or [None]:
            print("%s %s" % (n["id"], n["text"]) if n else "no suggestions: nothing has happened three times yet, or you have answered them all")
    else:
        print(answer(args.id, args.what, args.days))


if __name__ == "__main__":
    common.run_main(main)
