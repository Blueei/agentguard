"""SQLite-backed idempotency, leases, approvals, recovery and audit events."""

import json
import math
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from ._json import encode_json


class GuardError(ValueError):
    """Invalid transition or inconsistent job identity."""


def _json(value):
    try:
        return encode_json(value)
    except (TypeError, ValueError, RecursionError) as exc:
        raise GuardError("Payload and evidence must be valid JSON") from exc


def _required(value, label):
    if not isinstance(value, str) or not value.strip():
        raise GuardError(f"{label} must be a nonempty string")
    return value


def _boolean(value, label):
    if type(value) is not bool:
        raise GuardError(f"{label} must be a boolean")
    return value


def _lease(value):
    if type(value) not in (int, float) or not 0 < value <= 86400:
        raise GuardError("lease_seconds must be in (0, 86400]")
    return value


class Guard:
    """A durable job ledger. Each call opens a separate SQLite connection.

    Use separate worker identities. Treat claim tokens as secrets. Never assume
    a local lease makes external side effects exactly-once.
    """

    def __init__(self, path, *, clock=time.time):
        self.path = str(Path(path))
        if self.path == ":memory:":
            raise GuardError("Use a durable database file, not :memory:")
        self.clock = clock
        with self._connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, job_key TEXT NOT NULL UNIQUE,
                    payload TEXT NOT NULL, status TEXT NOT NULL,
                    retry_safe INTEGER NOT NULL, approval_required INTEGER NOT NULL,
                    approved_by TEXT, owner TEXT, token TEXT, lease_until REAL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    result TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(id),
                    kind TEXT NOT NULL, actor TEXT NOT NULL,
                    details TEXT NOT NULL, created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS jobs_status_idx ON jobs(status, created_at);
            """)

    def _now(self):
        value = self.clock()
        if type(value) not in (int, float):
            raise GuardError("Clock must return a finite timestamp")
        try:
            timestamp = float(value)
        except OverflowError as exc:
            raise GuardError("Clock must return a finite timestamp") from exc
        if not math.isfinite(timestamp):
            raise GuardError("Clock must return a finite timestamp")
        return timestamp

    @contextmanager
    def _connection(self):
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _transaction(self):
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def _event(self, conn, job_id, kind, actor, details):
        conn.execute(
            "INSERT INTO events(job_id,kind,actor,details,created_at) VALUES(?,?,?,?,?)",
            (job_id, kind, actor, _json(details), self._now()),
        )

    def _public(self, row, *, include_token=False):
        if row is None:
            return None
        result = dict(row)
        result["payload"] = json.loads(result["payload"])
        result["result"] = json.loads(result["result"]) if result["result"] is not None else None
        for flag in ("retry_safe", "approval_required"):
            result[flag] = bool(result[flag])
        if not include_token:
            result.pop("token", None)
        return result

    def submit(self, key, payload, *, retry_safe=False, approval_required=True, actor="submitter"):
        """Return the existing job for identical submissions; reject key reuse with changed input."""
        _required(key, "key")
        _required(actor, "actor")
        _boolean(retry_safe, "retry_safe")
        _boolean(approval_required, "approval_required")
        encoded = _json(payload)
        with self._transaction() as conn:
            existing = conn.execute("SELECT * FROM jobs WHERE job_key=?", (key,)).fetchone()
            if existing is not None:
                if (existing["payload"] != encoded or
                    bool(existing["retry_safe"]) != retry_safe or
                    bool(existing["approval_required"]) != approval_required):
                    raise GuardError("Idempotency key reused with different input or safeguards")
                return self._public(existing)
            job_id = uuid.uuid4().hex
            now = self._now()
            conn.execute(
                """INSERT INTO jobs(id,job_key,payload,status,retry_safe,approval_required,created_at,updated_at)
                   VALUES(?,?,?,'queued',?,?,?,?)""",
                (job_id, key, encoded, int(retry_safe), int(approval_required), now, now),
            )
            self._event(conn, job_id, "submitted", actor, {"key": key})
            return self._public(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def get(self, job_id):
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return self._public(row)

    def list(self):
        with self._connection() as conn:
            return [self._public(r) for r in conn.execute("SELECT * FROM jobs ORDER BY created_at,id")]

    def approve(self, job_id, *, actor, evidence):
        _required(actor, "actor")
        _required(evidence, "evidence")
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not row or row["status"] != "queued" or not row["approval_required"]:
                raise GuardError("Only queued jobs requiring approval can be approved")
            if row["approved_by"] is not None:
                raise GuardError("Job is already approved")
            conn.execute("UPDATE jobs SET approved_by=?,updated_at=? WHERE id=?", (actor, self._now(), job_id))
            self._event(conn, job_id, "approved", actor, {"evidence": evidence})
            return self._public(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def claim(self, worker, *, lease_seconds=60):
        _required(worker, "worker")
        _lease(lease_seconds)
        with self._transaction() as conn:
            row = conn.execute(
                """SELECT * FROM jobs WHERE status='queued'
                   AND (approval_required=0 OR approved_by IS NOT NULL)
                   ORDER BY created_at,id LIMIT 1"""
            ).fetchone()
            if row is None:
                return None
            token = uuid.uuid4().hex
            now = self._now()
            conn.execute(
                """UPDATE jobs SET status='running',owner=?,token=?,lease_until=?,
                   attempts=attempts+1,updated_at=? WHERE id=?""",
                (worker, token, now + lease_seconds, now, row["id"]),
            )
            self._event(conn, row["id"], "claimed", worker, {"lease_seconds": lease_seconds})
            return self._public(conn.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone(), include_token=True)

    def _active(self, conn, job_id, token):
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row or row["status"] != "running" or row["token"] != token or row["lease_until"] <= self._now():
            raise GuardError("Claim is missing, stale, expired or owned by another worker")
        return row

    def renew(self, job_id, token, *, lease_seconds=60):
        _lease(lease_seconds)
        with self._transaction() as conn:
            row = self._active(conn, job_id, token)
            now = self._now()
            conn.execute("UPDATE jobs SET lease_until=?,updated_at=? WHERE id=?", (now + lease_seconds, now, job_id))
            self._event(conn, job_id, "renewed", row["owner"], {"lease_seconds": lease_seconds})
            return self._public(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def finish(self, job_id, token, *, status, result):
        if not isinstance(status, str) or status not in {"succeeded", "failed", "uncertain"}:
            raise GuardError("status must be succeeded, failed, or uncertain")
        encoded = _json(result)
        with self._transaction() as conn:
            row = self._active(conn, job_id, token)
            conn.execute(
                "UPDATE jobs SET status=?,result=?,owner=NULL,token=NULL,lease_until=NULL,updated_at=? WHERE id=?",
                (status, encoded, self._now(), job_id),
            )
            self._event(conn, job_id, status, row["owner"], {"result": result})
            return self._public(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def recover_expired(self, *, actor="recovery"):
        """Expired unsafe claims become uncertain; only explicitly safe jobs requeue."""
        _required(actor, "actor")
        recovered = []
        with self._transaction() as conn:
            rows = conn.execute("SELECT * FROM jobs WHERE status='running' AND lease_until<=?", (self._now(),)).fetchall()
            for row in rows:
                state = "queued" if row["retry_safe"] else "uncertain"
                approved = None if state == "queued" else row["approved_by"]
                conn.execute(
                    """UPDATE jobs SET status=?,approved_by=?,owner=NULL,token=NULL,lease_until=NULL,updated_at=?
                       WHERE id=?""", (state, approved, self._now(), row["id"]),
                )
                self._event(conn, row["id"], "lease_expired", actor, {"next": state})
                recovered.append({"id": row["id"], "status": state})
        return recovered

    def resolve_uncertain(self, job_id, *, actor, evidence, decision):
        """Require explicit operator evidence before resolving an ambiguous outcome."""
        _required(actor, "actor")
        _required(evidence, "evidence")
        if not isinstance(decision, str) or decision not in {"queued", "succeeded", "failed"}:
            raise GuardError("decision must be queued, succeeded, or failed")
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not row or row["status"] != "uncertain":
                raise GuardError("Only an uncertain job may be resolved")
            # A human-authorized retry must pass the approval gate again.
            approved = None if decision == "queued" else row["approved_by"]
            conn.execute("UPDATE jobs SET status=?,approved_by=?,result=?,updated_at=? WHERE id=?",
                         (decision, approved, _json({"evidence": evidence}), self._now(), job_id))
            self._event(conn, job_id, "resolved", actor, {"decision": decision, "evidence": evidence})
            return self._public(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def events(self, job_id):
        with self._connection() as conn:
            result = []
            for row in conn.execute("SELECT * FROM events WHERE job_id=? ORDER BY event_id", (job_id,)):
                item = dict(row)
                item["details"] = json.loads(item["details"])
                result.append(item)
            return result
