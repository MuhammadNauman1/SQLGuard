# Migration safety patterns

## Risk classification

**Low:** additive, metadata-only or operationally small change with known engine behavior, no destructive rewrite, and verified compatibility.

**Medium:** potentially blocking DDL, data backfill, new constraint, index change, or application/database coordination whose impact depends on table size and workload.

**High:** destructive or lossy change, table rewrite, long-running data transformation, key/type/column removal, broad locking, irreversible conversion, or a migration that cannot coexist with the currently deployed application.

Risk is contextual. State assumptions and what evidence is missing.

## Expand/contract

For a rename or incompatible contract change, prefer multiple releases:

1. Expand: add the new column/table/API shape without removing the old one.
2. Deploy application code that can read/write both shapes, or dual-write with a defined consistency strategy.
3. Backfill existing rows in bounded, restartable batches.
4. Validate row counts, nulls, duplicates, and consistency.
5. Switch reads to the new shape.
6. Observe production behavior.
7. Contract in a later release: remove obsolete structures only after all old consumers are gone.

Do not suggest a one-release rename if old and new application versions may overlap.

## Required column
- Add nullable or with a safe constant default using engine/version-aware strategy.
- Backfill in batches with checkpoints and throttling.
- Validate no NULL remains.
- Add/enforce `NOT NULL` in a separately assessed step.
- Ensure application writes the value before enforcement.

## Unique or foreign-key constraint
- Precheck duplicates/orphans.
- Decide remediation for conflicting existing rows; do not silently delete or merge data.
- Consider staged/unvalidated constraint options where supported.
- Assess lock and validation cost on production-sized data.

## Type conversion
- Profile existing values and invalid/out-of-range data.
- Define rounding, truncation, timezone, encoding, and overflow behavior.
- Prefer a shadow column and controlled backfill for risky conversions.
- Keep rollback limitations explicit; lossy conversion may be irreversible.

## Index changes
- Inspect existing indexes and query workload before recommending changes.
- Assess build algorithm, lock mode, disk usage, replication lag, and write overhead.
- Consider concurrent/online options only when supported by exact engine/version.
- Define how success will be measured (actual plan and representative workload).

## Generated plans

`scripts/migration_plan.py plan MIGRATION --before SCHEMA` (or `diff BEFORE AFTER`) produces, per statement: risk, release phase (expand / migrate / contract), reversibility, pre-deployment checks (duplicate, orphan, NULL and length checks; backups before destructive steps) and a draft rollback in reverse order. It also flags SQL Server specifics that commonly break deployments: `ALTER COLUMN` without explicit `NOT NULL` silently making a column nullable, indexes that block `ALTER COLUMN`/`DROP COLUMN`, and auto-named DEFAULT constraints that make rollbacks non-deterministic. Review its output; never run it unreviewed.

## Rollback and roll-forward
A rollback script is not automatically safe. Ask:
- Has new data been written that old schema cannot represent?
- Does rollback discard data or violate constraints?
- Can old and new application versions run during rollback?
- Is the reverse operation supported and tested?
- Is a forward-fix safer than rollback?

Document backups/restore points as operational requirements, not as a substitute for a migration plan.
