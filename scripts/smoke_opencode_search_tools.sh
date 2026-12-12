#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
  echo "usage: $0 <reviewer-image>" >&2
  exit 2
fi
image="$1"

repo_root="$(cd "$(dirname "$0")/.." && pwd)"
driver="$repo_root/scripts/smoke_opencode_search_tools.py"
smoke_dir="$(mktemp -d)"
cleanup() {
  rm -rf "$smoke_dir" 2>/dev/null || true
}
trap cleanup EXIT

# HOME must exist before the container starts: it lives on the bind mount, and
# opencode serve is not required to create its own state directory.
mkdir -p "$smoke_dir/home"

# Use the shipped client and binaries with isolated writable state. Loopback
# works without egress, and OpenCode cannot download tools during preflight.
timeout 300 docker run --rm \
  --network none \
  --mount "type=bind,src=$smoke_dir,dst=/smoke" \
  --mount "type=bind,src=$driver,dst=/probe/smoke_opencode_search_tools.py,readonly" \
  --env HOME=/smoke/home \
  --env PATH=/usr/local/bin:/usr/bin:/bin \
  "$image" \
  python3 /probe/smoke_opencode_search_tools.py
