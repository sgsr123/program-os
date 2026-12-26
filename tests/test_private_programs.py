"""Real programs stay on this machine: git ignores them, and the commit check refuses what mentions them."""
import subprocess
import unittest

from tests.helper import REPO, RootCase, common, issue, run


class TestIgnored(unittest.TestCase):
    def test_only_the_sample_program_is_visible_to_git(self):
        def ignored(p):
            return subprocess.run(["git", "check-ignore", "-q", "--no-index", p], cwd=str(REPO)).returncode == 0
        real = ["charter.json", "raid.jsonl", "stakeholders.json", "status/2026-06-19-director.md", "memos/x.md", "memory/failures.jsonl"]
        self.assertEqual([p for p in real if not ignored("programs/checkout/" + p)], [])
        self.assertEqual([ignored("programs/fixture/" + p) for p in ("charter.json", "memos/x.md", "cache/x.json")], [False, False, True])


class TestCommitCheck(RootCase):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.write_program("checkout", [issue("PAY-12"), issue("ALPHA-1")])
        common.write_json(self.root / "programs/checkout/stakeholders.json", {"people": [{"name": "Noor Haddad"}]})
        self.write_program("fixture", [issue("ALPHA-1")])

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com"] + list(args), cwd=str(self.root), check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def check(self, path, text=None):
        """Stage one file by force and run the check."""
        if text is not None:
            (self.root / path).write_text(text, encoding="utf-8")
        self.git("add", "-f", path)
        r = run("scripts/check_secrets.py", root=self.root)
        self.git("reset", "-q") if self.has_head() else self.git("rm", "-q", "--cached", "-r", ".")
        return r

    def has_head(self):
        return subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=str(self.root), stdout=subprocess.PIPE).returncode == 0

    def test_a_forced_program_file_is_refused_and_the_sample_is_not(self):
        r = self.check("programs/checkout/charter.json")
        self.assertEqual(r.returncode, 1)
        self.assertIn("programs/checkout/charter.json", r.stderr)
        self.assertEqual(self.check("programs/fixture/charter.json").returncode, 0)

    def test_lines_that_mention_a_real_program_are_refused_without_repeating_them(self):
        for line, kind in (('{"program": "checkout"}', "name of a real program"), ("PAY-7 slipped", "issue key"), ("Ask Noor Haddad", "person")):
            r = self.check("operations/note.md", line + "\n")
            self.assertEqual(r.returncode, 1, line)
            self.assertIn(kind, r.stderr)
            self.assertNotIn("PAY-7", r.stderr)
            self.assertNotIn("Noor", r.stderr)

    def test_ordinary_text_and_sample_keys_pass(self):
        r = self.check("operations/note.md", "ALPHA-1 is done. The checkouts page. UTF-8.\n")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_only_new_lines_are_judged(self):
        self.check("operations/note.md", "checkout was mentioned long ago\n")
        self.git("add", "operations/note.md")
        self.git("commit", "-q", "-m", "x")
        self.assertEqual(self.check("operations/note.md", "checkout was mentioned long ago\nnothing new\n").returncode, 0)


if __name__ == "__main__":
    unittest.main()
