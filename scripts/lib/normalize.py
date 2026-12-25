"""Shared parts of the source adapters: status mapping, link direction, writing a snapshot."""
import common

# Jira's category keys, and the plain names other trackers use
TRACKER_CATEGORIES = {
    "new": "todo", "indeterminate": "in_progress", "done": "done",
    "todo": "todo", "to do": "todo", "in_progress": "in_progress", "in progress": "in_progress",
    "backlog": "todo", "unstarted": "todo", "started": "in_progress", "completed": "done",
}


class UnmappedStatus(common.CheckError):
    pass


class StatusMap:
    def __init__(self, mapping):
        bad = {k: v for k, v in mapping.items() if v not in common.CATEGORIES}
        if bad:
            raise common.CheckError("status-map.json has invalid categories: %s" % bad)
        self.mapping, self.added, self.conflicts = dict(mapping), {}, []

    @classmethod
    def load(cls):
        return cls(common.load_json(common.ROOT / "config/status-map.json")["statuses"])

    def category(self, name, tracker_category=None):
        """The tracker's own category when it gives one, else the map, else an error."""
        own = TRACKER_CATEGORIES.get(str(tracker_category or "").strip().lower())
        if own:
            if name not in self.mapping:
                self.added[name] = own
            elif self.mapping[name] != own:
                self.conflicts.append("%s: map says %s, tracker says %s" % (name, self.mapping[name], own))
            self.mapping[name] = own
        if name not in self.mapping:
            raise UnmappedStatus("status \"%s\" is not in config/status-map.json" % name)
        return self.mapping[name]

    def save(self):
        """Record categories that the tracker supplied for names the map did not have."""
        if self.added:
            path = common.ROOT / "config/status-map.json"
            data = common.load_json(path)
            data["statuses"].update(self.added)
            common.write_json(path, data)


def transitions(changes, status_map):
    """changes: [{at, from, to}] status changes in any order."""
    out = []
    for c in sorted(changes, key=lambda c: common.parse_utc(c["at"])):
        out.append({"at": common.fmt_utc(c["at"]), "from": c["from"], "to": c["to"],
                    "from_cat": status_map.category(c["from"]), "to_cat": status_map.category(c["to"])})
    return out


def link(side, other, name, inward, outward, phrases):
    """Canonical link as read from this issue. side is the end the OTHER issue sits on.

    The wording of that side decides the direction: "blocks" means this issue blocks the
    other, "depends on" means the other blocks this one. Any other wording keeps its own type.
    """
    words = str(outward if side == "outward" else inward or "").strip().lower()
    direction = phrases.get(words)
    if direction in ("outward", "inward"):
        return {"type": "blocks", "direction": direction, "other": other}
    return {"type": name or words, "direction": side, "other": other}


def unread_link_gaps(issues):
    """Link types that sound like blocking but matched no known wording."""
    odd = sorted({l["type"] for i in issues for l in i["links"]
                  if l["type"] != "blocks" and any(w in l["type"].lower() for w in ("block", "depend"))})
    return ["link type not understood, left out of dependencies: %s" % t for t in odd]


def write_snapshot(slug, issues, meta):
    """Write cache/<date>/issues.jsonl and snapshot-meta.json. meta must carry pulled_at."""
    meta.setdefault("quarantined", [])
    meta.setdefault("gaps", [])
    keys = [i["key"] for i in issues]
    dup = sorted({k for k in keys if keys.count(k) > 1}) if len(set(keys)) != len(keys) else []
    if dup:
        raise common.CheckError("the pull returned these keys twice: %s" % ", ".join(dup[:10]))
    d = common.program_dir(slug) / "cache" / meta["pulled_at"][:10]
    common.write_jsonl(d / "issues.jsonl", issues, "issue")
    common.write_json(d / "snapshot-meta.json", meta)
    full = sum(1 for i in issues if i["history_complete"])
    print("snapshot %s: %d issues, %d with full history, %d quarantined"
          % (common.rel(d), len(issues), full, len(meta["quarantined"])))
    for g in meta["gaps"]:
        print("gap: " + g)
    return d


def count_gap(fetched, total, what="issues"):
    if total is None:
        return ["the source reports no total, so %d %s could not be checked for completeness" % (fetched, what)]
    if fetched != total:
        return ["read %d of %d %s that the source reports" % (fetched, total, what)]
    return []
