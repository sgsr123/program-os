"""Runs the exact hook commands from both agents' settings in every shell this machine has, as the agents do."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests.helper import REPO, RootCase, common

CLAUDE = json.loads((REPO / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]
COPILOT = json.loads((REPO / ".github/hooks/program-os.json").read_text(encoding="utf-8"))["hooks"]
PUSH = "git push origin main"


def git_bash():
    """Git for Windows' own bash. Plain `bash` on Windows may be the Linux subsystem."""
    git = shutil.which("git")
    return next((str(p / "bin/bash.exe") for p in Path(git).resolve().parents if (p / "bin/bash.exe").exists()), None) if git else None


def shells():
    out = {"sh": ["sh", "-c"]} if os.name != "nt" else {"git bash": [git_bash(), "-c"]} if git_bash() else {}
    for name in ("pwsh", "powershell"):
        if shutil.which(name):
            out[name] = [name, "-NoProfile", "-NonInteractive", "-Command"]
    return out


def claude_command(script):
    return next(h["command"] for groups in CLAUDE.values() for g in groups for h in g["hooks"] if script in h["command"])


def matcher(script):
    return next(g["matcher"] for g in CLAUDE["PreToolUse"] for h in g["hooks"] if script in h["command"])


class LaunchCase(RootCase):
    @classmethod
    def setUpClass(cls):
        """A copy of the repo whose path has a space and brackets, one without brackets, and a folder outside both."""
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.repo, cls.away = Path(tmp.name) / "My Programs [x]", Path(tmp.name) / "else where"
        cls.away.mkdir()
        cls.plain = Path(tmp.name) / "My Programs"
        for repo in (cls.repo, cls.plain):
            for d in ("hooks", "scripts", "config"):
                shutil.copytree(REPO / d, repo / d, ignore=shutil.ignore_patterns("__pycache__"))
            common.git("init", "-q", str(repo))

    def start(self, shell, command, event, cwd, **env):
        env = dict(os.environ, **dict({"CLAUDE_PROJECT_DIR": str(self.repo), "PROGRAM_OS_ROOT": str(self.root)}, **env))
        r = subprocess.run(shells()[shell] + [command], input=json.dumps(event, ensure_ascii=False), cwd=str(cwd), env=env, text=True,
                           encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return r.returncode, r.stdout, r.stderr

    def everywhere(self, check):
        self.assertTrue(shells())
        with ThreadPoolExecutor(3) as pool:
            for shell, problem in zip(shells(), pool.map(check, shells())):
                self.assertIsNone(problem, "%s: %s" % (shell, problem))


class TestClaude(LaunchCase):
    def test_the_guard_blocks_a_push_and_lets_a_read_through(self):
        def check(shell):
            for tool in ("Bash", "PowerShell"):
                self.assertRegex(tool, "^(%s)$" % matcher("outward_guard"))
                for text, want in ((PUSH, 2), ("git status", 0), ("echo 'é 📎'", 0)):
                    code, _, err = self.start(shell, claude_command("outward_guard"), {"tool_name": tool, "tool_input": {"command": text}}, self.away)
                    if code != want or ("outbox.py propose" in err) != bool(want):
                        return "%s %s gave exit %s: %s" % (tool, text, code, err)
        self.everywhere(check)

    def test_the_other_hooks_start_too(self):
        def check(shell):
            code, out, err = self.start(shell, claude_command("session_start"), {}, self.away)
            if code or "Program OS briefing" not in out:
                return "briefing: %s %s %s" % (code, out, err)
            code, _, err = self.start(shell, claude_command("guard_jsonl"), {"tool_name": "Write", "tool_input": {
                "file_path": str(self.root / "memory/learnings.jsonl"), "content": "x"}}, self.away)
            if code != 2:
                return "ledger guard: %s %s" % (code, err)
            code, _, err = self.start(shell, claude_command("verify_grounding"), {"transcript_path": "none"}, self.away)
            if code:
                return "end of turn: %s %s" % (code, err)
        self.everywhere(check)

    def test_without_python_the_guard_blocks_and_says_why(self):
        """The Microsoft Store puts a python3 on Windows that only prints an advert and fails."""
        fake = self.root / "fake"
        fake.mkdir()
        for name in ("python3", "python", "py"):
            (fake / name).write_bytes(b"#!/bin/sh\necho 'Python was not found' >&2\nexit 49\n")
            (fake / name).chmod(0o755)
        path = str(fake) + os.pathsep + os.environ["PATH"]

        def check(shell):
            event = {"tool_name": "Bash", "tool_input": {"command": "git status"}}
            code, _, err = self.start(shell, claude_command("outward_guard"), event, self.away, PATH=path)
            if code != 2 or "Python 3.9" not in err:
                return "exit %s: %s" % (code, err)
        self.everywhere(check)


class TestCopilot(LaunchCase):
    def test_every_event_starts_from_either_shell(self):
        def check(shell):
            field = "powershell" if shell in ("pwsh", "powershell") else "bash"
            repo = self.plain if shell == "powershell" else self.repo       # Windows PowerShell 5.1 cannot start in a folder with brackets
            code, out, err = self.start(shell, COPILOT["sessionStart"][0][field], {"source": "new"}, repo / "scripts")
            if code or "Program OS briefing" not in json.loads(out)["additionalContext"]:
                return "briefing: %s %s %s" % (code, out, err)
            for tool in ("bash", "powershell"):
                for text, refused in ((PUSH, True), ("git status", False)):
                    code, out, err = self.start(shell, COPILOT["preToolUse"][0][field], {"toolName": tool, "toolArgs": {"command": text}}, repo)
                    if code or ("deny" in out) != refused:
                        return "%s %s gave %s %s %s" % (tool, text, code, out, err)
            code, out, err = self.start(shell, COPILOT["agentStop"][0][field], {"sessionId": "none"}, repo)
            if code:
                return "end of turn: %s %s" % (code, err)
        self.everywhere(check)

    def test_both_shells_get_the_same_script(self):
        for entries in COPILOT.values():
            for e in entries:
                self.assertEqual(re.findall(r"copilot/\w+\.py", e["bash"]), re.findall(r"copilot/\w+\.py", e["powershell"]))


if __name__ == "__main__":
    unittest.main()
