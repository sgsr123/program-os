"""Map a small planted repository whose components, dependencies, owners and diagram gaps are known."""
import base64
import os
import subprocess
import unittest
import urllib.parse
import zlib
from pathlib import Path

from tests.helper import RootCase, common, issue, load_out, run

import diagrams
import system_map

SHOP = {
    "services/checkout/package.json": '{"name": "@shop/checkout",\n "dependencies": {"@shop/pricing": "1.0.0", "left-pad": "1"}}',
    "services/checkout/src/index.js": "import x from './cart';\nimport { price } from '@shop/pricing';\n",
    "services/checkout/src/cart.js": "module.exports = 1;\n",
    "services/pricing/package.json": '{"name": "@shop/pricing"}',
    "services/pricing/index.js": "module.exports = 1;\n",
    "services/pricing/test/a.test.js": "require('@shop/checkout');\n",
    "services/ledger/pyproject.toml": '[project]\nname = "ledger"\n',
    "services/ledger/ledger/__init__.py": "import json\n",
    "services/reports/pyproject.toml": '[project]\nname = "reports"\n',
    "services/reports/reports/__init__.py": "",
    "services/reports/reports/run.py": "import json\n\nfrom ledger import post\n",
    "tools/lint.rb": "puts 1\n",
    ".github/CODEOWNERS": "* @shop/platform\nservices/checkout @shop/alpha\n/services/pricing/ @shop/beta\n/services/ledger/\nservices/reports/ @shop/alpha\n",
}
MERMAID = """flowchart LR
  C["Checkout Service"] -->|prices| P(Pricing)
  C --> L[Ledger]
  C --> DB[(Postgres)]
"""


class RepoCase(RootCase):
    def repo(self, files, name="shop", author="Kai", message="start", date="2026-06-01T12:00:00Z"):
        d = self.root / "clones" / name
        if not d.exists():
            d.mkdir(parents=True)
            self.git(d, "init", "-q")
        for p, text in files.items():
            f = d / p
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        self.commit(d, author, message, date)
        return d

    def git(self, d, *args, **env):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com"] + list(args), cwd=str(d), check=True,
                       env=dict(os.environ, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def commit(self, d, author, message, date):
        self.git(d, "add", "-A")
        self.git(d, "commit", "-q", "--allow-empty", "--author", "%s <x@example.com>" % author, "-m", message,
                 GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)

    def edges(self, *files_by_repo):
        repos = [system_map.Repo(self.repo(f, "r%d" % n)) for n, f in enumerate(files_by_repo)]
        return {(e["from"], e["to"]) for e in system_map.find_edges(repos)[0]}

    def shop(self, links=(), diagram=MERMAID):
        d = self.repo(SHOP)
        for n in range(12):
            self.repo({"services/ledger/ledger/n.py": "n = %d\n" % n}, author="Mei", message="ledger %d" % n, date="2026-06-02T12:00:00Z")
        self.repo({"services/checkout/src/cart.js": "module.exports = 2;\n"}, message="ALPHA-1 cart")
        self.repo({"services/pricing/index.js": "module.exports = 2;\n"}, message="BETA-1 price", author="Noor")
        self.write_program("p", [issue("ALPHA-1", links=links), issue("BETA-1", team="beta")])
        f = self.root / "arch.mmd"
        f.write_text(diagram, encoding="utf-8")
        return load_out(self.run_ok("scripts/system_map.py", "--program", "p", "--repo", d, "--diagram", f))


class TestShop(RepoCase):
    def test_components_dependencies_and_where_each_was_seen(self):
        out = self.shop()
        self.assertEqual([c["id"] for c in out["components"]],
                         ["services/checkout", "services/ledger", "services/pricing", "services/reports", "tools"])
        edges = {(e["from"], e["to"]): e["evidence"] for e in out["edges"]}
        self.assertEqual(set(edges), {("services/checkout", "services/pricing"), ("services/reports", "services/ledger")})
        self.assertIn("services/checkout/src/index.js:2", edges[("services/checkout", "services/pricing")])
        self.assertEqual(edges[("services/reports", "services/ledger")], ["services/reports/reports/run.py:3"])

    def test_owners_and_people(self):
        c = {x["id"]: x for x in self.shop()["components"]}
        self.assertEqual(c["services/checkout"]["owner"], "@shop/alpha")
        self.assertEqual(c["services/pricing"]["owner"], "@shop/beta")
        self.assertEqual(c["services/ledger"]["owner"], "")          # a rule with no owner removes the default
        self.assertEqual(c["tools"]["owner"], "@shop/platform")
        self.assertEqual((c["services/ledger"]["main_author"], c["services/ledger"]["commits_12m"]), ("Mei", 13))

    def test_the_diagram_is_compared_with_the_code(self):
        d = self.shop()["diagram_check"]
        pairs = {k: [(e["from"], e["to"]) for e in d[k]] for k in ("in_both", "only_in_diagram", "only_in_code")}
        self.assertEqual(pairs["in_both"], [("services/checkout", "services/pricing")])
        self.assertEqual(pairs["only_in_diagram"], [("services/checkout", "services/ledger")])
        self.assertEqual(pairs["only_in_code"], [("services/reports", "services/ledger")])
        self.assertEqual(d["boxes_not_matched"], ["Postgres"])
        self.assertEqual(d["components_not_drawn"], ["services/reports", "tools"])

    def test_a_dependency_between_teams_missing_from_the_tracker_is_proposed(self):
        out = self.shop()
        e = next(e for e in out["edges"] if e["from"] == "services/checkout")
        self.assertEqual((e["teams"], e["tracker"]), (["alpha", "beta"], "no link"))
        self.assertEqual([p["item"] for p in out["proposed_risks"]], ["hidden dependency", "one-person component", "unowned component"])
        self.assertEqual(out["proposed_risks"][1]["component"], "services/ledger")

    def test_a_link_in_the_tracker_settles_it(self):
        out = self.shop(links=[("inward", "BETA-1")])
        self.assertEqual(next(e for e in out["edges"] if e["from"] == "services/checkout")["tracker"], "linked")
        self.assertNotIn("hidden dependency", [p["item"] for p in out["proposed_risks"]])

    def test_unknown_teams_are_said_to_be_unknown(self):
        e = next(e for e in self.shop()["edges"] if e["from"] == "services/reports")
        self.assertEqual(e["tracker"], "unknown")

    def test_what_was_not_read_is_listed(self):
        text = " ".join(self.shop()["not_covered"])
        for words in ("Ruby: 1 file", "calls over a network", "test"):
            self.assertIn(words, text)

    def test_the_second_run_needs_only_the_program(self):
        first = self.shop()
        again = load_out(self.run_ok("scripts/system_map.py", "--program", "p"))
        self.assertEqual(first["edges"], again["edges"])
        self.assertEqual(first["diagram_check"], again["diagram_check"])

    def test_an_alias_joins_a_box_to_a_component_or_marks_it_external(self):
        self.shop(diagram=MERMAID.replace("[Ledger]", "[Books]"))
        out = load_out(self.run_ok("scripts/system_map.py", "--program", "p", "--alias", "Books=services/ledger", "--alias", "Postgres=external"))
        self.assertEqual(out["diagram_check"]["boxes_not_matched"], [])
        self.assertEqual(len(out["diagram_check"]["only_in_diagram"]), 1)
        r = run("scripts/system_map.py", "--program", "p", "--alias", "Books=nowhere", root=self.root)
        self.assertEqual(r.returncode, 1)

    def test_boxes_that_name_a_class_or_a_file_are_matched(self):
        self.repo({"services/reports/reports/build.py": "class ReportBuilder:\n    pass\n", "services/ledger/ledger/books.py": "class Shared:\n    pass\n",
                   "services/reports/reports/s.py": "class Shared:\n    pass\nclass Config:\n    pass\n"})
        d = self.shop(diagram='graph LR\n A["ReportBuilder\\nnightly"] --> B["books.py"]\n A --> S[Shared]\n A --> C[Config Loader]\n')["diagram_check"]
        self.assertEqual([(e["from"], e["to"]) for e in d["in_both"]], [("services/reports", "services/ledger")])
        self.assertEqual(d["matched"]["books.py"], {"component": "services/ledger", "by": "file books.py"})
        self.assertEqual(d["boxes_not_matched"], ["Config Loader", "Shared"])      # one ordinary word is no match; two components define Shared

    def test_no_comparison_is_claimed_when_the_boxes_do_not_match(self):
        out = self.shop(diagram="graph LR\n X[Browser] --> Y[Cloud]\n")
        self.assertEqual((out["diagram_check"]["only_in_code"], out["diagram_check"]["components_not_drawn"]), ([], []))
        self.assertIn("the diagram was not compared with the code: 0 of its 2 boxes match", " ".join(out["not_covered"]))

    def test_the_repository_is_not_changed(self):
        self.shop()
        r = subprocess.run(["git", "status", "--porcelain"], cwd=str(self.root / "clones/shop"), stdout=subprocess.PIPE)
        self.assertEqual(r.stdout, b"")

    def test_a_memo_must_cite_real_lines_and_name_every_difference(self):
        self.shop()
        memo = self.root / "programs/p/memos/m.md"
        memo.parent.mkdir()
        good = ("Checkout uses pricing (`services/checkout/src/index.js:2`).\n`services/checkout` → `services/ledger` is only drawn.\n"
                "`services/reports` → `services/ledger` is only in the code.\nPostgres matched nothing.\n")
        memo.write_text(good, encoding="utf-8")
        self.run_ok("scripts/system_map.py", "--program", "p", "--check", memo)
        for bad, why in ((good.replace("js:2", "js:99"), "js:99"), (good.replace("services/reports", "x"), "services/reports"),
                         (good.replace("index.js:2", "nope.js:2"), "nope.js"), (good.replace("(`services/checkout/src/index.js:2`)", ""), "cites no")):
            memo.write_text(bad, encoding="utf-8")
            r = run("scripts/system_map.py", "--program", "p", "--check", memo, root=self.root)
            self.assertEqual(r.returncode, 1, why)
            self.assertIn(why, r.stderr)


class TestLanguages(RepoCase):
    def test_go_modules_and_folders(self):
        self.assertEqual(self.edges({
            "go.mod": "module example.com/shop\n", "cmd/api/main.go": 'package main\nimport (\n\t"fmt"\n\tb "example.com/shop/internal/billing"\n)\n',
            "internal/billing/b.go": "package billing\n", "internal/mail/m.go": 'package mail\n// "example.com/shop/cmd/api"\n'}),
            {("cmd/api", "internal/billing")})

    def test_python_imports_that_start_with_src(self):
        self.assertEqual(self.edges({"src/__init__.py": "", "src/main.py": "", "src/feed/__init__.py": "", "src/feed/f.py": "from src.store import db\n",
                                     "src/store/__init__.py": "", "src/store/db.py": "", "src/web/w.py": "import store.db\nfrom src import feed\n"}),
                         {("src/feed", "src/store"), ("src/web", "src/store"), ("src/web", "src/feed")})

    def test_a_module_found_only_by_file_name_is_counted_not_guessed(self):
        repo = system_map.Repo(self.repo({"hooks/h.py": "import common\nimport requests\n", "scripts/lib/common.py": "", "scripts/a.py": ""}))
        edges, stats = system_map.find_edges([repo])
        self.assertEqual((edges, stats["by_name_only"]), ([], ["common"]))

    def test_one_person_everywhere_is_one_risk(self):
        d = self.repo({"%s/x.py" % c: "" for c in "abcde"})
        for n in range(10):
            self.repo({"%s/x.py" % c: "n = %d" % n for c in "abcde"}, message=str(n))
        self.write_program("p", [issue("ALPHA-1")])
        out = load_out(self.run_ok("scripts/system_map.py", "--program", "p", "--repo", d))["proposed_risks"]
        self.assertEqual(len(out), 1)
        self.assertIn("5 components", out[0]["title"])

    def test_java_by_package_and_by_pom(self):
        pom = "<project><parent><artifactId>root</artifactId></parent><artifactId>%s</artifactId>%s</project>"
        dep = "<dependencies><dependency><groupId>g</groupId><artifactId>%s</artifactId></dependency></dependencies>"
        self.assertEqual(self.edges({
            "web/pom.xml": pom % ("web", dep % "core"), "web/src/main/java/com/x/web/A.java": "package com.x.web;\nimport com.x.store.S;\nimport java.util.List;\n",
            "core/pom.xml": pom % ("core", ""), "core/src/main/java/com/x/core/C.java": "package com.x.core;\n",
            "store/pom.xml": pom % ("store", ""), "store/src/main/java/com/x/store/S.java": "package com.x.store;\n"}),
            {("web", "core"), ("web", "store")})

    def test_csharp_c_and_rust(self):
        self.assertEqual(self.edges({
            "App/App.csproj": '<Project><ItemGroup><ProjectReference Include="..\\Lib\\Lib.csproj" /></ItemGroup></Project>', "App/P.cs": "using System;\n",
            "Lib/Lib.csproj": "<Project/>", "Lib/L.cs": "namespace Lib;\n",
            "engine/e.cpp": '#include <vector>\n#include "audio/mix.h"\n', "audio/mix.h": "\n",
            "crates/a/Cargo.toml": '[package]\nname = "a"\n[dependencies]\nb = { path = "../b" }\n', "crates/b/Cargo.toml": '[package]\nname = "b"\n'}),
            {("App", "Lib"), ("engine", "audio"), ("crates/a", "crates/b")})

    def test_across_repositories(self):
        self.assertEqual(self.edges({"package.json": '{"name": "web", "dependencies": {"core-lib": "1"}}', "a.js": "require('core-lib/x')\n"},
                                    {"package.json": '{"name": "core-lib"}', "x.js": "1\n"}), {("r0", "r1")})

    def test_a_name_that_two_components_share_is_not_guessed(self):
        py = {"a/pyproject.toml": '[project]\nname="a"\n', "a/utils/x.py": "", "b/pyproject.toml": '[project]\nname="b"\n', "b/utils/x.py": "",
              "c/pyproject.toml": '[project]\nname="c"\n', "c/c1.py": "import utils\nimport logging\n", "d/pyproject.toml": '[project]\nname="d"\n', "d/logging/x.py": ""}
        repo = system_map.Repo(self.repo(py))
        edges, stats = system_map.find_edges([repo])
        self.assertEqual((edges, stats["ambiguous"]), ([], 1))

    def test_links_out_of_the_repository_are_not_followed(self):
        secret = self.root / "secret.js"
        secret.write_text("require('b')", encoding="utf-8")
        d = self.repo({"a/package.json": '{"name": "a"}', "b/package.json": '{"name": "b"}'})
        (d / "a/link.js").symlink_to(secret)
        self.commit(d, "Kai", "link", "2026-06-01T12:00:00Z")
        self.assertEqual(system_map.find_edges([system_map.Repo(d)])[0], [])

    def test_a_folder_that_is_not_a_clone_is_an_error(self):
        self.write_program("p", [issue("ALPHA-1")])
        r = run("scripts/system_map.py", "--program", "p", "--repo", self.root / "config", root=self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("git clone", r.stderr)


class TestDiagrams(unittest.TestCase):
    def pairs(self, d):
        return [(e["from"], e["to"], e["directed"]) for e in d["edges"]]

    def test_mermaid_forms(self):
        d = diagrams.mermaid("graph TD\n%% note\nsubgraph s [Core]\n a[A one] & b --> c{{C}} -.->|x| d\nend\n a-->b; d -- text --> a\n"
                             " b --- c\n c <--> d\n s ==> d\n style a fill:#fff\n what is this ?\n")
        self.assertEqual(self.pairs(d), [("A one", "C", True), ("b", "C", True), ("C", "d", True), ("A one", "b", True), ("d", "A one", True),
                                         ("b", "C", False), ("C", "d", False), ("Core", "d", True)])
        self.assertEqual(d["not_read"], 1)

    def test_a_kind_of_mermaid_that_is_not_supported_says_so(self):
        self.assertIn("sequenceDiagram", diagrams.mermaid("sequenceDiagram\n A->>B: hi\n")["note"])

    def test_plantuml_and_c4(self):
        d = diagrams.plantuml('@startuml\n!include x\ncomponent "Check out" as co\n[Pricing] as p\ndatabase DB\nco -down-> p : asks\np <-- [Audit]\nco .. DB\n@enduml')
        self.assertEqual(self.pairs(d), [("Check out", "Pricing", True), ("Audit", "Pricing", True), ("Check out", "DB", False)])
        c4 = diagrams.plantuml('Container(web, "Web App", "JS")\nContainerDb(db, "Store")\nRel(web, db, "reads")')
        self.assertEqual(self.pairs(c4), [("Web App", "Store", True)])

    XML = ('<mxGraphModel><root><mxCell id="0"/><mxCell id="1" value="Web&lt;br&gt;React" vertex="1"/><mxCell id="2" value="&lt;b&gt;API&lt;/b&gt;" vertex="1"/>'
           '<mxCell id="3" edge="1" source="1" target="2"/><mxCell id="4" edge="1" source="1"/></root></mxGraphModel>')

    def test_drawio_plain_and_compressed(self):
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        packed = base64.b64encode(c.compress(urllib.parse.quote(self.XML).encode()) + c.flush()).decode()
        for body in (self.XML, packed):
            d = diagrams.drawio("<mxfile><diagram>%s</diagram></mxfile>" % body)
            self.assertEqual((self.pairs(d), d["not_read"]), ([("Web\nReact", "API", True)], 1))

    def test_hostile_drawio_files_are_refused(self):
        with self.assertRaises(common.CheckError):
            diagrams.drawio('<!DOCTYPE x [<!ENTITY a "b">]><mxfile/>')
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        bomb = base64.b64encode(c.compress(b"0" * (diagrams.MAX_BYTES + 10)) + c.flush()).decode()
        with self.assertRaises(common.CheckError):
            diagrams.drawio("<mxfile><diagram>%s</diagram></mxfile>" % bomb)

    def test_an_image_is_sent_back_to_the_agent_and_its_copy_is_marked(self):
        with self.assertRaises(common.CheckError) as e:
            diagrams.read(Path("arch.png"))
        self.assertIn("read-from-image", str(e.exception))
        self.assertEqual(diagrams.mermaid("%% read-from-image: arch.png\ngraph LR\nA-->B")["read_by"], "AI, from an image")


if __name__ == "__main__":
    unittest.main()
