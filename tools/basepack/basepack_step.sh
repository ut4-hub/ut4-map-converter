#!/usr/bin/env bash
# basepack_step.sh - one maintenance pass over the three map base packs (docs/BASEPACK.md).  Runs on the publishing
# machine (authenticated `gh`); the work happens on a Linux host over ssh, at the lowest priority.  Call it in the
# background from the publish loop.  Own lock; a failure is logged and ignored.
#   BP_SSH        ssh target of the host            (required)
#   BP_ROOT       state directory on that host      (required)
#   BP_UNREALPAK  UE 5.9 UnrealPak on that host     (required)
#   BP_CACHE      optional: directory on the host with <plat>/<pak> copies of released paks
#   BP_LOCAL      local scratch for the copies in transit (default ~/.cache/ut4-basepack)
#   FORCE=1       run even if the last pass was less than BP_EVERY_MIN (60) minutes ago
set -uo pipefail
: "${BP_SSH:?}" "${BP_ROOT:?}" "${BP_UNREALPAK:?}"
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO=ut4-hub/ut4-install
L="${BP_LOCAL:-$HOME/.cache/ut4-basepack}"; mkdir -p "$L"
cfg() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$HERE/config.json" "$1"; }
S() { ssh -n -o BatchMode=yes -o ConnectTimeout=15 "$BP_SSH" "$@"; }

[ -n "${FORCE:-}" ] || [ -z "$(find "$L/stamp" -mmin -"${BP_EVERY_MIN:-60}" 2>/dev/null)" ] || exit 0
if ! mkdir "$L/lock" 2>/dev/null; then
  kill -0 "$(cat "$L/lock/pid" 2>/dev/null)" 2>/dev/null && exit 0
  rm -rf "$L/lock"; mkdir "$L/lock" || exit 0
fi
echo $$ > "$L/lock/pid"; trap 'rm -rf "$L/lock"' EXIT
touch "$L/stamp"
echo "=== $(date '+%F %T') basepack step"

S "mkdir -p $BP_ROOT/tool $BP_ROOT/tmp $BP_ROOT/out" || exit 1
scp -q -o BatchMode=yes "$HERE/basepack.py" "$HERE/config.json" "$HERE/../../cook/pak_read.py" "$BP_SSH:$BP_ROOT/tool/" || exit 1
release="$(cfg release)"   # off | draft | public

for plat in linux win mac; do
  client=$plat; [ $plat = win ] && client=win64
  gh release view "maps-$plat-v2" -R $REPO --json assets > "$L/assets-$plat.json" || { echo "FAIL $plat: no asset list"; continue; }
  bases=""
  for ch in stable nightly; do
    gh release download "client-$client-59-$ch" -R $REPO -p "basepak-$plat.txt" -O "$L/base-$plat-$ch.txt" --clobber 2>/dev/null
    [ -s "$L/base-$plat-$ch.txt" ] && bases="$bases --base $BP_ROOT/tmp/base-$plat-$ch.txt"
  done
  [ -n "$bases" ] || { echo "FAIL $plat: no client base list"; continue; }
  scp -q -o BatchMode=yes "$L/assets-$plat.json" "$L"/base-$plat-*.txt "$BP_SSH:$BP_ROOT/tmp/" || continue
  run="BP_ROOT=$BP_ROOT BP_UNREALPAK=$BP_UNREALPAK nice -n19 ionice -c2 -n7 flock -w 60 $BP_ROOT/tmp/$plat.lock python3 $BP_ROOT/tool/basepack.py"
  cache=""; [ -z "${BP_CACHE:-}" ] || cache="--cache $BP_CACHE/$plat"
  S "$run update --plat $plat --assets $BP_ROOT/tmp/assets-$plat.json $bases $cache --max-minutes 30" || { echo "FAIL $plat: update"; continue; }
  S "$run cut --plat $plat" || { echo "FAIL $plat: cut"; continue; }
  S "$run manifest --plat $plat --out $BP_ROOT/out/manifest-$plat.json.gz" || { echo "FAIL $plat: manifest"; continue; }

  [ "$release" = off ] && continue
  gen=$(S "python3 -c 'import json; print(json.load(open(\"$BP_ROOT/state/$plat/pack.json\"))[\"generation\"])'" 2>/dev/null) || continue
  tag="basepack-$plat-59-g$gen"     # no prefix the installer, ut4-play or the client look for
  if ! gh release view "$tag" -R $REPO --json tagName >/dev/null 2>&1; then
    d=""; [ "$release" = draft ] && d=--draft
    gh release create "$tag" -R $REPO $d --prerelease --latest=false --title "Map base pack ($plat, UE 5.9, generation $gen) - not used yet" \
      --notes "Assets shared by several map paks. Parts are immutable; new shared assets arrive as new parts. Nothing installs this yet." >/dev/null || { echo "FAIL $plat: release"; continue; }
  fi
  ok=1
  for part in $(S "$run unpublished --plat $plat"); do
    [ "$(df -g "$L" | awk 'NR==2{print $4}')" -ge 16 ] || { echo "hold: under 16 GB free here"; ok=0; break; }
    if scp -q -o BatchMode=yes "$BP_SSH:$BP_ROOT/packs/$plat/$part" "$L/$part" && gh release upload "$tag" "$L/$part" -R $REPO --clobber; then
      S "$run mark-published $part --plat $plat"; echo "uploaded $tag $part"
    else echo "FAIL $plat: upload $part"; ok=0; fi
    rm -f "$L/$part"
    [ $ok = 1 ] || break
  done
  # the manifest only after all its parts are there; uploaded only when it changed
  [ $ok = 1 ] || continue
  scp -q -o BatchMode=yes "$BP_SSH:$BP_ROOT/out/manifest-$plat.json.gz" "$L/new-$plat.json.gz" || continue
  if ! cmp -s <(gzip -dc "$L/new-$plat.json.gz") <(gzip -dc "$L/manifest-$plat.json.gz" 2>/dev/null); then
    mv "$L/new-$plat.json.gz" "$L/manifest-$plat.json.gz"
    gh release upload "$tag" "$L/manifest-$plat.json.gz" -R $REPO --clobber && echo "manifest $tag updated" || rm -f "$L/manifest-$plat.json.gz"
  else rm -f "$L/new-$plat.json.gz"; fi
done
echo "=== $(date '+%F %T') basepack step done"
