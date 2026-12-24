#!/bin/sh
set -eu

usage() {
  echo "usage: $0 claude|codex|opencode <reviewer-image>" >&2
  exit 2
}
[ "$#" -eq 2 ] || usage
case "$1" in claude | codex | opencode) ;; *) usage ;; esac
seat="$1"
image="$2"
scripts="$(cd "$(dirname "$0")" && pwd)"

# The driver and the harness are mounted from this checkout and never ship. The
# CLI, runner and client are the image's own, with its PATH and uid.
#
# --network none is load-bearing: the stub provider is on loopback, which survives
# it, so a regression that reaches a real endpoint or downloads a tool fails here.
# Scratch is a container-local tmpfs, so a rootful daemon leaves nothing on the
# host. It allows exec because a Codex case runs a copied CLI from it.
run_profile() {
  profile="$1"
  shift
  timeout 900 docker run --rm \
    --network none \
    "$@" \
    --tmpfs /smoke:exec,mode=1777 \
    --mount "type=bind,src=$scripts/smoke_harness.py,dst=/probe/smoke_harness.py,readonly" \
    --mount "type=bind,src=$scripts/smoke_$seat.py,dst=/probe/smoke_$seat.py,readonly" \
    --env HOME=/smoke \
    "$image" \
    python3 "/probe/smoke_$seat.py" --profile "$profile"
}
status=0
run_profile stock || status=1
# Only the two DAC bypass capabilities are dropped, so uid 0 cannot read the
# mode-000 file in each fault case's copied snapshot.
run_profile faults --cap-drop DAC_OVERRIDE --cap-drop DAC_READ_SEARCH || status=1
exit "$status"
