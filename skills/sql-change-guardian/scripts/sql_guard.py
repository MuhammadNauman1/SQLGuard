#!/usr/bin/env python3
"""Offline heuristic SQL change scanner. No database access; not a SQL parser.

Comments and string-literal contents are masked before rules run, so commented-out
code is ignored and line numbers stay accurate. Findings are review prompts, not proof.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

EXTENSIONS = {".sql", ".ddl", ".dml", ".psql", ".pgsql", ".mysql", ".tsql"}
DIALECTS = ("auto", "sqlserver", "postgres", "mysql", "sqlite")

IDENT = r'(?:\[[^\]]+\]|"[^"]+"|`[^`]+`|[\w@#$]+)'
QNAME = rf"{IDENT}(?:\s*\.\s*{IDENT})*"


# --------------------------------------------------------------------------- masking

def mask_sql(text: str, dialect: str = "auto", strings: bool = True) -> str:
    """Blank out comments and string-literal contents, preserving length and newlines.

    String delimiters are kept (``'   '``) so rules can still see that a literal exists.
    With ``strings=False`` only comments are blanked (used for reference searches).
    Dollar-quoted PostgreSQL bodies are treated as code so rules still apply inside them.
    """
    out = list(text)
    n = len(text)
    i = 0
    backslash_escapes = dialect == "mysql"

    def blank(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] not in "\r\n":
                out[k] = " "

    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c == "-" and nxt == "-":
            j = text.find("\n", i)
            j = n if j == -1 else j
            blank(i, j)
            i = j
        elif c == "#" and dialect == "mysql":
            j = text.find("\n", i)
            j = n if j == -1 else j
            blank(i, j)
            i = j
        elif c == "/" and nxt == "*":
            depth, j = 1, i + 2
            while j < n and depth:
                if text.startswith("/*", j):
                    depth += 1
                    j += 2
                elif text.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            blank(i, j)
            i = j
        elif c == "'":
            j = i + 1
            while j < n:
                if backslash_escapes and text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "'":
                    if j + 1 < n and text[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            if strings:
                blank(i + 1, j)
            i = j + 1
        elif c in "[\"`":
            close = {"[": "]", '"': '"', "`": "`"}[c]
            j = text.find(close, i + 1)
            i = n if j == -1 else j + 1
        else:
            i += 1
    return "".join(out)


# --------------------------------------------------------------------------- dialect

def detect_dialect(text: str) -> str:
    scores = {
        "sqlserver": len(re.findall(r"^\s*GO\s*$|\bN?VARCHAR\s*\(\s*MAX\s*\)|\bdbo\.|\bNOCOUNT\b|\bsp_\w+|\bIDENTITY\s*\(|\bNVARCHAR\b|\[\w+\]", text, re.I | re.M)),
        "postgres": len(re.findall(r"\$\$|::\w+|\bSERIAL\b|\bCONCURRENTLY\b|\bLANGUAGE\s+plpgsql\b|\bJSONB\b|\bRETURNING\b", text, re.I)),
        "mysql": len(re.findall(r"`\w+`|\bENGINE\s*=|\bAUTO_INCREMENT\b|\bDELIMITER\b|\bUNSIGNED\b", text, re.I)),
        "sqlite": len(re.findall(r"\bPRAGMA\b|\bAUTOINCREMENT\b|\bWITHOUT\s+ROWID\b", text, re.I)),
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "auto"


# --------------------------------------------------------------------------- tokens

TOKEN_RE = re.compile(r"\[[^\]]*\]|\"[^\"]*\"|`[^`]*`|N?'[^']*'|[A-Za-z_@#$][\w@#$]*|\d+(?:\.\d+)?|\|\||[;(),.=+*]|\S")

STOP_WORDS = {
    "SELECT", "INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "ALTER", "DROP", "TRUNCATE",
    "EXEC", "EXECUTE", "SET", "DECLARE", "IF", "ELSE", "BEGIN", "END", "RETURN", "PRINT",
    "COMMIT", "ROLLBACK", "GO", "WHILE", "THROW", "RAISERROR", "GRANT", "DENY", "REVOKE",
}
# Words before UPDATE/DELETE that mean it is not a DML statement (triggers, FK actions,
# grants, cursors, MERGE/UPSERT branches).
NON_DML_PREV = {"ON", "FOR", "AFTER", "BEFORE", "OF", "INSTEAD", "GRANT", "DENY", "REVOKE",
                ",", "THEN", "DO", "KEY", "IF"}


def tokenize(masked: str) -> list[tuple[str, int]]:
    return [(m.group(0), m.start()) for m in TOKEN_RE.finditer(masked)]


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def statement_span(tokens, start: int, allow_first_set: bool):
    """Walk from token index start+1 to the end of the statement at paren depth 0.

    Returns (end_index, words_at_depth_0, saw_set).
    """
    depth = case_depth = 0
    saw_set = False
    words = []
    j = start + 1
    while j < len(tokens):
        tok = tokens[j][0]
        up = tok.upper()
        if tok == "(":
            depth += 1
        elif tok == ")":
            depth = max(0, depth - 1)
        elif depth == 0:
            if tok == ";":
                break
            if up == "CASE":
                case_depth += 1
            elif up == "END" and case_depth:
                case_depth -= 1
            elif up in ("ELSE", "WHEN", "THEN") and case_depth:
                pass
            elif up == "SET" and allow_first_set and not saw_set:
                saw_set = True
            elif up in STOP_WORDS:
                break
            words.append(up)
        j += 1
    return j, words, saw_set


# --------------------------------------------------------------------------- findings

def _finding(path, text, pos, end, severity, rule, message, dialect):
    snippet = " ".join(text[pos:end].split())
    return {
        "file": path,
        "line": line_of(text, pos),
        "severity": severity,
        "rule": rule,
        "message": message,
        "matched_text": snippet[:120],
        "dialect": dialect,
    }


def _dml_target(tokens, i: int) -> str:
    j = i + 1
    while j < len(tokens):
        up = tokens[j][0].upper()
        if up in ("FROM", "ONLY", "PERCENT", "LOW_PRIORITY", "QUICK", "IGNORE"):
            j += 1
        elif up == "TOP":
            j += 1
            if j < len(tokens) and tokens[j][0] == "(":
                while j < len(tokens) and tokens[j][0] != ")":
                    j += 1
            j += 1
        else:
            return tokens[j][0]
    return ""


def check_unscoped_dml(text, masked, tokens, path, dialect):
    findings = []
    for i, (tok, pos) in enumerate(tokens):
        up = tok.upper()
        if up not in ("UPDATE", "DELETE"):
            continue
        prev = tokens[i - 1][0].upper() if i else ""
        nxt = tokens[i + 1][0].upper() if i + 1 < len(tokens) else ""
        if prev in NON_DML_PREV or nxt in ("(", "ON", ",", "OF", "STATISTICS", "CASCADE"):
            continue
        end, words, saw_set = statement_span(tokens, i, allow_first_set=(up == "UPDATE"))
        if up == "UPDATE" and not saw_set:
            continue  # not an UPDATE ... SET statement
        if up == "DELETE" and not words:
            continue
        end_pos = tokens[end - 1][1] + len(tokens[end - 1][0]) if end - 1 > i else pos + len(tok)
        if "WHERE" in words:
            continue
        joined = "JOIN" in words or (up == "DELETE" and "USING" in words)
        target = _dml_target(tokens, i)
        if target.startswith(("#", "@")):
            findings.append(_finding(path, text, pos, end_pos, "LOW",
                                     "unbounded-delete" if up == "DELETE" else "missing-where-update",
                                     f"{up} without WHERE on temp table/table variable {target}. Usually intentional; confirm.", dialect))
            continue
        if up == "DELETE":
            rule = "unbounded-delete"
            if joined:
                sev, msg = "MEDIUM", "DELETE has no WHERE clause; scope relies only on JOIN/USING. Confirm the join limits rows as intended."
            else:
                sev, msg = "HIGH", "DELETE has no WHERE clause and will remove every row in the target. Confirm this is intentional and safely scoped."
        else:
            rule = "missing-where-update"
            if joined:
                sev, msg = "MEDIUM", "UPDATE has no WHERE clause; scope relies only on JOIN. Confirm the join limits rows as intended."
            else:
                sev, msg = "HIGH", "UPDATE has no WHERE clause and will overwrite every row in the target. Confirm this is intentional."
        findings.append(_finding(path, text, pos, end_pos, sev, rule, msg, dialect))
    return findings


DATA_DROP = re.compile(r"\bDROP\s+(TABLE|COLUMN|DATABASE|SCHEMA)\b", re.I)
OBJECT_DROP = re.compile(r"\bDROP\s+(VIEW|PROC(?:EDURE)?|FUNCTION|TRIGGER|INDEX|CONSTRAINT|SEQUENCE|TYPE|SYNONYM|MATERIALIZED\s+VIEW)\b", re.I)
TRUNCATE = re.compile(r"\bTRUNCATE\s+(?:TABLE\s+)?" + QNAME, re.I)
MYSQL_BARE_DROP = re.compile(
    r"\bALTER\s+TABLE\s+" + QNAME + r"[^;]*?\bDROP\s+(?!COLUMN\b|CONSTRAINT\b|INDEX\b|KEY\b|PRIMARY\b|FOREIGN\b|CHECK\b|PARTITION\b|DEFAULT\b|IF\b|PERIOD\b)" + IDENT,
    re.I)


def check_drops(text, masked, path, dialect):
    findings = []
    for m in DATA_DROP.finditer(masked):
        findings.append(_finding(path, text, m.start(), m.end(), "HIGH", "destructive-ddl",
                                 f"DROP {m.group(1).upper()} destroys data. Verify data-loss impact, dependencies, backups, and staged (expand/contract) rollout.", dialect))
    for m in TRUNCATE.finditer(masked):
        findings.append(_finding(path, text, m.start(), m.end(), "HIGH", "destructive-ddl",
                                 "TRUNCATE removes every row and usually bypasses triggers and row-level logging. Confirm intent and recovery plan.", dialect))
    if dialect in ("mysql", "auto"):
        for m in MYSQL_BARE_DROP.finditer(masked):
            findings.append(_finding(path, text, m.start(), m.end(), "HIGH", "destructive-ddl",
                                     "ALTER TABLE ... DROP <column> (MySQL syntax without COLUMN) destroys data. Verify impact and staged rollout.", dialect))
    for m in OBJECT_DROP.finditer(masked):
        findings.append(_finding(path, text, m.start(), m.end(), "MEDIUM", "drop-object",
                                 f"DROP {m.group(1).upper()} can break callers, plans, or constraints. Confirm no remaining dependents; prefer CREATE OR ALTER for redeploys.", dialect))
    return findings


NOT_NULL_SKIP_FIRST = {"CONSTRAINT", "DEFAULT", "MEMBER", "SIGNATURE", "SENSITIVITY", "FILE", "LOG", "FILEGROUP"}


def _is_table_clause(words: list[str]) -> bool:
    """True for ADD CONSTRAINT/PRIMARY KEY/INDEX ... clauses; False for columns named Period, Key, Check..."""
    w0, w1 = words[0], words[1] if len(words) > 1 else ""
    if w0 in NOT_NULL_SKIP_FIRST:
        return True
    if (w0, w1) in (("PRIMARY", "KEY"), ("FOREIGN", "KEY"), ("PERIOD", "FOR")):
        return True
    if w0 == "CHECK" and w1 == "(":
        return True
    if w0 in ("UNIQUE", "INDEX", "KEY", "FULLTEXT", "SPATIAL"):
        return "(" in words[1:4]
    return False


def check_not_null_additions(text, masked, tokens, path, dialect):
    findings = []
    for i, (tok, pos) in enumerate(tokens):
        if tok.upper() != "ADD":
            continue
        # Collect clause tokens until ; or a depth-0 statement keyword / next ALTER|ADD|DROP.
        defs, cur, depth = [], [], 0
        j = i + 1
        while j < len(tokens):
            t, up = tokens[j][0], tokens[j][0].upper()
            if t == "(":
                depth += 1
            elif t == ")":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and (t == ";" or up in STOP_WORDS or up in ("ADD",)):
                break
            if depth == 0 and t == ",":
                defs.append(cur)
                cur = []
            else:
                cur.append(tokens[j])
            j += 1
        defs.append(cur)
        for d in defs:
            words = [t.upper() for t, _ in d]
            while words and words[0] in ("COLUMN",):
                words, d = words[1:], d[1:]
            if words[:3] == ["IF", "NOT", "EXISTS"]:
                words, d = words[3:], d[3:]
            if len(words) < 2 or words[0] == "(" or _is_table_clause(words):
                continue
            has_nn = any(words[k] == "NOT" and words[k + 1] == "NULL" for k in range(len(words) - 1))
            if not has_nn:
                continue
            start = d[0][1]
            end = d[-1][1] + len(d[-1][0])
            if "DEFAULT" in words:
                msg = ("Adding a NOT NULL column with a DEFAULT may be metadata-only or a full table rewrite "
                       "depending on engine/version. Verify lock duration on production-sized data.")
            else:
                msg = ("Adding a NOT NULL column without a DEFAULT fails on any non-empty table in most engines. "
                       "Add nullable, backfill, then enforce NOT NULL.")
            findings.append(_finding(path, text, start, end, "MEDIUM", "not-null-addition", msg, dialect))
    return findings


TYPE_ALTER_TSQL = re.compile(r"\bALTER\s+COLUMN\s+" + IDENT + r"\s+(?!SET\b|DROP\b|ADD\b|TYPE\b|RESTART\b)" + IDENT, re.I)
TYPE_ALTER_PG = re.compile(r"\bALTER\s+(?:COLUMN\s+)?" + IDENT + r"\s+(?:SET\s+DATA\s+)?TYPE\b", re.I)
TYPE_ALTER_MYSQL = re.compile(r"\b(?:MODIFY|CHANGE)\s+(?:COLUMN\s+)?" + IDENT, re.I)
SET_NOT_NULL = re.compile(r"\bALTER\s+(?:COLUMN\s+)?" + IDENT + r"\s+SET\s+NOT\s+NULL\b", re.I)
RENAME = re.compile(r"\bRENAME\s+(?:COLUMN\s+)?" + IDENT + r"\s+TO\b|\bRENAME\s+TO\b|\bsp_rename\b", re.I)


def check_alterations(text, masked, path, dialect):
    findings = []
    seen = set()

    def add(m, sev, rule, msg):
        key = (m.start(), rule)
        if key not in seen:
            seen.add(key)
            findings.append(_finding(path, text, m.start(), m.end(), sev, rule, msg, dialect))

    type_msg = ("Column type change may rewrite the table, truncate or convert values, and take long locks. "
                "Profile existing data and assess engine/version behaviour.")
    for m in TYPE_ALTER_PG.finditer(masked):
        add(m, "MEDIUM", "type-alteration", type_msg)
    for m in TYPE_ALTER_TSQL.finditer(masked):
        if not any(abs(m.start() - s) < 3 for s, _ in seen):
            add(m, "MEDIUM", "type-alteration", type_msg)
    if dialect in ("mysql", "auto"):
        for m in TYPE_ALTER_MYSQL.finditer(masked):
            add(m, "MEDIUM", "type-alteration", type_msg)
    for m in SET_NOT_NULL.finditer(masked):
        add(m, "MEDIUM", "not-null-enforcement",
            "SET NOT NULL scans the whole table under a strong lock and fails if NULLs remain. Backfill and validate first.")
    for m in RENAME.finditer(masked):
        add(m, "MEDIUM", "rename",
            "Renames break every caller, view, ORM mapping, and report using the old name. Prefer expand/contract across releases.")
    return findings


SELECT_STAR = re.compile(
    r"\bSELECT\s+(?:DISTINCT\s+|ALL\s+)?(?:TOP\s*\(?\s*\w+\s*\)?\s+(?:PERCENT\s+)?(?:WITH\s+TIES\s+)?)?(?:" + IDENT + r"\s*\.\s*)?\*(?![\w])",
    re.I)


def check_select_star(text, masked, path, dialect):
    findings = []
    for m in SELECT_STAR.finditer(masked):
        before = masked[max(0, m.start() - 40):m.start()]
        if re.search(r"\bEXISTS\s*\(\s*$", before, re.I):
            continue  # SELECT * inside EXISTS() does not define a result contract
        findings.append(_finding(path, text, m.start(), m.end(), "MEDIUM", "select-star",
                                 "SELECT * makes the result contract depend on table shape; added/reordered columns can break callers. Prefer explicit columns.", dialect))
    return findings


NOLOCK = re.compile(r"\bWITH\s*\(\s*(?:NOLOCK|READUNCOMMITTED)\s*\)|\(\s*NOLOCK\s*\)|\bISOLATION\s+LEVEL\s+READ\s+UNCOMMITTED\b", re.I)


def check_nolock(text, masked, path, dialect):
    if dialect not in ("sqlserver", "auto", "mysql"):
        return []
    return [_finding(path, text, m.start(), m.end(), "MEDIUM", "nolock-hint",
                     "Read-uncommitted reads can return dirty, missing, or duplicated rows. Confirm consistency requirements.", dialect)
            for m in NOLOCK.finditer(masked)]


LIT = r"N?'[^']*'"
CONCAT_OP = r"(?:\+|\|\|)"
EXEC_VAR = re.compile(
    r"\bEXEC(?:UTE)?\s*\(\s*(@\w+)\s*\)"
    r"|\bsp_executesql\s+(?:@stmt\s*=\s*)?(@\w+)"
    r"|\bPREPARE\s+\w+\s+FROM\s+(@\w+)"
    r"|\bEXECUTE\s+(?!IMMEDIATE\b|format\b|PROCEDURE\b|FUNCTION\b|AS\b)([A-Za-z_]\w*)\s*(?:;|INTO\b|USING\b|$)",
    re.I | re.M)
DIRECT_EXEC_CONCAT = re.compile(
    r"\bEXEC(?:UTE)?(?:\s+IMMEDIATE)?\s*\(?\s*(?:" + LIT + r"\s*" + CONCAT_OP + r"|[@\w]+\s*" + CONCAT_OP + r"\s*" + LIT + r")",
    re.I)
PG_FORMAT_S = re.compile(r"\bformat\s*\(\s*'[^']*%s", re.I)


def _raw_vars_in_concat(seg: str, exclude: str) -> list[str]:
    """Variables concatenated directly (not wrapped in QUOTENAME/quote_* functions)."""
    found = []
    for m in re.finditer(r"(?<![\w(])(@\w+|[A-Za-z_]\w*)\b(?=\s*" + CONCAT_OP + r")|" + CONCAT_OP + r"\s*(@\w+|[A-Za-z_]\w*)\b(?!\s*\()", seg):
        name = m.group(1) or m.group(2)
        if name.lower() == exclude.lower() or name.upper() in ("N", "AND", "OR", "NULL"):
            continue
        found.append(name)
    return found


def _raw_vars_in_concat_fn(seg: str, exclude: str) -> list[str]:
    """Bare variables passed to CONCAT()/CONCAT_WS() (not wrapped in QUOTE/QUOTENAME/quote_*)."""
    found = []
    for m in re.finditer(r"\bCONCAT(?:_WS)?\s*\(", seg, re.I):
        depth, start, args = 1, m.end(), []
        k = start
        while k < len(seg) and depth:
            ch = seg[k]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    args.append(seg[start:k])
            elif ch == "," and depth == 1:
                args.append(seg[start:k])
                start = k + 1
            k += 1
        for a in args:
            a = a.strip()
            if re.fullmatch(r"@?\w+", a) and a.lower() != exclude.lower() and not a.upper() in ("NULL",):
                found.append(a)
    return found


def check_dynamic_sql(text, masked, path, dialect):
    findings = []
    has_literal_concat = re.compile(LIT + r"\s*" + CONCAT_OP + r"|" + CONCAT_OP + r"\s*" + LIT)
    executed = set()
    for m in EXEC_VAR.finditer(masked):
        var = next(g for g in m.groups() if g)
        executed.add(var.lower())
    for var in executed:
        assign = re.compile(r"(?:\bSET|\bSELECT)\s+" + re.escape(var) + r"\s*\+?=|(?<![@\w])" + re.escape(var) + r"\s*:=", re.I)
        for m in assign.finditer(masked):
            # Segment: to the next ';' or a new line starting with a statement keyword.
            rest = masked[m.end():]
            stop = re.search(r";|\n\s*(?:" + "|".join(sorted(STOP_WORDS)) + r")\b", rest, re.I)
            seg = rest[: stop.start() if stop else len(rest)]
            if not has_literal_concat.search(seg) and not re.search(r"\bCONCAT\s*\(", seg, re.I):
                continue
            raw = _raw_vars_in_concat(seg, var) + _raw_vars_in_concat_fn(seg, var)
            end = m.end() + len(seg)
            if raw:
                findings.append(_finding(path, text, m.start(), end, "HIGH", "dynamic-sql-concatenation",
                                         f"Dynamic SQL in {var} is built by concatenating {', '.join(sorted(set(raw)))} and then executed. "
                                         "Pass values as parameters (sp_executesql / USING / EXECUTE ... USING) and allowlist or QUOTENAME identifiers.", dialect))
            else:
                findings.append(_finding(path, text, m.start(), end, "LOW", "dynamic-sql-concatenation",
                                         f"Dynamic SQL in {var} is assembled by concatenation (identifiers appear quoted). Verify every concatenated part is allowlisted.", dialect))
    for m in DIRECT_EXEC_CONCAT.finditer(masked):
        findings.append(_finding(path, text, m.start(), m.end() + 40, "HIGH", "dynamic-sql-concatenation",
                                 "EXEC/EXECUTE runs a string built by concatenation. Bind values as parameters and allowlist identifiers.", dialect))
    for m in PG_FORMAT_S.finditer(text):
        if masked[m.start()] == " ":
            continue  # inside a comment
        findings.append(_finding(path, text, m.start(), m.end(), "MEDIUM", "dynamic-sql-concatenation",
                                 "format() with %s inserts values unquoted. Use %L for literals and %I for identifiers, or EXECUTE ... USING.", dialect))
    return findings


DDL = re.compile(r"\b(?:CREATE|ALTER|DROP|TRUNCATE|RENAME)\s+(?:TABLE|INDEX|UNIQUE\s+INDEX|DATABASE|SCHEMA|VIEW)\b", re.I)


def check_dialect_specific(text, masked, path, dialect):
    findings = []
    if dialect == "mysql":
        ddl = list(DDL.finditer(masked))
        if ddl:
            m = ddl[0]
            findings.append(_finding(path, text, m.start(), m.end(), "LOW", "implicit-commit-ddl",
                                     f"MySQL/MariaDB DDL commits implicitly and cannot be rolled back ({len(ddl)} DDL statement(s) in this file). "
                                     "A failure part-way leaves earlier statements applied.", dialect))
    if dialect == "postgres":
        for m in re.finditer(r"\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+(?!CONCURRENTLY\b)", masked, re.I):
            findings.append(_finding(path, text, m.start(), m.end(), "MEDIUM", "blocking-index-build",
                                     "CREATE INDEX without CONCURRENTLY blocks writes for the whole build. Consider CONCURRENTLY (outside a transaction block).", dialect))
    if dialect == "sqlserver":
        for m in re.finditer(r"\bCREATE\s+(?:UNIQUE\s+)?(?:(?:NON)?CLUSTERED\s+)?INDEX\b[^;]*", masked, re.I):
            stmt = re.split(r"^\s*GO\s*$", m.group(0), flags=re.I | re.M)[0]
            if not re.search(r"\bONLINE\s*=\s*ON\b", stmt, re.I):
                findings.append(_finding(path, text, m.start(), m.start() + 40, "LOW", "blocking-index-build",
                                         "Index build without ONLINE = ON can block the table. Check edition support and the deployment window.", dialect))
    return findings


SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


def scan_text(text: str, path: str = "<input>", dialect: str = "auto") -> list[dict]:
    effective = detect_dialect(text) if dialect == "auto" else dialect
    masked = mask_sql(text, effective)
    tokens = tokenize(masked)
    findings = []
    findings += check_drops(text, masked, path, effective)
    findings += check_unscoped_dml(text, masked, tokens, path, effective)
    findings += check_dynamic_sql(text, masked, path, effective)
    findings += check_not_null_additions(text, masked, tokens, path, effective)
    findings += check_alterations(text, masked, path, effective)
    findings += check_select_star(text, masked, path, effective)
    findings += check_nolock(text, masked, path, effective)
    findings += check_dialect_specific(text, masked, path, effective)
    findings.sort(key=lambda f: (f["line"], SEVERITY_ORDER[f["severity"]], f["rule"]))
    return findings


# --------------------------------------------------------------------------- IO / CLI

def read_sql(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    head = data[:4000]
    if head and head.count(b"\x00") > len(head) // 4:
        # UTF-16 without BOM (some SSMS / PowerShell exports)
        return data.decode("utf-16-le" if head[1:2] == b"\x00" else "utf-16-be")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        print(f"warning: {path} is not UTF-8; decoded as cp1252", file=sys.stderr)
        return data.decode("cp1252", errors="replace")


def iter_sql_files(paths: list[Path], errors: list[str]):
    for path in paths:
        if path.is_file():
            yield path  # explicitly named files are always scanned
        elif path.is_dir():
            yield from (p for p in sorted(path.rglob("*")) if p.is_file() and p.suffix.lower() in EXTENSIONS)
        else:
            errors.append(f"{path}: no such file or directory")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", type=Path, help="SQL files or directories")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--dialect", choices=DIALECTS, default="auto",
                        help="Target dialect. 'auto' guesses per file from syntax; dialect-specific rules only run when the dialect is known.")
    parser.add_argument("--sqlglot", action="store_true", help="Also parse each file with SQLGlot if it is installed (optional)")
    parser.add_argument("--sqlfluff", action="store_true",
                        help="Also lint with SQLFluff if installed; uses the repository's SQLFluff config when present (optional)")
    parser.add_argument("--require-tools", action="store_true", help="Exit 2 if a requested optional tool is not installed")
    args = parser.parse_args(argv)

    tools = {}
    if args.sqlglot or args.sqlfluff:
        from external_checks import sqlfluff_findings, sqlglot_findings, tool_status
        status = tool_status()
        tools = {t: status[t] for t, on in (("sqlglot", args.sqlglot), ("sqlfluff", args.sqlfluff)) if on}

    findings, errors = [], []
    scanned = 0
    for path in iter_sql_files(args.paths, errors):
        try:
            content = read_sql(path)
        except (OSError, UnicodeError) as exc:
            errors.append(f"{path}: cannot read: {exc}")
            continue
        scanned += 1
        file_findings = scan_text(content, str(path), args.dialect)
        findings.extend(file_findings)
        if tools:
            effective = file_findings[0]["dialect"] if file_findings else (detect_dialect(content) if args.dialect == "auto" else args.dialect)
            if args.sqlglot:
                findings.extend(sqlglot_findings(content, str(path), effective) or [])
            if args.sqlfluff:
                findings.extend(sqlfluff_findings(content, str(path), effective) or [])

    missing = [t for t, st in tools.items() if st == "not installed"]
    if missing and args.require_tools:
        errors.append(f"requested tool(s) not installed: {', '.join(missing)} (pip install {' '.join(missing)})")

    if args.format == "json":
        print(json.dumps({"scanned_files": scanned, "finding_count": len(findings),
                          "findings": findings, "errors": errors, "tools": tools}, indent=2))
    else:
        print(f"Scanned {scanned} SQL file(s); {len(findings)} heuristic finding(s).")
        for item in findings:
            print(f"{item['file']}:{item['line']}: {item['severity']} [{item['rule']}] {item['message']}")
        for t, st in tools.items():
            print(f"{t}: {st}" + (" - skipped" if st == "not installed" else ""))
        if not tools:
            print("Note: heuristic scan only; no SQL parsing, database connection, or execution performed.")
        else:
            print("Note: no database connection or execution performed.")
    for err in errors:
        print(f"error: {err}", file=sys.stderr)

    if errors:
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # never crash on a console that cannot show a character
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(errors="replace")
    raise SystemExit(main())
