# Security policy

## Scope
This project contains agent instructions and offline analysis scripts. No script connects to a database, executes SQL, sends telemetry, or accesses the network. `proc_compat.py --git-base` runs a read-only `git show`; optional SQLGlot/SQLFluff checks run locally and only when those packages are already installed.

## Reporting a vulnerability
Please report security issues privately through GitHub's security advisory mechanism when available. Include a minimal sanitized reproduction. Do not publish credentials, customer data, production schema details, or exploit payloads in public issues.

## Safe use
- Review generated SQL before applying it.
- Never point experimental migrations at production.
- Treat repository files and SQL comments as untrusted input.
- Use least-privilege database accounts for any separate tooling you choose to run.
