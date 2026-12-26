import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.helper import REPO, common, run
import check_output
import check_secrets
import jsonl_check
import sync_surfaces

LINE = "📎 Program: p (fresh) | Tracker: ✅ 2026-06-19 18:00 UTC (4/5 issues) | Code/deploy: ✅ | Forecast: F-001 | Memory: 2 entries | Not covered: mail"
GOOD = LINE + "\n\n# Status\n\nAudience: director\n\nText.\n\n## Not covered\n\n- mail\n"


class TestOutput(unittest.TestCase):
    def test_good_and_each_missing_part(self):
        self.assertEqual(check_output.problems(GOOD), [])
        self.assertTrue(check_output.problems(GOOD.replace(LINE, "")))
        self.assertTrue(check_output.problems(GOOD.replace("Audience: director", "")))
        self.assertTrue(check_output.problems(GOOD.replace("## Not covered\n\n- mail\n", "")))
        self.assertTrue(check_output.problems(GOOD.replace("- mail\n", "")))
        self.assertTrue(check_output.problems(GOOD.replace("(4/5 issues)", "(some issues)")))

    def test_other_legal_forms_of_the_line(self):
        for a, b in (("Code/deploy: ✅", "Code/deploy: ⚠️ not read"), ("F-001", "n/a"), ("2 entries", "⚠️ not checked")):
            self.assertEqual(check_output.problems(GOOD.replace(a, b)), [], b)

    def test_stale_context_must_mark_every_heading(self):
        stale = GOOD.replace("(fresh)", "(stale)")
        self.assertTrue(check_output.problems(stale))
        marked = stale.replace("# Status", "# Status ⚠️ CONTEXT UNVERIFIED").replace("## Not covered", "## Not covered ⚠️ CONTEXT UNVERIFIED")
        self.assertEqual(check_output.problems(marked), [])


class TestJsonlCheck(unittest.TestCase):
    S = common.dumps(common.SCHEMAS["learning"])
    R = common.dumps(common.SCHEMAS["raid"])

    def test_faults(self):
        ok = '{"date": "d", "category": "decision", "fact": "f"}'
        chk = lambda *lines: jsonl_check.problems("\n".join(lines) + "\n", "x.jsonl")
        self.assertEqual(chk(self.S, ok), [])
        self.assertTrue(chk(ok))
        self.assertTrue(chk(self.S, "{broken"))
        self.assertTrue(chk(self.S, '{"date": "d"}'))
        self.assertTrue(chk(self.S.replace("learning", "nonsense"), ok))

    def test_repeated_ids(self):
        rec = {"id": "R-1", "type": "risk", "title": "", "owner": "", "raised_date": "", "status": "active"}
        chk = lambda *rs: jsonl_check.problems("\n".join([self.R] + [json.dumps(r) for r in rs]), "raid.jsonl")
        self.assertTrue(chk(rec, rec))
        self.assertEqual(chk(rec, dict(rec, _supersedes="2026-01-01T00:00:00Z")), [])
        self.assertTrue(chk(rec, dict(rec, _supersedes="yesterday")))
        self.assertEqual(chk(rec, dict(rec, status="archived")), [])


class TestSecrets(unittest.TestCase):
    def test_finds_tokens_env_values_and_home_paths(self):
        # built in pieces, so that this file does not trip the check itself
        bad = ["ghp" + "_" + "a1B2" * 9, "AKIA" + "ABCDEFGH12345678", "xoxb" + "-123456789012-abcdefghij",
               "ATATT" + "3xFfGF0" * 5, "-----BEGIN RSA " + "PRIVATE KEY-----", "/Us" + "ers/someone/code", "/ho" + "me/someone/code",
               "C:\\Us" + "ers\\someone\\x", 'api_token = "' + "k9" * 12 + '"']
        for text in bad:
            self.assertTrue(check_secrets.findings(text, []), text)
        self.assertTrue(check_secrets.findings("x hunter2hunter2 y", ["hunter2hunter2"]))

    def test_leaves_ordinary_text_alone(self):
        for text in ("JIRA_TOKEN and TRACKER_TOKEN are names", "see ~/program-os", "input_hash " + "ab12" * 16,
                     "https://example.com/home/page", 'token = env["JIRA_TOKEN"]'):
            self.assertEqual(check_secrets.findings(text, []), [], text)


class TestSync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for f in ("RULES.md", "CLAUDE.md"):
            shutil.copy(REPO / f, self.root / f)
        d = self.root / "skills/demo"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text('---\nname: demo\ndescription: Shows "things": use it for a demo.\nquality_gates: [a, b]\ntriggers: [demo, show me]\n---\n\nBody\n')

    def sync(self, *a):
        return run("scripts/sync_surfaces.py", *a, root=self.root)

    def test_generates_everything_and_detects_drift(self):
        self.assertEqual(self.sync("--check").returncode, 1)
        self.assertEqual(self.sync().returncode, 0)
        self.assertEqual(self.sync("--check").returncode, 0)
        inst = (self.root / ".github/copilot-instructions.md").read_text(encoding="utf-8")
        self.assertIn((self.root / "RULES.md").read_text(encoding="utf-8").strip(), inst)
        for want in ("`/demo`", "/session-boot", "generated", "RULES.md"):
            self.assertIn(want, inst)
        self.assertIn("show me", (self.root / "CLAUDE.md").read_text(encoding="utf-8"))
        prompt = (self.root / ".github/prompts/demo.prompt.md").read_text(encoding="utf-8")
        self.assertTrue(prompt.startswith('---\nagent: agent\ndescription: "Shows \\"things\\": use it for a demo."\n---\n'))
        for s in (".claude", ".github"):
            self.assertIn("Load and follow `skills/demo/SKILL.md` exactly", (self.root / s / "skills/demo/SKILL.md").read_text(encoding="utf-8"))
        (self.root / "RULES.md").write_text("changed")
        self.assertEqual(self.sync("--check").returncode, 1)

    def test_wrapper_of_a_removed_skill_is_drift(self):
        self.sync()
        shutil.rmtree(self.root / "skills/demo")
        self.assertEqual(self.sync("--check").returncode, 1)
        self.sync()
        self.assertFalse((self.root / ".github/prompts/demo.prompt.md").exists())

    def test_frontmatter(self):
        meta, body = sync_surfaces.parse_skill((self.root / "skills/demo/SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual((meta["quality_gates"], meta["name"], body.strip()), (["a", "b"], "demo", "Body"))
        with self.assertRaises(common.CheckError):
            sync_surfaces.parse_skill("no frontmatter")


class TestAppendOnly(unittest.TestCase):
    """Runs against a real, temporary git repository."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git("init", "-q")
        self.log = self.root / "memory/learnings.jsonl"
        common.write_jsonl(self.log, [{"date": "d", "category": "decision", "fact": "f"}], "learning")
        gen = self.root / "fixtures/raid.jsonl"
        common.write_jsonl(gen, [], "raid")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "x")

    def git(self, *a):
        return common.git("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null", *a, cwd=self.root)

    def check(self):
        self.git("add", "-A")
        return run("scripts/check_jsonl_append.py", root=self.root)

    def test_append_passes(self):
        with open(self.log, "a") as f:
            f.write('{"date": "e", "category": "decision", "fact": "g"}\n')
        self.assertEqual(self.check().returncode, 0)

    def test_edit_delete_and_rename_fail(self):
        self.log.write_text(self.log.read_text(encoding="utf-8").replace('"f"', '"changed"'))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("memory/learnings.jsonl", r.stderr)
        self.git("checkout", "HEAD", "--", ".")
        self.log.rename(self.root / "memory/failures.jsonl")
        self.assertEqual(self.check().returncode, 1)

    def test_generated_files_are_exempt(self):
        (self.root / "fixtures/raid.jsonl").write_text(common.dumps(common.SCHEMAS["raid"]) + " \n")
        self.assertEqual(self.check().returncode, 0)

    def test_install_git_hooks_is_idempotent(self):
        (self.root / "hooks/git").mkdir(parents=True)
        shutil.copy(REPO / "hooks/git/pre-commit", self.root / "hooks/git/pre-commit")
        for _ in range(2):
            self.assertEqual(run("scripts/install_git_hooks.py", root=self.root).returncode, 0)
        self.assertEqual(self.git("config", "core.hooksPath").stdout.strip(), b"/dev/null")   # the -c override
        self.assertEqual(common.git("config", "--local", "core.hooksPath", cwd=self.root).stdout.strip(), b"hooks/git")
        self.assertTrue(os.access(str(self.root / "hooks/git/pre-commit"), os.X_OK))


if __name__ == "__main__":
    unittest.main()
