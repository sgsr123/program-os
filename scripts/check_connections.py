#!/usr/bin/env python3
"""Try each API key in .env with one read-only call, and say what works. Keys are never printed.

  python3 scripts/check_connections.py

Exits 1 if a connection you set up fails, or if git could pick up .env. MCP servers are not tested here:
the agent signs in to those itself.
"""
import argparse
import subprocess
import sys
from pathlib import Path

for d in ("lib", "sources"):
    sys.path.insert(0, str(Path(__file__).resolve().parent / d))
import common  # noqa: E402
import confluence_rest  # noqa: E402
import helix_alm  # noqa: E402
import jira_rest  # noqa: E402
import rest_pull  # noqa: E402
import ships_git  # noqa: E402
import webapi  # noqa: E402


def gh_signed_in(env):
    """None when there is nothing to test, else whether GitHub accepts the sign-in."""
    try:
        r = subprocess.run(["gh", "api", "user", "--silent"], env=ships_git.gh_env(env), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        if env.get("GH_TOKEN"):
            raise common.CheckError("GH_TOKEN is set, but the gh command is not installed")
        return None
    return True if r.returncode == 0 else (False if env.get("GH_TOKEN") else None)


def jira(env, fetch):
    if not env.get("JIRA_BASE_URL") and not env.get("JIRA_TOKEN"):
        return "not set", "JIRA_BASE_URL, JIRA_TOKEN"
    for k in ("JIRA_BASE_URL", "JIRA_TOKEN"):
        if not env.get(k):
            raise common.CheckError("%s is empty" % k)
    jira_rest.Client(env["JIRA_BASE_URL"], env.get("JIRA_EMAIL", ""), env["JIRA_TOKEN"], fetch=fetch).call("/myself")
    return "ok", "signed in"


def confluence(env, fetch):
    own = env.get("CONFLUENCE_BASE_URL") or env.get("CONFLUENCE_TOKEN")
    try:
        client = confluence_rest.connect(env, fetch)
    except common.CheckError:
        if own:
            raise
        return "not set", "CONFLUENCE_BASE_URL, CONFLUENCE_TOKEN"
    if client.call("/rest/api/user/current").get("type") == "anonymous":
        raise common.CheckError("Confluence treats the key as signed out")
    return "ok", "signed in" if own else "signed in with the Jira key"


def helix(env, fetch):
    if not any(env.get(k) for k in helix_alm.NEEDED):
        return "not set", ", ".join(helix_alm.NEEDED)
    helix_alm.connect(env, None if fetch is webapi.http_fetch else fetch)
    return "ok", "signed in to the project"


def github(env, gh_ok):
    state = gh_ok(env)
    if state is False:
        raise common.CheckError("GitHub refused GH_TOKEN")
    return ("ok", "signed in") if state else ("not set", "GH_TOKEN, or run gh auth login")


def check(env, sources, fetch=webapi.http_fetch, gh_ok=gh_signed_in):
    """[(name, ok | failed | not set, detail)]"""
    tests = [("jira", lambda: jira(env, fetch)), ("confluence", lambda: confluence(env, fetch)),
             ("helix-alm", lambda: helix(env, fetch)), ("github", lambda: github(env, gh_ok))]
    for s in sources:
        if s.get("api"):
            tests.append((s["id"], lambda s=s: ("ok", "first page has %d bytes of data" % len(str(rest_pull.pull(s, env, fetch, True))))))
    out = []
    for name, test in tests:
        try:
            out.append((name,) + tuple(test()))
        except common.CheckError as e:
            out.append((name, "failed", str(e)))
    return out


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    env = common.load_env()
    ignored = common.git("check-ignore", "-q", ".env", check=False).returncode == 0
    tracked = bool(common.git("ls-files", ".env").stdout.strip())
    bad = tracked or not ignored
    print(".env: %s, %s" % ("present" if (common.ROOT / ".env").exists() else "not created yet (copy .env.example)",
                            "NOT SAFE: git can see it" if bad else "ignored by git"))
    for name, state, detail in check(env, common.load_json(common.ROOT / "config/sources.json")["sources"]):
        optional = name == "confluence" and not env.get("CONFLUENCE_BASE_URL") and not env.get("CONFLUENCE_TOKEN")
        bad = bad or (state == "failed" and not optional)
        print("%-12s %-8s %s%s" % (name, state, detail, " (fine if you don't use Confluence)" if state == "failed" and optional else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    common.run_main(main)
