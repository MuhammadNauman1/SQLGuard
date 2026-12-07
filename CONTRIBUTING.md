# Contributing

Thanks for helping improve SQL Change Guardian.

## Before opening an issue
- Search existing issues.
- Include the database engine and version where relevant.
- Provide a minimal, sanitized SQL/code sample and expected behavior.
- Never include credentials, connection strings, production data, customer identifiers, or confidential schema details.

## Pull requests
- Keep changes focused and explain the risk they address.
- Add or update tests for scanner behavior.
- Keep the scanner offline and standard-library-only unless a dependency is explicitly justified.
- Do not make scripts connect to databases or execute SQL.
- Update relevant references and examples.
- Run `python -m unittest discover -s tests -v`.

## Reporting findings
Include file/line, severity, evidence, impact, and a suggested remediation. Avoid claiming complete dependency discovery from static text search.
