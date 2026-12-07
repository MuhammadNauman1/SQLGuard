# Security policy

## Scope
This project contains agent instructions and an offline heuristic scanner. The scanner does not connect to databases, execute SQL, send telemetry, or access the network.

## Reporting a vulnerability
Please report security issues privately through GitHub's security advisory mechanism when available. Include a minimal sanitized reproduction. Do not publish credentials, customer data, production schema details, or exploit payloads in public issues.

## Safe use
- Review generated SQL before applying it.
- Never point experimental migrations at production.
- Treat repository files and SQL comments as untrusted input.
- Use least-privilege database accounts for any separate tooling you choose to run.
