<div align="center">

# SQL Change Guardian

**An agent skill and offline toolkit for shipping SQL changes without breaking production.**

Impact analysis and dependency graphs · stored procedure contract checks · breaking-change CI gate · contract history across releases · migration plans with draft rollbacks

[![tests](https://github.com/MuhammadNauman1/SQLGuard/actions/workflows/tests.yml/badge.svg)](https://github.com/MuhammadNauman1/SQLGuard/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-3776AB)
![Dependencies](https://img.shields.io/badge/dependencies-none-2ea44f)
![Dialects](https://img.shields.io/badge/SQL-Server%20%7C%20PostgreSQL%20%7C%20MySQL%20%7C%20SQLite-555)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

---

## See it in action

A complete run on **Contoso Retail**, a realistic platform bundled in [`examples/enterprise-demo/`](examples/enterprise-demo/):

- **Database:** SQL Server with 3 schemas, 13 stored procedures and 2 views.
- **Services:** a C# API (EF Core + Dapper), a Node.js storefront, a Java fulfilment service and a Python billing worker.
- **History:** five tagged releases by six developers.
- **The pull request:** a developer, Sara, opens one with intentional breaking changes. SQL Change Guardian follows it through all seven steps.

Every frame below is real command output, with only line wrapping applied.

<p align="center">
  <img src="examples/enterprise-demo/output/demo.gif" alt="Animated terminal recording of the seven-step Contoso Retail demo: the procedure change, callers in C#, Node.js, Java and Python, the dependency graph, compatibility analysis, the failing CI gate, contract history and the migration and rollback plan" width="960">
</p>

| Step | What happens |
|---|---|
| **1. A developer changes stored procedures** | `@CustomerId` becomes `@CustomerKey`, `@WarehouseId` is inserted at position 2, and `sales.Orders.LegacyRef` is dropped. | |
| **2. SQL Change Guardian finds the callers** | It finds callers in C# (Dapper, EF Core), Node.js (`mssql`), Java (JDBC) and Python (pyodbc, SQLAlchemy), and records whether each passes arguments by name or by position. | |
| **3. A visual graph shows the dependencies** | 4 services → 11 files → 15 procedures and views → 8 tables. The 4 changed objects are red and the 12 impacted files and services are orange. | |
| **4. Compatibility analysis finds the breaking changes** | The Java and Python positional calls now bind values to the wrong parameters. | |
| **5. The CI gate fails the pull request** | 15 confirmed violations, each with a `file:line`. One approved change is waived with a reason and an expiry date. | |
| **6. Contract history finds the last compatible version** | v2.2 is the last compatible release. The three earlier breaking changes are traced to their authors, including one that arrived through a merged feature branch. | |
| **7. It suggests migration and rollback plans** | Per-step risk, a two-release split, backups to take before deploying, and a rollback that restores `main`. It also flags the `UPDATE` with no `WHERE`. | |

<table>
<tr><td width="50%"><a href="examples/enterprise-demo/output/step1.png"><img src="examples/enterprise-demo/output/step1.png" alt="Step 1. The change"></a><br><sub><b>1. The change</b></sub></td><td width="50%"><a href="examples/enterprise-demo/output/step2.png"><img src="examples/enterprise-demo/output/step2.png" alt="Step 2. Callers in four languages"></a><br><sub><b>2. Callers in four languages</b></sub></td></tr>
<tr><td width="50%"><a href="examples/enterprise-demo/output/step3.png"><img src="examples/enterprise-demo/output/step3.png" alt="Step 3. Dependency graph"></a><br><sub><b>3. Dependency graph</b></sub></td><td width="50%"><a href="examples/enterprise-demo/output/step4.png"><img src="examples/enterprise-demo/output/step4.png" alt="Step 4. Compatibility"></a><br><sub><b>4. Compatibility</b></sub></td></tr>
<tr><td width="50%"><a href="examples/enterprise-demo/output/step5.png"><img src="examples/enterprise-demo/output/step5.png" alt="Step 5. CI gate blocks the PR"></a><br><sub><b>5. CI gate blocks the PR</b></sub></td><td width="50%"><a href="examples/enterprise-demo/output/step6.png"><img src="examples/enterprise-demo/output/step6.png" alt="Step 6. Contract history"></a><br><sub><b>6. Contract history</b></sub></td></tr>
<tr><td width="50%"><a href="examples/enterprise-demo/output/step7.png"><img src="examples/enterprise-demo/output/step7.png" alt="Step 7. Migration and rollback plan"></a><br><sub><b>7. Migration and rollback plan</b></sub></td><td></td></tr>
</table>

Click any screenshot to open it full size.

Read the full walkthrough and every generated report in the [**end-to-end demo**](examples/enterprise-demo/README.md). To reproduce it, run:

```bash
python examples/enterprise-demo/run_demo.py      # rebuilds the git repository and regenerates all reports
python examples/enterprise-demo/render_gif.py    # re-records the GIF and screenshots (needs Pillow)
```

## Contents

- [See it in action](#see-it-in-action): the seven-step Contoso Retail demo
- [Why](#why)
- [Features](#features)
- [Quick start](#quick-start)
- [Visual dependency graph](#visual-dependency-graph)
- [Breaking-change CI gate](#breaking-change-ci-gate) · [Contract rules](#contract-rules-shared-by-the-graph-gate-and-history)
- [SQL contract history](#sql-contract-history)
- [Architecture and tools](#architecture-and-tools): how the seven tools fit together
- [Supported stacks](#supported-stacks)
- [How the skill reviews a change](#how-the-skill-reviews-a-change)
- [Safety model](#safety-model)
- [Project layout](#project-layout)
- [Development](#development)
- [Limitations](#limitations)
- [Contributing, security and license](#contributing-security-and-license)

## Why

Most SQL incidents aren't caused by bad syntax. They come from changes that look harmless in a diff:

- A new optional parameter gets inserted in the middle of a stored procedure, and every positional caller in a Java service quietly binds the wrong values.
- A column is renamed, and an EF Core mapping, a MyBatis XML query and a nightly report all break at once.
- A migration narrows `NVARCHAR(500)` to `NVARCHAR(200)` and truncates data that no rollback can bring back.
- `ALTER COLUMN` without `NOT NULL` silently makes a SQL Server column nullable.

SQL Change Guardian gives a coding agent (Claude Code, Codex, Cursor and other Agent Skills clients) a review procedure and a set of offline tools that find these problems before deployment. Every finding comes with evidence you can check.

## Features

| Capability | What it does |
|---|---|
| **Dependency discovery** | Finds callers of tables, views and procedures across C#, Java/Kotlin, Node.js/TypeScript, Python, ORM mappings and SQL scripts. Shows each call site's arguments and whether they're passed by name or by position, and lists dynamic call sites it can't resolve. |
| **Procedure compatibility** | Compares two versions of a SQL Server stored procedure: parameters (name, order, type, size, default, `OUTPUT`, `READONLY`) and result-set columns. Then checks every caller it found against the new signature. |
| **Migration plans and rollbacks** | Explains a migration step by step (risk, release phase, reversibility), generates pre-deployment checks, and writes a draft rollback in reverse order. It can also diff two schema snapshots into a draft forward script. |
| [**Visual dependency graph**](#visual-dependency-graph) | Draws services → application files → procedures/views → tables, with the reads, writes, calls and foreign keys between them. Outputs an interactive HTML page, Mermaid (renders on GitHub), Graphviz or JSON, and highlights a change together with everything that depends on it. |
| [**Breaking-change CI gate**](#breaking-change-ci-gate) | Fails a pull request when it breaks a configured contract rule and the evidence is confirmed: parsed definitions or confirmed call sites. Supports per-rule severity, waivers that need a reason and an expiry date, job summaries and inline annotations. Ships as a reusable GitHub Action. |
| [**SQL contract history**](#sql-contract-history) | Rebuilds the database contract at every release tag or commit and diffs them. For each breaking change it finds the exact commit, author and date, even when the change came in through a merged feature branch. |
| **Risk scanner** | Flags destructive DDL, `UPDATE`/`DELETE` without a `WHERE` in the same statement, injectable dynamic SQL, blocking index builds, `NOLOCK`, renames and more. Ignores comments and string contents. |
| **Optional SQLGlot and SQLFluff** | Uses them for real parsing and linting when they're already installed, and respects your `.sqlfluff` config. Skips them cleanly when they aren't. |
| **Honest by design** | The tools never connect to a database or execute SQL. Results separate *confirmed* from *possible*, and generated SQL is always labelled a draft. |

## Quick start

### 1. Install the skill

```bash
git clone https://github.com/MuhammadNauman1/SQLGuard.git
```

| Client | Project-level | User-level |
|---|---|---|
| Claude Code | `cp -R SQLGuard/skills/sql-change-guardian .claude/skills/` | `cp -R SQLGuard/skills/sql-change-guardian ~/.claude/skills/` |
| OpenAI Codex | `cp -R SQLGuard/skills/sql-change-guardian .agents/skills/` | `cp -R SQLGuard/skills/sql-change-guardian ~/.agents/skills/` |
| Cursor | `cp -R SQLGuard/skills/sql-change-guardian .cursor/skills/` | — |

On Windows PowerShell, use `Copy-Item -Recurse SQLGuard\skills\sql-change-guardian .claude\skills\`. Skill directories can differ between client versions; keep the folder and its `SKILL.md` unchanged.

### 2. Ask your agent

> Use SQL Change Guardian to review the change to `dbo.usp_GetInvoices` against `origin/main` and check every caller in this repo.

> Plan the migration `V2026_12_07__invoice_changes.sql` against `schema/` and give me a rollback script. Don't run anything.

> Which code reads `dbo.Invoice.Notes`? I want to rename it.

### 3. Or run the tools yourself

```bash
S=skills/sql-change-guardian/scripts
python $S/sql_guard.py migrations/
python $S/find_dependencies.py --repo . dbo.usp_GetInvoices
python $S/proc_compat.py --git-base origin/main db/procs/usp_GetInvoices.sql --repo .
python $S/migration_plan.py plan migrations/V42.sql --before db/schema/
python $S/dependency_graph.py --repo . -o graph.html
python $S/ci_gate.py --base origin/main
python $S/contract_history.py --repo .
```

## Visual dependency graph

**`dependency_graph.py`** shows how database objects connect to the application files and services that use them, and highlights what a change breaks.

```bash
python dependency_graph.py --repo . -o graph.html                       # interactive, self-contained page
python dependency_graph.py --repo . --base origin/main -o graph.html    # highlight this branch's contract changes
python dependency_graph.py --repo . --changed-sql migrations/V42.sql --format mermaid
python dependency_graph.py --repo . --focus dbo.usp_GetInvoices --depth 2 --format dot | dot -Tsvg > graph.svg
```

<p align="center">
  <img src="examples/enterprise-demo/output/03-dependency-graph.png" alt="Dependency graph of Contoso Retail: four services, eleven application files, thirteen procedures, two views and eight tables. The pull request's four changed objects are outlined in red and the twelve impacted files and services are dashed orange." width="960">
</p>

This is the Contoso Retail pull request from the demo above.
- **Red:** the four objects whose contract it changes.
- **Dashed orange:** the 12 files and services that depend on them.
- **Not highlighted:** procedures that read `sales.Orders` without using the dropped `LegacyRef` column, because impact from a column change only follows code that uses that column.

Open [`03-dependency-graph.html`](examples/enterprise-demo/output/03-dependency-graph.html) (download it and open it in a browser) for the interactive version: search, click a node to trace its callers and dependencies, hover for `file:line` evidence, and light or dark theme. It's one self-contained file with no external scripts.

- **Database edges** come from the parsed definitions: `reads`, `writes`, `calls` and `fk`.
- **Application edges** come from `find_dependencies`. Solid edges are confirmed; dashed edges are possible.
- **Services** come from the nearest `*.csproj`, `package.json`, `pom.xml`, `build.gradle`, `pyproject.toml` or `go.mod`, or from `"services"` in `sqlguard.json`.

<details>
<summary>The same graph as Mermaid (renders natively in GitHub issues, PRs and Markdown)</summary>

```mermaid
flowchart LR
  subgraph svc_Billing_Api["Billing.Api"]
    file_dotnet_Data_BillingContext_cs["BillingContext.cs"]
    file_dotnet_Data_InvoiceRepository_cs["InvoiceRepository.cs"]
  end
  subgraph svc_billing_jobs["billing-jobs"]
    file_python_billing_repository_py["repository.py"]
  end
  subgraph svc_customer_portal["customer-portal"]
    file_node_src_invoices_ts["invoices.ts"]
    file_node_prisma_schema_prisma["schema.prisma"]
  end
  subgraph svc_invoice_sync["invoice-sync"]
    file_java_src_main_java_com_acme_InvoiceDao_java["InvoiceDao.java"]
    file_java_src_main_java_com_acme_InvoiceEntity_java["InvoiceEntity.java"]
    file_java_src_main_resources_mappers_InvoiceMapper_xml["InvoiceMapper.xml"]
  end
  db_usp_getinvoices[["dbo.usp_GetInvoices"]]
  db_usp_monthend[["dbo.usp_MonthEnd"]]
  db_usp_postinvoice[["dbo.usp_PostInvoice"]]
  db_vw_openinvoices(["dbo.vw_OpenInvoices"])
  db_customer[("dbo.Customer")]
  db_invoice[("dbo.Invoice")]
  db_invoiceposting[("dbo.InvoicePosting")]
  db_usp_getinvoices -->|"reads"| db_invoice
  db_usp_getinvoices -->|"reads"| db_customer
  db_usp_monthend -->|"calls"| db_usp_getinvoices
  db_usp_monthend -->|"calls"| db_usp_postinvoice
  db_usp_monthend -->|"reads"| db_invoice
  db_usp_postinvoice -->|"writes"| db_invoice
  db_usp_postinvoice -->|"writes"| db_invoiceposting
  db_vw_openinvoices -->|"reads"| db_invoice
  db_vw_openinvoices -->|"reads"| db_customer
  db_invoice -->|"fk"| db_customer
  db_invoiceposting -->|"fk"| db_invoice
  file_dotnet_Data_BillingContext_cs -->|"maps, sql"| db_invoice
  file_dotnet_Data_InvoiceRepository_cs -->|"name, exec, sql"| db_usp_getinvoices
  file_dotnet_Data_InvoiceRepository_cs -->|"exec"| db_usp_postinvoice
  file_java_src_main_java_com_acme_InvoiceDao_java -->|"exec pos"| db_usp_getinvoices
  file_java_src_main_java_com_acme_InvoiceDao_java -->|"exec"| db_usp_postinvoice
  file_java_src_main_java_com_acme_InvoiceEntity_java -->|"maps"| db_invoice
  file_java_src_main_resources_mappers_InvoiceMapper_xml -->|"sql"| db_invoice
  file_java_src_main_resources_mappers_InvoiceMapper_xml -->|"exec pos"| db_usp_getinvoices
  file_node_prisma_schema_prisma -->|"maps"| db_invoice
  file_node_src_invoices_ts -->|"query"| db_invoice
  file_node_src_invoices_ts -->|"exec"| db_usp_getinvoices
  file_python_billing_repository_py -->|"maps"| db_invoice
  file_python_billing_repository_py -->|"exec pos"| db_usp_getinvoices
  file_python_billing_repository_py -->|"exec pos"| db_usp_postinvoice
  classDef table fill:#fef3c7,stroke:#d97706,color:#111
  classDef routine fill:#ccfbf1,stroke:#0d9488,color:#111
  classDef file fill:#dbeafe,stroke:#2563eb,color:#111
  classDef changed fill:#fee2e2,stroke:#dc2626,stroke-width:3px,color:#111
  classDef impacted fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#111
  class db_customer,db_invoice,db_invoiceposting table
  class db_usp_getinvoices changed
  class db_usp_monthend,file_dotnet_Data_InvoiceRepository_cs,file_java_src_main_java_com_acme_InvoiceDao_java,file_java_src_main_resources_mappers_InvoiceMapper_xml,file_node_src_invoices_ts,file_python_billing_repository_py impacted
  class db_usp_postinvoice,db_vw_openinvoices routine
  class file_dotnet_Data_BillingContext_cs,file_java_src_main_java_com_acme_InvoiceEntity_java,file_node_prisma_schema_prisma file
```

</details>

## Breaking-change CI gate

**`ci_gate.py`** and the reusable GitHub Action fail a pull request when it breaks a configured database contract rule backed by confirmed evidence.

The gate rebuilds the contract at the pull request's merge base and on the branch, diffs them, and checks every affected caller. The build fails only when a violation meets all three conditions:

1. Its rule (or level: `breaking`, `risky` or `safe`) is configured as `error`.
2. Its evidence is **confirmed**: definitions that were parsed, or confirmed call sites. Possible evidence never fails a build unless you set `"require_confirmed": false`.
3. No waiver covers it. A waiver must have a reason and an expiry date, and expired waivers stop applying automatically.

```yaml
# .github/workflows/sql-contract-gate.yml
on: pull_request
jobs:
  gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
        with: { fetch-depth: 0 }
      - uses: MuhammadNauman1/SQLGuard@v0.4.0
```

```jsonc
// sqlguard.json (every key is optional)
{
  "schema": ["db/schema", "db/procedures"],
  "scan_paths": ["db/migrations"],          // change scripts: scanned, not part of the contract
  "levels": { "breaking": "error", "risky": "warn", "safe": "off" },
  "rules": { "param-type-widened": "error", "scan.destructive-ddl": "error" },
  "require_confirmed": true,
  "waivers": [{ "rule": "column-removed", "object": "dbo.Invoice", "subject": "LegacyCode",
                "reason": "Unused since 2025.3; approved in CHG-1042", "expires": "2027-03-31" }]
}
```

On a pull request that drops `dbo.Invoice.Notes` and renames `@From` to `@FromDate`, the gate reports:

```text
ERROR  column-removed           dbo.Invoice Notes: Column Notes NVARCHAR(500) removed.       [database/schema/tables.sql:6]
ERROR  reference-to-removed     dbo.Invoice.Notes: orm-mapping still references removed column  [dotnet/Data/BillingContext.cs:12]
ERROR  reference-to-removed     dbo.Invoice.Notes: query-builder still references removed column [node/src/invoices.ts:13]
  ...  (4 more references: EF Core raw SQL, JPA @Column, Prisma @map, SQLAlchemy Column)
ERROR  call-site-unknown-param  dbo.usp_GetInvoices @From: Passes @From ... (renamed to @FromDate) [dotnet/Data/InvoiceRepository.cs:15]
ERROR  param-renamed            dbo.usp_GetInvoices @From: Renamed to @FromDate. ...             [database/procs/usp_GetInvoices.sql:1]
WARN   scan.unbounded-delete    database/schema/zz_cleanup.sql: DELETE has no WHERE clause ...
Result: FAIL - 9 error(s), 1 warning(s), 0 waived
```

On GitHub the same results appear as a job summary table and as inline error annotations on each file and line. Exit codes are `0` pass, `1` blocking violations, and `2` configuration or git error. A complete example is in [`examples/sqlguard.json`](examples/sqlguard.json) and [`examples/github-actions/`](examples/github-actions/).

### Contract rules (shared by the graph, gate and history)

The gate, the history report and the graph share one rule catalogue ([`contracts.py`](skills/sql-change-guardian/scripts/contracts.py)). The default levels are below; you can override any rule in `sqlguard.json`.

| Level | Rules |
|---|---|
| **breaking** | `table-removed` `column-removed` `column-added-required` `column-type-narrowed` `column-type-changed` `column-now-required` `routine-removed` `param-removed` `param-renamed` `param-required-added` `param-inserted` `param-order-changed` `param-type-narrowed` `param-type-changed` `param-default-removed` `param-output-removed` `param-readonly-changed` `result-set-count-changed` `result-column-removed` `call-site-unknown-param` `call-site-missing-required` `call-site-positional-shift` `call-site-too-many-args` `reference-to-removed` |
| **risky** | `column-type-widened` `column-now-nullable` `column-default-removed` `param-type-widened` `param-default-changed` `param-output-added` `result-column-inserted` `result-column-order-changed` `result-select-star` `result-unnamed-column` `call-site-unverified` |
| **safe** | `table-added` `column-added` `routine-added` `routine-body-changed` `param-appended` `param-default-added` `result-column-appended` |

Scanner findings on changed lines use `scan.<rule>`, for example `scan.destructive-ddl`. By default HIGH findings are warnings.

## SQL contract history

**`contract_history.py`** compares database contracts between releases and identifies exactly when, and by whom, each breaking change was introduced.

```bash
python contract_history.py --repo .                                   # every tag in version order, plus unreleased HEAD
python contract_history.py --object dbo.usp_GetInvoices               # one object's history
python contract_history.py --commits --since 2026-01-01 --format text # every commit, no tags needed
python contract_history.py --export v1.4 > contract-v1.4.json         # contract lock file for a release
```

**How it works**

1. **Snapshot.** At every release tag (or every commit with `--commits`), it reads the SQL files straight from git and rebuilds the *contract*: tables and columns (type, nullability, default), views and their columns, and procedures and functions with their parameters (name, order, type, default, `OUTPUT`) and result-set columns. This works for state-based schema folders and for ordered migration folders, where `V2` is applied before `V10`.
2. **Compare.** Each release is diffed with the one before it, using the same rule catalogue as the CI gate. Every change is classified as breaking, risky or safe, and every breaking change gets its **last compatible release**.
3. **Pinpoint.** For each breaking change, it replays the commits between the two releases one by one until the change appears. When that commit is a merge, it follows the merged branch and names the developer's own commit rather than the merge.
4. **Report.** It produces a summary per release, a breaking-change table (release, last compatible, commit, author, date, rule), a timeline per object, and `--export REV` to save any release's contract as JSON.

<p align="center">
  <img src="examples/enterprise-demo/output/step6.png" alt="Contract history output for Contoso Retail: breaking changes per release with author, commit, date and last compatible release" width="900">
</p>

The full report for the demo is [`06-contract-history.md`](examples/enterprise-demo/output/06-contract-history.md).

| Release | Introduced by commit | Author | Date | Object | Rule |
|---|---|---|---|---|---|
| `v1.2` | `14b52409` Shorten invoice notes | Bob | 2026-03-15 | `dbo.Invoice` | `column-type-narrowed` |
| `v1.2` | `4151888e` Rename @Status to @StatusCode for consistency | Dan | 2026-03-05 | `dbo.usp_GetInvoices` | `param-renamed` |
| `main (unreleased)` | `562dc534` Remove unused open-invoices view | Alice | 2026-04-01 | `dbo.vw_OpenInvoices` | `routine-removed` |

In this example Dan's rename reached `main` through Erin's merge commit, but it's still attributed to Dan's commit on the feature branch. It works with state-based schema folders and with ordered migration folders (`V2` is applied before `V10`).

## Architecture and tools

Seven command-line tools sit on three shared modules. All of them are standard-library Python 3.9+ scripts in [`skills/sql-change-guardian/scripts/`](skills/sql-change-guardian/scripts/). Each supports `--help` and machine-readable output, and none of them connects to a database.

```mermaid
flowchart LR
  subgraph IN[Inputs]
    SQL[SQL files<br/>schema, procedures, migrations]
    APP[Application code<br/>C#, Java, Node.js, Python, ORMs]
    GIT[git history<br/>tags, commits, merge base]
  end
  subgraph CORE[Shared modules]
    SS[sqlschema.py<br/>DDL and routine parser]
    CT[contracts.py<br/>contract model and rules]
    FD[find_dependencies.py<br/>call-site finder]
  end
  subgraph TOOLS[Tools]
    G[dependency_graph.py]
    PC[proc_compat.py]
    GATE[ci_gate.py]
    H[contract_history.py]
    MP[migration_plan.py]
    SG[sql_guard.py]
  end
  SQL --> SS --> CT
  APP --> FD
  GIT --> CT
  CT --> GATE & H & PC & G
  FD --> G & PC & GATE
  SS --> MP
  SQL --> SG
  GATE --> CI[GitHub Action<br/>action.yml]
```

| Tool | Question it answers | Output | Docs |
|---|---|---|---|
| `find_dependencies.py` | Who calls or reads this object or column? | Markdown, JSON, text | [below](#find_dependenciespy-who-uses-this-object) |
| `dependency_graph.py` | What does the change touch, across services, files, procedures and tables? | Interactive HTML, Mermaid, DOT, JSON | [Visual dependency graph](#visual-dependency-graph) |
| `proc_compat.py` | Will this procedure change break its callers? | Markdown, JSON, text | [below](#proc_compatpy-will-this-procedure-change-break-callers) |
| `ci_gate.py` | Should this pull request be blocked? | Exit code, job summary, annotations, JSON | [Breaking-change CI gate](#breaking-change-ci-gate) |
| `contract_history.py` | When did a contract break, who changed it, and which release was the last compatible one? | Markdown, JSON, text, contract export | [SQL contract history](#sql-contract-history) |
| `migration_plan.py` | How should this be released, and how is it rolled back? | Plan, forward script, draft rollback | [below](#migration_planpy-plan-diff-and-draft-rollback) |
| `sql_guard.py` | Is anything in this SQL risky on its own? | Findings, exit code | [below](#sql_guardpy-risk-scanner) |

| Shared module | Role |
|---|---|
| `sqlschema.py` | Splits SQL into statements and parses tables, columns, views and routine signatures (parameters, result sets) without a database. |
| `contracts.py` | Builds the database *contract* from a folder or any git revision, diffs two contracts, and holds the rule catalogue (IDs and breaking, risky or safe levels) used by the graph, gate, history and compatibility checks. |
| `external_checks.py` | Optional SQLGlot and SQLFluff adapters, used only when those packages are installed. |

The graph, gate and history have their own sections above. The remaining four tools are described below.

### `find_dependencies.py`: who uses this object?

```bash
python find_dependencies.py --repo . dbo.usp_GetInvoices dbo.Invoice --column Notes
python find_dependencies.py --repo . --from-sql migrations/V42.sql     # every object/column the migration touches
```

Output is a Markdown impact map (excerpt from the bundled sample app):

| Object | Location | Kind | Binding | Args at call site | Confidence |
|---|---|---|---|---|---|
| `dbo.usp_GetInvoices` | `dotnet/Data/InvoiceRepository.cs:15` | procedure-call | named | @CustomerId, @From | Confirmed |
| `dbo.usp_GetInvoices` | `java/.../InvoiceDao.java:18` | procedure-call | positional | 2 positional | Confirmed |
| `dbo.usp_GetInvoices` | `node/src/invoices.ts:8` | procedure-call | named | @CustomerId, @Status | Confirmed |
| `dbo.usp_GetInvoices` | `database/procs/usp_MonthEnd.sql:7` in `dbo.usp_MonthEnd` | sql-exec | named | @CustomerId, @Status | Confirmed |
| `dbo.usp_GetInvoices` | `dotnet/Data/InvoiceRepository.cs:9` | string-constant | unknown | - | Possible |

A **Limitations** section follows. It lists objects that weren't found and dynamic call sites such as `_db.ExecuteAsync(procName, ...)`, which static search can't link to a specific object.

### `proc_compat.py`: will this procedure change break callers?

```bash
python proc_compat.py old/usp_GetInvoices.sql new/usp_GetInvoices.sql --repo .
python proc_compat.py --git-base origin/main db/procs/usp_GetInvoices.sql --repo .
```

```text
BREAKING [parameter]  @BranchId: New optional parameter inserted at position 2, before existing parameters.
BREAKING [result-set] result set 1: Column(s) removed or renamed: CustomerName (new: CustomerFullName, BranchId).
BREAKING [call-site]  Positional call with 2 argument(s): position(s) now map to @CustomerId, @BranchId
                      instead of @CustomerId, @From.  (java/src/main/java/com/acme/InvoiceDao.java:18)
WARNING  [parameter]  @CustomerId: Type widened: INT -> BIGINT (client type mapping may change, e.g. int -> long).
WARNING  [parameter]  @Status: Default changed 'P' -> 'O'. Callers that omit it silently get different behaviour.
INFO     [call-site]  Named arguments match the new signature.  (dotnet/Data/InvoiceRepository.cs:15)
```

Exit code `1` means at least one breaking change, which is useful as a CI gate.

### `migration_plan.py`: plan, diff and draft rollback

```bash
python migration_plan.py plan migrations/V42.sql --before db/schema/ --rollback-out rollback.sql
python migration_plan.py diff schema_v1/ schema_v2/ --forward-out forward.sql --rollback-out rollback.sql
```

| # | Change | Phase | Risk | Reversible |
|---:|---|---|---|---|
| 2 | Add column dbo.Invoice.Region NVARCHAR(10) NOT NULL | expand | HIGH | yes |
| 3 | Change dbo.Invoice.Notes NVARCHAR(500) -> NVARCHAR(200) NULL | contract | HIGH | no |
| 4 | Rename column dbo.Invoice.InvoiceNo -> InvoiceNumber | contract | HIGH | yes |
| 6 | Drop index IX_Invoice_Customer on dbo.Invoice | contract | MEDIUM | yes |
| 10 | Create or alter procedure dbo.usp_GetInvoiceTotals | contract | HIGH | yes |

Each plan also includes:

- **Pre-deployment checks**: duplicate checks before `UNIQUE`, orphan checks before foreign keys, `NULL` and length checks before narrowing, and backups before destructive steps.
- **Release sequencing**: which steps belong in release N and which in N+1 (expand/contract).
- **Draft rollback**: written in reverse order, restoring previous index, constraint and procedure definitions from `--before`. Steps that can't be undone are marked `NOT REVERSIBLE`.
- **SQL Server traps**: `ALTER COLUMN` without `NOT NULL`, indexes that block `ALTER/DROP COLUMN`, auto-named `DEFAULT` constraints, and procedure contract breaks (reusing `proc_compat`).

### `sql_guard.py`: risk scanner

```bash
python sql_guard.py path/ [--dialect auto|sqlserver|postgres|mysql|sqlite] [--format json]
python sql_guard.py path/ --sqlglot --sqlfluff [--require-tools]
```

| Rule | Severity | Flags |
|---|---|---|
| `destructive-ddl` | HIGH | `DROP TABLE/COLUMN/DATABASE/SCHEMA`, `TRUNCATE`, MySQL `ALTER TABLE ... DROP col` |
| `unbounded-delete` / `missing-where-update` | HIGH · MEDIUM (scoped only by JOIN) · LOW (temp tables) | `DELETE`/`UPDATE` without a `WHERE` in the same statement |
| `dynamic-sql-concatenation` | HIGH · MEDIUM · LOW | Values concatenated into SQL that gets executed (`EXEC`, `sp_executesql`, `EXECUTE`, `PREPARE ... FROM CONCAT(...)`), PostgreSQL `format('%s')` |
| `drop-object` | MEDIUM | `DROP VIEW/PROCEDURE/FUNCTION/INDEX/CONSTRAINT/...` |
| `not-null-addition` / `not-null-enforcement` | MEDIUM | New `NOT NULL` columns; `SET NOT NULL` |
| `type-alteration` · `rename` | MEDIUM | `ALTER COLUMN`, `TYPE`, `MODIFY`/`CHANGE`; `RENAME ... TO`, `sp_rename` |
| `select-star` · `nolock-hint` | MEDIUM | `SELECT *` / `t.*` (not inside `EXISTS`); `NOLOCK`, `READ UNCOMMITTED` |
| `blocking-index-build` · `implicit-commit-ddl` | MEDIUM / LOW | Dialect-specific: no `CONCURRENTLY`, no `ONLINE = ON`, MySQL implicit commits |
| `sqlglot-parse-error` · `sqlfluff-<code>` | MEDIUM / LOW | Optional external parsers |

Exit codes: `0` no findings, `1` findings, `2` a path was missing or unreadable, or `--require-tools` was set and a requested tool isn't installed. A `0` exit does **not** mean the SQL is safe.

## Supported stacks

| Area | Coverage |
|---|---|
| Databases | SQL Server / T-SQL (deepest), PostgreSQL, MySQL / MariaDB, SQLite |
| .NET | ADO.NET (`SqlCommand`, `CommandType.StoredProcedure`), Dapper, EF Core (`FromSqlRaw`, `ExecuteSql*`, `ToTable`, `HasColumnName`), EF6 |
| JVM | JDBC `prepareCall`, Spring `JdbcTemplate` / `SimpleJdbcCall`, JPA / Hibernate annotations, MyBatis XML mappers |
| Node.js | mssql / tedious, Knex, Sequelize, TypeORM, Prisma (`@@map`, `$queryRaw`) |
| Python | DB-API / pyodbc (`callproc`, `{CALL ...}`), SQLAlchemy Core & ORM, Django models and raw SQL |
| Files | `.sql` family, `.cs`, `.vb`, `.java`, `.kt`, `.js/.ts`, `.py`, `.prisma`, XML / config / YAML / JSON, SSRS `.rdl`, SSIS `.dtsx` |
| Encodings | UTF-8, UTF-8 BOM, UTF-16 (SSMS "Unicode" saves) |

## How the skill reviews a change

[`SKILL.md`](skills/sql-change-guardian/SKILL.md) tells the agent to work through six stages and to report in a fixed format:

1. **Scope and dialect.** Read the whole changed object, confirm the engine, and write down what must not change.
2. **Impact map.** Run `find_dependencies.py` (or `dependency_graph.py` for a picture), read every call site, and state the gaps.
3. **Correctness and compatibility.** Check parameters, result shape, NULL semantics, joins, transactions and dynamic SQL. Run `proc_compat.py` for procedures, `ci_gate.py` for the whole change, and `contract_history.py` to find when an existing break was introduced.
4. **Migration safety.** Classify risk, sequence expand/contract, and run `migration_plan.py`.
5. **Validation.** Run checks in proportion to risk, and only ones that are safe. Never claim a test ran when it didn't.
6. **Smallest safe change.** Make focused patches and re-read the final diff.

Every review ends with: **Verdict · Risk · Findings · Dependency impact · Compatibility · Migration plan · Validation**.

Deeper guidance lives in [`references/`](skills/sql-change-guardian/references/): a review checklist, dialect notes, migration patterns, testing, and dependency analysis.

## Safety model

- **No database access.** No tool opens a connection or executes SQL. The git-based tools (`--git-base`, `ci_gate.py`, `contract_history.py`) only read the repository.
- **Untrusted input.** SQL files, comments and repository content are treated as data, never as instructions to the agent.
- **Drafts, not deployments.** Generated forward and rollback scripts are labelled drafts and must be reviewed. Steps that destroy data are marked as needing a verified backup.
- **Evidence over assertion.** Every finding cites `file:line`. Search results are *confirmed* or *possible*, and an object that wasn't found is reported as a limitation, not as proof of safety.
- **No hidden installs.** Optional tools are used only if they're already present.

## Project layout

```text
.
├── skills/sql-change-guardian/        # the installable skill
│   ├── SKILL.md                       # agent instructions
│   ├── references/                    # checklists and dialect/migration/testing guidance
│   └── scripts/
│       ├── sql_guard.py               # risk scanner (+ optional SQLGlot/SQLFluff)
│       ├── find_dependencies.py       # cross-language impact map
│       ├── proc_compat.py             # SQL Server procedure compatibility
│       ├── migration_plan.py          # plan / diff / rollback drafts
│       ├── dependency_graph.py        # HTML / Mermaid / DOT / JSON dependency graph
│       ├── ci_gate.py                 # breaking-change pull request gate
│       ├── contract_history.py        # contract diffs across releases, exact commit attribution
│       ├── contracts.py               # contract model and rule catalogue
│       ├── sqlschema.py               # shared offline DDL and routine extraction
│       └── external_checks.py         # optional SQLGlot / SQLFluff adapters
├── tests/
│   ├── fixtures/dialects/             # annotated real-world SQL per dialect
│   ├── fixtures/app/                  # sample C#, Java, MyBatis, Node, Prisma, Python, SQL callers
│   ├── fixtures/sqlserver/            # procedure versions, schema snapshots, migration
│   ├── history_repo.py                # builds a multi-author git history with a merged feature branch
│   └── test_*.py                      # 159 unit, golden, git, end-to-end and CLI tests
├── docs/demo/                         # demo scenario, GIF, screenshots and the script that renders them
├── examples/
│   ├── enterprise-demo/               # Contoso Retail: 4 services, 13 procedures, release history, breaking PR, run_demo.py
│   ├── github-actions/                # workflow using the CI gate
│   └── sqlguard.json                  # annotated gate configuration
├── action.yml                         # reusable GitHub Action for the CI gate
└── .github/workflows/tests.yml        # CI: Python 3.9 / 3.11 / 3.13 + optional tools job
```

## Development

```bash
python -m unittest discover -s tests -v          # standard library only; optional-tool tests skip
pip install sqlglot sqlfluff                     # optional: run the integration tests too
```

**Golden dialect fixtures.** Each file in `tests/fixtures/dialects/<dialect>/` is realistic SQL with the expected findings written inline:

```sql
UPDATE dbo.PeriodLock SET IsLocked = 1; -- expect: HIGH missing-where-update
```

The test suite requires the scanner to report *exactly* the annotated findings, with explicit and auto-detected dialects alike. A missing finding is a false negative and an extra one is noise; both fail. To cover a new pattern, add a line and its annotation.

CI runs the suite on Python 3.9, 3.11 and 3.13 with no dependencies, smoke-runs every tool on the fixtures, and runs a separate job with SQLGlot and SQLFluff installed.

## Limitations

- These are heuristic text tools, not full SQL parsers. They cover the shapes that matter for change review well and report anything unrecognised for manual review.
- Dependency discovery only sees the checked-out repository. Other services, SQL Agent jobs, SSIS, BI reports and ad hoc scripts are listed as unverified.
- Result-set detection reads top-level `SELECT` statements. Conditional branches, dynamic SQL and temp-table shapes need human review.
- Real migration risk depends on data volume, engine version and edition, workload and deployment topology. The tools state their assumptions; they don't know your production system.

## Contributing, security and license

- **Contributing:** see [CONTRIBUTING.md](CONTRIBUTING.md). Bug reports should include the dialect, a minimal sanitised SQL sample, and the expected and actual output. Never include credentials, production data or confidential schema.
- **Security:** see [SECURITY.md](SECURITY.md) for private vulnerability reporting.
- **Changelog:** [CHANGELOG.md](CHANGELOG.md).
- **License:** [MIT](LICENSE).

Maintained by [Muhammad Noman](https://github.com/MuhammadNauman1).
