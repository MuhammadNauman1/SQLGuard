#!/usr/bin/env python3
"""Find application and database references to SQL objects across a repository.

Recognises stored-procedure calls, raw SQL, ORM mappings and query builders in C#/.NET
(ADO.NET, Dapper, EF Core, EF6), Java/Kotlin (JDBC, Spring JdbcTemplate/SimpleJdbcCall,
JPA/Hibernate, MyBatis), Node.js/TypeScript (mssql/tedious, Knex, Sequelize, TypeORM,
Prisma), Python (DB-API, pyodbc, SQLAlchemy, Django) and SQL scripts.

Offline text analysis only: it never connects to a database. A missing reference is not
proof that no caller exists (dynamic SQL, other repositories, reports, jobs).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

LANGUAGES = {
    ".cs": "csharp", ".vb": "vbnet", ".cshtml": "csharp", ".razor": "csharp",
    ".java": "java", ".kt": "kotlin", ".scala": "scala",
    ".js": "node", ".jsx": "node", ".ts": "node", ".tsx": "node", ".mjs": "node", ".cjs": "node",
    ".py": "python",
    ".sql": "sql", ".ddl": "sql", ".dml": "sql", ".psql": "sql", ".pgsql": "sql", ".mysql": "sql", ".tsql": "sql",
    ".prisma": "prisma",
    ".xml": "xml", ".config": "config", ".json": "config", ".yml": "config", ".yaml": "config",
    ".properties": "config", ".ini": "config", ".toml": "config", ".rdl": "report", ".dtsx": "etl",
}
SKIP_DIRS = {".git", "node_modules", "bin", "obj", "dist", "build", "target", ".venv", "venv", "env",
             "__pycache__", ".idea", ".vs", ".vscode", "packages", "vendor", "coverage", ".next", ".gradle",
             ".mypy_cache", ".pytest_cache", "wwwroot/lib"}
MAX_BYTES = 2_000_000
# Project manifests and lock files name packages, not database objects.
MANIFESTS = {"package.json", "package-lock.json", "npm-shrinkwrap.json", "pom.xml", "composer.json", "composer.lock",
             "pyproject.toml", "poetry.lock", "Pipfile.lock", "packages.lock.json", "global.json", "tsconfig.json",
             "angular.json", "yarn.lock", "pnpm-lock.yaml", "launchSettings.json",
             "sqlguard.json"}  # this tool's own config (waivers name objects)
CODE_LANGS = {"csharp", "vbnet", "java", "kotlin", "scala", "node", "python"}

STRING_RE = re.compile(r'@"(?:[^"]|"")*"|\$@?"(?:[^"\\]|\\.)*"|"""[\s\S]*?"""|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\]|\\.)*`|[fF]"(?:[^"\\\n]|\\.)*"')
SQL_WORDS = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|MERGE|EXEC|EXECUTE|CALL|FROM|JOIN|INTO|WHERE)\b", re.I)

# (kind, confidence, pattern) evaluated against the hit line plus a small window.
CONTEXT_RULES = {
    "csharp": [
        ("procedure-call", r"CommandType\s*\.\s*StoredProcedure|commandType\s*:\s*CommandType\.StoredProcedure"),
        ("orm-mapping", r"\bToTable\s*\(|\[Table\s*\(|\bToView\s*\(|\bToFunction\s*\(|\b(?:Insert|Update|Delete)UsingStoredProcedure\s*\(|\bMapToStoredProcedures\b|\bHasColumnName\s*\(|\[Column\s*\("),
        ("orm-raw-sql", r"\b(?:FromSqlRaw|FromSqlInterpolated|FromSql|ExecuteSqlRaw(?:Async)?|ExecuteSqlInterpolated(?:Async)?|ExecuteSql(?:Async)?|SqlQuery(?:Raw)?|SqlQuery)\s*[<(]"),
        ("raw-sql", r"\b(?:Query|QueryAsync|QueryFirst\w*|QuerySingle\w*|QueryMultiple\w*|Execute|ExecuteAsync|ExecuteScalar\w*|ExecuteReader\w*)\s*[<(]|new\s+SqlCommand\s*\(|\.CommandText\s*="),
    ],
    "vbnet": [
        ("procedure-call", r"CommandType\.StoredProcedure"),
        ("raw-sql", r"New\s+SqlCommand\s*\(|\.CommandText\s*="),
    ],
    "java": [
        ("procedure-call", r"\bprepareCall\s*\(|\{\s*\??=?\s*call\s|\bwithProcedureName\s*\(|\bwithFunctionName\s*\(|@Procedure\s*\(|@NamedStoredProcedureQuery|\bcreateStoredProcedureQuery\s*\(|procedureName\s*="),
        ("orm-mapping", r"@Table\s*\(|@Entity\s*\(|@Column\s*\(|@SecondaryTable|@JoinTable"),
        ("raw-sql", r"\bjdbcTemplate\b|\bJdbcTemplate\b|\bprepareStatement\s*\(|\bcreateNativeQuery\s*\(|nativeQuery\s*=\s*true|@Query\s*\(|\bexecuteQuery\s*\(|\bexecuteUpdate\s*\(|\bNamedParameterJdbcTemplate\b|\bjdbcClient\b"),
    ],
    "node": [
        ("procedure-call", r"\.execute\s*\(\s*['\"`]|\bcallProcedure\s*\(|\bCALL\s+"),
        ("orm-mapping", r"\btableName\s*:|\.define\s*\(\s*['\"`]|@Entity\s*\(|@ViewEntity\s*\(|@Column\s*\(\s*\{?\s*name|\bfield\s*:\s*['\"`]"),
        ("query-builder", r"\bknex\s*\(\s*['\"`]|\.(?:from|table|into|join|leftJoin|innerJoin|withSchema)\s*\(\s*['\"`]|\bdb\s*\(\s*['\"`]"),
        ("raw-sql", r"\.query\s*\(|\.raw\s*\(|\$queryRaw|\$executeRaw|\bsql\s*`|\.request\s*\(\s*\)|\bQueryTypes\b"),
    ],
    "python": [
        ("procedure-call", r"\bcallproc\s*\(|\{\s*\??=?\s*call\s"),
        ("orm-mapping", r"__tablename__\s*=|\bTable\s*\(\s*['\"]|\bdb_table\s*=|\bdb_column\s*=|\bColumn\s*\(\s*['\"]|\bschema\s*=|\bmapped_column\s*\(\s*['\"]"),
        ("raw-sql", r"\.execute\s*\(|\.executemany\s*\(|\btext\s*\(|\bread_sql\w*\s*\(|\.raw\s*\(|\bRawSQL\s*\(|\.extra\s*\("),
    ],
    "prisma": [
        ("orm-mapping", r"@@map\s*\(|@map\s*\("),
    ],
    "xml": [
        ("procedure-call", r"statementType\s*=\s*\"CALLABLE\"|\{\s*call\s"),
        ("raw-sql", r"<(?:select|insert|update|delete|sql)\b"),
    ],
}
CONTEXT_RULES["kotlin"] = CONTEXT_RULES["scala"] = CONTEXT_RULES["java"]

SQL_CONTEXT = [
    ("definition", r"\b(?:CREATE|ALTER)\s+(?:OR\s+(?:ALTER|REPLACE)\s+)?(?:TABLE|VIEW|PROC(?:EDURE)?|FUNCTION|TRIGGER|SYNONYM|TYPE|SEQUENCE)\s+{name}"),
    ("sql-drop", r"\bDROP\s+\w+\s+(?:IF\s+EXISTS\s+)?{name}"),
    ("sql-exec", r"\b(?:EXEC(?:UTE)?|CALL)\s+(?:@\w+\s*=\s*)?{name}"),
    ("foreign-key", r"\bREFERENCES\s+{name}"),
    ("sql-reference", r"\b(?:FROM|JOIN|INTO|UPDATE|MERGE|USING|TABLE|APPLY)\s+{name}"),
]

# Dynamic call sites: the object name is not a literal, so static search cannot link them.
DYNAMIC_PATTERNS = {
    "csharp": r"(?:new\s+SqlCommand\s*\(|\.CommandText\s*=|(?:Query|Execute)\w*(?:<[^>]*>)?\s*\()\s*(?:\$\"[^\"]*\{|[A-Za-z_][\w.]*\s*(?:[,+)]|$))",
    "java": r"\b(?:prepareCall|withProcedureName|createStoredProcedureQuery|createNativeQuery)\s*\(\s*(?!\")[A-Za-z_]",
    "node": r"\.execute\s*\(\s*(?![\'\"`])[A-Za-z_]|\.query\s*\(\s*`[^`]*\$\{",
    "python": r"\bcallproc\s*\(\s*(?![\'\"])[A-Za-z_]|\.execute\s*\(\s*f[\'\"]|\.execute\s*\(\s*[\'\"][^\'\"]*[\'\"]\s*(?:%|\+|\.format)",
}


@dataclass
class Reference:
    object: str
    file: str
    line: int
    language: str
    kind: str
    confidence: str
    snippet: str
    enclosing: str | None = None
    binding: str = "unknown"            # named | positional | mixed | unknown
    named_args: list = field(default_factory=list)
    positional_args: int | None = None


def name_pattern(name: str) -> str:
    """Regex matching the object with optional schema qualification and quoting."""
    from sqlschema import split_qualified
    schema, obj = split_qualified(name)
    obj_re = rf"[\[\"`]?{re.escape(obj)}[\]\"`]?"
    if schema:
        prefix = rf"(?:(?:[\[\"`]?\w+[\]\"`]?\.)?[\[\"`]?{re.escape(schema)}[\]\"`]?\.)?"
    else:
        prefix = r"(?:(?:[\[\"`]?\w+[\]\"`]?\.){0,2})"
    return rf"(?<![\w$@#-]){prefix}{obj_re}(?![\w$#-])"  # '-' never appears in an unquoted identifier


def iter_files(repo: Path, exclude: list[str]):
    for root, dirs, files in os.walk(repo):
        rel_root = Path(root).relative_to(repo).as_posix()
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and f"{rel_root}/{d}".lstrip("./") not in SKIP_DIRS
                         and not any(Path(rel_root, d).match(e) for e in exclude))
        for f in sorted(files):
            p = Path(root, f)
            lang = LANGUAGES.get(p.suffix.lower())
            if not lang or f in MANIFESTS or any(p.relative_to(repo).match(e) for e in exclude):
                continue
            try:
                if p.stat().st_size > MAX_BYTES:
                    continue
            except OSError:
                continue
            yield p, lang


def read_text(p: Path) -> str | None:
    try:
        data = p.read_bytes()
    except OSError:
        return None
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\x00" in data[:2000]:
        return None
    return data.decode("utf-8-sig", errors="replace")


def _in_string(line: str, start: int) -> str | None:
    for m in STRING_RE.finditer(line):
        if m.start() <= start < m.end():
            return m.group(0)
    return None


def _enclosing_sql_object(lines: list[str], idx: int) -> str | None:
    pat = re.compile(r"\b(?:CREATE|ALTER)\s+(?:OR\s+(?:ALTER|REPLACE)\s+)?(?:PROC(?:EDURE)?|VIEW|FUNCTION|TRIGGER)\s+([\w.\[\]\"`]+)", re.I)
    for k in range(idx, -1, -1):
        m = pat.search(lines[k])
        if m:
            return m.group(1)
        if re.match(r"^\s*GO\s*$", lines[k], re.I) and k != idx:
            return None
    return None


def _sql_args(sql_tail: str):
    """Parse 'EXEC proc <args>' argument list -> (binding, named, positional_count)."""
    sql_tail = sql_tail.split(";")[0]
    sql_tail = re.split(r"\n\s*(?:GO|SELECT|INSERT|UPDATE|DELETE|EXEC|SET|IF|END|RETURN)\b", sql_tail, flags=re.I)[0]
    if not sql_tail.strip():
        return "positional", [], 0
    args, depth, cur = [], 0, ""
    for ch in sql_tail:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            args.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        args.append(cur)
    named = [re.match(r"\s*(@\w+)\s*=", a).group(1) for a in args if re.match(r"\s*@\w+\s*=", a)]
    positional = len(args) - len(named)
    binding = "named" if named and not positional else "positional" if positional and not named else "mixed" if args else "positional"
    return binding, named, positional


METHOD_BOUNDARY = re.compile(r"^\s*(?:public|private|protected|internal|static|async|def|function|export)\b.*[({]\s*$|^\s*(?:public|private|protected|internal)\b|^\s*(?:async\s+)?(?:def|class|function)\s|^\s*@\w+")
TERMINAL_CALL = re.compile(r"\b(?:ExecuteNonQuery|ExecuteReader|ExecuteScalar|Execute\w*Async|Fill|execute|executeQuery|executeUpdate|fetch\w*)\s*\(")


def _call_window(lang: str, lines: list[str], idx: int) -> str:
    """Lines that belong to the same call site: the statement for inline calls (Dapper,
    EF), up to the terminal Execute* call for command objects, never past the method."""
    if lang == "node":
        start = idx
        for k in range(idx, max(-1, idx - 12), -1):
            if re.search(r"\.request\s*\(", lines[k]):
                start = k
                break
            if k != idx and METHOD_BOUNDARY.search(lines[k]):
                break
        return "\n".join(lines[start: idx + 1])
    out = []
    inline = bool(re.search(r"\b(?:Query|Execute|QueryAsync|ExecuteAsync|QueryFirst\w*|QuerySingle\w*|FromSql\w*|ExecuteSql\w*|SqlQuery\w*)\s*[<(]", lines[idx]))
    for k in range(idx, min(len(lines), idx + 25)):
        if k != idx and METHOD_BOUNDARY.search(lines[k]):
            break
        out.append(lines[k])
        if inline and lines[k].rstrip().endswith(";"):
            break
        if not inline and k != idx and TERMINAL_CALL.search(lines[k]):
            break
    return "\n".join(out)


def _call_site_args(lang: str, lines: list[str], idx: int, col: int, obj: str):
    """Best-effort extraction of how a stored procedure is called at a site."""
    line = lines[idx]
    after = line[col:]
    # SQL text (in .sql or in a string): EXEC proc @A = 1, ...
    m = re.match(r"[\w.\[\]\"`]+\s*(.*)", after, re.S)
    window = _call_window(lang, lines, idx)
    if lang == "sql" or re.search(r"\bEXEC(?:UTE)?\s+[\w.\[\]]*$", line[:col], re.I):
        tail = m.group(1) if m else ""
        tail = tail.split('"')[0].split("'")[0] if lang != "sql" else "\n".join([tail] + lines[idx + 1: idx + 10])
        return _sql_args(tail)
    if lang in ("java", "kotlin", "scala", "xml", "python") and re.search(r"\{\s*\??=?\s*call\s", line, re.I):
        cm = re.search(r"call\s+[\w.\[\]]+\s*\(([^)]*)\)", line, re.I)
        count = len([a for a in cm.group(1).split(",") if a.strip()]) if cm else 0
        return "positional", [], count
    if lang == "python":
        cm = re.search(r"callproc\s*\(\s*['\"][^'\"]+['\"]\s*(?:,\s*([\[(])(.*))?", window, re.S)
        if cm:
            if not cm.group(1):
                return "positional", [], 0
            body = cm.group(2)
            close = {"[": "]", "(": ")"}[cm.group(1)]
            depth, items, cur = 0, [], ""
            for ch in body:
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    if depth == 0 and ch == close:
                        break
                    depth -= 1
                if ch == "," and depth == 0:
                    items.append(cur)
                    cur = ""
                else:
                    cur += ch
            if cur.strip():
                items.append(cur)
            return "positional", [], len(items)
    named = []
    if lang in ("csharp", "vbnet"):
        # Dapper often builds parameters before the call: var p = new DynamicParameters(new { A = a }); p.Add("@B", ...);
        # ExecuteAsync("proc", p). When the call passes a variable, include the lines above it in the same method.
        var_arg = re.search(r"\(\s*[\"$@]?[^\"]*\"\s*,\s*([A-Za-z_]\w*)\s*[,)]", line)
        if var_arg and not re.search(r"new\s*\{", window):
            before = []
            for k in range(idx - 1, max(-1, idx - 25), -1):
                if METHOD_BOUNDARY.search(lines[k]):
                    break
                before.insert(0, lines[k])
            pv = re.escape(var_arg.group(1))
            scoped = "\n".join(ln for ln in before if re.search(rf"\b{pv}\b", ln))
            window = scoped + "\n" + window
        named += re.findall(r"(?:AddWithValue|Add|new\s+SqlParameter|AddDynamicParams)\s*\(\s*\"(@?\w+)\"", window)
        anon = re.search(r"new\s*\{([^}]*)\}", window)
        if anon:
            for part in anon.group(1).split(","):
                pm = re.match(r"\s*(\w+)\s*(?:=|$)", part)
                if pm:
                    named.append(pm.group(1))
    elif lang == "node":
        named += re.findall(r"\.(?:input|output)\s*\(\s*['\"`](@?\w+)['\"`]", window)
        named += re.findall(r"replacements\s*:\s*\{([^}]*)\}", window)
    elif lang in ("java", "kotlin", "scala"):
        named += re.findall(r"\.(?:addValue|setString|setInt|setLong|setObject|setDate|setTimestamp|setBigDecimal|setBoolean|registerOutParameter)\s*\(\s*\"(@?\w+)\"", window)
        named += re.findall(r"@Param\s*\(\s*\"(\w+)\"\)", window)
        if re.search(r"\.set\w+\s*\(\s*\d+\s*,", window):
            return "positional", [], len(set(re.findall(r"\.set\w+\s*\(\s*(\d+)\s*,", window)))
    named = sorted({("@" + n.lstrip("@")) for n in named if n and not n.isdigit()})
    return ("named" if named else "unknown"), named, None


def classify(lang: str, line: str, window: str, start: int, end: int, name_re: str, is_column: bool):
    """Return (kind, confidence) or None when the hit is noise."""
    if lang == "sql":
        for kind, pat in SQL_CONTEXT:
            if re.search(pat.format(name=name_re), line, re.I):
                return kind, "confirmed"
        if re.match(r"\s*--", line):
            return None
        return ("column-reference" if is_column else "mention"), "possible"
    literal = _in_string(line, start)
    if lang in CODE_LANGS:
        if literal is None:
            if is_column:
                return None
            if lang == "csharp" and re.search(r"\bDbSet\s*<\s*\w+\s*>\s*" + name_re, line):
                return "orm-convention", "possible"
            return None  # identifiers (class/variable names) are too noisy to report
        rules = CONTEXT_RULES.get(lang, [])
        if not is_column:
            # CommandType.StoredProcedure etc. usually sits on a later line of the same call.
            for kind, pat in rules:
                if kind == "procedure-call" and re.search(pat, window, re.I):
                    return kind, "confirmed"
        for scope in (line, window):
            for kind, pat in rules:
                if kind == "procedure-call":
                    continue
                if re.search(pat, scope, re.I if lang in ("vbnet",) else 0):
                    return kind, "confirmed"
        if SQL_WORDS.search(literal):
            return "raw-sql", "confirmed"
        if is_column:
            return None
        # A constant only counts when the whole string is the object name ("dbo.usp_X", "[sales].[Orders]"),
        # not when the name is a word in prose or a URL path ("/api/orders", "invoice delivered orders").
        content = literal[1:-1] if literal and literal[0] in "\"'`" else re.sub(r'^[@$fF]+"', "", literal or "")[:-1]
        if not re.fullmatch(name_re, content.strip(), re.I):
            return None
        return "string-constant", "possible"
    if lang == "prisma" and re.match(r"\s*model\s", line):
        return "orm-model", "possible"
    if re.search(r"\{\s*\??=?\s*call\s", line, re.I) and not is_column:
        return "procedure-call", "confirmed"
    if lang in ("xml", "report", "etl") and SQL_WORDS.search(line):
        return "raw-sql", "confirmed"
    if lang in CONTEXT_RULES:
        for scope in (line, window):
            for kind, pat in CONTEXT_RULES[lang]:
                if re.search(pat, scope):
                    return kind, "confirmed"
    if is_column and not SQL_WORDS.search(window):
        return None
    if lang == "prisma":
        return ("orm-model", "possible") if re.match(r"\s*model\s", line) else ("mention", "possible")
    return ("config" if lang in ("config", "xml") else lang), "possible"


def find_references(repo: Path, objects: list[str], columns: list[str] | None = None, exclude=None,
                    include_identifiers: bool = False) -> tuple[list[Reference], list[Reference], int]:
    exclude = exclude or []
    columns = columns or []
    targets = [(o, False) for o in objects] + [(c, True) for c in columns]
    compiled = [(o, is_col, name_pattern(o) if not is_col else rf"(?<![\w$@#.])[\[\"`]?{re.escape(o)}[\]\"`]?(?![\w$#])", ) for o, is_col in targets]
    refs, dynamic, scanned = [], [], 0
    seen_dynamic = set()
    for path, lang in iter_files(repo, exclude):
        text = read_text(path)
        if text is None:
            continue
        scanned += 1
        rel = path.relative_to(repo).as_posix()
        if lang == "sql":
            from sql_guard import mask_sql
            text = mask_sql(text, "auto", strings=False)  # ignore commented-out code
        lines = text.splitlines()
        lower = text.lower()
        for obj, is_col, pat in compiled:
            short = re.split(r"[.\]]", obj.lower().replace("[", ""))[-1] or obj.lower()
            if short not in lower:
                continue
            rx = re.compile(pat, re.I)
            for i, line in enumerate(lines):
                for m in rx.finditer(line):
                    window = (_call_window(lang, lines, i) if lang in CODE_LANGS
                              else "\n".join(lines[max(0, i - 4): i + 5]))
                    res = classify(lang, line, window, m.start(), m.end(), pat, is_col)
                    if res is None and include_identifiers and lang in CODE_LANGS and not is_col:
                        res = ("code-identifier", "possible")
                    if res is None:
                        continue
                    kind, conf = res
                    ref = Reference(object=obj, file=rel, line=i + 1, language=lang, kind=kind, confidence=conf,
                                    snippet=line.strip()[:160])
                    if lang == "sql":
                        ref.enclosing = _enclosing_sql_object(lines, i)
                    if kind in ("procedure-call", "sql-exec", "orm-raw-sql", "raw-sql") and not is_col:
                        ref.binding, ref.named_args, ref.positional_args = _call_site_args(lang, lines, i, m.start(), obj)
                    refs.append(ref)
                    break  # one reference per line per object
        dyn = DYNAMIC_PATTERNS.get("java" if lang in ("kotlin", "scala") else lang)
        if dyn:
            for i, line in enumerate(lines):
                if re.search(dyn, line):
                    window = "\n".join(lines[max(0, i - 4): i + 5])
                    if lang == "csharp" and not re.search(r"CommandType\.StoredProcedure|SqlCommand|Dapper|\bExecute\w*\(|\bQuery\w*[<(]", window):
                        continue
                    if lang == "node" and "execute" in line and not re.search(r"mssql|tedious|\.request\s*\(", text):
                        continue
                    key_ = (rel, i)
                    if key_ not in seen_dynamic:
                        seen_dynamic.add(key_)
                        dynamic.append(Reference(object="<dynamic>", file=rel, line=i + 1, language=lang,
                                                 kind="dynamic-call-site", confidence="unknown", snippet=line.strip()[:160]))
    return refs, dynamic, scanned


def objects_from_sql(path: Path) -> tuple[list[str], list[str]]:
    """Objects (and touched columns) created, altered, dropped or renamed by a SQL change file."""
    from sqlschema import parse_actions
    text = read_text(path) or ""
    objs, cols = [], []
    for a in parse_actions(text):
        if a.kind in ("unrecognised", "permission_change"):
            continue
        if a.kind in ("create_index", "drop_index", "rename_index"):
            tbl = a.detail.get("table") or (a.detail.get("index").table if a.detail.get("index") else None)
            if tbl:
                objs.append(tbl)
            continue
        objs.append(a.object)
        for k in ("column",):
            v = a.detail.get(k)
            if isinstance(v, str):
                cols.append(v)
            elif v is not None and hasattr(v, "name"):
                cols.append(v.name)
        if a.kind == "rename_column":
            cols.append(a.detail["old"])
        if a.kind == "rename_table":
            objs.append(a.detail["new"])
    dedup = lambda xs: list(dict.fromkeys(x for x in xs if x and x != "?"))
    return dedup(objs), dedup(cols)


def summarize(refs: list[Reference]) -> dict:
    out = {}
    for r in refs:
        d = out.setdefault(r.object, {"confirmed": 0, "possible": 0, "files": set()})
        d[r.confidence] = d.get(r.confidence, 0) + 1
        d["files"].add(r.file)
    return {k: {**v, "files": len(v["files"])} for k, v in out.items()}


def to_markdown(objects, columns, refs, dynamic, scanned, repo) -> str:
    lines = [f"# Dependency impact map", "",
             f"Repository: `{repo}` - {scanned} file(s) scanned. Static text search only; see Limitations.", ""]
    summ = summarize(refs)
    lines += ["| Object | Confirmed | Possible | Files |", "|---|---:|---:|---:|"]
    for o in objects + columns:
        s = summ.get(o, {"confirmed": 0, "possible": 0, "files": 0})
        label = f"`{o}`" + (" (column)" if o in columns else "")
        lines.append(f"| {label} | {s['confirmed']} | {s['possible']} | {s['files']} |")
    lines += ["", "## References", "",
              "| Object | Location | Kind | Binding | Args at call site | Confidence | Evidence |",
              "|---|---|---|---|---|---|---|"]
    for r in sorted(refs, key=lambda r: (r.object, r.confidence != "confirmed", r.file, r.line)):
        loc = f"`{r.file}:{r.line}`" + (f" in `{r.enclosing}`" if r.enclosing else "")
        args = ", ".join(r.named_args) if r.named_args else (f"{r.positional_args} positional" if r.positional_args is not None else "-")
        snippet = r.snippet.replace("|", "\\|")
        lines.append(f"| `{r.object}` | {loc} | {r.kind} | {r.binding} | {args} | {r.confidence.title()} | `{snippet[:90]}` |")
    not_found = [o for o in objects + columns if o not in summ]
    lines += ["", "## Limitations", ""]
    if not_found:
        lines.append(f"- **Not found** in this repository: {', '.join(f'`{o}`' for o in not_found)}. "
                     "This is not proof that no caller exists.")
    if dynamic:
        lines.append(f"- **{len(dynamic)} dynamic call site(s)** build SQL or procedure names at runtime and cannot be linked statically:")
        for d in dynamic[:25]:
            lines.append(f"  - `{d.file}:{d.line}` `{d.snippet[:100]}`")
        if len(dynamic) > 25:
            lines.append(f"  - ...and {len(dynamic) - 25} more (use --format json for all)")
    lines.append("- Callers in other repositories, SQL Agent jobs, SSIS/ETL, BI reports and ad hoc scripts are outside this scan.")
    lines.append("- Identifiers that merely share the object's name (class or variable names) are excluded unless --include-identifiers is used.")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("objects", nargs="*", help="Object names, e.g. dbo.usp_GetInvoices or Invoice")
    ap.add_argument("--repo", type=Path, default=Path("."), help="Repository root to search (default: .)")
    ap.add_argument("--from-sql", type=Path, action="append", default=[],
                    help="Also search for every object/column a SQL change file creates, alters, drops or renames")
    ap.add_argument("--column", action="append", default=[], help="Column name to trace (SQL strings and ORM column mappings only)")
    ap.add_argument("--exclude", action="append", default=[], help="Glob of paths to skip (repeatable)")
    ap.add_argument("--include-identifiers", action="store_true", help="Also report non-string code identifiers that match the name")
    ap.add_argument("--format", choices=("markdown", "json", "text"), default="markdown")
    args = ap.parse_args(argv)

    if not args.repo.is_dir():
        print(f"error: {args.repo}: not a directory", file=sys.stderr)
        return 2
    objects, columns = list(args.objects), list(args.column)
    for f in args.from_sql:
        if not f.is_file():
            print(f"error: {f}: no such file", file=sys.stderr)
            return 2
        o, c = objects_from_sql(f)
        objects += o
        columns += c
    objects = list(dict.fromkeys(objects))
    columns = [c for c in dict.fromkeys(columns) if c not in objects]
    if not objects and not columns:
        ap.error("give at least one object name, --column or --from-sql")

    refs, dynamic, scanned = find_references(args.repo, objects, columns, args.exclude, args.include_identifiers)
    if args.format == "json":
        print(json.dumps({"repo": str(args.repo), "scanned_files": scanned, "objects": objects, "columns": columns,
                          "summary": summarize(refs), "references": [asdict(r) for r in refs],
                          "dynamic_call_sites": [asdict(d) for d in dynamic]}, indent=2))
    elif args.format == "text":
        for r in refs:
            print(f"{r.file}:{r.line}: {r.confidence.upper()} {r.kind} {r.object} [{r.binding}] {r.snippet}")
        for d in dynamic:
            print(f"{d.file}:{d.line}: UNKNOWN dynamic-call-site {d.snippet}")
        print(f"Scanned {scanned} file(s); {len(refs)} reference(s); {len(dynamic)} dynamic call site(s).")
    else:
        print(to_markdown(objects, columns, refs, dynamic, scanned, args.repo), end="")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # never crash on a console that cannot show a character
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(errors="replace")
    raise SystemExit(main())
