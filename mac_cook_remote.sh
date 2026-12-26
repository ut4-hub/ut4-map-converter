#!/usr/bin/env bash
# mac_cook_remote.sh <Map> <base pak list>      (runs on the Mac)
# One map's hand-off is fetched by rsync over ssh from the build host into a LOCAL work folder, checked, cooked by mac_cook_pak.sh from that copy, and the copy is deleted (also after a failure).
# The Mac needs no network share: nothing here reads ~/mnt or any smb/nfs mount.
# Settings (environment, or the file $MAC_NOSHARE_ENV, default ~/.config/ut4-mac/noshare.env, not in git; host and user live only there):
#   MAC_BUILD_SSH       user@host of the build host ("-" = the hand-off root is a local folder, for tests)
#   MAC_BUILD_HANDOFF   the hand-off root on the build host (<root>/<Map>/STAGED ...)
#   MAC_WORK            local work folder (default $MAC_SCRATCH/handoff-copy), one map at a time (lock folder inside)
#   MAPPORT_DDC         the local cache folder (default $MAC_SCRATCH/ddc-local); MAC_DDC_MAX_GB its upper limit (default 60)
#   MAC_SSH_OPTS, MAC_COOK_PAK (default mac_cook_pak.sh beside this), LINUX_LEVEL_SHA / LINUX_PAK_EPOCH (as for batch59_mac.sh), MAC_FREE_MARGIN_GB (default 2)
# Exit: 0 cooked; 2 usage/settings; 3 another map is being fetched/cooked (lock); 4 hand-off refused (STAGED changed twice, no STAGED, stale); 5 copy not equal to the hand-off; 6 network share path;
#       7 not enough free space; else the exit code of mac_cook_pak.sh.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MAP="${1:?usage: mac_cook_remote.sh <Map> <base pak list>}"; BASE="${2:?base pak list}"
case "$MAP" in */*|.*|"") echo "FATAL: bad map name"; exit 2;; esac
ENVF="${MAC_NOSHARE_ENV:-$HOME/.config/ut4-mac/noshare.env}"; [ -f "$ENVF" ] && . "$ENVF"
BH="${MAC_BUILD_SSH:-}"; ROOT="${MAC_BUILD_HANDOFF:-}"
[ -n "$BH" ] && [ -n "$ROOT" ] || { echo "FATAL: MAC_BUILD_SSH and MAC_BUILD_HANDOFF are not set (environment or $ENVF)"; exit 2; }
S="${MAC_SCRATCH:-/Volumes/UE59Mac/mapport-scratch}"; WORK="${MAC_WORK:-$S/handoff-copy}"; export MAPPORT_DDC="${MAPPORT_DDC:-$S/ddc-local}"
. "$HERE/mac_noshare.sh"
for pair in "work:$WORK" "cache:$MAPPORT_DDC" "scratch:$S" "base list:$BASE"; do mac_noshare_assert "${pair%%:*}" "${pair#*:}" || exit 6; done
mkdir -p "$WORK" || { echo "FATAL: cannot make $WORK"; exit 2; }
LOCK="$WORK/.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  op=$(cat "$LOCK/pid" 2>/dev/null); if [ -n "$op" ] && ps -p "$op" >/dev/null 2>&1; then echo "FATAL: another hand-off is being fetched or cooked (pid $op, $(cat "$LOCK/map" 2>/dev/null))"; exit 3; fi
  rm -rf "$LOCK"; mkdir "$LOCK" 2>/dev/null || { echo "FATAL: lock $LOCK"; exit 3; }          # the owner is gone: stale lock
fi
echo $$ > "$LOCK/pid"; echo "$MAP" > "$LOCK/map"
COPY="$WORK/$MAP"; trap 'rm -rf "$COPY"; rm -rf "$LOCK"' EXIT
sha256() { if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -c1-64; else sha256sum "$1" | cut -c1-64; fi; }
if [ "$BH" = "-" ]; then rrun() { sh -c "$1"; }; RSRC="$ROOT/$MAP/"; else rrun() { ssh -n ${MAC_SSH_OPTS:-} "$BH" "$1"; }; RSRC="$BH:$ROOT/$MAP/"; fi
RSH=""; [ "$BH" = "-" ] || RSH="ssh ${MAC_SSH_OPTS:-}"
q() { printf %s "$1" | sed "s/'/'\\\\''/g; 1s/^/'/; \$s/\$/'/"; }
rm -rf "$COPY"
sz=$(rrun "du -sk $(q "$ROOT/$MAP") | cut -f1") || sz=""; [ -n "$sz" ] || { echo "FATAL: hand-off of $MAP not readable on the build host"; exit 4; }
free=$(df -k "$WORK" | awk 'NR==2{print $4}'); need=$(( sz + ${MAC_FREE_MARGIN_GB:-2} * 1024 * 1024 ))
[ "${free:-0}" -ge "$need" ] || { echo "FATAL: ${free:-?} kB free in $WORK, the hand-off needs $sz kB plus the margin"; exit 7; }
fetch() {
  local s1 s2
  s1=$(rrun "head -n 1 $(q "$ROOT/$MAP/STAGED") 2>/dev/null" | tr -d ' \r\n'); [ -n "$s1" ] || { echo "REFUSE $MAP: no STAGED in the hand-off"; return 4; }
  if [ -n "$RSH" ]; then rsync -rlt --delete -e "$RSH" "$RSRC" "$COPY/" || return 5; else rsync -rlt --delete "$RSRC" "$COPY/" || return 5; fi
  s2=$(rrun "head -n 1 $(q "$ROOT/$MAP/STAGED") 2>/dev/null" | tr -d ' \r\n')
  [ "$s1" = "$s2" ] && [ "$(head -n 1 "$COPY/STAGED" 2>/dev/null | tr -d ' \r\n')" = "$s1" ] || return 8
  return 0
}
fetch; rc=$?
if [ $rc = 8 ]; then echo "STAGED changed while the copy ran: fetching once more"; rm -rf "$COPY"; fetch; rc=$?; [ $rc != 8 ] || { echo "REFUSE $MAP: STAGED changed during both copies (the hand-off is being restaged): no cook"; exit 4; }; fi
[ $rc = 0 ] || { [ $rc = 4 ] && exit 4; echo "FATAL: the copy of the hand-off failed (rsync)"; exit 5; }
# the copy is the hand-off: every file of SHA256SUMS with its checksum, and LEVEL_SHA256 as on the build host
[ -s "$COPY/SHA256SUMS" ] || { echo "FATAL: no SHA256SUMS in the hand-off: cannot check the copy"; exit 5; }
n=0; while read -r h f; do
  [ ${#h} = 64 ] || continue; n=$((n+1)); [ -f "$COPY/$f" ] && [ "$(sha256 "$COPY/$f")" = "$h" ] || { echo "FATAL: $f of the copy differs from SHA256SUMS: no cook"; exit 5; }
done < "$COPY/SHA256SUMS"
[ "$n" -gt 0 ] || { echo "FATAL: SHA256SUMS lists no file"; exit 5; }
rl=$(rrun "head -n 1 $(q "$ROOT/$MAP/LEVEL_SHA256") 2>/dev/null" | tr -d ' \r\n'); ll=$(head -n 1 "$COPY/LEVEL_SHA256" 2>/dev/null | tr -d ' \r\n')
[ "$rl" = "$ll" ] || { echo "FATAL: LEVEL_SHA256 of the copy (${ll:0:12}) is not the build host's (${rl:0:12}): no cook"; exit 5; }
echo "HANDOFF-COPY OK $MAP: $n files equal to SHA256SUMS, STAGED $(head -n 1 "$COPY/STAGED" | tr -d ' \r\n'), $((sz/1024)) MB"
mac_ddc_prepare "$MAPPORT_DDC" "${MAC_DDC_MAX_GB:-60}" || { echo "FATAL: cannot prepare the local cache $MAPPORT_DDC"; exit 6; }
bash "${MAC_COOK_PAK:-$HERE/mac_cook_pak.sh}" "$MAP" "$COPY" "" "$BASE"; rc=$?
exit $rc
