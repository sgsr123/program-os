#!/usr/bin/env python3
"""Pull issues with full history from Jira over REST. Read-only.

Cloud (REST v3): JIRA_BASE_URL, JIRA_EMAIL and JIRA_TOKEN (an API token).
Data Center (REST v2): JIRA_BASE_URL and JIRA_TOKEN (a personal access token), no email.
Values come from the environment or a gitignored .env. They are never printed.

  python3 scripts/sources/jira_rest.py --program my-program --jql "project = ABC" --team-field customfield_10001
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import common  # noqa: E402
import normalize  # noqa: E402
import webapi  # noqa: E402

FIELDS = ["summary", "issuetype", "status", "created", "labels", "fixVersions", "issuelinks", "parent"]


class Client(webapi.Client):
    def __init__(self, base, email, token, **kw):
        self.cloud = bool(email)
        super().__init__(base.rstrip("/") + ("/rest/api/3" if self.cloud else "/rest/api/2"),
                         {"Authorization": webapi.atlassian_auth(email, token)}, "Jira", **kw)


def search(client, jql, fields):
    """All matching issues, and the total the API reports (None if it reports none)."""
    params = {"jql": jql, "maxResults": 100, "fields": ",".join(fields)}
    issues, token = [], None
    while client.cloud:
        page = client.call("/search/jql", dict(params, **({"nextPageToken": token} if token else {})), allow=(404, 410))
        if page is None:
            break
        issues += page.get("issues", [])
        token = page.get("nextPageToken")
        if not token or page.get("isLast"):
            count = client.call("/search/approximate-count", body={"jql": jql}, allow=(400, 403, 404, 410))
            return issues, (count or {}).get("count")
    issues, total = [], None
    while total is None or len(issues) < total:
        page = client.call("/search", dict(params, startAt=len(issues), **({} if client.cloud else {"expand": "changelog"})))
        total = page.get("total", 0)
        if not page.get("issues"):
            break
        issues += page["issues"]
    return issues, total


def changelog(client, issue):
    """Every history entry, and whether that is all of them."""
    if not client.cloud:   # Data Center gives history inside the search answer, which can be capped
        log = issue.get("changelog") or {}
        entries = log.get("histories", [])
        return entries, bool(log) and len(entries) >= log.get("total", len(entries))
    entries = []
    while True:
        page = client.call("/issue/%s/changelog" % issue["key"], {"startAt": len(entries), "maxResults": 100})
        values = page.get("values", [])
        entries += values
        if page.get("isLast", True) or not values:
            return entries, len(entries) >= page.get("total", len(entries))


def text(value):
    if isinstance(value, dict):
        return value.get("name") or value.get("value") or value.get("title") or value.get("key") or ""
    return ", ".join(text(v) for v in value) if isinstance(value, list) else str(value or "")


def pull(client, jql, status_map, phrases, pulled_at, quarantine, team_field=None, epic_field=None):
    for s in client.call("/status") or []:
        status_map.category(s["name"], (s.get("statusCategory") or {}).get("key"))
    raws, total = search(client, jql, FIELDS + [f for f in (team_field, epic_field) if f])
    issues, held = [], []
    for raw in raws:
        f = raw["fields"]
        entries, complete = changelog(client, raw)
        changes, old_keys = [], []
        for h in entries:
            for item in h.get("items", []):
                if item.get("field") == "status":
                    changes.append({"at": h["created"], "from": item.get("fromString"), "to": item.get("toString")})
                elif item.get("field") == "Key":      # moved between projects
                    old_keys.append(item.get("fromString"))
        epic = text(f.get(epic_field)) if epic_field else (f.get("parent") or {}).get("key", "")
        try:
            category = status_map.category(f["status"]["name"], (f["status"].get("statusCategory") or {}).get("key"))
            trans = normalize.transitions(changes, status_map)
        except normalize.UnmappedStatus as e:
            if not quarantine:
                raise normalize.UnmappedStatus("%s: %s" % (raw["key"], e))
            held.append({"key": raw["key"], "epic": epic, "reason": str(e)})
            continue
        links = []
        for l in f.get("issuelinks") or []:
            t = l.get("type") or {}
            for side in ("inward", "outward"):
                if l.get(side + "Issue"):
                    links.append(normalize.link(side, l[side + "Issue"]["key"], t.get("name", ""), t.get("inward", ""), t.get("outward", ""), phrases))
        out = {"key": raw["key"], "type": text(f.get("issuetype")), "title": f.get("summary") or "",
               "team": text(f.get(team_field)) if team_field else raw["key"].rsplit("-", 1)[0], "epic": epic,
               "status": f["status"]["name"], "category": category, "created": common.fmt_utc(f["created"]),
               "transitions": trans, "links": links, "labels": f.get("labels") or [],
               "fix_versions": [text(v) for v in f.get("fixVersions") or []], "source": "jira", "pulled_at": pulled_at,
               "history_complete": complete}
        if old_keys:
            out["previous_keys"] = old_keys
        issues.append(out)
    gaps = normalize.count_gap(len(raws), total) + normalize.unread_link_gaps(issues)
    if not team_field:
        gaps.append("no --team-field given, so each issue's project key was used as its team")
    return issues, {"pulled_at": pulled_at, "source": "jira", "reported_total": total, "fetched": len(raws),
                    "quarantined": held, "gaps": [g for g in gaps if g and not (g.startswith("no --team") and len({i["team"] for i in issues}) == 1)]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--jql", help="default: the charter's scope_query")
    ap.add_argument("--team-field", help="field id that holds the team, for example customfield_10001")
    ap.add_argument("--epic-field", help="field id of the epic link, if the site does not use parent")
    ap.add_argument("--quarantine-unmapped", action="store_true")
    args = ap.parse_args()
    env = common.load_env()
    missing = [k for k in ("JIRA_BASE_URL", "JIRA_TOKEN") if not env.get(k)]
    if missing:
        raise common.CheckError("set %s in the environment or in .env" % " and ".join(missing))
    jql = args.jql or common.load_json(common.program_dir(args.program) / "charter.json")["scope_query"]
    client = Client(env["JIRA_BASE_URL"], env.get("JIRA_EMAIL", ""), env["JIRA_TOKEN"])
    sm = normalize.StatusMap.load()
    phrases = common.load_json(common.ROOT / "config/sources.json").get("link_phrases", {})
    issues, meta = pull(client, jql, sm, phrases, common.fmt_utc(common.utc_now()), args.quarantine_unmapped, args.team_field, args.epic_field)
    normalize.write_snapshot(args.program, issues, meta)
    sm.save()
    for c in sm.conflicts:
        print("status map conflict: " + c)


if __name__ == "__main__":
    common.run_main(main)
