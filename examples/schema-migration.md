# Example: adding a required column to a large table

## Request
Add a required `SourceSystem` column to a high-volume `Invoice` table.

## Expected Guardian approach
- Confirm engine/version, approximate row count, write volume, and deployment topology.
- Do not assume adding `NOT NULL` with a default is metadata-only across engines/versions.
- Propose an expand/contract rollout: add nullable column, deploy writers, backfill in bounded batches, validate, enforce NOT NULL in a later step.
- Define the value for historical rows; do not invent a default business meaning.
- Check indexes, constraints, triggers, replication, and concurrent old application versions.
- Document rollback limits if the new application begins writing values that cannot be represented by the old schema.

## Stop condition
If the business meaning for historical `SourceSystem` values is unknown, ask the user before generating an executable migration.
