#!/usr/bin/env python3
"""Map the code of a program: components, owners, what depends on what, and where the diagram or the tracker disagrees.

  python3 scripts/system_map.py --program my-program --repo ../shop --repo ../ledger --diagram ../shop/docs/arch.mmd
  python3 scripts/system_map.py --program my-program                                 again, with the same sources
  python3 scripts/system_map.py --program my-program --alias "Books=services/ledger" --alias "Postgres=external"
  python3 scripts/system_map.py --program my-program --check programs/my-program/memos/2026-06-19-system-map.md

It reads local git clones and changes nothing in them. A component is a folder with its own package file, or else a
top-level folder that holds code. Dependencies come from package files and imports, each with the file and line it was
seen on. Calls over a network leave no such trace. The full map goes to programs/<slug>/cache/system-map.json.
"""
import argparse
import datetime as dt
import json
import os
import posixpath
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import common  # noqa: E402
import deps_graph  # noqa: E402
import diagrams  # noqa: E402

PARSED = {".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
          ".vue": "Vue", ".svelte": "Svelte", ".go": "Go", ".java": "Java", ".kt": "Kotlin", ".cs": "C#", ".c": "C", ".h": "C/C++ header",
          ".cc": "C++", ".cpp": "C++", ".cxx": "C++", ".hpp": "C/C++ header"}
UNPARSED = {".rb": "Ruby", ".php": "PHP", ".rs": "Rust (Cargo path dependencies only)", ".swift": "Swift", ".scala": "Scala", ".ex": "Elixir",
            ".erl": "Erlang", ".dart": "Dart", ".m": "Objective-C", ".mm": "Objective-C", ".sql": "SQL", ".sh": "Shell", ".proto": "Protobuf", ".tf": "Terraform"}
JS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte")
C_LIKE = (".c", ".h", ".cc", ".cpp", ".cxx", ".hpp")
MANIFESTS = {"package.json", "pyproject.toml", "setup.py", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "Cargo.toml"}
CONTAINERS = {"src", "packages", "services", "apps", "libs", "lib", "modules", "cmd", "internal", "pkg", "crates", "projects", "plugins"}
SKIP_DIRS = {"node_modules", "vendor", "third_party", "dist", "venv", ".venv", "site-packages"}
TEST = re.compile(r"(?:^|/)(?:tests?|__tests__|specs?|e2e|testdata|fixtures|__mocks__)/|(?:^|/)(?:test_[^/]*|conftest)\.py$|_test\.(?:py|go)$"
                  r"|\.(?:test|spec)\.\w+$|(?:Test|Tests|IT)\.(?:java|kt|cs)$")
MAX_FILE = 1_000_000
STALE_DAYS, MANY_FILES = 14, 200
MIN_COMMITS, ONE_PERSON = 10, 0.8
MUST_NAME = 15
ITEMS = ("hidden dependency", "circular dependency", "one-person component", "unowned component")


def stdlib():
    names = getattr(sys, "stdlib_module_names", None)       # Python 3.10 and later
    if names is None:
        names = {p.stem for p in Path(os.__file__).parent.iterdir()} | set(sys.builtin_module_names)
    return set(names)


class Repo:
    """One local clone, read without changing it."""

    def __init__(self, path):
        self.path = Path(path).expanduser().resolve()
        self.name = self.path.name
        top = self.git("rev-parse", "--show-toplevel", check=False)
        if not top or Path(top.strip()).resolve() != self.path:
            raise common.CheckError("%s is not the top folder of a git clone" % self.path)
        self.files, self.links, self.submodules, self.large, self.vendored = [], 0, 0, 0, 0
        for entry in self.git("ls-files", "-s", "-z").split("\0"):
            if not entry:
                continue
            mode, p = entry.split(" ", 1)[0], entry.split("\t", 1)[1]
            if mode == "120000":
                self.links += 1         # may point outside the clone
            elif mode == "160000":
                self.submodules += 1
            elif SKIP_DIRS & set(p.split("/")[:-1]):
                self.vendored += 1
            else:
                self.files.append(p)
        self.tracked = set(self.files)
        self.code = [p for p in self.files if ext(p) in PARSED or ext(p) in UNPARSED]
        self.live = [p for p in self.code if not TEST.search(p)]
        self.manifests = {posixpath.dirname(p) for p in self.files
                          if (posixpath.basename(p) in MANIFESTS or p.endswith(".csproj")) and not TEST.search(p)}
        self.deeper = set()
        for _ in range(12):             # one package holds everything: look at the folders inside it
            if self.manifests - {""}:
                break
            found = {self.folder(p) for p in self.live} - {""}
            if len(found) != 1:
                break
            only = found.pop()
            if only in self.deeper or not any(p.startswith(only + "/") and "/" in p[len(only) + 1:] for p in self.live):
                break
            self.deeper.add(only)
        self.folders = {self.folder(p) for p in self.live} | self.manifests
        self._text = {}

    def git(self, *args, check=True):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_OPTIONAL_LOCKS"] = "0"         # git status would otherwise refresh the index
        r = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.quotepath=off", "-c", "log.showSignature=false"] + list(args),
                           cwd=str(self.path) if self.path.is_dir() else None, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode:
            if check:
                raise common.CheckError("git %s failed in %s: %s" % (args[0], self.name, r.stderr.decode("utf-8", "replace").strip()))
            return ""
        return r.stdout.decode("utf-8", "replace")

    def text(self, p):
        if p not in self._text:
            f = self.path / p
            ok = f.is_file() and not f.is_symlink() and self.path in f.resolve().parents
            if ok and f.stat().st_size > MAX_FILE:
                self.large, ok = self.large + 1, False
            self._text[p] = f.read_text(encoding="utf-8", errors="replace") if ok else ""
        return self._text[p]

    def folder(self, p):
        """The component folder a file belongs to; "" is the top of the repository."""
        parts = p.split("/")[:-1]
        for n in range(len(parts), 0, -1):
            if "/".join(parts[:n]) in self.manifests:
                return "/".join(parts[:n])
        n = 1
        while n < len(parts) and (parts[n - 1] in CONTAINERS or "/".join(parts[:n]) in self.deeper):
            n += 1
        return "/".join(parts[:n])


def ext(p):
    return posixpath.splitext(p)[1].lower()


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


# ---------- what depends on what ----------

class Names:
    """Which component provides a name. A name that two components provide is never guessed."""

    def __init__(self):
        self.by, self.ambiguous, self.by_name_only = defaultdict(set), set(), set()

    def add(self, kind, name, comp):
        if name:
            self.by[(kind, name)].add(comp)

    def find(self, kind, name, me):
        found = self.by.get((kind, name))
        if not found or me in found:
            return me if found else None
        if len(found) > 1:
            self.ambiguous.add((kind, name))
            return None
        return next(iter(found))

    def longest(self, kind, dotted, me, sep=".", least=1):
        parts = dotted.split(sep)
        for n in range(len(parts), least - 1, -1):
            if (kind, sep.join(parts[:n])) in self.by:
                return self.find(kind, sep.join(parts[:n]), me)
        return None


def py_name(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def own_pom(text):
    """A pom.xml with the parts that name other artifacts blanked out, so that offsets still hold."""
    return re.sub(r"<(parent|dependencies|dependencyManagement|build|profiles)>.*?</\1>", lambda m: " " * len(m.group(0)), text, flags=re.S)


def register(repos, names):
    for r in repos:
        for p in r.files:
            if TEST.search(p):
                continue
            base, d, e = posixpath.basename(p), posixpath.dirname(p), ext(p)
            me = (r.name, r.folder(p))
            if base == "package.json":
                try:
                    names.add("js", str(json.loads(r.text(p)).get("name") or ""), me)
                except (ValueError, AttributeError):
                    pass
            elif base == "pyproject.toml":
                m = re.search(r"^\[(?:project|tool\.poetry)\]\s*$(?:(?!^\[).)*?^name\s*=\s*[\"']([^\"']+)", r.text(p), re.M | re.S)
                names.add("pypi", py_name(m.group(1)) if m else "", me)
            elif base == "go.mod":
                m = re.search(r"^module\s+(\S+)", r.text(p), re.M)
                names.add("gomod", m.group(1) if m else "", (r.name, d))
            elif base == "pom.xml":
                m = re.search(r"<artifactId>\s*([^<\s]+)", own_pom(r.text(p)))
                names.add("maven", m.group(1) if m else "", me)
            elif e in (".java", ".kt"):
                m = re.search(r"^\s*package\s+([\w.]+)", r.text(p), re.M)
                names.add("jvm", m.group(1) if m else "", me)
            elif e == ".cs":
                for m in re.finditer(r"^\s*namespace\s+([\w.]+)", r.text(p), re.M):
                    names.add("cs", m.group(1), me)
            elif e == ".py":
                parts = p[:-3].split("/")
                depth = len(me[1].split("/")) if me[1] else 0
                names.add("py", ".".join(parts[:depth]), me)
                if parts[0] == "src":               # src may be the package itself or only the folder around it
                    names.add("py", ".".join(parts[1:depth]), me)
                if me[1] in r.manifests:
                    inner = parts[len(me[1].split("/")):] if me[1] else parts
                    inner = inner[1:] if inner[0] == "src" and len(inner) > 1 else inner
                    if inner[0] not in STDLIB and inner[0] not in ("setup", "__init__"):
                        names.add("py", inner[0], me)


def references(r, p, names):
    """Yield (character offset, component) for each name in the file that another component may provide."""
    text, base, e, d = r.text(p), posixpath.basename(p), ext(p), posixpath.dirname(p)
    me = (r.name, r.folder(p))

    def folder_at(path):
        """The component at a path inside this clone, if something is there."""
        path = posixpath.normpath(path)
        if path.startswith("..") or path == ".":
            return None
        return (r.name, r.folder(path + "/x")) if path in r.dirs else (r.name, r.folder(path)) if path in r.stems else None
    if base == "package.json":
        for block in re.finditer(r'"(?:dependencies|peerDependencies|optionalDependencies)"\s*:\s*\{([^}]*)\}', text):
            for m in re.finditer(r'"([^"]+)"\s*:', block.group(1)):
                yield block.start(1) + m.start(), names.find("js", m.group(1), me)
    elif base == "pyproject.toml" or re.match(r"requirements[\w.-]*\.txt$", base):
        for m in re.finditer(r"""^\s*["']?([A-Za-z][\w.-]*)|["']([A-Za-z][\w.-]*)\s*(?:[\[<>=!~;@ ][^"'\n]*)?["']""", text, re.M):
            hit = m.group(1) or m.group(2)
            if hit not in ("name", "version", "description", "dependencies"):
                yield m.start(1 if m.group(1) else 2), names.find("pypi", py_name(hit), me)
    elif base == "pom.xml":
        for m in re.finditer(r"<dependency>.*?<artifactId>\s*([^<\s]+)", text, re.S):
            yield m.start(1), names.find("maven", m.group(1), me)
    elif base in ("build.gradle", "build.gradle.kts"):
        for m in re.finditer(r"""project\(\s*(?:path\s*[:=]\s*)?["']:([\w:./-]+)["']""", text):
            yield m.start(), folder_at(m.group(1).replace(":", "/"))
    elif base == "Cargo.toml":
        for m in re.finditer(r'\bpath\s*=\s*"([^"]+)"', text):
            target = posixpath.normpath(posixpath.join(d, m.group(1)))
            yield m.start(), folder_at(target) if target in r.manifests else None
    elif e == ".csproj":
        for m in re.finditer(r'<ProjectReference\s+Include="([^"]+)"', text):
            yield m.start(), folder_at(posixpath.dirname(posixpath.join(d, m.group(1).replace("\\", "/"))))
    elif e == ".py":
        for m in re.finditer(r"^[ \t]*(?:from[ \t]+([A-Za-z_][\w.]*)[ \t]+import[ \t]+\(?[ \t]*(\w+)?|import[ \t]+([A-Za-z_][^\n#;]*))", text, re.M):
            for name in [m.group(1) + ("." + m.group(2) if m.group(2) else "")] if m.group(1) else [x.split(" as ")[0].strip() for x in m.group(3).split(",")]:
                if name.split(".")[0] not in STDLIB:
                    hit, first = names.longest("py", name, me), name.split(".")[0]
                    if hit is None and ("py", first) not in names.by and any(r.folder(f) != me[1] for f in r.by_base.get(first + ".py", ())):
                        names.by_name_only.add(first)
                    yield m.start() + len(m.group(0)) - len(m.group(0).lstrip()), hit
    elif e in JS:
        for m in re.finditer(r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)["']([^"'\n]+)["']""", text):
            spec = m.group(1)
            if spec.startswith("."):
                target = posixpath.join(d, spec)
                yield m.start(1), folder_at(target) or folder_at(posixpath.splitext(target)[0])
            else:
                parts = spec.split("/")
                yield m.start(1), names.find("js", "/".join(parts[:2 if spec.startswith("@") else 1]), me)
    elif e == ".go":
        for block in re.finditer(r'^import\s*(?:\(([^)]*)\)|([\w.]*\s*"[^"\n]+"))', text, re.M):
            g = 1 if block.group(1) is not None else 2
            for m in re.finditer(r'^\s*(?:[\w.]+\s+)?"([^"\n]+)"', block.group(g), re.M):
                spec = m.group(1).split("/")
                for n in range(len(spec), 0, -1):
                    owners = names.by.get(("gomod", "/".join(spec[:n])))
                    if owners and len(owners) == 1:
                        repo, root = next(iter(owners))
                        yield block.start(g) + m.start(1), (repo, r.all[repo].folder(posixpath.join(root, *spec[n:], "x")))
                        break
    elif e in (".java", ".kt"):
        for m in re.finditer(r"^\s*import\s+(?:static\s+)?([\w.]+)", text, re.M):
            yield m.start(1), names.longest("jvm", m.group(1), me, least=2)
    elif e == ".cs":
        for m in re.finditer(r"^\s*(?:global\s+)?using\s+(?:static\s+)?([\w.]+)\s*;", text, re.M):
            yield m.start(1), names.find("cs", m.group(1), me)
    elif e in C_LIKE:
        for m in re.finditer(r'^\s*#\s*include\s+"([^"\n]+)"', text, re.M):
            near = posixpath.normpath(posixpath.join(d, m.group(1)))
            if near in r.tracked:
                yield m.start(1), (r.name, r.folder(near))
            else:
                hits = {r.folder(f) for f in r.by_base.get(posixpath.basename(m.group(1)), ()) if ("/" + f).endswith("/" + posixpath.normpath(m.group(1)))}
                if len(hits) > 1 and me[1] not in hits:
                    names.ambiguous.add(("c", m.group(1)))
                yield m.start(1), (r.name, hits.pop()) if len(hits) == 1 else None


STDLIB = stdlib()


def find_edges(repos):
    """([{from, to, evidence, seen}], what was left unresolved): "ambiguous" counts names that two components provide,
    and "by_name_only" lists Python modules that match a file elsewhere in the clone, but not by its folder."""
    names, many, found = Names(), len(repos) > 1, defaultdict(list)
    for r in repos:
        r.all = {x.name: x for x in repos}
        r.dirs = {"/".join(p.split("/")[:n]) for p in r.files for n in range(1, p.count("/") + 1)}
        r.stems = r.tracked | {posixpath.splitext(p)[0] for p in r.files}
        r.by_base = defaultdict(list)
        for p in r.files:
            r.by_base[posixpath.basename(p)].append(p)
    register(repos, names)
    for r in repos:
        for p in r.files:
            base = posixpath.basename(p)
            if TEST.search(p) or not (ext(p) in PARSED or base in MANIFESTS or ext(p) == ".csproj" or base.startswith("requirements")):
                continue
            me = (r.name, r.folder(p))
            for pos, other in references(r, p, names):
                if other and other != me:
                    where = "%s%s:%d" % (r.name + ":" if many else "", p, line_of(r.text(p), pos))
                    if where not in found[(me, other)]:
                        found[(me, other)].append(where)
    edges = [{"from": comp_id(a, repos), "to": comp_id(b, repos), "evidence": seen[:3], "seen": len(seen)} for (a, b), seen in found.items()]
    return sorted(edges, key=lambda e: (e["from"], e["to"])), {"ambiguous": len(names.ambiguous), "by_name_only": sorted(names.by_name_only)}


def comp_id(key, repos):
    repo, folder = key
    return (repo + ":" + folder if len(repos) > 1 else folder) if folder else repo


# ---------- who owns and changes it ----------

def codeowners(r):
    """[(pattern, owners)] in file order, or None when the clone has no CODEOWNERS file."""
    f = next((p for p in (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS", ".gitlab/CODEOWNERS") if p in r.tracked), None)
    if f is None:
        return None
    rules = []
    for line in r.text(f).splitlines():
        words = re.sub(r"(?:^|\s)#.*$", "", line).split()
        if not words or words[0].startswith(("[", "^[")):
            continue
        pat = words[0]
        body = re.escape(pat.strip("/")).replace(r"\*\*/", "(?:.*/)?").replace(r"/\*\*", "/.*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
        start = "^" if "/" in pat.rstrip("/") else "^(?:.*/)?"
        tail = "/.*$" if pat.endswith("/") else "$" if pat.endswith("/*") else "(?:/.*)?$"
        rules.append((re.compile(start + body + tail), " ".join(words[1:])))
    return rules


def owner_of(rules, p):
    return next((who for pat, who in reversed(rules) if pat.match(p)), "")


def history(r, now, key_pattern):
    """[(when, author, issue keys, folders)] for the last 12 months, and how many mass commits were left out."""
    since = common.fmt_utc(now - dt.timedelta(days=365))
    raw = r.git("log", "--no-merges", "--no-renames", "--name-only", "--since=" + since, "--until=" + common.fmt_utc(now),
                "--format=%x01%aN%x1f%cI%x1f%B%x02", check=False)
    out, mass = [], 0
    for entry in raw.split("\x01")[1:]:
        head, files = entry.split("\x02", 1)
        author, when, body = head.split("\x1f", 2)
        files = [f for f in files.split("\n") if f]
        if len(files) > MANY_FILES:
            mass += 1
        elif not author.endswith("[bot]"):
            out.append((common.parse_utc(when), author, set(re.findall(r"\b(?:%s)\b" % key_pattern, body)), {r.folder(f) for f in files}))
    return out, mass


def describe(repos, edges, issues, now, key_pattern):
    """(components, notes on what the history could not show)"""
    team = {i["key"]: i["team"] for i in issues}
    open_keys = {i["key"] for i in issues if i["category"] != "done"}
    used = {e[k] for e in edges for k in ("from", "to")}
    out, notes, commits, keyed = [], [], 0, 0
    for r in repos:
        rules = codeowners(r)
        if rules is None:
            notes.append("owners in %s: it has no CODEOWNERS file" % r.name)
        log, mass = history(r, now, key_pattern)
        commits, keyed = commits + len(log), keyed + sum(bool(k) for _, _, k, _ in log)
        if mass:
            notes.append("%d commits in %s that touch more than %d files each: left out of the history" % (mass, r.name, MANY_FILES))
        langs, owners = defaultdict(Counter), defaultdict(Counter)
        for p in r.live:
            langs[r.folder(p)][(PARSED.get(ext(p)) or UNPARSED[ext(p)]).split(" (")[0]] += 1
            owners[r.folder(p)][owner_of(rules or [], p)] += 1
        for folder in sorted(r.folders):
            cid = comp_id((r.name, folder), repos)
            if not langs[folder] and cid not in used:
                continue
            mine = [c for c in log if folder in c[3]]
            authors = Counter(a for _, a, _, _ in mine)
            top, n = min(authors.items(), key=lambda x: (-x[1], x[0])) if authors else ("", 0)
            keys = set().union(*[c[2] for c in mine]) if mine else set()
            teams = Counter(team[k] for k in keys if team.get(k))
            out.append({"id": cid, "repo": r.name, "code_files": sum(langs[folder].values()), "language": langs[folder].most_common(1)[0][0] if langs[folder] else "",
                        "owner": min(owners[folder].items(), key=lambda x: (-x[1], x[0]))[0] if owners[folder] else "", "has_owner_file": rules is not None,
                        "tracker_team": min(teams.items(), key=lambda x: (-x[1], x[0]))[0] if teams else "", "tracker_issues": len(keys & set(team)),
                        "open_issues": sorted(keys & open_keys), "commits_12m": len(mine),
                        "commits_90d": sum(c[0] >= now - dt.timedelta(days=90) for c in mine), "authors_12m": len(authors), "main_author": top,
                        "main_author_share": round(n / len(mine), 2) if mine else None})
    if issues:
        notes.append("teams behind %d of %d commits: their messages name no issue key" % (commits - keyed, commits))
    return sorted(out, key=lambda c: c["id"]), notes


# ---------- the tracker and the diagram ----------

def compare_tracker(edges, components, issues, register_rows):
    """Say for each edge whether the tracker links the two teams. Links count in either direction."""
    team = {i["key"]: i["team"] for i in issues}
    links = defaultdict(set)
    for a, b in deps_graph.edges_from_links(issues):
        if team.get(a) and team.get(b):
            links[frozenset((team[a], team[b]))].add("%s blocks %s" % (a, b))
    for d in common.active(register_rows):
        links[frozenset((d.get("from_team"), d.get("to_team")))].add(d["id"])
    comp = {c["id"]: c for c in components}
    for e in edges:
        a, b = comp[e["from"]], comp[e["to"]]
        e["owners"], e["teams"] = [a["owner"], b["owner"]], [a["tracker_team"], b["tracker_team"]]
        known = links.get(frozenset(e["teams"]), set())
        e["tracker"] = ("not compared" if not issues else "unknown" if not all(e["teams"]) else "same team" if e["teams"][0] == e["teams"][1]
                        else "linked" if known else "no link")
        if e["tracker"] == "linked":
            e["tracker_links"] = sorted(known)[:3]


def norm(label):
    words = [w for w in re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", label).lower())
             if w not in ("service", "services", "svc", "api", "app", "server", "component", "module", "the")]
    return "".join(words) or re.sub(r"[^a-z0-9]", "", label.lower())


CLASS = re.compile(r"^[ \t]*(?:(?:export|default|public|internal|abstract|final|sealed|static|partial|data|open)\s+)*(?:class|interface|struct|type)\s+([A-Za-z_]\w+)", re.M)


def code_names(repos):
    """{file name or class name: components that hold it}, for diagrams drawn at a finer level than components."""
    files, classes = defaultdict(set), defaultdict(set)
    for r in repos:
        for p in r.live:
            cid = comp_id((r.name, r.folder(p)), repos)
            files[posixpath.basename(p)].add(cid)
            if ext(p) in PARSED:
                for name in CLASS.findall(r.text(p)):
                    if re.search(r"[a-z][A-Z]|^[A-Z][a-z]", name) and len(name) > 4:
                        classes[name].add(cid)
    return files, classes


def match_boxes(boxes, components, aliases, names):
    """{label: (component id, "external" or None, how it was matched)}"""
    files, classes = names
    ids = {c["id"] for c in components}
    by = defaultdict(set)
    for c in components:
        by[norm(re.split(r"[/:]", c["id"])[-1])].add(c["id"])
        by[norm(c["id"])].add(c["id"])
    out = {}
    for label in boxes:
        if label in aliases:
            out[label] = (aliases[label], "alias")
            continue
        hits = next((by[norm(t)] for t in (label, label.split("\n")[0]) if by.get(norm(t))), set())
        first = label.split("\n")[0]
        out[label] = (label, "name") if label in ids else (next(iter(hits)), "name") if len(hits) == 1 else (None, "")
        if out[label][0] or hits:
            continue
        named = [("file " + w, files[w]) for w in re.findall(r"[\w.-]+\.\w+", first) if w in files]
        named += [("class " + w, classes[w]) for w in dict.fromkeys(re.findall(r"\b\w*[a-z][A-Z]\w*", first) + [re.sub(r"\W", "", first)]) if w in classes]
        where = set().union(*[c for _, c in named]) if named else set()
        if len(where) == 1:
            out[label] = (where.pop(), named[0][0])
    return out


def compare_diagrams(drawn, edges, components, aliases, names):
    how = match_boxes({b for d in drawn for b in d["boxes"]}, components, aliases, names)
    boxes = {b: c for b, (c, _) in how.items()}
    code = {(e["from"], e["to"]): e for e in edges}
    out = {"in_both": [], "reversed": [], "only_in_diagram": [], "only_in_code": []}
    explained, seen = set(), set()
    for d in drawn:
        for e in d["edges"]:
            a, b = boxes[e["from"]], boxes[e["to"]]
            if not a or not b or "external" in (a, b) or a == b or (a, b) in seen:
                continue
            seen.add((a, b))
            row = {"from": a, "to": b, "drawn_in": d["file"]}
            if (a, b) in code or (not e["directed"] and (b, a) in code):
                out["in_both"].append(row)
                explained |= {(a, b)} if e["directed"] else {(a, b), (b, a)}
            elif (b, a) in code:
                out["reversed"].append(dict(row, evidence=code[(b, a)]["evidence"]))
                explained.add((b, a))
            else:
                out["only_in_diagram"].append(row)
    rest = [e for k, e in code.items() if k not in explained]
    rest.sort(key=lambda e: (e["tracker"] not in ("no link", "linked"), len(set(e["owners"])) == 1, -e["seen"], e["from"], e["to"]))
    out["only_in_code"] = [{k: e[k] for k in ("from", "to", "evidence", "seen", "owners", "tracker")} for e in rest]
    out["boxes_not_matched"] = sorted(b for b, c in boxes.items() if c is None)
    out["components_not_drawn"] = sorted({c["id"] for c in components} - set(boxes.values()))
    out["matched"] = {b: {"component": c, "by": by} for b, (c, by) in sorted(how.items()) if c}
    if len(set(boxes.values()) - {None, "external"}) < 2:       # nothing to compare, so claim nothing
        out["only_in_code"], out["components_not_drawn"] = [], []
    return out


def propose(edges, components):
    out = []
    for e in edges:
        if e["tracker"] == "no link":
            out.append({"item": ITEMS[0], "component": e["from"], "title": "%s (%s) depends on %s (%s), and the tracker has no link between the two teams"
                        % (e["from"], e["teams"][0], e["to"], e["teams"][1]), "evidence": e["evidence"], "size": e["seen"]})
    succ = defaultdict(set)
    for e in edges:
        succ[e["from"]].add(e["to"])
    cycles, _ = deps_graph.find_cycles(sorted(c["id"] for c in components), succ)
    where = {(e["from"], e["to"]): e["evidence"][0] for e in edges}
    for ring in cycles:
        out.append({"item": ITEMS[1], "component": ring[0], "title": " → ".join(ring + ring[:1]) + ": a change to one can break the others",
                    "evidence": [where[p] for p in zip(ring, ring[1:] + ring[:1])], "size": len(ring)})
    solo = defaultdict(list)
    for c in components:
        if c["commits_12m"] >= MIN_COMMITS and c["main_author_share"] >= ONE_PERSON:
            solo[c["main_author"]].append(c)
    for who, theirs in solo.items():
        if len(theirs) > 3:         # the same person everywhere is one risk, not many
            out.append({"item": ITEMS[2], "component": theirs[0]["id"], "title": "%s made at least %d%% of the commits to each of %d components in the last 12 months: %s"
                        % (who, 100 * ONE_PERSON, len(theirs), ", ".join(c["id"] for c in theirs)), "evidence": ["git log"], "size": sum(c["commits_12m"] for c in theirs)})
    for c in components:
        if c in solo.get(c["main_author"], ()) and len(solo[c["main_author"]]) <= 3:
            out.append({"item": ITEMS[2], "component": c["id"], "title": "%s made %d%% of the %d commits to %s in the last 12 months"
                        % (c["main_author"], round(100 * c["main_author_share"]), c["commits_12m"], c["id"]), "evidence": ["git log"], "size": c["commits_12m"]})
        if c["has_owner_file"] and not c["owner"] and c["code_files"]:
            out.append({"item": ITEMS[3], "component": c["id"], "title": "No owner in CODEOWNERS for %s" % c["id"], "evidence": ["CODEOWNERS"], "size": c["code_files"]})
    return sorted(out, key=lambda p: (ITEMS.index(p["item"]), -p["size"], p["component"]))


# ---------- putting it together ----------

def gaps(repos, drawn, stats, now):
    out = ["calls over a network (HTTP, gRPC, queues) and shared databases: imports and package files do not show them"]
    langs = Counter(UNPARSED[ext(p)] for r in repos for p in r.live if ext(p) in UNPARSED)
    out += ["%s: %d file%s not parsed" % (k, n, "" if n == 1 else "s") for k, n in langs.most_common()]
    tests = sum(len(r.code) - len(r.live) for r in repos)
    out.append("test code: %d files left out, so test-only dependencies do not count" % tests)
    if stats["ambiguous"]:
        out.append("%d imported names that two or more components provide: not guessed" % stats["ambiguous"])
    if stats["by_name_only"]:
        some = stats["by_name_only"]
        out.append("%d Python modules that match a file in another folder by name only (%s): they may be hidden dependencies, so look"
                   % (len(some), ", ".join(some[:5]) + (", ..." if len(some) > 5 else "")))
    aliased = sum(len(re.findall(r"""\bfrom\s*["'][@~]/""", r.text(p))) for r in repos for p in r.live if ext(p) in JS)
    if aliased:
        out.append("%d JavaScript imports through a path alias (@/ or ~/): not followed" % aliased)
    for r in repos:
        last = r.git("log", "-1", "--format=%cI", check=False).strip()
        age = (now - common.parse_utc(last)).days if last else None
        if age is None or age > STALE_DAYS:
            out.append("recent changes in %s: %s" % (r.name, "no commits" if age is None else "its last commit is %d days old, so the clone may be behind" % age))
        if r.git("rev-parse", "--is-shallow-repository").strip() == "true":
            out.append("full history of %s: this is a shallow clone, so people and change counts are too low" % r.name)
        for n, what in ((r.submodules, "submodules"), (r.links, "symbolic links"), (r.vendored, "files in vendored folders"), (r.large, "files over 1 MB")):
            if n:
                out.append("%d %s in %s: not read" % (n, what, r.name))
    for d in drawn:
        if d["not_read"]:
            out.append("%d parts of %s that the reader did not understand%s" % (d["not_read"], d["file"], " (%s)" % d["note"] if d["note"] else ""))
        if d["read_by"] != "script":
            out.append("%s was read from an image by AI, so check its boxes and arrows by eye" % d["file"])
    if not drawn:
        out.append("an architecture diagram: none was given")
    return out


def build(slug, sources):
    program, now = common.program_dir(slug), common.program_now(slug)
    repos = [Repo(p) for p in sources["repos"]]
    if len({r.name for r in repos}) < len(repos):
        raise common.CheckError("two clones have the same folder name; rename one")
    try:
        issues = common.Snapshot(slug).all_issues
    except common.CheckError:
        issues = []
    key_pattern = common.load_json(common.ROOT / "config/sources.json").get("key_pattern") or r"[A-Z][A-Z0-9]+-\d+"
    edges, stats = find_edges(repos)
    components, notes = describe(repos, edges, issues, now, key_pattern)
    ledger = program / "dependencies.jsonl"
    compare_tracker(edges, components, issues, common.read_jsonl(ledger) if ledger.exists() else [])
    ids = {c["id"] for c in components}
    for label, target in sources["aliases"].items():
        if target != "external" and target not in ids:
            raise common.CheckError('alias "%s": no component %s. The components are: %s' % (label, target, ", ".join(sorted(ids)) or "none"))
    drawn = [dict(diagrams.read(Path(p)), file=Path(p).name) for p in sources["diagrams"]]
    check = compare_diagrams(drawn, edges, components, sources["aliases"], code_names(repos)) if drawn else None
    if check:
        total, matched = len(check["matched"]) + len(check["boxes_not_matched"]), len(check["matched"])
        hit = {m["component"] for m in check["matched"].values()} - {"external"}
        if len(hit) < 2:
            notes.append("the diagram was not compared with the code: %d of its %d boxes match. Give each main box an --alias" % (matched, total))
        elif matched < total:
            notes.append("%d of the %d boxes in the diagram: they match no single component, so their arrows were not compared" % (total - matched, total))
    if not issues:
        notes.append("the tracker: no snapshot yet, so code was not compared with it")
    return {"as_of": common.fmt_utc(now),
            "repos": [{"name": r.name, "head": r.git("rev-parse", "--short", "HEAD", check=False).strip(), "branch": r.git("branch", "--show-current").strip(),
                       "uncommitted_changes": bool(r.git("status", "--porcelain").strip()), "files": len(r.files), "code_files": len(r.code)} for r in repos],
            "components": components, "edges": edges, "diagram_check": check,
            "proposed_risks": propose(edges, components), "not_covered": gaps(repos, drawn, stats, now) + notes}


def check_memo(text, result, sources):
    repos, out = [Repo(p) for p in sources["repos"]], []
    cited = re.findall(r"(?:([\w.-]+):)?((?:[\w@.+()\[\]-]+/)*[\w@.+-]+\.[A-Za-z]\w*):(\d+)\b", text)
    for repo, path, line in cited:
        r = next((r for r in repos if path in r.tracked and (not repo or r.name == repo)), None)
        if r is None:
            out.append("cites %s, which is not in the clones" % path)
        elif not 1 <= int(line) <= len(r.text(path).splitlines()):
            out.append("cites %s:%s, but that file has %d lines" % (path, line, len(r.text(path).splitlines())))
    if not cited and result["edges"]:
        out.append("cites no source line (path:line)")
    d = result["diagram_check"]
    if d:
        lines = text.splitlines()
        for kind in ("only_in_diagram", "reversed", "only_in_code"):
            for e in d[kind][:MUST_NAME]:
                if not any(e["from"] in l and e["to"] in l for l in lines):
                    out.append("does not name %s → %s (%s) on one line" % (e["from"], e["to"], kind.replace("_", " ")))
        out += ['does not name the unmatched box "%s"' % b.split("\n")[0] for b in d["boxes_not_matched"][:MUST_NAME] if b.split("\n")[0] not in text]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--program", required=True)
    ap.add_argument("--repo", action="append", default=[], help="top folder of a local git clone; repeat for more")
    ap.add_argument("--diagram", action="append", default=[], help=".mmd, .md, .puml or .drawio; repeat for more")
    ap.add_argument("--alias", action="append", default=[], metavar="BOX=COMPONENT", help='what a box in the diagram is called in the code, or "external"')
    ap.add_argument("--forget", action="append", default=[], metavar="PATH", help="stop reading a clone or a diagram")
    ap.add_argument("--check", metavar="MEMO", help="check that a memo cites real lines and names every difference")
    args = ap.parse_args()
    program = common.program_dir(args.program)
    saved, cache = program / "system-map-sources.json", program / "cache/system-map.json"
    sources = common.load_json(saved, {"repos": [], "diagrams": [], "aliases": {}})
    if args.check:
        bad = check_memo(Path(args.check).read_text(encoding="utf-8"), common.load_json(cache), sources)
        for b in bad:
            print("%s: %s" % (Path(args.check).name, b), file=sys.stderr)
        print("system_map: %d problems in the memo" % len(bad))
        return 1 if bad else 0
    for key, new in (("repos", args.repo), ("diagrams", args.diagram)):
        paths = [str(Path(p).expanduser().resolve()) for p in new]
        gone = {str(Path(p).expanduser().resolve()) for p in args.forget}
        sources[key] = [p for p in dict.fromkeys(sources[key] + paths) if p not in gone]
    for a in args.alias:
        if "=" not in a:
            raise common.CheckError('write an alias as "Box=component" or "Box=external"')
        sources["aliases"].update([[x.strip() for x in a.rsplit("=", 1)]])
    if not sources["repos"]:
        raise common.CheckError("give at least one --repo, the top folder of a local git clone")
    result = build(args.program, sources)
    common.write_json(saved, sources)
    common.write_json(cache, result)
    short = dict(result)
    for key, limit in (("components", 60), ("edges", 80), ("proposed_risks", 30)):
        if len(short[key]) > limit:
            short[key] = short[key][:limit] + ["%d more in %s" % (len(short[key]) - limit, common.rel(cache))]
    common.print_json(short)
    return 0


if __name__ == "__main__":
    common.run_main(main)
