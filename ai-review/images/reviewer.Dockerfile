ARG AI_REVIEW_BASE_IMAGE=python:3.15.3-slim-trixie@sha256:614f36057c9e5cc2d5e0f537d9e6986170e27bc010d05aefe969ab3e11da9f5f
# Codex's native package directory, shared by the builder prune and the final-stage shim.
ARG CODEX_VENDOR=@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl
FROM node:26.15.1-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS reviewer-clis
ARG CODEX_VENDOR

WORKDIR /opt/ai-review/reviewer-clis
COPY ai-review/images/package.json ai-review/images/package-lock.json ./

# Claude Code is proprietary, so nothing is removed from its packages.
# After postinstall opencode.exe is a self-contained native binary, so the platform
# package it was linked from, and OpenCode's second x64 variant, are redundant.
# Codex's voice runtime is unused, and so is its bundled bubblewrap: the reviewer has
# no shell tool to sandbox. Keep its code-mode host: model metadata can require
# code mode even when `features list` reports code_mode=false. The image's real
# tool-call probe, rather than a feature flag or --version, verifies this path.
# A change here must be stated in licenses/THIRD_PARTY_NOTICES.md.
RUN set -eu; \
    npm ci --omit=dev; \
    npm cache clean --force; \
    nm=node_modules; \
    cx="$nm/$CODEX_VENDOR"; \
    rm -r "$nm"/@opencode/cli-linux-*; \
    rm -r "$cx/codex-resources/voice" "$cx/codex-resources/bwrap"

FROM ${AI_REVIEW_BASE_IMAGE}

ARG CLAUDE_NPM_PACKAGE=@anthropic-ai/claude-code
ARG CODEX_NPM_PACKAGE=@openai/codex
ARG OPENCODE_NPM_PACKAGE=@opencode/cli
ARG CODEX_VENDOR

# Licence texts and notices for the third-party software installed below.
COPY ai-review/images/licenses /opt/ai-review/licenses

# No Node runtime ships: claude and opencode are native executables and codex is
# launched natively below.
#
# Copy with `cp -a`, not COPY: Claude's postinstall hard-links claude.exe to the binary
# in its platform package, and COPY would write that 326 MB file twice.
#
# Link each CLI's declared npm bin, refusing any target that is not a native ELF
# executable: with no node in the image, a JS entry point would be a broken CLI.
# Codex's declared bin is the codex.js launcher, so it becomes an exec shim that sets
# the environment codex.js sets and runs the entrypoint codex-package.json declares.
RUN --mount=type=bind,from=reviewer-clis,source=/opt/ai-review/reviewer-clis/node_modules,target=/tmp/reviewer-clis \
    set -eu; \
    nm=/usr/local/lib/node_modules; \
    mkdir -p "$nm"; \
    cp -a /tmp/reviewer-clis/. "$nm/"; \
    json_get() { python3 -c 'import functools, json, sys; print(functools.reduce(lambda v, k: v[k], sys.argv[2:], json.load(open(sys.argv[1], encoding="utf-8"))))' "$@"; }; \
    require_elf() { test "$(head -c 4 "$1" | od -An -tx1 | tr -d ' \n')" = 7f454c46 \
      || { echo "$1 is not a native executable" >&2; exit 1; }; }; \
    link_native() { \
      target="$(json_get "$nm/$1/package.json" bin "$2")"; \
      path="$1/${target#./}"; \
      require_elf "$nm/$path"; \
      chmod 0755 "$nm/$path"; \
      ln -sfn "../lib/node_modules/$path" "/usr/local/bin/$2"; \
    }; \
    link_native "$CLAUDE_NPM_PACKAGE" claude; \
    link_native "$OPENCODE_NPM_PACKAGE" opencode; \
    cx="$nm/$CODEX_VENDOR"; \
    entry="$cx/$(json_get "$cx/codex-package.json" entrypoint)"; \
    require_elf "$entry"; \
    test -x "$cx/bin/codex-code-mode-host"; \
    require_elf "$cx/bin/codex-code-mode-host"; \
    wc -c "$cx/bin/codex-code-mode-host"; \
    # Both reviewers use the rg shipped in the locked Codex platform package.
    rg="$cx/$(json_get "$cx/codex-package.json" pathDir)/rg"; \
    test -f "$rg"; test -x "$rg"; \
    require_elf "$rg"; \
    ln -s "$rg" /usr/local/bin/rg; \
    resolved="$(env -i PATH=/usr/local/bin:/usr/bin:/bin sh -c 'command -v rg')"; \
    test "$resolved" = "/usr/local/bin/rg"; \
    test "$resolved" -ef "$rg"; \
    "$resolved" --version; \
    printf '%s\n' '#!/bin/sh' \
      'unset CODEX_MANAGED_BY_BUN CODEX_MANAGED_BY_PNPM CODEX_MANAGED_BY_VITE_PLUS' \
      "CODEX_MANAGED_BY_NPM=1 CODEX_MANAGED_PACKAGE_ROOT=$nm/$CODEX_NPM_PACKAGE" \
      'export CODEX_MANAGED_BY_NPM CODEX_MANAGED_PACKAGE_ROOT' \
      "exec $entry \"\$@\"" > /usr/local/bin/codex; \
    chmod 0755 /usr/local/bin/codex; \
    if command -v node >/dev/null; then echo "reviewer image must not ship node" >&2; exit 1; fi; \
    if command -v cursor-agent >/dev/null || [ -e /usr/local/cursor-agent ]; then \
      echo "reviewer image must not ship the Cursor CLI" >&2; exit 1; \
    fi

# Build-time probes share one RUN so a single pair of tmpfs mounts keeps the CLIs'
# first-run state (install IDs, configs, logs, caches) out of every image layer.
RUN --mount=type=tmpfs,target=/root --mount=type=tmpfs,target=/tmp set -eu; \
    claude --version; \
    codex --version; \
    opencode --version; \
    if [ -d /etc/opencode ] && [ -n "$(find /etc/opencode -mindepth 1 -print -quit)" ]; then \
      echo "reviewer image must not carry ambient OpenCode system configuration" >&2; exit 1; \
    fi; \
    # The OpenCode adapter uses the loopback server API and a static session title to
    # prevent a separate title-inference model call. Keep the pinned server surface
    # fail-closed if any required serve flag changes.
    serve_help="$(opencode serve --help 2>&1)"; \
    printf '%s\n' "$serve_help" | grep -F -- '--stdio'; \
    printf '%s\n' "$serve_help" | grep -F -- '--hostname'; \
    printf '%s\n' "$serve_help" | grep -F -- '--port'; \
    # Probe both Claude stages with the registry's runtime argv and schema
    # transport. An accepted invocation emits an auth-error result without keys.
    python3 -m ai_review.reviewer_setup

WORKDIR /workspace
