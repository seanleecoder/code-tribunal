# Contributing

[Set up your checkout](docs/development/setup.md), then run the gate that CI runs:

```bash
make quality
```

Coding agents start from [`AGENTS.md`](AGENTS.md). All developer pages are listed in
[docs/development/](docs/development/README.md).

## Pull requests

- Summarize the change, and link its finding or spec if there is one.
- Change one major boundary: input preparation, adapters, critique, consensus, posting and state,
  platform code, release and supply chain, or documentation and tooling. If you must cross one,
  explain why contract, migration and deletion cannot be separate steps.
- Keep policy decisions apart from follow-ups that only observe. Add an abstraction only if it
  removes duplication at once or implements an accepted decision.
- Test every change of behavior or contract, and document new settings in the
  [configuration reference](docs/configuration.md).
- Keep examples pinned and parseable.
- Keep credentials, CLI session files, prompts, proprietary source and sensitive model output out
  of logs and fixtures.
- Give a temporary second path a removal condition in
  [temporary compatibility](docs/development/temporary-compatibility.md).
- When a spec is done, update its index and delete it.

Do not keep a wrapper for a private function; see the
[compatibility boundary](docs/development/architecture.md#compatibility-boundary).

**A fourth reviewer** needs a new accepted
[ADR](docs/decisions/0003-product-invariants-and-complexity-envelope.md#decision) first. Its adapter
must check model and endpoint, clean the environment, receive only its own credential, use the
strictest read-only mode without a shell, and write valid finding and critique files. Document
honestly what its network access allows.

## Writing docs

- Start with what the reader needs to do or know. Use short, plain sentences.
- Add to the page that owns the topic, and link to it from elsewhere.
- Describe current behavior. Mention an older release only while it still affects a
  migration, rollback, recovery, saved state, security, evidence or a
  [compatibility path](docs/development/temporary-compatibility.md). Other history
  belongs in the changelog.
- Name the test or script instead of retelling its cases.
- Keep dates, tested scope and limits on evidence and security claims.

## Candidate canary

The canary tests a pair of images on real platforms before a release. See the
[evidence runbook](docs/evidence/RUNBOOK.md#candidate-canary).
