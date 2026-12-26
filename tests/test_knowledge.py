"""Per-program memory: nothing overwrites another program's place, knowledge files follow OKF, and search says where it looked."""
import json
import re
import unittest
from unittest import mock

from tests.helper import RootCase, common, issue, run

GATES = '{"g": "pass"}'


class MemoryCase(RootCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(common, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)
        for slug in ("pay", "search"):
            self.write_program(slug, [issue("PAY-1")], {"goal": "Replace %s" % slug})
        self.pay = self.root / "programs/pay"

    def post(self, program="pay", *extra, skill="forecast"):
        return self.run_ok("scripts/lib/common.py", "postflight", "--skill", skill, "--program", program, "--gates", GATES, *extra)

    def add(self, program, ledger, **rec):
        return common.append_jsonl(self.root / "programs" / program / (ledger + ".jsonl"), rec)

    def risk(self, id="R-001", title="Quota runs out", program="pay", **kw):
        self.add(program, "raid", **dict({"id": id, "type": "risk", "title": title, "owner": "Asha Rao", "raised_date": "2026-06-01",
                                          "trigger": "quota errors", "status": "active", "roam": "owned", "updated": "2026-06-02T00:00:00Z"}, **kw))

    def decision(self, id="D-001", text="Bravo builds it", **kw):
        self.add("pay", "decisions", **dict({"id": id, "date": "2026-06-18", "question": "Who builds the interface?", "decision": text,
                                             "approver": "Eli Novak", "rationale": "It lowers R-001.", "status": "active"}, **kw))

    def build(self, program="pay"):
        return self.run_ok("scripts/knowledge.py", "build", "--program", program).stdout

    def page(self, name):
        return (self.pay / "knowledge" / name).read_text(encoding="utf-8")

    def know(self, *args):
        return self.run_ok("scripts/knowledge.py", *args).stdout


class TestState(MemoryCase):
    def test_each_program_keeps_its_own_place(self):
        self.post("pay", "--summary", "Paused at the quota question", "--open-work", "Ask about quota")
        self.post("search", "--summary", "Index chosen", "--open-work", "Book the review")
        out = self.run_ok("scripts/briefing.py", "--program", "pay").stdout
        self.assertIn("Paused at the quota question", out)
        self.assertIn("W-001 Ask about quota", out)
        self.assertNotIn("Book the review", out)

    def test_another_skill_does_not_clear_open_work_and_closing_does(self):
        self.post("pay", "--summary", "a", "--open-work", "Ask about quota")
        self.post("pay", "--summary", "b", "--open-work", "Ask about quota", "--open-work", "Find a reviewer")
        self.assertEqual([w["text"] for w in common.open_work("pay")], ["Ask about quota", "Find a reviewer"])
        self.post("pay", "--close", "W-001")
        self.assertEqual([w["id"] for w in common.open_work("pay")], ["W-002"])
        self.assertEqual(common.last_session("pay")["summary"], "b")        # no summary given, so the last one stands
        r = run("scripts/lib/common.py", "postflight", "--skill", "forecast", "--program", "pay", "--gates", GATES, "--close", "W-009", root=self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("W-009", r.stderr)

    def test_the_shared_file_does_not_repeat_what_a_program_is_about(self):
        self.post("pay", "--summary", "Secret plan", "--open-work", "Secret item")
        self.assertNotIn("Secret", (self.root / "operations/session-state.json").read_text(encoding="utf-8"))

    def test_a_note_saves_without_a_skill_run(self):
        self.know("note", "--program", "pay", "--summary", "Stopped half way", "--open-work", "Finish the memo")
        self.assertEqual(common.last_session("pay")["summary"], "Stopped half way")
        self.assertEqual(common.read_jsonl(self.root / "operations/skill-usage.jsonl"), [])
        self.assertIn("Finish the memo", self.page("open-work.md"))

    def test_with_many_programs_the_current_one_comes_first(self):
        for n in range(20):
            self.write_program("a%02d" % n, [issue("ALPHA-1")])
        self.post("search", "--summary", "Index chosen")
        lines = self.run_ok("scripts/briefing.py").stdout.splitlines()
        self.assertLess(len(lines), 40)
        self.assertTrue(next(l for l in lines if "(as of" in l).startswith("search"))


class TestBundle(MemoryCase):
    def test_every_run_rebuilds_the_files_and_they_follow_okf(self):
        self.risk()
        self.decision()
        self.post("pay", "--summary", "s", "--open-work", "Ask about quota")
        index = self.page("index.md")
        self.assertIn('okf_version: "0.3"', index)
        for name in ("program.md", "open-work.md", "risks/R-001.md", "decisions/D-001.md"):
            self.assertIn("](%s)" % name, index)
            head = re.match(r"---\n(.*?)\n---\n", self.page(name), re.S).group(1)
            keys = {l.split(":", 1)[0]: json.loads(l.split(":", 1)[1]) for l in head.split("\n")}      # each value is JSON, so also YAML
            self.assertTrue(keys["type"] and keys["title"] and keys["description"] and keys["sources"])
            self.assertRegex(keys["generated"]["at"], r"^\d{4}-\d\d-\d\dT[\d:]+Z$")
        self.assertRegex(self.page("log.md"), r"(?m)^## \d{4}-\d\d-\d\d$")
        self.assertIn("0 problems", self.know("check", "--program", "pay"))

    def test_records_link_to_each_other(self):
        self.risk()
        self.decision()
        self.build()
        self.assertIn("[R-001](../risks/R-001.md)", self.page("decisions/D-001.md"))
        self.assertIn("[D-001](../decisions/D-001.md)", self.page("risks/R-001.md"))      # and back

    def test_nothing_changed_means_nothing_written(self):
        self.risk()
        self.build()
        before = {p: p.stat().st_mtime_ns for p in (self.pay / "knowledge").rglob("*.md")}
        self.assertIn("0 written", self.build())
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in (self.pay / "knowledge").rglob("*.md")})

    def test_an_archived_record_is_marked_and_not_deleted(self):
        self.risk()
        self.build()
        self.risk(status="archived", _supersedes="2026-06-03T00:00:00Z")
        self.build()
        self.assertIn('status: "deprecated"', self.page("risks/R-001.md"))
        self.assertIn("# Retired", self.page("index.md"))

    def test_what_a_person_writes_is_never_lost(self):
        self.risk()
        self.build()
        f = self.pay / "knowledge/risks/R-001.md"
        f.write_text(f.read_text(encoding="utf-8") + "\nMy own remark.\n", encoding="utf-8")
        note = self.pay / "knowledge/notes/vendor.md"
        note.parent.mkdir(exist_ok=True)
        note.write_text("---\ntype: Note\ntitle: Vendor history\n---\nThey slip in August.\n", encoding="utf-8")
        self.assertIn("kept", self.build())
        self.assertNotIn("My own remark", self.page("risks/R-001.md"))
        kept = [p for p in (self.pay / "knowledge/notes").glob("*.md") if "My own remark" in p.read_text(encoding="utf-8")]
        self.assertEqual(len(kept), 1)
        self.assertIn("They slip in August", note.read_text(encoding="utf-8"))
        self.assertIn("Vendor history", self.page("index.md"))
        self.assertIn("0 written", self.build())

    def test_text_from_outside_cannot_break_a_page(self):
        self.risk(title='Bad | "title"\n---\n# Heading [x](http://evil.example) <script>')
        self.build()
        page = self.page("risks/R-001.md")
        self.assertEqual(len(re.findall(r"(?m)^---$", page)), 2)
        self.assertNotIn("](http://evil", page.split("---\n", 2)[2])
        self.assertNotIn("<script>", page.split("---\n", 2)[2])
        self.assertIn("0 problems", self.know("check", "--program", "pay"))

    def test_private_lessons_stay_out(self):
        self.run_ok("scripts/learn.py", "save", "--category", "preference", "--fact", "Eli dislikes tables", "--program", "pay")
        common.append_jsonl(self.pay / "memory/learnings.jsonl", {"date": "2026-06-01", "category": "procedure", "fact": "Pull twice"})
        self.build()
        everything = "".join(p.read_text(encoding="utf-8") for p in (self.pay / "knowledge").rglob("*.md"))
        self.assertNotIn("dislikes tables", everything)
        self.assertIn("Pull twice", everything)

    def test_a_status_page_says_it_is_a_record(self):
        self.run_ok("scripts/status_pack.py", "--program", "pay")
        self.build()
        self.assertIn("/status-trueup", self.page("status.md"))
        self.assertIn("2026-06-19", self.page("status.md"))

    def test_check_finds_a_broken_link_and_a_page_without_a_type(self):
        self.build()
        (self.pay / "knowledge/notes").mkdir(exist_ok=True)
        (self.pay / "knowledge/notes/x.md").write_text("---\ntitle: x\n---\n[gone](../nope.md)\n", encoding="utf-8")
        r = run("scripts/knowledge.py", "check", "--program", "pay", root=self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("nope.md", r.stderr)
        self.assertIn("type", r.stderr)


class TestSearch(MemoryCase):
    def test_finds_across_records_and_reports_and_ranks_the_best_first(self):
        self.risk(title="Payment sandbox quota runs out")
        self.risk("R-002", "Reviewer missing", trigger="nobody named")
        self.decision(text="Buy a bigger sandbox")
        (self.pay / "memos").mkdir()
        (self.pay / "memos/2026-06-19-x.md").write_text("# Memo\n\n## Vendor\n\nThe sandbox contract ends in May.\n\n## Other\n\nNothing.\n", encoding="utf-8")
        out = self.know("search", "sandbox quotas", "--program", "pay")
        lines = [l for l in out.splitlines() if l.startswith("- ")]
        self.assertIn("R-001", lines[0])
        self.assertIn("D-001", out)
        self.assertIn("2026-06-19-x.md:3", out)
        self.assertNotIn("R-002", out)

    def test_only_the_latest_version_of_a_record_is_found(self):
        self.risk(title="Old wording")
        self.risk(title="New phrase", _supersedes="2026-06-03T00:00:00Z")
        self.assertIn("no match", self.know("search", "wording", "--program", "pay"))
        self.assertEqual(self.know("search", "phrase", "--program", "pay").count("\n- "), 1)

    def test_an_id_finds_its_record(self):
        for n in range(1, 12):
            self.risk("R-%03d" % n, "Item %d mentions R-007" % n)
        first = next(l for l in self.know("search", "R-007", "--program", "pay").splitlines() if l.startswith("- "))
        self.assertIn("raid.jsonl R-007", first)

    def test_no_match_says_where_it_looked(self):
        self.risk()
        out = self.know("search", "zebra", "--program", "pay")
        self.assertIn("no match", out)
        for word in ("raid", "decisions", "memos", "1 record"):
            self.assertIn(word, out)

    def test_all_programs_or_one(self):
        self.risk(title="Sandbox one")
        self.risk(title="Sandbox two", program="search")
        self.assertEqual(self.know("search", "sandbox").count("\n- "), 2)
        self.assertEqual(self.know("search", "sandbox", "--program", "search").count("\n- "), 1)

    def test_the_limit_is_stated(self):
        for n in range(1, 15):
            self.risk("R-%03d" % n, "Sandbox item %d" % n)
        out = self.know("search", "sandbox", "--limit", "5")
        self.assertEqual(out.count("\n- "), 5)
        self.assertIn("5 of 14", out)


class TestRecallLimit(MemoryCase):
    def test_the_closest_lessons_come_first_and_the_rest_are_counted(self):
        f = self.root / "memory/private/learnings.jsonl"
        for n in range(60):
            common.append_jsonl(f, {"date": "2026-06-%02dT00:00:00Z" % (n % 28 + 1), "category": "preference", "fact": "General %d" % n, "status": "active"}, "L")
        common.append_jsonl(f, {"date": "2025-01-01T00:00:00Z", "category": "correction", "fact": "Exactly this one", "program": "pay", "skill": "forecast",
                                "status": "active"}, "L")
        out = self.run_ok("scripts/learn.py", "recall", "--skill", "forecast", "--program", "pay").stdout
        lines = [l for l in out.splitlines() if l.startswith("- ")]
        self.assertIn("Exactly this one", lines[0])
        self.assertLessEqual(len(lines), 25)
        self.assertIn("36 more", out)
        everything = self.run_ok("scripts/learn.py", "recall", "--skill", "forecast", "--program", "pay", "--all").stdout
        self.assertEqual(everything.count("\n- ") + 1, 61)


if __name__ == "__main__":
    unittest.main()
