# Example: adding a stored procedure parameter safely

## Request
Add an optional `@IncludeInactive BIT = 0` parameter to `dbo.usp_GetCustomers` while preserving existing callers and the result contract.

## Expected Guardian approach
1. Confirm SQL Server and inspect the full procedure.
2. Search all repository references to `usp_GetCustomers`.
3. Identify positional invocations; adding a parameter in the middle can break them.
4. Inspect ORM/Dapper/ADO.NET parameter binding and report consumers.
5. Check whether the new filter changes row counts or result-set shape.
6. Prefer appending an optional parameter with a default when compatible with existing invocation patterns; verify exact T-SQL behavior and caller binding.
7. Add tests for default behavior, include-inactive behavior, NULL handling, and existing callers.
8. Report external jobs/reports not present in the repository as unknown.

## Example report excerpt
- Verdict: Approve with conditions.
- Risk: Medium until all callers are inspected.
- Compatibility: Existing result columns must remain unchanged; positional calls must be tested.
- Validation: Static reference search completed; database integration tests not run.
