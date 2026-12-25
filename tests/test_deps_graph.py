import unittest

from tests.helper import RootCase, common, issue, load_out
import deps_graph

CAL = common.Calendar()
NOW = "2026-06-19T18:00:00Z"


def done(n, days=3, type="Story"):
    start = CAL.add(common.parse_date("2026-05-29"), -(days - 1)).isoformat()
    return [issue("D-%s-%d" % (type, k), [(start + "T09:00:00Z", "in_progress"), ("2026-05-29T15:00:00Z", "done")], type=type) for k in range(n)]


class TestDeps(unittest.TestCase):
    def test_both_ends_of_a_link_make_one_edge_and_direction_holds(self):
        a = issue("A-1", links=[("outward", "B-1")])
        b = issue("B-1", links=[("inward", "A-1")], team="bravo")
        g = deps_graph.analyse(done(5) + [a, b], [], NOW, CAL)
        self.assertEqual([(e["from"], e["to"]) for e in g["open_edges"]], [("A-1", "B-1")])
        self.assertEqual(g["critical_path"]["keys"], ["A-1", "B-1"])
        self.assertEqual(len(g["cross_team_edges"]), 1)

    def test_finds_every_cycle_once(self):
        ring = lambda ks: [issue(k, links=[("outward", n)]) for k, n in zip(ks, ks[1:] + ks[:1])]
        g = deps_graph.analyse(done(5) + ring(["A-1", "A-2", "A-3"]) + ring(["B-1", "B-2"]) + [issue("C-1", links=[("inward", "A-1")])], [], NOW, CAL)
        self.assertEqual(sorted(map(sorted, g["cycles"])), [["A-1", "A-2", "A-3"], ["B-1", "B-2"]])
        self.assertIsNone(g["finish_p85"]["C-1"])       # waits on a cycle, so it has no finish

    def test_p85_finish_uses_remaining_work_plus_latest_blocker(self):
        started = issue("A-1", [("2026-06-18T09:00:00Z", "in_progress")], links=[("outward", "A-2")])   # age 2 of 3
        old = issue("A-3", [("2026-06-01T09:00:00Z", "in_progress")], links=[("outward", "A-2")])       # past its P85: 0 left
        g = deps_graph.analyse(done(5) + [started, old, issue("A-2")], [], NOW, CAL)
        self.assertEqual(g["finish_p85"]["A-1"], "2026-06-22")
        self.assertEqual(g["finish_p85"]["A-3"], "2026-06-19")
        self.assertEqual(g["finish_p85"]["A-2"], "2026-06-25")

    def test_late_edge_and_missing_owner_or_need_by(self):
        issues = done(5) + [issue("A-1", links=[("outward", "B-1"), ("outward", "C-1")]), issue("B-1", team="bravo"), issue("C-1", team="charlie")]
        reg = [{"id": "DEP-1", "from_issue": "A-1", "to_issue": "B-1", "link_type": "blocks", "need_by": "2026-06-22", "owner": "Asha", "status": "open"}]
        g = deps_graph.analyse(issues, reg, NOW, CAL)
        self.assertEqual([(e["from"], e["to"], e["blocker_p85_finish"]) for e in g["late_edges"]], [("A-1", "B-1", "2026-06-24")])
        self.assertEqual([(e["to"], e["missing"]) for e in g["cross_team_incomplete"]], [("C-1", ["owner", "need_by"])])

    def test_finished_blockers_do_not_count_and_register_only_edges_are_named(self):
        d = done(5)
        d[0]["links"] = [{"type": "blocks", "direction": "outward", "other": "A-1"}]
        reg = [{"id": "DEP-1", "from_issue": "A-2", "to_issue": "A-1", "link_type": "blocks", "need_by": "2026-07-30"},
               {"id": "DEP-2", "from_issue": "X-9", "to_issue": "A-1", "link_type": "blocks"}]
        g = deps_graph.analyse(d + [issue("A-1"), issue("A-2")], reg, NOW, CAL)
        self.assertEqual([(e["from"], e["to"]) for e in g["open_edges"]], [("A-2", "A-1")])
        self.assertEqual(g["in_register_not_in_tracker"], ["DEP-1", "DEP-2"])
        self.assertEqual(g["links_outside_snapshot"], ["X-9"])


if __name__ == "__main__":
    unittest.main()
