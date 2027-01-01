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

## GitHub publication verification

On 2026-12-31 (Vancouver local time), the public repository archive contained all
17 intended public files, with no missing or extra files and no differences
from the local source after line-ending normalization. All 22 tests and the
synthetic demo passed again when executed from the extracted public archive.
The first [GitHub Actions run](https://github.com/Blueei/agentguard/actions/runs/53075963479)
completed successfully on Python 3.10, 3.12, and 3.14, including an editable
package install. That run reported a Node.js action runtime deprecation warning;
the CI action versions were subsequently updated.

## Not verified by the initial local test

- Package installation/build from PyPI. The initial local test did not evaluate
  other Python versions; the subsequent public CI run did.
- Multi-host coordination, real third-party side effects, authenticated
  reviewer separation, or guarantees beyond the documented local ledger.
- Public adoption, external contributions, download counts or dependencies.

No external service calls, live posting, or real media processing were performed.
