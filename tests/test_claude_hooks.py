import json
import unittest
from concurrent.futures import ThreadPoolExecutor

from tests.helper import REPO, RootCase, common, run

READ_TOOLS = ["mcp__a__getPageComments", "mcp__a__list_shared_drives", "mcp__a__search_threads", "mcp__a__get_message",
              "mcp__a__read_file_content", "mcp__a__find-tasks", "mcp__a__fetch-object", "mcp__a__queryIssues",
              "mcp__a__describe_type", "mcp__a__lookup_address"]
WRITE_TOOLS = ["mcp__a__createJiraIssue", "mcp__a__editJiraIssue", "mcp__a__send_message", "mcp__a__trash_thread",
               "mcp__a__add-comments", "mcp__a__transitionJiraIssue", "mcp__a__bulk_update", "mcp__a__share_file",
               "mcp__7a64b7f6-7740-4e7c-9d60-5c5d8a676daa__respond_to_event",       # no write verb: found by the deny list
               "mcp__49c0ee55-c93a-44d5-8492-8e65f5cccb87__label_message"]
WRITE_COMMANDS = ["git push origin main", "curl -X POST https://example.com/x", "curl --data a=1 https://example.com",
                  "gh pr create --title x", "gh api repos/a/b/issues -f title=x"]
SNEAKY = ["cd x && git -C y push", "git status; git push --force", "A=1 git push", "bash -c 'git push origin main'",
          "echo $(git push)", "gh issue close 4", "curl -XDELETE https://example.com/1", "curl -sd a=1 https://example.com",
          "gh api -X DELETE repos/a/b", "git -c a=b push", "echo hi\ngit push", "sudo git push", "/usr/bin/git push",
          "python3 scripts/outbox.py list; git push", "python3 scripts/outbox.py list $(git push)", "true | gh pr merge 4"]
SAFE_COMMANDS = ["git status", "git commit -m 'push the button'", "grep -r 'git push' .", "curl https://example.com/data",
                 "gh pr list --state merged", "gh api repos/a/b", "gh pr view 4", "git log --oneline", "git stash push",
                 "python3 scripts/outbox.py propose --tool Bash --target origin --summary Push --payload 'git push origin x'"]


def each(fn, items):
    """[(item, fn(item))], a few processes at a time."""
    with ThreadPoolExecutor(4) as pool:
        return list(zip(items, pool.map(fn, items)))


class HookCase(RootCase):
    def hook(self, name, event):
        return run("hooks/claude/%s.py" % name, root=self.root, stdin=event if isinstance(event, str) else json.dumps(event))


class TestOutwardGuard(HookCase):
    def code(self, tool, command=None):
        return self.hook("outward_guard", {"hook_event_name": "PreToolUse", "tool_name": tool,
                                           "tool_input": {"command": command} if command else {}}).returncode

    def test_names(self):
        for t, code in each(self.code, READ_TOOLS + WRITE_TOOLS):
            self.assertEqual(code, 0 if t in READ_TOOLS else 2, t)
        self.assertEqual(self.code("mcp__ccd_turn__update_plan"), 0)      # on the allow list

    def test_commands(self):
        for c, code in each(lambda c: self.code("Bash", c), WRITE_COMMANDS + SNEAKY + SAFE_COMMANDS):
            self.assertEqual(code, 0 if c in SAFE_COMMANDS else 2, c)

    def outbox(self, *a):
        self.run_ok("scripts/outbox.py", *a)

    def test_approval_opens_only_that_call_and_only_until_executed(self):
        tool = WRITE_TOOLS[2]
        self.outbox("propose", "--tool", tool, "--target", "t", "--summary", "s", "--payload", "p")
        self.assertEqual(self.code(tool), 2)
        self.outbox("approve", "O-001")
        self.assertEqual(self.code(tool), 0)
        self.assertEqual(self.code(WRITE_TOOLS[0]), 2)
        self.outbox("executed", "O-001")
        self.assertEqual(self.code(tool), 2)

    def test_command_approval_covers_the_exact_text(self):
        self.outbox("propose", "--tool", "Bash", "--target", "o", "--summary", "s", "--payload", "git push origin x")
        self.outbox("approve", "O-001")
        self.assertEqual(self.code("Bash", "git push origin x"), 0)
        self.assertEqual(self.code("Bash", "git push origin x --force"), 2)

    def test_old_approval_has_expired(self):
        common.append_jsonl(self.root / "operations/outbox.jsonl", {
            "id": "O-001", "created": "2026-01-01T00:00:00Z", "tool": WRITE_TOOLS[2], "summary": "s", "status": "approved",
            "payload_hash": "", "approved_at": "2026-01-01T00:00:00Z", "executed_at": ""})
        self.assertEqual(self.code(WRITE_TOOLS[2]), 2)

    def test_says_what_to_do(self):
        r = self.hook("outward_guard", {"tool_name": "mcp__a__send_message", "tool_input": {}})
        self.assertIn("outbox.py propose", r.stderr)


class TestFailOpen(HookCase):
    def test_bad_input_never_locks_the_session(self):
        cases = [(h, event) for h in ("outward_guard", "guard_jsonl", "verify_grounding", "session_start")
                 for event in ("not json", "", "[]", "{}", '{"tool_name": 5}', '{"tool_input": "x", "tool_name": "Write"}')]
        for case, r in each(lambda c: self.hook(*c), cases):
            self.assertEqual(r.returncode, 0, case)

    def test_broken_config_does_not_lock_the_session(self):
        (self.root / "config/outward-tools.json").write_text("{broken")
        self.assertEqual(self.hook("outward_guard", {"tool_name": "mcp__a__get_x"}).returncode, 0)


class TestGuardJsonl(HookCase):
    def code(self, path, tool="Edit"):
        return self.hook("guard_jsonl", {"tool_name": tool, "tool_input": {"file_path": str(path)}})

    def test_blocks_edits_to_ledgers_only(self):
        ledger = self.root / "memory/learnings.jsonl"
        r = self.code(ledger)
        self.assertEqual(r.returncode, 2)
        self.assertIn("append", r.stderr)
        self.assertEqual(self.code(ledger, "Write").returncode, 2)
        self.assertEqual(self.code(self.root / "memory/new.jsonl", "Write").returncode, 0)
        self.assertEqual(self.code(self.root / "memory/x.json").returncode, 0)
        cache = self.root / "programs/p/cache/2026-01-01/issues.jsonl"
        common.write_jsonl(cache, [], "issue")
        self.assertEqual(self.code(cache).returncode, 0)

    def test_escape_hatch(self):
        (self.root / ".allow-jsonl-rewrite").write_text("")
        self.assertEqual(self.code(self.root / "memory/learnings.jsonl").returncode, 0)


class TestVerifyGrounding(HookCase):
    def stop(self, *entries, **event):
        t = self.root / "transcript.jsonl"
        t.write_text("\n".join(json.dumps(e) for e in entries) + "\n{half a line", encoding="utf-8")
        return self.hook("verify_grounding", dict({"transcript_path": str(t), "stop_hook_active": False}, **event))

    def use(self, name, **inp):
        return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": name, "input": inp}]}}

    def say(self, text):
        return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}

    def user(self, text):
        return {"type": "user", "message": {"role": "user", "content": text}}

    def test_blocks_each_way_a_skill_can_run(self):
        ways = [self.use("Skill", skill="status-trueup"), self.user("/forecast fixture"),
                self.user("<command-name>/raid-review</command-name>"),
                self.use("Read", file_path=str(REPO / "skills/status-trueup/SKILL.md"))]
        for w in ways:
            r = self.stop(w, self.say("All good."))
            self.assertEqual(r.returncode, 0)
            self.assertEqual(json.loads(r.stdout)["decision"], "block", w)

    def test_allows_grounded_unrelated_and_second_stops(self):
        ran = self.use("Skill", skill="status-trueup")
        self.assertEqual(self.stop(ran, self.say("📎 Program: x")).stdout.strip(), "")
        self.assertEqual(self.stop(self.user("what does /forecast do?"), self.say("hi")).stdout.strip(), "")
        self.assertEqual(self.stop(self.use("Skill", skill="session-boot"), self.say("hi")).stdout.strip(), "")
        self.assertEqual(self.stop(ran, self.say("x"), stop_hook_active=True).stdout.strip(), "")


class TestSessionStart(HookCase):
    def test_prints_the_briefing(self):
        r = self.hook("session_start", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertEqual(r.returncode, 0)
        self.assertIn("Program OS briefing", r.stdout)


class TestWiring(unittest.TestCase):
    def test_settings_and_tasks(self):
        s = json.loads((REPO / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]
        self.assertEqual({k: len(v) for k, v in s.items()}, {"SessionStart": 1, "PreToolUse": 2, "Stop": 1})
        for group in s.values():
            for m in group:
                for h in m["hooks"]:
                    script = h["command"].split("run.sh ")[1].split("'")[0]
                    self.assertTrue((REPO / "hooks" / script).exists(), script)
        labels = [t["label"] for t in json.loads((REPO / ".vscode/tasks.json").read_text(encoding="utf-8"))["tasks"]]
        self.assertEqual(labels, ["Program OS: briefing", "Program OS: verify"])


if __name__ == "__main__":
    unittest.main()
