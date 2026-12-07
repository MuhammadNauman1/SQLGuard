#!/usr/bin/env python3
"""Migration plan, schema diff and draft rollback generation.

  plan  MIGRATION.sql [--before SCHEMA.sql]   Explain a migration step by step: risk, phase,
                                              reversibility, pre-deployment checks and a
                                              draft rollback script in reverse order.
  diff  BEFORE.sql AFTER.sql                  Diff two schema snapshots (e.g. git versions of
                                              a schema folder or scripted exports) and
                                              produce a draft forward script plus the same
                                              plan and rollback.

All SQL produced is a DRAFT for human review. Nothing is executed and no database is
contacted. Steps that destroy data are marked NOT REVERSIBLE: a rollback script cannot
bring deleted data back, only a backup can.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sql_guard import detect_dialect  # noqa: E402
from sqlschema import (Action, Column, Schema, apply_action, build_schema, compare_types,  # noqa: E402
                       parse_actions, short_key, split_qualified)

RISK_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}


@dataclass
class Step:
    number: int
    action: Action
    summary: str
    risk: str = "LOW"
    phase: str = "expand"            # expand | migrate | contract | n/a
    reversible: str = "yes"          # yes | partial | no | manual
    forward_sql: str = ""
    rollback_sql: str = ""
    notes: list = field(default_factory=list)
    prechecks: list = field(default_factory=list)


# --------------------------------------------------------------------------- SQL helpers

def tbl_ref(name: str) -> str:
    return name


def drop_index_sql(name: str, table: str | None, d: str) -> str:
    if d == "postgres":
        return f"DROP INDEX IF EXISTS {name};"
    return f"DROP INDEX {name} ON {table};" if table else f"DROP INDEX {name};  -- add ON <table>"


def rename_column_sql(table: str, old: str, new: str, d: str) -> str:
    if d == "sqlserver":
        return f"EXEC sp_rename '{table}.{old}', '{new}', 'COLUMN';"
    return f"ALTER TABLE {table} RENAME COLUMN {old} TO {new};"


def rename_table_sql(old: str, new: str, d: str) -> str:
    if d == "sqlserver":
        return f"EXEC sp_rename '{old}', '{split_qualified(new)[1]}';"
    if d == "mysql":
        return f"RENAME TABLE {old} TO {new};"
    return f"ALTER TABLE {old} RENAME TO {split_qualified(new)[1]};"


def alter_column_sql(table: str, col: Column | None, name: str, typ: str, nullable: bool | None, d: str) -> str:
    if nullable is None and col is not None and d in ("sqlserver", "mysql"):
        nullable = col.nullable  # T-SQL/MySQL reset nullability when it is omitted
    null_sql = "" if nullable is None else (" NULL" if nullable else " NOT NULL")
    if d == "postgres":
        s = f"ALTER TABLE {table} ALTER COLUMN {name} TYPE {typ};"
        if nullable is not None:
            s += f"\nALTER TABLE {table} ALTER COLUMN {name} {'DROP' if nullable else 'SET'} NOT NULL;"
        return s
    if d == "mysql":
        return f"ALTER TABLE {table} MODIFY COLUMN {name} {typ}{null_sql};"
    return f"ALTER TABLE {table} ALTER COLUMN {name} {typ}{null_sql};"


def column_def(c: Column) -> str:
    ident = ""
    if c.identity:
        m = re.search(r"\bIDENTITY\s*(?:\([^)]*\))?|\bAUTO_INCREMENT\b|\bGENERATED\b[^,]*?\bIDENTITY\b(?:\s*\([^)]*\))?", c.raw, re.I)
        ident = f" {m.group(0)}" if m else ""
    default = f" DEFAULT {c.default}" if c.default else ""
    pk = " PRIMARY KEY" if re.search(r"\bPRIMARY\s+KEY\b", c.raw, re.I) else ""
    return f"{c.name} {c.type}{ident}{pk}{'' if c.nullable else ' NOT NULL'}{' NULL' if c.nullable else ''}{default}"


def create_table_sql(t) -> str:
    items = [column_def(c) for c in t.columns.values()] + list(t.constraints.values())
    return f"CREATE TABLE {t.name} (\n    " + ",\n    ".join(items) + "\n);"


def backup_sql(table: str, d: str, where: str | None = None, suffix: str = "backup") -> str:
    _, obj = split_qualified(table)
    schema = split_qualified(table)[0]
    bk = f"{schema + '.' if schema else ''}{obj}_{suffix}_YYYYMMDD"
    w = f" WHERE {where}" if where else ""
    if d == "sqlserver":
        return f"SELECT * INTO {bk} FROM {table}{w};"
    return f"CREATE TABLE {bk} AS SELECT * FROM {table}{w};"


def length_fn(d: str) -> str:
    return {"sqlserver": "LEN", "mysql": "CHAR_LENGTH"}.get(d, "length")


def _cols_in_parens(text: str) -> list[str]:
    m = re.search(r"\(([^()]*)\)", text)
    return [re.sub(r"\s+(ASC|DESC)$", "", c.strip(), flags=re.I).strip("[]\"`") for c in m.group(1).split(",")] if m else []


# --------------------------------------------------------------------------- plan

def plan_actions(actions: list[Action], before: Schema, d: str) -> list[Step]:
    state = copy.deepcopy(before)
    steps = []
    for n, a in enumerate(actions, 1):
        st = Step(number=n, action=a, summary=a.kind.replace("_", " "), forward_sql=a.sql.strip())
        describe(st, state, d)
        steps.append(st)
        apply_action(state, a)
    return steps


def describe(st: Step, state: Schema, d: str) -> None:  # noqa: C901 - one branch per change kind
    a, k, t = st.action, st.action.kind, st.action.object
    table = state.table(t) if k not in ("create_index", "drop_index") else None

    if k == "create_table":
        st.summary = f"Create table {t}"
        st.rollback_sql = f"DROP TABLE {t};"
        st.notes.append("Rollback drops any rows written after deployment.")
    elif k == "drop_table":
        st.summary, st.risk, st.phase, st.reversible = f"Drop table {t}", "HIGH", "contract", "no"
        st.prechecks += [f"SELECT COUNT(*) AS row_count FROM {t};", backup_sql(t, d)]
        if table:
            ddl = table.raw.strip().rstrip(";") + ";" if table.raw else create_table_sql(table)
            st.rollback_sql = ddl + "\n-- then reload rows from the backup taken before deployment"
        else:
            st.rollback_sql = f"-- NOT REVERSIBLE: definition of {t} unknown (pass --before) and its data is gone; restore from backup."
        st.notes.append("Data is destroyed. Only a backup can restore it. Confirm no callers remain (find_dependencies.py).")
    elif k == "truncate_table":
        st.summary, st.risk, st.phase, st.reversible = f"Truncate table {t}", "HIGH", "migrate", "no"
        st.prechecks += [backup_sql(t, d)]
        st.rollback_sql = f"-- NOT REVERSIBLE: reload {t} from the backup taken before deployment."
    elif k == "add_column":
        c: Column = a.detail["column"]
        st.summary = f"Add column {t}.{c.name} {c.type}{'' if c.nullable else ' NOT NULL'}"
        if not c.nullable and not c.default and not c.identity:
            st.risk = "HIGH"
            st.notes.append("NOT NULL without DEFAULT fails on any non-empty table. Add as NULL, backfill in batches, then enforce NOT NULL in a later step.")
            st.prechecks.append(f"SELECT COUNT(*) AS rows_that_block_not_null FROM {t};  -- must be 0")
        elif not c.nullable:
            st.risk = "MEDIUM"
            st.notes.append("NOT NULL with DEFAULT: metadata-only on SQL Server 2012+ Enterprise / PostgreSQL 11+ for constant defaults; otherwise a full table rewrite under lock.")
        rb = []
        dm = re.search(r"\bCONSTRAINT\s+([\w\[\]\"`]+)\s+DEFAULT\b", c.raw, re.I)
        if d == "sqlserver" and c.default:
            if dm:
                rb.append(f"ALTER TABLE {t} DROP CONSTRAINT {dm.group(1)};")
            else:
                rb.append(f"-- SQL Server named the DEFAULT constraint automatically; find it first:\n"
                          f"-- SELECT name FROM sys.default_constraints WHERE parent_object_id = OBJECT_ID('{t}') "
                          f"AND parent_column_id = COLUMNPROPERTY(OBJECT_ID('{t}'), '{c.name}', 'ColumnId');\n"
                          f"-- ALTER TABLE {t} DROP CONSTRAINT <name>;")
                st.notes.append("Name DEFAULT constraints explicitly (CONSTRAINT DF_... DEFAULT ...) so rollback scripts are deterministic.")
        rb.append(f"ALTER TABLE {t} DROP COLUMN {c.name};")
        st.rollback_sql = "\n".join(rb)
        st.notes.append("Rollback discards values written to the new column.")
    elif k == "drop_column":
        col = a.detail["column"]
        old = table.columns.get(col.lower()) if table else None
        st.summary, st.risk, st.phase, st.reversible = f"Drop column {t}.{col}", "HIGH", "contract", "no"
        st.prechecks.append(backup_sql(t, d, suffix=f"{col}_backup"))
        if old:
            st.rollback_sql = (f"ALTER TABLE {t} ADD {old.name} {old.type} NULL;\n"
                               f"-- reload {old.name} from the backup, then restore NOT NULL/DEFAULT if needed: {column_def(old)}")
        else:
            st.rollback_sql = f"-- NOT REVERSIBLE: previous definition of {t}.{col} unknown (pass --before); data must come from backup."
        deps = dependent_indexes(state, t, col)
        if deps:
            st.notes.append(f"Index(es) {', '.join(deps)} use {col} and must be dropped or rebuilt first.")
        st.notes.append("Data in the column is destroyed. Drop dependent indexes, constraints, statistics and schema-bound views first. "
                        "Ship only after no deployed application version reads or writes the column.")
    elif k == "alter_column_type":
        col, new_type = a.detail["column"], a.detail["new_type"]
        old = table.columns.get(col.lower()) if table else None
        nullability = a.detail.get("nullability")
        st.summary = f"Change {t}.{col} to {new_type}" + (f" {nullability}" if nullability else "")
        st.risk, st.phase = "MEDIUM", "migrate"
        if old:
            verdict, reason = compare_types(old.type, new_type)
            st.summary = f"Change {t}.{col} {old.type} -> {new_type}" + (f" {nullability}" if nullability else "")
            if verdict in ("narrow", "change"):
                st.risk, st.reversible, st.phase = "HIGH", "no", "contract"
                st.notes.append(f"{reason}. Values already truncated or converted cannot be restored by a rollback.")
                base = new_type.split("(")[0].lower()
                n = re.search(r"\((\d+)", new_type)
                if base in ("varchar", "nvarchar", "char", "nchar") and n:
                    st.prechecks.append(f"SELECT COUNT(*) AS rows_too_long FROM {t} WHERE {length_fn(d)}({col}) > {n.group(1)};  -- must be 0")
            elif verdict == "widen":
                st.reversible = "partial"
                st.notes.append(f"{reason}. Rolling back narrows the column again and fails or truncates if new, wider values were written.")
            st.rollback_sql = alter_column_sql(t, old, col, old.type, old.nullable, d)
            if d in ("sqlserver", "mysql") and nullability is None and not old.nullable:
                st.risk = "HIGH"
                st.notes.insert(0, f"{col} is NOT NULL today but this statement does not say NOT NULL: "
                                   f"{'SQL Server' if d == 'sqlserver' else 'MySQL'} will make it NULLable. Add NOT NULL explicitly.")
        else:
            st.reversible = "manual"
            st.rollback_sql = f"-- Previous type of {t}.{col} unknown: pass --before with the current schema, or read it from source control."
        if nullability == "NOT NULL" and (not old or old.nullable):
            st.prechecks.append(f"SELECT COUNT(*) AS null_rows FROM {t} WHERE {col} IS NULL;  -- must be 0")
        st.notes.append("May rewrite the table and hold a schema-modification lock for the duration; check size and the deployment window.")
        deps = dependent_indexes(state, t, col)
        if deps:
            st.notes.append(f"Index(es) {', '.join(deps)} use {col}; SQL Server rejects ALTER COLUMN while they exist. Drop them before and recreate them after.")
    elif k in ("set_not_null", "drop_not_null"):
        col = a.detail["column"]
        old = table.columns.get(col.lower()) if table else None
        if k == "set_not_null":
            st.summary, st.risk, st.phase = f"Make {t}.{col} NOT NULL", "MEDIUM", "contract"
            st.prechecks.append(f"SELECT COUNT(*) AS null_rows FROM {t} WHERE {col} IS NULL;  -- must be 0")
            st.rollback_sql = (f"ALTER TABLE {t} ALTER COLUMN {col} DROP NOT NULL;" if d == "postgres"
                               else alter_column_sql(t, old, col, old.type, True, d) if old else f"-- make {t}.{col} nullable again (type unknown; pass --before)")
        else:
            st.summary = f"Make {t}.{col} nullable"
            st.reversible = "partial"
            st.rollback_sql = (f"ALTER TABLE {t} ALTER COLUMN {col} SET NOT NULL;" if d == "postgres"
                               else alter_column_sql(t, old, col, old.type, False, d) if old else f"-- make {t}.{col} NOT NULL again (type unknown)")
            st.notes.append("Rollback fails if NULLs were written after deployment.")
    elif k in ("set_default", "drop_default"):
        col = a.detail["column"]
        old = table.columns.get(col.lower()) if table else None
        st.summary = f"{'Set' if k == 'set_default' else 'Drop'} default on {t}.{col}"
        if old and old.default:
            st.rollback_sql = f"ALTER TABLE {t} ALTER COLUMN {col} SET DEFAULT {old.default};"
        elif k == "set_default":
            st.rollback_sql = f"ALTER TABLE {t} ALTER COLUMN {col} DROP DEFAULT;"
        else:
            st.reversible, st.rollback_sql = "manual", f"-- previous default of {t}.{col} unknown"
    elif k == "rename_column":
        old, new = a.detail["old"], a.detail["new"]
        st.summary, st.risk, st.phase = f"Rename column {t}.{old} -> {new}", "HIGH", "contract"
        st.rollback_sql = rename_column_sql(t, new, old, d)
        st.notes.append("Every caller, view, ORM mapping and report using the old name breaks at once, and old/new application versions "
                        "cannot run side by side. Prefer expand/contract: add the new column, dual-write, backfill, switch reads, drop later.")
    elif k == "rename_table":
        new = a.detail["new"]
        st.summary, st.risk, st.phase = f"Rename table {t} -> {new}", "HIGH", "contract"
        st.rollback_sql = rename_table_sql(new if "." in new or not split_qualified(t)[0] else f"{split_qualified(t)[0]}.{new}", t, d)
        st.notes.append("Breaks every caller of the old name. Consider a synonym/view with the old name during the transition.")
    elif k == "add_constraint":
        name, ctype, body = a.detail.get("name"), a.detail["constraint_type"], a.detail.get("raw_body", "")
        st.summary = f"Add {ctype} constraint {name or '(unnamed)'} on {t}"
        st.risk, st.phase = ("MEDIUM", "contract") if ctype != "DEFAULT" else ("LOW", "expand")
        if name:
            st.rollback_sql = f"ALTER TABLE {t} DROP CONSTRAINT {name};"
        else:
            st.reversible = "manual"
            st.rollback_sql = f"-- unnamed constraint: look up the generated name before dropping it"
            st.notes.append("Name constraints explicitly so they can be dropped deterministically.")
        cols = _cols_in_parens(body)
        if ctype in ("UNIQUE", "PRIMARY KEY") and cols:
            cl = ", ".join(cols)
            st.prechecks.append(f"SELECT {cl}, COUNT(*) AS dupes FROM {t} GROUP BY {cl} HAVING COUNT(*) > 1;  -- must return no rows")
            st.notes.append("Builds an index and fails if duplicates exist.")
        elif ctype == "FOREIGN KEY":
            ref = re.search(r"REFERENCES\s+([\w.\[\]\"`]+)\s*\(([^)]*)\)", body, re.I)
            if cols and ref:
                pcols = [c.strip().strip("[]\"`") for c in ref.group(2).split(",")]
                on = " AND ".join(f"p.{pc} = c.{cc}" for cc, pc in zip(cols, pcols))
                st.prechecks.append(f"SELECT COUNT(*) AS orphan_rows FROM {t} c LEFT JOIN {ref.group(1)} p ON {on} "
                                    f"WHERE c.{cols[0]} IS NOT NULL AND p.{pcols[0]} IS NULL;  -- must be 0")
            st.notes.append("Validating existing rows scans the table; on PostgreSQL consider NOT VALID then VALIDATE CONSTRAINT, "
                            "on SQL Server WITH NOCHECK leaves the constraint untrusted.")
        elif ctype == "CHECK":
            cm = re.search(r"CHECK\s*(\(.*\))", a.detail["definition"], re.I | re.S)
            if cm:
                st.prechecks.append(f"SELECT COUNT(*) AS violating_rows FROM {t} WHERE NOT {cm.group(1)};  -- must be 0")
    elif k == "drop_constraint":
        name = a.detail["name"]
        st.summary, st.risk, st.phase = f"Drop constraint {name} on {t}", "MEDIUM", "contract"
        definition = table.constraints.get(name.lower()) if table else None
        if definition:
            st.reversible = "partial"
            st.rollback_sql = f"ALTER TABLE {t} ADD {definition};"
            st.notes.append("Re-adding validates existing rows and fails if invalid data was written meanwhile.")
        else:
            st.reversible = "manual"
            st.rollback_sql = f"-- definition of {name} unknown: pass --before or script it from the database first"
        st.notes.append("Removes an integrity guarantee; invalid data can be written from this point.")
    elif k == "create_index":
        idx = a.detail["index"]
        st.summary = f"Create {'unique ' if idx.unique else ''}index {idx.name} on {idx.table} ({idx.columns})"
        st.risk = "MEDIUM"
        st.rollback_sql = drop_index_sql(idx.name, idx.table, d)
        online = re.search(r"ONLINE\s*=\s*ON|CONCURRENTLY|ALGORITHM\s*=\s*INPLACE", a.sql, re.I)
        if not online:
            st.notes.append({"sqlserver": "Offline build blocks writes; use WITH (ONLINE = ON) where the edition supports it.",
                             "postgres": "Blocks writes; use CREATE INDEX CONCURRENTLY outside a transaction.",
                             "mysql": "Check ALGORITHM/LOCK support for this version."}.get(d, "Assess lock behaviour on production-sized data."))
        if idx.unique:
            cols = [c.split()[0].strip("[]\"`") for c in idx.columns.split(",")]
            st.prechecks.append(f"SELECT {', '.join(cols)}, COUNT(*) FROM {idx.table} GROUP BY {', '.join(cols)} HAVING COUNT(*) > 1;  -- must return no rows")
    elif k == "drop_index":
        name, tbl = a.object, a.detail.get("table")
        st.summary, st.risk, st.phase = f"Drop index {name}" + (f" on {tbl}" if tbl else ""), "MEDIUM", "contract"
        prev = state.indexes.get(name.lower())
        if prev:
            st.rollback_sql = prev.raw.strip().rstrip(";") + ";"
        else:
            st.reversible, st.rollback_sql = "manual", f"-- definition of index {name} unknown: pass --before or script it first"
        st.notes.append("Queries that relied on the index can regress sharply; check plans for the affected queries. Unique indexes also enforce rules.")
    elif k == "create_routine":
        kind = a.detail["routine_kind"]
        st.summary = f"Create {kind.lower()} {t}"
        prev = state.routine(t)
        if prev:
            st.reversible = "partial"
            st.rollback_sql = _restore_routine(prev, d)
        else:
            st.rollback_sql = f"DROP {kind} {t};"
    elif k in ("create_or_alter_routine", "alter_routine"):
        kind = a.detail["routine_kind"]
        prev = state.routine(t)
        st.summary = f"{'Create or alter' if k.startswith('create') else 'Alter'} {kind.lower()} {t}"
        st.risk = "MEDIUM"
        if prev:
            st.rollback_sql = _restore_routine(prev, d)
            if kind == "PROCEDURE":
                from proc_compat import compare
                issues = compare(prev, a.detail["routine"], t, None)
                breaking = [i for i in issues if i.severity == "BREAKING"]
                if breaking:
                    st.risk, st.phase = "HIGH", "contract"
                    st.notes += [f"Contract break: {i.subject}: {i.message}" for i in breaking]
                elif not issues:
                    st.notes.append("Parameters and result columns unchanged.")
        else:
            st.reversible = "manual"
            st.rollback_sql = (f"-- Previous definition of {t} not provided. Restore it from source control, e.g.\n"
                               f"-- git show <previous-release>:<path-to>/{split_qualified(t)[1]}.sql"
                               + ("" if k.startswith("alter") else f"\n-- or, if {t} is new: DROP {kind} {t};"))
        st.notes.append("Run proc_compat.py against the previous version and its callers before deploying." if kind == "PROCEDURE" else
                        "Check dependent objects and callers of the changed definition.")
    elif k == "drop_routine":
        kind = a.detail["routine_kind"]
        st.summary, st.risk, st.phase = f"Drop {kind.lower()} {t}", "HIGH", "contract"
        prev = state.routine(t)
        st.rollback_sql = _restore_routine(prev, d) if prev else f"-- definition of {t} unknown: restore from source control"
        st.reversible = "yes" if prev else "manual"
        st.notes.append("Callers fail immediately. Confirm no callers remain (find_dependencies.py) and ship after the last caller is gone.")
    elif k == "data_change":
        verb = a.detail.get("verb", "")
        st.summary, st.phase = f"{verb.title()} rows in {t}", "migrate"
        st.reversible = "no" if verb in ("DELETE", "UPDATE", "MERGE") else "manual"
        st.risk = "HIGH" if verb in ("DELETE", "UPDATE") and not a.detail.get("has_where") else "MEDIUM"
        where = re.search(r"\bWHERE\b(.*)$", a.sql, re.I | re.S)
        if verb in ("UPDATE", "DELETE", "MERGE"):
            st.prechecks.append(backup_sql(t, d, " ".join(where.group(1).split()).rstrip(";") if where and verb != "MERGE" else None, suffix="rows"))
            st.rollback_sql = f"-- Restore affected rows of {t} from {split_qualified(t)[1]}_rows_YYYYMMDD (taken by the pre-check)."
        else:
            st.rollback_sql = f"-- Delete the inserted rows by their key, or restore {t} from backup."
        if verb in ("DELETE", "UPDATE") and not a.detail.get("has_where"):
            st.notes.insert(0, f"No WHERE clause: this {verb} touches every row in {t}. Add the intended filter "
                               f"(for a backfill, usually WHERE <column> IS NULL).")
        st.notes.append("Run in bounded batches on large tables; make the step idempotent so a retry is safe.")
    elif k == "permission_change":
        st.summary, st.reversible = "Permission change", "manual"
        st.rollback_sql = "-- reverse the GRANT/DENY/REVOKE explicitly"
    elif k == "rename_index":
        st.summary = f"Rename index {t} -> {a.detail['new']}"
        st.rollback_sql = f"-- rename the index back to {split_qualified(t)[1]}"
        st.reversible = "manual"
    else:
        st.summary, st.risk, st.reversible, st.phase = "Unrecognised statement - review manually", "MEDIUM", "manual", "n/a"
        st.rollback_sql = "-- no rollback generated for an unrecognised statement"
        clause = a.detail.get("clause")
        st.notes.append(f"Not understood by the planner{': ' + clause[:120] if clause else ''}.")


def _restore_routine(prev, d: str) -> str:
    sql = prev.raw.strip()
    if d == "sqlserver":
        sql = re.sub(r"^\s*(?:CREATE\s+OR\s+ALTER|CREATE|ALTER)\s+", "CREATE OR ALTER ", sql, count=1, flags=re.I)
        return sql + ("\nGO" if not re.search(r"\bGO\s*$", sql, re.I) else "")
    return re.sub(r"^\s*CREATE\s+(?!OR\s+REPLACE)", "CREATE OR REPLACE ", sql, count=1, flags=re.I)


# --------------------------------------------------------------------------- diff

def diff_schemas(before: Schema, after: Schema, d: str) -> list[Action]:
    acts: list[Action] = []
    bt = {short_key(k): v for k, v in before.tables.items()}
    at = {short_key(k): v for k, v in after.tables.items()}

    def A(kind, obj, sql, **detail):
        acts.append(Action(kind=kind, object=obj, sql=sql, detail=detail))

    for k, t in at.items():
        if k not in bt:
            A("create_table", t.name, t.raw.strip().rstrip(";") + ";" if t.raw else create_table_sql(t), table=t)
    for k, t in at.items():
        if k not in bt:
            continue
        old = bt[k]
        for ck, c in t.columns.items():
            if ck not in old.columns:
                A("add_column", t.name, f"ALTER TABLE {t.name} ADD {column_def(c)};", column=c)
        for name, definition in old.constraints.items():
            if name not in t.constraints or t.constraints[name] != definition:
                nm = re.match(r"\s*CONSTRAINT\s+([\w\[\]\"`]+)", definition, re.I)
                A("drop_constraint", t.name, f"ALTER TABLE {t.name} DROP CONSTRAINT {nm.group(1) if nm else name};", name=nm.group(1) if nm else name)
        for ck, c in t.columns.items():
            o = old.columns.get(ck)
            if not o:
                continue
            if o.type.lower().replace(" ", "") != c.type.lower().replace(" ", "") or o.nullable != c.nullable:
                null = None if o.nullable == c.nullable else ("NULL" if c.nullable else "NOT NULL")
                A("alter_column_type", t.name, alter_column_sql(t.name, o, c.name, c.type, c.nullable, d),
                  column=c.name, new_type=c.type, nullability=null or ("NULL" if c.nullable else "NOT NULL"))
            if (o.default or "") != (c.default or ""):
                if c.default:
                    A("set_default", t.name, f"ALTER TABLE {t.name} ALTER COLUMN {c.name} SET DEFAULT {c.default};"
                      if d != "sqlserver" else f"ALTER TABLE {t.name} ADD CONSTRAINT DF_{split_qualified(t.name)[1]}_{c.name} DEFAULT {c.default} FOR {c.name};",
                      column=c.name, default=c.default)
                else:
                    A("drop_default", t.name, f"ALTER TABLE {t.name} ALTER COLUMN {c.name} DROP DEFAULT;", column=c.name)
        for name, definition in t.constraints.items():
            if name not in old.constraints or old.constraints[name] != definition:
                ctype = re.search(r"(PRIMARY\s+KEY|UNIQUE|FOREIGN\s+KEY|CHECK|DEFAULT)", definition, re.I)
                body = definition[ctype.end():] if ctype else definition
                nm = re.match(r"\s*CONSTRAINT\s+([\w\[\]\"`]+)", definition, re.I)
                A("add_constraint", t.name, f"ALTER TABLE {t.name} ADD {definition};",
                  name=nm.group(1) if nm else None, constraint_type=" ".join(ctype.group(1).upper().split()) if ctype else "CONSTRAINT",
                  definition=definition, raw_body=body)
    for name, idx in before.indexes.items():
        new = after.indexes.get(name)
        if not new or " ".join(new.raw.split()).lower() != " ".join(idx.raw.split()).lower():
            A("drop_index", idx.name, drop_index_sql(idx.name, idx.table, d), table=idx.table)
    for name, idx in after.indexes.items():
        old = before.indexes.get(name)
        if not old or " ".join(old.raw.split()).lower() != " ".join(idx.raw.split()).lower():
            A("create_index", idx.name, idx.raw.strip().rstrip(";") + ";", index=idx)
    br = {short_key(k): v for k, v in before.routines.items()}
    ar = {short_key(k): v for k, v in after.routines.items()}
    for k, r in ar.items():
        if k not in br:
            A("create_routine", r.name, r.raw.strip(), routine=r, routine_kind=r.kind)
        elif r.body_hash != br[k].body_hash or [(p.name, p.type, p.default) for p in r.params] != [(p.name, p.type, p.default) for p in br[k].params]:
            A("create_or_alter_routine", r.name, _restore_routine(r, d), routine=r, routine_kind=r.kind)
    for k, r in br.items():
        if k not in ar:
            A("drop_routine", r.name, f"DROP {r.kind} {r.name};", routine_kind=r.kind)
    for k, t in at.items():
        if k in bt:
            for ck, c in bt[k].columns.items():
                if ck not in t.columns:
                    A("drop_column", t.name, f"ALTER TABLE {t.name} DROP COLUMN {c.name};", column=c.name)
    for k, t in bt.items():
        if k not in at:
            A("drop_table", t.name, f"DROP TABLE {t.name};")
    _flag_possible_renames(acts)
    rank = {k: i for i, k in enumerate([
        "create_table", "add_column", "drop_index", "drop_constraint", "alter_column_type", "set_not_null",
        "drop_not_null", "set_default", "drop_default", "add_constraint", "create_index", "create_routine",
        "create_or_alter_routine", "drop_routine", "drop_column", "drop_table"])}
    acts.sort(key=lambda a: rank.get(a.kind, 99))  # stable: keeps table/column order within a kind
    return acts


def dependent_indexes(state: Schema, table: str, column: str) -> list[str]:
    col = column.lower()
    out = []
    for idx in state.indexes.values():
        if short_key(idx.table) != short_key(table):
            continue
        cols = re.findall(r"[\w]+", (idx.columns + " " + " ".join(re.findall(r"INCLUDE\s*\(([^)]*)\)", idx.raw, re.I))).lower())
        if col in cols:
            out.append(idx.name)
    return out


def _flag_possible_renames(acts: list[Action]) -> None:
    adds = [a for a in acts if a.kind == "add_column"]
    for drop in [a for a in acts if a.kind == "drop_column"]:
        for add in adds:
            if short_key(add.object) == short_key(drop.object):
                add.detail.setdefault("possible_rename_of", drop.detail["column"])
                drop.detail.setdefault("possible_rename_to", add.detail["column"].name)
    created = [a for a in acts if a.kind == "create_table"]
    for drop in [a for a in acts if a.kind == "drop_table"]:
        for c in created:
            drop.detail.setdefault("possible_rename_to", c.object)


# --------------------------------------------------------------------------- output

def overall_risk(steps: list[Step]) -> str:
    return max((s.risk for s in steps), key=lambda r: RISK_ORDER[r], default="LOW")


def rollback_script(steps: list[Step], d: str, title: str) -> str:
    lines = [f"-- DRAFT ROLLBACK for {title}",
             "-- Generated by SQL Change Guardian. Review every statement; test on a restored copy first.",
             "-- Steps run in reverse order of the forward migration.", ""]
    for s in reversed(steps):
        flag = {"no": "  [NOT REVERSIBLE - needs backup]", "manual": "  [MANUAL]", "partial": "  [PARTIAL]"}.get(s.reversible, "")
        lines.append(f"-- Step {s.number}: {s.summary}{flag}")
        lines.append(s.rollback_sql or "-- nothing to undo")
        if d == "sqlserver" and re.search(r"CREATE\s+OR\s+ALTER", s.rollback_sql, re.I):
            pass
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_markdown(title: str, steps: list[Step], d: str, before_given: bool, forward: str | None) -> str:
    risk = overall_risk(steps)
    irreversible = [s for s in steps if s.reversible == "no"]
    manual = [s for s in steps if s.reversible == "manual"]
    out = [f"# Migration plan: `{title}`", "",
           f"**Overall risk:** {risk} &nbsp;|&nbsp; **Steps:** {len(steps)} &nbsp;|&nbsp; "
           f"**Not reversible:** {len(irreversible)} &nbsp;|&nbsp; **Need manual rollback:** {len(manual)} &nbsp;|&nbsp; **Dialect:** {d}", ""]
    if not before_given:
        out += ["> No `--before` schema was given, so previous definitions (old column types, dropped indexes and "
                "constraints, previous procedure bodies) are unknown and those rollback steps are marked MANUAL.", ""]
    multi = any(s.action.detail.get("file") for s in steps)
    out += ["## Steps", "", f"| # | {'Where' if multi else 'Line'} | Change | Phase | Risk | Reversible |",
            f"|---:|{'---' if multi else '---:'}|---|---|---|---|"]
    for s in steps:
        where = f"{s.action.detail['file']}:{s.action.line}" if s.action.detail.get("file") else (s.action.line or "")
        out.append(f"| {s.number} | {where} | {s.summary} | {s.phase} | {s.risk} | {s.reversible} |")
    details = [s for s in steps if s.notes or s.action.detail.get("possible_rename_of") or s.action.detail.get("possible_rename_to")]
    if details:
        out += ["", "## Step notes", ""]
        for s in details:
            out.append(f"**{s.number}. {s.summary}**")
            for n in s.notes:
                out.append(f"- {n}")
            if s.action.detail.get("possible_rename_of"):
                out.append(f"- Possible rename of `{s.action.detail['possible_rename_of']}`: dropping and re-adding loses data; use a rename or expand/contract instead.")
            if s.action.detail.get("possible_rename_to") and s.action.kind == "drop_column":
                out.append(f"- Possibly renamed to `{s.action.detail['possible_rename_to']}`; copy the data before dropping.")
            out.append("")
    checks = [(s, c) for s in steps for c in s.prechecks]
    if checks:
        out += ["## Pre-deployment checks", "", "Run against a production-sized copy before deploying.", "", "```sql"]
        for s, c in checks:
            out.append(f"-- Step {s.number}: {s.summary}")
            out.append(c)
        out += ["```", ""]
    expand = [s for s in steps if s.phase == "expand"]
    contract = [s for s in steps if s.phase == "contract"]
    if expand and contract:
        out += ["## Release sequencing", "",
                f"This migration mixes {len(expand)} additive (expand) step(s) with {len(contract)} breaking (contract) step(s). "
                "If the previous application version can still be running during deployment, split it:", "",
                "1. **Release N:** " + "; ".join(s.summary for s in expand + [s for s in steps if s.phase == "migrate"]) + ".",
                "2. Deploy application code that no longer depends on the old shape; verify in production.",
                "3. **Release N+1:** " + "; ".join(s.summary for s in contract) + ".", ""]
    if forward:
        out += ["## Draft forward script", "", "```sql", forward.rstrip(), "```", ""]
    out += ["## Draft rollback script", "", "```sql", rollback_script(steps, d, title).rstrip(), "```", "",
            "_Generated drafts for review. Nothing was executed. A rollback script cannot restore data destroyed "
            "by a forward step; take and verify backups for every step marked NOT REVERSIBLE._"]
    return "\n".join(out) + "\n"


def render_text(title: str, steps: list[Step], d: str, rollback_file: Path | None) -> str:
    """Compact terminal view: steps, key notes, release split and rollback location."""
    irreversible = sum(1 for s in steps if s.reversible == "no")
    out = [f"Migration plan: {title}   risk {overall_risk(steps)}   {len(steps)} step(s)   "
           f"{irreversible} not reversible   dialect {d}", "",
           f"  {'#':>2}  {'RISK':<7}{'PHASE':<10}{'REVERSIBLE':<12}CHANGE"]
    for s in steps:
        out.append(f"  {s.number:>2}  {s.risk:<7}{s.phase:<10}{s.reversible:<12}{s.summary}")
        for n in s.notes:
            if n.startswith("Contract break") or s.risk == "HIGH" and not n.startswith(("Run ", "Rollback discards", "May rewrite")):
                out.append(f"      ! {n}")
    expand = [s for s in steps if s.phase in ("expand", "migrate")]
    contract = [s for s in steps if s.phase == "contract"]
    if expand and contract:
        out += ["", "Release sequencing (old and new app versions may overlap):",
                f"  Release N    {'; '.join(s.summary for s in expand)}",
                "  then         deploy and verify application code that uses the new shape",
                f"  Release N+1  {'; '.join(s.summary for s in contract)}"]
    checks = sum(len(s.prechecks) for s in steps)
    out += ["", "Pre-deployment checks: " + (f"{checks} (see --format markdown)" if checks else "none needed"),
            f"Draft rollback ({len(steps)} step(s), reverse order): " + (str(rollback_file) if rollback_file else "use --rollback-out FILE")]
    return "\n".join(out) + "\n"


def to_json(title, steps, d, forward):
    return {"migration": title, "dialect": d, "overall_risk": overall_risk(steps),
            "steps": [{"number": s.number, "line": s.action.line, "file": s.action.detail.get("file"), "kind": s.action.kind, "object": s.action.object,
                       "summary": s.summary, "phase": s.phase, "risk": s.risk, "reversible": s.reversible,
                       "notes": s.notes, "prechecks": s.prechecks, "forward_sql": s.forward_sql, "rollback_sql": s.rollback_sql,
                       **({"possible_rename": s.action.detail.get("possible_rename_of") or s.action.detail.get("possible_rename_to")}
                          if (s.action.detail.get("possible_rename_of") or s.action.detail.get("possible_rename_to")) else {})}
                      for s in steps],
            "forward_script": forward, "rollback_script": rollback_script(steps, d, title)}


def read(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    return data.decode("utf-8-sig", errors="replace")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="Plan and rollback for a migration script")
    p.add_argument("migration", type=Path, nargs="+", help="Migration script(s), applied in the order given")
    p.add_argument("--before", type=Path, action="append", default=[],
                   help="Schema before the migration (DDL file, repeatable) so rollbacks can restore previous definitions")
    q = sub.add_parser("diff", help="Diff two schema snapshots and plan the change")
    q.add_argument("before", type=Path, help="Schema file or folder of .sql files (before)")
    q.add_argument("after", type=Path, help="Schema file or folder of .sql files (after)")
    for sp in (p, q):
        sp.add_argument("--dialect", choices=("auto", "sqlserver", "postgres", "mysql", "sqlite"), default="auto")
        sp.add_argument("--format", choices=("markdown", "json", "text"), default="markdown")
        sp.add_argument("--rollback-out", type=Path, help="Also write the draft rollback script to this file")
    q.add_argument("--forward-out", type=Path, help="Also write the draft forward script to this file")
    args = ap.parse_args(argv)

    def load(path: Path) -> str:
        if path.is_dir():
            return "\nGO\n".join(read(f) for f in sorted(path.rglob("*.sql")))
        return read(path)

    try:
        if args.cmd == "plan":
            texts = [(m, load(m)) for m in args.migration]
            d = detect_dialect("\n".join(t for _, t in texts)) if args.dialect == "auto" else args.dialect
            d = "sqlserver" if d == "auto" else d
            before = build_schema("\nGO\n".join(load(b) for b in args.before), d) if args.before else Schema()
            actions = []
            for m, t in texts:  # parsed per file so every step keeps its own file:line
                for a in parse_actions(t, d):
                    if len(texts) > 1:
                        a.detail["file"] = m.name
                    actions.append(a)
            steps = plan_actions(actions, before, d)
            title = args.migration[0].name + (f" (+{len(args.migration) - 1} file(s))" if len(args.migration) > 1 else "")
            forward, before_given = None, bool(args.before)
        else:
            bt, at = load(args.before), load(args.after)
            d = detect_dialect(bt + at) if args.dialect == "auto" else args.dialect
            d = "sqlserver" if d == "auto" else d
            before, after = build_schema(bt, d), build_schema(at, d)
            actions = diff_schemas(before, after, d)
            steps = plan_actions(actions, before, d)
            forward = ("-- DRAFT FORWARD SCRIPT generated from schema diff. Review before use.\n\n" +
                       "\n\n".join(f"-- Step {s.number}: {s.summary}\n{s.forward_sql}" for s in steps) + "\n") if steps else ""
            title, before_given = f"{args.before.name} -> {args.after.name}", True
            if args.forward_out:
                args.forward_out.write_text(forward, encoding="utf-8")
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.rollback_out:
        args.rollback_out.write_text(rollback_script(steps, d, title), encoding="utf-8")
    if args.format == "json":
        print(json.dumps(to_json(title, steps, d, forward), indent=2))
    elif args.format == "text":
        print(render_text(title, steps, d, args.rollback_out), end="")
    else:
        print(render_markdown(title, steps, d, before_given, forward), end="")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # never crash on a console that cannot show a character
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(errors="replace")
    raise SystemExit(main())
