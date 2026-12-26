#!/usr/bin/env python3
"""Pull issues from any tool with a JSON REST API and an API key. Read-only: it sends GET and nothing else.

The source's entry in config/sources.json needs a field_map (see connector_normalize.py) and an api block:

  "api": {"base_url": "https://gitlab.com/api/v4", "path": "/projects/123/issues", "params": {"scope": "all"},
          "token_env": "GITLAB_TOKEN", "header": "PRIVATE-TOKEN", "prefix": "",
          "paging": {"kind": "page", "param": "page", "size_param": "per_page", "size": 100}}

token_env is the NAME of the variable in .env, never the key. header defaults to Authorization, and prefix
to "Bearer ". user_env names a user variable, for tools that want user and key as Basic sign-in.
paging.kind: none | page | offset (param, size_param, size) | cursor (param, next = path in the answer) | link.

  python3 scripts/sources/rest_pull.py --program my-program --source gitlab
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import connector_normalize  # noqa: E402
import normalize  # noqa: E402
import webapi  # noqa: E402

MAX_PAGES = 2000


def client_for(source, env, fetch=webapi.http_fetch):
    api = source.get("api") or {}
    for k in ("base_url", "path", "token_env"):
        if not api.get(k):
            raise common.CheckError("source %s needs api.%s in config/sources.json" % (source["id"], k))
    for k in ("token_env", "user_env"):
        if api.get(k) and not re.match(r"^[A-Z][A-Z0-9_]*$", api[k]):
            raise common.CheckError("api.%s of source %s must be the name of a variable in .env, such as MY_TOOL_TOKEN. "
                                    "If you put a key there, remove it and replace the key" % (k, source["id"]))
    missing = [api[k] for k in ("token_env", "user_env") if api.get(k) and not env.get(api[k])]
    if missing:
        raise common.CheckError("set %s in the environment or in .env" % " and ".join(missing))
    token = env[api["token_env"]]
    value = webapi.atlassian_auth(env[api["user_env"]], token) if api.get("user_env") else api.get("prefix", "Bearer ") + token
    return webapi.Client(api["base_url"], {api.get("header", "Authorization"): value}, source["id"], fetch=fetch)


def next_link(headers):
    m = re.search(r'<([^>]+)>\s*;[^,]*rel="?next"?', headers.get("link", ""))
    return m.group(1) if m else None


def pull(source, env, fetch=webapi.http_fetch, one_page=False):
    """Every answer, unchanged, in order."""
    client, api = client_for(source, env, fetch), source["api"]
    paging = api.get("paging") or {"kind": "none"}
    kind, size = paging["kind"], paging.get("size", 100)
    if kind not in ("none", "page", "offset", "cursor", "link"):
        raise common.CheckError("api.paging.kind of source %s is not one of none, page, offset, cursor, link" % source["id"])
    path, params = api["path"], dict(api.get("params") or {})
    if paging.get("size_param"):
        params[paging["size_param"]] = size
    if kind in ("page", "offset"):
        params[paging["param"]] = paging.get("first", 1 if kind == "page" else 0)
    pages, seen, read = [], set(), 0
    while len(pages) < MAX_PAGES:
        data = client.call(path, params)
        records = connector_normalize.dig(data, source["field_map"].get("records"), []) if source["field_map"].get("records") else data
        if kind in ("page", "offset") and pages and not records:
            return pages
        pages.append(data)
        read += len(records)
        if one_page or kind == "none":
            return pages
        if kind in ("page", "offset"):
            if len(records) < size:
                return pages
            params[paging["param"]] = params[paging["param"]] + 1 if kind == "page" else read
            continue
        token = next_link(client.last_headers) if kind == "link" else connector_normalize.dig(data, paging["next"])
        if not token:
            return pages
        if token in seen:
            raise common.CheckError("%s gave the same next page twice, so the pull was stopped" % source["id"])
        seen.add(token)
        if kind == "link":
            path, params = token, None
        else:
            params[paging["param"]] = token
    raise common.CheckError("%s has more than %d pages; narrow the query" % (source["id"], MAX_PAGES))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--source", required=True, help="source id in config/sources.json")
    ap.add_argument("--quarantine-unmapped", action="store_true",
                    help="leave out issues with an unmapped status and list them, instead of failing")
    args = ap.parse_args()
    cfg = common.load_json(common.ROOT / "config/sources.json")
    source = next((s for s in cfg["sources"] if s["id"] == args.source), None)
    if not source or "field_map" not in source or "api" not in source:
        raise common.CheckError("source %s needs an api block and a field_map in config/sources.json" % args.source)
    at = common.fmt_utc(common.utc_now())
    pages = pull(source, common.load_env())
    raw = common.program_dir(args.program) / "cache" / at[:10] / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    for old in raw.glob(source["id"] + "-*.json"):      # an earlier pull today may have had more pages
        old.unlink()
    for n, page in enumerate(pages, 1):
        (raw / ("%s-%04d.json" % (source["id"], n))).write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
    sm = normalize.StatusMap.load()
    issues, meta = connector_normalize.normalize_pages(pages, source, sm, args.quarantine_unmapped, cfg.get("link_phrases", {}), at)
    normalize.write_snapshot(args.program, issues, meta)
    sm.save()
    for c in sm.conflicts:
        print("status map conflict: " + c)


if __name__ == "__main__":
    common.run_main(main)
