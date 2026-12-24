#!/usr/bin/env bash
# batch59_check.sh <build host user@ip> <build host mapport dir> <client dir> <previews dir>   (runs on the client-check host)
# Client-check loop of the 5.9 batch: for every map the build workers queued,
# fetch the Linux pak + viewpoints, run ut4view by full package path against
# the 5.9 client (with the catalog preview in the report), and rewrite the
# map's ready record on the build host:
#   ready    map loaded, 0 missing packages, 0 unbuilt light interactions, verdict PASS
#   pending  loaded but verdict WARN (needs a look)  -- reason says why
#   failed   did not load / crashed / missing packages / unbuilt lighting
# Stop: touch ./CHECK_STOP in the working directory.
set -uo pipefail
BH="$1"; BD="$2"; C="$3"; PREV="${4:-}"; HERE="$(cd "$(dirname "$0")" && pwd)"; OUT="$PWD"
Q="$BD/work-mapport/batch59/checkq"; RES="$OUT/results.tsv"; [ -f "$RES" ] || printf 'map\tverdict\tloaded\tmissing\tunbuilt\tstatus\tchecked_utc\n' > "$RES"
while [ ! -f "$OUT/CHECK_STOP" ]; do
  M=$(ssh -n "$BH" "ls -tr $Q 2>/dev/null | head -1")
  if [ -z "$M" ]; then sleep 60; continue; fi
  mkdir -p "$OUT/$M"; cd "$OUT/$M"
  rsync -a "$BH:$BD/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak" . && scp -q "$BH:$BD/recovered/$M/viewpoints.json" . || { ssh -n "$BH" "rm -f $Q/$M"; cd "$OUT"; continue; }
  P=""; for e in jpg png; do [ -n "$PREV" ] && [ -f "$PREV/$M.$e" ] && P="$PREV/$M.$e"; done
  UT4VIEW_EXTRA_CMDS="705:DumpUnbuiltLightInteractions" UT4VIEW_MAPURL="/Game/RecoveredMaps/$M" bash "$HERE/ut4view.sh" -P "$PWD/$M-Recovered-LinuxNoEditor.pak" ${P:+-p "$P"} -o "$PWD/view" -r v1 "$C" "$M" "$PWD/viewpoints.json" > view.log 2>&1
  L="view/v1/$M/stdout.log"; V=$(grep -oE ": (PASS|WARN|FAIL) " view.log | tail -1 | tr -d ': ')
  loaded=$(grep -c "map loaded=True" view.log); miss=$(grep -a -c "a dependent package" "$L" 2>/dev/null); unb=$(grep -a "Primitives with unbuilt" "$L" 2>/dev/null | grep -o "[0-9]*$" | tail -1)
  miss=${miss:-0}; unb=${unb:-NA}
  note="ut4view ${V:-none}, missing=$miss, unbuilt=$unb; report $(hostname):$PWD/view/v1/$M/report.html"
  if [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = PASS ]; then st=ready; flag="--checked linux"
  elif [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = WARN ]; then st=pending; flag="--checked linux --hold '$note'"
  else st=failed; flag="--fail 'client check: $note'"; fi
  ssh -n "$BH" "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 ut4-map-converter/ready_record.py $M --mapsrc \$PWD/mapsrc-out/$M --host $BH $flag >/dev/null && rm -f $Q/$M"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$M" "${V:--}" "$loaded" "$miss" "$unb" "$st" "$(date -u +%FT%TZ)" >> "$RES"
  rm -f "$M-Recovered-LinuxNoEditor.pak"; rm -rf view/v1/$M/paks view/v1/$M/saved view/v1/$M/esaved view/v1/$M/home 2>/dev/null
  cd "$OUT"
done
