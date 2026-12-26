import json
import unittest

from tests.helper import REPO, RootCase, common, make_root, run
import connector_normalize
import jira_rest
import normalize
import ships_git

MAP = {"To Do": "todo", "In Progress": "in_progress", "Done": "done"}


class TestNormalize(unittest.TestCase):
    def phrase(self, side, name="Blocks", inward="is blocked by", outward="blocks"):
        return normalize.link(side, "B-2", name, inward, outward, common.load_json(REPO / "config/sources.json")["link_phrases"])

    def test_link_direction_comes_from_the_types_own_names(self):
        self.assertEqual(self.phrase("outward"), {"type": "blocks", "direction": "outward", "other": "B-2"})
        self.assertEqual(self.phrase("inward")["direction"], "inward")
        # a type whose outward name reads the other way: this issue depends on B-2, so B-2 blocks it
        got = self.phrase("outward", "Dependency", "is depended on by", "depends on")
        self.assertEqual(got, {"type": "blocks", "direction": "inward", "other": "B-2"})
        self.assertEqual(self.phrase("outward", "Relates", "relates to", "relates to")["type"], "Relates")

    def test_unmapped_status_is_an_error_even_in_old_history(self):
        sm = normalize.StatusMap(MAP)
        with self.assertRaises(normalize.UnmappedStatus) as e:
            normalize.transitions([{"at": "2026-01-05T08:00:00Z", "from": "Limbo", "to": "Done"}], sm)
        self.assertIn("Limbo", str(e.exception))

    def test_tracker_category_is_used_and_recorded(self):
        sm = normalize.StatusMap(MAP)
        self.assertEqual(sm.category("Verifying", "indeterminate"), "in_progress")
        self.assertEqual(sm.added, {"Verifying": "in_progress"})
        self.assertEqual(sm.category("Verifying"), "in_progress")


class TestConnector(RootCase):
    def normalize(self, *extra):
        (self.root / "programs/fixture").mkdir(exist_ok=True)
        return run("scripts/sources/connector_normalize.py", "--program", "fixture", "--source", "fixture-tracker",
                   "--raw", REPO / "fixtures/raw/tracker.json", *extra, root=self.root)

    def test_unmapped_status_fails_without_the_flag(self):
        r = self.normalize()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Parked", r.stderr)
        self.assertFalse(list((self.root / "programs/fixture").glob("cache/*/issues.jsonl")))

    def test_quarantine_leaves_the_issue_out_and_lists_it(self):
        exp = json.loads((REPO / "fixtures/expected.json").read_text(encoding="utf-8"))
        r = self.normalize("--quarantine-unmapped")
        self.assertEqual(r.returncode, 0, r.stderr)
        d = self.root / "programs/fixture/cache/2026-06-19"
        meta = common.load_json(d / "snapshot-meta.json")
        issues = common.read_jsonl(d / "issues.jsonl")
        self.assertEqual([q["key"] for q in meta["quarantined"]], [exp["unmapped"]["issue"]])
        self.assertEqual(meta["reported_total"], len(issues) + 1)
        self.assertNotIn(exp["unmapped"]["issue"], {i["key"] for i in issues})

    def test_capped_history_and_short_page_are_reported(self):
        src = common.load_json(self.root / "config/sources.json")["sources"][0]
        raw = {"exported_at": "2026-06-19T18:00:00Z", "total": 5, "issues": [{"key": "A-1", "fields": {
            "issuetype": {"name": "Bug"}, "summary": "s", "status": {"name": "Done"}, "created": "2026-01-05T08:00:00Z"},
            "changelog": {"total": 9, "entries": [
                {"at": "2026-01-06T08:00:00Z", "field": "assignee", "from": "x", "to": "y"},
                {"at": "2026-01-07T08:00:00Z", "field": "status", "from": "To Do", "to": "Done"}]}}]}
        issues, meta = connector_normalize.normalize_pages([raw], src, normalize.StatusMap(MAP), False)
        self.assertFalse(issues[0]["history_complete"])
        self.assertEqual(len(issues[0]["transitions"]), 1)
        self.assertEqual((meta["fetched"], meta["reported_total"]), (1, 5))
        self.assertTrue(any("5" in g for g in meta["gaps"]))


class TestCsv(RootCase):
    def test_csv_without_history(self):
        (self.root / "programs/p").mkdir()
        f = self.root / "x.csv"
        f.write_text("Key,Kind,Name,Squad,State,Opened,Tags\nA-1,Bug,Fix it,alpha,In Progress,2026-01-05 08:00:00,a;b\n")
        self.run_ok("scripts/sources/csv_import.py", "--program", "p", "--csv", f, "--pulled-at", "2026-01-09T18:00:00Z",
                    "--map", "key=Key,type=Kind,title=Name,team=Squad,status=State,created=Opened,labels=Tags")
        i = common.read_jsonl(self.root / "programs/p/cache/2026-01-09/issues.jsonl")[0]
        self.assertEqual((i["category"], i["history_complete"], i["labels"]), ("in_progress", False, ["a", "b"]))

    def test_missing_column_is_an_error(self):
        (self.root / "programs/p").mkdir()
        f = self.root / "x.csv"
        f.write_text("Key\nA-1\n")
        r = run("scripts/sources/csv_import.py", "--program", "p", "--csv", f, "--map", "key=Key,status=State", root=self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("State", r.stderr)


class FakeJira:
    """Answers like Jira Cloud v3: token paging, a capped embedded history, one 429."""

    def __init__(self, new_search=True):
        self.calls, self.limited, self.new_search = [], False, new_search

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url))
        issue = lambda n: {"id": str(n), "key": "A-%d" % n, "fields": {
            "issuetype": {"name": "Story"}, "summary": "s", "created": "2026-01-05T08:00:00.000+0000",
            "status": {"name": "Done", "statusCategory": {"key": "done"}}, "labels": [], "fixVersions": [],
            "issuelinks": [], "parent": {"key": "A-100"}}}
        if url.endswith("/status"):
            return 200, {}, [{"name": "To Do", "statusCategory": {"key": "new"}}, {"name": "Done", "statusCategory": {"key": "done"}},
                             {"name": "Doing", "statusCategory": {"key": "indeterminate"}}]
        if "/search/approximate-count" in url:
            return 200, {}, {"count": 2}
        if "/search/jql" in url:
            if not self.new_search:
                return 404, {}, {}
            if "nextPageToken=t2" in url:
                return 200, {}, {"issues": [issue(2)], "isLast": True}
            return 200, {}, {"issues": [issue(1)], "nextPageToken": "t2", "isLast": False}
        if "/search?" in url:
            start = 1 if "startAt=1" in url else 0
            return 200, {}, {"issues": [issue(start + 1)], "total": 2, "startAt": start, "maxResults": 1}
        if "/changelog" in url:
            if not self.limited:
                self.limited = True
                return 429, {"Retry-After": "0"}, {}
            item = lambda f, a, b, at: {"created": at, "items": [{"field": f, "fromString": a, "toString": b}]}
            if "startAt=1" in url:
                return 200, {}, {"values": [item("status", "Doing", "Done", "2026-01-07T08:00:00.000+0000"),
                                            item("Key", "OLD-7", "A-1", "2026-01-07T09:00:00.000+0000")], "isLast": True, "total": 3}
            return 200, {}, {"values": [item("status", "To Do", "Doing", "2026-01-06T08:00:00.000+0000")], "isLast": False, "total": 3}
        raise AssertionError(url)


class TestJira(unittest.TestCase):
    def pull(self, fake):
        c = jira_rest.Client("https://example.atlassian.net", "e", "t", fetch=fake, sleep=lambda s: None)
        return jira_rest.pull(c, "project = A", normalize.StatusMap(MAP), {}, "2026-01-09T18:00:00Z", False)

    def test_full_paging_history_backoff_and_moves(self):
        fake = FakeJira()
        issues, meta = self.pull(fake)
        self.assertEqual([i["key"] for i in issues], ["A-1", "A-2"])
        self.assertEqual([t["to_cat"] for t in issues[0]["transitions"]], ["in_progress", "done"])
        self.assertTrue(issues[0]["history_complete"])
        self.assertEqual(issues[0]["previous_keys"], ["OLD-7"])
        self.assertEqual(issues[0]["epic"], "A-100")
        self.assertEqual((meta["fetched"], meta["reported_total"], meta["gaps"]), (2, 2, []))

    def test_falls_back_to_the_old_search(self):
        fake = FakeJira(new_search=False)
        issues, meta = self.pull(fake)
        self.assertEqual(len(issues), 2)
        self.assertTrue(any("/search?" in u for _, u in fake.calls))

    def test_refuses_plain_http(self):
        with self.assertRaises(common.CheckError):
            jira_rest.Client("http://jira.example.com", "", "t")


class TestShips(RootCase):
    def test_links_by_key_deploys_by_sha_and_is_idempotent(self):
        (self.root / "programs/fixture").mkdir()
        args = ["scripts/sources/ships_git.py", "--program", "fixture", "--log-file", REPO / "fixtures/raw/git-merges.log",
                "--deploys", REPO / "fixtures/raw/deploys.json"]
        self.run_ok(*args)
        p = self.root / "programs/fixture/ships.jsonl"
        first = p.read_bytes()
        self.run_ok(*args)
        self.assertEqual(p.read_bytes(), first)
        exp = json.loads((REPO / "fixtures/expected.json").read_text(encoding="utf-8"))
        ships = common.read_jsonl(p)
        merged = {s["ref"] for s in ships if s["kind"] == "merge"}
        deployed = {s["ref"] for s in ships if s["kind"] == "deploy"}
        self.assertEqual(merged - deployed, set(exp["watermelons_no_deploy"]))
        self.assertFalse(merged & set(exp["watermelons_no_merge"]))
        self.assertEqual(common.load_json(self.root / "programs/fixture/cache/ships-coverage.json")["deploy"], "covered")

    def test_no_deploy_source_is_not_covered(self):
        (self.root / "programs/p").mkdir()
        f = self.root / "log"
        f.write_text("aaa\x1f2026-01-05T08:00:00+00:00\x1fMerge branch 'chore'\nbbb\x1f2026-01-06T08:00:00Z\x1fMerge AB-1 and AB-2\n")
        self.run_ok("scripts/sources/ships_git.py", "--program", "p", "--log-file", f)
        cov = common.load_json(self.root / "programs/p/cache/ships-coverage.json")
        self.assertEqual((cov["deploy"], cov["merges_read"], cov["merges_without_key"]), ("not covered", 2, 1))
        self.assertEqual({s["ref"] for s in common.read_jsonl(self.root / "programs/p/ships.jsonl")}, {"AB-1", "AB-2"})

    def test_reads_a_real_clone_and_its_release_tags(self):
        repo = self.root / "clone"
        repo.mkdir()
        g = lambda *a: common.git("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null", *a, cwd=repo)
        g("init", "-q", "-b", "main")
        g("commit", "-q", "--allow-empty", "-m", "root")
        for k in ("A-1", "A-2"):
            g("checkout", "-q", "-b", "feature/" + k, "main")
            g("commit", "-q", "--allow-empty", "-m", "work")
            g("checkout", "-q", "main")
            g("merge", "-q", "--no-ff", "feature/" + k, "-m", "Merge branch 'feature/%s'" % k)
            if k == "A-1":
                g("tag", "v1.0")
        recs, cov = ships_git.collect(repo=repo, deploy_tags="v*", pattern=r"[A-Z]+-\d+")
        self.assertEqual({(r["ref"], r["kind"]) for r in recs}, {("A-1", "merge"), ("A-1", "deploy"), ("A-2", "merge")})
        self.assertEqual(cov["deploy"], "covered")

    def test_gh_count_is_compared_with_the_total(self):
        prs = [{"number": 1, "mergedAt": "2026-01-05T08:00:00Z", "mergeCommit": {"oid": "abc"}, "headRefName": "A-1-x", "title": "t"}]
        recs, cov = ships_git.from_gh(prs, 3, r"[A-Z]+-\d+")
        self.assertEqual(recs[0]["ref"], "A-1")
        self.assertIn("1 of 3", cov["gaps"][0])


if __name__ == "__main__":
    unittest.main()
