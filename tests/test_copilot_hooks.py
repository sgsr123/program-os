"""The Copilot hooks, tested on events captured from a real Copilot run (tests/data/copilot-events.json)."""
import copy
import json
import re
import threading
import time
import unittest

from tests.helper import REPO, RootCase, common, run

DATA = json.loads((REPO / "tests/data/copilot-events.json").read_text(encoding="utf-8"))


def captured(tool, command=None):
    """The captured preToolUse event for one tool."""
    for e in DATA["events"]:
        args = e["input"].get("toolArgs")
        if e["input"].get("toolName") == tool and (command is None or args.get("command") == command):
            return copy.deepcopy(e["input"])
    raise KeyError(tool)


def line(kind, tool=None):
    """The first captured transcript line of one type."""
    return copy.deepcopy(next(t for t in DATA["transcript"] if t["type"] == kind and (tool is None or t["data"].get("toolName") == tool)))


def user(text):
    t = line("user.message")
    t["data"]["content"] = text
    return t


def says(text):
    t = line("assistant.message")
    t["data"].update(content=text, toolRequests=[])
    return t


def calls(tool, args, call="c1", code=0, ok=True):
    start, end = line("tool.execution_start"), line("tool.execution_complete")
    start["data"].update(toolCallId=call, toolName=tool, arguments=args)
    end["data"].update(toolCallId=call, success=ok)
    if tool == "bash":
        end["data"]["shellExecution"] = {"exitCode": code}
    return [start, end]


NOTE = "python3 scripts/knowledge.py note --program demo --summary 'x'"
EDIT = {"path": "/repo/programs/demo/charter.json", "old_str": "a", "new_str": "b"}


class CopilotCase(RootCase):
    def hook(self, name, event):
        r = run("hooks/copilot/%s.py" % name, root=self.root, stdin=event if isinstance(event, str) else json.dumps(event))
        self.assertEqual(r.returncode, 0, r.stderr)       # any other code makes Copilot refuse the tool without a reason
        return json.loads(r.stdout or "{}")


class TestWiring(unittest.TestCase):
    CONFIG = json.loads((REPO / ".github/hooks/program-os.json").read_text(encoding="utf-8")) if (REPO / ".github/hooks/program-os.json").exists() else {}

    def test_each_event_runs_a_script_that_exists(self):
        self.assertEqual(self.CONFIG["version"], 1)
        self.assertEqual(sorted(self.CONFIG["hooks"]), ["agentStop", "preToolUse", "sessionStart"])
        for entries in self.CONFIG["hooks"].values():
            for e in entries:
                self.assertTrue((REPO / "hooks" / re.search(r"copilot/\w+\.py", e["bash"]).group()).exists())


class TestStart(CopilotCase):
    def test_the_briefing_goes_in_as_context(self):
        out = self.hook("session_start", {"sessionId": "id", "cwd": "/repo", "source": "new"})
        self.assertIn("Program OS briefing", out["additionalContext"])


class TestGuard(CopilotCase):
    def refused(self, event):
        out = self.hook("guard", event)
        if out:
            self.assertEqual(out["permissionDecision"], "deny")
        return out.get("permissionDecisionReason", "")

    def command(self, text):
        e = captured("bash", "echo hi")
        e["toolArgs"]["command"] = text
        return e

    def test_connector_writes_need_approval_and_reads_do_not(self):
        why = self.refused(captured("tracker-create_issue"))
        self.assertIn("outbox.py propose --tool tracker-create_issue", why)
        self.assertEqual(self.refused(captured("tracker-get_issue")), "")

    def test_names_with_hyphens_and_underscores(self):
        for tool, write in [("github-mcp-server-create_issue", True), ("todoist-add-tasks", True), ("srv-create-issue_comment", True),
                            ("tracker-get_update_history", False), ("todoist-find-comments", False), ("tracker-updateIssue", True)]:
            self.assertEqual(bool(self.refused(dict(captured("tracker-get_issue"), toolName=tool))), write, tool)

    def test_copilots_own_tools_are_not_outward(self):
        for tool in ("view", "skill"):
            self.assertEqual(self.refused(captured(tool)), "")
        for tool in ("create", "edit", "write_agent", "update_todo", "task"):
            self.assertEqual(self.refused(dict(captured("view"), toolName=tool)), "", tool)

    def test_commands(self):
        for text in ("git push origin main", "cd x && git -C y push", "gh pr create --title x"):
            self.assertIn("outbox.py propose --tool bash", self.refused(self.command(text)), text)
        for text in ("git status", "grep -r 'git push' ."):
            self.assertEqual(self.refused(self.command(text)), "", text)

    def test_an_approval_opens_that_command_whichever_way_the_shell_is_named(self):
        for n, tool in enumerate(("bash", "Bash"), 1):
            text = "git push origin b%d" % n
            self.run_ok("scripts/outbox.py", "propose", "--tool", tool, "--target", "o", "--summary", "s", "--payload", text)
            self.assertNotEqual(self.refused(self.command(text)), "")
            self.run_ok("scripts/outbox.py", "approve", "O-00%d" % n)
            self.assertEqual(self.refused(self.command(text)), "")
            claude = {"tool_name": "Bash", "tool_input": {"command": text}}        # Copilot runs this hook too
            self.assertEqual(run("hooks/claude/outward_guard.py", root=self.root, stdin=json.dumps(claude)).returncode, 0, tool)
            self.assertNotEqual(self.refused(self.command(text + " --force")), "")

    def at_root(self, event):
        return json.loads(json.dumps(event).replace("/repo", json.dumps(str(self.root))[1:-1]))

    def test_a_ledger_can_only_grow(self):
        for tool in ("create", "edit", "apply_patch"):
            self.assertIn("append-only", self.refused(self.at_root(captured(tool))), tool)

    def test_a_patch_that_deletes_or_moves_a_ledger_is_refused(self):
        for verb in ("Delete File", "Move to"):
            e = self.at_root(captured("apply_patch"))
            e["toolArgs"] = "*** Begin Patch\n*** Update File: %s/README.md\n*** %s: %s/memory/learnings.jsonl\n*** End Patch\n" % (self.root, verb, self.root)
            self.assertIn("append-only", self.refused(e), verb)

    def test_other_files_are_free(self):
        e = self.at_root(captured("edit"))
        e["toolArgs"]["path"] = str(self.root / "README.md")
        self.assertEqual(self.refused(e), "")

    def test_odd_input_never_locks_the_chat(self):
        for bad in ("", "[]", "not json", "{}", '{"toolName": "bash"}', '{"toolName": "edit", "toolArgs": null}', '{"toolName": 7, "toolArgs": 7}'):
            self.assertEqual(self.hook("guard", bad), {}, bad)


class TestTurnEnd(CopilotCase):
    def end(self, *lines, active=False, tail="", late=None):
        """late: how many of the last lines Copilot has not written yet when the hook starts."""
        flat = [x for i in lines for x in (i if isinstance(i, list) else [i])]
        flat = [x for x in flat if not x["type"].startswith("hook.")] + [line("hook.start")]
        text = [json.dumps(x) + "\n" for x in flat]
        path = self.root / "transcript.jsonl"
        path.write_text("".join(text[:-late] if late else text) + tail, encoding="utf-8")
        if late:
            def rest():
                time.sleep(0.4)
                with open(path, "a", encoding="utf-8") as f:
                    f.write("".join(text[-late:]))
            t = threading.Thread(target=rest)
            t.start()
            self.addCleanup(t.join)
        event = copy.deepcopy(next(e["input"] for e in DATA["events"] if e["event"] == "agentStop"))
        event.update(transcriptPath=str(path), stop_hook_active=active)
        out = self.hook("turn_end", event)
        if out:
            self.assertEqual(out["decision"], "block")
        return out.get("reason", "")

    def test_a_short_chat_is_left_alone(self):
        self.assertEqual(self.end(user("hello"), says("hi")), "")

    def test_changed_program_files_must_be_saved(self):
        why = self.end(user("change the goal"), calls("edit", EDIT), says("done"))
        self.assertIn("knowledge.py note", why)
        patch = "*** Begin Patch\n*** Update File: /repo/programs/demo/charter.json\n@@\n-a\n+b\n*** End Patch\n"
        self.assertIn("knowledge.py note", self.end(user("x"), calls("apply_patch", patch), says("done")))
        add = {"command": "python3 scripts/lib/common.py append programs/demo/raid.jsonl '{}' --id-prefix R"}
        self.assertIn("knowledge.py note", self.end(user("x"), calls("bash", add), says("done")))

    def test_failed_edits_raw_pulls_and_built_pages_do_not_count(self):
        self.assertEqual(self.end(user("x"), calls("edit", EDIT, ok=False), says("no")), "")
        for p in ("programs/demo/cache/x.json", "programs/demo/knowledge/program.md", "README.md"):
            self.assertEqual(self.end(user("x"), calls("edit", dict(EDIT, path="/repo/" + p)), says("done")), "", p)

    def test_a_save_after_the_change_is_enough_and_a_failed_one_is_not(self):
        change = calls("edit", EDIT)
        self.assertEqual(self.end(user("x"), change, calls("bash", {"command": NOTE}, "c2"), says("done")), "")
        post = "python3 scripts/lib/common.py postflight --skill forecast --program demo --gates '{}'"
        self.assertEqual(self.end(user("x"), change, calls("bash", {"command": post}, "c2"), says("done")), "")
        self.assertNotEqual(self.end(user("x"), change, calls("bash", {"command": NOTE}, "c2", code=1), says("done")), "")
        self.assertNotEqual(self.end(user("x"), calls("bash", {"command": NOTE}), calls("edit", EDIT, "c2"), says("done")), "")

    def test_a_long_talk_is_asked_about_once_every_five_messages(self):
        talk = [user("a"), says("b")]
        self.assertEqual(self.end(*talk * 4), "")
        why = self.end(*talk * 5)
        self.assertIn("knowledge.py note", why)
        asked = talk * 5 + [user(why), says("nothing to keep")]
        self.assertEqual(self.end(*asked), "")
        self.assertEqual(self.end(*(asked + talk * 4)), "")
        self.assertNotEqual(self.end(*(asked + talk * 5)), "")

    def test_it_waits_for_what_copilot_has_not_written_yet(self):
        change = calls("edit", EDIT)
        self.assertNotEqual(self.end(user("x"), change, says("done"), late=3), "")
        self.assertEqual(self.end(user("x"), change, calls("bash", {"command": NOTE}, "c2"), says("done"), late=3), "")

    def test_an_earlier_turns_record_is_not_taken_for_this_one(self):
        text = [json.dumps(x) + "\n" for x in (line("hook.start"), line("hook.end"))]
        path = self.root / "transcript.jsonl"
        path.write_text(json.dumps(user("x")) + "\n" + "".join(text), encoding="utf-8")
        began = time.time()
        self.hook("turn_end", {"transcriptPath": str(path)})
        self.assertGreater(time.time() - began, 1.5)

    def test_it_never_asks_twice_in_a_row(self):
        self.assertEqual(self.end(user("x"), calls("edit", EDIT), says("done"), active=True), "")

    def test_a_status_needs_its_grounding_line(self):
        ran = [[user("/status-trueup")], [user("how is it"), calls("skill", {"skill": "status-trueup"})],
               [user("how is it"), calls("view", {"path": "/repo/skills/status-trueup/SKILL.md"})]]
        for start in ran:
            self.assertIn("grounding line", self.end(*(start + [says("All green")])))
            self.assertEqual(self.end(*(start + [says("📎 Program: demo (fresh)\nAll green")])), "")
        self.assertEqual(self.end(user("x"), calls("skill", {"skill": "session-boot"}), says("ok")), "")

    def test_the_real_transcript_is_understood(self):
        self.assertIn("grounding line", self.end(*DATA["transcript"]))

    def test_broken_lines_and_a_missing_file_are_harmless(self):
        self.assertEqual(self.end(user("x"), says("y"), tail='[1]\n{"type": "user.message"}\n{"type": "tool.exec'), "")
        self.assertEqual(self.hook("turn_end", {"transcriptPath": "/nowhere.jsonl"}), {})
        self.assertEqual(self.hook("turn_end", "{}"), {})


if __name__ == "__main__":
    unittest.main()
