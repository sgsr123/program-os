"""Shared test helpers. Tests run scripts against a temporary root, never the working repo."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for p in ("scripts", "scripts/lib", "scripts/sources", "hooks/claude"):
    sys.path.insert(0, str(REPO / p))

os.environ["OLLAMA_HOST"] = "127.0.0.1:9"        # nothing listens there: a test must not depend on a real Ollama

import common  # noqa: E402


def make_root(base):
    """A minimal Program OS root: config, network, identity and empty ledgers."""
    base = Path(base)
    for d in ("config", "network", "identity"):
        shutil.copytree(REPO / d, base / d)
    for d in ("programs", "memory", "operations"):
        (base / d).mkdir()
    for d, names in (("memory", ["learnings", "failures"]),
                     ("operations", ["gate-results", "skill-usage", "feedback", "audit-log", "outbox"])):
        for n in names:
            common.ensure_ledger(base / d / (n + ".jsonl"))
    return base


def run(script, *args, root=None, stdin=None, cwd=None):
    env = dict(os.environ)
    if root:
        env["PROGRAM_OS_ROOT"] = str(root)
    return subprocess.run([sys.executable, str(REPO / script)] + [str(a) for a in args],
                          input=stdin, env=env, cwd=str(cwd or REPO), text=True, encoding="utf-8",
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class RootCase(unittest.TestCase):
    """A test with its own temporary root."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = make_root(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def run_ok(self, script, *args, **kw):
        r = run(script, *args, root=self.root, **kw)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def write_program(self, slug, issues, charter=None, pulled_at="2026-06-19T18:00:00Z", meta=None):
        d = self.root / "programs" / slug
        snap = d / "cache" / pulled_at[:10]
        for i in issues:
            i["pulled_at"] = pulled_at
        common.write_jsonl(snap / "issues.jsonl", issues, "issue")
        common.write_json(snap / "snapshot-meta.json", dict({"pulled_at": pulled_at, "quarantined": []}, **(meta or {})))
        common.write_json(d / "charter.json", dict({
            "goal": "g", "outcomes": [], "scope_query": "q", "in_scope_epics": [], "teams": [], "sources": [],
            "definition_of_done": ["merge", "deploy:prod"],
            "baseline": {"date": "2026-01-05", "committed_finish": "", "scope_count": 0},
            "_freshness": {"last_reviewed": pulled_at[:10], "stale_after_days": 14}}, **(charter or {})))
        return d


def issue(key, moves=(), created="2026-01-05T08:00:00Z", team="alpha", type="Story", epic="E1", links=(), **kw):
    """moves: [(iso time, category)], starting from todo."""
    names = {"todo": "To Do", "in_progress": "In Progress", "done": "Done"}
    cur, trans = "todo", []
    for at, cat in moves:
        trans.append({"at": at, "from": names[cur], "to": names[cat], "from_cat": cur, "to_cat": cat})
        cur = cat
    out = {"key": key, "type": type, "title": key, "team": team, "epic": epic, "status": names[cur],
           "category": cur, "created": created, "transitions": trans,
           "links": [{"type": "blocks", "direction": d, "other": o} for d, o in links],
           "labels": [], "fix_versions": [], "source": "test", "pulled_at": "2026-06-19T18:00:00Z",
           "history_complete": True}
    out.update(kw)
    return out


def load_out(r):
    return json.loads(r.stdout)
