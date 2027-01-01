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

    def test_safeguard_flags_require_actual_booleans(self):
        for flag in ("retry_safe", "approval_required"):
            for invalid in ("false", "true", 0, 1, None, []):
                with self.subTest(flag=flag, invalid=invalid):
                    with self.assertRaises(GuardError):
                        self.submit(**{flag: invalid})
        self.assertEqual(self.guard.list(), [])

    def test_json_object_keys_and_non_json_types_rejected(self):
        circular = []
        circular.append(circular)
        for invalid in ({1: "x"}, {"nested": [{1: "x"}]}, (1, 2), float("nan"), circular):
            with self.subTest(type=type(invalid)):
                with self.assertRaises(GuardError):
                    self.guard.submit("job-1", invalid)
        self.assertEqual(self.guard.list(), [])

    def test_invalid_clock_rolls_back_transaction(self):
        for invalid in (float("nan"), float("inf"), 10**1000, True, "100"):
            with self.subTest(type=type(invalid)):
                self.now = invalid
                with self.assertRaises(GuardError):
                    self.submit()
        self.assertEqual(self.guard.list(), [])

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

    def test_safe_expiry_requires_fresh_approval_when_enabled(self):
        job = self.submit(retry_safe=True)
        self.guard.approve(job["id"], actor="qa", evidence="first review")
        claim = self.guard.claim("first", lease_seconds=1)
        self.now += 1
        self.assertEqual(self.guard.recover_expired(), [{"id": job["id"], "status": "queued"}])
        self.assertIsNone(self.guard.get(job["id"])["approved_by"])
        self.assertIsNone(self.guard.claim("second"))
        self.guard.approve(job["id"], actor="qa", evidence="second review")
        retry = self.guard.claim("second")
        self.assertEqual(retry["attempts"], 2)
        with self.assertRaises(GuardError):
            self.guard.finish(claim["id"], claim["token"], status="succeeded", result={})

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
        for invalid in (0, -1, True, "60", float("nan"), float("inf"), 86401):
            with self.subTest(invalid=invalid):
                with self.assertRaises(GuardError):
                    self.guard.claim("worker", lease_seconds=invalid)
        claim = self.guard.claim("worker")
        with self.assertRaises(GuardError):
            self.guard.renew(claim["id"], claim["token"], lease_seconds=True)

    def test_invalid_transition_data_has_no_side_effect(self):
        self.submit(approval_required=False)
        claim = self.guard.claim("worker")
        with self.assertRaises(GuardError):
            self.guard.finish(claim["id"], claim["token"], status=[], result={})
        with self.assertRaises(GuardError):
            self.guard.finish(claim["id"], claim["token"], status="succeeded", result={1: "invalid"})
        self.assertEqual(self.guard.get(claim["id"])["status"], "running")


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

    def test_non_json_policy_values_rejected(self):
        for invalid in ({1: "x"}, (1, 2), float("nan")):
            with self.subTest(type=type(invalid)):
                with self.assertRaises(PolicyError):
                    check_policies([rule("a", "global", "x", "set", invalid)])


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

    def test_database_error_is_reported_as_json(self):
        with tempfile.TemporaryDirectory() as path:
            database = Path(path) / "missing" / "ledger.sqlite3"
            result = subprocess.run([sys.executable, "-m", "blueei_agentguard", "--db", str(database), "list"],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("error", json.loads(result.stderr))


if __name__ == "__main__":
    unittest.main()
