"""Database contracts: the externally visible shape of a schema, and how it changes.

A *contract* is what callers depend on: tables and their columns (name, type, nullability,
default), views and their columns, and procedures/functions with their parameters and
result sets. Contracts are built offline from SQL files, either from the working tree or
from any git revision, and work for both state-based schema folders and ordered migration
folders (files are applied in natural order: V2 before V10).

Every difference is reported as a Change with a stable rule ID from RULES and a level:
breaking (existing callers or data fail), risky (may change behaviour), or safe.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from sql_guard import detect_dialect
from sqlschema import Schema, apply_action, compare_types, parse_actions, short_key

SQL_SUFFIXES = (".sql", ".ddl", ".psql", ".pgsql", ".mysql", ".tsql")

# rule id -> (default level, description). Single catalogue used by the CI gate, the
# history report and the documentation.
RULES = {
    # tables
    "table-removed": ("breaking", "A table was dropped or renamed."),
    "table-added": ("safe", "A new table."),
    "column-removed": ("breaking", "A column was dropped or renamed; readers, writers and mappings that use it fail."),
    "column-added": ("safe", "A new nullable or defaulted column."),
    "column-added-required": ("breaking", "A new NOT NULL column without a default; INSERTs that do not supply it fail."),
    "column-type-narrowed": ("breaking", "Column type narrowed (length, precision, range); values can be truncated or rejected."),
    "column-type-changed": ("breaking", "Column type family changed; conversions and client mappings can fail."),
    "column-type-widened": ("risky", "Column type widened; client type mappings may need updating."),
    "column-now-required": ("breaking", "Column changed from NULL to NOT NULL; writers that omit it fail."),
    "column-now-nullable": ("risky", "Column changed from NOT NULL to NULL; readers may receive NULLs."),
    "column-default-removed": ("risky", "Column default removed; INSERTs relying on it change behaviour or fail."),
    # routines (procedures, functions, views)
    "routine-removed": ("breaking", "A procedure, function or view was dropped or renamed."),
    "routine-added": ("safe", "A new procedure, function or view."),
    "routine-body-changed": ("safe", "Body changed with an unchanged contract; verify behaviour with tests."),
    "routine-unknown": ("risky", "The routine could not be found in either version."),
    "param-removed": ("breaking", "A parameter was removed."),
    "param-renamed": ("breaking", "A parameter was renamed; callers that pass it by name fail."),
    "param-required-added": ("breaking", "A new parameter without a default; every existing caller fails."),
    "param-inserted": ("breaking", "A new optional parameter before existing ones; positional callers shift."),
    "param-appended": ("safe", "A new optional parameter at the end."),
    "param-order-changed": ("breaking", "Existing parameters were reordered; positional callers bind wrong values."),
    "param-type-narrowed": ("breaking", "Parameter type narrowed; values can be truncated or rejected."),
    "param-type-changed": ("breaking", "Parameter type family changed."),
    "param-type-widened": ("risky", "Parameter type widened; typed client code may need updating."),
    "param-default-removed": ("breaking", "A parameter default was removed; callers that omit it fail."),
    "param-default-added": ("safe", "A parameter became optional."),
    "param-default-changed": ("risky", "A default value changed; callers that omit it get different behaviour."),
    "param-output-removed": ("breaking", "A parameter is no longer OUTPUT."),
    "param-output-added": ("risky", "A parameter became OUTPUT."),
    "param-readonly-changed": ("breaking", "READONLY (table-valued parameter) changed."),
    "result-set-count-changed": ("breaking", "The number of result sets changed."),
    "result-column-removed": ("breaking", "A result column was removed or renamed."),
    "result-column-inserted": ("risky", "A result column was added before existing ones; ordinal readers break."),
    "result-column-appended": ("safe", "A result column was added at the end."),
    "result-column-order-changed": ("risky", "Result columns were reordered; ordinal readers break."),
    "result-select-star": ("risky", "The result uses SELECT *, so its shape follows the table."),
    "result-unnamed-column": ("risky", "An unnamed expression column was added."),
    # call sites (application and SQL callers)
    "call-site-unknown-param": ("breaking", "A caller passes a parameter the procedure no longer declares."),
    "call-site-missing-required": ("breaking", "A caller does not pass a parameter that is now required."),
    "call-site-positional-shift": ("breaking", "A positional caller's arguments now bind to different parameters."),
    "call-site-too-many-args": ("breaking", "A positional caller passes more arguments than the procedure accepts."),
    "call-site-unverified": ("risky", "A call was found but its arguments could not be read."),
    "call-site-none-found": ("safe", "No callers were found in the repository."),
    "call-site-ok": ("safe", "A caller is compatible with the new contract."),
    "reference-to-removed": ("breaking", "Application or SQL code still references a removed table, column or routine."),
}

LEVEL_FROM_SEVERITY = {"BREAKING": "breaking", "WARNING": "risky", "INFO": "safe"}


@dataclass
class Change:
    rule: str
    level: str               # breaking | risky | safe
    object: str
    object_kind: str         # table | view | procedure | function
    subject: str
    message: str
    location: str = ""
    evidence: str = "confirmed"   # confirmed | possible

    def to_dict(self):
        return asdict(self)


# --------------------------------------------------------------------------- loading


def natural_key(path: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path)]


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    return data.decode("utf-8-sig", errors="replace")


def git(repo: Path, *args: str, input_bytes: bytes | None = None) -> bytes:
    res = subprocess.run(["git", "-C", str(repo), *args], input=input_bytes, capture_output=True, check=True)
    return res.stdout


def read_sql_files(repo: Path, paths: list[str], rev: str | None = None, exclude: list[str] | None = None) -> dict[str, str]:
    """{repo-relative path: text} for SQL files under paths, from the working tree (rev=None)
    or from a git revision."""
    exclude = exclude or []
    out: dict[str, str] = {}

    def keep(rel: str) -> bool:
        return rel.lower().endswith(SQL_SUFFIXES) and not any(Path(rel).match(e) for e in exclude)

    if rev is None:
        for p in paths:
            base = (repo / p)
            files = [base] if base.is_file() else sorted(base.rglob("*")) if base.is_dir() else []
            for f in files:
                rel = f.relative_to(repo).as_posix()
                if f.is_file() and keep(rel):
                    out[rel] = _decode(f.read_bytes())
        return out
    names = git(repo, "ls-tree", "-r", "--name-only", rev, "--", *paths).decode().splitlines()
    names = [n for n in names if keep(n)]
    if not names:
        return out
    # One git process for all blobs.
    data = git(repo, "cat-file", "--batch", input_bytes="".join(f"{rev}:{n}\n" for n in names).encode())
    pos = 0
    for n in names:
        header_end = data.index(b"\n", pos)
        header = data[pos:header_end].split()
        if len(header) < 3 or header[1] != b"blob":
            pos = header_end + 1
            continue
        size = int(header[2])
        out[n] = _decode(data[header_end + 1: header_end + 1 + size])
        pos = header_end + 1 + size + 1
    return out


def build_contract(files: dict[str, str], dialect: str = "auto") -> Schema:
    """Apply every file's DDL in natural path order onto one schema."""
    sch = Schema()
    if not files:
        return sch
    if dialect == "auto":
        dialect = detect_dialect("\n".join(files.values()))
        dialect = "sqlserver" if dialect == "auto" else dialect
    for name in sorted(files, key=natural_key):
        for a in parse_actions(files[name], dialect):
            apply_action(sch, a)
    return sch


def load_contract(repo: Path, paths: list[str], rev: str | None = None, exclude=None, dialect="auto") -> Schema:
    return build_contract(read_sql_files(repo, paths, rev, exclude), dialect)


def contract_to_dict(sch: Schema) -> dict:
    """Stable JSON form (sorted keys) suitable for committing as a contract lock file."""
    tables = {}
    for t in sorted(sch.tables.values(), key=lambda t: t.name.lower()):
        tables[t.name] = {"columns": [{"name": c.name, "type": c.type, "nullable": c.nullable, "default": c.default}
                                      for c in t.columns.values()]}
    routines = {}
    for r in sorted(sch.routines.values(), key=lambda r: r.name.lower()):
        routines[r.name] = {"kind": r.kind.lower(),
                            "params": [{"name": p.name, "type": p.type, "default": p.default, "output": p.output,
                                        "readonly": p.readonly} for p in r.params],
                            "result_sets": r.result_sets, "body_hash": r.body_hash}
    return {"tables": tables, "routines": routines}


# --------------------------------------------------------------------------- diff


def _by_short(d: dict) -> dict:
    return {short_key(k): v for k, v in d.items()}


def diff_contracts(old: Schema, new: Schema, include_safe: bool = True) -> list[Change]:
    from proc_compat import compare as compare_routine
    changes: list[Change] = []

    def add(rule, obj, kind, subject, message, level=None):
        changes.append(Change(rule, level or RULES[rule][0], obj, kind, subject, message))

    ot, nt = _by_short(old.tables), _by_short(new.tables)
    for k, t in ot.items():
        if k not in nt:
            similar = [n.name for kk, n in nt.items() if kk not in ot and
                       [c.lower() for c in n.columns] == [c.lower() for c in t.columns]]
            add("table-removed", t.name, "table", t.name,
                "Table removed" + (f" (possibly renamed to {similar[0]})" if similar else "") + ".")
    for k, t in nt.items():
        if k not in ot:
            add("table-added", t.name, "table", t.name, "Table added.")
            continue
        o = ot[k]
        oc, nc = o.columns, t.columns
        new_names = [c for c in nc if c not in oc]
        for i, (ck, c) in enumerate(oc.items()):
            if ck not in nc:
                pos_new = list(nc.values())[i] if i < len(nc) else None
                hint = f" (possibly renamed to {pos_new.name})" if pos_new is not None and pos_new.name.lower() in new_names \
                    and compare_types(c.type, pos_new.type)[0] == "same" else ""
                add("column-removed", t.name, "table", c.name, f"Column {c.name} {c.type} removed{hint}.")
                continue
            n = nc[ck]
            verdict, reason = compare_types(c.type, n.type)
            if verdict == "narrow":
                add("column-type-narrowed", t.name, "table", c.name, reason + ".")
            elif verdict == "change":
                add("column-type-changed", t.name, "table", c.name, reason + ".")
            elif verdict == "widen":
                add("column-type-widened", t.name, "table", c.name, reason + ".")
            if c.nullable and not n.nullable:
                add("column-now-required", t.name, "table", c.name, f"{c.name} changed from NULL to NOT NULL.")
            elif not c.nullable and n.nullable:
                add("column-now-nullable", t.name, "table", c.name, f"{c.name} changed from NOT NULL to NULL.")
            if c.default and not n.default:
                add("column-default-removed", t.name, "table", c.name, f"Default {c.default} removed from {c.name}.")
        for ck, c in nc.items():
            if ck in oc:
                continue
            if not c.nullable and not c.default and not c.identity:
                add("column-added-required", t.name, "table", c.name, f"Column {c.name} {c.type} NOT NULL added without a default.")
            else:
                add("column-added", t.name, "table", c.name, f"Column {c.name} {c.type} added.")

    orr, nr = _by_short(old.routines), _by_short(new.routines)
    for k, r in orr.items():
        if k not in nr:
            add("routine-removed", r.name, r.kind.lower(), r.name, f"{r.kind.title()} removed.")
    for k, r in nr.items():
        kind = r.kind.lower()
        if k not in orr:
            add("routine-added", r.name, kind, r.name, f"{r.kind.title()} added.")
            continue
        for issue in compare_routine(orr[k], r, r.name, None):
            if not issue.rule or issue.rule == "routine-unknown":
                continue
            msg = issue.message.replace("Procedure", r.kind.title()) if kind != "procedure" else issue.message
            changes.append(Change(issue.rule, LEVEL_FROM_SEVERITY[issue.severity], r.name, kind, issue.subject, msg))
    if not include_safe:
        changes = [c for c in changes if c.level != "safe"]
    order = {"breaking": 0, "risky": 1, "safe": 2}
    return sorted(changes, key=lambda c: (order[c.level], c.object.lower(), c.rule, c.subject))


# --------------------------------------------------------------------------- references to removed things


def removed_objects(changes: list[Change]) -> tuple[list[str], list[tuple[str, str]]]:
    """(removed tables/routines, [(table, removed column)])"""
    objs = [c.object for c in changes if c.rule in ("table-removed", "routine-removed")]
    cols = [(c.object, c.subject) for c in changes if c.rule == "column-removed"]
    return objs, cols


def references_to_removed(repo: Path, changes: list[Change], exclude=None) -> list[Change]:
    """Callers in the (new) code base that still use something the change removed."""
    from find_dependencies import find_references
    objs, cols = removed_objects(changes)
    if not objs and not cols:
        return []
    refs, _, _ = find_references(repo, objs, [c for _, c in cols], exclude or [])
    out = []
    col_tables = {c.lower(): t for t, c in cols}
    for r in refs:
        if r.kind in ("definition", "sql-drop"):
            continue
        what = "column" if r.object.lower() in col_tables else "object"
        target = f"{col_tables[r.object.lower()]}.{r.object}" if what == "column" else r.object
        out.append(Change("reference-to-removed", "breaking", target, what, r.object,
                          f"{r.kind} still references removed {what} {target}: {r.snippet[:100]}",
                          location=f"{r.file}:{r.line}", evidence=r.confidence))
    return out
