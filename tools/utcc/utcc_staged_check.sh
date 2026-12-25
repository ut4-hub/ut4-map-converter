#!/usr/bin/env bash
# utcc_staged_check.sh [--remove]
# Run on a machine that can ssh to both hosts.  Compares every mapsrc staged on the batch host ($UTCC_DST, mapsrc-out/)
# that came from the extraction host ($UTCC_SRC) with the export there now (map.json + assets.json + bundle.json).
# A staged copy that differs is STALE (the map was re-exported or re-dumped after it was staged; or RENAMED to
# <Map>__utcc<id>).  --remove deletes a stale copy ONLY when the map has no claim dir (work-mapport/batch59/claims/<Map>):
# it is moved aside first and put back if a claim appeared meanwhile; the stager loop then pulls the current export.
# A claimed map is never touched: it is only listed.
set -uo pipefail
SRC="${UTCC_SRC:-pick@192.168.69.1}"; SRCDIR="${UTCC_SRCDIR:-/mnt/nvme/ut4/mapport/mapsrc-out}"
DST="${UTCC_DST:-pick@192.168.69.3}"; DSTBASE="${UTCC_DSTBASE:-/mnt/nvme/ut4/mapport}"; RM=0; [ "${1:-}" = --remove ] && RM=1
sig='cat "$m/mapsrc/map.json" "$m/mapsrc/assets.json" "$m/mapsrc/bundle.json" 2>/dev/null | md5sum | cut -c1-32'
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ssh -n "$DST" "cd $DSTBASE/mapsrc-out && for d in */; do m=\${d%/}; [ -f \"\$m/mapsrc/map.json\" ] || continue; printf '%s\t%s\t%s\n' \"\$m\" \"\$($sig)\" \"\$([ -d ../work-mapport/batch59/claims/\"\$m\" ] && echo claimed || echo unclaimed)\"; done" > "$T/dst"
cut -f1 "$T/dst" | ssh "$SRC" "cd $SRCDIR && while IFS= read -r m; do if [ -f \"\$m/mapsrc/map.json\" ]; then printf '%s\t%s\n' \"\$m\" \"\$($sig)\"; elif ls -d \"\$m\"__utcc* >/dev/null 2>&1; then printf '%s\tRENAMED\n' \"\$m\"; fi; done" > "$T/src"
n=0
while IFS=$'\t' read -r m s; do
  d=$(awk -F'\t' -v m="$m" '$1==m{print $2"\t"$3}' "$T/dst"); ds=${d%%$'\t'*}; cl=${d#*$'\t'}
  [ "$s" = "$ds" ] && continue
  n=$((n+1)); what=STALE; [ "$s" = RENAMED ] && what="STALE (renamed to ${m}__utcc<id> on the source)"
  if [ $RM = 1 ] && [ "$cl" = unclaimed ]; then
    q=$(printf '%q' "$m")
    ssh -n "$DST" "cd $DSTBASE && c=work-mapport/batch59/claims/$q; [ -e \"\$c\" ] && { echo '$m: claimed, left alone'; exit; }; mv mapsrc-out/$q mapsrc-out/.stale.$q || exit; if [ -e \"\$c\" ]; then mv mapsrc-out/.stale.$q mapsrc-out/$q; echo '$m: claimed meanwhile, put back'; else rm -rf mapsrc-out/.stale.$q; echo '$m: $what, unclaimed: staged copy removed'; fi"
  else echo "$m: $what, $cl$([ "$cl" = claimed ] && echo ' (not touched: its build uses the older export)')"; fi
done < "$T/src"
echo "staged=$(wc -l < "$T/dst" | tr -d ' ') from-the-extraction-host=$(wc -l < "$T/src" | tr -d ' ') stale=$n"
