import unittest

from tests.helper import RootCase, common, issue, load_out

BASE = {"as_of": "2026-05-01T18:00:00Z", "program": "p", "scope_query": "q", "method": "mc-when", "p50": "2026-05-08",
        "p85": "2026-05-15", "p95": "2026-05-20", "committed_date": "2026-05-12", "p_committed": 0.7, "input_hash": "x",
        "window_days": 60, "team": "alpha", "epics": []}


class TestScore(RootCase):
    def score(self, finish, **kw):
        moves = [("2026-04-20T09:00:00Z", "in_progress")] + ([(finish, "done")] if finish else [])
        self.prog = self.write_program("p", [issue("A-1", moves), issue("A-2", created="2026-05-10T08:00:00Z")])
        common.append_jsonl(self.prog / "forecasts.jsonl", dict(BASE, **kw), "F")
        return load_out(self.run_ok("scripts/forecast_score.py", "--program", "p"))

    def test_scores_by_appending(self):
        out = self.score("2026-05-13T15:00:00Z")
        recs = common.read_jsonl(self.prog / "forecasts.jsonl")
        self.assertEqual((len(recs), recs[1]["id"]), (2, "F-001"))
        common.parse_utc(recs[1]["_supersedes"])
        self.assertEqual((recs[1]["hit_p50"], recs[1]["hit_p85"], recs[1]["actual_date"]), (False, True, "2026-05-13"))
        self.assertAlmostEqual(recs[1]["brier"], 0.49)
        self.assertEqual(out["calibration"][0]["n"], 1)
        again = load_out(self.run_ok("scripts/forecast_score.py", "--program", "p"))
        self.assertEqual(again["scored_now"], [])

    def test_unfinished_after_p95_is_a_miss(self):
        self.score(None)
        rec = common.read_jsonl(self.prog / "forecasts.jsonl")[1]
        self.assertEqual((rec["hit_p50"], rec["hit_p85"], rec["actual_date"]), (False, False, ""))

    def test_not_due_yet(self):
        out = self.score("2026-05-13T15:00:00Z", p95="2026-12-01")
        self.assertEqual((out["scored_now"], out["not_due"]), ([], ["F-001"]))

    def test_how_many(self):
        self.score("2026-05-13T15:00:00Z", method="mc-howmany", p50=2, p85=1, p95=0, target_date="2026-05-14")
        rec = common.read_jsonl(self.prog / "forecasts.jsonl")[1]
        self.assertEqual((rec["hit_p50"], rec["hit_p85"], rec["actual_count"]), (False, True, 1))


if __name__ == "__main__":
    unittest.main()
