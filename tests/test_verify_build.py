"""Parts of verify_build only. A full run would run these tests again."""
import unittest

from tests.helper import REPO, common
import verify_build as vb


def seeds(p85, p50, unstable=10, n=36):
    return [{"seed": s, "n": n, "p85_hits": round(p85 * n), "p50_hits": round(p50 * n), "insufficient": 0,
             "regime": "unstable" if s < unstable else "stable"} for s in range(10)]


class TestParts(unittest.TestCase):
    def test_bands_apply_to_the_pooled_rate(self):
        self.assertTrue(vb.judge_backtest(seeds(0.83, 0.53))[0])
        self.assertFalse(vb.judge_backtest(seeds(0.70, 0.53))[0])
        self.assertFalse(vb.judge_backtest(seeds(0.97, 0.53))[0])
        self.assertFalse(vb.judge_backtest(seeds(0.83, 0.30))[0])
        one_bad = seeds(0.85, 0.53)
        one_bad[0]["p85_hits"] = 22                 # one seed far out does not fail the pool
        self.assertTrue(vb.judge_backtest(one_bad)[0])

    def test_regime_change_must_show_on_nine_of_ten(self):
        self.assertTrue(vb.judge_backtest(seeds(0.83, 0.53, unstable=9))[0])
        self.assertFalse(vb.judge_backtest(seeds(0.83, 0.53, unstable=8))[0])

    def test_readme_check_names_a_missing_script(self):
        text = "python3 scripts/forecast.py --program fixture"
        self.assertEqual(vb.undocumented(["forecast.py", "sources/csv_import.py"], text), ["sources/csv_import.py"])

    def test_skill_check(self):
        self.assertEqual(vb.skill_problems(), [])
        self.assertEqual(len(vb.SKILLS), 10)

    def test_missing_paths(self):
        self.assertIn("no/such/file", vb.missing_paths(["RULES.md", "no/such/file"]))


if __name__ == "__main__":
    unittest.main()
