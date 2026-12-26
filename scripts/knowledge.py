#!/usr/bin/env python3
"""What each program knows, kept between sessions: readable pages, a search, and a place to stop and pick up again.

  python3 scripts/knowledge.py build --program my-program          rebuild its pages (every skill run does this)
  python3 scripts/knowledge.py search "sandbox quota"              every program, or one with --program
  python3 scripts/knowledge.py note --program my-program --summary "Stopped at the vendor question" --open-work "Call the vendor"
  python3 scripts/knowledge.py check --program my-program          links resolve and every page has a type

The pages in programs/<slug>/knowledge/ follow the Open Knowledge Format 0.3: Markdown with a short header, one page per
risk and decision, linked to each other. They are written from the ledgers, which stay the record. Your own pages go in
knowledge/notes/ and are never touched. If you edit a generated page, your version is moved there before a rebuild.
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import program_types  # noqa: E402

OKF, MAKER = "0.3", "program-os/1.0"
OWN_KEYS = ("type", "title", "description", "tags", "status", "stale_after", "sources", "generated", "x-content", "okf_version")
SHOWN, LOG_ENTRIES, ROWS = 10, 100, 60
SAMPLE = "fixture"
LEDGERS = ("raid", "decisions", "actions", "dependencies", "open-work", "sessions")
PAGES = ("status", "memos", "knowledge/notes")


# ---------- pages ----------

def one_line(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def md(value):
    """Text from a tracker, a meeting or a person, made safe to put inside a page."""
    text = one_line(value).replace("&", "&amp;")
    for a, b in (("<", "&lt;"), ("[", "&#91;"), ("]", "&#93;"), ("|", "&#124;"), ("`", "&#96;")):
        text = text.replace(a, b)
    return text


def split(text):
    """({key: raw lines}, body). A header value may run over several lines."""
    m = re.match(r"---\n(.*?)\n?---\n", text, re.S)
    if not m:
        return {}, text
    head, key = {}, None
    for line in m.group(1).split("\n"):
        k = re.match(r"([\w-]+):", line)
        if k:
            key = k.group(1)
            head[key] = line
        elif key:
            head[key] += "\n" + line
    return head, text[m.end():]


def value(head, key):
    raw = head.get(key, "").partition(":")[2].strip()
    try:
        return json.loads(raw)
    except ValueError:
        return raw.strip("'\"")


def digest(head, body):
    own = "\n".join(head[k] for k in OWN_KEYS if k in head and k not in ("generated", "x-content"))
    return hashlib.sha256((own + "\n" + body).encode("utf-8")).hexdigest()[:16]


class Bundle:
    def __init__(self, slug):
        self.slug, self.program = slug, common.program_dir(slug)
        self.root, self.now = self.program / "knowledge", common.fmt_utc(common.utc_now())
        self.written, self.kept, self.linkable = 0, [], {}

    def link(self, text, page):
        """Escaped text in which the id of any record that has a page becomes a link."""
        up = "../" if "/" in page else ""

        def one(m):
            target = self.linkable.get(m.group(0))
            return "[%s](%s%s)" % (m.group(0), up, target) if target and target != page else m.group(0)
        return re.sub(r"\b[RD]-\d+\b", one, md(text))

    def keep(self, path, text):
        """A person changed this generated page. Move their version to notes/ before it is rebuilt."""
        stem = path.relative_to(self.root).with_suffix("").as_posix().replace("/", "-")
        note = self.root / "notes" / ("%s-edited-%s.md" % (stem, hashlib.sha256(text.encode("utf-8")).hexdigest()[:6]))
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("---\ntype: \"Note\"\ntitle: %s\ndescription: %s\n---\n%s" % (
            json.dumps("Your edit of " + stem), json.dumps("Your version of a generated page, kept on " + self.now[:10]), split(text)[1]), encoding="utf-8")
        self.kept.append(note.relative_to(self.root).as_posix())

    def put(self, name, fields, body):
        """Write one page if its content changed. Header keys that this script does not write, such as `verified`, stay."""
        path = self.root / name
        old_text = path.read_text(encoding="utf-8") if path.exists() else ""
        old, old_body = split(old_text)
        head = {k: "%s: %s" % (k, json.dumps(v, ensure_ascii=False)) for k, v in fields.items() if v}
        new_hash = digest(head, body)
        if old_text and value(old, "x-content") == new_hash == digest(old, old_body):
            return
        if old_text and value(old, "x-content") != digest(old, old_body):
            self.keep(path, old_text)
        head["generated"] = "generated: " + json.dumps({"by": MAKER, "at": self.now})
        head["x-content"] = 'x-content: "%s"' % new_hash
        head.update({k: v for k, v in old.items() if k not in OWN_KEYS})
        self.save(path, "---\n" + "\n".join(head.values()) + "\n---\n" + body)

    def plain(self, name, body):
        """A page with no header (log.md, and index.md below the top). Its last line holds the hash."""
        path, mark = self.root / name, "<!-- program-os %s -->\n"
        new = body + mark % hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        if old == new:
            return
        m = re.search(r"<!-- program-os (\w+) -->\n\Z", old)
        if old and not (m and m.group(1) == hashlib.sha256(old[:m.start()].encode("utf-8")).hexdigest()[:16]):
            self.keep(path, old)
        self.save(path, new)

    def save(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.written += 1


def bullets(pairs):
    return "".join("- **%s:** %s\n" % (k, v) for k, v in pairs if v)


def table(head, rows):
    if not rows:
        return ""
    more = "\n%d more rows are in the source.\n" % (len(rows) - ROWS) if len(rows) > ROWS else ""
    return "| %s |\n|%s\n" % (" | ".join(head), "---|" * len(head)) + "".join("| %s |\n" % " | ".join(r) for r in rows[:ROWS]) + more


def source(b, name, modified=""):
    """Named, not linked: OKF pages may not depend on files outside their folder."""
    out = {"id": re.sub(r"\W+", "-", name.split(",")[0].rsplit("/", 1)[-1].split(".")[0]), "resource": "programs/%s/%s" % (b.slug, name)}
    return dict(out, last_modified=modified) if modified else out


def record_pages(b):
    ledgers = {n: common.last_per_id(common.read_jsonl(b.program / (n + ".jsonl"))) for n in ("raid", "decisions", "actions")}
    b.linkable = {r["id"]: "%s/%s.md" % (d, r["id"]) for n, d in (("raid", "risks"), ("decisions", "decisions")) for r in ledgers[n]
                  if re.fullmatch(r"[RD]-\d+", r["id"])}
    mentions = {}
    for records in ledgers.values():
        for r in records:
            for other in set(re.findall(r"\b[RD]-\d+\b", " ".join(str(v) for k, v in r.items() if k != "id"))) - {r["id"]}:
                mentions.setdefault(other, set()).add(r["id"])

    def related(r, page):
        ids = sorted(mentions.get(r["id"], ()))
        return "\n# Mentioned by\n\n" + "".join("- %s\n" % b.link(i, page) for i in ids) if ids else ""
    for r in ledgers["raid"]:
        page = b.linkable.get(r["id"])
        if page:
            gone, state = r.get("status") == "archived", r.get("roam") or "open"
            b.put(page, {"type": "Risk" if r["type"] == "risk" else r["type"].capitalize(), "title": "%s %s" % (r["id"], one_line(r["title"])),
                         "description": "%s, owner %s" % (state, one_line(r.get("owner")) or "NOBODY"), "tags": [r["type"], state],
                         "status": "deprecated" if gone else "", "sources": [source(b, "raid.jsonl, " + r["id"], r.get("updated") or r["raised_date"])]},
                  "\n" + b.link(r["title"], page) + "\n\n" + bullets([
                      ("State", md(state)), ("Owner", md(r.get("owner")) or "nobody"), ("Impact and likelihood", "%s and %s of 5" % (r["impact"], r["likelihood"])
                                                                                       if r.get("impact") and r.get("likelihood") else ""),
                      ("Trigger", b.link(r.get("trigger"), page)), ("Trigger expected by", md(r.get("trigger_date"))), ("Due", md(r.get("due_date"))),
                      ("Became an issue", md(r.get("became_issue_date"))), ("Raised", md(r["raised_date"])), ("Source", b.link(r.get("source"), page))]) + related(r, page))
    for r in ledgers["decisions"]:
        page = b.linkable.get(r["id"])
        if page:
            b.put(page, {"type": "Decision", "title": "%s %s" % (r["id"], one_line(r["decision"])), "description": "%s, approved by %s: %s" % (
                r["date"], one_line(r["approver"]) or "NOBODY", one_line(r["question"])), "status": "deprecated" if r.get("status") == "archived" else "",
                "sources": [source(b, "decisions.jsonl, " + r["id"], r["date"])]},
                  "\n" + b.link(r["decision"], page) + "\n\n" + bullets([
                      ("Question", b.link(r["question"], page)), ("Date", md(r["date"])), ("Approver", md(r["approver"]) or "nobody"), ("Why", b.link(r.get("rationale"), page)),
                      ("Options", b.link("; ".join(str(o) for o in r.get("options") or []), page)), ("Look again when", b.link(r.get("revisit_trigger"), page)),
                      ("Source", b.link(r.get("source"), page))]) + related(r, page))
    return ledgers


def type_answers(charter):
    """What was answered, and ruled out, for this kind of program."""
    known = common.load_json(common.ROOT / "config/program-types.json", {}).get("types", {})
    asked = {x["id"]: x.get("ask") or x["title"] for t in known.values() for x in t["questions"] + t["risks"]}
    out = ""
    for title, field in (("Answers for this kind of program", "type_answers"), ("Usual risks ruled out", "ruled_out")):
        rows = program_types.given(charter, field)
        if rows:
            out += "\n# %s\n\n" % title + "".join("- **%s** %s\n" % (md(asked.get(i, i)), md(text)) for i, text in rows.items())
    return out


def program_pages(b, ledgers):
    charter = common.load_json(b.program / "charter.json", {})
    if charter:
        base, fresh = charter.get("baseline") or {}, charter.get("_freshness") or {}
        stale = ""
        if fresh.get("last_reviewed"):
            stale = (common.parse_date(fresh["last_reviewed"]) + dt.timedelta(days=int(fresh.get("stale_after_days") or 14))).isoformat()
        b.put("program.md", {"type": "Program", "title": b.slug, "description": one_line(charter.get("goal")) or "No goal is written down", "stale_after": stale,
                             "sources": [source(b, "charter.json", fresh.get("last_reviewed", ""))]},
              "\n" + md(charter.get("goal")) + "\n\n# Outcomes\n\n" + ("".join("- %s\n" % md(o) for o in charter.get("outcomes") or []) or "None written down.\n")
              + "\n# Scope and commitment\n\n" + bullets([
                  ("Kind of program", md(", ".join(charter.get("types") or []))),
                  ("Teams", md(", ".join(charter.get("teams") or []))), ("Audiences", md(", ".join(charter.get("audiences") or []))),
                  ("Done means", md(", ".join(charter.get("definition_of_done") or []))), ("Tracker query", md(charter.get("scope_query"))),
                  ("Committed finish", md(base.get("committed_finish"))), ("Baseline", "%s items on %s" % (base.get("scope_count"), base.get("date")) if base.get("date") else "")])
              + type_answers(charter))
    people = common.load_json(b.program / "stakeholders.json", {"people": []}).get("people", [])
    if people:
        b.put("people.md", {"type": "Reference", "title": "People and who decides what", "description": "%d people" % len(people), "sources": [source(b, "stakeholders.json")]},
              "\n" + table(["Name", "Role", "May decide"], [[md(p.get(k)) for k in ("name", "role", "decision_rights")] for p in people]))
    work, sessions = common.open_work(b.slug), common.read_jsonl(b.program / "sessions.jsonl")
    actions = [a for a in ledgers["actions"] if a.get("status", "open") == "open"]
    if work or sessions or actions:
        last = common.last_session(b.slug)
        b.put("open-work.md", {"type": "Open Work", "title": "Where we left off", "description": "%d open items, %d open actions" % (len(work), len(actions)),
                               "sources": [source(b, n) for n in ("sessions.jsonl", "open-work.jsonl", "actions.jsonl")]},
              "\n%s\n" % (b.link(last["summary"], "open-work.md") + " (%s)" % last["date"][:10] if last.get("summary") else "No session is recorded yet.")
              + "\n# Open items\n\n" + ("".join("- %s %s (since %s)\n" % (w["id"], b.link(w["text"], "open-work.md"), w["date"][:10]) for w in work) or "None recorded.\n")
              + "\n# Open actions\n\n" + (table(["Id", "Owner", "Due", "Action"], [[md(a["id"]), md(a["owner"]) or "nobody", md(a["due"]), b.link(a["text"], "open-work.md")]
                                                                                  for a in sorted(actions, key=lambda a: a["due"] or "9999")]) or "None recorded.\n"))
    learned = [r for r in common.read_jsonl(b.program / "memory/learnings.jsonl") if r.get("status") != "archived"]
    failed = common.read_jsonl(b.program / "memory/failures.jsonl")
    if learned or failed:
        b.put("lessons.md", {"type": "Reference", "title": "Lessons and failures", "description": "%d lessons, %d failures" % (len(learned), len(failed)),
                             "sources": [source(b, "memory/" + n) for n in ("learnings.jsonl", "failures.jsonl")]},
              "\n# Lessons\n\n" + ("".join("- %s\n" % b.link(r["fact"], "lessons.md") for r in reversed(learned)) or "None recorded.\n")
              + "\n# Failures\n\n" + ("".join("- %s: %s **Prevention:** %s\n" % (md(r["date"]), b.link(r["what_happened"], "lessons.md"), b.link(r["prevention"], "lessons.md"))
                                             for r in reversed(failed)) or "None recorded.\n"))
    if sessions:
        days = {}
        for x in reversed(sessions[-LOG_ENTRIES:]):
            days.setdefault(x["date"][:10], []).append("* **%s**: %s\n" % (md(x["skill"]), b.link(x["summary"], "log.md") or "no summary"))
        older = "\n%d older sessions are in sessions.jsonl.\n" % (len(sessions) - LOG_ENTRIES) if len(sessions) > LOG_ENTRIES else ""
        b.plain("log.md", "# Session log\n" + "".join("\n## %s\n\n%s" % (d, "".join(rows)) for d, rows in days.items()) + older)


def cache_pages(b):
    """Pages from files that are not in git. If the file is gone, the last page stays, with its date."""
    try:
        pack = common.load_json(common.snapshot_dir(b.slug) / "status-pack.json", {})
    except common.CheckError:
        pack = {}
    if pack:
        f, rag = pack["forecast"], pack["rag"]
        b.put("status.md", {"type": "Program Status", "title": "Last computed status", "description": "As of %s, suggested RAG %s" % (pack["as_of"][:10], rag["suggested"]),
                            "sources": [source(b, "cache/%s/status-pack.json" % pack["as_of"][:10], pack["as_of"])]},
              "\nThis is a record of the last run, not the status now. For the status, run `/status-trueup`.\n\n" + bullets([
                  ("As of", pack["as_of"]), ("Suggested RAG", "%s (%s)" % (rag["suggested"], md("; ".join(rag["reasons"])))), ("Items left", str(f.get("remaining_items", ""))),
                  ("Forecast %s" % (f.get("id") or ""), "P50 %s, P85 %s, P95 %s, %s" % (f.get("p50"), f.get("p85"), f.get("p95"), f.get("stability"))),
                  ("Committed", md(f.get("committed_date"))), ("Not covered", md("; ".join(pack["not_covered"])))]))
    m = common.load_json(b.program / "cache/system-map.json", {})
    if m:
        d = m.get("diagram_check") or {}
        b.put("system-map.md", {"type": "System Map", "title": "What the code is made of", "description": "%d components, %d dependencies" % (len(m["components"]), len(m["edges"])),
                                "sources": [source(b, "cache/system-map.json", m["as_of"])]},
              "\n" + table(["Component", "Owner", "Tracker team"], [[md(c["id"]), md(c["owner"]) or "none", md(c["tracker_team"]) or "unknown"] for c in m["components"]])
              + "\n# Dependencies\n\n" + (table(["From", "To", "Seen at", "Tracker"], [[md(e["from"]), md(e["to"]), md(e["evidence"][0]), md(e["tracker"])] for e in m["edges"]]) or "None found.\n")
              + ("\n# Where the diagram disagrees\n\n" + bullets([(k.replace("_", " ").capitalize(), str(len(d[k]))) for k in ("only_in_diagram", "reversed", "only_in_code")]) if d else "")
              + "\n# Not covered\n\n" + "".join("- %s\n" % md(n) for n in m["not_covered"]))


def concepts(root):
    """[(path below the root, header, body)] for each page that has a type, in path order."""
    out = []
    for p in sorted(root.rglob("*.md")):
        name = p.relative_to(root).as_posix()
        if p.name not in ("index.md", "log.md") and not p.is_symlink() and not any(x.startswith(".") for x in name.split("/")):
            out.append((name,) + split(p.read_text(encoding="utf-8", errors="replace")))
    return out


def index_pages(b):
    found = [(n, h) for n, h, _ in concepts(b.root) if value(h, "type")]

    def entry(n, h, inside=""):
        text = md(value(h, "description"))
        return "* [%s](%s)%s\n" % (md(value(h, "title")) or n, n[len(inside):].replace(" ", "%20"), " - " + text if text else "")

    def newest(rows):
        return sorted(rows, key=lambda r: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", r[0])], reverse=True)
    live = [(n, h) for n, h in found if value(h, "status") != "deprecated"]
    top = [r for r in live if "/" not in r[0]]
    order = ["program.md", "open-work.md", "status.md", "people.md", "system-map.md", "lessons.md"]
    parts = [("This program", sorted(top, key=lambda r: (order.index(r[0]) if r[0] in order else 99, r[0])), "")]
    for folder, title in (("risks/", "Risks and issues"), ("decisions/", "Decisions"), ("notes/", "Your notes")):
        rows = newest([r for r in found if r[0].startswith(folder)])
        now = [r for r in rows if r in live]
        if folder == "risks/":
            now = [r for r in now if "resolved" not in (value(r[1], "tags") or [])]
        if rows:
            b.plain(folder + "index.md", "# %s\n\n%s" % (title, "".join(entry(n, h, folder) for n, h in rows)))
            parts.append((title, now, folder))
    parts.append(("Retired", newest([r for r in found if r not in live]), ""))
    body = "\nThe ledgers beside this folder are the record. Search them all with `python3 scripts/knowledge.py search \"<words>\" --program %s`.\n" % b.slug
    for title, rows, folder in parts:
        if rows or folder:
            body += "\n# %s\n\n%s" % (title, "".join(entry(n, h) for n, h in rows[:SHOWN]))
            if folder:
                body += "* [All of them](%sindex.md) - %d listed above\n" % (folder, min(len(rows), SHOWN))
            elif len(rows) > SHOWN:
                body += "\n%d more are in the folder lists.\n" % (len(rows) - SHOWN)
    reports = sorted(p for d in ("status", "memos") for p in (b.program / d).glob("*.md"))
    if reports:
        latest = sorted(reports, key=lambda p: p.name, reverse=True)[:SHOWN]
        body += "\n# Latest reports\n\n" + "".join("* [%s](../%s/%s)\n" % (md(p.stem), p.parent.name, p.name.replace(" ", "%20")) for p in latest)
    if (b.root / "log.md").exists():
        body += "\n# History\n\n* [Session log](log.md)\n"
    goal = one_line(common.load_json(b.program / "charter.json", {}).get("goal"))
    b.put("index.md", {"okf_version": OKF, "title": b.slug, "description": "What is known about %s%s" % (b.slug, ": " + goal if goal else "")}, body)


def build(slug):
    b = Bundle(slug)
    ledgers = record_pages(b)
    program_pages(b, ledgers)
    cache_pages(b)
    index_pages(b)
    return b


def check(slug):
    root, out = common.program_dir(slug) / "knowledge", []
    if not (root / "index.md").exists():
        return ["knowledge/index.md does not exist; run knowledge.py build"]
    for name, head, _ in concepts(root):
        if not value(head, "type"):
            out.append("%s has no type, so no reader will count it as a page" % name)
    for p in sorted(root.rglob("*.md")):
        for target in re.findall(r"\]\(([^)\s]+)\)", p.read_text(encoding="utf-8", errors="replace")):
            path = target.split("#")[0].replace("%20", " ")
            if re.match(r"[a-z][a-z0-9+.-]*:", target, re.I) or not path:
                continue
            full = (root / path[1:] if path.startswith("/") else p.parent / path)
            if not full.resolve().exists():
                out.append("%s links to %s, which does not exist" % (p.relative_to(root).as_posix(), target))
    return out


# ---------- search ----------

def words(text):
    out = []
    for w in re.findall(r"[^\W_]+-\d+|[^\W_]+", text.lower()):
        out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def record_doc(path, r, label=""):
    main = next((one_line(r[k]) for k in ("title", "decision", "text", "fact", "what_happened", "summary") if r.get(k)), "")
    rest = " ".join(one_line(v) for k, v in r.items() if isinstance(v, (str, list)) and v and v != r.get("id") and not k.startswith("_")
                    and k not in ("status", "roam", "type", "skill", "program", "updated", "date", "category", "gate_result", "outputs"))
    state = ", ".join(x for x in (r.get("type") or r.get("category") or "", "archived" if r.get("status") == "archived" else r.get("roam") or r.get("status") or "",
                                  (r.get("updated") or r.get("date") or r.get("raised_date") or "")[:10]) if x)
    return {"where": "%s %s" % (common.rel(path), r.get("id") or label), "id": r.get("id", ""), "state": state, "text": main + ". " + rest, "main": main}


def documents(slugs, everywhere):
    """(documents, {place: how many records}) for the programs named, and the lessons that apply to them."""
    docs, places = [], Counter()

    def ledger(path, keep=lambda r: True):
        recs = common.read_jsonl(path)
        recs = common.last_per_id([r for r in recs if r.get("id")]) + [r for r in recs if not r.get("id")]
        found = [record_doc(path, r, (r.get("date") or "")[:10]) for r in recs if keep(r)]
        places[path.stem] += len(found)
        docs.extend(found)
    for slug in slugs:
        prog = common.program_dir(slug)
        for name in LEDGERS + ("memory/learnings", "memory/failures"):
            ledger(prog / (name + ".jsonl"))
        for name in ("charter.json", "stakeholders.json"):
            if (prog / name).exists():
                data = common.load_json(prog / name)
                places[name.split(".")[0]] += 1
                docs.append({"where": common.rel(prog / name), "id": "", "state": "", "main": "", "text": re.sub(r'[{}"\[\]]+', " ", json.dumps(data, ensure_ascii=False))})
        for d in PAGES:
            places[d.split("/")[-1]] += 0
            for p in sorted((prog / d).glob("*.md")):
                places[d.split("/")[-1]] += 1
                text = split(p.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n"))
                offset = len(p.read_text(encoding="utf-8", errors="replace").split("\n")) - len(text[1].split("\n"))
                start, lines = 0, text[1].split("\n")
                cuts = [0] + [n for n, l in enumerate(lines) if n and re.match(r"#{1,4} ", l)] + [len(lines)]
                for start, end in zip(cuts, cuts[1:]):
                    part = "\n".join(lines[start:end])
                    if part.strip():
                        docs.append({"where": "%s:%d" % (common.rel(p), start + offset + 1), "id": "", "state": "", "main": lines[start].lstrip("# "), "text": part})
    for path in (common.PRIVATE / "learnings.jsonl", common.ROOT / "memory/learnings.jsonl", common.ROOT / "memory/failures.jsonl"):
        ledger(path, lambda r: everywhere or (r.get("program") or slugs[0]) in slugs)
    return docs, places


def search(query, slugs, everywhere):
    """(hits, places): BM25, with the main line of a record counted twice and an exact id first."""
    docs, places = documents(slugs, everywhere)
    want = list(dict.fromkeys(words(query)))
    if not want:
        raise common.CheckError("give at least one word to search for")
    bags = [Counter(words(d["text"]) + words(d["main"]) + words(d["id"])) for d in docs]
    sizes = [sum(b.values()) for b in bags]
    mean, hits = (sum(sizes) / len(sizes) or 1) if sizes else 1, []
    idf = {w: math.log(1 + (len(docs) - n + 0.5) / (n + 0.5)) for w in want for n in [sum(w in b for b in bags)]}
    for d, bag, size in zip(docs, bags, sizes):
        score = sum(idf[w] * bag[w] * 2.2 / (bag[w] + 1.2 * (0.25 + 0.75 * size / mean)) for w in want if bag[w])
        if score:
            hits.append((score + 100 * (d["id"].lower() in want), d))
    return [d for _, d in sorted(hits, key=lambda h: (-h[0], h[1]["where"]))], places


def snippet(text, want):
    text = one_line(text)
    at = next((m.start() for m in re.finditer(r"[^\W_]+-\d+|[^\W_]+", text) if words(m.group(0))[0] in want), 0)
    start = max(0, at - 60)
    return ("…" if start else "") + text[start:start + 180] + ("…" if start + 180 < len(text) else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in (("build", "rebuild a program's pages"), ("check", "check a program's pages"), ("note", "save where you are, without a skill run")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--program", required=True)
        if name == "note":
            p.add_argument("--summary", default="", help="where things stand; empty keeps the last one")
            p.add_argument("--open-work", action="append", default=[], help="something left to do; repeat for more")
            p.add_argument("--close", action="append", default=[], metavar="W-NNN", help="an open item that is finished")
    s = sub.add_parser("search", help="find records, reports and lessons")
    s.add_argument("query")
    s.add_argument("--program", help="only this program (default: all but the sample)")
    s.add_argument("--limit", type=int, default=8)
    args = ap.parse_args()
    if args.cmd == "search":
        slugs = [args.program] if args.program else [p for p in common.programs() if p != SAMPLE]
        hits, places = search(args.query, slugs, not args.program) if slugs else ([], {})
        looked = ", ".join("%s (%d record%s)" % (k, n, "" if n == 1 else "s") for k, n in sorted(places.items()))
        if not hits:
            print('no match for "%s" in %s: %s\nThe trackers, mail and chat were not searched.' % (args.query, ", ".join(slugs) or "any program (there is none yet)", looked))
            return 0
        print('%d of %d matches for "%s". Open the source before you rely on one.' % (min(args.limit, len(hits)), len(hits), args.query))
        for d in hits[:args.limit]:
            print("- %s%s: %s" % (d["where"], " [%s]" % d["state"] if d["state"] else "", snippet(d["text"], words(args.query))))
        return 0
    if args.cmd == "check":
        bad = check(args.program)
        for x in bad:
            print(x, file=sys.stderr)
        print("knowledge: %d problems" % len(bad))
        return 1 if bad else 0
    if args.cmd == "note":
        if not (args.summary or args.open_work or args.close):
            raise common.CheckError("give a --summary, an --open-work item or a --close")
        common.record_session(args.program, "note", args.summary, args.open_work, args.close)
    b = build(args.program)
    print("%s: %d written" % (common.rel(b.root), b.written))
    for k in b.kept:
        print("your edit of a generated page was kept in knowledge/%s" % k)
    return 0


if __name__ == "__main__":
    common.run_main(main)
