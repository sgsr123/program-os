import json
import unittest

from tests.helper import REPO, RootCase, common, load_out, run
import evidence_check
import program_types

TYPES = json.loads((REPO / "config/program-types.json").read_text(encoding="utf-8"))["types"]
WANTED = ["new-product", "migration", "platform", "compliance", "maintenance"]


class TestConfig(unittest.TestCase):
    def test_five_types_each_complete(self):
        self.assertEqual(sorted(TYPES), sorted(WANTED))
        for name, t in TYPES.items():
            self.assertTrue(t["when"] and t["done_note"], name)
            self.assertGreaterEqual(len(t["questions"]), 4, name)
            self.assertGreaterEqual(len(t["risks"]), 4, name)
            for q in t["questions"]:
                self.assertTrue(q["ask"].endswith("?") and q["why"], q)
            for r in t["risks"]:
                self.assertTrue(r["title"] and r["trigger"] and r["look"], r)

    def test_ids_are_unique_and_carry_their_type(self):
        ids = [x["id"] for t in TYPES.values() for x in t["questions"] + t["risks"]]
        self.assertEqual(len(ids), len(set(ids)))
        for name, t in TYPES.items():
            for x in t["questions"] + t["risks"]:
                self.assertRegex(x["id"], r"^%s\.[a-z0-9-]+$" % name)

    def test_every_suggested_done_can_be_checked(self):
        for name, t in TYPES.items():
            for need in t["definition_of_done"]:
                evidence_check.parse_need(need)       # raises when it is not checkable


class TestTypes(RootCase):
    def program(self, **charter):
        return self.write_program("demo", [], charter=charter)

    def check(self):
        return load_out(self.run_ok("scripts/program_types.py", "check", "--program", "demo"))

    def test_list_and_ask(self):
        self.assertEqual([t["type"] for t in load_out(self.run_ok("scripts/program_types.py", "list"))], WANTED)
        out = load_out(self.run_ok("scripts/program_types.py", "ask", "--types", "migration,compliance"))
        self.assertEqual(out["definition_of_done"], ["merge", "deploy:prod", "accept"])
        self.assertEqual({q["id"].split(".")[0] for q in out["questions"]}, {"migration", "compliance"})

    def test_an_unknown_type_is_refused_with_the_choices(self):
        r = run("scripts/program_types.py", "ask", "--types", "migratoin", root=self.root)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("new-product, migration", r.stdout + r.stderr)
        self.program(types=["nope"])
        self.assertNotEqual(run("scripts/program_types.py", "check", "--program", "demo", root=self.root).returncode, 0)

    def test_no_type_is_said_plainly(self):
        self.program()
        out = self.check()
        self.assertEqual((out["types"], out["risks_not_considered"]), ([], []))
        self.assertIn("no type", out["note"])

    def test_check_counts_what_nobody_has_looked_at(self):
        t = TYPES["migration"]
        q, r = t["questions"], t["risks"]
        d = self.program(types=["migration"], type_answers={q[0]["id"]: "Weekend cutover", q[1]["id"]: "  "}, ruled_out={r[0]["id"]: "No data moves"})
        common.append_jsonl(d / "raid.jsonl", {"id": "R-001", "type": "risk", "title": "x", "owner": "a", "raised_date": "2026-06-01", "status": "active",
                                               "source": "program type: %s" % r[1]["id"]})
        out = self.check()
        self.assertEqual([x["id"] for x in out["questions_unanswered"]], [x["id"] for x in q[1:]])
        self.assertEqual([x["id"] for x in out["risks_not_considered"]], [x["id"] for x in r[2:]])
        self.assertEqual(out["risks_in_log"], {r[1]["id"]: "R-001"})
        self.assertEqual(out["risks_ruled_out"], {r[0]["id"]: "No data moves"})

    def test_a_risk_is_not_ruled_out_without_a_reason(self):
        first = TYPES["migration"]["risks"][0]["id"]
        self.program(types=["migration"], ruled_out={first: ""})
        self.assertIn(first, [x["id"] for x in self.check()["risks_not_considered"]])

    def test_an_id_must_match_whole(self):
        first = TYPES["migration"]["risks"][0]["id"]
        d = self.program(types=["migration"])
        common.append_jsonl(d / "raid.jsonl", {"id": "R-001", "type": "risk", "title": "x", "owner": "a", "raised_date": "2026-06-01", "status": "active",
                                               "source": "program type: %s-more" % first})
        self.assertEqual(self.check()["risks_in_log"], {})

    def test_a_narrower_done_is_shown_until_someone_gives_the_reason(self):
        self.program(types=["migration"])
        self.assertEqual(self.check()["done_narrower_by"], ["accept"])
        self.program(types=["migration"], ruled_out={"done.accept": "Cutover is signed off in the change record"})
        self.assertEqual(self.check()["done_narrower_by"], [])

    def test_the_briefing_says_what_is_open(self):
        self.program(types=["maintenance"])
        t = TYPES["maintenance"]
        out = self.run_ok("scripts/briefing.py").stdout
        self.assertIn("- maintenance: %d usual risks not considered, %d starting questions unanswered" % (len(t["risks"]), len(t["questions"])), out)
        self.program()
        self.assertNotIn("usual risks", self.run_ok("scripts/briefing.py").stdout)

    def test_a_wrong_type_does_not_hide_the_rest_of_the_briefing(self):
        self.program(types=["nope"], _freshness={"last_reviewed": "2026-01-01", "stale_after_days": 14})
        out = self.run_ok("scripts/briefing.py").stdout
        self.assertIn("unknown program type", out)
        self.assertIn("STALE charter", out)

    def test_the_program_page_shows_the_type_and_the_answers(self):
        q = TYPES["migration"]["questions"][0]
        d = self.program(types=["migration"], type_answers={q["id"]: "Weekend cutover"})
        self.run_ok("scripts/knowledge.py", "build", "--program", "demo")
        page = (d / "knowledge/program.md").read_text(encoding="utf-8")
        self.assertIn("migration", page)
        self.assertIn("Weekend cutover", page)
        self.assertIn(q["ask"], page)


if __name__ == "__main__":
    unittest.main()
