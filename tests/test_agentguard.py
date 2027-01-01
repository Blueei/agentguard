import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from blueei_agentguard import Guard, GuardError, PolicyError, check_policies


class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = 100
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.guard = Guard(self.path, clock=lambda: self.now)

    def tearDown(self):
        self.temp.cleanup()

    def submit(self, **kwargs):
        return self.guard.submit("job-1", {"clip": 1}, **kwargs)

    def test_duplicates_return_same_job(self):
        self.assertEqual(self.submit()["id"], self.submit()["id"])
        self.assertEqual(len(self.guard.list()), 1)
        self.assertEqual(len(self.guard.events(self.submit()["id"])), 1)

    def test_changed_payload_rejected(self):
        self.submit()
        with self.assertRaises(GuardError):
            self.guard.submit("job-1", {"clip": 2})

    def test_changed_guard_rejected(self):
        self.submit()
        with self.assertRaises(GuardError):
            self.submit(retry_safe=True)

    def test_approval_blocks_claim(self):
        job = self.submit()
        self.assertIsNone(self.guard.claim("worker"))
        self.guard.approve(job["id"], actor="qa", evidence="review-1")
        self.assertEqual(self.guard.claim("worker")["id"], job["id"])

    def test_no_approval_opt_out(self):
        job = self.submit(approval_required=False)
        self.assertEqual(self.guard.claim("worker")["id"], job["id"])

    def test_one_winner_for_concurrent_claims(self):
        self.submit(approval_required=False)
        barrier = threading.Barrier(12)
        def compete(index):
            barrier.wait(timeout=5)
            return self.guard.claim(f"worker-{index}")
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as executor:
            results = list(executor.map(compete, range(12)))
        self.assertEqual(sum(result is not None for result in results), 1)

    def test_concurrent_submissions_share_identity(self):
        barrier = threading.Barrier(8)
        def compete(_):
            barrier.wait(timeout=5)
            return self.guard.submit("same", {"x": 1})["id"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            ids = list(executor.map(compete, range(8)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(self.guard.list()), 1)

    def test_stale_worker_cannot_finish(self):
        self.submit(retry_safe=True, approval_required=False)
        old = self.guard.claim("old", lease_seconds=2)
        self.now += 3
        self.guard.recover_expired()
        new = self.guard.claim("new")
        self.assertNotEqual(old["token"], new["token"])
        with self.assertRaises(GuardError):
            self.guard.finish(old["id"], old["token"], status="succeeded", result={})

    def test_unsafe_expiry_holds(self):
        self.submit(approval_required=False)
        job = self.guard.claim("worker", lease_seconds=1)
        self.now += 2
        self.guard.recover_expired()
        self.assertEqual(self.guard.get(job["id"])["status"], "uncertain")
        self.assertIsNone(self.guard.claim("other"))

    def test_safe_expiry_requeues(self):
        self.submit(retry_safe=True, approval_required=False)
        job = self.guard.claim("worker", lease_seconds=1)
        self.now += 2
        self.assertEqual(self.guard.recover_expired(), [{"id": job["id"], "status": "queued"}])
        self.assertEqual(self.guard.claim("other")["attempts"], 2)

    def test_renewal(self):
        self.submit(approval_required=False)
        job = self.guard.claim("worker", lease_seconds=3)
        self.now += 2
        self.guard.renew(job["id"], job["token"], lease_seconds=10)
        self.now += 2
        self.assertFalse(self.guard.recover_expired())

    def test_finish_and_audit(self):
        self.submit(approval_required=False)
        job = self.guard.claim("worker")
        final = self.guard.finish(job["id"], job["token"], status="succeeded", result={"url": "example"})
        self.assertEqual(final["status"], "succeeded")
        self.assertNotIn("token", self.guard.get(job["id"]))
        self.assertEqual([e["kind"] for e in self.guard.events(job["id"])], ["submitted", "claimed", "succeeded"])

    def test_unknown_outcome_requires_evidence_and_new_approval(self):
        job = self.submit()
        self.guard.approve(job["id"], actor="qa", evidence="initial")
        claim = self.guard.claim("worker")
        self.guard.finish(job["id"], claim["token"], status="uncertain", result={"reason": "timeout"})
        with self.assertRaises(GuardError):
            self.guard.resolve_uncertain(job["id"], actor="op", evidence="", decision="queued")
        self.guard.resolve_uncertain(job["id"], actor="op", evidence="provider shows no upload", decision="queued")
        self.assertIsNone(self.guard.claim("other"))
        self.guard.approve(job["id"], actor="qa", evidence="new review")
        self.assertIsNotNone(self.guard.claim("other"))

    def test_state_survives_reopen(self):
        job = self.submit()
        reopened = Guard(self.path)
        self.assertEqual(reopened.get(job["id"])["status"], "queued")

    def test_invalid_lease(self):
        self.submit(approval_required=False)
        with self.assertRaises(GuardError):
            self.guard.claim("worker", lease_seconds=0)


def rule(id, scope, key, effect, value):
    return {"id": id, "scope": scope, "key": key, "effect": effect, "value": value}


class PolicyTests(unittest.TestCase):
    def test_global_conflict(self):
        data = [rule("hq", "global", "ad_font", "set", 32), rule("stale", "editing", "ad_font", "set", 28)]
        self.assertEqual(check_policies(data)[0]["reason"], "different_required_values")

    def test_allow_deny(self):
        data = [rule("a", "release", "action", "allow", "publish"), rule("b", "release", "action", "deny", "publish")]
        self.assertEqual(check_policies(data)[0]["reason"], "contradictory_permission")

    def test_distinct_scopes_do_not_conflict(self):
        data = [rule("a", "editing", "duration", "set", 30), rule("b", "quality", "duration", "set", 60)]
        self.assertEqual(check_policies(data), [])

    def test_same_value_not_conflict(self):
        data = [rule("a", "global", "rule", "set", {"a": 1, "b": 2}),
                rule("b", "profile", "rule", "set", {"b": 2, "a": 1})]
        self.assertEqual(check_policies(data), [])

    def test_duplicate_ids_rejected(self):
        item = rule("a", "global", "x", "set", 1)
        with self.assertRaises(PolicyError):
            check_policies([item, item])

    def test_bad_rule_rejected(self):
        with self.assertRaises(PolicyError):
            check_policies([{"id": "missing"}])


class CliTests(unittest.TestCase):
    def test_conflicting_policies_exit_2(self):
        with tempfile.TemporaryDirectory() as path:
            fixture = Path(path) / "policies.json"
            fixture.write_text(json.dumps([rule("a", "global", "x", "set", 1),
                                           rule("b", "scope", "x", "set", 2)]), encoding="utf-8")
            result = subprocess.run([sys.executable, "-m", "blueei_agentguard", "check-policy", str(fixture)],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(len(json.loads(result.stdout)["conflicts"]), 1)


if __name__ == "__main__":
    unittest.main()
