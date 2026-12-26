"""Perforce ALM (Helix ALM). The fake answers follow the published 2026.2 API schema."""
import json
import unittest

from tests.helper import common
import check_connections
import helix_alm
import normalize

ENV = {"HELIX_ALM_BASE_URL": "https://alm.example.com:8443", "HELIX_ALM_API_KEY": "key-id",
       "HELIX_ALM_API_SECRET": "not-a-real-one", "HELIX_ALM_PROJECT": "My Project"}
MAP = {"Open": "todo", "In Work": "in_progress", "Closed": "done"}
PHRASES = {"blocks": "outward", "depends on": "inward"}


def menu(label, value):
    return {"id": 1, "label": label, "type": "menuItem", "menuItem": {"id": 2, "label": value}}


def event(at, state=None):
    fields = [{"id": 3, "label": "Date", "type": "dateTime", "dateTime": at}]
    return {"id": 9, "name": "Event", "fields": fields + ([menu("Resulting State", state)] if state else [])}


def issue(n, status, events, links=(), **extra):
    fields = [{"id": 1, "label": "Summary", "type": "string", "string": "Issue %d" % n}, menu("Type", "Bug"), menu("Team", "alpha"),
              {"id": 4, "label": "Status", "type": "string", "string": status},
              {"id": 5, "label": "Date Created", "type": "date", "date": "2026-01-05"}]
    return dict({"id": n, "number": n, "tag": "IS-%d" % n, "fields": fields, "events": {"eventsData": events},
                 "links": {"linksData": list(links)}}, **extra)


def parent_child(name, parent, child):
    ref = lambda n: {"itemID": n, "itemType": "issues"}
    return {"id": 1, "type": "parentChildren", "linkDefinition": {"id": 1, "name": name},
            "parentChildren": {"parent": ref(parent), "children": [ref(child)]}}


class Fake:
    def __init__(self, issues, size=1):
        self.issues, self.size, self.calls = issues, size, []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers["Authorization"]))
        if url.endswith("/token"):
            return 200, {}, {"tokenType": "Bearer", "accessToken": "tok", "expiresOn": "2026-01-10T00:00:00Z"}
        page = int(url.split("page=")[1].split("&")[0])
        part = self.issues[(page - 1) * self.size:page * self.size]
        return 200, {}, {"issues": part, "paging": {"page": page, "totalCount": len(self.issues), "totalPages": -(-len(self.issues) // self.size)}}


def pull(issues, quarantine=False, **kw):
    fake = Fake(issues)
    got = helix_alm.pull(helix_alm.connect(ENV, fetch=fake), normalize.StatusMap(MAP), PHRASES, "2026-01-20T18:00:00Z",
                         quarantine, helix_alm.Labels(**kw))
    return got + (fake,)


class TestHelixAlm(unittest.TestCase):
    def test_key_buys_a_token_and_only_gets_are_sent(self):
        _, _, fake = pull([issue(1, "Open", []), issue(2, "Open", [])], team="Team")
        self.assertEqual(fake.calls[0], ("GET", "https://alm.example.com:8443/helix-alm/api/v0/My%20Project/token",
                                         "ApiKey key-id:not-a-real-one"))
        self.assertEqual({(m, a) for m, _, a in fake.calls[1:]}, {("GET", "Bearer tok")})
        self.assertEqual(len(fake.calls), 3)

    def test_history_comes_from_the_resulting_state_of_each_event(self):
        events = [event("2026-01-12T09:00:00Z", "Closed"), event("2026-01-07T09:00:00Z", "In Work"), event("2026-01-08T09:00:00Z"),
                  event("2026-01-09T09:00:00Z", "In Work")]
        issues, meta, _ = pull([issue(1, "Closed (Fixed)", events)], team="Team")
        i = issues[0]
        self.assertEqual([(t["at"][:10], t["from_cat"], t["to_cat"]) for t in i["transitions"]],
                         [("2026-01-07", "todo", "in_progress"), ("2026-01-12", "in_progress", "done")])
        self.assertEqual((i["key"], i["status"], i["category"], i["team"], i["type"], i["history_complete"]),
                         ("IS-1", "Closed", "done", "alpha", "Bug", True))
        self.assertEqual((meta["fetched"], meta["reported_total"], meta["gaps"]), (1, 1, []))

    def test_history_that_disagrees_with_the_status_is_not_called_complete(self):
        issues, _, _ = pull([issue(1, "Closed", [event("2026-01-07T09:00:00Z", "In Work")])], team="Team")
        self.assertEqual((issues[0]["status"], issues[0]["category"], issues[0]["history_complete"]), ("Closed", "done", False))

    def test_an_issue_with_no_events_keeps_its_first_state(self):
        issues, _, _ = pull([issue(1, "Open, assigned to Kai", [])], team="Team")
        self.assertEqual((issues[0]["status"], issues[0]["transitions"], issues[0]["history_complete"]), ("Open", [], True))

    def test_blocking_direction_and_links_outside_the_pull(self):
        links = [parent_child("Blocks", 1, 2), parent_child("Depends On", 1, 77)]
        issues, meta, _ = pull([issue(1, "Open", [], links), issue(2, "Open", [], links[:1])], team="Team")
        self.assertEqual(issues[0]["links"], [{"type": "blocks", "direction": "outward", "other": "IS-2"}])
        self.assertEqual(issues[1]["links"], [{"type": "blocks", "direction": "inward", "other": "IS-1"}])
        self.assertTrue(any("1 link" in g and "outside this pull" in g for g in meta["gaps"]), meta["gaps"])

    def test_unmapped_state_stops_or_is_listed(self):
        odd = [issue(1, "Limbo", [event("2026-01-07T09:00:00Z", "Limbo")])]
        with self.assertRaises(normalize.UnmappedStatus):
            pull(odd, team="Team")
        issues, meta, _ = pull(odd, quarantine=True, team="Team")
        self.assertEqual((issues, [q["key"] for q in meta["quarantined"]]), ([], ["IS-1"]))

    def test_a_wrong_field_name_lists_the_real_ones(self):
        with self.assertRaises(common.CheckError) as e:
            pull([issue(1, "Open", [])], created="Entered On")
        self.assertIn("Date Created", str(e.exception))

    def test_missing_settings_are_named_and_the_secret_never_shows(self):
        with self.assertRaises(common.CheckError) as e:
            helix_alm.connect({"HELIX_ALM_BASE_URL": "https://x"}, fetch=None)
        self.assertIn("HELIX_ALM_API_KEY", str(e.exception))
        rows = check_connections.check(ENV, [], fetch=lambda *a: (401, {}, {}), gh_ok=lambda env: None)
        self.assertEqual([r[1] for r in rows if r[0] == "helix-alm"], ["failed"])
        self.assertNotIn(ENV["HELIX_ALM_API_SECRET"], json.dumps(rows))


if __name__ == "__main__":
    unittest.main()
