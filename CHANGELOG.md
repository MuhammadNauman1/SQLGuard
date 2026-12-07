# Changelog

## 0.2.0
- Fixed packaging: `SKILL.md` now lives in `skills/sql-change-guardian/` beside `references/` and `scripts/`, so installed copies load and its links resolve.
- Scanner masks comments and string contents before matching; preserves line numbers.
- `UPDATE`/`DELETE` scope checks are statement-aware (no false alarm for `WHERE` on the next line; no false pass from a later statement's `WHERE`; handles T-SQL `DELETE t`, temp tables, triggers, FK actions, grants, MERGE/UPSERT).
- `missing-where-update` raised from MEDIUM to HIGH when the UPDATE has no WHERE and no JOIN.
- Dynamic SQL: detects variables built by concatenation and later executed; PostgreSQL `EXECUTE ... ||` and `format('%s')`.
- New rules: `drop-object`, `not-null-enforcement`, `rename`, `blocking-index-build`. `NOT NULL` detection handles `DECIMAL(18,2)` and multi-column `ADD`; MySQL `MODIFY`/`CHANGE` and bare `DROP col`.
- `--dialect` now changes behaviour; `auto` detects dialect per file. `implicit-commit-ddl` is MySQL-only and reported once per file.
- Exit code 2 for missing/unreadable paths without discarding other findings; UTF-16 input supported.
- Regression tests for every case above plus a skill-layout test.

## 0.1.0
- Initial cross-dialect SQL change review skill.
- Added offline heuristic scanner, references, examples, and tests.
