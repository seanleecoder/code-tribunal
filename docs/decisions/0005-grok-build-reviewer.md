# ADR-0005 — Replace the optional Cursor reviewer with Grok Build

- **Status** — Proposed. Migration deferred. The Cursor seat is
  [paused](0003-product-invariants-and-complexity-envelope.md#amendment-2026-12-23-cursor-seat-paused)
  and its CLI is no longer shipped.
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

In a later major release, replace `cursor` with `grok` in the trusted
registry. The default panel remains Claude, Codex and OpenCode. A deployment
explicitly selecting Grok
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
Add the Grok download to the reviewer image only after verifying
redistribution terms and qualifying the candidate. Keep the signed tag,
template pins and Candidate Canary as the release process.

## Required evidence

- Use the exact Linux build in the reviewer image with standard container
  restrictions. Verify isolated noninteractive authentication, intended
  destination and model, full prompt delivery, and cleanup after timeout.
- Limit review to reading, listing and searching the sanitized snapshot. Critique
  gets an empty workspace and no tools. Check enforced denials, including
  outside paths, writes and shell access. Exclude project configuration,
  hooks, plugins, memory, other agents, web tools and all MCP servers except
  the proposed internal server below. The previous Cursor sandbox exception
  does not transfer.
- Verify one final answer after retries and reject nonzero exits and ambiguous
  streams. Require correlated tool results before claiming a repository read
  in Candidate Canary. Carrying unverified reads forward would require an
  explicit decision here.
- Exercise both stages and thread continuity on GitHub and GitLab. Include the
  GitLab hostile campaign because the CI template changes.

## Qualification limits

The [offline probe](../development/testing.md#grok-build-candidate) tests
scripted replies with a synthetic credential. Keep the current release and
its matching settings available for rollback.

### Tool isolation

The [strict sandbox](https://docs.grok.com/build/features/sandbox) needs
Bubblewrap on Linux. The reviewer image [lacks the executable](https://github.com/seanleecoder/code-tribunal/actions/runs/49055904591/job/150895786961).
With a [test-only Bubblewrap mount](https://github.com/seanleecoder/code-tribunal/actions/runs/49056196860/job/150896753833),
Docker refused namespace creation before any model request. Keep the existing
container restrictions. Adoption requires a working isolation design under
those restrictions and evidence for each permitted tool. Any reliance on
CLI permissions alone requires an explicit decision here.

Landlock alone is not available for this either. The
[Landlock experiment](https://github.com/seanleecoder/code-tribunal/actions/runs/51409882713/job/158850971856)
requested a custom profile that extends `strict` without a `deny` list, in
the unmodified image. The kernel reported Landlock ABI 8, but 2.0.15 exited
before any model request because it could not run Bubblewrap. Whether
Landlock would have confined reads remains untested. The
[sandbox guide](https://github.com/xai-org/grok-build/blob/2bdd1d6a6369de0e8c68132ea4539e9abd9e14a8/crates/codegen/xai-grok-pager/docs/user-guide/18-sandbox.md)
explains the refusal: every base profile except `devbox` write-protects
Grok's own configuration through read-only mounts, and `devbox` reads
everywhere. In the public source, `strict` also grants reads of `/tmp`,
`/var`, `/etc`, `/proc` and the Grok home, so it is wider than the snapshot.

[The permission checks](https://github.com/seanleecoder/code-tribunal/actions/runs/49057120637/job/150899793157)
show why the current configuration fails. An explicit `Read` denial prevented
access to a generated file. With `dontAsk` and only snapshot-scoped allow
rules for `Read` and `Grep`, both tools returned content from an unlisted
sibling directory to the loopback provider. The
[permission rules](https://docs.grok.com/build/features/permissions)
control approval of individual calls. We cannot rely on the tested allow
rules to confine access to the snapshot. Keep the candidate blocked until
both outside-directory checks pass under an accepted isolation design.

### Proposed internal server exception

Test the [Codex precedent](0003-product-invariants-and-complexity-envelope.md#amendment-2026-11-17-no-shell-codex)
under standard container restrictions. During review, only the image's
[read-only server](../../ai-review/src/ai_review/codex_repo_tools.py) may
provide tools. The runner fixes its command and snapshot root. Grok must
offer only that server's `read_file`, `grep` and `list_dir` directly, with
no native tools or general-purpose tool discovery or dispatch. The server
must receive no provider credentials. Critique has neither a server nor
tools.

The [Grok MCP guide](https://docs.grok.com/build/features/mcp-servers.md)
covers the terminal UI and documents project overrides. The offline test
starts the headless CLI in a clean, empty directory separate from the
snapshot. Only the server gets the snapshot path in its configuration.
Require evidence of the server starting and returning fixture content
before testing its full containment policy.

[The 2.0.15 feasibility run](https://github.com/seanleecoder/code-tribunal/actions/runs/49064738265/job/150924287921)
failed before a verified read. After the headless process exited, `grok mcp
list` recognized the configured server. A separate `grok mcp doctor repo`
invocation passed `XAI_API_KEY` and `GROK_*` variables to the server even
with an empty `env` map. The server refused to start. Only a synthetic key
was present. This establishes inheritance during diagnosis. The headless
child environment remains unverified. Keep the existing server checks and
require a demonstrated credential-free launch before pursuing this route.

### Session-scoped server registration

The [Agent Client Protocol (ACP) test](https://github.com/seanleecoder/code-tribunal/actions/runs/49068781374/job/150937225532)
used the same 2.0.15 binary and Docker policy. The client supplied the
repository server directly in `session/new` for review and an empty server
list for critique. Both sessions opened. The client sent a 500,000-byte
ASCII text block to each session. The entire stage request at the stub
measured 171,656 bytes for review and 171,315 for critique. Neither
contained the complete prompt. Both separate title requests included
the first 8,000 prompt bytes.

The stub rejected the incomplete stage requests before issuing a tool
call or a scripted answer. ACP server startup, credential isolation,
actual tool execution and final answers remain unverified. No live child
processes remained after cleanup. The separate `mcp doctor` refusal
provides no evidence about the ACP child environment.

Defer migration. Reopen qualification when a supported configuration or
pinned build addresses prompt delivery and either exclusive tools with
credential-free server startup or documented native snapshot confinement
under standard Docker restrictions. A version bump alone provides no evidence
of either. Require fresh offline tests of the relevant access controls
before considering live testing.

### Session titles

In [both stages on 2.0.15](https://github.com/seanleecoder/code-tribunal/actions/runs/49056196860/job/150896753833),
the CLI sent an extra request to the configured provider to name the session.
It included the entire 20-byte control or the first 8,000 bytes of the
500,000-byte ASCII fixture. These measurements do not establish a general
limit for other inputs. Returning HTTP 401 still lets the main turn finish.
By then the provider has received that prompt content.

The [settings](https://docs.grok.com/build/settings/reference) and
[headless options](https://docs.grok.com/build/cli/headless-scripting) do
not document a switch to suppress title generation. The
[session rename command](https://docs.grok.com/build/features/sessions)
changes an existing title. Before adoption, demonstrate suppression at the
source or explicitly accept the additional request and document its content
and possible cost in the opt-in instructions. A title never contributes a
review or a vote.

### Redistribution

The [public source repository](https://github.com/xai-org/grok-build#license)
identifies its first-party code as Apache-2.0 and lists separate third-party
notices. The [license](https://github.com/xai-org/grok-build/blob/main/LICENSE)
covers distribution of that work subject to its conditions. The
[enterprise terms](https://spacexsi.com/legal/terms-of-service-enterprise)
describe providing API integrations to end users. Neither reference
establishes that the entire pinned unified executable, including its
bundled agent service, is covered for redistribution in a public image.

Keep the candidate as a temporary test mount. Before including it in a
published image, obtain terms covering that exact distribution and identify
the licenses and notices to ship with it. Record the evidence in the
[supply-chain guide](../../ai-review/images/SUPPLY_CHAIN.md) at cutover.
