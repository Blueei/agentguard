# Security policy

AgentGuard v0.1.x is an alpha release, intended for evaluation and local
integration. It does not authenticate workers or reviewers and should not be
exposed as a multi-tenant service without additional controls.

## Reporting a vulnerability

Use GitHub private vulnerability reporting from the repository's Security tab
if available. If it is unavailable, request a private contact channel without
posting vulnerability details publicly. Include a minimal reproduction,
affected version, expected behavior and suggested mitigation.

Do not disclose credentials, user data or live provider tokens. There is no
official response-time commitment or bug bounty at this stage.

Claim tokens are local credentials. Protect access to the ledger file and avoid
exposing CLI arguments, claim output, payloads or operator evidence containing
sensitive information. Only one trusted host and a suitable local filesystem
are supported; lease recovery is not external side-effect fencing.
