"""Synthetic workflow; no network, external accounts, or real publishing."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from blueei_agentguard import Guard, check_policies

with TemporaryDirectory() as directory:
    guard = Guard(Path(directory) / "workflow.sqlite3")
    payload = {"asset": "example", "destination": "simulation-only"}
    job = guard.submit("asset:example:destination", payload)
    assert guard.submit("asset:example:destination", payload)["id"] == job["id"]
    assert guard.claim("worker-a") is None
    guard.approve(job["id"], actor="reviewer-a", evidence="synthetic review")
    claim = guard.claim("worker-a")
    assert guard.claim("worker-b") is None
    guard.finish(job["id"], claim["token"], status="uncertain", result={"reason": "simulated timeout"})
    assert guard.claim("worker-b") is None
    guard.resolve_uncertain(job["id"], actor="operator", evidence="simulated provider confirms completion",
                            decision="succeeded")
    rules = json.loads(Path(__file__).with_name("policies.json").read_text(encoding="utf-8"))
    print(json.dumps({
        "final_status": guard.get(job["id"])["status"],
        "audit_events": [event["kind"] for event in guard.events(job["id"])],
        "policy_conflicts": check_policies(rules),
    }, indent=2))
