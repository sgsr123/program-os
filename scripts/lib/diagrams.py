"""Read boxes and arrows from an architecture diagram: Mermaid, PlantUML (with C4) or draw.io.

Each reader returns {"boxes": [label], "edges": [{"from", "to", "directed"}], "read_by", "not_read", "note"}.
`not_read` counts statements that were not understood, so that a partly read diagram never looks complete.
"""
import base64
import binascii
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zlib

import common

MAX_BYTES = 20_000_000
IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".webp", ".vsdx")
C4_BOX = re.compile(r'^\s*(?:Person|System|Container|Component|Node|Deployment_Node)\w*\(\s*(\w+)\s*,\s*"([^"]*)"')
C4_REL = re.compile(r"^\s*(Bi)?Rel(?:_\w+)?\(\s*(\w+)\s*,\s*(\w+)")


class Drawing:
    def __init__(self, read_by="script"):
        self.labels, self.edges, self.not_read, self.note, self.read_by = {}, [], 0, "", read_by

    def box(self, key, label=None):
        if label is not None or key not in self.labels:
            self.labels[key] = clean(label if label is not None else key)
        return key

    def edge(self, a, b, directed=True):
        self.edges.append((a, b, directed))

    def result(self):
        edges = [{"from": self.labels[a], "to": self.labels[b], "directed": d} for a, b, d in self.edges]
        return {"boxes": sorted(set(self.labels.values()) - {""}), "edges": edges, "read_by": self.read_by, "not_read": self.not_read, "note": self.note}


def clean(label):
    text = re.sub(r"(?i)<br\s*/?>|</(?:div|p)>|\\n", "\n", html.unescape(label))
    text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    return "\n".join(line.strip() for line in text.split("\n") if line.strip())


# ---------- Mermaid ----------

NODE = re.compile(r'\s*([A-Za-z0-9_.]+(?:-[A-Za-z0-9_.]+)*)'
                  r'(?:(?:\(\(\(|\(\(|\(\[|\[\[|\[\(|\[/|\[\\|\{\{|\[|\(|\{|>)\s*(?:"([^"]*)"|([^\])}"]*))\s*[/\\]?[\])}]+)?(?::::[\w-]+)?')
LINK = re.compile(r"\s*(<|[xo](?=[-=]))?(?:--\s*[^\s\->|][^|>]*?\s*--+|==\s*[^\s=>|][^|>]*?\s*==+|-\.\s*[^\s.>|][^|>]*?\s*\.+-|--+(?=[>xo\s|])|==+(?=[>xo\s|])|-\.+-|--+|==+)"
                  r"(>|[xo](?=[\s|]))?(?:\s*\|[^|]*\|)?")
SKIP = re.compile(r"^(?:style|classDef|class|click|linkStyle|direction|end|accTitle|accDescr|title)\b|^$|^(?:C4\w+|Boundary|\w+_Boundary|Update\w+)\b|^[{}]$")


def mermaid(text):
    d = Drawing("AI, from an image" if re.search(r"^\s*%%\s*read-from-image", text, re.M) else "script")
    text = re.sub(r"\A\s*---\n.*?\n---\n", "", text, flags=re.S)
    lines = [l.strip() for l in text.split("\n") if l.strip() and not l.strip().startswith("%%")]
    if not lines:
        return d.result()
    if not re.match(r"(?:graph|flowchart|C4\w+)\b", lines[0]):
        d.note = "a Mermaid %s was not read; only flowchart, graph and C4 are" % lines[0].split()[0]
        d.not_read = len(lines)
        return d.result()
    for line in lines if lines[0].startswith("C4") else lines[1:]:
        if c4(d, line):
            continue
        for part in split_statements(line):
            m = re.match(r'subgraph\s+(?:"([^"]+)"|([\w.-]+)\s*(?:\[\s*"?([^"\]]+)"?\s*\])?\s*$|(.+))', part)
            if m:
                key = m.group(2) or m.group(1) or m.group(4)
                d.box(key, m.group(3) or key)
            elif not SKIP.match(part) and not mermaid_statement(d, part):
                d.not_read += 1
    return d.result()


def split_statements(line):
    """Split on ; outside quotes."""
    return [p.strip() for p in re.findall(r'(?:"[^"]*"|[^;"])+', line) if p.strip()]


def mermaid_statement(d, text):
    pos, left, edges, boxes = 0, None, [], []
    how = None
    while True:
        group = []
        while True:
            m = NODE.match(text, pos)
            if not m:
                return False
            group.append(m.group(1))
            boxes.append((m.group(1), m.group(2) if m.group(2) is not None else m.group(3)))
            pos = m.end()
            amp = re.compile(r"\s*&").match(text, pos)
            if not amp:
                break
            pos = amp.end()
        if left:
            start, end = how
            for a in left:
                for b in group:
                    edges.append((b, a, True) if start and not end else (a, b, bool(end and not start)))
        if not text[pos:].strip():
            break
        m = LINK.match(text, pos)
        if not m:
            return False
        left, how, pos = group, (m.group(1), m.group(2)), m.end()
    for key, label in boxes:
        d.box(key, label)
    for e in edges:
        d.edge(*e)
    return True


# ---------- PlantUML and C4 ----------

def c4(d, line):
    m = C4_BOX.match(line)
    if m:
        d.box(m.group(1), m.group(2))
        return True
    m = C4_REL.match(line)
    if m:
        d.edge(d.box(m.group(2)), d.box(m.group(3)), not m.group(1))
    return bool(m)


KINDS = "component|database|queue|node|actor|package|rectangle|cloud|folder|frame|interface|boundary|control|entity|collections|storage|agent|artifact|stack|card|hexagon"
TERM = r'(?:"[^"]+"|\[[^\]]+\]|\([^)]+\)|[\w.]+)'
P_BOX = re.compile(r"^(?:(?:%s)\s+(%s)|(\[[^\]]+\]))(?:\s+as\s+(%s))?\s*(?:<<.*?>>)?\s*(?:#\S+)?\s*\{?$" % (KINDS, TERM, TERM))
P_EDGE = re.compile(r"^(%s)\s*([<*o|+#]*)[-.]+(?:\[[^\]]*\])?(?:left|right|up|down|le|ri|do|l|r|u|d)?[-.]*([>*o|+#]*)\s*(%s)\s*(?::.*)?$" % (TERM, TERM))
P_SKIP = re.compile(r"^(?:@|!|'|skinparam|title|note|end|legend|left to right|top to bottom|hide|show|scale|header|footer|caption|together|\}|$|\w*Boundary\w*\()")


def plantuml(text):
    d = Drawing("AI, from an image" if "read-from-image" in text else "script")
    in_note = False
    for raw in text.split("\n"):
        line = raw.strip()
        if in_note:
            in_note = not re.match(r"end ?(?:note|legend)|\}", line)
            continue
        if re.match(r"(?:note|legend)\b(?!.*:)|skinparam\b.*\{$", line) and not re.match(r'note\s+"', line):
            in_note = True
            continue
        if c4(d, line) or P_SKIP.match(line):
            continue
        box, edge = P_BOX.match(line), P_EDGE.match(line)
        if box:
            name, alias = bare(box.group(1) or box.group(2)), box.group(3)
            if alias and box.group(1) and not box.group(1).startswith(('"', "[")) and alias.startswith('"'):
                name, alias = bare(alias), name         # component co as "Check out"
            d.box(bare(alias) if alias else name, name)
        elif edge:
            a, b = d.box(bare(edge.group(1))), d.box(bare(edge.group(4)))
            start, end = "<" in edge.group(2), ">" in edge.group(3)
            d.edge(*((b, a, True) if start and not end else (a, b, end and not start)))
        else:
            d.not_read += 1
    return d.result()


def bare(term):
    return term.strip('"[]()').strip()


# ---------- draw.io ----------

def parse_xml(text):
    if len(text) > MAX_BYTES or re.search(r"<!(?:DOCTYPE|ENTITY)", text, re.I):
        raise common.CheckError("this draw.io file is too large or declares XML entities, so it was not read")
    try:
        return ET.fromstring(text)
    except ET.ParseError as e:
        raise common.CheckError("not a readable draw.io file: %s" % e)


def unpack(text):
    try:
        z = zlib.decompressobj(-15)
        data = z.decompress(base64.b64decode(text.strip()), MAX_BYTES)
    except (binascii.Error, zlib.error, ValueError) as e:
        raise common.CheckError("a compressed draw.io page could not be read: %s" % e)
    if z.unconsumed_tail:
        raise common.CheckError("a compressed draw.io page is too large")
    return urllib.parse.unquote(data.decode("utf-8", "replace"))


def drawio(text):
    d, root = Drawing(), parse_xml(text)
    pages = [root] if root.tag == "mxGraphModel" else root.findall("diagram")
    for n, page in enumerate(pages):
        model = page if page.tag == "mxGraphModel" else page.find("mxGraphModel")
        if model is None:
            if not (page.text or "").strip():
                continue
            model = parse_xml(unpack(page.text))
        cells = []
        for holder in model.iter():
            if holder.tag == "mxCell":
                cells.append((holder.get("id"), holder.get("value") or "", holder))
            elif holder.tag in ("object", "UserObject") and holder.find("mxCell") is not None:
                cell = holder.find("mxCell")
                cell.set("done", "1")
                cells.append((holder.get("id"), holder.get("label") or "", cell))
        cells = [c for c in cells if c[0] is not None or c[2].get("done")]
        for key, label, c in cells:
            if c.get("vertex") == "1" and "edgeLabel" not in (c.get("style") or "") and clean(label):
                d.box((n, key), label)
        for key, _, c in cells:
            if c.get("edge") != "1":
                continue
            a, b, style = (n, c.get("source")), (n, c.get("target")), c.get("style") or ""
            if a not in d.labels or b not in d.labels:
                d.not_read += 1             # an arrow that is not attached to a labelled box at both ends
                continue
            end, start = "endArrow=none" not in style, bool(re.search(r"startArrow=(?!none)", style))
            d.edge(*((b, a, True) if start and not end else (a, b, end and not start)))
    return d.result()


# ---------- by file ----------

def read(path):
    ext = path.suffix.lower()
    if ext in IMAGES:
        raise common.CheckError("%s is not text, so a script cannot read it. Read it yourself, write what you see as a Mermaid flowchart "
                                "with \"%%%% read-from-image: %s\" as its first line, and pass that file" % (path.name, path.name))
    if not path.is_file():
        raise common.CheckError("no diagram at %s" % path)
    if path.stat().st_size > MAX_BYTES:
        raise common.CheckError("%s is too large to be a diagram" % path.name)
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    if ext in (".drawio", ".xml", ".dio"):
        found = [drawio(text)]
    elif ext in (".puml", ".plantuml", ".pu", ".iuml", ".wsd"):
        found = [plantuml(text)]
    elif ext in (".md", ".markdown"):
        found = [(mermaid if kind == "mermaid" else plantuml)(body) for kind, body in
                 re.findall(r"^[ \t]*```[ \t]*(mermaid|plantuml|puml)[^\n]*\n(.*?)^[ \t]*```", text, re.M | re.S)]
        if not found:
            raise common.CheckError("%s holds no mermaid or plantuml block" % path.name)
    elif ext in (".mmd", ".mermaid"):
        found = [mermaid(text)]
    else:
        raise common.CheckError("%s: use .mmd, .md, .puml or .drawio" % path.name)
    return {"boxes": sorted({b for f in found for b in f["boxes"]}), "edges": [e for f in found for e in f["edges"]],
            "read_by": next((f["read_by"] for f in found if f["read_by"] != "script"), "script"),
            "not_read": sum(f["not_read"] for f in found), "note": "; ".join(f["note"] for f in found if f["note"])}
