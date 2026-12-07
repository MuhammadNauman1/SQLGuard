#!/usr/bin/env python3
"""Breaking-change CI gate for database contracts.

Compares the database contract at the pull request's base (git) with the working tree,
checks every affected caller in the repository, and fails (exit 1) when a violation is
  * configured as "error" (by rule ID, or by level: breaking / risky / safe), and
  * backed by confirmed evidence (definitions that were parsed, or confirmed call sites),
  * and not covered by a waiver with a reason and an unexpired date.

Configuration lives in sqlguard.json (all keys optional):

  {
    "schema": ["db/"],                          SQL defining the contract (state or migrations)
    "exclude": ["db/seed/**"],
    "levels": {"breaking": "error", "risky": "warn", "safe": "off"},
    "rules": {"param-type-widened": "error", "scan.destructive-ddl": "error"},
    "require_confirmed": true,                  possible evidence never fails the build
    "check_callers": true,
    "scan_changed_sql": true,                   scanner findings on changed lines (rules "scan.<id>")
    "scan_paths": ["db/migrations"],            extra SQL folders to scan that are not part of the contract
    "waivers": [{"rule": "column-removed", "object": "dbo.Invoice", "subject": "LegacyCode",
                 "reason": "Column unused since 2025, approved in CHG-1042", "expires": "2027-03-31"}]
  }

Outputs a console report, a Markdown summary (written to $GITHUB_STEP_SUMMARY on GitHub
Actions) and GitHub error/warning annotations. Offline: reads git and files only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from contracts import (LEVEL_FROM_SEVERITY, RULES, Change, build_contract, diff_contracts,  # noqa: E402
                       read_sql_files, references_to_removed)
from sqlschema import short_key  # noqa: E402

DEFAULT_LEVELS = {"breaking": "error", "risky": "warn", "safe": "off"}
DEFAULT_SCAN_LEVELS = {"HIGH": "warn", "MEDIUM": "off", "LOW": "off"}
ACTIONS = ("error", "warn", "off")


class ConfigError(Exception):
    pass


@dataclass
class Violation:
    change: Change
    action: str                 # error | warn | off | waived
    reason: str = ""            # why it was downgraded or waived
    file: str = ""
    line: int = 0
    waiver: dict = field(default_factory=dict)

    def to_dict(self):
        d = self.change.to_dict()
        d.update({"action": self.action, "reason": self.reason, "file": self.file, "line": self.line})
        return d


# --------------------------------------------------------------------------- config


def load_config(path: Path | None, repo: Path) -> dict:
    p = path or repo / "sqlguard.json"
    cfg = {}
    if p and p.is_file():
        try:
            cfg = json.loads(p.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ConfigError(f"{p}: invalid JSON: {exc}")
    elif path is not None:
        raise ConfigError(f"{path}: not found")
    levels = {**DEFAULT_LEVELS, **cfg.get("levels", {})}
    for k, v in list(levels.items()) + list(cfg.get("rules", {}).items()):
        if v not in ACTIONS:
            raise ConfigError(f"'{k}': action must be one of {', '.join(ACTIONS)} (got {v!r})")
    for rule in cfg.get("rules", {}):
        if not rule.startswith("scan.") and rule not in RULES:
            raise ConfigError(f"unknown rule '{rule}' (see contracts.RULES or the README rule table)")
    for i, w in enumerate(cfg.get("waivers", []), 1):
        if not w.get("rule") or not w.get("reason") or not w.get("expires"):
            raise ConfigError(f"waiver #{i}: 'rule', 'reason' and 'expires' (YYYY-MM-DD) are required")
        try:
            dt.date.fromisoformat(w["expires"])
        except ValueError:
            raise ConfigError(f"waiver #{i}: expires must be YYYY-MM-DD (got {w['expires']!r})")
    return {"schema": cfg.get("schema", ["."]), "exclude": cfg.get("exclude", []), "levels": levels,
            "rules": cfg.get("rules", {}), "require_confirmed": cfg.get("require_confirmed", True),
            "check_callers": cfg.get("check_callers", True), "scan_changed_sql": cfg.get("scan_changed_sql", True),
            "scan_paths": cfg.get("scan_paths", []),
            "scan_levels": {**DEFAULT_SCAN_LEVELS, **cfg.get("scan_levels", {})},
            "waivers": cfg.get("waivers", []), "path": str(p) if p and p.is_file() else None}


def action_for(change: Change, cfg: dict) -> str:
    if change.rule in cfg["rules"]:
        return cfg["rules"][change.rule]
    if change.rule.startswith("scan."):
        return cfg["scan_levels"].get(change.level.upper(), "off") if change.level.isupper() else "off"
    return cfg["levels"].get(change.level, "off")


def match_waiver(v: Violation, waivers: list[dict], today: dt.date):
    c = v.change
    for w in waivers:
        if not fnmatch.fnmatch(c.rule, w["rule"]):
            continue
        if w.get("object") and not (fnmatch.fnmatch(c.object.lower(), w["object"].lower())
                                    or short_key(c.object) == short_key(w["object"])):
            continue
        if w.get("subject") and w["subject"].lower() != c.subject.lower():
            continue
        if w.get("location") and not fnmatch.fnmatch(c.location or v.file, w["location"]):
            continue
        return w, dt.date.fromisoformat(w["expires"]) < today
    return None, False


# --------------------------------------------------------------------------- git helpers


def git(repo: Path, *args) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def resolve_base(repo: Path, base: str | None) -> tuple[str, str]:
    """Return (label, commit). Uses the merge-base so only this branch's changes count."""
    if not base:
        env_base = os.environ.get("GITHUB_BASE_REF")
        base = f"origin/{env_base}" if env_base else None
    if not base:
        raise ConfigError("no base: pass --base REF (or run in a pull_request workflow)")
    try:
        commit = git(repo, "merge-base", base, "HEAD").strip()
    except subprocess.CalledProcessError:
        try:
            commit = git(repo, "rev-parse", "--verify", base + "^{commit}").strip()
        except subprocess.CalledProcessError as exc:
            raise ConfigError(f"cannot resolve base '{base}': {exc.stderr.strip()} "
                              "(on GitHub Actions use actions/checkout with fetch-depth: 0)")
    return base, commit


def changed_lines(repo: Path, base_commit: str, paths: list[str]) -> dict[str, set[int]]:
    """{file: {changed line numbers in the working tree}} for SQL files under paths."""
    out: dict[str, set[int]] = {}
    diff = git(repo, "diff", "-U0", "--no-color", base_commit, "--", *paths)
    current = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = None if line.endswith("/dev/null") else line[6:] if line.startswith("+++ b/") else line[4:]
        elif line.startswith("@@") and current:
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            start, count = int(m.group(1)), int(m.group(2) or 1)
            out.setdefault(current, set()).update(range(start, start + count))
    # untracked new SQL files count as fully changed
    for f in git(repo, "ls-files", "--others", "--exclude-standard", "--", *paths).splitlines():
        out.setdefault(f, set()).add(-1)
    return out


# --------------------------------------------------------------------------- locating objects


def locate(files: dict[str, str], obj: str, subject: str = "") -> tuple[str, int]:
    """Best-effort file:line for an object (and column/parameter) definition."""
    name = re.escape(short_key(obj))
    pat = re.compile(rf"\b(?:CREATE|ALTER)\b[^\n]*?\b(?:TABLE|VIEW|PROC(?:EDURE)?|FUNCTION)\s+(?:\[?\w+\]?\.)?\[?{name}\]?(?![\w])", re.I)
    for path in sorted(files):
        text = files[path]
        m = pat.search(text)
        if not m:
            continue
        line = text.count("\n", 0, m.start()) + 1
        if subject:
            sm = re.compile(rf"(?<![\w@]){re.escape(subject)}(?![\w])", re.I).search(text, m.end())
            if sm:
                line = text.count("\n", 0, sm.start()) + 1
        return path, line
    return "", 0


# --------------------------------------------------------------------------- run


def collect(repo: Path, cfg: dict, base_commit: str) -> tuple[list[Change], dict, dict]:
    excl = cfg["exclude"]
    base_files = read_sql_files(repo, cfg["schema"], base_commit, excl)
    head_files = read_sql_files(repo, cfg["schema"], None, excl)
    old, new = build_contract(base_files), build_contract(head_files)
    changes = diff_contracts(old, new)

    if cfg["check_callers"]:
        from proc_compat import check_call_sites
        old_r = {short_key(k): r for k, r in old.routines.items()}
        new_r = {short_key(k): r for k, r in new.routines.items()}
        touched = {short_key(c.object) for c in changes if c.rule.startswith(("param-", "result-"))}
        for k in sorted(touched):
            if k in old_r and k in new_r and new_r[k].kind == "PROCEDURE":
                for i in check_call_sites(new_r[k].name, new_r[k], old_r[k], repo):
                    from proc_compat import tag_rules
                    tag_rules([i])
                    if i.rule in ("call-site-ok", "call-site-none-found"):
                        continue
                    changes.append(Change(i.rule, LEVEL_FROM_SEVERITY[i.severity], new_r[k].name, "procedure", i.subject,
                                          i.message, location=i.location,
                                          evidence="possible" if i.rule == "call-site-unverified" else "confirmed"))
        changes += references_to_removed(repo, changes, excl)

    if cfg["scan_changed_sql"]:
        import sql_guard
        scan_roots = cfg["schema"] + cfg["scan_paths"]
        lines = changed_lines(repo, base_commit, scan_roots)
        scan_files = {**read_sql_files(repo, cfg["scan_paths"], None, excl), **head_files} if cfg["scan_paths"] else head_files
        for path, nums in lines.items():
            text = scan_files.get(path)
            if text is None:
                continue
            for f in sql_guard.scan_text(text, path):
                if -1 in nums or f["line"] in nums:
                    changes.append(Change(f"scan.{f['rule']}", f["severity"], path, "file", f["matched_text"][:60],
                                          f["message"], location=f"{path}:{f['line']}"))
    return changes, base_files, head_files


def evaluate(changes: list[Change], cfg: dict, base_files: dict, head_files: dict, today: dt.date) -> list[Violation]:
    out = []
    for c in changes:
        action = action_for(c, cfg)
        v = Violation(c, action)
        if c.location and ":" in c.location:
            v.file, ln = c.location.rsplit(":", 1)
            v.line = int(ln) if ln.isdigit() else 0
        else:
            v.file, v.line = locate(head_files, c.object, c.subject if c.object_kind in ("table", "procedure", "function") else "")
            if not v.file:
                v.file, v.line = locate(base_files, c.object)
        if action == "error" and cfg["require_confirmed"] and c.evidence != "confirmed":
            v.action, v.reason = "warn", "evidence is only possible, not confirmed"
        if action != "off":
            w, expired = match_waiver(v, cfg["waivers"], today)
            if w and not expired:
                v.action, v.reason, v.waiver = "waived", f"{w['reason']} (until {w['expires']})", w
            elif w and expired:
                v.reason = f"waiver expired on {w['expires']}"
        out.append(v)
    order = {"error": 0, "warn": 1, "waived": 2, "off": 3}
    return sorted(out, key=lambda v: (order[v.action], v.change.object.lower(), v.change.rule))


# --------------------------------------------------------------------------- reporting


def render_text(vs: list[Violation], base_label: str, base_commit: str) -> str:
    errors = [v for v in vs if v.action == "error"]
    lines = [f"SQL contract gate: {base_label} ({base_commit[:8]}) -> working tree"]
    for v in vs:
        if v.action == "off":
            continue
        loc = f" [{v.file}:{v.line}]" if v.file else ""
        note = f" ({v.reason})" if v.reason else ""
        lines.append(f"{v.action.upper():6} {v.change.rule:28} {v.change.object} {v.change.subject}: {v.change.message}{loc}{note}")
    counts = {a: sum(1 for v in vs if v.action == a) for a in ("error", "warn", "waived")}
    lines.append(f"Result: {'FAIL' if errors else 'PASS'} - {counts['error']} error(s), {counts['warn']} warning(s), {counts['waived']} waived")
    return "\n".join(lines) + "\n"


def render_markdown(vs: list[Violation], base_label: str, base_commit: str, cfg: dict) -> str:
    errors = [v for v in vs if v.action == "error"]
    warns = [v for v in vs if v.action == "warn"]
    waived = [v for v in vs if v.action == "waived"]
    safe = [v for v in vs if v.action == "off"]
    status = "❌ Blocking database contract changes" if errors else "✅ No blocking database contract changes"
    out = [f"## {status}", "",
           f"Compared `{base_label}` (`{base_commit[:8]}`) with this branch. "
           f"**{len(errors)} error(s)** · {len(warns)} warning(s) · {len(waived)} waived · {len(safe)} safe change(s).", ""]

    def table(rows, show_reason=False):
        t = ["| Rule | Object | Detail | Location | Evidence |" + (" Note |" if show_reason else ""),
             "|---|---|---|---|---|" + ("---|" if show_reason else "")]
        for v in rows:
            loc = f"`{v.file}:{v.line}`" if v.file and v.line > 0 else (f"`{v.file}`" if v.file else "")
            msg = v.change.message.replace("|", "\\|")
            t.append(f"| `{v.change.rule}` | `{v.change.object}` | {msg} | {loc} | {v.change.evidence} |" +
                     (f" {v.reason} |" if show_reason else ""))
        return t

    if errors:
        out += ["### Blocking", ""] + table(errors) + [""]
    if warns:
        out += ["### Warnings", ""] + table(warns, True) + [""]
    if waived:
        out += ["### Waived", ""] + table(waived, True) + [""]
    if safe:
        out += ["<details><summary>Safe changes</summary>", ""] + table(safe) + ["", "</details>", ""]
    if errors:
        out += ["**How to resolve:** make the change backward compatible (keep old names, append optional parameters, "
                "add columns as NULL or with a default, use expand/contract), update the callers listed above in the same "
                "pull request, or add a waiver with a reason and an expiry date to "
                f"`{Path(cfg['path']).name if cfg['path'] else 'sqlguard.json'}`.", ""]
    return "\n".join(out)


def annotations(vs: list[Violation]) -> str:
    """GitHub workflow commands: ::error file=F,line=N,title=T::message"""
    def esc_data(x: str) -> str:
        return x.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")

    def esc_prop(x: str) -> str:
        return esc_data(x).replace(":", "%3A").replace(",", "%2C")
    out = []
    for v in vs:
        if v.action not in ("error", "warn"):
            continue
        props = []
        if v.file:
            props.append(f"file={esc_prop(v.file)}")
            if v.line > 0:
                props.append(f"line={v.line}")
        props.append(f"title={esc_prop(v.change.rule + ': ' + v.change.object)}")
        kind = "error" if v.action == "error" else "warning"
        out.append(f"::{kind} {','.join(props)}::{esc_data(v.change.message)}")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, default=Path("."), help="Repository root (default: .)")
    ap.add_argument("--base", help="Base ref, e.g. origin/main (default: origin/$GITHUB_BASE_REF)")
    ap.add_argument("--config", type=Path, help="Config file (default: <repo>/sqlguard.json if present)")
    ap.add_argument("--format", choices=("text", "markdown", "json"), default="text")
    ap.add_argument("--summary-file", type=Path, help="Also write the Markdown summary here (default on GitHub: $GITHUB_STEP_SUMMARY)")
    ap.add_argument("--annotations", action="store_true", help="Print GitHub ::error/::warning annotations (default on GitHub Actions)")
    ap.add_argument("--today", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    repo = args.repo.resolve()
    try:
        cfg = load_config(args.config, repo)
        base_label, base_commit = resolve_base(repo, args.base)
        changes, base_files, head_files = collect(repo, cfg, base_commit)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print(f"error: git failed: {exc.stderr.strip() if exc.stderr else exc}", file=sys.stderr)
        return 2
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    vs = evaluate(changes, cfg, base_files, head_files, today)

    md = render_markdown(vs, base_label, base_commit, cfg)
    if args.format == "json":
        print(json.dumps({"base": base_label, "base_commit": base_commit, "config": cfg["path"],
                          "result": "fail" if any(v.action == "error" for v in vs) else "pass",
                          "violations": [v.to_dict() for v in vs]}, indent=2))
    elif args.format == "markdown":
        print(md)
    else:
        print(render_text(vs, base_label, base_commit), end="")
    on_github = os.environ.get("GITHUB_ACTIONS") == "true"
    # Never mix workflow commands into JSON output unless explicitly asked: it would no longer parse.
    if args.annotations or (on_github and args.format != "json"):
        ann = annotations(vs)
        if ann:
            print(ann)
    summary = args.summary_file or (Path(os.environ["GITHUB_STEP_SUMMARY"]) if os.environ.get("GITHUB_STEP_SUMMARY") else None)
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(md + "\n")
    return 1 if any(v.action == "error" for v in vs) else 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(errors="replace")
    raise SystemExit(main())
