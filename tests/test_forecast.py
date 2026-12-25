import unittest

from tests.helper import REPO, RootCase, common, issue, load_out, run
import forecast

CAL = common.Calendar()
AS_OF = "2026-06-19T18:00:00Z"


def stream(per_day, days, team="alpha", end="2026-06-19"):
    """per_day(n) items finished on each of the last `days` working days, n=0 the oldest."""
    out, last = [], common.parse_date(end)
    for n in range(days):
        d = CAL.add(last, -(days - 1 - n)).isoformat()
        for k in range(per_day(n)):
            out.append(issue("%s-%d-%d" % (team, n, k), [(d + "T09:00:00Z", "in_progress"), (d + "T15:00:00Z", "done")],
                             created=d + "T08:00:00Z", team=team))
    return out


def todo(n, team="alpha", **kw):
    return [issue("%s-open-%d" % (team, k), team=team, created="2026-06-01T08:00:00Z", **kw) for k in range(n)]


class TestWhen(unittest.TestCase):
    def test_constant_rate_gives_the_exact_date(self):
        f = forecast.when(stream(lambda n: 1, 100) + todo(10), AS_OF, CAL, teams=["alpha"], trials=200)
        self.assertEqual((f["p50"], f["p85"], f["p95"]), ("2026-07-03",) * 3)
        self.assertEqual((f["remaining_items"], f["stability"], f["insufficient_history"]), (10, "stable", False))

    def test_same_seed_same_answer_and_ordered_percentiles(self):
        issues = stream(lambda n: n % 3, 100) + todo(20)
        a, b = (forecast.when(issues, AS_OF, CAL, teams=["alpha"], trials=2000, seed=7) for _ in range(2))
        self.assertEqual(a, b)
        self.assertTrue(a["p50"] <= a["p85"] <= a["p95"])

    def test_later_data_cannot_leak_in(self):
        base = stream(lambda n: 1, 100) + todo(5)
        early = "2026-05-15T18:00:00Z"
        want = forecast.when(base, early, CAL, teams=["alpha"], trials=500)
        poisoned = base + [issue("X-%d" % n, [("2026-06-10T09:00:00Z", "in_progress"), ("2026-06-10T15:00:00Z", "done")],
                                 created="2026-05-20T08:00:00Z") for n in range(500)]
        self.assertEqual(forecast.when(poisoned, early, CAL, teams=["alpha"], trials=500), want)

    def test_stability_rule(self):
        self.assertEqual(forecast.stability(stream(lambda n: 2 if n < 70 else 1, 100), AS_OF, CAL)[0], "unstable")
        self.assertEqual(forecast.stability(stream(lambda n: 1, 100), AS_OF, CAL)[0], "stable")
        self.assertEqual(forecast.stability(stream(lambda n: 1, 89), AS_OF, CAL)[0], "unknown")
        self.assertEqual(forecast.stability(stream(lambda n: 1 if n < 70 else 0, 100), AS_OF, CAL)[0], "unstable")

    def test_few_active_days_is_insufficient_but_still_dated(self):
        f = forecast.when(stream(lambda n: 1 if n % 5 == 0 else 0, 100) + todo(3), AS_OF, CAL, teams=["alpha"], trials=200)
        self.assertTrue(f["insufficient_history"])
        self.assertTrue(f["p85"])

    def test_no_throughput_gives_no_date(self):
        f = forecast.when(todo(3), AS_OF, CAL, teams=["alpha"], trials=50)
        self.assertEqual((f["p50"], f["p85"]), ("", ""))
        self.assertIn("no finished items", f["stability_reason"])

    def test_scope_growth_moves_the_date_out(self):
        issues = stream(lambda n: 1, 100) + todo(10)
        for n, i in enumerate(issues[:100]):
            i["created"] = i["created"] if n % 2 else "2025-01-01T08:00:00Z"
        a = forecast.when(issues, AS_OF, CAL, teams=["alpha"], trials=500)
        b = forecast.when(issues, AS_OF, CAL, teams=["alpha"], trials=500, scope_growth=True)
        self.assertGreater(b["p50"], a["p50"])

    def test_arrivals_as_fast_as_finishes_means_no_date_and_says_why(self):
        issues = stream(lambda n: 1, 100) + todo(10)
        f = forecast.when(issues, AS_OF, CAL, teams=["alpha"], trials=300, scope_growth=True)
        self.assertEqual((f["p50"], f["p85"]), ("", ""))
        self.assertIn("alpha", f["no_date_reason"])
        self.assertEqual(forecast.when(issues, AS_OF, CAL, teams=["alpha"], trials=50)["no_date_reason"], "")

    def test_program_finishes_when_its_last_team_does(self):
        issues = stream(lambda n: 1, 100) + stream(lambda n: 1, 100, "bravo") + todo(3) + todo(12, "bravo")
        f = forecast.when(issues, AS_OF, CAL, teams=["alpha", "bravo"], trials=100)
        self.assertEqual(f["p85"], CAL.add(common.parse_date(AS_OF), 12).isoformat())
        self.assertEqual(f["by_team"]["alpha"]["p85"], CAL.add(common.parse_date(AS_OF), 3).isoformat())

    def test_shared_team_is_said_out_loud(self):
        issues = stream(lambda n: 1, 100) + todo(3) + [dict(i, key="Z" + i["key"], epic="E2") for i in todo(3)]
        self.assertTrue(forecast.when(issues, AS_OF, CAL, teams=["alpha"], epics=["E2"], trials=50)["shared_throughput"])


class TestHowMany(unittest.TestCase):
    def test_p85_is_the_low_side(self):
        f = forecast.how_many(stream(lambda n: n % 3, 100), AS_OF, CAL, "alpha", "2026-07-17", trials=3000)
        self.assertTrue(f["p95"] <= f["p85"] < f["p50"])
        g = forecast.how_many(stream(lambda n: 2, 100), AS_OF, CAL, "alpha", "2026-06-26", trials=50)
        self.assertEqual(g["p85"], 10)


class TestCli(RootCase):
    def test_logs_once_per_identical_forecast(self):
        self.write_program("p", stream(lambda n: 1, 100) + todo(10),
                           {"baseline": {"date": "2026-01-05", "committed_finish": "2026-07-01", "scope_count": 1}})
        a = load_out(self.run_ok("scripts/forecast.py", "--program", "p", "--trials", 200))
        b = load_out(self.run_ok("scripts/forecast.py", "--program", "p", "--trials", 200))
        self.assertEqual((a["id"], b["id"], a["p_committed"]), ("F-001", "F-001", 0.0))
        self.assertEqual(len(common.read_jsonl(self.root / "programs/p/forecasts.jsonl")), 1)
        r = run("scripts/forecast.py", "--program", "p", "--team", "nobody", root=self.root)
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
