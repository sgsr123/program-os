import unittest

from tests.helper import RootCase, common, issue, load_out
import flow_metrics

CAL = common.Calendar()


class TestFlow(unittest.TestCase):
    def test_cycle_time_counts_both_ends_and_flags_reopens(self):
        a = issue("A-1", [("2026-01-09T09:00:00Z", "in_progress"), ("2026-01-12T15:00:00Z", "done")])
        b = issue("A-2", [("2026-01-06T09:00:00Z", "in_progress"), ("2026-01-07T15:00:00Z", "done"),
                          ("2026-01-08T09:00:00Z", "in_progress"), ("2026-01-09T15:00:00Z", "done")])
        self.assertEqual(flow_metrics.cycle_days(a, CAL), 2)      # Friday to Monday
        self.assertEqual(flow_metrics.cycle_days(b, CAL), 4)      # first start to last finish
        ct = flow_metrics.cycle_times([a, b], CAL)
        self.assertEqual((ct["n"], ct["p50"], ct["p85"], ct["reopened"]), (2, 2, 4, ["A-2"]))

    def test_window_starts_at_the_first_finish_and_ends_at_the_last_complete_day(self):
        done = [issue("A-%d" % n, [("2026-01-%02dT09:00:00Z" % d, "in_progress"), ("2026-01-%02dT15:00:00Z" % d, "done")])
                for n, d in enumerate((7, 7, 9, 12))]
        days, counts = flow_metrics.throughput(done, "2026-01-12T12:00:00Z", CAL, 60)
        self.assertEqual([d.isoformat() for d in days], ["2026-01-07", "2026-01-08", "2026-01-09"])
        self.assertEqual(counts, [2, 0, 1])

    def test_weekend_finishes_count_on_the_next_working_day(self):
        i = issue("A-1", [("2026-01-10T15:00:00Z", "done")])
        days, counts = flow_metrics.throughput([i], "2026-01-13T18:00:00Z", CAL, 60)
        self.assertEqual((days[0].isoformat(), counts), ("2026-01-12", [1, 0]))

    def test_aging_is_longer_than_p85(self):
        done = [issue("A-%d" % n, [("2026-01-06T09:00:00Z", "in_progress"), ("2026-01-08T15:00:00Z", "done")]) for n in range(20)]
        old = issue("A-90", [("2026-01-06T09:00:00Z", "in_progress")])
        new = issue("A-91", [("2026-01-14T09:00:00Z", "in_progress")])
        got = flow_metrics.aging_wip(done + [old, new], "2026-01-15T18:00:00Z", CAL)
        self.assertEqual([(g["key"], g["age_days"], g["p85_days"]) for g in got["items"]], [("A-90", 8, 3)])
        self.assertEqual(got["in_progress"], 2)

    def test_incomplete_history_shows_in_the_denominator(self):
        i = issue("A-1", [], status="Done", category="done", history_complete=False)
        m = flow_metrics.metrics([i], "2026-01-15T18:00:00Z", CAL)
        self.assertEqual((m["issues"], m["full_history"], m["done_without_finish_date"]), (1, 0, 1))

    def test_cumulative_flow_ends_at_todays_counts(self):
        a = issue("A-1", [("2026-01-06T09:00:00Z", "in_progress"), ("2026-01-08T15:00:00Z", "done")])
        b = issue("A-2")
        cfd = flow_metrics.cumulative_flow([a, b], "2026-01-09T18:00:00Z", CAL)
        self.assertEqual(cfd[-1], {"date": "2026-01-09", "todo": 1, "in_progress": 0, "done": 1})
        self.assertEqual(cfd[1], {"date": "2026-01-06", "todo": 1, "in_progress": 1, "done": 0})


class TestCli(RootCase):
    def test_runs_standalone(self):
        self.write_program("p", [issue("A-1", [("2026-06-16T15:00:00Z", "done")])])
        out = load_out(self.run_ok("scripts/flow_metrics.py", "--program", "p"))
        self.assertEqual(out["teams"]["alpha"]["throughput"]["finished_in_window"], 1)


if __name__ == "__main__":
    unittest.main()
