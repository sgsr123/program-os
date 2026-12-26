"""The search index must always agree with the files, whatever happened to either."""
import json
import os
import random
import shutil
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from tests.helper import REPO, RootCase, common, run
import search_index as si

WORDS = "sandbox quota vendor contract window rollback Zoë reviewer certificate migration launch freeze R-003 ALPHA-12 über 決定 tests".split()


class IndexCase(RootCase):
    def setUp(self):
        super().setUp()
        for m in (mock.patch.object(common, "ROOT", self.root), mock.patch.object(common, "PRIVATE", self.root / "memory/private")):
            m.start()
            self.addCleanup(m.stop)
        self.pay = self.write_program("pay", [])
        self.ship = self.write_program("ship", [])
        self.db = self.root / ".index/search.sqlite"

    def risk(self, id="R-001", title="Sandbox quota runs out", program="pay", **kw):
        common.append_jsonl(self.root / "programs" / program / "raid.jsonl", dict({
            "id": id, "type": "risk", "title": title, "owner": "Asha Rao", "raised_date": "2026-06-01", "due_date": "2026-07-03",
            "roam": "open", "status": "active", "updated": "2026-06-01T00:00:00Z"}, **kw))

    def memo(self, text, name="2026-06-19-x.md", program="pay"):
        p = self.root / "programs" / program / "memos" / name
        p.parent.mkdir(exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def where(self, query, slugs=("pay",), everywhere=False, **kw):
        found = si.search(query, list(slugs), everywhere, **kw)
        self.assertEqual(found.problem, "")
        return [d["where"] for d in found.hits]

    def agree(self, query, slugs=("pay", "ship"), everywhere=True, **kw):
        a, b = si.search(query, list(slugs), everywhere, **kw), si.scan(query, list(slugs), everywhere, **kw)
        self.assertEqual(a.problem, "")
        self.assertEqual([(d["where"], d["state"], d["text"]) for d in a.hits], [(d["where"], d["state"], d["text"]) for d in b.hits], query)
        self.assertEqual(dict(a.places), dict(b.places))
        return a


class TestAgreesWithTheFiles(IndexCase):
    def test_same_answers_in_the_same_order_as_reading_every_file(self):
        rnd = random.Random(7)
        for step in range(12):
            for n in range(6):
                slug = rnd.choice(["pay", "ship"])
                i = "R-%03d" % rnd.randint(1, 15)
                self.risk(i, " ".join(rnd.choices(WORDS, k=5)), slug, _supersedes="2026-06-02T00:00:00Z", trigger=rnd.choice(WORDS))
            self.memo("---\ntitle: x\n---\n# Memo\n\n" + "".join("## %s\n\n%s\n\n" % (rnd.choice(WORDS), " ".join(rnd.choices(WORDS, k=9))) for _ in range(4)),
                      "m%d.md" % rnd.randint(1, 4), rnd.choice(["pay", "ship"]))
            common.append_jsonl(self.root / "memory/learnings.jsonl", {"date": "2026-06-01", "category": "decision", "fact": " ".join(rnd.choices(WORDS, k=4)),
                                                                       "program": rnd.choice(["", "pay", "ship"]), "status": "active"})
            for q in ("sandbox", "Vendor contracts", "r-003", "zoë über", "決定", "reviewer window rollback", "nothinghere"):
                self.agree(q)
                self.agree(q, ("pay",), False)
                self.agree(q, ("pay",), False, history=True)

    def test_every_kind_of_change_is_seen_at_the_next_search(self):
        self.risk()
        p = self.memo("# Memo\n\nThe vendor called.\n")
        self.assertEqual(len(self.where("vendor")), 1)
        p.write_text("# Memo\n\nThe lawyer called.\n", encoding="utf-8")                   # edited by hand, same length
        self.assertEqual((self.where("vendor"), len(self.where("lawyer"))), ([], 1))
        p.rename(p.with_name("moved.md"))
        self.assertIn("moved.md", self.where("lawyer")[0])
        p.with_name("moved.md").unlink()
        self.assertEqual(self.where("lawyer"), [])
        self.risk(title="Changed title", _supersedes="2026-06-02T00:00:00Z")
        self.assertEqual((self.where("quota"), len(self.where("changed"))), ([], 1))

    @unittest.skipIf(os.name == "nt", "Windows keeps no time of last change apart from the one a program can set back")
    def test_a_same_size_edit_with_its_old_time_put_back_is_seen(self):
        p = self.memo("# Memo\n\nThe vendor called.\n")
        old = 1_600_000_000
        os.utime(p, (old, old))
        self.assertEqual(len(self.where("vendor")), 1)
        p.write_text("# Memo\n\nThe lawyer called.\n", encoding="utf-8")
        os.utime(p, (old, old))
        self.assertEqual(len(self.where("lawyer")), 1)

    def test_line_numbers_follow_the_text(self):
        p = self.memo("# Memo\n\n## Vendor\n\nCalled.\n")
        self.assertTrue(self.where("vendor")[0].endswith(":3"))
        p.write_text("# Memo\n\nNew line.\n\n## Vendor\n\nCalled.\n", encoding="utf-8")
        self.assertTrue(self.where("vendor")[0].endswith(":5"))

    def test_only_changed_entries_are_written_again(self):
        for n in range(1, 40):
            self.risk("R-%03d" % n, "Item %d" % n)
        self.assertEqual(si.sync(["pay"]).written, 40)        # the charter is one entry
        self.assertEqual(si.sync(["pay"]).written, 0)
        self.risk("R-040", "One more")
        self.assertEqual(si.sync(["pay"]).written, 1)


class TestScope(IndexCase):
    def test_one_program_never_shows_anothers(self):
        self.risk()
        self.risk(program="ship", title="Sandbox of the other program")
        self.assertEqual(len(self.where("sandbox", ("pay", "ship"))), 2)
        self.assertEqual(self.where("sandbox", ("pay",)), ["programs/pay/raid.jsonl R-001"])

    def test_a_deleted_program_leaves_nothing_behind(self):
        self.risk(program="ship", title="Zanzibar supplier")
        self.where("zanzibar", ("pay", "ship"))
        self.assertIn(b"zanzibar", self.db.read_bytes().lower())
        shutil.rmtree(self.ship)
        self.assertEqual(self.where("zanzibar", ("pay",)), [])
        self.assertNotIn(b"zanzibar", self.db.read_bytes().lower())

    def test_older_versions_are_found_only_when_asked_for_and_say_so(self):
        self.risk(title="Old wording")
        self.risk(title="New phrase", _supersedes="2026-06-02T00:00:00Z")
        found = si.search("wording", ["pay"], False)
        self.assertEqual((found.hits, found.older), ([], 1))
        found = si.search("wording", ["pay"], False, history=True)
        self.assertIn("superseded", found.hits[0]["state"])

    def test_filters(self):
        self.risk("R-001", "Sandbox one", due_date="2026-07-01")
        self.risk("R-002", "Sandbox two", owner="", due_date="2026-08-01")
        self.risk("R-003", "Sandbox three", roam="resolved")
        common.append_jsonl(self.pay / "actions.jsonl", {"id": "A-001", "raised_date": "2026-06-01", "owner": "Asha Rao", "due": "2026-06-20", "text": "Book the sandbox",
                                                       "source_quote": "", "status": "open"})
        ids = lambda **kw: [w.split()[-1] for w in self.where(kw.pop("q", ""), **kw)]
        self.assertEqual(ids(kind="risk", open_only=True), ["R-001", "R-002"])
        self.assertEqual(ids(owner="asha", open_only=True), ["A-001", "R-001"])           # soonest first
        self.assertEqual(ids(owner="none"), ["R-002"])
        self.assertEqual(ids(due_by="2026-07-01"), ["A-001", "R-001"])
        self.assertEqual(ids(q="sandbox two", kind="risk")[0], "R-002")
        for kw in ({"kind": "risk"}, {"owner": "asha"}, {"owner": "none"}, {"due_by": "2026-07-01"}, {"open_only": True}):
            self.agree("", ("pay",), False, **kw)
            self.agree("sandbox", ("pay",), False, **kw)


class TestItLooksAfterItself(IndexCase):
    def setUp(self):
        super().setUp()
        self.risk()

    def test_a_new_version_of_the_code_rebuilds(self):
        self.where("quota")
        with mock.patch.object(si, "version", lambda: "another"):
            self.assertEqual(si.sync(["pay"]).rebuilt, True)
            self.assertEqual(len(self.where("quota")), 1)

    def test_a_broken_file_in_one_program_does_not_stop_another(self):
        (self.ship / "raid.jsonl").write_text("{broken\n")
        self.assertEqual(len(self.where("quota")), 1)
        with mock.patch.object(si, "version", lambda: "another"):
            self.assertEqual(len(self.where("quota")), 1)

    def test_a_damaged_index_is_made_again(self):
        self.where("quota")
        for junk in (b"not a database at all" * 100, b"", self.db.read_bytes()[:5000]):
            self.db.write_bytes(junk)
            self.assertEqual(len(self.where("quota")), 1)

    def test_a_locked_index_falls_back_to_the_files_and_says_so(self):
        self.where("quota")
        self.risk("R-002", "Second quota")
        con = sqlite3.connect(str(self.db))
        con.execute("BEGIN EXCLUSIVE")
        with mock.patch.object(si, "WAIT", 0.1):
            found = si.search("quota", ["pay"], False)
        con.rollback()
        con.close()
        self.assertEqual(len(found.hits), 2)
        self.assertIn("locked", found.problem)

    def test_a_folder_that_cannot_be_written_still_searches(self):
        (self.root / ".index").write_text("a file is in the way")
        found = si.search("quota", ["pay"], False)
        self.assertEqual(len(found.hits), 1)
        self.assertTrue(found.problem)

    def test_a_broken_ledger_is_reported_not_hidden(self):
        with open(self.pay / "raid.jsonl", "a") as f:
            f.write("{broken\n")
        with self.assertRaises(common.CheckError):
            si.search("quota", ["pay"], False)

    def test_the_slower_of_two_first_searches_keeps_what_the_faster_one_built(self):
        class Slow:
            """A connection that is overtaken just before it takes the lock."""
            overtaken = False

            def __init__(self, con):
                self.con = con

            def __getattr__(self, name):
                return getattr(self.con, name)

            def execute(self, sql, *a):
                if sql.startswith("BEGIN") and not self.overtaken:
                    self.overtaken = True
                    si.sync(["pay"])
                return self.con.execute(sql, *a)
        si.forget()
        done = si.use(lambda con: si.update(Slow(con), ["pay"]))
        self.assertEqual((done.rebuilt, done.written), (False, 0))

    def test_two_agents_at_once(self):
        def one(n):
            return run("scripts/knowledge.py", "search", "quota", "--program", "pay", root=self.root)
        with ThreadPoolExecutor(4) as pool:
            for r in pool.map(one, range(8)):
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("R-001", r.stdout)
        si.sync(common.programs())
        self.assertEqual(si.compare(), [])

    def test_compare_names_what_is_missing_wrong_or_left_over(self):
        self.risk("R-002", "Two")
        si.sync(common.programs())
        self.assertEqual(si.compare(), [])
        con = sqlite3.connect(str(self.db))
        con.execute("DELETE FROM entry WHERE key='R-001'")
        con.execute("UPDATE entry SET text='changed' WHERE key='R-002'")
        con.execute("INSERT INTO entry (path,key,mark) VALUES ('programs/pay/raid.jsonl','R-999','x')")
        con.commit()
        con.close()
        said = " ".join(si.compare())
        for word in ("R-001 is missing", "R-002 differs", "R-999 is not in the file"):
            self.assertIn(word, said)
        r = run("scripts/knowledge.py", "index", "--check", root=self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("knowledge.py index --rebuild", r.stdout + r.stderr)
        self.run_ok("scripts/knowledge.py", "index", "--rebuild")
        self.run_ok("scripts/knowledge.py", "index", "--check")


class TestPrivate(IndexCase):
    def test_git_never_takes_the_index(self):
        self.assertIn(".index/", (REPO / ".gitignore").read_text(encoding="utf-8").split())
        import check_secrets
        self.assertTrue(check_secrets.is_private(".index/search.sqlite"))

    @unittest.skipIf(os.name == "nt", "no file modes")
    def test_only_the_owner_can_read_it(self):
        self.risk()
        self.where("quota")
        self.assertEqual((self.db.stat().st_mode & 0o077, self.db.parent.stat().st_mode & 0o077), (0, 0))


if __name__ == "__main__":
    unittest.main()
