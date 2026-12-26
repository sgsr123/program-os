import json
import math
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tests.helper import REPO, common
import make_fixtures as mf


class TestFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        mf.write(cls.out, 42)
        cls.exp = json.loads((cls.out / "expected.json").read_text(encoding="utf-8"))
        cls.raw = json.loads((cls.out / "raw/tracker.json").read_text(encoding="utf-8"))["issues"]
        cls.epics = json.loads((cls.out / "history/epics.json").read_text(encoding="utf-8"))["epics"]
        cls.hist = common.read_jsonl(cls.out / "history/issues.jsonl")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_deterministic_and_matches_the_committed_copy(self):
        with tempfile.TemporaryDirectory() as t:
            mf.write(Path(t), 42)
            for p in sorted(self.out.rglob("*")):
                if p.is_file():
                    r = p.relative_to(self.out)
                    self.assertEqual(p.read_bytes(), (Path(t) / r).read_bytes(), r)
                    self.assertEqual(p.read_bytes(), (REPO / "fixtures" / r).read_bytes(), "committed %s" % r)

    def test_planted_counts(self):
        e = self.exp
        self.assertEqual(len(e["watermelons"]), 4)
        self.assertEqual(len(e["cycle"]), 3)
        self.assertEqual(len(e["raid_no_owner"]), 2)
        self.assertEqual(len(e["raid_past_trigger"]), 1)
        self.assertIn(e["raid_past_trigger"][0], e["raid_no_owner"])
        self.assertEqual(e["actions"]["total"], 6)
        self.assertEqual(len(e["actions"]["no_owner"]), 1)
        self.assertEqual(sum(1 for i in self.raw if i["fields"]["status"]["name"] == e["unmapped"]["status"]), 1)
        self.assertTrue(350 <= len(self.raw) <= 520, len(self.raw))

    def test_history_epics_follow_the_plan(self):
        cal = common.Calendar()
        self.assertEqual(Counter(e["team"] for e in self.epics), {"alpha": 6, "bravo": 6})
        done = {}
        for i in self.hist:
            done.setdefault(i["epic"], []).append(common.finished_at(i).date())
        prev = {}
        for e in self.epics:
            self.assertTrue(12 <= e["size"] <= 24)
            planned = math.ceil(e["size"] / mf.RATES[e["team"]] - 1e-9)
            self.assertEqual(cal.add(common.parse_date(e["baseline_start"]), planned).isoformat(), e["committed_finish"])
            self.assertEqual(max(done[e["epic"]]).isoformat(), e["actual_finish"])
            self.assertEqual(len(done[e["epic"]]), e["size"])
            if e["team"] in prev:
                self.assertEqual(prev[e["team"]], e["baseline_start"])
            prev[e["team"]] = e["actual_finish"]
            self.assertLess(e["actual_finish"], mf.PROGRAM_START.isoformat())
        start = {e["epic"]: e["baseline_start"] for e in self.epics}
        for i in self.hist:
            if i["epic"] in start:
                self.assertLessEqual(i["created"][:10], start[i["epic"]], i["key"])

    def test_no_history_runs_backwards(self):
        for i in self.hist:
            times = [i["created"]] + [t["at"] for t in i["transitions"]]
            self.assertEqual(times, sorted(times))
        for i in self.raw:
            times = [i["fields"]["created"]] + [t["at"] for t in i["changelog"]["entries"]]
            self.assertEqual(times, sorted(times), i["key"])


if __name__ == "__main__":
    unittest.main()
