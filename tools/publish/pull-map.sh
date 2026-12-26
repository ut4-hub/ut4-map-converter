#!/usr/bin/env bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# pull-map.sh <Map> [<Map>...]: remove maps' paks from the three 5.9 map releases, re-signing each release once. Waits only for a publish step in progress.
set -u; [ $# -ge 1 ] || { echo "usage: $0 <Map>..."; exit 1; }
R=ut4-hub/ut4-install; UI=$HOME/ut4-publish/clones/pub-ui
for M in "$@"; do [[ $M =~ ^[A-Za-z0-9._+-]+$ ]] || { echo "REFUSED: bad name $M"; exit 1; }
  ssh -n -o BatchMode=yes $UT_QUEUE_SSH "test -f /mnt/nvme/ut4/mapport/work-mapport/batch59/claims/$M/hold" || { echo "REFUSED: no hold file for $M (the loop would republish it); nothing pulled"; exit 1; }; done
# only one release writer at a time (tick.sh takes the same lock for its publish steps; Mac cooks do not hold it)
[ -n "${UT_REL_LOCKED:-}" ] || UT_REL_LOCKED=1 exec lockf -k "$HOME/ut4-publish/release.lock" bash "$0" "$@"
rc=0
for p in linux:Linux mac:Mac win:Windows; do l=${p%%:*}; P=${p#*:}
  names=$(gh release view maps-$l-v2 -R $R --json assets -q '.assets[].name'); [ -n "$names" ] || { echo "ERROR: cannot list $l"; rc=1; continue; }
  for M in "$@"; do for a in "$M-${P}NoEditor.pak" "$M-Recovered-${P}NoEditor.pak"; do
    # keep a copy of exactly what was public (the queue host mapport/pulled/<Map>/<os>/), so that a wrong pull can be undone: first a local file with the release's checksum,
    # else a download that gives up when it is slow (under 1 MB/s for 20 s, 150 s at most); a failed copy warns and does not stop the pull
    grep -Fqx "$a" <<<"$names" && { dg=$(gh release view maps-$l-v2 -R $R --json assets -q ".assets[]|select(.name==\"$a\")|.digest" | sed 's/^sha256://'); ssh -o BatchMode=yes $UT_QUEUE_SSH bash -s -- "$M" "$l" "$a" "${dg:-none}" "https://github.com/$R/releases/download/maps-$l-v2/${a//+/%2B}" <<'N' || echo "WARNING: no copy of $a saved"; }
M=$1 l=$2 a=$3 dg=$4 u=$5; B=/mnt/nvme/ut4/mapport; d=$B/pulled/$M/$l; mkdir -p "$d"; rm -f "$d/$a.part"
for f in "$B/recovered/$M/paks/"*.pak "$B/recovered/$M/paks/"*.pak.stale; do [ -f "$f" ] && [ "$(sha256sum < "$f" | cut -d' ' -f1)" = "$dg" ] && { cp -p "$f" "$d/$a" && echo "saved $l ${dg:0:12} (local copy)"; exit; }; done
curl -fsSL --speed-limit 1000000 --speed-time 20 --max-time 150 -o "$d/$a.part" "$u" && h=$(sha256sum < "$d/$a.part" | cut -d' ' -f1) && { [ "$dg" = none ] || [ "$h" = "$dg" ]; } && mv "$d/$a.part" "$d/$a" && echo "saved $l ${h:0:12} (download)"
N
    grep -Fqx "$a" <<<"$names" && gh release delete-asset maps-$l-v2 "$a" -R $R --yes && echo "removed $a"; done; done
  bash $UI/scripts/publish-map-pak.sh --sign-only $l 2>&1 | grep -E "SIGN-OK|ERROR" | tail -1
  now=$(gh release view maps-$l-v2 -R $R --json assets -q '.assets[].name'); left=
  for M in "$@"; do for a in "$M-${P}NoEditor.pak" "$M-Recovered-${P}NoEditor.pak"; do grep -Fqx "$a" <<<"$now" && left="$left $a"; done; done
  echo "$l paks=$(grep -c '\.pak$' <<<"$now") left:${left:- none}"; [ -z "$left" ] || rc=1
done
exit $rc
