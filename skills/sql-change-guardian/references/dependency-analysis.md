# Dependency and impact analysis

## Search strategy

Search case-insensitively for:
- Object names with and without schema/database qualification.
- Procedure/function names in `EXEC`, `CALL`, dynamic SQL, ORM mappings, and configuration.
- Parameter names and positional call patterns.
- Referenced tables/views in application SQL, reports, jobs, ETL, and deployment scripts.
- DTO/property names and result aliases consumed by readers or serializers.

Use repository tools such as `rg`, `grep`, IDE references, language server references, and migration history when available. Search generated code and configuration only when present and relevant.

## Evidence quality

Classify dependency coverage:
- **Confirmed:** explicit reference found in repository source or migration.
- **Possible:** dynamic SQL, reflection, external job, report, or runtime composition may reference the object.
- **Not found:** no reference found in searched files; this is not proof no external caller exists.
- **Unknown:** repository scope, generated artifacts, or access was incomplete.

## Dynamic SQL and external consumers

Static search may miss:
- SQL assembled from string fragments.
- Calls constructed by reflection or dependency injection.
- Scheduled jobs configured outside the repository.
- BI reports, ETL, vendor integrations, other services, and ad hoc scripts.
- Consumers in separately deployed repositories.

Report these as explicit limitations. Do not claim a complete dependency graph from text search alone.

## Impact map template

| Object / caller | Evidence | Change impact | Confidence |
|---|---|---|---|
| `schema.object` | `path/file.ext:line` | Parameter/result/schema dependency | Confirmed |
| External report | Not in repository | May consume result contract | Unknown |
