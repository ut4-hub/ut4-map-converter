#!/usr/bin/env bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# unpull-map.sh <Map> <linux sha12> <mac sha12> <win sha12>: put back exactly the paks that pull-map.sh saved on the queue host (mapport/pulled/<Map>/<os>/). Refuses while the hold starts with PULL.
set -u; [ $# -eq 4 ] || { sed -n 2p "$0"; exit 1; }
M=$1; [[ $M =~ ^[A-Za-z0-9._+-]+$ ]] || { echo "REFUSED: bad name"; exit 1; }
UI=$HOME/ut4-publish/clones/pub-ui
[ -n "${UT_REL_LOCKED:-}" ] || UT_REL_LOCKED=1 exec lockf -k "$HOME/ut4-publish/release.lock" bash "$0" "$@"
ssh -n -o BatchMode=yes $UT_QUEUE_SSH "! head -c 4 /mnt/nvme/ut4/mapport/work-mapport/batch59/claims/$M/hold 2>/dev/null | grep -q PULL" || { echo "REFUSED: hold of $M still says PULL (or the queue host not reachable)"; exit 1; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; rc=0
for x in linux:$2 mac:$3 win:$4; do l=${x%%:*}; s=${x#*:}; mkdir -p "$T/$l"
  scp -q -o BatchMode=yes "$UT_QUEUE_SSH:/mnt/nvme/ut4/mapport/pulled/$M/$l/*.pak" "$T/$l/" || { echo "$l: no saved pak"; rc=1; continue; }
  h=$(shasum -a 256 "$T/$l"/*.pak | cut -c1-12); [ "$h" = "$s" ] || { echo "$l: checksum $h, expected $s: not uploaded"; rc=1; continue; }
  bash "$UI/scripts/publish-map-pak.sh" "$l" "$T/$l"/*.pak 2>&1 | grep -E "SIGN-OK|ERROR|upload|WARN|X " | tail -n 4
  n=$(gh release view maps-$l-v2 -R ut4-hub/ut4-install --json assets -q '.assets[].name' | grep -c "^$M-.*pak\$"); echo "$l public paks of $M: $n ($h)"; [ "$n" = 1 ] || rc=1
done; exit $rc
