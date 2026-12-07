#!/usr/bin/env python3
"""SQL Change Guardian end-to-end demonstration on the Contoso Retail sample.

    python examples/enterprise-demo/run_demo.py            # build the repo, run all 7 steps, write output/
    python examples/enterprise-demo/run_demo.py --keep DIR # also keep the generated git repository in DIR

Builds a real git repository from contoso-retail/ with its release history (v1.0 ... v2.2,
several authors, a merged feature branch), opens a pull-request branch with the changes in
proposed-change/, then runs:

  1. the change                  git diff
  2. affected callers            find_dependencies.py
  3. dependency graph            dependency_graph.py
  4. compatibility analysis      proc_compat.py
  5. CI gate                     ci_gate.py
  6. contract history            contract_history.py
  7. migration and rollback plan migration_plan.py

Every report in output/ is produced by these commands; nothing is edited by hand.
Needs git and Python 3.9+; Playwright is optional (only for the graph screenshot).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import io
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCRIPTS = ROOT / "skills" / "sql-change-guardian" / "scripts"
OUT = HERE / "output"
sys.path.insert(0, str(HERE))
from history import ADD, HISTORY, PULL_REQUEST  # noqa: E402

SHOW = "$SQLGUARD"  # how the scripts directory is shown in the reports


# --------------------------------------------------------------------------- building the repository


def git(repo: Path, *args, author: str | None = None, date: str | None = None, check=True) -> str:
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    if author:
        email = author.split()[0].lower() + "@contoso.example"
        stamp = f"{date}T09:30:00+04:00"
        env.update({"GIT_AUTHOR_NAME": author, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": stamp,
                    "GIT_COMMITTER_NAME": author, "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": stamp})
    res = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false",
                          "-C", str(repo), *args], capture_output=True, text=True, env=env, check=check)
    return res.stdout


def build_repo(dest: Path) -> Path:
    repo = dest / "contoso-retail"
    if repo.exists():
        shutil.rmtree(repo)
    shutil.copytree(HERE / "contoso-retail", repo)
    commits = [step for step in HISTORY if step[0] == "commit"]
    added = {path: (repo / path).read_text(encoding="utf-8")
             for step in commits for path, old, _ in step[4] if old == ADD}

    # Undo every edit, newest first, to recover v1.0.
    for _, _, _, _, edits in reversed(commits):
        for path, old, new in reversed(edits):
            f = repo / path
            if old == ADD:
                f.unlink()
                continue
            text = f.read_text(encoding="utf-8")
            if new not in text:
                raise SystemExit(f"history.py is out of date: {path} does not contain {new[:60]!r}")
            f.write_text(text.replace(new, old), encoding="utf-8")

    git(repo, "init", "-q", "-b", "main")
    for step in HISTORY:
        kind = step[0]
        if kind == "commit":
            _, author, date, message, edits = step
            for path, old, new in edits:
                f = repo / path
                if old == ADD:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(added[path], encoding="utf-8")
                else:
                    f.write_text(f.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "--allow-empty", "-m", message, author=author, date=date)
        elif kind == "tag":
            git(repo, "tag", step[1])
        elif kind == "branch":
            git(repo, "checkout", "-q", "-b", step[1])
        elif kind == "checkout":
            git(repo, "checkout", "-q", step[1])
        elif kind == "merge":
            _, author, date, branch = step
            git(repo, "merge", "-q", "--no-ff", "-m", f"Merge branch '{branch}'", branch, author=author, date=date)

    # Sanity check: main must now equal contoso-retail/ exactly.
    diff = subprocess.run(["git", "diff", "--no-index", "--stat", str(HERE / "contoso-retail"), str(repo)],
                          capture_output=True, text=True).stdout
    if diff.strip() and ".git" not in diff:
        raise SystemExit("rebuilt history does not reproduce contoso-retail/:\n" + diff)

    # The pull request.
    pr = PULL_REQUEST
    git(repo, "checkout", "-q", "-b", pr["branch"])
    for f in sorted((HERE / "proposed-change").rglob("*")):
        if f.is_file():
            target = repo / f.relative_to(HERE / "proposed-change")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", pr["message"], author=pr["author"], date=pr["date"])
    return repo


# --------------------------------------------------------------------------- running the steps


def tool(repo: Path, script: str, *args: str) -> tuple[int, str, str]:
    """Run a SQL Change Guardian script in the repository; return (exit code, displayed command, output)."""
    cmd = [sys.executable, str(SCRIPTS / script), *args]
    res = subprocess.run(cmd, cwd=repo, capture_output=True, text=True,
                         env={**os.environ, "PYTHONIOENCODING": "utf-8", "GITHUB_ACTIONS": "", "GITHUB_STEP_SUMMARY": ""})
    shown = f"python {SHOW}/{script} " + " ".join(args)
    return res.returncode, shown, (res.stdout + res.stderr).strip()


def write(name: str, title: str, intro: str, commands: list[tuple[str, int, str]], body_md: str | None = None):
    parts = [f"# {title}", "", intro, ""]
    for shown, code, out in commands:
        parts += ["```console", f"$ {shown}", "```", ""]
        if body_md is None:
            parts += ["```text", out, "```", f"_exit code {code}_", ""]
    if body_md is not None:
        parts += [body_md, ""]
    (OUT / name).write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8")


def run(keep: Path | None) -> dict:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*"):
        if old.is_file():
            old.unlink()
    work = Path(tempfile.mkdtemp(prefix="sqlguard-demo-"))
    results = {}
    try:
        repo = build_repo(work)
        cfg = repo / "sqlguard.json"
        base = "main"

        # 1. The change
        stat = git(repo, "diff", "--stat", f"{base}...HEAD")
        diff = git(repo, "diff", "-U2", f"{base}...HEAD", "--", "database/procedures", "database/tables")
        log = git(repo, "log", "-1", "--format=%h %an %ad%n%n    %s", "--date=short")
        (OUT / "01-change.md").write_text(
            "# 1. The change\n\nSara opens a pull request against `main` (release v2.2):\n\n"
            f"```text\n{log}```\n\n```console\n$ git diff --stat main...HEAD\n```\n\n```text\n{stat}```\n\n"
            f"```diff\n{diff}```\n", encoding="utf-8")

        # 2. Affected callers
        code, shown, out = tool(repo, "find_dependencies.py", "--repo", ".", "sales.usp_GetOrderSummary",
                                "inventory.usp_ReserveStock", "billing.usp_CreateInvoice", "--column", "LegacyRef")
        write("02-callers.md", "2. Affected callers",
              "Every C#, Java, Node.js, Python and SQL caller of the changed procedures and the dropped column, "
              "with how each one passes its arguments.", [(shown, code, out)], body_md=out)

        # 3. Dependency graph
        code, shown, out = tool(repo, "dependency_graph.py", "--repo", ".", "--base", base, "-o", "graph.html")
        shutil.copyfile(repo / "graph.html", OUT / "03-dependency-graph.html")
        code_m, shown_m, mermaid = tool(repo, "dependency_graph.py", "--repo", ".", "--base", base, "--format", "mermaid")
        write("03-dependency-graph.md", "3. Dependency graph",
              "Services → application files → procedures/views → tables. Objects whose contract this pull request "
              "breaks are red; everything that depends on them is orange. Open "
              "[`03-dependency-graph.html`](03-dependency-graph.html) for the interactive version.",
              [(shown, code, ""), (shown_m, code_m, "")],
              body_md=("![Dependency graph](03-dependency-graph.png)\n\n" if _screenshot(repo / "graph.html") else "")
              + "```mermaid\n" + mermaid + "\n```")

        # 4. Compatibility analysis
        reports = []
        for proc in ("sales/usp_GetOrderSummary.sql", "inventory/usp_ReserveStock.sql", "billing/usp_CreateInvoice.sql",
                     "sales/usp_GetCustomerOrders.sql"):
            c, s, o = tool(repo, "proc_compat.py", "--git-base", base, f"database/procedures/{proc}", "--repo", ".")
            reports.append((s, c, o))
        write("04-compatibility.md", "4. Compatibility analysis",
              "Each changed procedure compared with `main`, and every call site checked against the new signature.",
              [(s, c, "") for s, c, _ in reports],
              body_md="\n\n".join(o.replace("# Stored procedure compatibility report", "").strip() for _, _, o in reports))

        # 5. CI gate
        code, shown, text_out = tool(repo, "ci_gate.py", "--base", base)
        _, _, md = tool(repo, "ci_gate.py", "--base", base, "--format", "markdown")
        results["gate_exit"] = code
        write("05-ci-gate.md", "5. CI gate",
              f"The same check the GitHub Action runs on the pull request, configured by "
              f"[`sqlguard.json`](../contoso-retail/sqlguard.json). Exit code **{code}**: the pull request is blocked.",
              [(shown, code, text_out)], body_md=f"```text\n{text_out}\n```\n\n**Job summary on GitHub:**\n\n{md}")

        # 6. Contract history
        code, shown, hist = tool(repo, "contract_history.py", "--repo", ".")
        code_o, shown_o, hist_obj = tool(repo, "contract_history.py", "--repo", ".", "--object", "sales.usp_GetOrderSummary",
                                         "--object", "inventory.usp_ReserveStock", "--include-safe", "--format", "text")
        write("06-contract-history.md", "6. Contract history",
              "Contracts rebuilt at every release and on this branch. Each breaking change names its last compatible "
              "release and the exact commit that introduced it, including one that arrived through a merged feature branch.",
              [(shown, code, "")], body_md=hist.split("\n", 2)[2] if hist.startswith("# ") else hist)
        with open(OUT / "06-contract-history.md", "a", encoding="utf-8") as fh:
            fh.write(f"\n## The objects in this pull request\n\n```console\n$ {shown_o}\n```\n\n```text\n{hist_obj}\n```\n")

        # 7. Migration and rollback plan
        before = work / "main-schema"
        before.mkdir()
        archive = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", base, "database"],
                                 capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(before)
        rel_before = os.path.relpath(before / "database", repo)
        deploy = ["database/migrations/V2026.12.15.1__order_api_v3.sql",
                  "database/procedures/sales/usp_GetOrderSummary.sql", "database/procedures/inventory/usp_ReserveStock.sql",
                  "database/procedures/billing/usp_CreateInvoice.sql", "database/procedures/sales/usp_GetCustomerOrders.sql",
                  "database/views/sales.vw_OrderTotals.sql"]
        args = ["plan", *deploy] + [x for p in ("schemas.sql", "tables", "views", "procedures")
                                    for x in ("--before", f"{rel_before}/{p}")] + ["--rollback-out", "rollback.sql"]
        code, shown, plan = tool(repo, "migration_plan.py", *args)
        shutil.copyfile(repo / "rollback.sql", OUT / "07-rollback.sql")
        shown = shown.replace(rel_before, "<main>/database")
        write("07-migration-plan.md", "7. Migration and rollback plan",
              "The deployment (migration script plus the changed procedures and view) planned against the schema on "
              "`main`: risk and release phase per step, pre-deployment checks, release sequencing and a draft rollback "
              "([`07-rollback.sql`](07-rollback.sql)).", [(shown, code, "")],
              body_md=plan.split("\n", 2)[2] if plan.startswith("# ") else plan)

        results["repo"] = repo
        if keep:
            if keep.exists():
                shutil.rmtree(keep)
            shutil.copytree(repo, keep)
            results["repo"] = keep
        return results
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _screenshot(html: Path) -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return (OUT / "03-dependency-graph.png").exists()
    chrome = next((c for c in ("/usr/bin/google-chrome", "/usr/bin/chromium") if Path(c).exists()), None)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"]) if chrome else p.chromium.launch()
            page = browser.new_page(viewport={"width": 1560, "height": 900}, color_scheme="dark", device_scale_factor=1.5)
            page.goto(html.as_uri())
            page.screenshot(path=str(OUT / "03-dependency-graph.png"), full_page=True)
            browser.close()
        return True
    except Exception as exc:  # no browser available
        print(f"note: graph screenshot skipped ({exc.__class__.__name__})", file=sys.stderr)
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keep", type=Path, help="Keep the generated git repository in this directory")
    args = ap.parse_args(argv)
    results = run(args.keep)
    print(f"wrote {len(list(OUT.glob('*')))} files to {OUT}")
    print(f"CI gate exit code: {results['gate_exit']} (1 = pull request blocked)")
    if args.keep:
        print(f"repository kept at {results['repo']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
