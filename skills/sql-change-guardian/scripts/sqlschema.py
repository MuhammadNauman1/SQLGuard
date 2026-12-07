"""Lightweight, offline SQL structure extraction shared by the Guardian scripts.

This is deliberately *not* a full SQL parser. It recognises the DDL shapes that matter
for change review (tables, columns, constraints, indexes, routines, renames) well enough
to build impact reports, compatibility checks and draft rollback plans. Anything it does
not recognise is reported as ``unrecognised`` so a human reviews it, never silently dropped.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from sql_guard import mask_sql, tokenize, detect_dialect

# --------------------------------------------------------------------------- names


def unquote(name: str) -> str:
    name = name.strip()
    if len(name) >= 2 and name[0] + name[-1] in ("[]", '""', "``"):
        return name[1:-1]
    return name


def split_qualified(name: str) -> tuple[str | None, str]:
    """'[dbo].[usp_X]' -> ('dbo', 'usp_X'); 'usp_X' -> (None, 'usp_X')."""
    parts = [unquote(p) for p in re.findall(r'\[[^\]]+\]|"[^"]+"|`[^`]+`|[^.\s]+', name)]
    if not parts:
        return None, name
    return (parts[-2] if len(parts) > 1 else None), parts[-1]


def key(name: str) -> str:
    """Case-insensitive lookup key; schema kept when present."""
    schema, obj = split_qualified(name)
    return f"{schema.lower()}.{obj.lower()}" if schema else obj.lower()


def short_key(name: str) -> str:
    return split_qualified(name)[1].lower()


# --------------------------------------------------------------------------- types

CHAR_TYPES = {"char", "varchar", "nchar", "nvarchar", "binary", "varbinary", "character", "character varying", "bpchar", "text", "ntext"}
INT_RANK = {"bit": 0, "tinyint": 1, "smallint": 2, "int": 3, "integer": 3, "mediumint": 3, "bigint": 4}
TIME_RANK = {"date": 0, "smalldatetime": 1, "datetime": 2, "datetime2": 3, "timestamp": 3, "datetimeoffset": 4, "timestamptz": 4}


@dataclass
class SqlType:
    raw: str
    base: str
    args: tuple

    @classmethod
    def parse(cls, raw: str) -> "SqlType":
        raw = " ".join(raw.split())
        m = re.match(r"\s*([A-Za-z_][\w ]*?)\s*(?:\(([^)]*)\))?\s*$", raw)
        if not m:
            return cls(raw, raw.lower(), ())
        base = m.group(1).lower().strip()
        args = tuple(a.strip().lower() for a in m.group(2).split(",")) if m.group(2) else ()
        return cls(raw, base, args)

    def length(self):
        if not self.args:
            return None
        a = self.args[0]
        return float("inf") if a == "max" else (int(a) if a.isdigit() else None)


def compare_types(old: str, new: str) -> tuple[str, str]:
    """Return (verdict, reason). verdict: same | widen | narrow | change."""
    o, n = SqlType.parse(old), SqlType.parse(new)
    if o.base == n.base and o.args == n.args:
        return "same", ""
    if o.base in CHAR_TYPES and n.base in CHAR_TYPES:
        unicode_lost = o.base.startswith("n") and not n.base.startswith("n")
        ol, nl = o.length(), n.length()
        if unicode_lost:
            return "narrow", f"{o.raw} -> {n.raw} loses Unicode characters"
        if ol is not None and nl is not None and nl < ol:
            return "narrow", f"{o.raw} -> {n.raw} can truncate values longer than {nl}"
        return "widen", f"{o.raw} -> {n.raw}"
    if o.base in INT_RANK and n.base in INT_RANK:
        if INT_RANK[n.base] < INT_RANK[o.base]:
            return "narrow", f"{o.raw} -> {n.raw} can overflow"
        return "widen", f"{o.raw} -> {n.raw} (client type mapping may change, e.g. int -> long)"
    if o.base in ("decimal", "numeric") and n.base in ("decimal", "numeric"):
        op, os_ = (int(o.args[0]), int(o.args[1]) if len(o.args) > 1 else 0) if o.args else (18, 0)
        np_, ns = (int(n.args[0]), int(n.args[1]) if len(n.args) > 1 else 0) if n.args else (18, 0)
        if ns < os_:
            return "narrow", f"{o.raw} -> {n.raw} rounds away {os_ - ns} decimal place(s)"
        if (np_ - ns) < (op - os_):
            return "narrow", f"{o.raw} -> {n.raw} reduces integer digits and can overflow"
        return "widen", f"{o.raw} -> {n.raw}"
    if o.base in TIME_RANK and n.base in TIME_RANK:
        if TIME_RANK[n.base] < TIME_RANK[o.base]:
            return "narrow", f"{o.raw} -> {n.raw} loses time precision or offset"
        return "widen", f"{o.raw} -> {n.raw}"
    return "change", f"{o.raw} -> {n.raw} changes type family; conversions and client mappings may fail"


# --------------------------------------------------------------------------- model


@dataclass
class Column:
    name: str
    type: str
    nullable: bool = True
    default: str | None = None
    identity: bool = False
    raw: str = ""


@dataclass
class Index:
    name: str
    table: str
    columns: str
    unique: bool = False
    raw: str = ""


@dataclass
class Table:
    name: str
    columns: dict = field(default_factory=dict)       # short key -> Column (insertion order kept)
    constraints: dict = field(default_factory=dict)   # short key -> raw definition
    raw: str = ""


@dataclass
class Param:
    name: str
    type: str
    default: str | None = None
    output: bool = False
    readonly: bool = False
    position: int = 0


@dataclass
class Routine:
    kind: str      # PROCEDURE | FUNCTION | VIEW | TRIGGER
    name: str
    params: list = field(default_factory=list)
    result_sets: list = field(default_factory=list)
    body_hash: str = ""
    raw: str = ""


@dataclass
class Schema:
    tables: dict = field(default_factory=dict)     # key -> Table
    indexes: dict = field(default_factory=dict)    # short key -> Index
    routines: dict = field(default_factory=dict)   # key -> Routine

    def table(self, name: str):
        return self.tables.get(key(name)) or next((t for k, t in self.tables.items() if short_key(k) == short_key(name)), None)

    def routine(self, name: str):
        return self.routines.get(key(name)) or next((r for k, r in self.routines.items() if short_key(k) == short_key(name)), None)


# --------------------------------------------------------------------------- statements

ROUTINE_KINDS = r"PROC(?:EDURE)?|FUNCTION|VIEW|TRIGGER"
START_RE = re.compile(
    r"\b(?:CREATE|ALTER|DROP|TRUNCATE|INSERT|UPDATE|DELETE|MERGE|EXEC(?:UTE)?\s+(?:dbo\.)?sp_rename|RENAME\s+TABLE)\b",
    re.I)


@dataclass
class Statement:
    sql: str
    masked: str
    start: int
    line: int


def _mask_dollar_bodies(masked: str) -> str:
    """Hide PostgreSQL $tag$ bodies from statement splitting (they contain ';')."""
    out = list(masked)
    for m in re.finditer(r"(\$\w*\$)(.*?)\1", masked, re.S):
        for k in range(m.start(2), m.end(2)):
            if out[k] not in "\r\n":
                out[k] = " "
    return "".join(out)


def split_statements(text: str, dialect: str = "auto") -> list[Statement]:
    """Split a script into statements: on ';', on T-SQL 'GO' lines, and at the next
    top-level CREATE/ALTER/DROP/... keyword when semicolons are missing. Routine bodies
    (CREATE PROCEDURE ...) run to the end of their batch or their dollar-quoted body."""
    dialect = detect_dialect(text) if dialect == "auto" else dialect
    masked = mask_sql(text, dialect)
    scan = _mask_dollar_bodies(masked)
    boundaries = set()
    for m in re.finditer(r"^[ \t]*GO[ \t]*(?:\d+)?[ \t]*$", scan, re.I | re.M):
        boundaries.add((m.start(), m.end()))
    stmts = []
    pos, n = 0, len(text)
    go_marks = sorted(boundaries)

    def next_go(p):
        for a, b in go_marks:
            if a >= p:
                return a, b
        return n, n

    while pos < n:
        # skip whitespace and empty separators
        m = re.compile(r"[\s;]*").match(scan, pos)
        pos = m.end()
        if pos >= n:
            break
        ga, gb = next_go(pos)
        if ga == pos:
            pos = gb
            continue
        head = scan[pos:pos + 200]
        is_routine = re.match(rf"\s*(?:CREATE\s+(?:OR\s+(?:ALTER|REPLACE)\s+)?|ALTER\s+)(?:{ROUTINE_KINDS})\b", head, re.I)
        if is_routine and dialect != "postgres" and "$" not in scan[pos:ga]:
            end = ga  # T-SQL routine body runs to the end of the batch
            # MySQL with DELIMITER is out of scope; stop at a lone ';' line end if no GO exists
        else:
            depth, j, end = 0, pos, None
            first = True
            while j < ga:
                ch = scan[j]
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth = max(0, depth - 1)
                elif ch == ";" and depth == 0:
                    end = j
                    break
                elif depth == 0 and not first and (j == 0 or not (scan[j - 1].isalnum() or scan[j - 1] in "_@#.")):
                    sm = START_RE.match(scan, j)
                    if sm and _is_statement_start(scan, j):
                        end = j
                        break
                first = False
                j += 1
            if end is None:
                end = ga
        sql = text[pos:end].strip()
        if sql:
            stmts.append(Statement(sql=sql, masked=masked[pos:pos + len(text[pos:end].rstrip())].strip(), start=pos,
                                   line=text.count("\n", 0, pos) + 1))
        pos = end + 1 if end < n and scan[end:end + 1] == ";" else end
    return stmts


def _is_statement_start(scan: str, j: int) -> bool:
    """A keyword only starts a new statement when it begins a line (after optional indent)
    or follows a closing paren/semicolon; this keeps 'ON DELETE CASCADE' or 'INSERT ... SELECT'
    inside their statement."""
    k = j - 1
    while k >= 0 and scan[k] in " \t":
        k -= 1
    if k < 0 or scan[k] in "\r\n;":
        prev_word = re.search(r"(\w+)\s*$", scan[:j])
        return not (prev_word and prev_word.group(1).upper() in ("ON", "AFTER", "FOR", "INSTEAD", "OF", "THEN"))
    return False


def _depth0_split(s: str, sep: str = ",") -> list[tuple[int, int]]:
    """Split ranges on sep at paren depth 0."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append((start, i))
            start = i + 1
    parts.append((start, len(s)))
    return parts


def _matching_paren(s: str, open_idx: int) -> int:
    depth = 0
    for i in range(open_idx, len(s)):
        if s[i] == "(":
            depth += 1
        elif s[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return len(s)


IDENT = r'(?:\[[^\]]+\]|"[^"]+"|`[^`]+`|[\w@#$]+)'
QNAME = rf"{IDENT}(?:\s*\.\s*{IDENT})*"
# Table-level clauses inside CREATE TABLE (...). Matched on their full shape so that columns
# named Period, Key, Index, Check or Unique are still parsed as columns.
_IDX_NAME = r"(?:[\w`\"\[\]]+\s*)?"
CONSTRAINT_START = re.compile(
    r"\s*(?:CONSTRAINT\s|PRIMARY\s+KEY\b|FOREIGN\s+KEY\b|CHECK\s*\(|EXCLUDE\s|PERIOD\s+FOR\b"
    rf"|UNIQUE\s*(?:KEY\s*|INDEX\s*)?{_IDX_NAME}\(|(?:FULLTEXT\s+|SPATIAL\s+)?(?:INDEX|KEY)\s*{_IDX_NAME}\()", re.I)


def parse_column_def(raw: str, masked: str | None = None) -> Column | None:
    masked = masked if masked is not None else raw
    m = re.match(rf"\s*(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?({IDENT})\s+(.*)$", masked, re.S | re.I)
    if not m:
        return None
    name = unquote(m.group(1))
    rest_m = raw[m.start(2):]
    rest = masked[m.start(2):]
    tm = re.match(r"\s*((?:[A-Za-z_][\w]*)(?:\s+(?:VARYING|PRECISION|WITH(?:OUT)?\s+TIME\s+ZONE))?(?:\s*\([^)]*\))?)", rest, re.I)
    if not tm:
        return None
    col_type = " ".join(tm.group(1).split())
    tail = rest[tm.end():]
    tail_raw = rest_m[tm.end():]
    nullable = not re.search(r"\bNOT\s+NULL\b|\bPRIMARY\s+KEY\b", tail, re.I)
    default = None
    dm = re.search(r"\bDEFAULT\b", tail, re.I)
    if dm:
        after = tail_raw[dm.end():].strip()
        if after.startswith("("):
            default = after[: _matching_paren(after, 0) + 1]
        else:
            default = re.match(r"('(?:[^']|'')*'|[^\s,]+(?:\s*\([^)]*\))?)", after).group(1)
    identity = bool(re.search(r"\bIDENTITY\b|\bAUTO_INCREMENT\b|\bAUTOINCREMENT\b|\bGENERATED\b.*\bIDENTITY\b|\bSERIAL\b", tail + " " + col_type, re.I))
    return Column(name=name, type=col_type, nullable=nullable, default=default, identity=identity,
                  raw=" ".join(raw.split()))


# --------------------------------------------------------------------------- actions


@dataclass
class Action:
    kind: str
    object: str
    line: int = 0
    sql: str = ""
    detail: dict = field(default_factory=dict)


def _sp_rename_args(sql: str):
    args = re.findall(r"N?'((?:[^']|'')*)'", sql)
    return [a.replace("''", "'") for a in args]


def parse_actions(text: str, dialect: str = "auto") -> list[Action]:
    dialect = detect_dialect(text) if dialect == "auto" else dialect
    actions: list[Action] = []
    for st in split_statements(text, dialect):
        actions.extend(_statement_actions(st, dialect))
    return actions


def _statement_actions(st: Statement, dialect: str) -> list[Action]:
    s, m_s = st.sql, st.masked
    up = " ".join(m_s.split()).upper()
    line = st.line
    out: list[Action] = []

    def act(kind, obj, **detail):
        out.append(Action(kind=kind, object=obj, line=line, sql=s, detail=detail))

    m = re.match(rf"\s*CREATE\s+(?:OR\s+(ALTER|REPLACE)\s+)?({ROUTINE_KINDS})\s+({QNAME})", m_s, re.I)
    if m:
        kind = "PROCEDURE" if m.group(2).upper().startswith("PROC") else m.group(2).upper()
        routine = parse_routine(s, m_s, kind, m.group(3))
        act("create_or_alter_routine" if m.group(1) else "create_routine", unquote_q(m.group(3)), routine=routine, routine_kind=kind)
        return out
    m = re.match(rf"\s*ALTER\s+({ROUTINE_KINDS})\s+({QNAME})", m_s, re.I)
    if m:
        kind = "PROCEDURE" if m.group(1).upper().startswith("PROC") else m.group(1).upper()
        act("alter_routine", unquote_q(m.group(2)), routine=parse_routine(s, m_s, kind, m.group(2)), routine_kind=kind)
        return out
    m = re.match(rf"\s*DROP\s+({ROUTINE_KINDS}|MATERIALIZED\s+VIEW)\s+(?:IF\s+EXISTS\s+)?(.+)$", m_s, re.I | re.S)
    if m:
        kind = "PROCEDURE" if m.group(1).upper().startswith("PROC") else " ".join(m.group(1).upper().split())
        for a, b in _depth0_split(m.group(2)):
            name = m.group(2)[a:b].strip().rstrip(";")
            name = re.split(r"\s+(?:CASCADE|RESTRICT)\b", name, flags=re.I)[0].split("(")[0].strip()
            if name:
                act("drop_routine", unquote_q(name), routine_kind=kind)
        return out
    m = re.match(rf"\s*CREATE\s+(?:GLOBAL\s+|LOCAL\s+)?(?:TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?({QNAME})\s*\(", m_s, re.I)
    if m:
        open_idx = m.end() - 1
        close = _matching_paren(m_s, open_idx)
        body_m, body = m_s[open_idx + 1:close], s[open_idx + 1:close]
        table = Table(name=unquote_q(m.group(1)), raw=s)
        for a, b in _depth0_split(body_m):
            item_m, item = body_m[a:b], body[a:b]
            if not item_m.strip():
                continue
            if CONSTRAINT_START.match(item_m):
                cname = re.match(rf"\s*CONSTRAINT\s+({IDENT})", item_m, re.I)
                table.constraints[(unquote(cname.group(1)) if cname else f"<unnamed:{len(table.constraints)}>").lower()] = " ".join(item.split())
            else:
                col = parse_column_def(item, item_m)
                if col:
                    table.columns[col.name.lower()] = col
        act("create_table", table.name, table=table)
        return out
    m = re.match(r"\s*DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(.+)$", m_s, re.I | re.S)
    if m:
        for a, b in _depth0_split(m.group(1)):
            name = re.split(r"\s+(?:CASCADE|RESTRICT)\b", m.group(1)[a:b], flags=re.I)[0].strip().rstrip(";")
            if name:
                act("drop_table", unquote_q(name))
        return out
    m = re.match(rf"\s*TRUNCATE\s+(?:TABLE\s+)?({QNAME})", m_s, re.I)
    if m:
        act("truncate_table", unquote_q(m.group(1)))
        return out
    m = re.match(rf"\s*CREATE\s+(UNIQUE\s+)?(?:(?:NON)?CLUSTERED\s+)?(?:COLUMNSTORE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?({IDENT})\s+ON\s+(?:ONLY\s+)?({QNAME})\s*(?:USING\s+\w+\s*)?\(", m_s, re.I)
    if m:
        open_idx = m.end() - 1
        cols = s[open_idx + 1:_matching_paren(m_s, open_idx)]
        idx = Index(name=unquote(m.group(2)), table=unquote_q(m.group(3)), columns=" ".join(cols.split()), unique=bool(m.group(1)), raw=s)
        act("create_index", idx.name, index=idx)
        return out
    m = re.match(rf"\s*DROP\s+INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+EXISTS\s+)?({QNAME})(?:\s+ON\s+({QNAME}))?", m_s, re.I)
    if m:
        name = m.group(1)
        table = unquote_q(m.group(2)) if m.group(2) else None
        if not table and dialect == "sqlserver" and "." in name:
            table, name = name.rsplit(".", 1)
            table = unquote_q(table)
        act("drop_index", unquote(split_qualified(name)[1]), table=table)
        return out
    if re.match(r"\s*EXEC(?:UTE)?\s+(?:dbo\.)?sp_rename\b", m_s, re.I):
        args = _sp_rename_args(s)
        if len(args) >= 2:
            objtype = (args[2] if len(args) > 2 else "OBJECT").upper()
            if objtype == "COLUMN":
                tbl, col = args[0].rsplit(".", 1)
                act("rename_column", tbl, old=unquote(col), new=unquote(args[1]))
            elif objtype == "INDEX":
                act("rename_index", args[0], new=args[1])
            else:
                act("rename_table", args[0], new=args[1])
        else:
            act("unrecognised", "sp_rename")
        return out
    m = re.match(rf"\s*RENAME\s+TABLE\s+({QNAME})\s+TO\s+({QNAME})", m_s, re.I)
    if m:
        act("rename_table", unquote_q(m.group(1)), new=unquote_q(m.group(2)))
        return out
    m = re.match(rf"\s*ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?({QNAME})\s+(.*)$", m_s, re.I | re.S)
    if m:
        table = unquote_q(m.group(1))
        body_start = m.start(2)
        out.extend(_alter_table_actions(table, s[body_start:], m_s[body_start:], line, s, dialect))
        return out
    m = re.match(r"\s*(INSERT|UPDATE|DELETE|MERGE)\b", m_s, re.I)
    if m:
        tgt = re.match(rf"\s*(?:INSERT\s+(?:INTO\s+)?|UPDATE\s+(?:TOP\s*\([^)]*\)\s*)?|DELETE\s+(?:TOP\s*\([^)]*\)\s*)?(?:FROM\s+)?|MERGE\s+(?:INTO\s+)?)({QNAME})", m_s, re.I)
        act("data_change", unquote_q(tgt.group(1)) if tgt else "?", verb=m.group(1).upper(),
            has_where=bool(re.search(r"\bWHERE\b", m_s, re.I)))
        return out
    if re.match(r"\s*(SET|PRINT|USE|BEGIN|COMMIT|ROLLBACK|DECLARE|IF\s+@@|GRANT|DENY|REVOKE)\b", m_s, re.I):
        if re.match(r"\s*(GRANT|DENY|REVOKE)\b", m_s, re.I):
            act("permission_change", "-")
        return out
    act("unrecognised", up[:60])
    return out


def unquote_q(name: str) -> str:
    schema, obj = split_qualified(name)
    return f"{schema}.{obj}" if schema else obj


def _alter_table_actions(table, body, body_m, line, sql, dialect) -> list[Action]:
    out: list[Action] = []

    def act(kind, **detail):
        out.append(Action(kind=kind, object=table, line=line, sql=sql, detail=detail))

    # PostgreSQL/MySQL allow comma-separated sub-commands; T-SQL allows 'ADD a ..., b ...'.
    pieces = _depth0_split(body_m)
    current_verb = None
    for a, b in pieces:
        p_m, p = body_m[a:b].strip().rstrip(";"), body[a:b].strip().rstrip(";")
        if not p_m:
            continue
        lead = re.match(r"(ADD|DROP|ALTER|MODIFY|CHANGE|RENAME|WITH\s+(?:NO)?CHECK\s+ADD|NOCHECK|CHECK|ENABLE|DISABLE|SET|VALIDATE)\b", p_m, re.I)
        if lead:
            current_verb = lead.group(1).upper()
            if current_verb.startswith("WITH"):
                current_verb, p_m, p = "ADD", p_m[lead.end():].strip(), p[lead.end():].strip()
                p_m, p = "ADD " + p_m, "ADD " + p
        elif current_verb in ("ADD", "DROP COLUMN"):
            p_m, p = f"{current_verb} {p_m}", f"{current_verb} {p}"
        else:
            out.append(Action(kind="unrecognised", object=table, line=line, sql=sql, detail={"clause": p}))
            continue

        mm = re.match(rf"ADD\s+(?:CONSTRAINT\s+({IDENT})\s+)?(PRIMARY\s+KEY|UNIQUE|FOREIGN\s+KEY|CHECK|DEFAULT)\b(.*)$", p_m, re.I | re.S)
        if mm:
            cname = unquote(mm.group(1)) if mm.group(1) else None
            act("add_constraint", name=cname, constraint_type=" ".join(mm.group(2).upper().split()),
                definition=" ".join(p[len("ADD"):].split()), raw_body=p[mm.start(3):].strip())
            continue
        mm = re.match(r"ADD\s+(?:COLUMN\s+)?(.*)$", p_m, re.I | re.S)
        if mm and not re.match(r"ADD\s+(?:INDEX|KEY|PERIOD)\b", p_m, re.I):
            col = parse_column_def(p[mm.start(1):], p_m[mm.start(1):])
            if col:
                act("add_column", column=col)
                current_verb = "ADD"
                continue
        mm = re.match(rf"DROP\s+CONSTRAINT\s+(?:IF\s+EXISTS\s+)?({IDENT})", p_m, re.I)
        if mm:
            act("drop_constraint", name=unquote(mm.group(1)))
            continue
        mm = re.match(r"DROP\s+(?:PRIMARY\s+KEY|FOREIGN\s+KEY\s+(\S+)|INDEX\s+(\S+)|KEY\s+(\S+))", p_m, re.I)
        if mm:
            name = next((g for g in mm.groups() if g), "PRIMARY")
            act("drop_constraint", name=unquote(name))
            continue
        mm = re.match(rf"DROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?({IDENT})", p_m, re.I)
        if mm and mm.group(1).upper() not in ("CONSTRAINT", "INDEX", "KEY", "PRIMARY", "FOREIGN", "CHECK", "PARTITION", "DEFAULT", "PERIOD"):
            act("drop_column", column=unquote(mm.group(1)))
            current_verb = "DROP COLUMN"
            continue
        mm = re.match(rf"(?:ALTER\s+(?:COLUMN\s+)?)({IDENT})\s+(?:SET\s+DATA\s+)?TYPE\s+(.+?)(?:\s+USING\s+.*)?$", p_m, re.I | re.S)
        if mm:
            act("alter_column_type", column=unquote(mm.group(1)), new_type=" ".join(p[mm.start(2):mm.end(2)].split()))
            continue
        mm = re.match(rf"ALTER\s+(?:COLUMN\s+)?({IDENT})\s+(SET|DROP)\s+NOT\s+NULL", p_m, re.I)
        if mm:
            act("set_not_null" if mm.group(2).upper() == "SET" else "drop_not_null", column=unquote(mm.group(1)))
            continue
        mm = re.match(rf"ALTER\s+(?:COLUMN\s+)?({IDENT})\s+SET\s+DEFAULT\s+(.+)$", p_m, re.I | re.S)
        if mm:
            act("set_default", column=unquote(mm.group(1)), default=" ".join(p[mm.start(2):].split()))
            continue
        mm = re.match(rf"ALTER\s+(?:COLUMN\s+)?({IDENT})\s+DROP\s+DEFAULT", p_m, re.I)
        if mm:
            act("drop_default", column=unquote(mm.group(1)))
            continue
        mm = re.match(rf"ALTER\s+COLUMN\s+({IDENT})\s+(.+)$", p_m, re.I | re.S)
        if mm:  # T-SQL: ALTER COLUMN c TYPE [NULL|NOT NULL]
            col = parse_column_def(p[mm.start(1):], p_m[mm.start(1):])
            if col:
                act("alter_column_type", column=col.name, new_type=col.type,
                    nullability=("NOT NULL" if re.search(r"\bNOT\s+NULL\b", p_m, re.I) else ("NULL" if re.search(r"\bNULL\b", p_m[mm.start(2):], re.I) else None)))
                continue
        mm = re.match(r"MODIFY\s+(?:COLUMN\s+)?(.*)$", p_m, re.I | re.S)
        if mm:
            col = parse_column_def(p[mm.start(1):], p_m[mm.start(1):])
            if col:
                act("alter_column_type", column=col.name, new_type=col.type, nullability="NULL" if col.nullable else "NOT NULL")
                continue
        mm = re.match(rf"CHANGE\s+(?:COLUMN\s+)?({IDENT})\s+(.*)$", p_m, re.I | re.S)
        if mm:
            col = parse_column_def(p[mm.start(2):], p_m[mm.start(2):])
            if col:
                if col.name.lower() != unquote(mm.group(1)).lower():
                    act("rename_column", old=unquote(mm.group(1)), new=col.name)
                act("alter_column_type", column=col.name, new_type=col.type, nullability="NULL" if col.nullable else "NOT NULL")
                continue
        mm = re.match(rf"RENAME\s+(?:COLUMN\s+)?({IDENT})\s+TO\s+({IDENT})", p_m, re.I)
        if mm and mm.group(1).upper() != "TO":
            act("rename_column", old=unquote(mm.group(1)), new=unquote(mm.group(2)))
            continue
        mm = re.match(rf"RENAME\s+TO\s+({QNAME})", p_m, re.I)
        if mm:
            out.append(Action(kind="rename_table", object=table, line=line, sql=sql, detail={"new": unquote_q(mm.group(1))}))
            continue
        out.append(Action(kind="unrecognised", object=table, line=line, sql=sql, detail={"clause": p}))
    return out


# --------------------------------------------------------------------------- routines

SELECT_SKIP_PREV = {"INSERT", "INTO", "UNION", "ALL", "EXCEPT", "INTERSECT", "EXISTS", "IN", "AS", "VALUES"}


def parse_routine(sql: str, masked: str, kind: str, name: str) -> Routine:
    r = Routine(kind=kind, name=unquote_q(name), raw=sql)
    hm = re.search(rf"\b(?:{ROUTINE_KINDS})\s+{re.escape(name)}", masked, re.I)
    after = hm.end() if hm else 0
    # Body starts at the first depth-0 AS (T-SQL) / $$ (PG).
    depth, j, body_at = 0, after, None
    while j < len(masked):
        ch = masked[j]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and re.match(r"\bAS\b", masked[j:j + 3], re.I) and (j == 0 or not masked[j - 1].isalnum()):
            body_at = j
            break
        j += 1
    header_m = masked[after:body_at] if body_at else masked[after:]
    header = sql[after:body_at] if body_at else sql[after:]
    if kind in ("PROCEDURE", "FUNCTION"):
        r.params = parse_params(header, header_m)
    body = sql[body_at + 2:] if body_at else ""
    body_m = masked[body_at + 2:] if body_at else ""
    r.body_hash = hashlib.sha1(" ".join(body_m.lower().split()).encode()).hexdigest()[:12] if body_m else ""
    if kind in ("PROCEDURE", "VIEW"):
        r.result_sets = result_sets(body, body_m)
    return r


def parse_params(header: str, header_m: str) -> list[Param]:
    hm = header_m
    # Strip routine options that follow the parameter list.
    opt = re.search(r"\bWITH\s+(?:RECOMPILE|ENCRYPTION|EXECUTE|NATIVE_COMPILATION|SCHEMABINDING|RETURNS)\b|\bRETURNS\b|\bFOR\s+REPLICATION\b", hm, re.I)
    if opt:
        header, hm = header[:opt.start()], hm[:opt.start()]
    hs = hm.strip()
    if hs.startswith("(") and _matching_paren(hm, hm.index("(")) >= len(hm.rstrip()) - 1:
        i = hm.index("(")
        close = _matching_paren(hm, i)
        header, hm = header[i + 1:close], hm[i + 1:close]
    params = []
    for a, b in _depth0_split(hm):
        pm, p = hm[a:b], header[a:b]
        mm = re.match(r"\s*(@\w+)\s+(?:AS\s+)?(.*)$", pm, re.S)
        if not mm:
            continue
        rest_m, rest = pm[mm.start(2):], p[mm.start(2):]
        tm = re.match(r"\s*((?:[\w.\[\]]+)(?:\s*\([^)]*\))?)", rest_m)
        ptype = " ".join(tm.group(1).split()) if tm else ""
        tail_m, tail = rest_m[tm.end():] if tm else rest_m, rest[tm.end():] if tm else rest
        default = None
        dm = re.search(r"=", tail_m)
        if dm:
            val = tail[dm.end():]
            val = re.split(r"\s+\b(?:OUT|OUTPUT|READONLY)\b", val, flags=re.I)[0]
            default = " ".join(val.split()) or None
        params.append(Param(name=mm.group(1), type=ptype, default=default,
                            output=bool(re.search(r"\bOUT(?:PUT)?\b", tail_m, re.I)),
                            readonly=bool(re.search(r"\bREADONLY\b", tail_m, re.I)),
                            position=len(params) + 1))
    return params


def result_sets(body: str, body_m: str) -> list[list[str]]:
    """Heuristic: top-level SELECTs that return rows to the caller (not assignments,
    INSERT..SELECT, SELECT INTO, subqueries, EXISTS or UNION tails)."""
    toks = tokenize(body_m)
    sets = []
    depth = 0
    for i, (t, pos) in enumerate(toks):
        if t == "(":
            depth += 1
            continue
        if t == ")":
            depth = max(0, depth - 1)
            continue
        if t.upper() != "SELECT" or depth != 0:
            continue
        prev = toks[i - 1][0].upper() if i else ""
        if prev in SELECT_SKIP_PREV:
            continue
        # Skip INSERT ... SELECT where INSERT is earlier in the same statement (no ; or keyword between)
        k = i - 1
        insert_ctx = False
        d2 = 0
        while k >= 0:
            tk = toks[k][0].upper()
            if tk == ")":
                d2 += 1
            elif tk == "(":
                d2 -= 1
            elif d2 == 0 and tk in (";", "BEGIN", "END", "AS", "THEN", "ELSE", "GO"):
                break
            elif d2 == 0 and tk in ("INSERT", "INTO"):
                insert_ctx = True
                break
            elif d2 == 0 and tk in ("SELECT", "UPDATE", "DELETE", "SET", "IF", "WHILE", "RETURN", "EXEC", "EXECUTE", "DECLARE"):
                break
            k -= 1
        if insert_ctx:
            continue
        cols, j, d = [], i + 1, 0
        cur_start = None
        items = []
        case_depth = 0
        while j < len(toks):
            tj = toks[j][0]
            uj = tj.upper()
            if uj == "CASE":
                case_depth += 1
            elif uj == "END" and case_depth:
                case_depth -= 1
                if cur_start is None:
                    cur_start = j
                j += 1
                continue
            if case_depth and uj in ("WHEN", "THEN", "ELSE"):
                j += 1
                continue
            if tj == "(":
                d += 1
            elif tj == ")":
                if d == 0:
                    break
                d -= 1
            elif d == 0 and (uj in ("FROM", "INTO", "WHERE", "GROUP", "ORDER", "HAVING", "UNION", "EXCEPT", "INTERSECT", "OPTION", "FOR") or tj == ";" or uj in ("SELECT", "INSERT", "UPDATE", "DELETE", "SET", "IF", "END", "RETURN", "EXEC", "EXECUTE", "DECLARE", "BEGIN", "COMMIT", "ROLLBACK", "THROW", "PRINT", "WHILE", "ELSE")):
                break
            if d == 0 and tj == ",":
                items.append((cur_start, j))
                cur_start = None
            elif cur_start is None:
                cur_start = j
            j += 1
        if cur_start is not None:
            items.append((cur_start, j))
        if j < len(toks) and toks[j][0].upper() == "INTO":
            continue  # SELECT ... INTO #tmp / table
        assignment = False
        for a, b in items:
            words = [toks[x][0] for x in range(a, b)]
            if not words:
                continue
            while words and words[0].upper() in ("DISTINCT", "ALL", "TOP"):
                if words[0].upper() == "TOP":
                    words = words[1:]
                    if words and words[0] == "(":
                        close = words.index(")") if ")" in words else 0
                        words = words[close + 1:]
                    elif words:
                        words = words[1:]
                    if words and words[0].upper() == "PERCENT":
                        words = words[1:]
                    if words[:2] and [w.upper() for w in words[:2]] == ["WITH", "TIES"]:
                        words = words[2:]
                else:
                    words = words[1:]
            if not words:
                continue
            if words[0].startswith("@") and len(words) > 1 and words[1] == "=":
                assignment = True
                break
            cols.append(_column_label(words, body, toks, a, b))
        if assignment or not cols:
            continue
        sets.append(cols)
    return sets


def _column_label(words: list[str], body: str, toks, a: int, b: int) -> str:
    if len(words) >= 3 and words[1] == "=" and not words[0].startswith("@"):
        return unquote(words[0])                       # alias = expr
    up = [w.upper() for w in words]
    if "AS" in up:
        last_as = len(up) - 1 - up[::-1].index("AS")
        if last_as + 1 < len(words):
            label = words[last_as + 1]
            if label.startswith("'"):
                # masked literal: recover the alias text from the original
                start = toks[a + last_as + 1][1]
                return body[start + 1:start + len(label) - 1]
            return unquote(label)
    if words[-1] == "*":
        return "".join(words)
    if len(words) >= 2 and re.match(r"^[\[\"`]?[A-Za-z_][\w]*[\]\"`]?$", words[-1]) and words[-2] not in (".",) \
            and up[-2] not in ("CASE", "WHEN", "THEN", "ELSE", "AND", "OR", "NOT", "IS", "NULL", "+", "-", "*", "/"):
        if words[-2] in (")",) or re.match(r"^[\w\]\"`]+$", words[-2]) and up[-1] not in ("END",):
            if up[-1] != "END":
                return unquote(words[-1])                 # expr alias
    if len(words) >= 3 and words[-2] == ".":
        return unquote(words[-1])                         # t.col
    if len(words) == 1:
        return unquote(words[0])
    return "<expression>"


# --------------------------------------------------------------------------- schema building


def build_schema(text: str, dialect: str = "auto") -> Schema:
    """Apply recognised DDL in order to build a snapshot (useful for 'before' schemas)."""
    sch = Schema()
    for a in parse_actions(text, dialect):
        apply_action(sch, a)
    return sch


def apply_action(sch: Schema, a: Action) -> None:
    k = a.kind
    if k == "create_table":
        sch.tables[key(a.object)] = a.detail["table"]
    elif k == "drop_table":
        t = sch.table(a.object)
        if t:
            sch.tables = {kk: v for kk, v in sch.tables.items() if v is not t}
    elif k in ("create_routine", "create_or_alter_routine", "alter_routine"):
        sch.routines[key(a.object)] = a.detail["routine"]
    elif k == "drop_routine":
        r = sch.routine(a.object)
        if r:
            sch.routines = {kk: v for kk, v in sch.routines.items() if v is not r}
    elif k == "create_index":
        sch.indexes[a.object.lower()] = a.detail["index"]
    elif k == "drop_index":
        sch.indexes.pop(a.object.lower(), None)
    else:
        t = sch.table(a.object)
        if not t:
            return
        t.raw = ""  # the original CREATE TABLE no longer describes the table
        if k == "add_column":
            t.columns[a.detail["column"].name.lower()] = a.detail["column"]
        elif k == "drop_column":
            t.columns.pop(a.detail["column"].lower(), None)
        elif k == "alter_column_type":
            c = t.columns.get(a.detail["column"].lower())
            if c:
                c.type = a.detail["new_type"]
                if a.detail.get("nullability"):
                    c.nullable = a.detail["nullability"] == "NULL"
        elif k == "set_not_null":
            c = t.columns.get(a.detail["column"].lower())
            if c:
                c.nullable = False
        elif k == "drop_not_null":
            c = t.columns.get(a.detail["column"].lower())
            if c:
                c.nullable = True
        elif k == "rename_column":
            c = t.columns.pop(a.detail["old"].lower(), None)
            if c:
                c.name = a.detail["new"]
                t.columns[c.name.lower()] = c
        elif k == "add_constraint" and a.detail.get("name"):
            t.constraints[a.detail["name"].lower()] = a.detail["definition"]
        elif k == "drop_constraint":
            t.constraints.pop(a.detail["name"].lower(), None)
        elif k == "rename_table":
            sch.tables = {kk: v for kk, v in sch.tables.items() if v is not t}
            t.name = a.detail["new"]
            sch.tables[key(t.name)] = t
