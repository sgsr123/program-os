import copy
import json
import unittest

from tests.helper import REPO, common, load_out, run
import backtest

CAL = common.Calendar()


class TestBacktest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.issues = common.read_jsonl(REPO / "fixtures/history/issues.jsonl")
        cls.epics = json.loads((REPO / "fixtures/history/epics.json").read_text(encoding="utf-8"))["epics"]

    def test_replay_points_come_from_the_plan_not_the_outcome(self):
        e = {"baseline_start": "2026-01-05", "committed_finish": "2026-02-02", "actual_finish": "2026-03-30"}
        pts = [d.isoformat() for d in backtest.replay_days(e, CAL)]
        self.assertEqual(pts, ["2026-01-12", "2026-01-19", "2026-01-26"])
        late = dict(e, actual_finish="2026-06-30")
        self.assertEqual(backtest.replay_days(late, CAL), backtest.replay_days(e, CAL))
        early = dict(e, actual_finish="2026-01-20")
        self.assertEqual(len(backtest.replay_days(early, CAL)), 2)

    def test_no_later_data_reaches_the_forecast(self):
        epics = self.epics[2:4]
        want = backtest.backtest(self.issues, epics, CAL, trials=300)["points"]
        poisoned = copy.deepcopy(self.issues)
        for p in want:      # change everything after each as-of date, one point at a time
            for i in poisoned:
                if i["transitions"][-1]["at"] > p["as_of"]:
                    i["transitions"][-1]["at"] = "2026-06-01T15:00:00Z"
            got = [q for q in backtest.backtest(poisoned, epics, CAL, trials=300)["points"]
                   if (q["epic"], q["as_of"]) == (p["epic"], p["as_of"])][0]
            self.assertEqual((got["p50"], got["p85"], got["remaining"]), (p["p50"], p["p85"], p["remaining"]))
            poisoned = copy.deepcopy(self.issues)

    def test_cli_reports_rates_and_sample_size(self):
        r = run("scripts/backtest.py", "--history", REPO / "fixtures/history", "--trials", 300)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = load_out(r)
        self.assertEqual(out["epics"], 12)
        self.assertTrue(30 <= out["n"] <= 36)
        self.assertEqual(out["n"] + out["skipped_after_finish"], 36)
        self.assertIn("insufficient_history_points", out)


if __name__ == "__main__":
    unittest.main()
