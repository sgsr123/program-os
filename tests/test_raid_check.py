import json
import unittest

from tests.helper import REPO, common
import raid_check


class TestRaid(unittest.TestCase):
    def test_fixture_faults_and_nothing_else(self):
        exp = json.loads((REPO / "fixtures/expected.json").read_text(encoding="utf-8"))
        r = raid_check.check(common.read_jsonl(REPO / "fixtures/raid.jsonl"), exp["as_of"])
        self.assertEqual([i["id"] for i in r["no_owner"]], exp["raid_no_owner"])
        self.assertEqual([i["id"] for i in r["past_trigger"]], exp["raid_past_trigger"])
        for k in ("no_trigger", "no_due_date", "past_due", "untouched"):
            self.assertEqual(r[k], [], k)
        self.assertEqual(r["gate_failures"], exp["raid_no_owner"])
        self.assertEqual((r["lead_time_days"]["n"], r["lead_time_days"]["median"]), (2, 24))

    def test_untouched_past_due_and_closed_items(self):
        base = {"type": "risk", "title": "t", "owner": "o", "trigger": "x", "due_date": "2026-06-01", "status": "active"}
        r = raid_check.check([dict(base, id="R-1", raised_date="2026-05-01"),
                              dict(base, id="R-2", raised_date="2026-05-01", updated="2026-06-10T00:00:00Z"),
                              dict(base, id="R-3", raised_date="2026-05-01", roam="resolved")], "2026-06-19T18:00:00Z")
        self.assertEqual([i["id"] for i in r["untouched"]], ["R-1"])
        self.assertEqual([i["id"] for i in r["past_due"]], ["R-1", "R-2"])


if __name__ == "__main__":
    unittest.main()
