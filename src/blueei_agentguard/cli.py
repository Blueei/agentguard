"""Command-line entry point. Outputs machine-readable JSON."""

import argparse
import json
import sqlite3
import sys

from .jobs import Guard, GuardError
from .policy import check_policies, PolicyError


def _parser():
    parser = argparse.ArgumentParser(prog="agentguard")
    parser.add_argument("--db", default="agentguard.sqlite3", help="SQLite ledger path")
    sub = parser.add_subparsers(dest="command", required=True)
    submit = sub.add_parser("submit")
    submit.add_argument("key")
    submit.add_argument("payload", help="JSON payload")
    submit.add_argument("--retry-safe", action="store_true")
    submit.add_argument("--no-approval", action="store_true")
    approve = sub.add_parser("approve")
    approve.add_argument("job_id")
    approve.add_argument("--actor", required=True)
    approve.add_argument("--evidence", required=True)
    claim = sub.add_parser("claim")
    claim.add_argument("worker")
    claim.add_argument("--lease", type=float, default=60)
    renew = sub.add_parser("renew")
    renew.add_argument("job_id")
    renew.add_argument("token")
    renew.add_argument("--lease", type=float, default=60)
    finish = sub.add_parser("finish")
    finish.add_argument("job_id")
    finish.add_argument("token")
    finish.add_argument("status", choices=["succeeded", "failed", "uncertain"])
    finish.add_argument("result", help="JSON result")
    resolve = sub.add_parser("resolve")
    resolve.add_argument("job_id")
    resolve.add_argument("decision", choices=["queued", "succeeded", "failed"])
    resolve.add_argument("--actor", required=True)
    resolve.add_argument("--evidence", required=True)
    sub.add_parser("recover")
    sub.add_parser("list")
    for name in ("get", "events"):
        cmd = sub.add_parser(name)
        cmd.add_argument("job_id")
    policy = sub.add_parser("check-policy")
    policy.add_argument("path", help="File containing a JSON array of rules")
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        if args.command == "check-policy":
            with open(args.path, encoding="utf-8") as handle:
                conflicts = check_policies(json.load(handle))
            print(json.dumps({"conflicts": conflicts}, indent=2))
            return 2 if conflicts else 0
        guard = Guard(args.db)
        cmd = args.command
        if cmd == "submit":
            data = guard.submit(args.key, json.loads(args.payload), retry_safe=args.retry_safe,
                                approval_required=not args.no_approval)
        elif cmd == "approve":
            data = guard.approve(args.job_id, actor=args.actor, evidence=args.evidence)
        elif cmd == "claim":
            data = guard.claim(args.worker, lease_seconds=args.lease)
        elif cmd == "renew":
            data = guard.renew(args.job_id, args.token, lease_seconds=args.lease)
        elif cmd == "finish":
            data = guard.finish(args.job_id, args.token, status=args.status, result=json.loads(args.result))
        elif cmd == "resolve":
            data = guard.resolve_uncertain(args.job_id, actor=args.actor, evidence=args.evidence, decision=args.decision)
        elif cmd == "recover":
            data = guard.recover_expired()
        elif cmd == "list":
            data = guard.list()
        elif cmd == "get":
            data = guard.get(args.job_id)
        elif cmd == "events":
            data = guard.events(args.job_id)
        print(json.dumps(data, indent=2))
        return 0
    except (GuardError, PolicyError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(json.dumps({"error": "Invalid JSON: " + str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
