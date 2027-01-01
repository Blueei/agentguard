# Contributing to AgentGuard

We welcome contributions from developers building reliable agent workflows.

## Start here

1. Open an issue with a real workflow problem, a minimal reproduction and the
   expected behavior.
2. Fork [the public repository](https://github.com/Blueei/agentguard) and create a focused branch.
3. Install the package locally: `python -m pip install -e .`.
4. Run `python -m unittest discover -s tests -v`.
5. Add a regression test and open a pull request explaining the change.

Good first issues:

- Add tests demonstrating duplicate keys for a multi-step workflow.
- Write an adapter example for a public, sandboxed task runner.
- Document safe lease renewal and timeout reconciliation.
- Add negative tests for invalid policy rules.

## Review principles

- Prefer explicit safety guarantees and documented limits.
- Do not weaken approval or ambiguous-outcome handling to simplify a demo.
- Use synthetic inputs and mock external effects in tests.
- Keep dependencies optional where possible.
- Be respectful and constructive.

Never submit tokens, secrets, private data or real customer records. Security
issues should be reported privately using SECURITY.md.
