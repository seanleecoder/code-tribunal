# ADR-0005 — Replace the optional Cursor reviewer with Grok Build

- **Status** — Proposed. The shipped reviewer remains Cursor.
- **Date** — 2026-12-12
- **Scope** — Amend the named reviewers and tool policy in
  [ADR-0003](0003-product-invariants-and-complexity-envelope.md) and the CLI
  pin in decision 9 of [ADR-0004](0004-simplified-release-process.md).

## Context

The [unified Grok Build CLI](https://docs.grok.com/build/whats-new) brings
Cursor's agent harness to the `grok` command. The
[headless CI route](https://docs.grok.com/build/enterprise) uses an xAI key.
An existing decision to share repository content with Cursor does not establish
consent to send it to the xAI API or charge a different account.

## Proposed decision

In 4.0, replace `cursor` with `grok` in the trusted registry. The default panel
remains Claude, Codex and OpenCode. A deployment explicitly selecting Grok
supplies `XAI_API_KEY` and may override the named model with
`AI_REVIEW_GROK_MODEL`. Effort remains unset. The runner owns the
[API base](https://docs.grok.com/build/settings/reference) and supplies no
other provider or platform credential to the CLI.

Version the closed reviewer set as `review_config.v5`. Require operators to
remove Cursor settings and choose their roster when upgrading. An alias could
silently change where review data goes. Two concurrent identities could
double-count a vote. Keep existing thread matching, historical attribution,
review and critique rounds, artifact schemas and reducer rules.

Pin the versioned Linux x86-64 executable by SHA-256 and disable updates.
Replace the Cursor download and its packaging exceptions only after verifying
redistribution terms and qualifying the candidate. Keep the signed tag,
template pins and Candidate Canary as the release process.

## Required evidence

- Use the exact Linux build in the reviewer image with standard container
  restrictions. Verify isolated noninteractive authentication, intended
  destination and model, full prompt delivery, and cleanup after timeout.
- Give review access only to read and search the sanitized snapshot. Critique
  gets an empty workspace and no tools. Check enforced denials, including
  outside paths, writes and shell access. Exclude project configuration,
  hooks, plugins, memory, other agents, MCP and web tools. The previous
  Cursor sandbox exception does not transfer.
- Verify one final answer after retries and reject nonzero exits and ambiguous
  streams. Require correlated tool results before claiming a repository read
  in Candidate Canary. Carrying unverified reads forward would require an
  explicit decision here.
- Exercise both stages and thread continuity on GitHub and GitLab. Include the
  GitLab hostile campaign because the CI template changes.

The [offline probe](../development/testing.md#grok-build-candidate) tests
scripted replies with a synthetic credential. In the
[2.0.15 run](https://github.com/seanleecoder/code-tribunal/actions/runs/49021861519)
each invocation also requested a session title from the provider. Before
adoption, disable this call or explicitly account for the additional prompt
disclosure and potential cost in the decision and operator guidance. Keep
the current release and its matching settings available for rollback.
