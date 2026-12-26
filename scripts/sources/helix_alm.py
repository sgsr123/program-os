#!/usr/bin/env python3
"""Pull issues with full history from Perforce ALM (called Helix ALM until 2026) over REST. Read-only.

Set HELIX_ALM_BASE_URL (https://server:8443), HELIX_ALM_API_KEY, HELIX_ALM_API_SECRET and HELIX_ALM_PROJECT
in .env. If the server uses your company's own certificate, set HELIX_ALM_CA_FILE to its root certificate file.
History is read from each workflow event's "Resulting State" and "Date". Field names differ between sites:
if one is missing, the error lists the names your site uses.

  python3 scripts/sources/helix_alm.py --program my-program --filter "Release 5" --team-field Component
"""
import argparse
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import common  # noqa: E402
import normalize  # noqa: E402
import webapi  # noqa: E402

NEEDED = ("HELIX_ALM_BASE_URL", "HELIX_ALM_API_KEY", "HELIX_ALM_API_SECRET", "HELIX_ALM_PROJECT")


class Labels:
    """The names this site gives to the fields, and the state a new issue starts in."""

    def __init__(self, status="Status", created="Date Created", type="Type", team=None, epic=None, initial="Open"):
        self.status, self.created, self.type, self.team, self.epic, self.initial = status, created, type, team, epic, initial


def connect(env, fetch=None):
    """Trade the API key for a project token, and return a client that uses the token."""
    missing = [k for k in NEEDED if not env.get(k)]
    if missing:
        raise common.CheckError("set %s in the environment or in .env" % " and ".join(missing))
    fetch = fetch or webapi.fetcher(env.get("HELIX_ALM_CA_FILE"))
    base = env["HELIX_ALM_BASE_URL"].rstrip("/")
    if "/api/" not in base:
        base += "/helix-alm/api/v0"         # the old path works on old and new servers
    base += "/" + urllib.parse.quote(env["HELIX_ALM_PROJECT"], safe="")
    key = "ApiKey %s:%s" % (env["HELIX_ALM_API_KEY"], env["HELIX_ALM_API_SECRET"])
    token = webapi.Client(base, {"Authorization": key}, "Helix ALM", fetch=fetch).call("/token")
    return webapi.Client(base, {"Authorization": "Bearer " + token["accessToken"]}, "Helix ALM", fetch=fetch)


def text(field):
    """A field's value as text. The value sits under the name of the field's type."""
    v = (field or {}).get((field or {}).get("type"))
    if isinstance(v, list):
        return ", ".join(text({"type": "x", "x": x}) for x in v)
    if isinstance(v, dict):
        return v.get("label") or v.get("text") or v.get("username") or ""
    return "" if v is None else str(v)


def by_label(item):
    return {f.get("label"): f for f in item.get("fields") or []}


def read_issues(client, params):
    """Every issue, and the total the server reports."""
    issues, page, total = [], 1, None
    while True:
        data = client.call("/issues", dict(params, page=page, per_page=200, formattedText="false", expand="events,links"))
        got, paging = data.get("issues", []), data.get("paging") or {}
        issues += got
        total = paging.get("totalCount", total)
        if not got or page >= (paging.get("totalPages") or 1):
            return issues, total
        page += 1


def state_changes(raw, initial):
    """[{at, from, to}] from the workflow events that moved the issue to another state."""
    moves = []
    for e in (raw.get("events") or {}).get("eventsData") or []:
        f = by_label(e)
        if text(f.get("Resulting State")) and text(f.get("Date")):
            moves.append((common.parse_utc(text(f["Date"])), text(f["Resulting State"])))
    out, now = [], initial
    for at, state in sorted(moves, key=lambda m: m[0]):     # events can be entered late, so order by their date
        if state != now:
            out.append({"at": common.fmt_utc(at), "from": now, "to": state})
            now = state
    return out


def current_state(shown, changes, initial):
    """(state, whether history agrees). Status is shown with extras, such as "Open, assigned to Kai"."""
    last = changes[-1]["to"] if changes else initial
    if shown == last or re.match(re.escape(last) + r"\s*[,(]", shown):
        return last, True
    return re.split(r"\s*[,(]", shown)[0].strip(), False


def read_links(raw, tags, phrases):
    """Links to other issues, and how many point outside this pull. A link's name is read from parent to child."""
    out, outside = [], 0
    flip = {"outward": "inward", "inward": "outward"}
    for l in (raw.get("links") or {}).get("linksData") or []:
        name = (l.get("linkDefinition") or {}).get("name", "")
        family = l.get("parentChildren") or {}
        parent, children = family.get("parent") or {}, family.get("children") or []
        if l.get("type") == "parentChildren":
            is_parent = parent.get("itemID") == raw["id"] and parent.get("itemType") == "issues"
            others, side = (children, "outward") if is_parent else ([parent], "inward")
        else:
            others, side = [p for p in l.get("peers") or [] if p.get("itemID") != raw["id"]], None
        meaning = phrases.get(name.strip().lower()) if side else None
        for o in others:
            if o.get("itemType") != "issues":
                continue
            if o.get("itemID") not in tags:
                outside += 1
            elif meaning in flip:
                out.append({"type": "blocks", "direction": meaning if side == "outward" else flip[meaning], "other": tags[o["itemID"]]})
            else:
                out.append({"type": name, "direction": side or "outward", "other": tags[o["itemID"]]})
    return out, outside


def pull(client, sm, phrases, pulled_at, quarantine, labels, params=None):
    raws, total = read_issues(client, params or {})
    tags = {r["id"]: r["tag"] for r in raws}
    issues, held, outside = [], [], 0
    for raw in raws:
        f = by_label(raw)
        lost = [n for n in (labels.status, labels.created, labels.team, labels.epic) if n and n not in f]
        if lost:
            raise common.CheckError("%s has no field named %s. Its fields are: %s. Set the name with the --*-field options"
                                    % (raw["tag"], " or ".join(lost), ", ".join(sorted(k for k in f if k))))
        changes = state_changes(raw, labels.initial)
        status, agrees = current_state(text(f[labels.status]), changes, labels.initial)
        epic = text(f.get(labels.epic))
        try:
            category, trans = sm.category(status), normalize.transitions(changes, sm)
        except normalize.UnmappedStatus as e:
            if not quarantine:
                raise normalize.UnmappedStatus("%s: %s" % (raw["tag"], e))
            held.append({"key": raw["tag"], "epic": epic, "reason": str(e)})
            continue
        links, out_of_pull = read_links(raw, tags, phrases)
        outside += out_of_pull
        issues.append({"key": raw["tag"], "type": text(f.get(labels.type)), "title": text(f.get("Summary")), "team": text(f.get(labels.team)),
                       "epic": epic, "status": status, "category": category, "created": common.fmt_utc(text(f[labels.created])),
                       "transitions": trans, "links": links, "labels": [], "fix_versions": [], "source": "helix-alm",
                       "pulled_at": pulled_at, "history_complete": agrees and raw.get("events") is not None})
    gaps = normalize.count_gap(len(raws), total) + normalize.unread_link_gaps(issues)
    if outside:
        gaps.append("%d link%s to issues outside this pull, left out of dependencies" % (outside, "" if outside == 1 else "s"))
    if not labels.team:
        gaps.append("no --team-field given, so the forecast treats every issue as one team")
    return issues, {"pulled_at": pulled_at, "source": "helix-alm", "reported_total": total, "fetched": len(raws),
                    "quarantined": held, "gaps": [g for g in gaps if g]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--filter", help="name of a saved filter in Helix ALM (default: the charter's scope_query)")
    ap.add_argument("--all", action="store_true", help="every issue in the project, with no filter")
    ap.add_argument("--team-field", help="field that holds the team")
    ap.add_argument("--epic-field", help="field that groups issues into an epic or release")
    ap.add_argument("--status-field", default="Status")
    ap.add_argument("--created-field", default="Date Created")
    ap.add_argument("--type-field", default="Type")
    ap.add_argument("--initial-state", default="Open", help="the state a new issue starts in (default Open)")
    ap.add_argument("--quarantine-unmapped", action="store_true",
                    help="leave out issues with an unmapped status and list them, instead of failing")
    args = ap.parse_args()
    name = None if args.all else args.filter or common.load_json(common.program_dir(args.program) / "charter.json")["scope_query"]
    sm = normalize.StatusMap.load()
    phrases = common.load_json(common.ROOT / "config/sources.json").get("link_phrases", {})
    labels = Labels(args.status_field, args.created_field, args.type_field, args.team_field, args.epic_field, args.initial_state)
    issues, meta = pull(connect(common.load_env()), sm, phrases, common.fmt_utc(common.utc_now()), args.quarantine_unmapped, labels,
                        {"filterID": name} if name else {})
    normalize.write_snapshot(args.program, issues, meta)


if __name__ == "__main__":
    common.run_main(main)
