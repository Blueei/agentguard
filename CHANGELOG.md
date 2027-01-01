# Changelog

## 0.1.1 - alpha safety and documentation patch

- Require actual boolean approval/retry flags and reject invalid lease or clock values.
- Require fresh approval after retry-safe lease recovery for approval-required jobs.
- Reject non-JSON values and non-string object keys rather than silently coercing them.
- Report expected SQLite errors via the CLI's JSON error response.
- Correct PyPI installation, contribution and security documentation; make the quickstart repeatable.
- Add regression coverage for these cases.

## 0.1.0 — initial alpha

- SQLite job ledger with idempotent submissions, atomic claims, lease renewal,
  explicit approval, uncertain outcome recovery and audit events.
- Structured policy conflict checker.
- CLI, synthetic demonstration, automated tests and contributor documentation.
