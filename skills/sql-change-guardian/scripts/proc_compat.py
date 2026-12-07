#!/usr/bin/env python3
"""SQL Server stored procedure compatibility check: old definition vs new definition.

Compares parameters (name, order, type, size, default, OUTPUT, READONLY) and the
result-set contract (count, column names, order) and reports what will break existing
callers. With --repo it also finds call sites (C#, Java, Node.js, Python, SQL) and checks
each one against the new signature.

Offline and heuristic: definitions are read from files or git, never from a database.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlschema import Routine, compare_types, parse_actions, short_key  # noqa: E402

ORDER = {"BREAKING": 0, "WARNING": 1, "INFO": 2}


@dataclass
class Issue:
    severity: str
    area: str            # parameter | result-set | routine | call-site
    subject: str
    message: str
    location: str = ""
    rule: str = ""


# Message prefix -> stable rule ID (the catalogue with descriptions lives in contracts.RULES).
_RULE_PATTERNS = [
    ("parameter", "Renamed to", "param-renamed"),
    ("parameter", "Removed.", "param-removed"),
    ("parameter", "Type narrowed", "param-type-narrowed"),
    ("parameter", "Type changed", "param-type-changed"),
    ("parameter", "Type widened", "param-type-widened"),
    ("parameter", "Default changed", "param-default-changed"),
    ("parameter", "Default ", "param-default-removed|param-default-added"),
    ("parameter", "No longer OUTPUT", "param-output-removed"),
    ("parameter", "Now OUTPUT", "param-output-added"),
    ("parameter", "READONLY", "param-readonly-changed"),
    ("parameter", "Parameter order changed", "param-order-changed"),
    ("parameter", "New required parameter", "param-required-added"),
    ("parameter", "New optional parameter inserted", "param-inserted"),
    ("parameter", "New optional parameter appended", "param-appended"),
    ("result-set", "Result-set count", "result-set-count-changed"),
    ("result-set", "Uses SELECT *", "result-select-star"),
    ("result-set", "Column(s) removed", "result-column-removed"),
    ("result-set", "Column(s) added", "result-column-appended|result-column-inserted"),
    ("result-set", "Column order changed", "result-column-order-changed"),
    ("result-set", "An unnamed expression", "result-unnamed-column"),
    ("call-site", "Passes @", "call-site-unknown-param"),
    ("call-site", "Does not pass", "call-site-missing-required"),
    ("call-site", "Positional call omits", "call-site-missing-required"),
    ("call-site", "Positional call with", "call-site-positional-shift|call-site-ok"),
    ("call-site", "Named arguments match", "call-site-ok"),
    ("call-site", "Passes ", "call-site-too-many-args"),
    ("call-site", "Call found", "call-site-unverified"),
    ("call-site", "No callers found", "call-site-none-found"),
    ("routine", "Procedure missing", "routine-removed"),
    ("routine", "New procedure", "routine-added"),
    ("routine", "Signature and result contract unchanged", "routine-body-changed"),
    ("routine", "Procedure not found", "routine-unknown"),
]


def tag_rules(issues: list[Issue]) -> list[Issue]:
    for i in issues:
        if i.rule:
            continue
        for area, prefix, rule in _RULE_PATTERNS:
            if i.area == area and i.message.startswith(prefix):
                if "|" in rule:
                    a, b = rule.split("|")
                    if rule.startswith("param-default"):
                        rule = a if "removed" in i.message else b
                    elif rule.startswith("result-column"):
                        rule = a if "at the end" in i.message else b
                    else:
                        rule = a if "now map" in i.message else b
                i.rule = rule
                break
    return issues


def load_routines(text: str) -> dict[str, Routine]:
    out = {}
    for a in parse_actions(text, "sqlserver"):
        if a.kind in ("create_routine", "create_or_alter_routine", "alter_routine") and a.detail.get("routine_kind") == "PROCEDURE":
            out[short_key(a.object)] = a.detail["routine"]
    return out


def rename_map(old: Routine, new: Routine) -> dict[str, str]:
    """old name -> new name for parameters that disappeared while a new name took the same slot."""
    old_names = {p.name.lower() for p in old.params}
    new_names = {p.name.lower() for p in new.params}
    out = {}
    for op in old.params:
        if op.name.lower() in new_names or op.position > len(new.params):
            continue
        cand = new.params[op.position - 1]
        if cand.name.lower() not in old_names and compare_types(op.type, cand.type)[0] in ("same", "widen"):
            out[op.name.lower()] = cand.name.lower()
    return out


def compare_params(old: Routine, new: Routine) -> list[Issue]:
    issues: list[Issue] = []
    old_by = {p.name.lower(): p for p in old.params}
    new_by = {p.name.lower(): p for p in new.params}
    last_old_pos = len(old.params)
    renamed = rename_map(old, new)

    for op in old.params:
        np = new_by.get(op.name.lower())
        if np is None:
            if op.name.lower() in renamed:
                target = new_by[renamed[op.name.lower()]]
                issues.append(Issue("BREAKING", "parameter", op.name,
                                    f"Renamed to {target.name}. Callers passing {op.name} by name fail with "
                                    f"'{op.name} is not a parameter for procedure'; positional callers are unaffected. "
                                    f"Keep the old name, or rename only after every caller is updated."))
            else:
                issues.append(Issue("BREAKING", "parameter", op.name,
                                    "Removed. Named callers fail; positional callers shift every later argument."))
            continue
        verdict, reason = compare_types(op.type, np.type)
        if verdict == "narrow":
            issues.append(Issue("BREAKING", "parameter", op.name, f"Type narrowed: {reason}. Existing values can be truncated, rounded or fail to convert."))
        elif verdict == "change":
            issues.append(Issue("BREAKING", "parameter", op.name, f"Type changed: {reason}."))
        elif verdict == "widen":
            sev = "WARNING" if "mapping" in reason else "INFO"
            issues.append(Issue(sev, "parameter", op.name, f"Type widened: {reason}. Check typed callers (DbType/SqlDbType, JDBC setters, ORM mappings)."))
        if op.default is not None and np.default is None:
            issues.append(Issue("BREAKING", "parameter", op.name, f"Default {op.default} removed. Callers that omit it now fail with 'expects parameter ... which was not supplied'."))
        elif op.default is None and np.default is not None:
            issues.append(Issue("INFO", "parameter", op.name, f"Default {np.default} added; parameter is now optional."))
        elif op.default is not None and np.default is not None and op.default.lower() != np.default.lower():
            issues.append(Issue("WARNING", "parameter", op.name, f"Default changed {op.default} -> {np.default}. Callers that omit it silently get different behaviour."))
        if op.output and not np.output:
            issues.append(Issue("BREAKING", "parameter", op.name, "No longer OUTPUT. Callers passing it with OUTPUT/ParameterDirection.Output fail."))
        elif np.output and not op.output:
            issues.append(Issue("WARNING", "parameter", op.name, "Now OUTPUT. Existing callers still run but do not receive the value."))
        if op.readonly != np.readonly:
            issues.append(Issue("BREAKING", "parameter", op.name, "READONLY (table-valued parameter) changed."))

    # Order of surviving parameters
    survivors_old = [renamed.get(p.name.lower(), p.name.lower()) for p in old.params
                     if p.name.lower() in new_by or p.name.lower() in renamed]
    survivors_new = [p.name.lower() for p in new.params if p.name.lower() in old_by or p.name.lower() in renamed.values()]
    if survivors_old != survivors_new:
        issues.append(Issue("BREAKING", "parameter", "order",
                            f"Parameter order changed ({', '.join(new_by[n].name for n in survivors_old)} -> "
                            f"{', '.join(new_by[n].name for n in survivors_new)}). Positional callers bind values to the wrong parameters."))

    for np in new.params:
        if np.name.lower() in old_by or np.name.lower() in renamed.values():
            continue
        if np.default is None and not np.output:
            issues.append(Issue("BREAKING", "parameter", np.name, "New required parameter (no default). Every existing caller fails until updated."))
        elif np.position <= last_old_pos and any(p.name.lower() in old_by or p.name.lower() in renamed.values()
                                                 for p in new.params[np.position:]):
            issues.append(Issue("BREAKING", "parameter", np.name,
                                f"New optional parameter inserted at position {np.position}, before existing parameters. "
                                "Positional callers shift; append new parameters at the end instead."))
        else:
            issues.append(Issue("INFO", "parameter", np.name, f"New optional parameter appended (default {np.default or 'NULL via OUTPUT'}). Backward compatible for named and positional callers."))
    return issues


def compare_results(old: Routine, new: Routine) -> list[Issue]:
    issues: list[Issue] = []
    o, n = old.result_sets, new.result_sets
    if len(o) != len(n):
        issues.append(Issue("BREAKING", "result-set", "count",
                            f"Result-set count changed {len(o)} -> {len(n)}. Readers using NextResult()/QueryMultiple/getMoreResults or INSERT ... EXEC break."))
    for idx in range(min(len(o), len(n))):
        oc, nc = o[idx], n[idx]
        label = f"result set {idx + 1}"
        if any("*" in c for c in nc):
            issues.append(Issue("WARNING", "result-set", label, "Uses SELECT *: the contract now depends on the table definition."))
        ol, nl = [c.lower() for c in oc], [c.lower() for c in nc]
        removed = [c for c in oc if c.lower() not in nl and c != "<expression>"]
        added = [c for c in nc if c.lower() not in ol and c != "<expression>"]
        if removed:
            issues.append(Issue("BREAKING", "result-set", label,
                                f"Column(s) removed or renamed: {', '.join(removed)}"
                                + (f" (new: {', '.join(added)})" if added else "")
                                + ". DTO mappers, reader[\"name\"], and reports that read them break."))
        if added and not removed:
            appended = nl[:len(ol)] == ol
            issues.append(Issue("WARNING" if not appended else "INFO", "result-set", label,
                                f"Column(s) added: {', '.join(added)}"
                                + (" at the end. Name-based readers are fine; INSERT ... EXEC into a fixed table breaks."
                                   if appended else " in the middle. Ordinal readers (GetInt32(2), rs.getString(3)) and INSERT ... EXEC break.")))
        common_old = [c for c in ol if c in nl]
        common_new = [c for c in nl if c in ol]
        if common_old != common_new and not removed:
            issues.append(Issue("WARNING", "result-set", label, "Column order changed. Ordinal readers and INSERT ... EXEC break."))
        if "<expression>" in nl and "<expression>" not in ol:
            issues.append(Issue("WARNING", "result-set", label, "An unnamed expression column was added; give it an alias so callers can bind it."))
    return issues


def check_call_sites(proc: str, new: Routine, old: Routine, repo: Path) -> list[Issue]:
    from find_dependencies import find_references
    refs, _, _ = find_references(repo, [proc])
    issues = []
    new_names = {p.name.lower() for p in new.params}
    required = {p.name.lower() for p in new.params if p.default is None and not p.output}
    renamed = rename_map(old, new)
    old_order = [renamed.get(p.name.lower(), p.name.lower()) for p in old.params]  # where each old slot's value now lands
    new_order = [p.name.lower() for p in new.params]
    new_by_name = {p.name.lower(): p.name for p in new.params}
    new_by_name.update({p.name.lower(): p.name for p in old.params if p.name.lower() not in new_by_name})
    for r in refs:
        loc = f"{r.file}:{r.line}"
        if r.kind not in ("procedure-call", "sql-exec", "raw-sql", "orm-raw-sql"):
            continue
        if r.kind == "sql-exec" and r.enclosing and short_key(r.enclosing) == short_key(proc):
            continue
        named = {("@" + a.lstrip("@")).lower(): "@" + a.lstrip("@") for a in r.named_args}
        display = {p.name.lower(): p.name for p in new.params + old.params}
        if r.binding in ("named", "mixed") and named:
            unknown = sorted(a for a in named if a not in new_names)
            missing = sorted(a for a in required if a not in named) if r.binding == "named" else []
            for a in unknown:
                hint = f" (renamed to {display[renamed[a]]})" if a in renamed else ""
                issues.append(Issue("BREAKING", "call-site", display.get(a, named[a]),
                                    f"Passes {display.get(a, named[a])}, which the new procedure does not declare{hint}.", loc))
            for a in missing:
                issues.append(Issue("BREAKING", "call-site", display.get(a, a), f"Does not pass {display.get(a, a)}, which is now required.", loc))
            if not unknown and not missing:
                issues.append(Issue("INFO", "call-site", proc, "Named arguments match the new signature.", loc))
        elif r.binding == "positional" and r.positional_args is not None:
            n_args = r.positional_args
            if n_args > len(new_order):
                issues.append(Issue("BREAKING", "call-site", proc, f"Passes {n_args} positional argument(s); the new procedure accepts {len(new_order)}.", loc))
            elif old_order[:n_args] != new_order[:n_args]:
                issues.append(Issue("BREAKING", "call-site", proc,
                                    f"Positional call with {n_args} argument(s): position(s) now map to "
                                    f"{', '.join(new.params[i].name for i in range(n_args))} instead of "
                                    f"{', '.join(new_by_name[old_order[i]] for i in range(min(n_args, len(old_order))))}.", loc))
            missing = [p.name for p in new.params[n_args:] if p.default is None and not p.output]
            if missing:
                issues.append(Issue("BREAKING", "call-site", proc, f"Positional call omits required {', '.join(missing)}.", loc))
            if not any(i.location == loc for i in issues):
                issues.append(Issue("INFO", "call-site", proc, f"Positional call with {n_args} argument(s) is compatible.", loc))
        else:
            issues.append(Issue("WARNING", "call-site", proc, f"Call found ({r.kind}) but its arguments could not be read; verify manually.", loc))
    if not refs:
        issues.append(Issue("WARNING", "call-site", proc, "No callers found in the repository. External callers (other services, jobs, reports) remain unverified."))
    return issues


def compare(old: Routine | None, new: Routine | None, name: str, repo: Path | None) -> list[Issue]:
    if old is None and new is None:
        return tag_rules([Issue("WARNING", "routine", name, "Procedure not found in either definition.")])
    if old is None:
        return tag_rules([Issue("INFO", "routine", name, "New procedure; no existing contract to break.")])
    if new is None:
        return tag_rules([Issue("BREAKING", "routine", name, "Procedure missing from the new definition (dropped or renamed).")])
    issues = compare_params(old, new) + compare_results(old, new)
    if not issues and old.body_hash != new.body_hash:
        issues.append(Issue("INFO", "routine", name, "Signature and result contract unchanged; body changed. Verify behaviour with tests."))
    if repo:
        issues += check_call_sites(name, new, old, repo)
    return sorted(tag_rules(issues), key=lambda i: (ORDER[i.severity], i.area, i.location, i.subject))


def git_show(ref: str, path: Path) -> str:
    top = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
    rel = path.resolve().relative_to(Path(top).resolve()).as_posix()
    return subprocess.run(["git", "-C", top, "show", f"{ref}:{rel}"], capture_output=True, text=True, check=True).stdout


def read(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    return data.decode("utf-8-sig", errors="replace")


def render_markdown(results: dict[str, list[Issue]], old_r: dict, new_r: dict) -> str:
    out = ["# Stored procedure compatibility report", ""]
    for name, issues in results.items():
        counts = {s: sum(1 for i in issues if i.severity == s) for s in ORDER}
        verdict = "Breaking" if counts["BREAKING"] else "Compatible with warnings" if counts["WARNING"] else "Compatible"
        out += [f"## `{(new_r.get(name) or old_r.get(name)).name}`: {verdict}", "",
                f"{counts['BREAKING']} breaking, {counts['WARNING']} warning(s), {counts['INFO']} info.", ""]
        o, n = old_r.get(name), new_r.get(name)
        if o and n:
            out += ["| # | Old parameter | New parameter |", "|---:|---|---|"]
            for k in range(max(len(o.params), len(n.params))):
                fmt = lambda p: (f"`{p.name} {p.type}" + (f" = {p.default}" if p.default else "") + (" OUTPUT" if p.output else "") + (" READONLY" if p.readonly else "") + "`") if p else "-"
                out.append(f"| {k + 1} | {fmt(o.params[k] if k < len(o.params) else None)} | {fmt(n.params[k] if k < len(n.params) else None)} |")
            out.append("")
        if issues:
            out += ["| Severity | Area | Subject | Finding | Location |", "|---|---|---|---|---|"]
            for i in issues:
                out.append(f"| {i.severity} | {i.area} | `{i.subject}` | {i.message.replace('|', '/')} | {('`' + i.location + '`') if i.location else ''} |")
            out.append("")
    out.append("_Heuristic, offline comparison. Result-set detection reads top-level SELECT statements; dynamic SQL, "
               "temporary-table shapes and conditional branches need manual review._")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old", type=Path, nargs="?", help="Old procedure definition (.sql). Omit with --git-base.")
    ap.add_argument("new", type=Path, help="New procedure definition (.sql)")
    ap.add_argument("--git-base", metavar="REF", help="Read the old definition of NEW from git at REF (e.g. origin/main, HEAD~1)")
    ap.add_argument("--proc", action="append", default=[], help="Only compare these procedure names")
    ap.add_argument("--repo", type=Path, help="Also check call sites in this repository against the new signature")
    ap.add_argument("--format", choices=("markdown", "json", "text"), default="markdown")
    args = ap.parse_args(argv)

    try:
        if args.git_base:
            if args.old is not None:
                ap.error("give either OLD NEW or --git-base REF NEW")
            old_text = git_show(args.git_base, args.new)
        else:
            if args.old is None:
                ap.error("OLD is required unless --git-base is used")
            old_text = read(args.old)
        new_text = read(args.new)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", "") or exc
        print(f"error: {str(detail).strip()}", file=sys.stderr)
        return 2

    old_r, new_r = load_routines(old_text), load_routines(new_text)
    names = [short_key(p) for p in args.proc] or list(dict.fromkeys(list(old_r) + list(new_r)))
    if not names:
        print("error: no CREATE/ALTER PROCEDURE found", file=sys.stderr)
        return 2
    results = {n: compare(old_r.get(n), new_r.get(n), (new_r.get(n) or old_r.get(n)).name if (new_r.get(n) or old_r.get(n)) else n, args.repo) for n in names}

    display = {n: (new_r.get(n) or old_r.get(n)).name if (new_r.get(n) or old_r.get(n)) else n for n in results}
    if args.format == "json":
        print(json.dumps({display[n]: [asdict(i) for i in v] for n, v in results.items()}, indent=2))
    elif args.format == "text":
        for n, issues in results.items():
            for i in issues:
                loc = f" ({i.location})" if i.location else ""
                print(f"{display[n]}: {i.severity} [{i.rule or i.area}] {i.subject}: {i.message}{loc}")
    else:
        print(render_markdown(results, old_r, new_r), end="")
    return 1 if any(i.severity == "BREAKING" for v in results.values() for i in v) else 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # never crash on a console that cannot show a character
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(errors="replace")
    raise SystemExit(main())
