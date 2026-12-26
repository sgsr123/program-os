"""API-key connections: keys stay in .env, never cross to another host, and never print."""
import http.server
import json
import os
import ssl
import subprocess
import sys
import threading
import unittest

from tests.helper import REPO, RootCase, common
import check_connections
import check_secrets
import confluence_rest
import jira_rest
import rest_pull
import ships_git
import webapi

KEY = "k3y-that-must-not-leak"


def serve(handler):
    s = http.server.HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def handler(status, headers, body, seen):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    return H


class TestWebApi(unittest.TestCase):
    def test_a_redirect_to_another_host_never_gets_the_key(self):
        seen_b, seen_a = [], []
        b = serve(handler(200, {}, b"{}", seen_b))
        a = serve(handler(302, {"Location": "http://127.0.0.1:%d/x" % b.server_port}, b"", seen_a))
        try:
            with self.assertRaises(common.CheckError) as e:
                webapi.http_fetch("GET", "http://127.0.0.1:%d/" % a.server_port, {"Authorization": KEY}, None)
        finally:
            for s in (a, b):
                s.shutdown()
                s.server_close()
        self.assertEqual((seen_a, seen_b), ([KEY], []))
        self.assertNotIn(KEY, str(e.exception))

    def test_certificates_are_checked_and_roots_are_present(self):
        ctx = webapi.tls_context()
        self.assertEqual((ctx.verify_mode, ctx.check_hostname), (ssl.CERT_REQUIRED, True))

    def test_a_login_page_instead_of_json_is_an_error(self):
        s = serve(handler(200, {}, b"<html>Sign in</html>", []))
        try:
            with self.assertRaises(common.CheckError) as e:
                webapi.http_fetch("GET", "http://127.0.0.1:%d/" % s.server_port, {}, None)
        finally:
            s.shutdown()
            s.server_close()
        self.assertIn("not JSON", str(e.exception))

    def test_refuses_plain_http_and_links_to_another_host(self):
        with self.assertRaises(common.CheckError):
            webapi.Client("http://x.example.com", {}, "X")
        c = webapi.Client("https://x.example.com/api", {}, "X", fetch=lambda *a: (200, {}, {}))
        with self.assertRaises(common.CheckError):
            c.call("https://evil.example.com/next")

    def test_a_refused_key_says_so_without_printing_it(self):
        c = webapi.Client("https://x.example.com", {"Authorization": KEY}, "Jira", fetch=lambda *a: (401, {}, {}))
        with self.assertRaises(common.CheckError) as e:
            c.call("/me")
        self.assertIn("refused the key", str(e.exception))
        self.assertNotIn(KEY, str(e.exception))


STORAGE = ("<h2>Decisions</h2><p>Launch on <strong>3&nbsp;August</strong>.</p><ul><li><p>One</p></li><li>Two</li></ul>"
           "<table><tbody><tr><th>Owner</th><td>Kai</td></tr></tbody></table>"
           "<ac:structured-macro ac:name=\"code\"><ac:parameter ac:name=\"language\">py</ac:parameter>"
           "<ac:plain-text-body><![CDATA[a < b]]></ac:plain-text-body></ac:structured-macro>")


class FakeConfluence:
    def __init__(self):
        self.urls = []

    def __call__(self, method, url, headers, body):
        self.urls.append(url)
        assert method == "GET", "Confluence is read-only here"
        if "/content/search" in url:
            if "cursor=c2" in url:
                return 200, {}, {"results": [{"id": "12", "type": "page"}], "_links": {}}
            return 200, {}, {"results": [{"id": "11", "type": "page"}, {"id": "9", "type": "attachment"}],
                             "_links": {"next": "/rest/api/content/search?cql=x&cursor=c2"}}
        pid = url.split("?")[0].rsplit("/", 1)[-1]
        return 200, {}, {"id": pid, "title": "Page " + pid, "version": {"number": 4, "createdAt": "2026-06-18T10:00:00.000Z"},
                         "body": {"storage": {"value": STORAGE}}, "_links": {"webui": "/spaces/A/pages/" + pid}}


class TestConfluence(RootCase):
    def test_storage_format_becomes_readable_text(self):
        t = confluence_rest.to_text(STORAGE)
        self.assertIn("## Decisions", t)
        self.assertIn("Launch on 3 August.", t)
        self.assertIn("- One\n- Two", t)
        self.assertIn("Owner | Kai", t)
        self.assertIn("a < b", t)
        self.assertNotIn("py\n", t)

    def test_search_pages_to_the_end_and_saves_each_page(self):
        fake = FakeConfluence()
        c = confluence_rest.connect({"CONFLUENCE_BASE_URL": "https://x.atlassian.net", "CONFLUENCE_EMAIL": "e",
                                     "CONFLUENCE_TOKEN": KEY}, fetch=fake)
        ids = confluence_rest.search(c, "space = A")
        self.assertEqual(ids, ["11", "12"])
        out = confluence_rest.save(c, ids, self.root / "docs")
        self.assertEqual([p.name for p in out], ["confluence-11.md", "confluence-12.md"])
        text = out[0].read_text(encoding="utf-8")
        self.assertIn("Page 11", text)
        self.assertIn("version 4, 2026-06-18", text)
        self.assertIn("https://x.atlassian.net/wiki/spaces/A/pages/11", text)
        self.assertTrue(all(u.startswith("https://x.atlassian.net/wiki/") for u in fake.urls))

    def test_the_jira_key_is_reused_only_on_the_same_site(self):
        env = {"JIRA_BASE_URL": "https://x.atlassian.net", "JIRA_EMAIL": "e", "JIRA_TOKEN": KEY}
        self.assertEqual(confluence_rest.settings(env), ("https://x.atlassian.net/wiki", "e", KEY))
        with self.assertRaises(common.CheckError):
            confluence_rest.settings(dict(env, CONFLUENCE_BASE_URL="https://other.example.com"))

    def test_data_center_uses_its_own_paths_and_a_bearer_token(self):
        c = confluence_rest.connect({"CONFLUENCE_BASE_URL": "https://wiki.example.com", "CONFLUENCE_TOKEN": KEY}, fetch=None)
        self.assertEqual((c.cloud, c.base, c.headers["Authorization"]), (False, "https://wiki.example.com", "Bearer " + KEY))


FM = {"records": "", "key": "ref", "type": "kind", "title": "title", "status": "state", "created": "created_at"}


class TestRestPull(unittest.TestCase):
    def source(self, **api):
        return {"id": "t", "field_map": FM, "api": dict({"base_url": "https://t.example.com/v1", "path": "/issues",
                "token_env": "T_TOKEN", "header": "PRIVATE-TOKEN", "prefix": ""}, **api)}

    def test_sends_the_key_from_env_and_reads_every_page(self):
        calls = []

        def fetch(method, url, headers, body):
            calls.append((method, url, headers["PRIVATE-TOKEN"]))
            return 200, {}, [{"ref": "A-%d" % n} for n in ((1, 2) if "page=1" in url else (3,))]
        s = self.source(paging={"kind": "page", "param": "page", "size_param": "per_page", "size": 2})
        pages = rest_pull.pull(s, {"T_TOKEN": KEY}, fetch=fetch)
        self.assertEqual([len(p) for p in pages], [2, 1])
        self.assertEqual({(m, k) for m, _, k in calls}, {("GET", KEY)})

    def test_cursor_and_link_paging(self):
        def cursor(method, url, headers, body):
            return 200, {}, {"items": [1], "next": None if "after=n2" in url else "n2"}
        s = self.source(paging={"kind": "cursor", "param": "after", "next": "next"})
        self.assertEqual(len(rest_pull.pull(s, {"T_TOKEN": KEY}, fetch=cursor)), 2)

        def link(method, url, headers, body):
            return 200, {} if "p=2" in url else {"Link": '<https://t.example.com/v1/issues?p=2>; rel="next"'}, [1]
        self.assertEqual(len(rest_pull.pull(self.source(paging={"kind": "link"}), {"T_TOKEN": KEY}, fetch=link)), 2)

    def test_a_repeated_cursor_stops_with_an_error(self):
        s = self.source(paging={"kind": "cursor", "param": "after", "next": "next"})
        with self.assertRaises(common.CheckError):
            rest_pull.pull(s, {"T_TOKEN": KEY}, fetch=lambda *a: (200, {}, {"next": "same"}))

    def test_a_missing_key_is_named_and_a_pasted_one_is_refused(self):
        with self.assertRaises(common.CheckError) as e:
            rest_pull.pull(self.source(), {}, fetch=None)
        self.assertIn("T_TOKEN", str(e.exception))
        with self.assertRaises(common.CheckError) as e:
            rest_pull.pull(self.source(token_env="glpat-" + KEY), {}, fetch=None)
        self.assertNotIn(KEY, str(e.exception))


class TestRestPullEndToEnd(RootCase):
    def test_one_command_goes_from_the_api_to_a_snapshot(self):
        cfg = common.load_json(self.root / "config/sources.json")
        cfg["sources"].append({"id": "t", "field_map": FM, "api": {"base_url": "https://t.example.com", "path": "/issues", "token_env": "T_TOKEN"}})
        common.write_json(self.root / "config/sources.json", cfg)
        (self.root / ".env").write_text("T_TOKEN=%s\n" % KEY)
        (self.root / "programs/p").mkdir()
        code = ("import sys; sys.path[:0] = ['scripts/lib', 'scripts/sources']; import webapi, common\n"
                "def fetch(m, u, h, b):\n"
                "    assert h['Authorization'] == 'Bearer %s'\n"
                "    return 200, {}, [{'ref': 'A-1', 'kind': 'Bug', 'title': 't', 'state': 'Done', 'created_at': '2026-01-05T08:00:00Z'}]\n"
                "webapi.http_fetch = fetch\nimport rest_pull\n"
                "sys.argv = ['x', '--program', 'p', '--source', 't']; common.run_main(rest_pull.main)" % KEY)
        r = subprocess.run([sys.executable, "-c", code], cwd=str(REPO), env=dict(os.environ, PROGRAM_OS_ROOT=str(self.root)),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("1 issues, 0 with full history", r.stdout)
        saved = "".join(p.read_text(encoding="utf-8") for p in (self.root / "programs/p").rglob("*") if p.is_file())
        self.assertNotIn(KEY, r.stdout + saved)


class TestEnvFile(RootCase):
    def test_gh_gets_its_key_from_dotenv(self):
        env = ships_git.gh_env({"GH_TOKEN": KEY, "JIRA_TOKEN": "other", "GH_HOST": ""})
        self.assertEqual(env["GH_TOKEN"], KEY)
        self.assertNotEqual(env.get("JIRA_TOKEN"), "other")

    def test_every_env_file_but_the_template_is_ignored(self):
        def ignored(name):
            return subprocess.run(["git", "check-ignore", "-q", name], cwd=str(REPO)).returncode == 0
        self.assertEqual([ignored(n) for n in (".env", ".env.local", ".env.prod", ".env.example")], [True, True, True, False])

    def test_the_commit_check_refuses_env_files_even_when_forced(self):
        self.assertEqual([check_secrets.is_env_file(p) for p in (".env", "a/.env.local", ".env.example", "env.py")],
                         [True, True, False, False])

    def test_the_template_holds_names_and_no_values(self):
        for line in (REPO / ".env.example").read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                self.assertRegex(line, r"^[A-Z_]+=$")

    def test_checker_reports_each_result_and_never_the_key(self):
        def fetch(method, url, headers, body):
            return (200, {}, {}) if "/myself" in url else (401, {}, {})
        env = {"JIRA_BASE_URL": "https://x.atlassian.net", "JIRA_EMAIL": "e", "JIRA_TOKEN": KEY}
        rows = {r[0]: r[1:] for r in check_connections.check(env, [], fetch=fetch, gh_ok=lambda env: None)}
        self.assertEqual(rows["jira"][0], "ok")
        self.assertEqual(rows["confluence"][0], "failed")
        self.assertEqual(rows["github"][0], "not set")
        self.assertNotIn(KEY, json.dumps(rows))


if __name__ == "__main__":
    unittest.main()
