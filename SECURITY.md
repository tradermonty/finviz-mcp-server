# Security Policy

## Supported versions

Security fixes are provided for the latest published `1.0.x` release. Older versions are not supported.

| Version | Supported |
| --- | --- |
| Latest `1.0.x` | Yes |
| Older releases | No |

## Reporting a vulnerability

Please report security issues privately through GitHub Security Advisories:

<https://github.com/tradermonty/finviz-mcp-server/security/advisories/new>

Do not open a public issue, discussion, or pull request containing vulnerability details. GitHub Security Advisories keeps the report private until a coordinated disclosure is agreed.

## What to include

Provide a minimal reproduction and enough context to assess impact:

- Affected version or commit
- Affected component (for example MCP tool, CLI, Claude Desktop bundle, or hosted server)
- Preconditions and steps to reproduce
- Observed behavior and potential impact
- Suggested fix or mitigation, if known

## Redact reports

Never include real credentials or personal data in a report, attachment, log, or screenshot:

- Remove `FINVIZ_API_KEY`, `EDGAR_USER_AGENT`, OAuth access/refresh tokens, bearer headers, and `.env` contents.
- Replace secrets with clearly synthetic values such as `synthetic-key`.
- Redact authenticated URLs and request parameters.
- If a credential was exposed, rotate it before continuing the report.

The server already redacts known credentials from diagnostics and MCP error messages. Do not rely on that as a substitute for removing secrets from your report.

## Triage expectations

- Initial acknowledgement target: 3 business days.
- Initial assessment target: 10 business days.
- We may ask for a minimal reproduction or clarification.
- Valid reports are handled privately; disclosure timing and credit are coordinated with the reporter.

## Out of scope

- Investment advice, trading losses, or data accuracy disputes
- Vulnerabilities in Finviz, SEC EDGAR, or other third-party services
- Issues requiring an already-compromised host or stolen credentials
- Denial-of-service reports without a practical, reproducible impact
