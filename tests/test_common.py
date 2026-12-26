import datetime as dt
import json
import unittest

from tests.helper import RootCase, common, issue, run


class TestTimeAndCalendar(unittest.TestCase):
    def test_parse_utc_formats(self):
        want = dt.datetime(2026, 1, 5, 8, 30, tzinfo=dt.timezone.utc)
        for s in ("2026-01-05T08:30:00Z", "2026-01-05T08:30:00.000+0000", "2026-01-05T10:30:00+02:00",
                  "2026-01-05T08:30:00.0Z"):
            self.assertEqual(common.parse_utc(s), want, s)
        self.assertEqual(common.fmt_utc("2026-01-05"), "2026-01-05T00:00:00Z")

    def test_calendar_skips_weekends_and_holidays(self):
        cal = common.Calendar(holidays=["2026-01-12"])
        fri = dt.date(2026, 1, 9)
        self.assertEqual(cal.add(fri, 1), dt.date(2026, 1, 13))
        self.assertEqual(cal.add(dt.date(2026, 1, 13), -1), fri)
        self.assertEqual(cal.count(dt.date(2026, 1, 5), dt.date(2026, 1, 13)), 6)
        self.assertEqual(cal.roll_forward(dt.date(2026, 1, 10)), dt.date(2026, 1, 13))

    def test_a_day_is_complete_only_after_day_end(self):
        cal = common.Calendar()
        self.assertEqual(cal.last_complete("2026-01-09T18:00:00Z"), dt.date(2026, 1, 9))
        self.assertEqual(cal.last_complete("2026-01-09T10:00:00Z"), dt.date(2026, 1, 8))
        self.assertEqual(cal.last_complete("2026-01-12T00:00:00Z"), dt.date(2026, 1, 9))


class TestHistory(unittest.TestCase):
    def test_truncate_hides_the_future(self):
        i = issue("A-1", [("2026-01-06T09:00:00Z", "in_progress"), ("2026-01-08T15:00:00Z", "done")])
        t = common.truncate_issue(i, "2026-01-07T18:00:00Z")
        self.assertEqual((t["category"], len(t["transitions"])), ("in_progress", 1))
        self.assertIsNone(common.finished_at(t))
        self.assertEqual(common.truncate_issue(i, "2026-01-05T12:00:00Z")["category"], "todo")
        self.assertIsNone(common.truncate_issue(i, "2026-01-01T00:00:00Z"))

    def test_finish_is_the_last_done_after_a_reopen(self):
        i = issue("A-1", [("2026-01-06T09:00:00Z", "in_progress"), ("2026-01-07T15:00:00Z", "done"),
                          ("2026-01-08T09:00:00Z", "in_progress"), ("2026-01-09T15:00:00Z", "done")])
        self.assertEqual(common.fmt_utc(common.finished_at(i)), "2026-01-09T15:00:00Z")
        self.assertEqual(len(common.reopens(i)), 1)

    def test_percentile_is_nearest_rank(self):
        self.assertEqual(common.percentile(range(1, 101), 85), 85)
        self.assertEqual(common.percentile([5], 95), 5)
        self.assertIsNone(common.percentile([], 50))

    def test_scope_is_the_union_and_reports_each_method(self):
        issues = [issue("A-1", epic="E1"), issue("A-2", epic="", labels=["x"]),
                  issue("A-3", epic="", links=[("outward", "E1")]), issue("A-4", epic="E9")]
        got, by = common.select_scope(issues, {"in_scope_epics": ["E1"], "scope_labels": ["x"]})
        self.assertEqual([i["key"] for i in got], ["A-1", "A-2", "A-3"])
        self.assertEqual(by["link"], {"A-3"})


class TestJsonl(RootCase):
    def test_append_validates_and_keeps_old_lines(self):
        p = self.root / "programs" / "p" / "decisions.jsonl"
        rec = {"date": "2026-01-05", "question": "q", "decision": "d", "approver": "a"}
        self.assertEqual(common.append_jsonl(p, rec, "D")["id"], "D-001")
        before = p.read_bytes()
        self.assertEqual(common.append_jsonl(p, rec, "D")["id"], "D-002")
        self.assertTrue(p.read_bytes().startswith(before))
        self.assertEqual(json.loads(before.splitlines()[0])["_schema"], "decision")
        with self.assertRaises(common.CheckError):
            common.append_jsonl(p, {"id": "D-003"})
        with self.assertRaises(common.CheckError):
            common.append_jsonl(p, dict(rec, id="D-001"))
        common.append_jsonl(p, dict(rec, id="D-001", decision="new", _supersedes="2026-01-05T00:00:00Z"))
        self.assertEqual(common.last_per_id(common.read_jsonl(p))[0]["decision"], "new")

    def test_append_repairs_a_missing_final_newline(self):
        p = self.root / "memory" / "learnings.jsonl"
        p.write_text(p.read_text(encoding="utf-8").rstrip("\n"))
        common.append_jsonl(p, {"date": "d", "category": "decision", "fact": "f"})
        self.assertEqual(len(common.read_jsonl(p)), 1)

    def test_postflight_writes_gates_usage_and_state(self):
        r = run("scripts/lib/common.py", "postflight", "--skill", "forecast", "--program", "p", "--gates",
                '{"a": "pass", "b": {"result": "fail", "findings": 2}}', "--summary", "s", root=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        ops = self.root / "operations"
        self.assertEqual([g["findings"] for g in common.read_jsonl(ops / "gate-results.jsonl")], [0, 2])
        self.assertEqual(common.read_jsonl(ops / "skill-usage.jsonl")[0]["gate_result"], "fail")
        self.assertEqual(common.load_json(ops / "session-state.json")["last_skill"], "forecast")


if __name__ == "__main__":
    unittest.main()
