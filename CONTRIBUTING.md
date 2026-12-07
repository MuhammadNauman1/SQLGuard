# Contributing

Thanks for helping improve SQL Change Guardian.

## Before opening an issue
- Search existing issues.
- Include the database engine and version where relevant.
- Provide a minimal, sanitized SQL/code sample and expected behavior.
- Never include credentials, connection strings, production data, customer identifiers, or confidential schema details.

## Pull requests
- Keep changes focused and explain the risk they address.
- Add or update tests for scanner behavior. For new detection patterns, add realistic SQL to `tests/fixtures/dialects/<dialect>/` with an inline `-- expect: SEVERITY rule-id` annotation on each line that must be reported; the golden test fails on both missing and extra findings.
- For dependency-discovery changes, extend the sample application in `tests/fixtures/app/` rather than testing regexes in isolation.
- Keep all scripts offline and standard-library-only (Python 3.9+). SQLGlot and SQLFluff stay optional: import them lazily and skip cleanly when absent.
- Do not make scripts connect to databases or execute SQL.
- Update relevant references and examples.
- Run `python -m unittest discover -s tests -v`.

## Reporting findings
Include file/line, severity, evidence, impact, and a suggested remediation. Avoid claiming complete dependency discovery from static text search.
