#!/usr/bin/env python3
"""Shared helpers: schemas, append-only JSONL, UTC time, working-day calendar, issue history.

Command line (either agent, or a person):
  python3 scripts/lib/common.py append FILE JSON [--id-prefix R]
  python3 scripts/lib/common.py show FILE
  python3 scripts/lib/common.py postflight --skill NAME --program SLUG --gates JSON --summary TEXT
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("PROGRAM_OS_ROOT") or Path(__file__).resolve().parents[2])
UTC = dt.timezone.utc
PRIVATE = ROOT / "memory" / "private"      # what is learned about one person; git ignores it
CATEGORIES = ("todo", "in_progress", "done")

# The schemas as specified. Fields that a script or skill needed later are in EXTRA_FIELDS.
SCHEMA_LINES = r'''
{"_schema": "raid", "_version": "1", "_append_only": true, "_required": ["id","type","title","owner","raised_date","status"], "_fields": {"id": "R-NNN", "type": "risk|assumption|issue|dependency", "title": "", "owner": "", "raised_date": "", "trigger": "observable event that means it is happening", "trigger_date": "date by which the trigger is expected, or empty", "due_date": "", "impact": "1-5", "likelihood": "1-5", "roam": "open|resolved|owned|accepted|mitigated", "became_issue_date": "null until it happens", "source": "url or quote", "updated": "UTC time of the last change to this item", "status": "active|archived"}}
{"_schema": "decision", "_version": "1", "_append_only": true, "_required": ["id","date","question","decision","approver"], "_fields": {"id": "D-NNN", "date": "", "question": "", "options": [], "decision": "", "driver": "", "approver": "", "contributors": [], "informed": [], "rationale": "", "source": "", "revisit_trigger": "", "status": "active|archived"}}
{"_schema": "action", "_version": "1", "_append_only": true, "_required": ["id","raised_date","owner","due","text","source_quote"], "_fields": {"id": "A-NNN", "raised_date": "", "owner": "", "due": "", "text": "", "source_quote": "the words that created it", "source_ref": "", "status": "open|done|dropped|archived", "closed_date": ""}}
{"_schema": "forecast", "_version": "1", "_append_only": true, "_required": ["id","as_of","scope_query","method","p50","p85","p95","input_hash"], "_fields": {"id": "F-NNN", "as_of": "", "program": "", "scope_query": "", "remaining_items": 0, "method": "mc-when|mc-howmany", "trials": 10000, "seed": 0, "window_days": 60, "scope_growth": false, "p50": "", "p85": "", "p95": "", "committed_date": "", "stability": "stable|unstable|unknown", "input_hash": "sha256 of the issues snapshot", "scored_date": "", "actual_date": "", "hit_p50": null, "hit_p85": null}}
{"_schema": "dependency", "_version": "1", "_append_only": true, "_required": ["id","from_issue","to_issue","link_type"], "_fields": {"id": "", "from_issue": "blocker", "to_issue": "blocked", "from_team": "", "to_team": "", "link_type": "", "need_by": "", "status": "", "source": ""}}
{"_schema": "ship", "_version": "1", "_append_only": true, "_required": ["ref","kind","at"], "_fields": {"ref": "issue key, PR or commit", "kind": "merge|deploy|accept", "at": "", "sha": "", "env": "", "source": ""}}
{"_schema": "gate-result", "_version": "1", "_append_only": true, "_required": ["date","skill","gate","result"], "_fields": {"date": "", "skill": "", "program": "", "gate": "", "result": "pass|fail|warning|skipped", "findings": 0, "notes": ""}}
{"_schema": "skill-usage", "_version": "1", "_append_only": true, "_required": ["date","skill"], "_fields": {"date": "", "skill": "", "program": "", "minutes": 0, "gate_result": "pass|fail|skipped", "notes": ""}}
{"_schema": "outbox", "_version": "1", "_append_only": true, "_required": ["id","created","tool","summary","status"], "_fields": {"id": "O-NNN", "created": "", "tool": "exact tool name", "target": "issue, page, address or channel", "summary": "what will be written", "payload_hash": "", "status": "proposed|approved|executed|rejected", "approved_at": "", "executed_at": ""}}
{"_schema": "learning", "_version": "1", "_append_only": true, "_required": ["date","category","fact"], "_fields": {"date": "", "category": "correction|decision|preference|state-change|procedure", "fact": "", "why": "", "program": "", "status": "active|archived"}}
{"_schema": "issue", "_version": "1", "_append_only": true, "_required": ["key","type","title","team","epic","status","category","created","transitions","links","source","pulled_at","history_complete"], "_fields": {"key": "", "type": "", "title": "", "team": "", "epic": "", "status": "", "category": "todo|in_progress|done", "created": "", "transitions": [], "links": [], "labels": [], "fix_versions": [], "source": "", "pulled_at": "", "history_complete": true}}
{"_schema": "failure", "_version": "1", "_append_only": true, "_required": ["date","what_happened","root_cause","prevention"], "_fields": {"date": "", "what_happened": "", "root_cause": "", "impact": "", "prevention": "", "tags": []}}
{"_schema": "feedback", "_version": "1", "_append_only": true, "_required": ["id","date","target","claim","status"], "_fields": {"id": "", "date": "", "raised_by": "", "target": "", "claim": "", "evidence": "", "proposed_change": "", "status": "open|accepted|rejected|applied"}}
{"_schema": "audit", "_version": "1", "_append_only": true, "_required": ["date","action","target","reason","by"], "_fields": {"date": "", "action": "", "target": "", "reason": "", "by": ""}}
'''
ADDED_SCHEMA_LINES = r'''
{"_schema": "session", "_version": "1", "_append_only": true, "_required": ["date","skill","summary"], "_fields": {"date": "", "skill": "or note", "summary": "where things stand; empty = unchanged", "gate_result": "pass|fail|skipped", "outputs": []}}
{"_schema": "open-work", "_version": "1", "_append_only": true, "_required": ["id","date","text","status"], "_fields": {"id": "W-NNN", "date": "when it was opened", "text": "", "skill": "", "status": "open|done", "closed_date": ""}}
{"_schema": "choice", "_version": "1", "_append_only": true, "_required": ["date","kind","item","answer"], "_fields": {"date": "", "program": "", "kind": "risk", "item": "the kind of proposal", "answer": "accepted|rejected"}}
{"_schema": "suggestion", "_version": "1", "_append_only": true, "_required": ["id","date","key","answer"], "_fields": {"id": "S-xxxxxx, from the key", "date": "", "key": "the pattern", "text": "", "answer": "accept|reject|snooze", "until": "end of a snooze"}}
'''
EXTRA_FIELDS = {
    "learning": {"id": "L-NNN, so that it can be forgotten", "skill": "empty = every skill", "audience": "empty = every audience"},
    "issue": {"previous_keys": "keys the issue had before it was moved"},
    "dependency": {"owner": "person who owns getting the blocker finished"},
    "forecast": {
        "team": "team whose throughput was sampled; empty = all teams, latest finish",
        "epics": "epics in scope; empty = whole program scope",
        "target_date": "mc-howmany only",
        "p_committed": "share of trials finished by committed_date",
        "stability_reason": "", "no_date_reason": "why a percentile has no date", "insufficient_history": False, "shared_throughput": False,
        "brier": "set when scored",
    },
}


def _build_schemas():
    out = {}
    for line in (SCHEMA_LINES + ADDED_SCHEMA_LINES).split("\n"):
        if not line:
            continue
        s = json.loads(line)
        s["_fields"].update(EXTRA_FIELDS.get(s["_schema"], {}))
        out[s["_schema"]] = s
    return out


SCHEMAS = _build_schemas()

# file name -> schema name, so a new ledger always starts with the right first line
FILE_SCHEMAS = {
    "raid.jsonl": "raid", "decisions.jsonl": "decision", "actions.jsonl": "action",
    "dependencies.jsonl": "dependency", "forecasts.jsonl": "forecast", "ships.jsonl": "ship",
    "issues.jsonl": "issue", "gate-results.jsonl": "gate-result", "skill-usage.jsonl": "skill-usage",
    "outbox.jsonl": "outbox", "learnings.jsonl": "learning", "failures.jsonl": "failure",
    "feedback.jsonl": "feedback", "audit-log.jsonl": "audit",
    "sessions.jsonl": "session", "open-work.jsonl": "open-work",
    "choices.jsonl": "choice", "suggestions.jsonl": "suggestion",
}


class CheckError(Exception):
    """A check failed. Scripts print it and exit 1."""


# ---------- JSON and JSONL ----------

def load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        if default is not None:
            return default
        raise CheckError("missing file: %s" % rel(path))
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path, text):
    """Python on Windows would write each new line as two characters, and every hash would differ."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def json_argument(text):
    """JSON given on the command line, or in a file named as @path. PowerShell can drop the quotes inside an argument."""
    try:
        return json.loads(Path(text[1:]).read_text(encoding="utf-8-sig") if text.startswith("@") else text)
    except (OSError, ValueError) as e:
        raise CheckError("this is not JSON (%s). In PowerShell, save it to a file and pass @<file> instead" % e)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def rel(path):
    try:
        return Path(path).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return Path(path).name


def dumps(record):
    return json.dumps(record, ensure_ascii=False)


def read_jsonl(path):
    """All records, without the _schema line."""
    path = Path(path)
    if not path.exists():
        return []
    out = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError as e:
            raise CheckError("%s line %d does not parse: %s" % (rel(path), i, e))
        if "_schema" not in rec:
            out.append(rec)
    return out


def last_per_id(records, key="id"):
    """The last record per id wins; first-seen order is kept."""
    out = {}
    for r in records:
        out[r[key]] = r
    return list(out.values())


def active(records, key="id"):
    return [r for r in last_per_id(records, key) if r.get("status") != "archived"]


def validate_record(record, schema_name):
    missing = [f for f in SCHEMAS[schema_name]["_required"] if f not in record]
    if missing:
        raise CheckError("%s record is missing: %s" % (schema_name, ", ".join(missing)))


def write_jsonl(path, records, schema_name):
    """Create a generated JSONL file (cache and fixtures only). Ledgers use append_jsonl."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for r in records:
        validate_record(r, schema_name)
    lines = [dumps(SCHEMAS[schema_name])] + [dumps(r) for r in records]
    write_text(path, "\n".join(lines) + "\n")


def ensure_ledger(path, schema_name=None):
    path = Path(path)
    name = schema_name or FILE_SCHEMAS[path.name]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        write_text(path, dumps(SCHEMAS[name]) + "\n")
    return name


def append_jsonl(path, record, id_prefix=None):
    """Append one record. Never touches an existing line. Returns the record."""
    path = Path(path)
    if path.name not in FILE_SCHEMAS:
        raise CheckError("no schema is known for %s" % path.name)
    name = ensure_ledger(path)
    if id_prefix and not record.get("id"):
        record = dict([("id", next_id(path, id_prefix))], **{k: v for k, v in record.items() if k != "id"})
    validate_record(record, name)
    if record.get("id"):
        seen = any(r.get("id") == record["id"] for r in read_jsonl(path))
        amend = "_supersedes" in record or record.get("status") == "archived"
        if seen and not amend and name != "outbox":
            raise CheckError("id %s exists; an amendment needs \"_supersedes\"" % record["id"])
    with open(path, "rb+") as f:
        f.seek(0, 2)
        if f.tell():
            f.seek(-1, 2)
            if f.read(1) != b"\n":
                f.write(b"\n")
        f.seek(0, 2)
        f.write((dumps(record) + "\n").encode("utf-8"))
    return record


def next_id(path, prefix):
    nums = [int(m.group(1)) for r in read_jsonl(path)
            for m in [re.match(r"^%s-(\d+)$" % re.escape(prefix), str(r.get("id", "")))] if m]
    return "%s-%03d" % (prefix, max(nums or [0]) + 1)


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------- time ----------

def utc_now():
    return dt.datetime.now(UTC).replace(microsecond=0)


def parse_utc(value):
    """Parse ISO 8601 (Z, +00:00, +0000, date only) to an aware UTC datetime."""
    if isinstance(value, dt.datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    s = str(value).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        s += "T00:00:00+00:00"
    s = re.sub(r"[zZ]$", "+00:00", s)
    s = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s)
    m = re.match(r"^(.*?\d{2}:\d{2}:\d{2})\.(\d+)(.*)$", s)
    if m:  # Python 3.9 accepts only 3 or 6 fraction digits
        s = "%s.%s%s" % (m.group(1), (m.group(2) + "000000")[:6], m.group(3))
    d = dt.datetime.fromisoformat(s)
    return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)


def fmt_utc(d):
    return parse_utc(d).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def display_time(d):
    """A stored UTC time in the display time zone from config/calendar.json."""
    name = load_json(ROOT / "config/calendar.json", {"display_timezone": "UTC"}).get("display_timezone", "UTC")
    try:
        import zoneinfo
        zone = UTC if name == "UTC" else zoneinfo.ZoneInfo(name)
    except Exception:      # no time zone data on this machine: show UTC, and say so
        name, zone = "UTC", UTC
    return parse_utc(d).astimezone(zone).strftime("%Y-%m-%d %H:%M ") + name


def parse_date(value):
    return dt.date.fromisoformat(str(value)[:10])


class Calendar:
    def __init__(self, working_days=(0, 1, 2, 3, 4), holidays=(), day_end_utc="18:00"):
        self.working_days = frozenset(working_days)
        self.holidays = frozenset(parse_date(h) for h in holidays)
        hh, mm = day_end_utc.split(":")
        self.day_end = dt.time(int(hh), int(mm))
        if not self.working_days:
            raise CheckError("the calendar has no working days")

    @classmethod
    def load(cls, path=None):
        c = load_json(path or ROOT / "config" / "calendar.json", {"working_days": [0, 1, 2, 3, 4]})
        return cls(c.get("working_days", [0, 1, 2, 3, 4]), c.get("holidays", []), c.get("day_end_utc", "18:00"))

    def is_working(self, d):
        return d.weekday() in self.working_days and d not in self.holidays

    def roll_forward(self, d):
        while not self.is_working(d):
            d += dt.timedelta(1)
        return d

    def add(self, d, n):
        """The nth working day after d (before it, when n is negative). n=0 returns d."""
        step = dt.timedelta(1 if n > 0 else -1)
        n = abs(n)
        while n:
            d += step
            if self.is_working(d):
                n -= 1
        return d

    def days(self, start, end):
        out = []
        while start <= end:
            if self.is_working(start):
                out.append(start)
            start += dt.timedelta(1)
        return out

    def count(self, start, end):
        """Working days from start to end, counting both ends."""
        return len(self.days(start, end))

    def last_complete(self, as_of):
        """The last working day that had ended by as_of."""
        as_of = parse_utc(as_of)
        d = as_of.date()
        if self.is_working(d) and as_of.time() >= self.day_end:
            return d
        return self.add(d, -1)

    def end_of(self, d):
        return dt.datetime.combine(d, self.day_end, UTC)


# ---------- issue history ----------

def truncate_issue(issue, as_of):
    """The issue as it was known at as_of, or None if it did not exist yet."""
    as_of = parse_utc(as_of)
    if parse_utc(issue["created"]) > as_of:
        return None
    trans = issue["transitions"]
    kept = [t for t in trans if parse_utc(t["at"]) <= as_of]
    if len(kept) == len(trans):
        return issue
    out = dict(issue, transitions=kept)
    last = kept[-1] if kept else None
    out["status"] = last["to"] if last else trans[0]["from"]
    out["category"] = last["to_cat"] if last else trans[0]["from_cat"]
    return out


def truncate(issues, as_of):
    return [t for t in (truncate_issue(i, as_of) for i in issues) if t is not None]


def finished_at(issue):
    """Time of the last move into done, if the issue is done now and its history shows it."""
    if issue["category"] != "done":
        return None
    moves = [t["at"] for t in issue["transitions"] if t["to_cat"] == "done" and t["from_cat"] != "done"]
    return parse_utc(moves[-1]) if moves else None


def started_at(issue):
    for t in issue["transitions"]:
        if t["to_cat"] == "in_progress":
            return parse_utc(t["at"])
    return None


def reopens(issue):
    return [parse_utc(t["at"]) for t in issue["transitions"] if t["from_cat"] == "done" and t["to_cat"] != "done"]


def percentile(values, p):
    """Nearest-rank percentile; None for an empty list."""
    if not values:
        return None
    s = sorted(values)
    return s[max(0, math.ceil(p / 100.0 * len(s) - 1e-9) - 1)]


# ---------- programs and snapshots ----------

def program_dir(slug):
    d = ROOT / "programs" / slug
    if not d.is_dir():
        raise CheckError("no such program: %s" % slug)
    return d


def programs():
    base = ROOT / "programs"
    return sorted(p.name for p in base.iterdir() if p.is_dir()) if base.is_dir() else []


def snapshot_dir(slug, date=None):
    cache = program_dir(slug) / "cache"
    found = sorted(p.parent for p in cache.glob("????-??-??/issues.jsonl"))
    if date:
        found = [p for p in found if p.name == date]
    if not found:
        raise CheckError("no issues snapshot for %s; run its source's pull command (config/sources.json)" % slug)
    return found[-1]


def select_scope(issues, charter):
    """Scope is the union of epic children, labels, and links to an in-scope epic.

    Returns (in-scope issues, {method: keys found by it}). No epics and no labels = everything.
    """
    epics = set(charter.get("in_scope_epics") or [])
    labels = set(charter.get("scope_labels") or [])
    if not epics and not labels:
        return list(issues), {}
    by = {
        "epic": {i["key"] for i in issues if i["epic"] in epics},
        "label": {i["key"] for i in issues if labels & set(i.get("labels") or [])},
        "link": {i["key"] for i in issues if any(l["other"] in epics for l in i["links"])},
    }
    union = set().union(*by.values())
    return [i for i in issues if i["key"] in union], by


class Snapshot:
    """One program's issues at one pull, with its charter."""

    def __init__(self, slug, date=None):
        self.slug = slug
        self.program = program_dir(slug)
        self.dir = snapshot_dir(slug, date)
        self.path = self.dir / "issues.jsonl"
        self.all_issues = read_jsonl(self.path)
        self.meta = load_json(self.dir / "snapshot-meta.json", {"quarantined": []})
        pulled = self.meta.get("pulled_at") or max(i["pulled_at"] for i in self.all_issues)
        self.pulled_at = parse_utc(pulled)
        self.hash = sha256_file(self.path)
        self.charter = load_json(self.program / "charter.json", {"in_scope_epics": []})
        self.issues, self.scope_methods = select_scope(self.all_issues, self.charter)

    def ledger(self, name):
        return read_jsonl(self.program / (name + ".jsonl"))


def program_now(slug):
    """'Now' for a program is its latest pull (S9); the wall clock only if it has none."""
    try:
        d = snapshot_dir(slug)
        meta = load_json(d / "snapshot-meta.json", {"pulled_at": ""})
        return parse_utc(meta["pulled_at"]) if meta.get("pulled_at") else Snapshot(slug).pulled_at
    except CheckError:
        return utc_now()


# ---------- environment and git ----------

def load_env(path=None):
    """Values from .env (never printed), under the real environment."""
    out = {}
    p = Path(path or ROOT / ".env")
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*?)\s*$", line)
            if m:
                out[m.group(1)] = m.group(2).strip("'\"")
    out.update(os.environ)
    return out


def git(*args, check=True, cwd=None):
    r = subprocess.run(["git"] + list(args), cwd=str(cwd or ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and r.returncode:
        raise CheckError("git %s failed: %s" % (args[0], r.stderr.decode("utf-8", "replace").strip()))
    return r


def staged_files(diff_filter="ACMR"):
    out = git("diff", "--cached", "--name-only", "--no-renames", "-z", "--diff-filter=" + diff_filter).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def staged_bytes(path):
    return git("show", ":" + path).stdout


def run_main(fn):
    """Run a script's main(); a CheckError prints to stderr and exits 1."""
    for stream in (sys.stdout, sys.stderr):      # Windows consoles may default to a narrow encoding
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(fn() or 0)
    except CheckError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        sys.exit(1)


def print_json(data):
    print(json.dumps(data, indent=2, ensure_ascii=False))


# ---------- command line ----------

def open_work(slug):
    return [w for w in last_per_id(read_jsonl(ROOT / "programs" / slug / "open-work.jsonl")) if w["status"] == "open"]


def last_session(slug):
    """The last session that said where things stand, or {}."""
    return next((s for s in reversed(read_jsonl(ROOT / "programs" / slug / "sessions.jsonl")) if s["summary"]), {})


def record_session(slug, skill, summary="", work=(), close=(), outputs=(), gate_result=""):
    """Add to the program's own ledgers, so that work on one program never overwrites another's place."""
    prog, now = program_dir(slug), fmt_utc(utc_now())
    waiting = {w["id"]: w for w in open_work(slug)}
    unknown = [c for c in close if c not in waiting]
    if unknown:
        raise CheckError("no open item %s in %s; the open ones are: %s" % (", ".join(unknown), slug, ", ".join(waiting) or "none"))
    append_jsonl(prog / "sessions.jsonl", {"date": now, "skill": skill, "summary": summary, "gate_result": gate_result, "outputs": [rel(o) for o in outputs]})
    for c in dict.fromkeys(close):
        append_jsonl(prog / "open-work.jsonl", dict(waiting.pop(c), status="done", closed_date=now, _supersedes=now))
    known = {w["text"] for w in waiting.values()}
    for text in dict.fromkeys(t.strip() for t in work):
        if text and text not in known:
            append_jsonl(prog / "open-work.jsonl", {"date": now, "text": text, "skill": skill, "status": "open", "closed_date": ""}, "W")
    write_json(ROOT / "operations/session-state.json", {"updated": now, "last_skill": skill, "program": slug})


def postflight(skill, program, gates, summary="", minutes=0, notes="", work=(), outputs=(), close=()):
    """One gate-results line per gate, one skill-usage line, and the session state. Keeps a private copy of each
    output as it was written, so that learn.py can see what the person changes later."""
    for out in outputs:
        out = Path(out) if Path(out).is_absolute() else ROOT / out
        if not out.is_file():
            raise CheckError("--output %s does not exist" % rel(out))
        copy = PRIVATE / "drafts" / skill / out.resolve().relative_to(ROOT.resolve())
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(out.read_bytes())
    here = (ROOT / "programs" / program).is_dir()
    unknown = set(close) - {w["id"] for w in open_work(program)}
    if unknown:
        raise CheckError("no open item %s in %s" % (", ".join(sorted(unknown)), program))
    now = fmt_utc(utc_now())
    ops = ROOT / "operations"
    for gate, value in gates.items():
        value = value if isinstance(value, dict) else {"result": value}
        if value.get("result") not in ("pass", "fail", "warning", "skipped"):
            raise CheckError("gate %s: result must be pass, fail, warning or skipped" % gate)
        append_jsonl(ops / "gate-results.jsonl", {
            "date": now, "skill": skill, "program": program, "gate": gate, "result": value["result"],
            "findings": value.get("findings", 0), "notes": value.get("notes", "")})
    results = [v["result"] if isinstance(v, dict) else v for v in gates.values()]
    overall = "fail" if "fail" in results else ("skipped" if results and set(results) == {"skipped"} else "pass")
    append_jsonl(ops / "skill-usage.jsonl", {"date": now, "skill": skill, "program": program,
                                             "minutes": minutes, "gate_result": overall, "notes": notes})
    if here:
        record_session(program, skill, summary, work, close, outputs, overall)
    else:       # not onboarded yet, so it has no folder of its own
        write_json(ops / "session-state.json", {"updated": now, "last_skill": skill, "program": program, "summary": summary, "open_work": list(work)})
    return overall


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("append", help="append one record to a ledger")
    a.add_argument("file")
    a.add_argument("json", help="the record, or @<file> that holds it")
    a.add_argument("--id-prefix", help="give the record the next free id, for example R")
    s = sub.add_parser("show", help="print the last record per id, archived ones left out")
    s.add_argument("file")
    p = sub.add_parser("postflight", help="record a skill run")
    p.add_argument("--skill", required=True)
    p.add_argument("--program", required=True)
    p.add_argument("--gates", required=True, help='{"gate": "pass"} or {"gate": {"result": "fail", "findings": 2, "notes": ""}}, or @<file>')
    p.add_argument("--summary", default="", help="where things stand; empty keeps the last one")
    p.add_argument("--minutes", type=int, default=0)
    p.add_argument("--notes", default="")
    p.add_argument("--open-work", action="append", default=[], help="something left to do; repeat for more")
    p.add_argument("--close", action="append", default=[], metavar="W-NNN", help="an open item that is finished; repeat for more")
    p.add_argument("--output", action="append", default=[], help="the file the skill wrote; repeat for more")
    args = ap.parse_args()
    if args.cmd == "append":
        path = Path(args.file)
        path = path if path.is_absolute() else ROOT / path
        print(dumps(append_jsonl(path, json_argument(args.json), args.id_prefix)))
    elif args.cmd == "show":
        path = Path(args.file)
        records = read_jsonl(path if path.is_absolute() else ROOT / path)
        for r in (active(records) if records and "id" in records[0] else records):
            print(dumps(r))
    else:
        print("gates: " + postflight(args.skill, args.program, json_argument(args.gates), args.summary,
                                     args.minutes, args.notes, args.open_work, args.output, args.close))
        if (ROOT / "programs" / args.program).is_dir():
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            try:
                import knowledge
                b = knowledge.build(args.program)
                for k in b.kept:
                    print("your edit of a generated page was kept in knowledge/%s" % k)
            except Exception as e:      # the run itself is already recorded
                print("the knowledge pages were not updated: %s" % e, file=sys.stderr)


if __name__ == "__main__":
    run_main(main)
