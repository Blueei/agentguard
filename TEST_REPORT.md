# Release verification records

## v0.1.1 patch — local source checks, 2026-12-31

The v0.1.0 wheel downloaded from PyPI was installed without dependencies into
a fresh Python 3.14.11 virtual environment on Windows. Its installed module
and distribution both identified version 0.1.0; all 22 original tests and the
synthetic demo passed. The [v0.1.0 publication workflow](https://github.com/Blueei/agentguard/actions/runs/53077790368)
also completed the tagged build and trusted publication successfully. PyPI lists
both the wheel and source distribution with provenance.

The final audit reproduced unsafe coercion of non-boolean safeguard flags,
acceptance of a boolean lease duration, reuse of approval after retry-safe expiry,
and silent coercion of non-string JSON object keys in that wheel. The 0.1.1 source
patch adds regression tests, requires new approval after retry-safe recovery,
validates JSON and clock values, and provides structured CLI database errors.

On Windows with Python 3.14.11, all **29** source tests passed. The synthetic
demo passed, including its intended policy conflict, and the README quickstart
ran successfully twice. These results are for the patched source tree; the
tagged release workflow must independently build and test the installed wheel
before publishing v0.1.1. Check the repository's Actions and PyPI release pages
for that separate evidence.

## Historical verification: v0.1.0 alpha

Date: 2026-12-31

Environment: Windows, Python 3.14.11. Tests were executed against the source
tree with `src` on PYTHONPATH (not an installed wheel).

### Executed results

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

### GitHub publication verification

On 2026-12-31 (Vancouver local time), the public repository archive contained all
17 intended public files, with no missing or extra files and no differences
from the local source after line-ending normalization. All 22 tests and the
synthetic demo passed again when executed from the extracted public archive.
The first [GitHub Actions run](https://github.com/Blueei/agentguard/actions/runs/53075963479)
completed successfully on Python 3.10, 3.12, and 3.14, including an editable
package install. That run reported a Node.js action runtime deprecation warning;
the CI action versions were subsequently updated.

### Not verified by the initial local test

- Package installation/build from PyPI. The initial local test did not evaluate
  other Python versions; the subsequent public CI run did.
- Multi-host coordination, real third-party side effects, authenticated
  reviewer separation, or guarantees beyond the documented local ledger.
- Public adoption, external contributions, download counts or dependencies.

No external service calls, live posting, or real media processing were performed.
