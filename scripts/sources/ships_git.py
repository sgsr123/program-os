#!/usr/bin/env python3
"""Append merge and deploy records to programs/<slug>/ships.jsonl, linked to issue keys. Read-only on the code host.

  python3 scripts/sources/ships_git.py --program my-program --repo ../service --deploy-tags "v*"
  python3 scripts/sources/ships_git.py --program my-program --gh owner/name --deploys deploys.json
  python3 scripts/sources/ships_git.py --program fixture --log-file fixtures/raw/git-merges.log --deploys fixtures/raw/deploys.json

--deploys takes a CD export: a JSON list of {"sha": or "refs": [keys], "env": "prod", "at": UTC time}.
With no deploy source, deploys are recorded as "not covered". Run it again at any time: only new records are added.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import common  # noqa: E402

LOG_FORMAT = "--format=%H%x1f%cI%x1f%s %b%x1e"

GH_KEYS = ("GH_TOKEN", "GITHUB_TOKEN", "GH_HOST", "GH_ENTERPRISE_TOKEN")


def find_keys(text, pattern):
    # branch names are often lower case
    return sorted(set(re.findall(r"(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])" % pattern, text.upper())))


def parse_log(text):
    for rec in re.split(r"\x1e\n?|\n(?=[0-9a-z]+\x1f)", text):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) == 3:
            yield parts[0], parts[1], parts[2]


def link_merges(merges, pattern, source):
    records, orphans, by_sha = [], 0, {}
    for sha, when, text in merges:
        keys = find_keys(text, pattern)
        by_sha[sha] = keys
        orphans += not keys
        records += [{"ref": k, "kind": "merge", "at": common.fmt_utc(when), "sha": sha, "env": "", "source": source} for k in keys]
    return records, orphans, by_sha


def link_deploys(deploys, by_sha, source):
    records, unknown = [], 0
    for d in deploys:
        keys = d.get("refs") or by_sha.get(d.get("sha"), [])
        unknown += not keys
        records += [{"ref": k, "kind": "deploy", "at": common.fmt_utc(d["at"]), "sha": d.get("sha", ""),
                     "env": d.get("env", ""), "source": source} for k in keys]
    return records, unknown


def tag_deploys(repo, tags, env):
    """Each merge counts as deployed at the first matching tag that contains it."""
    out, seen = [], set()
    listing = common.git("for-each-ref", "--sort=creatordate", "--format=%(refname:short)%09%(creatordate:iso-strict)",
                         "refs/tags/" + tags, cwd=repo).stdout.decode("utf-8")
    for line in listing.splitlines():
        tag, when = line.split("\t")
        for sha in common.git("log", "--merges", "--format=%H", tag, cwd=repo).stdout.decode().split():
            if sha not in seen:
                seen.add(sha)
                out.append({"sha": sha, "env": env, "at": when})
    return out


def from_gh(prs, total, pattern):
    merges = [((p.get("mergeCommit") or {}).get("oid", ""), p["mergedAt"], "%s %s" % (p["headRefName"], p["title"])) for p in prs]
    records, orphans, by_sha = link_merges(merges, pattern, "gh")
    gaps = [] if total == len(prs) else ["read %d of %s merged pull requests" % (len(prs), total)]
    return records, {"merge": "covered", "merges_read": len(prs), "merges_without_key": orphans, "gaps": gaps, "_by_sha": by_sha}


def gh_env(values=None):
    """The environment for gh, with GitHub keys from .env added. Other keys in .env are not passed on."""
    values = common.load_env() if values is None else values
    return dict(os.environ, **{k: values[k] for k in GH_KEYS if values.get(k)})


def gh(*args):
    r = subprocess.run(["gh"] + list(args), env=gh_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode:
        raise common.CheckError("gh failed: %s" % r.stderr.decode("utf-8", "replace").strip())
    return json.loads(r.stdout.decode("utf-8"))


def collect(repo=None, log_file=None, gh_repo=None, deploys=None, deploy_tags=None, env="prod", pattern=r"[A-Z][A-Z0-9]+-\d+"):
    if gh_repo:
        prs = gh("pr", "list", "--repo", gh_repo, "--state", "merged", "--limit", "1000",
                 "--json", "number,mergedAt,mergeCommit,headRefName,title")
        total = gh("api", "search/issues?q=repo:%s+is:pr+is:merged&per_page=1" % gh_repo).get("total_count")
        records, cov = from_gh(prs, total, pattern)
    else:
        text = (common.git("log", "--merges", LOG_FORMAT, cwd=repo).stdout.decode("utf-8", "replace") if repo
                else Path(log_file).read_text(encoding="utf-8"))
        merges = list(parse_log(text))
        records, orphans, by_sha = link_merges(merges, pattern, "git")
        cov = {"merge": "covered", "merges_read": len(merges), "merges_without_key": orphans, "gaps": [], "_by_sha": by_sha}
        if repo:
            cov["gaps"].append("merge commits only: squash merges and direct pushes are not read from a clone (use --gh)")
    by_sha = cov.pop("_by_sha")
    cov["deploy"] = "covered" if deploys is not None or deploy_tags else "not covered"
    listed = list(deploys or [])
    if deploy_tags:
        if not repo:
            raise common.CheckError("--deploy-tags needs --repo")
        listed += tag_deploys(repo, deploy_tags, env)
    recs, unknown = link_deploys(listed, by_sha, "tags" if deploy_tags else "cd-export")
    cov["deploys_without_key"] = unknown
    return records + recs, cov


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--repo", help="path of a local clone")
    src.add_argument("--log-file", help="saved git log: sha, UTC time and subject, separated by 0x1f")
    src.add_argument("--gh", help="owner/name, read with the gh CLI: its own sign-in, or GH_TOKEN from .env")
    ap.add_argument("--deploys", help="JSON export of deploy records")
    ap.add_argument("--deploy-tags", help="tag pattern that marks a production release, for example \"v*\"")
    ap.add_argument("--env", default="prod", help="environment that --deploy-tags stand for")
    args = ap.parse_args()
    pattern = common.load_json(common.ROOT / "config/sources.json").get("key_pattern") or r"[A-Z][A-Z0-9]+-\d+"
    prog = common.program_dir(args.program)
    deploys = json.loads(Path(args.deploys).read_text(encoding="utf-8")) if args.deploys else None
    records, cov = collect(args.repo, args.log_file, args.gh, deploys, args.deploy_tags, args.env, pattern)
    ledger = prog / "ships.jsonl"
    common.ensure_ledger(ledger)

    def ident(r):
        return r["ref"], r["kind"], r.get("sha", ""), r.get("env", "")
    seen, new = {ident(r) for r in common.read_jsonl(ledger)}, []
    for r in records:
        if ident(r) not in seen:
            seen.add(ident(r))
            common.validate_record(r, "ship")
            new.append(common.dumps(r) + "\n")
    with open(ledger, "a", encoding="utf-8", newline="\n") as f:
        f.writelines(new)
    common.write_json(prog / "cache" / "ships-coverage.json", cov)
    print("ships: %d new records from %d merges (%d without an issue key); deploys %s"
          % (len(new), cov["merges_read"], cov["merges_without_key"], cov["deploy"]))
    for g in cov["gaps"]:
        print("gap: " + g)


if __name__ == "__main__":
    common.run_main(main)
