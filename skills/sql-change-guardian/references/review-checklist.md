# SQL change review checklist

Use this checklist as prompts, not as an automatic pass/fail proof.

## Scope and evidence
- [ ] Confirm database engine/version and SQL dialect.
- [ ] Read the complete changed object and relevant surrounding code.
- [ ] Search for object references, callers, ORM mappings, jobs, reports, and integrations.
- [ ] Identify requirements and behavior explicitly required to remain unchanged.
- [ ] Separate evidence-backed facts from assumptions and missing context.

## Contract compatibility
- [ ] Procedure/function parameters: name, type, length/precision, direction, default, nullability, and positional usage.
- [ ] Result sets: count, order, aliases, types, nullability, and output semantics.
- [ ] Views/functions used by callers retain expected column names and types.
- [ ] Application DTOs, data readers, ORM mappings, and serializers remain compatible.
- [ ] Return codes, output parameters, error behavior, and transaction boundaries are preserved.

## Data correctness
- [ ] NULL and three-valued logic are intentional.
- [ ] Joins do not unexpectedly multiply or drop rows.
- [ ] Aggregates, grouping, and window functions preserve intended cardinality.
- [ ] Date/time boundaries, time zones, precision, and inclusive/exclusive ranges are correct.
- [ ] Monetary values use appropriate exact numeric types and rounding rules.
- [ ] Constraints account for existing duplicate/orphan/invalid data.
- [ ] Tenant boundaries, soft deletes, and authorization filters remain present.

## Reliability and security
- [ ] Dynamic SQL uses bound parameters for values and allowlists for identifiers.
- [ ] Transactions and error handling cover the intended unit of work.
- [ ] Retry behavior is idempotent or explicitly guarded.
- [ ] Concurrency, deadlocks, lock escalation, and isolation implications are considered.
- [ ] Secrets and personal data are not logged or embedded in scripts.
- [ ] Permissions are least-privilege; ownership/schema resolution is understood.

## Performance
- [ ] Predicates remain sargable where practical.
- [ ] Implicit conversions and datatype mismatches are checked.
- [ ] Index suggestions are grounded in query predicates, selectivity, and existing indexes.
- [ ] Large reads are bounded or intentionally complete.
- [ ] Plan and workload evidence is requested before asserting a performance improvement.

## Release
- [ ] Migration risk and locking/blocking concerns are classified.
- [ ] Existing data is compatible with new constraints and types.
- [ ] Mixed old/new application versions are considered.
- [ ] Backfill is restartable and batched where appropriate.
- [ ] Rollback and roll-forward behavior is documented, including irreversible data loss.
- [ ] Validation evidence and unrun checks are reported honestly.
