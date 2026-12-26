"""Search over everything a program has written down. The files are the record; the index is a copy that can be thrown away.

`read` turns one file into entries. `scan` searches by reading every file. `search` keeps the entries in SQLite
(.index/search.sqlite), brings that copy up to date first, and gives the same answers in the same order. If the index cannot
be used, `search` reads the files and says why. Each entry has a stable key and a mark of its content, so only what changed
is written again.

With a local model (embeddings.py), `search` also lists the entries closest in meaning. That list is kept apart: something is
always closest, even when nothing is related. An embedding belongs to a text, not to an entry, so moved text keeps its own.
"""
import array
import hashlib
import heapq
import json
import math
import os
import re
import sqlite3
import time
from collections import Counter
from operator import mul
from pathlib import Path

import common
import embeddings

LEDGERS = ("raid", "decisions", "actions", "dependencies", "open-work", "sessions")
LESSONS = ("learnings", "failures")
PAGES = ("status", "memos", "knowledge/notes")
KINDS = {"decisions": "decision", "actions": "action", "dependencies": "dependency", "open-work": "work", "sessions": "session", "learnings": "lesson",
         "failures": "failure", "status": "report", "memos": "memo", "notes": "note", "charter": "charter", "stakeholders": "people"}
FIELDS = ("where", "id", "state", "main", "text", "kind", "owner", "due", "open", "scope", "place", "old")
WAIT = 5.0                      # seconds to wait for the other agent
RACE = 2_000_000_000            # nanoseconds. A file changed this close to when we looked is read again, not trusted
TEXT = 1500                     # characters of an entry that are embedded: about what the model can read
BATCH = 32
PATIENCE = 3.0                  # seconds one search spends on embedding new text before it answers
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (version TEXT);
CREATE TABLE IF NOT EXISTS file (path TEXT PRIMARY KEY, slug TEXT, signature TEXT, sha TEXT, seen INTEGER);
CREATE TABLE IF NOT EXISTS entry (n INTEGER PRIMARY KEY, path TEXT NOT NULL, key TEXT NOT NULL, mark TEXT NOT NULL, size INTEGER DEFAULT 0, say TEXT,
  "where" TEXT, id TEXT, state TEXT, main TEXT, text TEXT, kind TEXT, owner TEXT, due TEXT, open INTEGER, scope TEXT, place TEXT, old INTEGER, UNIQUE (path, key));
CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5 (tokens, tokenize = "unicode61 remove_diacritics 0 tokenchars '-'");
CREATE INDEX IF NOT EXISTS entry_say ON entry (say);
CREATE TABLE IF NOT EXISTS vector (say TEXT PRIMARY KEY, model TEXT, v BLOB)
"""


class Sync:
    def __init__(self):
        self.written = self.removed = 0
        self.rebuilt = False


class Found:
    """hits, places {name: entries looked at}, older (matches in superseded versions, not shown), problem (why the index was not used),
    near (closest in meaning, best first), note (what meaning search could not do)"""

    def __init__(self, hits, places, older, problem=""):
        self.hits, self.places, self.older, self.problem, self.near, self.note = hits, places, older, problem, [], ""


# ---------- reading the files ----------

def one_line(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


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


def words(text):
    out = []
    for w in re.findall(r"[^\W_]+-\d+|[^\W_]+", text.lower()):
        out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def files(slugs):
    """[(slug, place, path)]. The slug is empty for lessons that all programs share."""
    out = []
    for slug in slugs:
        prog = common.program_dir(slug)
        out += [(slug, n, prog / (n + ".jsonl")) for n in LEDGERS] + [(slug, n, prog / "memory" / (n + ".jsonl")) for n in LESSONS]
        out += [(slug, n, prog / (n + ".json")) for n in ("charter", "stakeholders")]
        out += [(slug, d.split("/")[-1], p) for d in PAGES for p in sorted((prog / d).glob("*.md"))]
    shared = common.ROOT / "memory"
    out += [("", "learnings", shared / "private/learnings.jsonl")] + [("", n, shared / (n + ".jsonl")) for n in LESSONS]
    return [f for f in out if f[2].is_file()]


def is_open(place, r):
    if place == "raid":
        return r.get("status") != "archived" and r.get("roam") != "resolved"
    return place in ("actions", "dependencies", "open-work") and r.get("status", "open") == "open"


def record(place, path, r, label, old=False):
    main = next((one_line(r[k]) for k in ("title", "decision", "text", "fact", "what_happened", "summary") if r.get(k)), "")
    rest = " ".join(one_line(v) for k, v in r.items() if isinstance(v, (str, list)) and v and v != r.get("id") and not k.startswith("_")
                    and k not in ("status", "roam", "type", "skill", "program", "updated", "date", "category", "gate_result", "outputs"))
    state = [r.get("type") or r.get("category") or "", "archived" if r.get("status") == "archived" else r.get("roam") or r.get("status") or "",
             str(r.get("updated") or r.get("date") or r.get("raised_date") or "")[:10], "superseded" if old else ""]
    return {"where": "%s %s" % (common.rel(path), r.get("id") or label), "id": r.get("id") or "", "state": ", ".join(x for x in state if x), "text": main + ". " + rest,
            "main": main, "kind": r.get("type") or "risk" if place == "raid" else KINDS[place], "owner": one_line(r["owner"]) if "owner" in r else None,
            "due": str(r.get("due_date") or r.get("due") or r.get("need_by") or "")[:10], "open": int(not old and is_open(place, r)),
            "scope": r.get("program") or "", "place": place, "old": int(old)}


def plain(place, where, main, text):
    return {"where": where, "id": "", "state": "", "text": text, "main": main, "kind": KINDS[place], "owner": None, "due": "", "open": 0,
            "scope": "", "place": place, "old": 0}


def read(place, path):
    """{key: entry} for one file."""
    out = {}
    if path.suffix == ".jsonl":
        seen, records = Counter(), common.read_jsonl(path)
        last = {r["id"]: n for n, r in enumerate(records) if r.get("id")}
        for n, r in enumerate(records):
            i = r.get("id")
            seen[i] += 1
            old = bool(i) and last[i] != n
            key = "#%d" % n if not i else "%s@%d" % (i, seen[i]) if old else str(i)
            out[key] = record(place, path, r, str(r.get("date") or "")[:10], old)
    elif path.suffix == ".json":
        out["#0"] = plain(place, common.rel(path), "", re.sub(r'[{}"\[\]]+', " ", json.dumps(common.load_json(path), ensure_ascii=False)))
    else:
        whole = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        lines = split(whole)[1].split("\n")
        above, seen = len(whole.split("\n")) - len(lines), Counter()
        cuts = [0] + [n for n, l in enumerate(lines) if n and re.match(r"#{1,4} ", l)] + [len(lines)]
        for start, end in zip(cuts, cuts[1:]):
            text, title = "\n".join(lines[start:end]), lines[start].lstrip("# ")
            if text.strip():
                seen[title] += 1
                out["%s#%d" % (title, seen[title])] = plain(place, "%s:%d" % (common.rel(path), above + start + 1), title, text)
    return out


# ---------- ranking ----------

def tokens(d):
    return words(d["text"]) + words(d["main"]) + words(d["id"])


def keeper(kind="", owner="", due_by="", open_only=False):
    def keep(d):
        return ((not kind or d["kind"] == kind) and (not open_only or d["open"]) and (not due_by or (d["due"] and d["due"] <= due_by))
                and (not owner or (d["owner"] == "" if owner.lower() == "none" else owner.lower() in (d["owner"] or "").lower())))
    return keep


def rank(want, found, total, size, keep):
    """found: [(key, entry, its tokens)] holding any wanted word. BM25; the main line counts twice, an exact id comes first.
    With no words, the soonest due comes first."""
    if not want:
        return [d for _, d, _ in sorted((f for f in found if keep(f[1])), key=lambda f: (f[1]["due"] or "9999", f[1]["where"], f[0]))]
    bags = [(key, d, Counter(t), len(t)) for key, d, t in found]
    held = {w: sum(w in bag for _, _, bag, _ in bags) for w in want}
    idf = {w: math.log(1 + (total - n + 0.5) / (n + 0.5)) for w, n in held.items()}
    mean, hits = (size / total if total else 0) or 1, []
    for key, d, bag, length in bags:
        if keep(d):
            score = sum(idf[w] * bag[w] * 2.2 / (bag[w] + 1.2 * (0.25 + 0.75 * length / mean)) for w in want if bag[w])
            hits.append((-score - 100 * (d["id"].lower() in want), d["where"], key, d))
    return [h[3] for h in sorted(hits, key=lambda h: h[:3])]


def answer(query, entries, totals, counted, history, keep):
    """entries: [(key, entry, tokens)] that hold a wanted word, or all of them. totals: {old: (entries, tokens)}"""
    want = list(dict.fromkeys(words(query)))
    entries = [e for e in entries if not want or not set(want).isdisjoint(e[2])]
    shown = [e for e in entries if history or not e[1]["old"]]
    total, size = [sum(t[n] for old, t in totals.items() if history or not old) for n in (0, 1)]
    places = Counter({n.split("/")[-1]: 0 for n in LEDGERS + LESSONS + PAGES})
    places.update(counted)
    return Found(rank(want, shown, total, size, keep), places, 0 if history else sum(1 for e in entries if e[1]["old"] and keep(e[1])))


def in_scope(slug, d, slugs, everywhere):
    return bool(slug) or everywhere or d["scope"] in ("", *slugs)


def scan(query, slugs, everywhere, history=False, **filters):
    """The answer straight from the files."""
    entries, totals, counted = [], {}, Counter()
    for slug, place, path in files(slugs):
        for key, d in read(place, path).items():
            if in_scope(slug, d, slugs, everywhere):
                t = tokens(d)
                entries.append((key, d, t))
                n, size = totals.get(d["old"], (0, 0))
                totals[d["old"]] = (n + 1, size + len(t))
                counted[place] += 1 - d["old"]
    return answer(query, entries, totals, counted, history, keeper(**filters))


# ---------- the index ----------

def path():
    return common.ROOT / ".index/search.sqlite"


def version():
    """Changes whenever the code that reads the files changes, so nobody has to remember to rebuild."""
    return hashlib.sha256(b"".join(Path(f).read_bytes() for f in (__file__, common.__file__))).hexdigest()[:16]


def connect():
    p = path()
    if not p.exists():
        p.parent.mkdir(mode=0o700, exist_ok=True)
        os.close(os.open(str(p), os.O_CREAT | os.O_RDWR, 0o600))
    con = sqlite3.connect(str(p), timeout=WAIT, isolation_level=None)
    con.execute("PRAGMA secure_delete = ON")        # a deleted program must not stay readable in the file
    return con


def mark(d):
    return hashlib.sha256(json.dumps([d[f] for f in FIELDS], ensure_ascii=False).encode("utf-8", "replace")).hexdigest()[:20]


def said(d):
    return hashlib.sha256(d["text"][:TEXT].encode("utf-8", "replace")).hexdigest()[:24]


def signature(p):
    s = p.stat()
    return "%d %d %d" % (s.st_size, s.st_mtime_ns, s.st_ctime_ns), max(s.st_mtime_ns, s.st_ctime_ns)


def drop(con, rows):
    con.executemany("DELETE FROM terms WHERE rowid = ?", rows)
    con.executemany("DELETE FROM entry WHERE n = ?", rows)


def store(con, slug, place, p, name, sign, sha, seen, done):
    """Write only the entries of this file that changed."""
    want = {k: (d, mark(d)) for k, d in read(place, p).items()}
    have = {k: (n, m) for n, k, m in con.execute("SELECT n, key, mark FROM entry WHERE path = ?", (name,))}
    stale = [(n,) for k, (n, m) in have.items() if k not in want or want[k][1] != m]
    drop(con, stale)
    done.removed += sum(k not in want for k in have)
    for k, (d, m) in want.items():
        if k in have and have[k][1] == m:
            continue
        t = tokens(d)
        cur = con.execute("INSERT INTO entry (path, key, mark, size, say, %s) VALUES (%s)" % (", ".join('"%s"' % f for f in FIELDS), ", ".join("?" * (5 + len(FIELDS)))),
                          [name, k, m, len(t), said(d)] + [d[f] for f in FIELDS])
        con.execute("INSERT INTO terms (rowid, tokens) VALUES (?, ?)", (cur.lastrowid, " ".join(t)))
        done.written += 1
    con.execute("INSERT OR REPLACE INTO file VALUES (?, ?, ?, ?, ?)", (name, slug, sign, sha, seen))


def current(con, now_is):
    """Whether the index was made by this version of the code."""
    made = con.execute("SELECT count(*) FROM sqlite_master WHERE name = 'meta'").fetchone()[0]
    return bool(made) and con.execute("SELECT version FROM meta").fetchall() == [(now_is,)]


def update(con, slugs):
    """Bring the index up to date with these programs' files, and forget programs that are gone."""
    done, now_is = Sync(), version()
    if not current(con, now_is):
        con.execute("BEGIN IMMEDIATE")
        if not current(con, now_is):        # another search may have built it while this one waited for the lock
            for t in ("meta", "file", "entry", "terms"):
                con.execute("DROP TABLE IF EXISTS " + t)
            for statement in SCHEMA.split(";\n"):
                con.execute(statement)
            con.execute("INSERT INTO meta VALUES (?)", (now_is,))
            done.rebuilt = True
        con.execute("COMMIT")
    known = {r[0]: r[1:] for r in con.execute("SELECT path, slug, signature, sha, seen FROM file")}
    todo, there = [], set()
    for slug, place, p in files(slugs):
        name, seen = common.rel(p), time.time_ns()
        there.add(name)
        try:
            sign, changed = signature(p)
            old = known.get(name)
            if old and old[1] == sign and changed < old[3] - RACE:
                continue
            todo.append((slug, place, p, name, sign, hashlib.sha256(p.read_bytes()).hexdigest(), seen))
        except FileNotFoundError:
            there.discard(name)
    alive = set(common.programs())
    gone = [n for n, (slug, *_) in known.items() if n not in there and (slug in slugs or not slug or slug not in alive)]
    if todo or gone:
        con.execute("BEGIN IMMEDIATE")
        for slug, place, p, name, sign, sha, seen in todo:
            if known.get(name, ("", "", ""))[2] == sha:
                con.execute("UPDATE file SET signature = ?, seen = ? WHERE path = ?", (sign, seen, name))
            else:
                store(con, slug, place, p, name, sign, sha, seen, done)
        for name in gone:
            rows = con.execute("SELECT n FROM entry WHERE path = ?", (name,)).fetchall()
            drop(con, rows)
            con.execute("DELETE FROM file WHERE path = ?", (name,))
            done.removed += len(rows)
        read_so_far = {slug for (slug,) in con.execute("SELECT DISTINCT slug FROM file")}
        if not any(slug for slug, _, _ in files(sorted(alive - read_so_far))):       # else an unread program's embeddings look unused
            con.execute("DELETE FROM vector WHERE say NOT IN (SELECT say FROM entry)")
        if gone:
            con.execute("INSERT INTO terms (terms) VALUES ('optimize')")       # otherwise deleted words linger inside the word list
        con.execute("COMMIT")
    return done


def use(fn, again=True):
    """fn(connection). A damaged index is thrown away and made again, once."""
    con = connect()
    try:
        return fn(con)
    except sqlite3.DatabaseError as e:
        if not again or re.search(r"locked|busy|readonly|unable to open|full|no such module", str(e)):
            raise
    finally:
        con.close()
    forget()
    return use(fn, False)


def forget():
    for end in ("", "-journal"):
        p = Path(str(path()) + end)
        if p.exists():
            p.unlink()


def sync(slugs):
    return use(lambda con: update(con, slugs))


def scoped(slugs, everywhere):
    """(condition, values) for the entries that belong to these programs"""
    marks = ", ".join("?" * len(slugs))
    return "(f.slug IN (%s) OR (f.slug = '' AND (? OR e.scope IN ('', %s))))" % (marks, marks), [*slugs, int(everywhere), *slugs]


def query_index(con, query, slugs, everywhere, history, filters):
    update(con, slugs)
    scope, named = scoped(slugs, everywhere)
    totals = {old: (n, size) for old, n, size in con.execute(
        "SELECT e.old, count(*), sum(e.size) FROM entry e JOIN file f USING (path) WHERE %s GROUP BY e.old" % scope, named)}
    counted = dict(con.execute("SELECT e.place, sum(1 - e.old) FROM entry e JOIN file f USING (path) WHERE %s GROUP BY e.place" % scope, named))
    match, want = "", list(dict.fromkeys(words(query)))
    if want:
        match, named = " AND terms MATCH ?", named + [" OR ".join('"%s"' % w for w in want)]
    rows = con.execute("SELECT e.key, t.tokens, %s FROM terms t JOIN entry e ON e.n = t.rowid JOIN file f USING (path) WHERE (%s)%s"
                       % (", ".join('e."%s"' % f for f in FIELDS), scope, match), named)
    return answer(query, [(r[0], dict(zip(FIELDS, r[2:])), r[1].split()) for r in rows], totals, counted, history, keeper(**filters))


# ---------- meaning ----------

def embed(con, model, slugs, seconds=None, tell=None):
    """Embed what has no embedding yet, newest first, saving as it goes. Returns (embedded, all) for these programs."""
    con.execute("DELETE FROM vector WHERE model != ?", (model.id,))
    scope, named = scoped(slugs, True)
    base = "FROM entry e JOIN file f USING (path) LEFT JOIN vector v ON v.say = e.say WHERE e.old = 0 AND %s" % scope
    todo = con.execute("SELECT e.say, max(e.text) %s AND v.say IS NULL GROUP BY e.say ORDER BY max(e.n) DESC" % base, named).fetchall()
    end = time.monotonic() + seconds if seconds is not None else None
    for at in range(0, len(todo), BATCH):
        if end is not None and time.monotonic() >= end:
            break
        batch = todo[at:at + BATCH]
        made = model.embed([t[:TEXT] for _, t in batch])
        con.execute("BEGIN IMMEDIATE")
        con.executemany("INSERT OR REPLACE INTO vector SELECT ?1, ?2, ?3 WHERE EXISTS (SELECT 1 FROM entry WHERE say = ?1)",
                        [(say, model.id, v.tobytes()) for (say, _), v in zip(batch, made)])
        con.execute("COMMIT")
        if tell:
            tell(min(at + BATCH, len(todo)), len(todo))
    return con.execute("SELECT count(v.say), count(*) " + base, named).fetchone()


def dot(a, b):
    return math.sumprod(a, b) if hasattr(math, "sumprod") else sum(map(mul, a, b))


def nearest(con, vector, model, slugs, everywhere, keep, limit):
    scope, named = scoped(slugs, everywhere)
    best = []
    for n, v, *few in con.execute("SELECT e.n, v.v, e.kind, e.owner, e.due, e.open FROM entry e JOIN file f USING (path) JOIN vector v ON v.say = e.say "
                                  "WHERE e.old = 0 AND v.model = ? AND " + scope, [model.id] + named):
        if keep(dict(zip(("kind", "owner", "due", "open"), few))):
            one = array.array("f")
            one.frombytes(v)
            if len(one) == len(vector):
                best.append((dot(vector, one), -n))
    return [dict(zip(FIELDS, con.execute("SELECT %s FROM entry WHERE n = ?" % ", ".join('"%s"' % f for f in FIELDS), (-n,)).fetchone()))
            for _, n in heapq.nlargest(limit, best)]


def add_meaning(con, found, query, slugs, everywhere, filters, limit):
    try:
        model = embeddings.Model()
        have, total = embed(con, model, slugs, PATIENCE)
        found.near = nearest(con, model.question(query), model, slugs, everywhere, keeper(**filters), limit)
        if have < total:
            found.note = "only %d of %d entries can be searched by meaning so far; finish with: python3 scripts/knowledge.py index" % (have, total)
    except embeddings.Unavailable as e:
        found.note = "Searched by words only: %s." % e


def embed_all(tell, seconds=None):
    """(embedded, all) over every program. With 0 seconds it only counts."""
    model = embeddings.Model()
    return use(lambda con: embed(con, model, common.programs(), seconds, tell))


def search(query, slugs, everywhere, history=False, meaning=False, limit=20, **filters):
    def both(con):
        found = query_index(con, query, slugs, everywhere, history, filters)
        if meaning and words(query):
            add_meaning(con, found, query, slugs, everywhere, filters, limit)
        return found
    try:
        return use(both)
    except (sqlite3.Error, OSError) as e:
        found = scan(query, slugs, everywhere, history, **filters)
        found.problem = "%s: %s" % (type(e).__name__, e)
        return found


def compare():
    """Every difference between the files and the index, without trusting file times."""
    out, there = [], set()

    def look(con):
        for slug, place, p in files(common.programs()):
            name = common.rel(p)
            there.add(name)
            want = read(place, p)
            have = {r[0]: r[1:] for r in con.execute("SELECT e.key, t.tokens, %s FROM entry e LEFT JOIN terms t ON t.rowid = e.n WHERE e.path = ?"
                                                     % ", ".join('e."%s"' % f for f in FIELDS), (name,))}
            for k, d in want.items():
                if k not in have:
                    out.append("%s %s is missing from the index" % (name, k))
                elif tuple(d[f] for f in FIELDS) != have[k][1:] or " ".join(tokens(d)) != have[k][0]:
                    out.append("%s %s differs in the index" % (name, k))
            out.extend("%s %s is not in the file" % (name, k) for k in have if k not in want)
        out.extend("%s is gone but still in the index" % n for (n,) in con.execute("SELECT path FROM file") if n not in there)
    use(look, False)
    return out
