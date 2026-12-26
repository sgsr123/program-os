import json
import unittest

from tests.helper import REPO
import meeting_extract


class TestExtract(unittest.TestCase):
    def test_fixture_transcript(self):
        exp = json.loads((REPO / "fixtures/expected.json").read_text(encoding="utf-8"))
        people = {p["name"] for p in json.loads((REPO / "fixtures/stakeholders.json").read_text(encoding="utf-8"))["people"]}
        r = meeting_extract.extract((REPO / "fixtures/transcript.md").read_text(encoding="utf-8"), people)
        self.assertEqual((len(r["actions"]), len(r["decisions"]), len(r["risks"])), (6, 2, 2))
        self.assertEqual([a["text"] for a in r["actions"] if "no owner" in a["flags"]], exp["actions"]["no_owner"])
        self.assertTrue(all(i["source_quote"] in (REPO / "fixtures/transcript.md").read_text(encoding="utf-8")
                            for k in ("actions", "decisions", "risks") for i in r[k]))

    def test_variants_and_flags(self):
        r = meeting_extract.extract("- **Action:** Zed - Do it - due 2026-01-09\n* Action: Asha Rao – Self-serve the pre-read\n", {"Asha Rao"})
        self.assertEqual((r["actions"][0]["owner"], r["actions"][0]["due"], r["actions"][0]["flags"]),
                         ("Zed", "2026-01-09", ["owner not in stakeholders"]))
        self.assertEqual((r["actions"][1]["text"], r["actions"][1]["flags"]), ("Self-serve the pre-read", ["no due date"]))


if __name__ == "__main__":
    unittest.main()
