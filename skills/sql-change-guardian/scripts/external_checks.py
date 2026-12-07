"""Optional SQLGlot and SQLFluff checks used by sql_guard.py (--sqlglot / --sqlfluff).

Neither tool is required. If a tool is not installed the check is skipped and reported as
"not installed"; nothing is installed automatically. Both tools parse SQL locally and do
not connect to a database.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

SQLGLOT_DIALECT = {"sqlserver": "tsql", "postgres": "postgres", "mysql": "mysql", "sqlite": "sqlite", "auto": None}
SQLFLUFF_DIALECT = {"sqlserver": "tsql", "postgres": "postgres", "mysql": "mysql", "sqlite": "sqlite", "auto": "ansi"}
# Used only when the repository has no SQLFluff configuration: correctness-oriented rules,
# no layout/capitalisation noise.
DEFAULT_SQLFLUFF_RULES = "AM01,AM06,AM07,AM08,CV05,AL04,AL08,AL10,ST03,ST10,ST11"
SQLFLUFF_CONFIG_FILES = (".sqlfluff", "setup.cfg", "tox.ini", "pyproject.toml")


def tool_status() -> dict:
    status = {}
    try:
        import sqlglot
        status["sqlglot"] = f"available ({getattr(sqlglot, '__version__', 'unknown')})"
    except ImportError:
        status["sqlglot"] = "not installed"
    try:
        import sqlfluff
        status["sqlfluff"] = f"available ({getattr(sqlfluff, '__version__', 'unknown')})"
    except ImportError:
        status["sqlfluff"] = "not installed"
    return status


def _finding(path, line, severity, rule, message, dialect, matched=""):
    return {"file": path, "line": line, "severity": severity, "rule": rule, "message": message,
            "matched_text": matched[:120], "dialect": dialect}


def _batches(text: str):
    """Yield (first_line, sql) per T-SQL batch; GO is a client separator parsers reject."""
    line = 1
    buf, start = [], 1
    for raw in text.splitlines(keepends=True):
        if re.match(r"^\s*GO\s*(?:\d+)?\s*$", raw, re.I):
            yield start, "".join(buf)
            buf, start = [], line + 1
        else:
            buf.append(raw)
        line += 1
    yield start, "".join(buf)


def sqlglot_findings(text: str, path: str, dialect: str) -> list[dict] | None:
    try:
        import sqlglot
        from sqlglot.errors import ParseError
    except ImportError:
        return None
    logging.getLogger("sqlglot").setLevel(logging.ERROR)  # "falling back to Command" chatter
    read = SQLGLOT_DIALECT.get(dialect)
    findings = []
    for first_line, batch in _batches(text):
        if not batch.strip():
            continue
        try:
            sqlglot.parse(batch, read=read)
        except ParseError as exc:
            for err in exc.errors[:3]:
                line = first_line + int(err.get("line") or 1) - 1
                findings.append(_finding(path, line, "MEDIUM", "sqlglot-parse-error",
                                         f"SQLGlot could not parse this as {read or 'generic SQL'}: {err.get('description')}. "
                                         "Either a syntax error or syntax SQLGlot does not support; confirm with the target engine.",
                                         dialect, (err.get("highlight") or "")))
        except Exception as exc:  # sqlglot can raise other errors on exotic input
            findings.append(_finding(path, first_line, "LOW", "sqlglot-error", f"SQLGlot failed: {exc}", dialect))
    return findings


def has_sqlfluff_config(path: Path) -> bool:
    for d in [path.parent, *path.parent.parents]:
        for name in SQLFLUFF_CONFIG_FILES:
            f = d / name
            if f.is_file():
                if name == ".sqlfluff":
                    return True
                try:
                    if "sqlfluff" in f.read_text(encoding="utf-8", errors="ignore"):
                        return True
                except OSError:
                    pass
    return False


def sqlfluff_findings(text: str, path: str, dialect: str) -> list[dict] | None:
    try:
        from sqlfluff.core import FluffConfig, Linter
    except ImportError:
        return None
    p = Path(path)
    overrides = {"dialect": SQLFLUFF_DIALECT.get(dialect, "ansi")}
    if p.exists() and has_sqlfluff_config(p.resolve()):
        config = FluffConfig.from_path(str(p.resolve().parent), overrides={k: v for k, v in overrides.items()})
    else:
        overrides["rules"] = DEFAULT_SQLFLUFF_RULES
        config = FluffConfig(overrides=overrides)
    linted = Linter(config=config).lint_string(text, fname=path)
    findings = []
    for v in linted.get_violations():
        code = v.rule_code()
        severity = "MEDIUM" if code in ("PRS", "TMP", "LXR") else "LOW"
        findings.append(_finding(path, v.line_no or 1, severity, f"sqlfluff-{code}", v.desc(), dialect))
    return findings
