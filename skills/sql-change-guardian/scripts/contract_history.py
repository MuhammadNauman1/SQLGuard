#!/usr/bin/env python3
"""SQL contract history: compare database contracts between releases and find exactly when
each breaking change was introduced.

The contract (tables, columns, views, procedure/function parameters and result sets) is
rebuilt from the SQL files at every release (git tags, explicit revisions, or every commit
that touched the SQL paths). Consecutive contracts are diffed with the same rules as the CI
gate. For every breaking change found between two releases, the commits in between are
replayed one by one (following merges into their branches) to pinpoint the exact commit,
author and date that introduced it.

  python contract_history.py --repo .                       # all tags (version order) + unreleased HEAD
  python contract_history.py --tags 'v2.*' --object dbo.usp_GetInvoices
  python contract_history.py --revs v1.0 v1.4 HEAD --format json
  python contract_history.py --commits --since 2026-01-01   # every commit, no tags needed
  python contract_history.py --export v1.4 > contract-v1.4.json

Offline: reads git objects only; never connects to a database.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from contracts import Change, build_contract, contract_to_dict, diff_contracts, read_sql_files  # noqa: E402
from sqlschema import Schema, short_key  # noqa: E402


@dataclass
class Rev:
    label: str
    commit: str
    date: str = ""
    author: str = ""
    subject: str = ""
    parents: list = field(default_factory=list)


@dataclass
class Event:
    """A contract change between two consecutive releases, optionally pinpointed to a commit."""
    release: str
    previous: str
    change: Change
    commit: Rev | None = None


class History:
    def __init__(self, repo: Path, paths: list[str], exclude: list[str]):
        self.repo, self.paths, self.exclude = repo, paths, exclude
        self._snap: dict[str, Schema] = {}
        self._tree: dict[str, str] = {}
        self._meta: dict[str, Rev] = {}

    def git(self, *args) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True, check=True).stdout

    def meta(self, rev: str, label: str | None = None) -> Rev:
        if rev not in self._meta:
            out = self.git("log", "-1", "--format=%H%x1f%ad%x1f%an%x1f%s%x1f%P", "--date=short", rev).strip().split("\x1f")
            self._meta[rev] = Rev(label or rev, out[0], out[1], out[2], out[3], out[4].split() if len(out) > 4 else [])
        r = self._meta[rev]
        return Rev(label or r.label, r.commit, r.date, r.author, r.subject, r.parents)

    def tree_key(self, commit: str) -> str:
        """Identity of the SQL content at a commit (blob ids), so unchanged trees are parsed once."""
        if commit not in self._tree:
            self._tree[commit] = self.git("ls-tree", "-r", commit, "--", *self.paths)
        return self._tree[commit]

    def contract(self, commit: str | None) -> Schema:
        if commit is None:
            return build_contract(read_sql_files(self.repo, self.paths, None, self.exclude))
        k = self.tree_key(commit)
        if k not in self._snap:
            self._snap[k] = build_contract(read_sql_files(self.repo, self.paths, commit, self.exclude))
        return self._snap[k]

    # ------------------------------------------------------------------ pinpointing

    def commits_between(self, a: str, b: str) -> list[str]:
        out = self.git("rev-list", "--reverse", "--first-parent", f"{a}..{b}", "--", *self.paths).split()
        return out

    def pinpoint(self, a: str, b: str, targets: list[Change], depth: int = 0) -> dict[tuple, Rev]:
        """Walk first-parent commits from a to b; return {change key: introducing commit}.
        A change introduced by a merge commit is traced into the merged branch."""
        found: dict[tuple, Rev] = {}
        wanted = {key(c) for c in targets}
        prev = a
        for c in self.commits_between(a, b):
            if not wanted:
                break
            step = {key(x) for x in diff_contracts(self.contract(prev), self.contract(c))}
            hits = wanted & step
            if hits:
                m = self.meta(c)
                if len(m.parents) > 1 and depth < 3:
                    base = self.git("merge-base", m.parents[0], m.parents[1]).strip()
                    inner = self.pinpoint(base, m.parents[1], [t for t in targets if key(t) in hits], depth + 1)
                    for h in hits:
                        found[h] = inner.get(h, m)
                else:
                    for h in hits:
                        found[h] = m
                wanted -= hits
            prev = c
        return found


def key(c: Change) -> tuple:
    return (c.rule, short_key(c.object), c.subject.lower())


def resolve_revs(h: History, args) -> list[Rev]:
    if args.revs:
        revs = [h.meta(r, r) for r in args.revs]
    elif args.commits:
        extra = [f"--since={args.since}"] if args.since else []
        commits = h.git("rev-list", "--reverse", "--first-parent", *extra, args.to, "--", *h.paths).split()
        revs = [h.meta(c, h.meta(c).commit[:8]) for c in commits]
        if args.since and commits:  # include the state just before the window as the baseline
            first_parent = h.meta(commits[0]).parents[:1]
            if first_parent:
                revs.insert(0, h.meta(first_parent[0], first_parent[0][:8] + " (baseline)"))
    else:
        tags = h.git("tag", "--list", "--sort=v:refname", args.tags).split()
        revs = [h.meta(t, t) for t in tags]
        if not revs:
            print("note: no tags matched; falling back to --commits", file=sys.stderr)
            args.commits = True
            return resolve_revs(h, args)
        head = h.meta(args.to)
        if head.commit != revs[-1].commit and h.git("rev-list", f"{revs[-1].commit}..{head.commit}", "--", *h.paths).strip():
            name = args.to
            if args.to == "HEAD":
                branch = h.git("rev-parse", "--abbrev-ref", "HEAD").strip()
                name = branch if branch and branch != "HEAD" else "HEAD"
            revs.append(h.meta(args.to, f"{name} (unreleased)"))
    return revs


def build_history(h: History, revs: list[Rev], objects: list[str], include_safe: bool, pinpoint: bool, commit_mode: bool):
    wanted = {short_key(o) for o in objects}
    events: list[Event] = []
    for prev, cur in zip(revs, revs[1:]):
        changes = diff_contracts(h.contract(prev.commit), h.contract(cur.commit), include_safe=True)
        if wanted:
            changes = [c for c in changes if short_key(c.object) in wanted]
        pins = {}  # safe changes are always counted; renderers list them only with --include-safe
        if commit_mode:
            pins = {key(c): cur for c in changes}
            # in commit mode a merge commit can still hide the real author: trace into it
            breaking = [c for c in changes if c.level == "breaking"]
            if pinpoint and breaking and len(cur.parents) > 1:
                pins.update(h.pinpoint(prev.commit, cur.commit, breaking))
        elif pinpoint:
            breaking = [c for c in changes if c.level == "breaking"]
            if breaking:
                pins = h.pinpoint(prev.commit, cur.commit, breaking)
        for c in changes:
            events.append(Event(cur.label, prev.label, c, pins.get(key(c))))
    return events


# --------------------------------------------------------------------------- output


def render_markdown(h: History, revs: list[Rev], events: list[Event], objects: list[str], include_safe: bool = False) -> str:
    base = h.contract(revs[0].commit) if revs else Schema()
    out = [f"# SQL contract history: `{h.repo.name}`", "",
           f"Paths: {', '.join(f'`{p}`' for p in h.paths)} · "
           f"{len(revs)} contract(s): " + " → ".join(f"`{r.label}`" for r in revs[:12]) + (" …" if len(revs) > 12 else ""), ""]
    if objects:
        out += [f"Filtered to: {', '.join(f'`{o}`' for o in objects)}", ""]
    out += [f"Baseline `{revs[0].label}` ({revs[0].date}): {len(base.tables)} table(s), {len(base.routines)} procedure(s)/view(s)/function(s).", ""]
    out += ["## Summary", "", "| Release | Date | Breaking | Risky | Safe |", "|---|---|---:|---:|---:|"]
    for prev, cur in zip(revs, revs[1:]):
        evs = [e for e in events if e.release == cur.label]
        cnt = {lv: sum(1 for e in evs if e.change.level == lv) for lv in ("breaking", "risky", "safe")}
        out.append(f"| `{cur.label}` | {cur.date} | {'**' + str(cnt['breaking']) + '**' if cnt['breaking'] else 0} | {cnt['risky']} | {cnt['safe']} |")
    breaking = [e for e in events if e.change.level == "breaking"]
    out += ["", "## Breaking changes and where they were introduced", ""]
    if not breaking:
        out.append("No breaking contract changes in this range.")
    else:
        out += ["| Release | Last compatible | Introduced by commit | Author | Date | Object | Rule | Change |",
                "|---|---|---|---|---|---|---|---|"]
        for e in breaking:
            c, cm = e.change, e.commit
            commit = f"`{cm.commit[:8]}` {cm.subject[:60]}" if cm else "_not pinpointed_"
            out.append(f"| `{e.release}` | `{e.previous}` | {commit} | {cm.author if cm else ''} | {cm.date if cm else ''} | "
                       f"`{c.object}` | `{c.rule}` | {c.message.replace('|', '/')} |")
    safe = [e for e in events if e.change.level == "safe"]
    if safe and include_safe:
        out += ["", "## Safe changes", "", "| Release | Object | Rule | Change |", "|---|---|---|---|"]
        for e in safe:
            out.append(f"| `{e.release}` | `{e.change.object}` | `{e.change.rule}` | {e.change.message.replace('|', '/')} |")
    risky = [e for e in events if e.change.level == "risky"]
    if risky:
        out += ["", "## Risky changes", "", "| Release | Object | Rule | Change |", "|---|---|---|---|"]
        for e in risky:
            out.append(f"| `{e.release}` | `{e.change.object}` | `{e.change.rule}` | {e.change.message.replace('|', '/')} |")
    touched = sorted({e.change.object for e in events if e.change.level != "safe"}, key=str.lower)
    if touched:
        out += ["", "## Timeline by object", ""]
        for obj in touched:
            out.append(f"**`{obj}`**")
            for e in [e for e in events if e.change.object == obj]:
                where = f" (commit `{e.commit.commit[:8]}`, {e.commit.author}, {e.commit.date})" if e.commit else ""
                out.append(f"- `{e.release}` {e.change.level}: {e.change.subject}: {e.change.message}{where}")
            out.append("")
    out.append("_Contracts are rebuilt offline from the SQL files at each revision. Changes made directly in a database "
               "without a matching script cannot appear here._")
    return "\n".join(out) + "\n"


def render_text(revs: list[Rev], events: list[Event], include_safe: bool = False) -> str:
    out = []
    for prev, cur in zip(revs, revs[1:]):
        evs = [e for e in events if e.release == cur.label]
        out.append(f"{prev.label} -> {cur.label} ({cur.date}): "
                   f"{sum(e.change.level == 'breaking' for e in evs)} breaking, {sum(e.change.level == 'risky' for e in evs)} risky, "
                   f"{sum(e.change.level == 'safe' for e in evs)} safe")
        for e in evs:
            if e.change.level == "safe" and not include_safe:
                continue
            who = f"  <- {e.commit.commit[:8]} {e.commit.author} {e.commit.date} \"{e.commit.subject[:50]}\"" if e.commit else ""
            last = f"  [last compatible: {e.previous}]" if e.change.level == "breaking" else ""
            out.append(f"  {e.change.level.upper():8} {e.change.rule:26} {e.change.object} {e.change.subject}{who}{last}")
    return "\n".join(out) + "\n"


def to_json(revs, events, include_safe=False):
    events = [e for e in events if include_safe or e.change.level != "safe"]
    def rv(r: Rev | None):
        return None if r is None else {"label": r.label, "commit": r.commit, "date": r.date, "author": r.author, "subject": r.subject}
    return {"revisions": [rv(r) for r in revs],
            "changes": [{**e.change.to_dict(), "release": e.release, "previous": e.previous,
                         "last_compatible": e.previous if e.change.level == "breaking" else None, "introduced_by": rv(e.commit)}
                        for e in events]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--paths", nargs="+", help="SQL paths that define the contract (default: config 'schema' or the whole repo)")
    ap.add_argument("--config", type=Path, help="sqlguard.json (default: <repo>/sqlguard.json)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--tags", default="*", help="Tag glob to treat as releases, in version order (default: all tags)")
    mode.add_argument("--revs", nargs="+", help="Explicit revisions in order, e.g. v1.0 v1.4 HEAD")
    mode.add_argument("--commits", action="store_true", help="Every commit that touched the SQL paths")
    ap.add_argument("--since", help="With --commits: only commits after this date (YYYY-MM-DD)")
    ap.add_argument("--to", default="HEAD", help="Last revision (default: HEAD)")
    ap.add_argument("--object", action="append", default=[], help="Only report these objects (repeatable)")
    ap.add_argument("--include-safe", action="store_true", help="Also list safe changes")
    ap.add_argument("--no-pinpoint", action="store_true", help="Do not search for the exact commit of each breaking change")
    ap.add_argument("--export", metavar="REV", help="Print the contract at REV as JSON (a contract lock file) and exit")
    ap.add_argument("--format", choices=("markdown", "json", "text"), default="markdown")
    args = ap.parse_args(argv)

    repo = args.repo.resolve()
    cfg_path = args.config or repo / "sqlguard.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    paths = args.paths or cfg.get("schema") or ["."]
    h = History(repo, paths, cfg.get("exclude", []))
    try:
        if args.export:
            print(json.dumps(contract_to_dict(h.contract(h.meta(args.export).commit)), indent=2))
            return 0
        revs = resolve_revs(h, args)
    except subprocess.CalledProcessError as exc:
        print(f"error: git failed: {(exc.stderr or '').strip()}", file=sys.stderr)
        return 2
    if len(revs) < 2:
        print("error: need at least two revisions to compare (add tags, use --revs, or --commits)", file=sys.stderr)
        return 2
    events = build_history(h, revs, args.object, args.include_safe, not args.no_pinpoint, args.commits)
    if args.format == "json":
        print(json.dumps(to_json(revs, events, args.include_safe), indent=2))
    elif args.format == "text":
        print(render_text(revs, events, args.include_safe), end="")
    else:
        print(render_markdown(h, revs, events, args.object, args.include_safe), end="")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(errors="replace")
    raise SystemExit(main())
