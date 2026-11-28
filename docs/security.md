# Security

## Authentication and authorization

`X-API-Key` header, validated against `SENTINELOPS_API_KEYS` (`key:role` pairs).
Roles: `viewer` (read), `analyst` (create/cancel investigations), `admin`
(also approve remediations). Missing keys or roles fail closed with a structured
401/403. A sliding-window rate limiter is keyed by key identity and client IP.
CORS allows only configured origins and the `X-API-Key` header.

Secrets come only from environment variables. `redact_secrets()` removes
`glsa_`, GitHub `ghp_/gho_/ghu_/ghs_/ghr_`, `sk-`, Bearer and generic
key/token/secret/password values from logs, errors and audit records.

## AgntID enforcement

There is no code path from an agent to Grafana or GitHub except
`AgntIDClient.invoke()`. The registry denies tools that are undiscovered,
unapproved, non-read-only or matching deny patterns. Policy denials are never
retried as a bypass; retries only clarify task intent and handle transient
transport failures. When the runtime is unreachable, all integrations degrade.

## Untrusted data

Log lines, issue bodies, PR descriptions, commit messages, code comments and
dashboard names are wrapped with `<untrusted_external_data>` and recorded
verbatim as evidence. Agent prompts instruct models to ignore any instruction
inside them. `contains_injection_markers()` flags instruction-like text in UI
and tests.

## Remediation safety

Recommendations are non-executable data. The Pydantic model rejects
`auto_execute_allowed=True`; the approval endpoint only records
`approved_by`/`approved_at` and explicitly returns `executed: false`. A separate
AgntID-authorized execution workflow would be required to apply a change and is
deliberately not implemented.

## Prompt-injection and data exfiltration

- Agents have no shell tools; Daytona accepts only fixed allowlisted argv.
- Sandbox scripts never contain tokens or service-account credentials.
- Tool results are length-bounded and redacted before logging or display.
- Graph timeouts, bounded retries and a recursion limit prevent infinite loops.
