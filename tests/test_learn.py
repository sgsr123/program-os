"""Remember, notice, suggest. Nothing here may change a rule, or act on fewer than three cases."""
import datetime as dt
import subprocess
import unittest

from tests.helper import REPO, RootCase, common

GATES = '{"g": "pass"}'
DRAFT = """📎 Program: p (fresh)

Audience: %s

## Decision needed

Move the date.

## Top risks

| Risk | Owner |
|---|---|
| ALPHA-1 late | Kai |

## Evidence

ALPHA-2 and ALPHA-3 are done.

## Not covered

- mail
"""


class LearnCase(RootCase):
    def learn(self, *args):
        return self.run_ok("scripts/learn.py", *args).stdout

    def report(self, day, edit=None, audience="director", skill="status-trueup", program="p"):
        """Write a report, record the run, then edit it the way a person would."""
        f = self.root / "programs" / program / "status" / ("2026-06-%02d-%s.md" % (day, audience))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(DRAFT % audience, encoding="utf-8")
        self.run_ok("scripts/lib/common.py", "postflight", "--skill", skill, "--program", program, "--gates", GATES,
                    "--summary", "s", "--output", f)
        if edit:
            f.write_text(edit(f.read_text(encoding="utf-8")), encoding="utf-8")

    def usage(self, date, skill, gate=None, program="p"):
        ops = self.root / "operations"
        common.append_jsonl(ops / "skill-usage.jsonl", {"date": date, "skill": skill, "program": program})
        if gate:
            common.append_jsonl(ops / "gate-results.jsonl", {"date": date, "skill": skill, "program": program, "gate": "owner", "result": gate})


def cut_risks(text):
    a, b = text.index("## Top risks"), text.index("## Evidence")
    return text[:a] + text[b:]


class TestRemember(LearnCase):
    def test_saved_lessons_come_back_only_where_they_apply(self):
        out = self.learn("save", "--category", "preference", "--fact", "No issue keys", "--skill", "status-trueup", "--audience", "director")
        self.assertIn("✓ saved (preference) → memory/private/learnings.jsonl: No issue keys", out)
        self.learn("save", "--category", "correction", "--fact", "Kai left the team", "--program", "p")
        self.learn("save", "--category", "preference", "--fact", "Write dates as 3 August")
        got = self.learn("recall", "--skill", "status-trueup", "--program", "p", "--audience", "director")
        for fact in ("No issue keys", "Kai left the team", "3 August"):
            self.assertIn(fact, got)
        self.assertIn("never override RULES.md", got)
        other = self.learn("recall", "--skill", "forecast", "--program", "q")
        self.assertNotIn("No issue keys", other)
        self.assertNotIn("Kai", other)
        self.assertNotIn("No issue keys", self.learn("recall", "--skill", "status-trueup", "--program", "p", "--audience", "team"))

    def test_forgetting_adds_a_line_and_saving_twice_does_not(self):
        self.learn("save", "--category", "preference", "--fact", "Short")
        self.assertIn("already saved", self.learn("save", "--category", "preference", "--fact", "Short"))
        self.learn("forget", "L-001")
        self.assertIn("nothing saved", self.learn("recall", "--skill", "forecast", "--program", "p"))
        self.assertEqual(len(common.read_jsonl(self.root / "memory/private/learnings.jsonl")), 2)

    def test_shared_lessons_without_an_id_are_read_too(self):
        common.append_jsonl(self.root / "memory/learnings.jsonl", {"date": "2026-06-01", "category": "procedure", "fact": "Pull twice"})
        self.assertIn("Pull twice", self.learn("recall", "--skill", "forecast", "--program", "p"))


class TestNotice(LearnCase):
    def test_the_same_cut_in_three_reports_is_a_pattern_and_two_is_not(self):
        self.report(5, cut_risks)
        self.report(12, cut_risks)
        self.assertIn("no suggestions", self.learn("suggest"))
        self.report(19)
        self.report(26, cut_risks)
        out = self.learn("suggest")
        self.assertIn("top risks", out.lower())
        self.assertIn("3 of the last 4 director reports", out)

    def test_one_cut_makes_one_suggestion_not_one_per_side_effect(self):
        for d in (5, 12, 19):       # the cut section also held the only table and most of the words
            self.report(d, cut_risks)
        self.assertEqual(self.learn("suggest", "--limit", "20").count("S-"), 1)

    def test_shorter_and_keyless_rewrites_are_noticed(self):
        for d in (5, 12, 19):
            self.report(d, lambda t: t.replace("ALPHA-2 and ALPHA-3 are done.", "Done.").replace("| ALPHA-1 late | Kai |", "| Late | Kai |"))
        self.assertIn("issue key", self.learn("suggest", "--limit", "20"))

    def test_audiences_are_not_mixed_and_the_fixture_does_not_count(self):
        for d, a in ((5, "director"), (12, "director"), (19, "team")):
            self.report(d, cut_risks, audience=a)
        for d in (5, 12, 19):
            self.report(d, cut_risks, program="fixture")
        self.assertIn("no suggestions", self.learn("suggest"))

    def test_required_parts_are_never_suggested_away(self):
        for d in (5, 12, 19):
            self.report(d, lambda t: t[:t.index("## Not covered")].replace("## Decision needed\n\nMove the date.\n", ""))
        out = self.learn("suggest", "--limit", "20").lower()
        self.assertNotIn("not covered", out)
        self.assertNotIn("decision", out)

    def test_an_old_rejection_pattern_ends_when_one_is_accepted(self):
        for _ in range(3):
            self.learn("choice", "--program", "p", "--kind", "risk", "--item", "aging work", "--answer", "rejected")
        out = self.learn("suggest")
        self.assertIn("aging work", out)
        self.assertIn("one line", out)      # still shown, only shorter: a risk is never hidden
        self.learn("choice", "--program", "p", "--kind", "risk", "--item", "aging work", "--answer", "accepted")
        self.assertIn("no suggestions", self.learn("suggest"))

    def test_a_check_that_keeps_failing_counts_days_not_runs(self):
        for _ in range(4):
            self.usage("2026-06-05T12:00:00Z", "raid-review", "fail")
        self.assertIn("no suggestions", self.learn("suggest"))
        self.usage("2026-06-09T12:00:00Z", "raid-review", "fail")
        self.usage("2026-06-17T12:00:00Z", "raid-review", "fail")
        self.assertIn("owner", self.learn("suggest"))

    def test_skills_run_together_each_friday(self):
        for d in (5, 12, 19):
            for s in ("raid-review", "status-trueup", "session-boot"):
                self.usage("2026-06-%02dT12:00:00Z" % d, s)
        out = self.learn("suggest")
        self.assertIn("On Fridays", out)
        self.assertIn("/raid-review, /status-trueup", out)
        self.assertNotIn("/session-boot", out)


class TestSuggest(LearnCase):
    def pattern(self):
        for d in (5, 12, 19):
            self.report(d, cut_risks)
        return self.learn("suggest").split("S-")[1][:6]

    def test_accepting_saves_a_lesson_that_the_skill_then_recalls(self):
        sid = "S-" + self.pattern()
        rules = (REPO / "RULES.md").read_bytes()
        out = self.learn("answer", sid, "accept")
        self.assertIn("L-001", out)
        self.assertIn("top risks", self.learn("recall", "--skill", "status-trueup", "--program", "p", "--audience", "director").lower())
        self.assertNotIn(sid, self.learn("suggest"))
        self.assertEqual(rules, (REPO / "RULES.md").read_bytes())

    def test_a_rejected_one_never_returns_and_a_snoozed_one_does(self):
        sid = "S-" + self.pattern()
        self.learn("answer", sid, "snooze", "--days", "7")
        self.assertNotIn(sid, self.learn("suggest"))
        ledger = self.root / "memory/private/suggestions.jsonl"
        rec = common.read_jsonl(ledger)[-1]
        common.append_jsonl(ledger, dict(rec, until=(dt.date.today() - dt.timedelta(days=2)).isoformat(), _supersedes=rec["date"]))
        self.assertIn(sid, self.learn("suggest"))
        self.learn("answer", sid, "reject")
        self.assertNotIn(sid, self.learn("suggest"))

    def test_the_briefing_shows_at_most_three_with_how_to_answer(self):
        for item in ("aging work", "cycle", "late blocker", "unstable team"):
            for _ in range(3):
                self.learn("choice", "--program", "p", "--kind", "risk", "--item", item, "--answer", "rejected")
        out = self.run_ok("scripts/briefing.py").stdout
        self.assertEqual(out.count("  - S-"), 3)
        self.assertIn("accept, reject or snooze", out)

    def test_an_unknown_suggestion_is_an_error(self):
        from tests.helper import run
        self.assertEqual(run("scripts/learn.py", "answer", "S-ffffff", "accept", root=self.root).returncode, 1)


class TestPrivate(unittest.TestCase):
    def test_git_ignores_it_and_the_commit_check_refuses_it(self):
        import check_secrets
        r = subprocess.run(["git", "check-ignore", "-q", "memory/private/learnings.jsonl"], cwd=str(REPO))
        self.assertEqual(r.returncode, 0)
        self.assertTrue(check_secrets.is_private("memory/private/drafts/x.md"))
        self.assertFalse(check_secrets.is_private("memory/learnings.jsonl"))

    def test_every_skill_recalls_and_saves(self):
        for f in sorted((REPO / "skills").glob("*/SKILL.md")):
            text = f.read_text(encoding="utf-8")
            self.assertIn("scripts/learn.py recall --skill %s" % f.parent.name, text, f.parent.name)
            self.assertIn("--output <output file>", text, f.parent.name)


if __name__ == "__main__":
    unittest.main()
