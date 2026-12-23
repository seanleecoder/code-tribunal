#!/bin/sh
# Mount the candidate only into disposable containers. Neither image ships it.
set -eu
if [ "$#" -ne 1 ] && ! { [ "$#" -eq 2 ] && { [ "$2" = strict ] || [ "$2" = landlock ]; }; }; then
  echo 'usage: probe_grok_startup.sh <reviewer-image> [strict|landlock]' >&2
  exit 2
fi
image="$1"
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
pin="$root/ai-review/images/grok-cli.pin"
version="$(sed -n 's/^version=//p' "$pin")"
url="$(sed -n 's/^url=//p' "$pin")"
digest="$(sed -n 's/^sha256=//p' "$pin")"
curl --fail --silent --show-error --proto '=https' --max-time 180 "$url" -o "$work/grok"
printf '%s  %s\n' "$digest" "$work/grok" | sha256sum --check -
chmod 0555 "$work/grok"

run_case() {
  stage="$1"
  scenario="$2"
  shift 2
  docker run --rm --platform linux/amd64 --network none --tmpfs /tmp \
    --workdir /tmp --env HOME=/tmp "$@" \
    --mount "type=bind,src=$work/grok,dst=/usr/local/bin/grok,readonly" \
    --mount "type=bind,src=$root/scripts/probe_grok_startup.py,dst=/probe.py,readonly" \
    "$image" python3 -P /probe.py "$version" "$stage" "$scenario"
}

if [ "${2:-}" = strict ]; then
  # A single independent strict-profile experiment. The reviewer image lacks
  # bwrap. Mount the Debian trixie binary only here, with normal Docker policy.
  curl --fail --silent --show-error --proto '=https' --max-time 60 \
    https://deb.debian.org/debian/pool/main/b/bubblewrap/bubblewrap_0.12.0-1~deb13u1_amd64.deb \
    -o "$work/bwrap.deb"
  printf '%s  %s\n' 70aca4fa8daeacb677ec00e8063eb586f08ae3d94b1f11e684370b5524c43431 \
    "$work/bwrap.deb" | sha256sum --check -
  dpkg-deb --extract "$work/bwrap.deb" "$work/debian"

  run_case review strict --mount \
    "type=bind,src=$work/debian/usr/bin/bwrap,dst=/usr/bin/bwrap,readonly"
  exit 0
fi

status=0
if [ "${2:-}" = landlock ]; then
  # The same base profile in the unmodified image, without Bubblewrap.
  for scenario in landlock landlock-outside landlock-tmp; do
    run_case review "$scenario" || status=1
  done
  exit "$status"
fi

run_case review mcp || status=1
for stage in review critique; do
  for scenario in acp short full timeout; do
    run_case "$stage" "$scenario" || status=1
  done
done
for scenario in denied outside grep grep-outside; do
  run_case review "$scenario" || status=1
done
exit "$status"
