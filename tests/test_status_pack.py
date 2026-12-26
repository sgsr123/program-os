import json
import unittest

from tests.helper import REPO, RootCase, common, load_out, run


class TestPipeline(RootCase):
    def setUp(self):
        super().setUp()
        self.run_ok("scripts/make_fixtures.py", "--out", self.root / "fixtures", "--install")
        self.exp = json.loads((self.root / "fixtures/expected.json").read_text(encoding="utf-8"))

    def pack(self):
        self.run_ok("scripts/status_pack.py", "--program", "fixture")
        return (self.root / "programs/fixture/cache/2026-06-19/status-pack.json").read_bytes()

    def test_known_answers_and_repeatable_bytes(self):
        first = self.pack()
        self.assertEqual(self.pack(), first)
        p, e = json.loads(first), self.exp
        self.assertEqual([c["key"] for c in p["evidence"]["claimed"]], e["watermelons"])
        full = load_out(self.run_ok("scripts/evidence_check.py", "--program", "fixture", "--keys"))
        self.assertEqual(sorted(full["done_keys"]), e["true_done"])
        self.assertEqual(p["evidence"]["counts"]["done"], len(e["true_done"]))
        self.assertEqual([sorted(c) for c in p["dependencies"]["cycles"]], [e["cycle"]])
        self.assertEqual(p["dependencies"]["critical_path"]["keys"], e["critical_path"])
        self.assertEqual([(x["from"], x["to"]) for x in p["dependencies"]["late_edges"]], [(e["late_blocker"]["from"], e["late_blocker"]["to"])])
        self.assertTrue(set(e["aging_wip"]) <= {i["key"] for i in p["flow"]["aging_wip"]["items"]})
        self.assertEqual([i["id"] for i in p["raid"]["no_owner"]], e["raid_no_owner"])
        self.assertTrue(any(e["unmapped"]["issue"] in n for n in p["not_covered"]))
        s = p["scope"]
        self.assertEqual(s["in_scope"], s["full_history"] + 1)
        self.assertTrue(p["grounding_line"].startswith("📎 Program: fixture (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (%d/%d issues)" % (s["full_history"], s["in_scope"])))
        self.assertIn(p["rag"]["suggested"], ("green", "amber", "red"))
        self.assertTrue(p["rag"]["reasons"])

    def test_program_without_ships_says_so(self):
        (self.root / "programs/fixture/ships.jsonl").unlink()
        (self.root / "programs/fixture/cache/ships-coverage.json").unlink()
        p = json.loads(self.pack())
        self.assertIn("⚠️ not read", p["grounding_line"])
        self.assertEqual(p["evidence"]["counts"]["done"], 0)


class TestFreshness(RootCase):
    def test_stale_by_the_snapshot_not_the_wall_clock(self):
        self.write_program("a", [], {"_freshness": {"last_reviewed": "2026-06-01", "stale_after_days": 14}})
        self.write_program("b", [], {"_freshness": {"last_reviewed": "2026-06-05", "stale_after_days": 14}})
        r = run("scripts/freshness_check.py", root=self.root)
        self.assertEqual(r.returncode, 1)
        out = json.loads(r.stdout)
        self.assertEqual([(s["program"], s["days_since_review"], s["days_stale"]) for s in out["stale"]], [("a", 18, 4)])
        self.assertEqual(run("scripts/freshness_check.py", "--program", "b", root=self.root).returncode, 0)


class TestBriefing(RootCase):
    def test_lists_what_needs_attention_and_stays_short(self):
        self.run_ok("scripts/make_fixtures.py", "--out", self.root / "fixtures", "--install")
        prog = self.root / "programs/fixture"
        for n in range(60):
            common.append_jsonl(prog / "actions.jsonl", {"raised_date": "2026-06-01", "owner": "Asha Rao", "due": "2026-06-10",
                                                         "text": "t%d" % n, "source_quote": "q", "status": "open"}, "A")
        self.run_ok("scripts/outbox.py", "propose", "--tool", "x__send", "--target", "t", "--summary", "Send it", "--payload", "p")
        out = self.run_ok("scripts/briefing.py").stdout
        self.assertLess(len(out.splitlines()), 40)
        for want in ("60 overdue", "A-001", "R-003", "O-001", "No skill has run yet"):
            self.assertIn(want, out)

    def test_works_with_no_programs(self):
        self.assertIn("No programs", self.run_ok("scripts/briefing.py").stdout)


class TestOutbox(RootCase):
    def test_flow_and_illegal_moves(self):
        cmd = "git push origin x"
        self.run_ok("scripts/outbox.py", "propose", "--tool", "Bash", "--target", "origin", "--summary", "Push", "--payload", cmd)
        self.assertEqual(run("scripts/outbox.py", "executed", "O-001", root=self.root).returncode, 1)
        self.run_ok("scripts/outbox.py", "approve", "O-001")
        self.run_ok("scripts/outbox.py", "executed", "O-001")
        self.assertEqual(run("scripts/outbox.py", "approve", "O-001", root=self.root).returncode, 1)
        self.assertEqual(run("scripts/outbox.py", "reject", "O-999", root=self.root).returncode, 1)
        recs = common.read_jsonl(self.root / "operations/outbox.jsonl")
        self.assertEqual([r["status"] for r in recs], ["proposed", "approved", "executed"])
        self.assertEqual(len(recs[0]["payload_hash"]), 64)
        self.assertTrue(recs[2]["approved_at"] and recs[2]["executed_at"])


if __name__ == "__main__":
    unittest.main()
