import json
import shutil
import unittest

from tests.helper import REPO, RootCase, common, load_out, run


class TestEval(RootCase):
    def test_the_sample_questions_keep_their_score(self):
        shutil.copytree(REPO / "programs/fixture", self.root / "programs/fixture", ignore=shutil.ignore_patterns("cache"))
        out = load_out(self.run_ok("scripts/search_eval.py", "--questions", REPO / "fixtures/search-questions.json"))
        for group in ("id", "same words"):
            g = out["groups"][group]
            self.assertEqual(g["by_word"], g["questions"], group)
        self.assertGreaterEqual(out["groups"]["full question"]["by_word"], 4)
        self.assertEqual(out["groups"]["all"]["questions"], 52)

    def test_counts_places_and_refuses_an_answer_that_does_not_exist(self):
        d = self.write_program("pay", [])
        for n, title in ((1, "Sandbox quota"), (2, "Vendor contract")):
            common.append_jsonl(d / "raid.jsonl", {"id": "R-00%d" % n, "type": "risk", "title": title, "owner": "", "raised_date": "2026-06-01", "status": "active"})
        f = d / "q.json"
        f.write_text(json.dumps({"questions": [{"group": "g", "ask": "sandbox", "expect": ["R-001"]}, {"group": "g", "ask": "supplier", "expect": ["R-002"]}]}))
        out = load_out(self.run_ok("scripts/search_eval.py", "--program", "pay", "--questions", f))
        self.assertEqual(out["groups"]["all"], {"questions": 2, "by_word": 1, "by_meaning": 0, "either": 1})
        self.assertEqual(out["missed"], [{"ask": "supplier", "expect": ["R-002"]}])
        self.assertIn("words only", out["note"])
        f.write_text(json.dumps({"questions": [{"group": "g", "ask": "x", "expect": ["R-009"]}]}))
        r = run("scripts/search_eval.py", "--program", "pay", "--questions", f, root=self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("R-009", r.stderr)


if __name__ == "__main__":
    unittest.main()
