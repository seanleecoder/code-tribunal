#!/bin/sh
# Mount the candidate only into disposable containers. Neither image ships it.
set -eu
image="${1:?usage: probe_grok_startup.sh <reviewer-image>}"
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

status=0
for stage in review critique; do
  for size in short full; do
    # The CLI unpacks its private runtime. Use the ordinary disposable image
    # layer for it and leave the noexec scratch mount and host policy alone.
    docker run --rm --platform linux/amd64 --network none --tmpfs /tmp \
      --workdir /tmp --env HOME=/tmp \
      --mount "type=bind,src=$work/grok,dst=/usr/local/bin/grok,readonly" \
      --mount "type=bind,src=$root/scripts/probe_grok_startup.py,dst=/probe.py,readonly" \
      "$image" python3 -I /probe.py "$version" "$stage" "$size" || status=1
  done
done
exit "$status"
