"""Meaning search against a stand-in Ollama: what is embedded, when, and what search says when it cannot be."""
import json
import os
import shutil
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from tests.helper import common
from tests.test_search_index import IndexCase
import embeddings
import search_index as si

SAME = [{"supplier", "vendor"}, {"paperwork", "contract", "certificate"}, {"undo", "rollback"}]


class Fake(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.models = [{"name": common.load_json(common.ROOT / "config/search.json")["model"], "digest": "d1"}]
        self.asked, self.fail, self.delay, self.size = [], 0, 0, 0
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()

    def vector(self, text):
        have = set(si.words(text))
        return [1.0 if group & have else 0.0 for group in SAME] + [0.1] * (1 + self.size)


class Handler(BaseHTTPRequestHandler):
    def reply(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply({"models": self.server.models})

    def do_POST(self):
        texts = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["input"]
        time.sleep(self.server.delay)
        if self.server.fail:
            return self.reply({"error": "out of memory"}, 500)
        self.server.asked.append(texts)
        self.reply({"embeddings": [self.server.vector(t) for t in texts]})

    def log_message(self, *a):
        pass


class MeaningCase(IndexCase):
    def setUp(self):
        super().setUp()
        self.ollama = Fake()
        self.addCleanup(self.ollama.server_close)
        self.addCleanup(self.ollama.shutdown)
        p = mock.patch.dict(os.environ, {"OLLAMA_HOST": "127.0.0.1:%d" % self.ollama.server_port})
        p.start()
        self.addCleanup(p.stop)
        self.risk("R-001", "Vendor certificate slips")
        self.risk("R-002", "Rollback not rehearsed")

    def near(self, query="supplier paperwork", slugs=("pay",), **kw):
        found = si.search(query, list(slugs), False, meaning=True, **kw)
        return [d["where"].split()[-1] for d in found.near], found.note

    def texts(self):
        """Everything embedded for storage since the last call."""
        out = [t for batch in self.ollama.asked for t in batch if not t.startswith("Represent")]
        self.ollama.asked.clear()
        return out


class TestFinds(MeaningCase):
    def test_other_words_for_the_same_thing(self):
        found = si.search("supplier paperwork", ["pay"], False, meaning=True)
        self.assertEqual((found.hits, found.note), ([], ""))
        self.assertEqual(found.near[0]["id"], "R-001")

    def test_word_matches_do_not_change(self):
        for q in ("certificate", "R-002", "vendor rollback"):
            a, b = si.search(q, ["pay"], False), si.search(q, ["pay"], False, meaning=True)
            self.assertEqual([d["where"] for d in a.hits], [d["where"] for d in b.hits])

    def test_scope_filters_and_old_versions_hold_here_too(self):
        self.risk("R-009", "Vendor contract of the other program", program="ship")
        self.risk("R-003", "Contract unsigned", owner="", due_date="2026-06-10")
        self.assertNotIn("R-009", self.near()[0])
        self.assertIn("R-009", self.near(slugs=("pay", "ship"))[0])
        self.assertEqual(self.near(owner="none")[0], ["R-003"])
        self.risk("R-001", "Nothing to see", _supersedes="2026-06-02T00:00:00Z")
        self.assertEqual(self.near()[0][0], "R-003")
        self.assertEqual(len(self.near()[0]), len(set(self.near()[0])))

    def test_filters_alone_ask_nothing_of_the_model(self):
        self.assertEqual(self.near("", owner="asha"), ([], ""))
        self.assertEqual(self.ollama.asked, [])

    def test_the_two_kinds_are_told_apart_and_no_match_is_still_said(self):
        out = self.run_ok("scripts/knowledge.py", "search", "supplier paperwork", "--program", "pay").stdout
        self.assertIn("no match", out)
        self.assertLess(out.index("no match"), out.index("Closest in meaning"))
        self.assertIn("may be unrelated", out)
        self.assertIn("R-001", out)
        out = self.run_ok("scripts/knowledge.py", "search", "certificate", "--program", "pay").stdout
        self.assertEqual(out.count("raid.jsonl R-001"), 1)           # not repeated in the second group
        out = self.run_ok("scripts/knowledge.py", "search", "supplier", "--program", "pay", "--words-only").stdout
        self.assertNotIn("Closest", out)


class TestStaysCurrent(MeaningCase):
    def test_only_new_text_is_embedded(self):
        self.near()
        self.assertEqual(len(self.texts()), 3)
        self.near()
        self.assertEqual(self.texts(), [])
        self.risk("R-003", "Contract unsigned")
        self.near()
        self.assertEqual(len(self.texts()), 1)

    def test_text_that_only_moved_is_not_embedded_again(self):
        p = self.memo("# Memo\n\n## Vendor\n\nCalled.\n")
        self.near()
        self.texts()
        p.write_text("# Memo\n\n\n\n## Vendor\n\nCalled.\n", encoding="utf-8")
        self.near()
        self.assertEqual([t for t in self.texts() if "Vendor" in t], [])

    def test_a_code_change_keeps_the_embeddings_of_every_program(self):
        self.near(slugs=("pay", "ship"))
        self.texts()
        with mock.patch.object(si, "version", lambda: "another"):
            self.near()
            self.near(slugs=("pay", "ship"))
        self.assertEqual(self.texts(), [])

    def test_another_model_embeds_everything_again(self):
        self.near()
        self.texts()
        self.ollama.models[0]["digest"], self.ollama.size = "d2", 3
        self.assertEqual(self.near()[0][0], "R-001")
        self.assertEqual(len(self.texts()), 3)

    def test_a_deleted_program_takes_its_embeddings_with_it(self):
        self.risk(title="Only here", program="ship")
        self.near(slugs=("pay", "ship"))
        count = lambda: si.use(lambda con: con.execute("SELECT count(*) FROM vector").fetchone()[0])
        self.assertEqual(count(), 4)
        shutil.rmtree(self.ship)
        self.near()
        self.assertEqual(count(), 3)

    def test_the_health_check_counts_but_does_not_embed(self):
        r = self.run_ok("scripts/knowledge.py", "index", "--check")
        self.assertIn("0 of 4", r.stdout)
        self.assertEqual(self.ollama.asked, [])

    def test_a_big_backlog_does_not_hold_up_a_search(self):
        for n in range(10, 210):
            self.risk("R-%03d" % n, "Item %d" % n)
        self.ollama.delay = 0.15
        with mock.patch.object(si, "PATIENCE", 0.3):
            began = time.time()
            _, note = self.near()
        self.assertLess(time.time() - began, 3)
        self.assertRegex(note, r"\d+ of 203 entries")
        self.assertIn("knowledge.py index", note)
        self.ollama.delay = 0
        r = self.run_ok("scripts/knowledge.py", "index")
        self.assertIn("204 of 204", r.stdout)                 # the other program's charter too
        self.assertEqual(self.near()[1], "")


class TestSaysWhenItCannot(MeaningCase):
    def skipped(self, why):
        names, note = self.near("certificate")
        self.assertEqual(names, [])
        self.assertIn(why, note)
        self.assertEqual(len(si.search("certificate", ["pay"], False, meaning=True).hits), 1)

    def test_not_running(self):
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": "127.0.0.1:9"}):
            self.skipped("Ollama is not running")
            out = self.run_ok("scripts/knowledge.py", "search", "certificate", "--program", "pay").stdout
            self.assertIn("Searched by words only", out)

    def test_model_absent(self):
        self.ollama.models = []
        self.skipped("ollama pull")

    def test_nothing_leaves_this_machine(self):
        for host in ("https://ollama.example.com", "10.0.0.4:11434", "localhost.example.com"):
            with mock.patch.dict(os.environ, {"OLLAMA_HOST": host}):
                self.skipped("on this machine")
        self.ollama.models[0]["remote_host"] = "https://ollama.com"
        self.skipped("runs elsewhere")
        self.assertEqual(self.ollama.asked, [])

    def test_local_addresses(self):
        for given, want in (("", "http://127.0.0.1:11434"), ("0.0.0.0", "http://127.0.0.1:11434"), ("localhost:5", "http://localhost:5"), ("http://127.0.0.1:7/", "http://127.0.0.1:7"), ("[::1]:8", "http://[::1]:8")):
            with mock.patch.dict(os.environ, {"OLLAMA_HOST": given}):
                self.assertEqual(embeddings.address(), want)

    def test_errors_and_bad_answers(self):
        self.ollama.fail = 1
        self.skipped("out of memory")
        self.ollama.fail = 0
        for bad in (lambda t: [], lambda t: [0.0, 0.0], lambda t: ["x"], lambda t: [float("nan"), 1.0]):
            with mock.patch.object(self.ollama, "vector", bad):
                self.skipped("not usable")

    def test_switched_off_in_the_config(self):
        cfg = common.load_json(self.root / "config/search.json")
        common.write_json(self.root / "config/search.json", dict(cfg, meaning=False))
        self.skipped("switched off")


if __name__ == "__main__":
    unittest.main()
