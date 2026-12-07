"""Builds a small git repository with a realistic release history for contract-history tests.

    v1.0  Alice   initial schema, procedures and a view
          Bob     add nullable Invoice.DueDate                      (safe)
    v1.1  Carol   append optional @BranchId to usp_GetInvoices       (safe)
          Dan     [feature branch] rename @Status -> @StatusCode     (BREAKING)
          Dan     [feature branch] reformat procedure body           (no contract change)
          Erin    merge feature branch into main
          Bob     narrow Invoice.Notes NVARCHAR(500) -> NVARCHAR(200) (BREAKING)
    v1.2  Carol   docs only (no SQL change)
          Alice   drop view dbo.vw_OpenInvoices                       (BREAKING, unreleased)
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

TABLES = """CREATE TABLE dbo.Customer (
    CustomerId INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    Name NVARCHAR(200) NOT NULL
);
GO
CREATE TABLE dbo.Invoice (
    InvoiceId INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    CustomerId INT NOT NULL,
    Status CHAR(1) NOT NULL,
    Total DECIMAL(18,2) NOT NULL,
    Notes NVARCHAR(500) NULL{extra}
);
GO
"""
PROC = """CREATE OR ALTER PROCEDURE dbo.usp_GetInvoices
    @CustomerId INT,
    {status} CHAR(1) = 'P'{branch}
AS
BEGIN
    SET NOCOUNT ON;
    SELECT InvoiceId, Total, Notes FROM dbo.Invoice
    WHERE CustomerId = @CustomerId AND Status = {status}{branch_filter};
END
GO
"""
VIEW = """CREATE OR ALTER VIEW dbo.vw_OpenInvoices AS
SELECT InvoiceId, CustomerId, Total FROM dbo.Invoice WHERE Status = 'O';
GO
"""


def build(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    db = root / "db"
    (db / "procs").mkdir(parents=True, exist_ok=True)

    def run(*args, env=None):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, env={**os.environ, **(env or {})})

    def commit(author: str, date: str, msg: str):
        env = {"GIT_AUTHOR_NAME": author, "GIT_AUTHOR_EMAIL": f"{author.lower()}@example.com",
               "GIT_COMMITTER_NAME": author, "GIT_COMMITTER_EMAIL": f"{author.lower()}@example.com",
               "GIT_AUTHOR_DATE": f"{date}T10:00:00", "GIT_COMMITTER_DATE": f"{date}T10:00:00"}
        run("add", "-A")
        run("commit", "-q", "-m", msg, env=env)
        return env

    def write(tables_extra="", status="@Status", branch=False, notes="NVARCHAR(500)", view=True, body_comment=""):
        (db / "tables.sql").write_text(TABLES.format(extra=tables_extra).replace("NVARCHAR(500) NULL", f"{notes} NULL"), encoding="utf-8")
        proc = PROC.format(status=status, branch=",\n    @BranchId INT = NULL" if branch else "",
                           branch_filter=" AND (@BranchId IS NULL OR 1 = 1)" if branch else "")
        (db / "procs" / "usp_GetInvoices.sql").write_text(body_comment + proc, encoding="utf-8")
        v = db / "views.sql"
        if view:
            v.write_text(VIEW, encoding="utf-8")
        elif v.exists():
            v.unlink()

    run("init", "-q", "-b", "main")
    write()
    commit("Alice", "2026-01-10", "Initial billing schema")
    run("tag", "v1.0")
    write(tables_extra=",\n    DueDate DATE NULL")
    commit("Bob", "2026-02-03", "Add Invoice.DueDate")
    write(tables_extra=",\n    DueDate DATE NULL", branch=True)
    commit("Carol", "2026-02-20", "Filter invoices by branch")
    run("tag", "v1.1")

    run("checkout", "-q", "-b", "feature/status-code")
    write(tables_extra=",\n    DueDate DATE NULL", branch=True, status="@StatusCode")
    commit("Dan", "2026-03-05", "Rename @Status to @StatusCode for consistency")
    write(tables_extra=",\n    DueDate DATE NULL", branch=True, status="@StatusCode", body_comment="-- reformatted\n")
    commit("Dan", "2026-03-06", "Tidy procedure header")
    run("checkout", "-q", "main")
    env = {"GIT_AUTHOR_NAME": "Erin", "GIT_AUTHOR_EMAIL": "erin@example.com", "GIT_COMMITTER_NAME": "Erin",
           "GIT_COMMITTER_EMAIL": "erin@example.com", "GIT_AUTHOR_DATE": "2026-03-10T10:00:00",
           "GIT_COMMITTER_DATE": "2026-03-10T10:00:00"}
    run("merge", "-q", "--no-ff", "-m", "Merge feature/status-code", "feature/status-code", env=env)

    write(tables_extra=",\n    DueDate DATE NULL", branch=True, status="@StatusCode", body_comment="-- reformatted\n", notes="NVARCHAR(200)")
    commit("Bob", "2026-03-15", "Shorten invoice notes")
    (root / "README.md").write_text("billing database\n", encoding="utf-8")
    commit("Carol", "2026-03-20", "Docs")
    run("tag", "v1.2")
    write(tables_extra=",\n    DueDate DATE NULL", branch=True, status="@StatusCode", body_comment="-- reformatted\n",
          notes="NVARCHAR(200)", view=False)
    commit("Alice", "2026-04-01", "Remove unused open-invoices view")
    return root


if __name__ == "__main__":
    import sys
    print(build(Path(sys.argv[1])))
