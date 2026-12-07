#!/usr/bin/env python3
"""Visual dependency graph: services -> application files -> procedures/views/functions -> tables.

Builds the graph offline from the repository:
  * database objects and SQL-to-SQL edges (reads, writes, calls, foreign keys) from SQL files;
  * application edges from find_dependencies (C#, Java, MyBatis, Node.js, Prisma, Python, ...);
  * services from sqlguard.json ("services": {"name": ["glob", ...]}) or, by default, from the
    nearest project file (*.csproj, package.json, pom.xml, build.gradle, pyproject.toml, go.mod).

Outputs a self-contained interactive HTML page (no external scripts), Mermaid (renders in
GitHub Markdown and PR comments), Graphviz DOT, or JSON. Changed objects can be highlighted
with --changed-sql FILE or --base REF, together with everything that depends on them.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from contracts import build_contract, diff_contracts, load_contract, read_sql_files  # noqa: E402
from find_dependencies import SKIP_DIRS, find_references  # noqa: E402
from sql_guard import mask_sql  # noqa: E402
from sqlschema import QNAME, short_key, split_qualified  # noqa: E402

KIND_COLUMN = {"service": 0, "file": 1, "procedure": 2, "view": 2, "function": 2, "trigger": 2, "table": 3}
APP_EDGE_KINDS = {"procedure-call", "raw-sql", "orm-raw-sql", "orm-mapping", "orm-model", "orm-convention",
                  "query-builder", "sql-exec", "sql-reference", "string-constant", "config", "foreign-key", "mention"}
PROJECT_MARKERS = ("*.csproj", "*.vbproj", "*.fsproj", "package.json", "pom.xml", "build.gradle", "build.gradle.kts",
                   "pyproject.toml", "setup.py", "go.mod", "Cargo.toml", "composer.json", "Gemfile")


@dataclass
class Node:
    id: str
    label: str
    kind: str                 # service | file | procedure | view | function | trigger | table
    detail: str = ""
    service: str = ""
    status: str = ""          # changed | impacted | ""
    level: str = ""           # breaking | risky | safe (for changed)


@dataclass
class Edge:
    source: str
    target: str
    labels: list = field(default_factory=list)
    evidence: str = "possible"
    locations: list = field(default_factory=list)

    @property
    def label(self) -> str:
        return ", ".join(self.labels)


class Graph:
    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.edges: dict[tuple, Edge] = {}
        self.text: dict[str, str] = {}   # node id -> routine body or file path (for column-level impact)

    def node(self, nid, label, kind, **kw) -> Node:
        if nid not in self.nodes:
            self.nodes[nid] = Node(nid, label, kind, **kw)
        return self.nodes[nid]

    def edge(self, s, t, label, evidence="confirmed", location=None):
        """One edge per (source, target); labels and evidence locations accumulate."""
        e = self.edges.get((s, t))
        if not e:
            e = self.edges[(s, t)] = Edge(s, t)
        if label not in e.labels:
            e.labels.append(label)
        if evidence == "confirmed":
            e.evidence = "confirmed"
        if location and location not in e.locations:
            e.locations.append(location)

    def to_dict(self):
        return {"nodes": [asdict(n) for n in self.nodes.values()],
                "edges": [{**asdict(e), "label": e.label} for e in self.edges.values()]}


# --------------------------------------------------------------------------- services


def load_config(repo: Path, path: Path | None) -> dict:
    p = path or (repo / "sqlguard.json")
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def service_resolver(repo: Path, config: dict):
    mapping = config.get("services") or {}
    cache: dict[Path, str] = {}

    def project_name(d: Path) -> str | None:
        for pattern in PROJECT_MARKERS:
            for m in sorted(d.glob(pattern)):
                if m.name == "package.json":
                    try:
                        return json.loads(m.read_text(encoding="utf-8")).get("name") or d.name
                    except (ValueError, OSError):
                        return d.name
                if m.name == "pyproject.toml":
                    nm = re.search(r'^\s*name\s*=\s*"([^"]+)"', m.read_text(encoding="utf-8", errors="ignore"), re.M)
                    return nm.group(1) if nm else d.name
                if m.name == "pom.xml":
                    pom = m.read_text(encoding="utf-8", errors="ignore")
                    # the project's own artifactId, not the parent's or a dependency's
                    pom = re.sub(r"<(parent|dependencies|dependencyManagement|build|profiles|plugins)>.*?</\1>", "", pom, flags=re.S)
                    am = re.search(r"<artifactId>([^<]+)</artifactId>", pom)
                    return am.group(1).strip() if am else d.name
                if m.suffix in (".csproj", ".vbproj", ".fsproj"):
                    return m.stem
                return d.name
        return None

    def resolve(rel: str) -> str:
        for name, globs in mapping.items():
            for g in ([globs] if isinstance(globs, str) else globs):
                if Path(rel).match(g) or rel.startswith(g.rstrip("*").rstrip("/") + "/"):
                    return name
        d = (repo / rel).parent
        while True:
            if d in cache:
                return cache[d]
            name = project_name(d)
            if name:
                cache[d] = name
                return name
            if d == repo or repo not in d.parents and d != repo:
                break
            d = d.parent
        top = rel.split("/")[0] if "/" in rel else "(root)"
        return top
    return resolve


# --------------------------------------------------------------------------- SQL edges

SQL_EDGE_RE = re.compile(
    rf"\b(FROM|JOIN|APPLY|INTO|UPDATE|MERGE(?:\s+INTO)?|DELETE\s+(?:FROM\s+)?|EXEC(?:UTE)?|TRUNCATE\s+TABLE|REFERENCES)\s+({QNAME})",
    re.I)
VERB_LABEL = {"FROM": "reads", "JOIN": "reads", "APPLY": "reads", "INTO": "writes", "UPDATE": "writes", "MERGE": "writes",
              "DELETE": "writes", "TRUNCATE": "writes", "EXEC": "calls", "EXECUTE": "calls", "REFERENCES": "fk"}


def obj_id(name: str) -> str:
    return "db:" + short_key(name)


def build_graph(repo: Path, schema_paths: list[str], config: dict, exclude: list[str]) -> Graph:
    files = read_sql_files(repo, schema_paths, None, exclude + [f"**/{d}/**" for d in SKIP_DIRS])
    sch = build_contract(files)
    g = Graph()
    known = {}
    for t in sch.tables.values():
        n = g.node(obj_id(t.name), t.name, "table", detail=f"{len(t.columns)} column(s)")
        known[short_key(t.name)] = n
    for r in sch.routines.values():
        kind = r.kind.lower()
        detail = ", ".join(f"{p.name} {p.type}" for p in r.params) if r.params else ""
        n = g.node(obj_id(r.name), r.name, kind, detail=detail)
        g.text[n.id] = r.raw
        known[short_key(r.name)] = n

    # SQL -> SQL edges from routine bodies and FK constraints
    for r in sch.routines.values():
        body = mask_sql(r.raw, "auto")
        head = re.search(r"\bAS\b", body, re.I)
        for m in SQL_EDGE_RE.finditer(body, head.end() if head else 0):
            target = short_key(m.group(2))
            if target in known and target != short_key(r.name):
                verb = m.group(1).split()[0].upper()
                g.edge(obj_id(r.name), obj_id(target), VERB_LABEL.get(verb, "uses"))
    for t in sch.tables.values():
        for definition in t.constraints.values():
            fm = re.search(rf"\bREFERENCES\s+({QNAME})", definition, re.I)
            if fm and short_key(fm.group(1)) in known:
                g.edge(obj_id(t.name), obj_id(fm.group(1)), "fk")
        for c in t.columns.values():
            fm = re.search(rf"\bREFERENCES\s+({QNAME})", c.raw, re.I)
            if fm and short_key(fm.group(1)) in known:
                g.edge(obj_id(t.name), obj_id(fm.group(1)), "fk")

    # Application -> DB edges
    resolve = service_resolver(repo, config)
    names = [n.label for n in known.values()]
    refs, dynamic, _ = find_references(repo, names, [], exclude) if names else ([], [], 0)
    schema_files = set(files)
    change_scripts = [p.rstrip("/") + "/" for p in config.get("scan_paths", [])]
    for ref in refs:
        if ref.kind not in APP_EDGE_KINDS or any(ref.file.startswith(c) for c in change_scripts):
            continue
        target = obj_id(ref.object)
        if ref.file in schema_files:
            continue  # SQL-to-SQL edges already come from the parsed definitions
        if ref.language == "sql" and ref.enclosing and short_key(ref.enclosing) in known:
            if obj_id(ref.enclosing) != target:
                g.edge(obj_id(ref.enclosing), target, "calls" if ref.kind == "sql-exec" else "reads", location=f"{ref.file}:{ref.line}")
            continue
        svc = resolve(ref.file)
        fid = "file:" + ref.file
        g.node("svc:" + svc, svc, "service")
        g.node(fid, Path(ref.file).name, "file", detail=ref.file, service=svc)
        g.text.setdefault(fid, str(repo / ref.file))
        g.edge("svc:" + svc, fid, "contains")
        label = ref.kind + (f" ({ref.binding})" if ref.binding in ("named", "positional") else "")
        g.edge(fid, target, label, ref.confidence, f"{ref.file}:{ref.line}")
    for d in dynamic:
        if any(d.file.startswith(c) for c in change_scripts):
            continue
        svc = resolve(d.file)
        g.node("svc:" + svc, svc, "service")
        fid = "file:" + d.file
        g.node(fid, Path(d.file).name, "file", detail=d.file, service=svc)
        g.edge("svc:" + svc, fid, "contains")
        g.nodes[fid].detail += f"\nDynamic SQL call at line {d.line}: target unknown"
    return g


# --------------------------------------------------------------------------- filtering & impact


def _uses_any(g: Graph, nid: str, columns: set[str]) -> bool:
    text = g.text.get(nid, "")
    if nid.startswith("file:"):
        try:
            text = Path(text).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return True  # cannot tell: stay on the safe side
    return any(re.search(rf"(?<![\w@]){re.escape(c)}(?![\w])", text, re.I) for c in columns)


def mark_changed(g: Graph, changed: dict[str, str], columns: dict[str, set] | None = None) -> None:
    """changed: {object name: level}; columns: {table: {changed column names}}.
    Marks the objects, then everything that depends on them. When only specific columns of a
    table changed, only direct dependents that mention one of those columns are impacted."""
    columns = {short_key(k): v for k, v in (columns or {}).items()}
    incoming = defaultdict(list)
    for e in g.edges.values():
        incoming[e.target].append(e.source)
    seeds = []
    for name, level in changed.items():
        nid = obj_id(name)
        if nid in g.nodes:
            g.nodes[nid].status, g.nodes[nid].level = "changed", level
            cols = columns.get(short_key(name))
            if cols:  # column-level change: start from the dependents that use those columns
                for src in incoming[nid]:
                    if g.nodes[src].kind == "service" or _uses_any(g, src, cols):
                        seeds.append(src)
                        if not g.nodes[src].status:
                            g.nodes[src].status = "impacted"
            else:
                seeds.append(nid)
    seen = set(seeds)
    stack = list(seeds)
    while stack:
        cur = stack.pop()
        for src in incoming[cur]:
            if src not in seen:
                seen.add(src)
                if not g.nodes[src].status:
                    g.nodes[src].status = "impacted"
                stack.append(src)


def focus(g: Graph, names: list[str], depth: int) -> Graph:
    adj = defaultdict(set)
    for e in g.edges.values():
        adj[e.source].add(e.target)
        adj[e.target].add(e.source)
    start = {obj_id(n) for n in names} | {n.id for n in g.nodes.values() if n.label.lower() in {x.lower() for x in names}}
    keep, frontier = set(start), set(start)
    for _ in range(depth):
        frontier = {m for n in frontier for m in adj[n]} - keep
        keep |= frontier
    # keep services of kept files
    for nid in list(keep):
        n = g.nodes.get(nid)
        if n and n.kind == "file":
            keep.add("svc:" + n.service)
    out = Graph()
    out.nodes = {k: v for k, v in g.nodes.items() if k in keep}
    out.edges = {k: v for k, v in g.edges.items() if v.source in keep and v.target in keep}
    return out


def drop_isolated(g: Graph) -> None:
    used = {e.source for e in g.edges.values()} | {e.target for e in g.edges.values()}
    g.nodes = {k: v for k, v in g.nodes.items() if k in used}


# --------------------------------------------------------------------------- renderers

COLORS = {"service": "#8b5cf6", "file": "#3b82f6", "procedure": "#14b8a6", "view": "#06b6d4", "function": "#22c55e",
          "trigger": "#a3a3a3", "table": "#f59e0b"}


def mermaid_id(nid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", nid)


SHORT_LABEL = {"procedure-call": "exec", "sql-exec": "exec", "raw-sql": "sql", "orm-raw-sql": "sql", "orm-mapping": "maps",
               "orm-model": "maps", "orm-convention": "maps", "query-builder": "query", "string-constant": "name",
               "sql-reference": "sql", "config": "config", "mention": "mention"}


def short_label(labels: list[str]) -> str:
    out = []
    for lab in labels:
        base, _, binding = lab.partition(" (")
        s = SHORT_LABEL.get(base, base)
        if binding.startswith("positional"):
            s += " pos"
        if s not in out:
            out.append(s)
    return ", ".join(out)


def to_mermaid(g: Graph) -> str:
    out = ["flowchart LR"]
    by_service = defaultdict(list)
    for n in g.nodes.values():
        if n.kind == "file":
            by_service[n.service].append(n)
    for svc, files in sorted(by_service.items()):
        out.append(f'  subgraph {mermaid_id("svc:" + svc)}["{svc}"]')
        for n in sorted(files, key=lambda n: n.label):
            out.append(f'    {mermaid_id(n.id)}["{n.label}"]')
        out.append("  end")
    db = [n for n in g.nodes.values() if KIND_COLUMN.get(n.kind, 0) >= 2]
    for n in sorted(db, key=lambda n: (KIND_COLUMN[n.kind], n.label.lower())):
        # no enclosing box: lets the layout keep applications left and tables right
        shape = f'[("{n.label}")]' if n.kind == "table" else (f'[["{n.label}"]]' if n.kind == "procedure" else f'(["{n.label}"])')
        out.append(f"  {mermaid_id(n.id)}{shape}")
    for e in g.edges.values():
        if e.labels == ["contains"]:
            continue
        arrow = "-.->" if e.evidence != "confirmed" else "-->"
        label = short_label(e.labels).replace('"', "'")
        out.append(f'  {mermaid_id(e.source)} {arrow}|"{label}"| {mermaid_id(e.target)}')
    out.append("  classDef table fill:#fef3c7,stroke:#d97706,color:#111")
    out.append("  classDef routine fill:#ccfbf1,stroke:#0d9488,color:#111")
    out.append("  classDef file fill:#dbeafe,stroke:#2563eb,color:#111")
    out.append("  classDef changed fill:#fee2e2,stroke:#dc2626,stroke-width:3px,color:#111")
    out.append("  classDef impacted fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#111")
    groups = defaultdict(list)
    for n in g.nodes.values():
        cls = n.status or {"table": "table", "file": "file"}.get(n.kind, "routine" if KIND_COLUMN.get(n.kind) == 2 else "")
        if cls and n.kind != "service":
            groups[cls].append(mermaid_id(n.id))
    for cls, ids in groups.items():
        out.append(f"  class {','.join(sorted(ids))} {cls}")
    return "\n".join(out) + "\n"


def to_dot(g: Graph) -> str:
    q = lambda s: '"' + s.replace('"', '\\"') + '"'
    out = ["digraph sqlguard {", "  rankdir=LR; node [fontname=Helvetica, fontsize=10, style=filled]; edge [fontsize=8];"]
    by_service = defaultdict(list)
    for n in g.nodes.values():
        if n.kind == "file":
            by_service[n.service].append(n)
    for i, (svc, files) in enumerate(sorted(by_service.items())):
        out.append(f"  subgraph cluster_{i} {{ label={q(svc)}; style=rounded; color=\"#8b5cf6\";")
        for n in files:
            out.append(f"    {q(n.id)} [label={q(n.label)}, shape=note, fillcolor=\"#dbeafe\"];")
        out.append("  }")
    for n in g.nodes.values():
        if KIND_COLUMN.get(n.kind, 0) >= 2:
            shape = "cylinder" if n.kind == "table" else "box"
            fill = "#fee2e2" if n.status == "changed" else "#ffedd5" if n.status == "impacted" else ("#fef3c7" if n.kind == "table" else "#ccfbf1")
            out.append(f"  {q(n.id)} [label={q(n.label)}, shape={shape}, fillcolor=\"{fill}\"];")
    for e in g.edges.values():
        if e.labels != ["contains"]:
            style = "" if e.evidence == "confirmed" else ", style=dashed"
            out.append(f"  {q(e.source)} -> {q(e.target)} [label={q(e.label)}{style}];")
    out.append("}")
    return "\n".join(out) + "\n"


def layout(g: Graph):
    """Layered layout: one column per node kind, ordered by barycenter to reduce crossings."""
    cols = defaultdict(list)
    for n in g.nodes.values():
        cols[KIND_COLUMN.get(n.kind, 1)].append(n.id)
    for c in cols:
        cols[c].sort(key=lambda i: (g.nodes[i].service, g.nodes[i].label.lower()))
    nbrs = defaultdict(set)
    for e in g.edges.values():
        nbrs[e.source].add(e.target)
        nbrs[e.target].add(e.source)
    for _ in range(6):
        for order in (range(1, 4), range(2, -1, -1)):
            for c in order:
                pos = {nid: i for col in cols.values() for i, nid in enumerate(col)}

                def bary(nid):
                    ps = [pos[m] for m in nbrs[nid] if m in pos and KIND_COLUMN.get(g.nodes[m].kind, 1) != c]
                    return sum(ps) / len(ps) if ps else pos[nid]
                cols[c].sort(key=bary)
    return cols


def to_html(g: Graph, title: str) -> str:
    cols = layout(g)
    col_w, gap, row_h, top = 260, 110, 34, 70
    xs = {c: 30 + c * (col_w + gap) for c in range(4)}
    max_rows = max((len(v) for v in cols.values()), default=1)
    height = top + max_rows * row_h + 40
    width = xs[3] + col_w + 140
    pos = {}
    for c, ids in cols.items():
        offset = (max_rows - len(ids)) * row_h / 2
        for i, nid in enumerate(ids):
            pos[nid] = (xs[c], top + offset + i * row_h)
    nodes_svg, edges_svg = [], []
    for k, e in enumerate(g.edges.values()):
        if e.source not in pos or e.target not in pos:
            continue
        (x1, y1), (x2, y2) = pos[e.source], pos[e.target]
        y1 += 12
        y2 += 12
        if x1 == x2:  # same column: arc on the right
            xr = x1 + col_w
            d = f"M{xr},{y1} C{xr + 60},{y1} {xr + 60},{y2} {xr},{y2}"
        else:
            sx, tx = x1 + col_w, x2
            mx = (sx + tx) / 2
            d = f"M{sx},{y1} C{mx},{y1} {mx},{y2} {tx},{y2}"
        dash = ' stroke-dasharray="5 4"' if e.evidence != "confirmed" else ""
        tip = html.escape(f"{e.label}" + ("".join("\n" + loc for loc in e.locations[:6])))
        edges_svg.append(f'<path class="e" data-s="{html.escape(e.source)}" data-t="{html.escape(e.target)}" d="{d}"{dash} '
                         f'marker-end="url(#arrow)"><title>{tip}</title></path>')
    for nid, (x, y) in pos.items():
        n = g.nodes[nid]
        color = COLORS.get(n.kind, "#888")
        label = n.label if len(n.label) <= 34 else n.label[:32] + "…"
        cls = f"n {n.status}" if n.status else "n"
        tip = html.escape(f"{n.kind}: {n.label}" + (f"\n{n.detail}" if n.detail else "") +
                          (f"\nservice: {n.service}" if n.service else "") +
                          (f"\nCHANGED ({n.level})" if n.status == "changed" else "\nimpacted by a change" if n.status == "impacted" else ""))
        nodes_svg.append(
            f'<g class="{cls}" data-id="{html.escape(nid)}" data-label="{html.escape(n.label.lower())}" transform="translate({x},{y})">'
            f'<rect width="{col_w}" height="24" rx="6" style="--c:{color}"/>'
            f'<circle cx="12" cy="12" r="4" fill="{color}"/>'
            f'<text x="22" y="16">{html.escape(label)}</text><title>{tip}</title></g>')
    headers = "".join(f'<text class="h" x="{xs[c]}" y="40">{h}</text>'
                      for c, h in enumerate(["Services", "Application files", "Procedures / views / functions", "Tables"]))
    counts = defaultdict(int)
    for n in g.nodes.values():
        counts[n.kind] += 1
    changed = sum(1 for n in g.nodes.values() if n.status == "changed")
    impacted = sum(1 for n in g.nodes.values() if n.status == "impacted")
    stats = " · ".join(f"{v} {k}{'s' if v != 1 else ''}" for k, v in sorted(counts.items()))
    impact_txt = f" · <b class='chg'>{changed} changed</b> · <b class='imp'>{impacted} impacted</b>" if changed else ""
    data = json.dumps(g.to_dict())
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root {{ color-scheme: light dark; --bg:#0d1117; --fg:#e6edf3; --muted:#8b949e; --card:#161b22; --line:#30363d; }}
@media (prefers-color-scheme: light) {{ :root {{ --bg:#ffffff; --fg:#1f2328; --muted:#656d76; --card:#f6f8fa; --line:#d0d7de; }} }}
body {{ margin:0; font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif; background:var(--bg); color:var(--fg); }}
header {{ position:sticky; top:0; z-index:2; display:flex; gap:16px; align-items:center; flex-wrap:wrap; padding:12px 20px;
  background:var(--card); border-bottom:1px solid var(--line); }}
h1 {{ font-size:16px; margin:0; }} .stats {{ color:var(--muted); font-size:13px; }}
input[type=search] {{ padding:6px 10px; border-radius:6px; border:1px solid var(--line); background:var(--bg); color:var(--fg); min-width:220px; }}
label {{ font-size:13px; color:var(--muted); }} .legend span {{ display:inline-flex; align-items:center; gap:4px; margin-right:10px; font-size:12px; color:var(--muted); }}
.legend i {{ width:10px; height:10px; border-radius:50%; display:inline-block; }}
.wrap {{ overflow:auto; }} svg {{ display:block; }}
.h {{ fill:var(--muted); font-size:12px; font-weight:600; letter-spacing:.06em; text-transform:uppercase; }}
.n rect {{ fill:var(--card); stroke:var(--c); stroke-width:1.2; }} .n text {{ fill:var(--fg); font-size:12px; }}
.n {{ cursor:pointer; }} .n:hover rect {{ stroke-width:2.5; }}
.n.changed rect {{ stroke:#f85149; stroke-width:3; fill:color-mix(in srgb, #f85149 18%, var(--card)); }}
.n.impacted rect {{ stroke:#f0883e; stroke-width:2; stroke-dasharray:4 2; }}
.e {{ fill:none; stroke:var(--muted); stroke-opacity:.45; stroke-width:1.3; }}
.dim {{ opacity:.12; }} .hl {{ stroke:#58a6ff !important; stroke-opacity:1 !important; stroke-width:2.2 !important; }}
.chg {{ color:#f85149; }} .imp {{ color:#f0883e; }}
footer {{ padding:10px 20px; color:var(--muted); font-size:12px; border-top:1px solid var(--line); }}
</style></head><body>
<header><h1>{html.escape(title)}</h1><span class="stats">{stats}{impact_txt}</span>
<input id="q" type="search" placeholder="Search objects or files…" aria-label="Search">
<label><input type="checkbox" id="only"> Only changed &amp; impacted</label>
<span class="legend"><span><i style="background:#8b5cf6"></i>service</span><span><i style="background:#3b82f6"></i>file</span>
<span><i style="background:#14b8a6"></i>procedure</span><span><i style="background:#06b6d4"></i>view</span><span><i style="background:#f59e0b"></i>table</span>
<span style="color:#f85149">■ changed</span><span style="color:#f0883e">▫ impacted</span><span>- - - possible</span></span></header>
<div class="wrap"><svg id="g" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Dependency graph">
<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
<path d="M0,0 L10,5 L0,10 z" fill="#8b949e"/></marker></defs>
{headers}<g id="edges">{''.join(edges_svg)}</g><g id="nodes">{''.join(nodes_svg)}</g></svg></div>
<footer>Click a node to trace everything it depends on and everything that depends on it. Hover for details and file:line evidence.
Generated offline by SQL Change Guardian from static analysis; dashed edges are possible (not confirmed) references.</footer>
<script id="data" type="application/json">{html.escape(data, quote=False)}</script>
<script>
(() => {{
  const edges = [...document.querySelectorAll('.e')], nodes = [...document.querySelectorAll('.n')];
  const out = {{}}, inc = {{}};
  edges.forEach(e => {{ (out[e.dataset.s] ||= []).push(e); (inc[e.dataset.t] ||= []).push(e); }});
  function walk(start, map, key, seenN, seenE) {{
    const stack = [start];
    while (stack.length) {{ const id = stack.pop(); (map[id] || []).forEach(e => {{ seenE.add(e); const nx = e.dataset[key];
      if (!seenN.has(nx)) {{ seenN.add(nx); stack.push(nx); }} }}); }}
  }}
  let active = null;
  function reset() {{ nodes.forEach(n => n.classList.remove('dim')); edges.forEach(e => e.classList.remove('dim', 'hl')); active = null; }}
  nodes.forEach(n => n.addEventListener('click', () => {{
    const id = n.dataset.id; if (active === id) return reset(); active = id;
    const seenN = new Set([id]), seenE = new Set();
    walk(id, out, 't', seenN, seenE); walk(id, inc, 's', seenN, seenE);
    nodes.forEach(x => x.classList.toggle('dim', !seenN.has(x.dataset.id)));
    edges.forEach(e => {{ e.classList.toggle('dim', !seenE.has(e)); e.classList.toggle('hl', seenE.has(e)); }});
  }}));
  document.getElementById('q').addEventListener('input', ev => {{
    const q = ev.target.value.trim().toLowerCase(); reset(); if (!q) return;
    nodes.forEach(n => n.classList.toggle('dim', !n.dataset.label.includes(q)));
    edges.forEach(e => e.classList.add('dim'));
  }});
  document.getElementById('only').addEventListener('change', ev => {{
    reset(); if (!ev.target.checked) return;
    const keep = new Set(nodes.filter(n => n.classList.contains('changed') || n.classList.contains('impacted')).map(n => n.dataset.id));
    nodes.forEach(n => n.classList.toggle('dim', !keep.has(n.dataset.id)));
    edges.forEach(e => e.classList.toggle('dim', !(keep.has(e.dataset.s) && keep.has(e.dataset.t))));
  }});
}})();
</script></body></html>
"""


def _note_columns(c, column_changes: dict) -> None:
    """Track whether a table changed only in specific columns (set) or as a whole (None)."""
    if c.object_kind != "table":
        return
    if c.rule.startswith("column-") and c.rule != "column-added-required":
        if column_changes.get(c.object, set()) is not None:
            column_changes.setdefault(c.object, set()).add(c.subject)
    else:
        column_changes[c.object] = None


# --------------------------------------------------------------------------- CLI


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, default=Path("."), help="Repository root (default: .)")
    ap.add_argument("--schema", action="append", default=[], help="SQL file/folder defining database objects (repeatable; default: config 'schema' or every .sql file)")
    ap.add_argument("--config", type=Path, help="Config file (default: <repo>/sqlguard.json)")
    ap.add_argument("--focus", action="append", default=[], help="Only show the neighbourhood of this object/file (repeatable)")
    ap.add_argument("--depth", type=int, default=3, help="Hops around --focus (default 3)")
    ap.add_argument("--changed-sql", type=Path, help="Highlight objects touched by this SQL change and everything depending on them")
    ap.add_argument("--base", metavar="REF", help="Highlight objects whose contract differs from git REF (e.g. origin/main)")
    ap.add_argument("--include-isolated", action="store_true", help="Keep objects with no connections")
    ap.add_argument("--exclude", action="append", default=[], help="Glob of paths to skip (repeatable)")
    ap.add_argument("--format", choices=("html", "mermaid", "dot", "json"), default="html")
    ap.add_argument("-o", "--output", type=Path, help="Write to this file instead of stdout")
    args = ap.parse_args(argv)

    repo = args.repo.resolve()
    if not repo.is_dir():
        print(f"error: {args.repo}: not a directory", file=sys.stderr)
        return 2
    config = load_config(repo, args.config)
    schema_paths = args.schema or config.get("schema") or ["."]
    exclude = args.exclude + config.get("exclude", [])
    g = build_graph(repo, schema_paths, config, exclude)

    changed: dict[str, str] = {}
    column_changes: dict[str, set | None] = {}
    if args.changed_sql:
        # Contract before vs. after applying the change: only breaking/risky changes are highlighted.
        current = read_sql_files(repo, schema_paths, None, exclude + [f"**/{d}/**" for d in SKIP_DIRS])
        change_text = args.changed_sql.read_text(encoding="utf-8-sig", errors="replace")
        after = dict(current)
        after["~~change~~/" + args.changed_sql.name] = change_text  # sorts last: applied on top
        for c in diff_contracts(build_contract(current), build_contract(after), include_safe=False):
            if changed.get(c.object) != "breaking":
                changed[c.object] = c.level
            _note_columns(c, column_changes)
    if args.base:
        try:
            old = load_contract(repo, schema_paths, args.base, exclude)
        except Exception as exc:  # git errors
            print(f"error: cannot read {args.base}: {exc}", file=sys.stderr)
            return 2
        new = load_contract(repo, schema_paths, None, exclude)
        for c in diff_contracts(old, new, include_safe=False):
            if changed.get(c.object) != "breaking":
                changed[c.object] = c.level
            _note_columns(c, column_changes)
    if changed:
        mark_changed(g, changed, {t: cols for t, cols in column_changes.items() if cols is not None})
    if args.focus:
        g = focus(g, args.focus, args.depth)
    if not args.include_isolated:
        drop_isolated(g)

    title = f"Database dependency graph - {repo.name}"
    text = {"html": lambda: to_html(g, title), "mermaid": lambda: to_mermaid(g),
            "dot": lambda: to_dot(g), "json": lambda: json.dumps(g.to_dict(), indent=2)}[args.format]()
    if args.output:
        args.output.write_text(text, encoding="utf-8")
        print(f"wrote {args.output} ({len(g.nodes)} nodes, {len(g.edges)} edges)", file=sys.stderr)
    else:
        print(text, end="" if text.endswith("\n") else "\n")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(errors="replace")
    raise SystemExit(main())
