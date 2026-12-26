#!/usr/bin/env python3
"""Prove that the build works. Prints PASS or FAIL per check; exits 0 only when all pass.

  python3 scripts/verify_build.py

Everything runs in temporary folders, so it never changes the working repo. The slow parts
(unit tests, ten backtest seeds, test commits) run side by side.
"""
import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import normalize  # noqa: E402
import backtest  # noqa: E402
import forecast  # noqa: E402
import make_fixtures  # noqa: E402
import sync_surfaces  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent / "sources"))
import connector_normalize  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SEEDS = [42, 1, 2, 3, 4, 5, 6, 7, 8, 9]
P85_BAND, P50_BAND, MIN_UNSTABLE = (0.75, 0.92), (0.42, 0.65), 9
SKILLS = ["program-onboard", "status-trueup", "forecast", "raid-review", "dependency-map", "meeting-debrief", "steerco-prep",
          "premortem", "retro-to-memory", "session-boot", "system-map"]
PATHS = """RULES.md CLAUDE.md README.md BUILD-STATE.md .gitignore .env.example .claude/settings.json .github/copilot-instructions.md .vscode/tasks.json
hooks/run.sh .github/workflows/tests.yml hooks/claude/session_start.py hooks/claude/guard_jsonl.py hooks/claude/outward_guard.py hooks/claude/verify_grounding.py hooks/git/pre-commit
.github/hooks/program-os.json hooks/copilot/copilotlib.py hooks/copilot/session_start.py hooks/copilot/guard.py hooks/copilot/turn_end.py
identity/operating-principles.md identity/voice.md config/sources.json config/status-map.json config/calendar.json
config/outward-tools.json config/skills.json config/program-types.json portfolio/portfolio.json network/stakeholders.json
memory/learnings.jsonl memory/failures.jsonl memory/heuristics.json operations/session-state.json operations/gate-results.jsonl
operations/skill-usage.jsonl operations/feedback.jsonl operations/audit-log.jsonl operations/outbox.jsonl
programs/fixture/charter.json programs/fixture/raid.jsonl programs/fixture/decisions.jsonl programs/fixture/actions.jsonl
programs/fixture/sessions.jsonl programs/fixture/open-work.jsonl programs/fixture/knowledge/index.md
programs/fixture/dependencies.jsonl programs/fixture/forecasts.jsonl programs/fixture/ships.jsonl programs/fixture/status programs/fixture/memos
scripts/lib/common.py scripts/lib/search_index.py scripts/lib/embeddings.py config/search.json fixtures/expected.json fixtures/search-questions.json tests""".split()


def clean_env(root=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "PROGRAM_OS_ROOT"}
    if root:
        env["PROGRAM_OS_ROOT"] = str(root)
    return env


def sh(args, cwd=REPO, root=None):
    return subprocess.run([str(a) for a in args], cwd=str(cwd), env=clean_env(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace")


def py(script, *args, **kw):
    return sh([sys.executable, REPO / script] + list(args), **kw)


def tail(r, n=6):
    return "\n".join(r.stdout.strip().splitlines()[-n:])


# ---------- parts ----------

def missing_paths(paths):
    return [p for p in paths if not (REPO / p).exists()]


def scripts():
    return sorted(p.relative_to(REPO / "scripts").as_posix() for d in ("scripts", "scripts/sources") for p in (REPO / d).glob("*.py")
                  if p.name != "__init__.py") + ["lib/common.py"]


def undocumented(names, readme):
    return [s for s in names if "python3 scripts/" + s not in readme]


def skill_problems():
    out = []
    for name in SKILLS:
        path = REPO / "skills" / name / "SKILL.md"
        if not path.exists():
            out.append("skills/%s is missing" % name)
            continue
        try:
            meta, _ = sync_surfaces.parse_skill(path.read_text(encoding="utf-8"))
        except common.CheckError as e:
            out.append("%s: %s" % (name, e))
            continue
        out += ["%s: no %s" % (name, k) for k in ("name", "description", "quality_gates") if not meta.get(k)]
        out += ["%s: no %s" % (name, w) for w in (".claude/skills/%s/SKILL.md" % name, ".github/skills/%s/SKILL.md" % name,
                                                ".github/prompts/%s.prompt.md" % name) if not (REPO / w).exists()]
    return out


def judge_backtest(results):
    n = sum(r["n"] for r in results)
    p85, p50 = sum(r["p85_hits"] for r in results) / n, sum(r["p50_hits"] for r in results) / n
    unstable = sum(r["regime"] == "unstable" for r in results)
    ok = P85_BAND[0] <= p85 <= P85_BAND[1] and P50_BAND[0] <= p50 <= P50_BAND[1] and unstable >= MIN_UNSTABLE
    lines = ["pooled over %d replay points: P85 hit rate %.1f%% (band 75-92), P50 hit rate %.1f%% (band 42-65)" % (n, 100 * p85, 100 * p50),
             "regime change called unstable on %d of %d seeds (needs %d)" % (unstable, len(results), MIN_UNSTABLE)]
    lines += ["seed %2d: n=%d  P85 %.0f%%  P50 %.0f%%  insufficient history %d  regime %s"
              % (r["seed"], r["n"], 100 * r["p85_hits"] / r["n"], 100 * r["p50_hits"] / r["n"], r["insufficient"], r["regime"]) for r in results]
    return ok, lines


def run_seed(seed):
    """Fixtures, backtest and regime check for one seed. Runs in its own process."""
    cal = common.Calendar()
    with tempfile.TemporaryDirectory() as t:
        expected = make_fixtures.write(t, seed)
        history = common.read_jsonl(Path(t) / "history/issues.jsonl")
        epics = common.load_json(Path(t) / "history/epics.json")["epics"]
        cfg = common.load_json(REPO / "config/sources.json")
        source = next(s for s in cfg["sources"] if s["id"] == "fixture-tracker")
        status = normalize.StatusMap(common.load_json(REPO / "config/status-map.json")["statuses"])
        issues, _ = connector_normalize.normalize_pages([common.load_json(Path(t) / "raw/tracker.json")], source, status, True, cfg["link_phrases"])
    b = backtest.backtest(history, epics, cal)
    regime = expected["regime_change"]
    team = [i for i in common.truncate(issues, regime["as_of"]) if i["team"] == regime["team"]]
    return {"seed": seed, "n": b["n"], "p85_hits": sum(p["hit_p85"] for p in b["points"]), "p50_hits": sum(p["hit_p50"] for p in b["points"]),
            "insufficient": b["insufficient_history_points"], "regime": forecast.stability(team, regime["as_of"], cal)[0]}


def test_commits():
    """In a throwaway clone of the working files: two bad commits must be refused, and a good one accepted."""
    out = []
    with tempfile.TemporaryDirectory() as t:
        clone = Path(t) / "clone"

        def git(*a):
            return sh(["git", "-c", "user.name=verify", "-c", "user.email=verify@example.com"] + list(a), cwd=clone)
        r = sh(["git", "clone", "-q", REPO, clone], cwd=t)
        if r.returncode:
            return ["clone failed: " + tail(r)]
        for p in sh(["git", "ls-files", "-z"], cwd=clone).stdout.split("\0"):
            if p and not (REPO / p).exists():
                (clone / p).unlink()
        for p in sh(["git", "ls-files", "-co", "--exclude-standard", "-z"]).stdout.split("\0"):
            if p and (REPO / p).is_file():
                (clone / p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(REPO / p), str(clone / p))
        git("add", "-A")
        git("commit", "-q", "--no-verify", "--allow-empty", "-m", "base")
        git("config", "core.hooksPath", "hooks/git")
        base = git("rev-parse", "HEAD").stdout

        def attempt(label, change, refuse_with):
            change()
            git("add", "-A")
            r = git("commit", "-m", "test")
            moved = git("rev-parse", "HEAD").stdout != base
            if refuse_with and (r.returncode == 0 or moved):
                out.append("%s was accepted" % label)
            elif refuse_with and refuse_with not in r.stdout:
                out.append("%s was refused for another reason: %s" % (label, tail(r)))
            elif not refuse_with and (r.returncode or not moved):
                out.append("%s was refused: %s" % (label, tail(r)))
            git("reset", "-q", "--hard", base.strip())
        ledger = clone / "programs/fixture/raid.jsonl"

        def edit():
            common.write_text(ledger, ledger.read_text(encoding="utf-8").replace("R-001", "R-901", 1))

        def append():
            with open(ledger, "a", encoding="utf-8", newline="\n") as f:
                f.write(common.dumps({"id": "R-990", "type": "risk", "title": "t", "owner": "o", "raised_date": "2026-06-19", "status": "active"}) + "\n")
        attempt("an edit to an old JSONL line", edit, "an existing line was changed")
        attempt("a status file with no grounding line",
                lambda: common.write_text((clone / "programs/fixture/status/2026-06-19-team.md"), "# Status\n\nAudience: team\n\n## Not covered\n\n- x\n"),
                "no grounding line")
        attempt("a good append", append, None)
    return out


def pipeline():
    """The fixture pipeline from raw files to a status pack, in a temporary root. Returns (run problems, answer problems)."""
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        for d in ("config", "network"):
            shutil.copytree(str(REPO / d), str(root / d))
        (root / "programs").mkdir()
        r = py("scripts/make_fixtures.py", "--seed", "42", "--out", root / "fixtures", "--install", root=root)
        steps = [("make_fixtures --install", r)]
        for name, args in (("flow_metrics", ["--series"]), ("forecast", []), ("deps_graph", []), ("evidence_check", ["--keys"]), ("raid_check", []), ("status_pack", [])):
            steps.append((name, py("scripts/%s.py" % name, "--program", "fixture", *args, root=root)))
        failed = ["%s exited %d: %s" % (n, r.returncode, tail(r)) for n, r in steps if r.returncode]
        if failed:
            return failed, ["the pipeline did not finish"]
        exp = common.load_json(root / "fixtures/expected.json")
        pack = common.load_json(next(root.glob("programs/fixture/cache/*/status-pack.json")))
        done = json.loads(dict(steps)["evidence_check"].stdout)["done_keys"]
        meet = json.loads(py("scripts/meeting_extract.py", root / "fixtures/transcript.md", "--program", "fixture", root=root).stdout)
        strict = py("scripts/sources/connector_normalize.py", "--program", "fixture", "--source", "fixture-tracker", "--raw",
                    root / "fixtures/raw/tracker.json", root=root)
    late = [(e["from"], e["to"]) for e in pack["dependencies"]["late_edges"]]
    false_done = sorted(set(done) - set(exp["true_done"]))
    regime = exp["regime_change"]
    checks = [
        ("watermelons", [c["key"] for c in pack["evidence"]["claimed"]] == exp["watermelons"]),
        ("false done verdicts: %s" % false_done[:5], not false_done),
        ("every evidenced item is done", sorted(done) == exp["true_done"]),
        ("dependency cycle", [sorted(c) for c in pack["dependencies"]["cycles"]] == [exp["cycle"]]),
        ("dependency gate faults", sorted({e["from"] for e in pack["dependencies"]["cross_team_incomplete"]})
         == exp["expected_gate_failures"]["dependency-map"]["every_cross_team_blocker_has_owner_and_need_by"]),
        ("critical path", pack["dependencies"]["critical_path"]["keys"] == exp["critical_path"]),
        ("late cross-team blocker on the critical path", late == [(exp["late_blocker"]["from"], exp["late_blocker"]["to"])]
         and pack["dependencies"]["late_edges"][0]["on_critical_path"]),
        ("RAID items with no owner", pack["raid"]["gate_failures"] == exp["raid_no_owner"]),
        ("RAID item past its trigger", [r["id"] for r in pack["raid"]["past_trigger"]] == exp["raid_past_trigger"]),
        ("aging items", set(exp["aging_wip"]) <= {i["key"] for i in pack["flow"]["aging_wip"]["items"]}),
        ("unmapped status is listed", any(exp["unmapped"]["issue"] in n for n in pack["not_covered"])),
        ("unmapped status fails without the flag", strict.returncode != 0 and exp["unmapped"]["status"] in strict.stdout),
        ("six actions, one with no owner", len(meet["actions"]) == 6 and [a["text"] for a in meet["flagged"]] == exp["actions"]["no_owner"]),
        ("regime change is unstable", pack["forecast"]["by_team"][regime["team"]]["stability"] == "unstable")]
    return [], [name for name, ok in checks if not ok]


# ---------- the run ----------

def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    workers = max(2, min(4, (os.cpu_count() or 2) - 1))
    with concurrent.futures.ThreadPoolExecutor(3) as threads, concurrent.futures.ProcessPoolExecutor(workers) as procs:
        seeds = [procs.submit(run_seed, s) for s in SEEDS]
        unit = threads.submit(sh, [sys.executable, "-m", "unittest", "discover", "-s", "tests"])
        commits, pipe = threads.submit(test_commits), threads.submit(pipeline)
        seeds, unit, commits, (ran, answers) = [s.result() for s in seeds], unit.result(), commits.result(), pipe.result()

    failures = [0]

    def report(n, title, problems, notes=()):
        failures[0] += bool(problems)
        print("%s  %d. %s" % ("FAIL" if problems else "PASS", n, title))
        for line in list(problems) + list(notes):
            print("        " + str(line).replace("\n", "\n        "))

    ignore = (REPO / ".gitignore").read_text(encoding="utf-8")
    report(1, "every path exists, for both agents", ["missing: " + p for p in missing_paths(PATHS)]
           + [".gitignore does not cover " + w for w in ("cache/", ".env") if w not in ignore])
    r = py("scripts/jsonl_check.py")
    report(2, "every JSONL file is valid", [tail(r)] if r.returncode else [], [] if r.returncode else [tail(r, 1)])
    report(3, "unit tests", [tail(unit, 25)] if unit.returncode else [], [] if unit.returncode else [l for l in unit.stdout.splitlines() if l.startswith("Ran ")])
    r = py("scripts/sync_surfaces.py", "--check")
    same = (REPO / "RULES.md").read_text(encoding="utf-8").strip() in (REPO / ".github/copilot-instructions.md").read_text(encoding="utf-8")
    report(4, "eleven skills, their wrappers and prompts, no drift", skill_problems() + ([tail(r)] if r.returncode else [])
           + ([] if same else ["copilot-instructions.md does not hold RULES.md word for word"]))
    settings = common.load_json(REPO / ".claude/settings.json")["hooks"]
    wired = " ".join(h["command"] for g in settings.values() for m in g for h in m["hooks"])
    tasks = [x["label"] for x in common.load_json(REPO / ".vscode/tasks.json")["tasks"]]
    path = sh(["git", "config", "core.hooksPath"]).stdout.strip()
    report(5, "hooks are wired, and bad commits are refused",
           ["not wired: " + h for h in ("session_start", "guard_jsonl", "outward_guard", "verify_grounding") if h + ".py" not in wired]
           + (["the hook stdin tests failed (see 3)"] if unit.returncode and "test_claude_hooks" in unit.stdout else [])
           + ([] if path == "hooks/git" else ["core.hooksPath is \"%s\"; run scripts/install_git_hooks.py" % path])
           + commits + ["missing VS Code task: " + x for x in ("Program OS: briefing", "Program OS: verify") if x not in tasks])
    report(6, "the fixture pipeline runs end to end", ran)
    report(7, "every planted answer is found, with no false done", ["wrong: " + a for a in answers])
    ok, lines = judge_backtest(seeds)
    report(8, "fixture backtest, ten seeds pooled", [] if ok else ["outside the bands"], lines)
    r = py("scripts/check_secrets.py", "--all")
    report(9, "no secrets and no home-directory paths", [tail(r)] if r.returncode else [])
    readme = (REPO / "README.md").read_text(encoding="utf-8") if (REPO / "README.md").exists() else ""
    names = scripts()
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        broken = [n for n, r in zip(names, pool.map(lambda n: py("scripts/" + n, "--help"), names)) if r.returncode]
    report(10, "README documents every script", ["no example for scripts/" + s for s in undocumented(names, readme)] + ["--help fails: scripts/" + s for s in broken])
    print("\n%s" % ("BUILD PASSES" if not failures[0] else "BUILD FAILS: %d of 10 checks" % failures[0]))
    return 1 if failures[0] else 0


if __name__ == "__main__":
    common.run_main(main)
