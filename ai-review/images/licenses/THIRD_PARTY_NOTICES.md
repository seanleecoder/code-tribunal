# Third-party software in the reviewer image

Code Tribunal's own code is licensed under Apache-2.0 (`/opt/ai-review/LICENSE` in
the images). That licence does not cover the third-party software installed beside
it. Each component below keeps its own licence and copyright.

`/usr/local/lib/node_modules` holds the reviewer CLIs. Each package's `package.json`
there records its exact version. The licence texts named here are in this directory.

## Claude Code

Copyright Anthropic PBC. All rights reserved. **Proprietary**, not open source.
Use is subject to Anthropic's [legal agreements](https://code.claude.com/docs/en/legal-and-compliance).

The packages `@anthropic-ai/claude-code` and `@anthropic-ai/claude-code-linux-x64`
are included as npm installs them, with their own `LICENSE.md` files.

## OpenAI Codex

Copyright 2025 OpenAI. Apache-2.0: [LICENSE](codex/LICENSE), [NOTICE](codex/NOTICE).
Source: <https://github.com/openai/codex>, tag `rust-v<version>`.

Changes to the published `@openai/codex-linux-x64` package: the voice runtime
(`codex-resources/voice`) and the bundled bubblewrap (`codex-resources/bwrap`) are
removed, and a shell launcher replaces the `codex.js` entry point. The remaining
files are unmodified.

Codex includes:

- code derived from WezTerm, MIT: [licence](codex/LICENSE-wezterm)
- V8, BSD-3-Clause: [licence](codex/LICENSE-v8)
- rusty_v8, MIT: [licence](codex/LICENSE-rusty_v8)

## ripgrep

Copyright 2015 Andrew Gallant. Unlicense or MIT, used here under
[MIT](ripgrep/LICENSE-MIT). The executable ships inside the Codex package.
Source: <https://github.com/BurntSushi/ripgrep>.

ripgrep includes:

- PCRE2, BSD-3-Clause: [licence](ripgrep/LICENCE-pcre2)
- sljit, BSD-2-Clause: [licence](ripgrep/LICENSE-sljit)
- jemalloc, BSD-2-Clause: [licence](ripgrep/COPYING-jemalloc)

## OpenCode

Copyright 2025 opencode. MIT: [LICENSE](opencode/LICENSE).
Source: <https://github.com/anomalyco/opencode>, tag `v<version>`.

Changes to the installed packages: the `@opencode/cli-linux-*` platform packages are
removed after installation. The executable is unmodified.

The executable embeds the Bun runtime, which is MIT-licensed and statically links
JavaScriptCore and WebKit code (LGPL-2.0 or later, and LGPL-2.1) and TinyCC
(LGPL-2.1). [Bun's licence file](opencode/LICENSE-bun) lists its components, where to
get their source, and how to rebuild Bun with a changed library. The licence texts are
[LGPL-2.0](opencode/LGPL-2.0) and [LGPL-2.1](opencode/LGPL-2.1).
Source: <https://github.com/oven-sh/bun> and <https://github.com/oven-sh/WebKit>.

## Other software

Python packages carry their licences in their `*.dist-info` directories. Debian
packages carry theirs in `/usr/share/doc/<package>/copyright`.

The Codex, ripgrep and OpenCode executables also contain many smaller Rust and
JavaScript libraries. Their publishers do not ship a complete list with the binaries.
The source repositories above, at the matching tags, record them in their lockfiles.
