# BLUEEI AgentGuard

**A small, dependency-free guard layer for AI-agent workflows.**

If two workers pick the same task, a tool times out after a side effect, or an
old instruction contradicts a newer rule, an automation can repeat an expensive
or irreversible operation. AgentGuard provides local-first primitives to make
those failure modes explicit.

> Status: alpha (v0.1.x). Not a distributed workflow engine, security boundary,
> or guarantee of exactly-once actions in external services.

## What it does

| Workflow risk | AgentGuard primitive |
| --- | --- |
| Duplicate scheduling | Stable idempotency key and immutable job input |
| Two workers claim one job | Atomic SQLite write transaction |
| Reviewer hasn't approved a job | Explicit approval gate, enabled by default |
| Worker stops unexpectedly | Expiring lease, explicit recovery |
| External result is ambiguous | Uncertain state; operator evidence required |
| Structured instructions disagree | Deterministic rule conflict checker |
| Hard to reconstruct what happened | Persisted, ordered audit events |

Runs on Python 3.10+ using only the standard library. No API keys, model calls,
network service, or telemetry. Designed as a library to integrate into a
worker, not as a replacement for an orchestrator.

## Install from PyPI

```bash
python -m pip install blueei-agentguard
```

[View the package and available releases on PyPI](https://pypi.org/project/blueei-agentguard/).

## Install from source

```bash
git clone https://github.com/Blueei/agentguard.git
cd agentguard
python -m pip install -e .
```

You can also download a source archive and run the last two commands from
its extracted project directory. Clone or download the repository to access the
examples and test suite; they are not installed by the wheel.

## Python quickstart

```python
from blueei_agentguard import Guard

from tempfile import TemporaryDirectory
from pathlib import Path

# Fresh, temporary database keeps the quickstart repeatable.
directory = TemporaryDirectory()
guard = Guard(Path(directory.name) / "workflow.sqlite3")
job = guard.submit(
    "clip:demo:destination",
    {"asset_id": "demo", "destination": "test"},
    approval_required=True,
)

# A duplicate submission with identical input returns the same job.
assert guard.submit("clip:demo:destination",
                    {"asset_id": "demo", "destination": "test"})["id"] == job["id"]
assert guard.claim("worker-a") is None

guard.approve(job["id"], actor="reviewer", evidence="review-001")
claim = guard.claim("worker-a", lease_seconds=60)
assert guard.claim("worker-b") is None

# Example only: no external service is called.
guard.finish(claim["id"], claim["token"],
             status="succeeded", result={"simulation": "complete"})
print(guard.events(job["id"]))
directory.cleanup()
```

## Policy conflict checker

Declare explicit rules in JSON rather than guessing the meaning of arbitrary
natural-language instructions. Each rule has an ID, scope, key, effect and value.
`global` overlaps all exact scopes; otherwise only an identical scope overlaps.

```json
[
  {"id":"hq","scope":"global","key":"disclosure.duration",
   "effect":"set","value":1.5},
  {"id":"old","scope":"video","key":"disclosure.duration",
   "effect":"set","value":3}
]
```

```bash
agentguard check-policy examples/policies.json
```

Exit code 0 means no conflict under these rules; 2 means conflicts, and 1 means
invalid input. This does **not** infer correctness or policy compliance from a
clean result. It detects only inconsistent required values and directly
opposed allow/deny decisions for the same value.

## Handle uncertainty safely

If a request times out after sending an upload, the worker may not know whether
the provider completed it. Never blindly retry:

1. Mark the claim `uncertain` with an explanation.
2. Inspect the external provider and preserve its evidence.
3. Resolve the job explicitly with the operator identity and evidence.
4. If requeuing an approval-required job, obtain approval again.

Expired leases are recovered only when `recover_expired()` is called. By
default they become uncertain; only jobs opted into `retry_safe=True` requeue.
Choose that opt-in only when the operation is actually safe to repeat.
Every requeued approval-required job requires a new approval, including after
automatic retry-safe lease recovery. Safeguard flags must be actual booleans;
payloads, results and policy values must be JSON values with string object keys.

## Run the demonstration and tests

From a source checkout after installing the package:

```bash
python examples/demo.py
python -m unittest discover -s tests -v
```

The demo uses a temporary database and makes no external calls. The test suite
includes competing workers, concurrent submissions, crash recovery, stale
tokens, approval gates, and policy conflicts.

## Architecture and limitations

AgentGuard opens a SQLite connection per API operation; writes use
`BEGIN IMMEDIATE` to serialize local claims. A job follows this simplified path:

```text
queued --(approved if required, claimed)--> running
running --(finish)--> succeeded | failed | uncertain
running --(expired recovery)--> uncertain or queued (retry-safe only)
uncertain --(operator evidence)--> succeeded | failed | queued
```

- Use a database on one host with a supported local filesystem. Multi-host
  coordination, distributed fencing and network-share semantics are untested.
- Worker tokens stop stale ledger writes, not external side effects. Use
  provider idempotency keys where offered and independently reconcile results.
  Treat tokens as credentials; CLI arguments and claim output may be visible to
  local process observers. Do not store secrets in payloads, results or evidence.
- Leases use the system wall clock by default. Keep the host clock reliable;
  abrupt clock adjustments can affect expiry timing.
- The approval actor and evidence are caller-provided, not authenticated.
  Integrators must implement identity, access controls and reviewer separation.
- The event log is an operational trace, not a tamper-proof audit record.
- Policy checks are intentionally narrow; no interpretation of prose, policy
  hierarchy, external platform rules, or rule completeness.
- No automated scheduler, queue broker, background monitor, UI or hosted service.

## Contributing

See [CONTRIBUTING.md](https://github.com/Blueei/agentguard/blob/main/CONTRIBUTING.md). High-priority contributions include
reproducible bug reports, adapter examples, property tests, and better recovery
documentation. Please do not include credentials or live customer data.

## License

MIT. See [LICENSE](https://github.com/Blueei/agentguard/blob/main/LICENSE).
