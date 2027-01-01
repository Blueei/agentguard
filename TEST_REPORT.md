# Local verification: v0.1.0 alpha

Date: 2026-12-31

Environment: Windows, Python 3.14.11. Tests were executed against the source
tree with `src` on PYTHONPATH (not an installed wheel).

## Executed results

- `python -m unittest discover -s tests -v`: **22 tests passed**.
- Competing claims: 12 simultaneous worker attempts on a single eligible job;
  exactly one returned a claim.
- Competing duplicate submissions: 8 attempts with the same key; one unique
  job ID and one persisted job.
- Ambiguous external outcome: no subsequent claim until operator resolution.
- Safe expiry requeues; unsafe expiry moves to uncertain.
- Approval gate and stale token tests passed.
- Structured policy checks and CLI exit status tests passed.
- `python examples/demo.py`: synthetic workflow succeeded after an uncertain
  state and operator resolution; one intended sample policy conflict reported.

## Not verified

- Public CI execution, package installation/build from PyPI, or operation on
  Python 3.10/3.12. A CI matrix is configured but not yet run on GitHub.
- Multi-host coordination, real third-party side effects, authenticated
  reviewer separation, or guarantees beyond the documented local ledger.
- Public adoption, external contributions, download counts or dependencies.

No external service calls, live posting, or real media processing were performed.
