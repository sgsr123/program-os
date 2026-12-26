#!/usr/bin/env python3
"""Save Confluence pages as text, so a skill can read meeting notes and decisions. Read-only.

Cloud: CONFLUENCE_BASE_URL, CONFLUENCE_EMAIL and CONFLUENCE_TOKEN. Data Center: no email. With none
of them set, the JIRA_ values are used, if Confluence is on the same site.
Pages go to programs/<slug>/cache/docs/, which git ignores.

  python3 scripts/sources/confluence_rest.py --program my-program --page 123456
  python3 scripts/sources/confluence_rest.py --program my-program --cql "space = ABC and title ~ 'weekly'"
"""
import argparse
import html
import re
import sys
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import common  # noqa: E402
import webapi  # noqa: E402

BLOCKS = {"p", "div", "br", "table", "ul", "ol", "pre", "blockquote", "ac:structured-macro", "ac:plain-text-body", "ac:task"}
SKIP = {"ac:parameter", "ac:task-id", "ac:task-status"}


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.fresh = [], 0, False

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif re.match(r"h[1-6]$", tag):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "tr":
            self.out.append("\n")
        elif tag in BLOCKS and not (self.out and self.out[-1].endswith(("- ", " | "))):
            self.out.append("\n")
        for k, v in attrs:      # links to people and pages keep their target
            if k in ("ri:content-title", "ri:account-id", "ri:username"):
                self.out.append("[%s]" % v)

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif re.match(r"h[1-6]$", tag) or tag in ("table", "ul", "ol"):
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def to_text(storage):
    """Confluence storage format as plain text with headings, bullets and table rows."""
    p = Text()
    p.feed(re.sub(r"<!\[CDATA\[(.*?)\]\]>", lambda m: html.escape(m.group(1)), storage, flags=re.S))
    p.close()
    lines = [re.sub(r"[ \t\xa0]+", " ", l).strip().rstrip("|").rstrip() for l in "".join(p.out).splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"


def settings(env):
    """(base URL, email, key). The Jira key is used only when Confluence is on the same host."""
    base, jira = env.get("CONFLUENCE_BASE_URL", "").rstrip("/"), env.get("JIRA_BASE_URL", "").rstrip("/")
    email, token = env.get("CONFLUENCE_EMAIL", ""), env.get("CONFLUENCE_TOKEN", "")
    if not base and jira.endswith(".atlassian.net"):
        base = jira
    if not token and base and webapi.origin(base) == webapi.origin(jira):
        email, token = env.get("JIRA_EMAIL", ""), env.get("JIRA_TOKEN", "")
    missing = [n for n, v in (("CONFLUENCE_BASE_URL", base), ("CONFLUENCE_TOKEN", token)) if not v]
    if missing:
        raise common.CheckError("set %s in the environment or in .env" % " and ".join(missing))
    if email and not base.endswith("/wiki"):
        base += "/wiki"
    return base, email, token


def connect(env, fetch=webapi.http_fetch):
    base, email, token = settings(env)
    c = webapi.Client(base, {"Authorization": webapi.atlassian_auth(email, token)}, "Confluence", fetch=fetch)
    c.cloud = bool(email)
    return c


def search(client, cql):
    """The ids of every page that the CQL matches."""
    ids, path, params, seen = [], "/rest/api/content/search", {"cql": cql, "limit": 50}, set()
    while path:
        if path in seen:
            raise common.CheckError("Confluence repeated a result page, so the search was stopped")
        seen.add(path)
        page = client.call(path, params)
        ids += [r["id"] for r in page.get("results", []) if r.get("type") == "page"]
        path, params = (page.get("_links") or {}).get("next"), None
        if path and client.base.endswith("/wiki") and path.startswith("/wiki/"):
            path = path[len("/wiki"):]
    return ids


def read(client, pid):
    if client.cloud:
        p = client.call("/api/v2/pages/%s" % urllib.parse.quote(pid, safe=""), {"body-format": "storage"})
        when = p["version"].get("createdAt", "")
    else:
        p = client.call("/rest/api/content/%s" % urllib.parse.quote(pid, safe=""), {"expand": "body.storage,version"})
        when = p["version"].get("when", "")
    return {"id": str(p["id"]), "title": p["title"], "version": p["version"]["number"], "at": when[:10],
            "url": client.base + (p.get("_links") or {}).get("webui", ""), "text": to_text(p["body"]["storage"]["value"])}


def save(client, ids, folder):
    out = []
    for pid in ids:
        p = read(client, pid)
        path = Path(folder) / ("confluence-%s.md" % re.sub(r"\W", "", p["id"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# %s\n\nSource: %s (version %s, %s)\n\n%s" % (p["title"], p["url"], p["version"], p["at"], p["text"]), encoding="utf-8")
        out.append(path)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--page", action="append", help="page id, the number in the page's URL; repeat for more")
    what.add_argument("--cql", help="a Confluence search")
    ap.add_argument("--limit", type=int, default=50, help="most pages to save from a search (default 50)")
    args = ap.parse_args()
    client = connect(common.load_env())
    ids = args.page or search(client, args.cql)
    for path in save(client, ids[:args.limit], common.program_dir(args.program) / "cache" / "docs"):
        print("saved " + common.rel(path))
    print("confluence: %d of %d pages saved" % (min(len(ids), args.limit), len(ids)))
    if not ids:
        raise common.CheckError("no page matched. Check the search, and that the key's owner can see the space")


if __name__ == "__main__":
    common.run_main(main)
