"""What differs on Windows and can be checked anywhere."""
import json
import re
import unittest

from tests.helper import REPO, RootCase, common, run
import outward_guard

WRITES = [
    "git push", "git.exe push origin main", '& "C:\\Program Files\\Git\\cmd\\git.exe" push', "& C:\\Git\\cmd\\git.exe push", "GIT PUSH", "if ($ok) {git push}",
    "$r = git push", "$r=git push", "git status; git push", "git `\n push", 'Write-Output "$(git push)"', "cmd /c git push", 'cmd.exe /c "git push"',
    'powershell -Command "git push"', "pwsh -NoProfile -c git push", "Start-Process git -ArgumentList push",
    "Start-Process -FilePath git -ArgumentList 'push','origin'", 'iex "git push"', "Invoke-Expression 'git push'",
    "Invoke-RestMethod -Method Post -Uri https://example.com", "irm https://example.com -Method:PUT", "Invoke-WebRequest https://example.com -Body $b",
    "iwr https://example.com -InFile a.txt", "curl https://example.com -Method Delete", "curl.exe -X POST https://example.com",
    "gh.exe pr create --title x", "Send-MailMessage -To a@example.com", "$x | ForEach-Object { gh issue close $_ }", "wsl git push", "git push 'unclosed"]
READS = [
    "git status", "Get-Content C:\\new\\push.txt", "Select-String 'git push' notes.md", "Invoke-RestMethod https://example.com/data",
    "irm https://example.com -Method Get", "Invoke-WebRequest https://example.com -OutFile a.html", "git commit -m 'push the button'",
    "Get-ChildItem | ForEach-Object { $_.Name }", "gh pr list", 'Write-Output "a `"git push`" b"', "Start-Process notepad",
    "py -3 scripts\\outbox.py propose --tool PowerShell --target origin --summary Push --payload 'git push origin x'"]


class TestGuard(RootCase):
    def test_powershell_writes_are_seen_and_reads_are_not(self):
        self.assertEqual([t for t in WRITES if not outward_guard.command_writes(t, powershell=True)], [])
        self.assertEqual([t for t in READS if outward_guard.command_writes(t, powershell=True)], [])

    def test_windows_programs_started_from_bash(self):
        for text in ("git.exe push", "'/c/Program Files/Git/cmd/git.exe' push", 'powershell -Command "git push"', "cmd //c git push",
                     "powershell.exe -c 'irm https://example.com -Method Post'"):
            self.assertTrue(outward_guard.command_writes(text), text)

    def test_an_approval_given_for_one_shell_holds_in_the_other(self):
        def guard():
            event = json.dumps({"tool_name": "PowerShell", "tool_input": {"command": "git push origin x"}})
            return run("hooks/claude/outward_guard.py", root=self.root, stdin=event).returncode
        self.assertEqual(guard(), 2)
        self.run_ok("scripts/outbox.py", "propose", "--tool", "Bash", "--target", "origin", "--summary", "s", "--payload", "git push origin x")
        self.run_ok("scripts/outbox.py", "approve", "O-001")
        self.assertEqual(guard(), 0)


class TestFiles(unittest.TestCase):
    def test_scripts_write_the_same_bytes_everywhere(self):
        """Python on Windows turns each new line into two characters unless told not to, and that changes every hash."""
        for p in sorted((REPO / "scripts").rglob("*.py")):
            text = p.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"(?<!common)\.write_text\(", text), "%s: use common.write_text" % p.name)
            for call in re.findall(r'open\([^)\n]*"[wa]"[^)\n]*\)', text):
                self.assertIn("newline=", call, p.name)

    def test_nothing_is_read_in_the_machines_own_encoding(self):
        for d in ("scripts", "hooks", "tests"):
            for p in sorted((REPO / d).rglob("*.py")):
                self.assertNotRegex(p.read_text(encoding="utf-8"), r"\.read_text\(" + r"\)", p.name)


class TestJsonArguments(RootCase):
    """Windows PowerShell 5.1 drops the double quotes inside an argument, so JSON can also come from a file."""

    def test_append_and_postflight_take_a_file(self):
        f = self.root / "r.json"
        f.write_text('\ufeff{"id": "R-001", "type": "risk", "title": "Café", "owner": "", "raised_date": "2026-06-01", "status": "active"}', encoding="utf-8")
        ledger = self.root / "programs/raid.jsonl"
        self.run_ok("scripts/lib/common.py", "append", ledger, "@%s" % f)
        self.assertEqual(common.read_jsonl(ledger)[0]["title"], "Café")
        f.write_text('{"grounded": "pass"}', encoding="utf-8")
        r = self.run_ok("scripts/lib/common.py", "postflight", "--skill", "x", "--program", "none", "--gates", "@%s" % f)
        self.assertIn("gates: pass", r.stdout)

    def test_lost_quotes_are_explained(self):
        r = run("scripts/lib/common.py", "append", "memory/learnings.jsonl", "{id:1}", root=self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("@", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
