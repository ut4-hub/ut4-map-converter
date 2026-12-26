#!/usr/bin/env bash
# objfix_list.sh [<nav-last list> [<its navpass.tsv>]]  > <list for job_navlast_pass.sh with NAVPASS_OBJFIX=1>
# Every Flag Run map BUILT on this host that has a Linux pak and a dump with Blitz objectives gets the objective leg once:
#   `<Map> obj`           objective repair only (finish skipped when the leg changes nothing) - maps whose nav is fine or
#                         already repaired (a REPAIRED / SKIP-OK / OBJFAIL row in the given navpass.tsv, or not in the nav list)
#   `<Map> <census md5>`  the combined form (leg, then nav,closure,cook,pak in one finish) - maps of the nav-last list that
#                         its pass has not finished yet
# Maps with a "ready" record first.  Read-only (reads the tree, the records, the lists).  NAVPASS_REMOTE=1 on host-b
# (records and claims are read from the batch host NAVPASS_BH / NAVPASS_BD).  Maps with a failed or no record are left out.  OBJFIX_SKIP="MapA MapB" leaves maps out.
set -uo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH NAME_CHECK
NL=${1:-}; TSV=${2:-}; [ -n "$NL" ] && NL=$(readlink -f "$NL"); [ -n "$TSV" ] && TSV=$(readlink -f "$TSV")
D=${MAPPORT_DATA_DIR:-$([ "${NAVPASS_REMOTE:-0}" = 1 ] && echo /mnt/nvme/ut4/mapport-w || echo /mnt/nvme/ut4/mapport)}
cd "$D" && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
W=$MAPPORT_WORK; U=$MAPPORT_CONTENT/RecoveredMaps; BH=${NAVPASS_BH:-$SSH_BATCH}; BD=${NAVPASS_BD:-/mnt/nvme/ut4/mapport}
Q='cd '"$BD"'/work-mapport; for f in ready/FR-*.json; do m=$(basename $f .json); s=$(grep -o "\"status\": *\"[a-z]*\"" $f | head -1 | cut -d\" -f4); echo "$m ${s:-none} $(grep -c "'"$NAME_CHECK"'" batch59/claims/$m/owner 2>/dev/null)"; done'
if [ "${NAVPASS_REMOTE:-0}" = 1 ]; then INFO=$(ssh -n -o BatchMode=yes "$BH" "$Q"); HERE2=1; else INFO=$(bash -c "$Q"); HERE2=0; fi
emit() {  # $1 = ready | other
  for u in "$U"/FR-*.umap; do M=$(basename "$u" .umap)
    case " ${OBJFIX_SKIP:-} " in *" $M "*) continue;; esac
    set -- "$1" $(echo "$INFO" | awk -v m="$M" '$1==m {print $2, $3}'); st=${2:-none}; n2=${3:-0}
    [ "$n2" = "$HERE2" ] || { [ "$n2" -gt 0 ] && [ "$HERE2" = 1 ]; } || continue          # built on the other host
    case "$st" in failed|none) continue;; esac                                             # no accepted build to repair
    { [ "$1" = ready ] && [ "$st" = ready ]; } || { [ "$1" = other ] && [ "$st" != ready ]; } || continue
    ls "$MAPPORT_RECOVERED/$M/paks/"*LinuxNoEditor.pak > /dev/null 2>&1 || continue
    grep -q -m1 "BlitzFlagSpawner\|BlitzDeliveryPoint" "$W/$M-actors.json" 2>/dev/null || continue
    c=obj
    if [ -n "$NL" ] && grep -q "^$M\( \|\$\)" "$NL"; then
      if [ -z "$TSV" ] || ! awk -F'\t' -v m="$M" '$2==m && ($3=="REPAIRED" || $3=="SKIP-OK" || $3=="OBJFAIL") {f=1} END {exit !f}' "$TSV" 2>/dev/null; then
        c=$(awk -v m="$M" '$1==m {print $2}' "$NL" | head -1)
      fi
    fi
    echo "$M${c:+ $c}"
  done
}
echo "# objective repair list, $(hostname) $(date -u +%FT%TZ): ready records first"; emit ready; echo "# pending / held records"; emit other
