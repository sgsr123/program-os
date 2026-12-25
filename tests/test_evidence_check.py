import unittest

from tests.helper import RootCase, common, issue, load_out
import evidence_check

DONE = [("2026-06-01T09:00:00Z", "in_progress"), ("2026-06-03T15:00:00Z", "done")]


def ship(ref, kind="merge", at="2026-06-03T13:00:00Z", env=""):
    return {"ref": ref, "kind": kind, "at": at, "sha": "s", "env": env or ("prod" if kind == "deploy" else ""), "source": "t"}


class TestVerdicts(unittest.TestCase):
    DOD = ["merge", "deploy:prod"]
    COV = {"merge": "covered", "deploy": "covered"}

    def label(self, item, ships, dod=None, cov=None):
        return evidence_check.verdict(item, ships, dod or self.DOD, cov or self.COV)["label"]

    def test_labels(self):
        d, o = issue("A-1", DONE), issue("A-1")
        both = [ship("A-1"), ship("A-1", "deploy")]
        self.assertEqual(self.label(d, both), "done")
        self.assertEqual(self.label(d, both[:1]), "claimed")
        self.assertEqual(self.label(d, []), "claimed")
        self.assertEqual(self.label(o, both), "shipped but open")
        self.assertEqual(self.label(o, []), "open")
        self.assertEqual(self.label(d, [ship("A-1"), ship("A-1", "deploy", env="staging")]), "claimed")

    def test_missing_source_is_not_covered_but_a_missing_merge_is_still_claimed(self):
        cov = {"merge": "covered", "deploy": "not covered"}
        self.assertEqual(self.label(issue("A-1", DONE), [ship("A-1")], cov=cov), "not covered")
        self.assertEqual(self.label(issue("A-1", DONE), [], cov=cov), "claimed")

    def test_evidence_from_before_a_reopen_does_not_count(self):
        i = issue("A-1", DONE + [("2026-06-08T09:00:00Z", "in_progress"), ("2026-06-10T15:00:00Z", "done")])
        old = [ship("A-1"), ship("A-1", "deploy")]
        self.assertEqual(self.label(i, old), "claimed")
        new = [ship("A-1", at="2026-06-09T09:00:00Z"), ship("A-1", "deploy", at="2026-06-09T10:00:00Z")]
        self.assertEqual(self.label(i, old + new), "done")

    def test_evidence_under_the_old_key_counts_after_a_move(self):
        i = issue("A-1", DONE, previous_keys=["OLD-7"])
        self.assertEqual(self.label(i, [ship("OLD-7"), ship("OLD-7", "deploy")]), "done")

    def test_bad_definition_of_done(self):
        with self.assertRaises(common.CheckError):
            self.label(issue("A-1"), [], dod=["looks good"])


class TestCli(RootCase):
    def test_green_with_claims_is_a_watermelon(self):
        d = self.write_program("p", [issue("A-1", DONE)])
        common.append_jsonl(d / "ships.jsonl", ship("X-1"))
        common.append_jsonl(d / "ships.jsonl", ship("X-1", "deploy"))
        out = load_out(self.run_ok("scripts/evidence_check.py", "--program", "p"))
        self.assertEqual(out["claimed"][0]["key"], "A-1")
        self.assertEqual([w["kind"] for w in out["watermelon_flags"]], ["claimed_done"])

    def test_green_while_work_ages(self):
        aged = [issue("B-%d" % n, [("2026-05-01T09:00:00Z", "in_progress")]) for n in range(4)]
        d = self.write_program("p", [issue("A-1", DONE)] + aged)
        (d / "status").mkdir()
        (d / "status" / "2026-06-12-director.md").write_text("RAG: green\n")
        kinds = [w["kind"] for w in load_out(self.run_ok("scripts/evidence_check.py", "--program", "p"))["watermelon_flags"]]
        self.assertIn("green_with_aging_wip", kinds)
        kinds = [w["kind"] for w in load_out(self.run_ok("scripts/evidence_check.py", "--program", "p", "--reported-rag", "red"))["watermelon_flags"]]
        self.assertNotIn("green_with_aging_wip", kinds)


if __name__ == "__main__":
    unittest.main()
