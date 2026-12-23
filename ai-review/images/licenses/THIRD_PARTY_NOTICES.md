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

Changes to the installed packages: the voice runtime (`codex-resources/voice`) and the
bundled bubblewrap (`codex-resources/bwrap`) are removed from
`@openai/codex-linux-x64`. The remaining files in both packages are unmodified.

`@openai/codex` keeps its `bin/codex.js` launcher, but the image has no Node runtime to
run it. Code Tribunal's own shell launcher, `/usr/local/bin/codex`, sets the
environment and runs the native executable from `@openai/codex-linux-x64` instead.

Codex includes:

- Ratatui and code derived from it, MIT: [licence](codex/LICENSE-ratatui), from
  <https://github.com/ratatui/ratatui>, tag `ratatui-v0.30.2`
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

### Bun, embedded in OpenCode

The executable embeds the Bun runtime.
Source: <https://github.com/oven-sh/bun> and <https://github.com/oven-sh/WebKit>.

[Bun's licence file](opencode/LICENSE-bun) is an unchanged copy of `LICENSE.md` at tag
`bun-v1.4.4`, the version that OpenCode's source declares at tag `v2.6.6`. This records
where the text came from. It does not identify the Bun build inside the executable.

Bun's licence file says "Bun itself is MIT-licensed", but gives no copyright line and no
permission text. The [MIT template](opencode/MIT-template) shows the standard wording,
for reference only. It is not a notice from Bun, and its placeholders are left unfilled.
It is `text/MIT.txt` from <https://github.com/spdx/license-list-data>, commit
`8ef412df51e71cd92dafdf837676973375627222`.

Bun's licence file also lists other components. This is what this directory holds for
each entry in it. Bun may contain components that the file does not list, and an entry
is not proof that the component is in the Linux executable.

Licence text included, but no component-specific copyright notice:

- JavaScriptCore and WebKit code: [LGPL-2.0](opencode/LGPL-2.0) and
  [LGPL-2.1](opencode/LGPL-2.1). The "JavaScriptCore" section says where to get the
  source and how to rebuild Bun with a changed library.
- TinyCC: [LGPL-2.1](opencode/LGPL-2.1).

Named in Bun's licence file, but **no individual notice included here**:

- The other native code in the "Linked libraries" table, from `boringssl` to the LLVM
  libc++abi fallback: boringssl, brotli, libarchive, lol-html, ls-hpack, ls-qpack,
  lsquic (with parts from Chromium proto-quic), mimalloc, picohttp, zstd, simdutf,
  uSockets, zlib-ng, c-ares, libicu, libbase64, libdeflate, libjpeg-turbo, libspng,
  libwebp, highway, uucode, the uWebSockets fork, and the `__cxa_thread_atexit`
  fallback from LLVM libc++abi. The table also lists libuv, on Windows only, and parts
  of TigerBeetle's IO code, linked to a Windows source file.
- The ported tools in the rest of that table, from the `typescript-go` row to the
  final `sort-package-json` and `git-hooks-list` row. These cover `bun check`,
  `bun lint`, `bun fmt` and the text diff in `bun test`.
- Every package in the "Polyfills" table, from `acorn` to `vm-browserify`.
- esbuild, in the "Additional credits" section. That section's other entry credits a
  person for the name "Bun" and names no software. The file states no licence for esbuild.

The test cases named after the "Linked libraries" table are, according to that file,
not part of the Bun binary.

## Other software

Python packages carry their licences in their `*.dist-info` directories. Debian
packages carry theirs in `/usr/share/doc/<package>/copyright`.

The Codex, ripgrep and OpenCode executables also contain many smaller Rust and
JavaScript libraries. Their publishers do not ship a complete list with the binaries.
The source repositories above, at the matching tags, record them in their lockfiles.
