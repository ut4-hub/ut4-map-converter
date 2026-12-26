#!/usr/bin/env bash
. "${UT_PUBLISH_ENV:-$HOME/ut4-publish/hosts.env}" || { echo "no hosts.env (see tools/publish/hosts.env.example)"; exit 1; }
# Publish Windows map paks cooked by the VM poller (handoff/<Map>/win64/DONE on the hand-off host's share)
# for maps whose ready record is not pending/failed (i.e. passed the Linux client check).
S=$HOME/ut4-publish/clones
UI=$S/pub-ui; W=$S/winpaks; mkdir -p "$W"
ok=$(ssh -o BatchMode=yes $UT_QUEUE_SSH 'cd /mnt/nvme/ut4/mapport/work-mapport/ready && for f in *.json; do python3 -c "import json,sys;j=json.load(open(sys.argv[1]));print(j.get(\"map\") or sys.argv[1][:-5]) if j.get(\"status\") not in (\"pending\",\"failed\") else None" "$f"; done' | grep -v '^None$')
done_maps=$(ssh -o BatchMode=yes $UT_HANDOFF_SSH 'cd /mnt/nvme/ut4/ddc-shared/handoff && ls -d */win64/DONE 2>/dev/null | cut -d/ -f1')
STATE=$HOME/ut4-publish/win-published.tsv; touch "$STATE"   # <pak>\t<sha256> last published
# fail closed: without these three lists nothing is uploaded
held=$(ssh -o BatchMode=yes $UT_QUEUE_SSH 'cd /mnt/nvme/ut4/mapport/work-mapport/batch59/claims && { ls -d */hold 2>/dev/null | cut -d/ -f1; echo LIST-OK; }')
# cook older than the latest hand-off (the poller gives DONE the mtime of the STAGED it cooked): wait for the recook
stale=$(ssh -o BatchMode=yes $UT_HANDOFF_SSH 'cd /mnt/nvme/ut4/ddc-shared/handoff && for d in */win64/DONE; do m=${d%%/*}; [ -f $m/STAGED ] && [ $(stat -c %Y $m/STAGED) -gt $(stat -c %Y $d) ] && echo $m; done; echo LIST-OK')
live=$(gh release view maps-win-v2 -R ut4-hub/ut4-install --json assets -q '.assets[].name')
for l in "$held" "$stale"; do echo "$l" | grep -qx LIST-OK || { echo "FAIL win: hold/stale list unavailable, nothing uploaded"; exit 1; }; done
[ -n "$live" ] || { echo "FAIL win: release list unavailable, nothing uploaded"; exit 1; }
# the bot verdict of the tested Linux pak decides here too (publish_gate.py); fail closed
GT=$HOME/workspace/ut4-map-converter/publish_gate.py; GD=$(mktemp -d); trap 'rm -rf "$GD"' EXIT
[ -f "$GT" ] || { echo "FAIL win: publish_gate.py missing, nothing uploaded"; exit 1; }
B=/mnt/nvme/ut4/mapport/work-mapport
ssh -n -o BatchMode=yes $UT_QUEUE_SSH "cat $B/batch59/headless.tsv" > "$GD/h.tsv" && [ -s "$GD/h.tsv" ] || { echo "FAIL win: bot verdicts unavailable, nothing uploaded"; exit 1; }
ssh -n -o BatchMode=yes $UT_QUEUE_SSH "cat $B/batch59/auto/pull/remote_headless.tsv 2>/dev/null || true" > "$GD/r.tsv"
ssh -n -o BatchMode=yes $UT_QUEUE_SSH "cat $B/batch59/publish_exceptions.tsv 2>/dev/null || true" > "$GD/e.tsv"
ssh -n -o BatchMode=yes $UT_QUEUE_SSH "cd $B/ready && python3 -c 'import json,glob
for f in glob.glob(\"*.json\"):
    j=json.load(open(f)); print(j.get(\"map\") or f[:-5], ((j.get(\"paks\") or {}).get(\"linux\") or {}).get(\"sha256\") or \"-\", sep=\"\t\")'" > "$GD/sha.tsv" && [ -s "$GD/sha.tsv" ] || { echo "FAIL win: records unavailable, nothing uploaded"; exit 1; }
n=0
for m in $done_maps; do
  echo "$ok" | grep -qx "$m" || continue
  echo "$held" | grep -qx "$m" && continue
  echo "$stale" | grep -qx "$m" && { echo "win: $m waits for a recook of the newer hand-off"; continue; }
  # pak name: the handoff's PAKSTEM (plain <Map> for author-source maps, <Map>-Recovered for reconstructions)
  stem=$(ssh -o BatchMode=yes $UT_HANDOFF_SSH "cat /mnt/nvme/ut4/ddc-shared/handoff/$m/PAKSTEM 2>/dev/null" | tr -d '[:space:]')
  p="${stem:-$m}-WindowsNoEditor.pak"
  ssh -o BatchMode=yes $UT_HANDOFF_SSH "test -f /mnt/nvme/ut4/ddc-shared/handoff/$m/win64/$p" || {   # PAKSTEM missing or older poller output: take the name that exists
    p="$m-Recovered-WindowsNoEditor.pak"; ssh -o BatchMode=yes $UT_HANDOFF_SSH "test -f /mnt/nvme/ut4/ddc-shared/handoff/$m/win64/$p" || p="$m-WindowsNoEditor.pak"; }
  want=$(ssh -o BatchMode=yes $UT_HANDOFF_SSH "cut -c1-64 /mnt/nvme/ut4/ddc-shared/handoff/$m/win64/$p.sha256")
  # blocked: a pak taken down is never put back while its sha256 is the blocked one (win-blocked.tsv: pak name, sha prefix, reason); a new checksum passes
  if awk -F'\t' -v p="$p" -v w="$want" '$1==p && index(w,$2)==1 {f=1} END{exit f?0:1}' $HOME/ut4-publish/win-blocked.tsv 2>/dev/null; then echo "win: $p is blocked ($want)"; continue; fi
  grep -q "^$p	$want$" "$STATE" && echo "$live" | grep -qxF "$p" && continue   # this exact build is published and still on the release (a pulled map may return unchanged)
  gl=$(python3 "$GT" "$m" "$(awk -F'\t' -v m="$m" '$1==m{print $2}' "$GD/sha.tsv")" --verdicts "$GD/h.tsv,$GD/r.tsv" --exceptions "$GD/e.tsv" 2>&1) || { echo "win: ${gl:-REFUSE $m: no answer of the gate}"; continue; }
  [ -z "${DRY:-}" ] || { echo "DRY would upload $p $want"; n=$((n+1)); continue; }
  scp -q "$UT_HANDOFF_SSH:/mnt/nvme/ut4/ddc-shared/handoff/$m/win64/$p" "$W/" || { echo "FAIL fetch $p"; continue; }
  got=$(shasum -a 256 "$W/$p" | cut -c1-64)
  [ "$want" = "$got" ] || { echo "FAIL sha $p"; rm -f "$W/$p"; continue; }
  # right before the upload (not only when the cook started): the record must still be ready and the cooked level must be the Linux pak's level (the record's level_sha256 against the hand-off's)
  cur=$(ssh -n -o BatchMode=yes $UT_QUEUE_SSH "python3 -c 'import json,sys; j=json.load(open(\"$B/ready/$m.json\")); l=(j.get(\"paks\") or {}).get(\"linux\") or {}; print(j.get(\"status\"), l.get(\"level_sha256\") or \"-\")'" 2>/dev/null)
  hl=$(ssh -n -o BatchMode=yes $UT_HANDOFF_SSH "head -n 1 /mnt/nvme/ut4/ddc-shared/handoff/$m/LEVEL_SHA256 2>/dev/null" | tr -d '[:space:]'); hl=${hl:--}
  [ "${cur%% *}" = ready ] || { echo "REFUSE $p: the record of $m is '${cur%% *}' now, not ready (checked right before the upload)"; rm -f "$W/$p"; continue; }
  [ "${cur#* }" = - ] || [ "$hl" = - ] || [ "${cur#* }" = "$hl" ] || { echo "REFUSE $p: the cooked level ${hl:0:12} is not the level of the Linux pak ${cur#* }"; rm -f "$W/$p"; continue; }
  # the pak itself (pak_sanity.py): readable, has the .umap and BuiltData when Linux has it, not under half the Linux size
  lp=$(ssh -n -o BatchMode=yes $UT_QUEUE_SSH "ls /mnt/nvme/ut4/maps59/linux/$m-*LinuxNoEditor.pak /mnt/nvme/ut4/maps59/linux/$m-LinuxNoEditor.pak 2>/dev/null | head -n 1")
  rm -f "$GD/lin.pak"; [ -z "$lp" ] || scp -q "$UT_QUEUE_SSH:$lp" "$GD/lin.pak" 2>/dev/null
  san=$(python3 $HOME/workspace/ut4-map-converter/pak_sanity.py "$W/$p" --linux "$([ -s "$GD/lin.pak" ] && echo "$GD/lin.pak" || echo -)" 2>&1) || { echo "win: $san"; rm -f "$W/$p"; continue; }
  # the pak's own imports against the pak and the client's base list (pak_verify.sh: missing = refuse, confirmed with UnrealPak -List; an older level than the Linux pak = a line only)
  BLW="$GD/basepak-win.txt"; gh release download client-win64-59-nightly -R ut4-hub/ut4-install -p basepak-win.txt -O "$BLW.new" --clobber >/dev/null 2>&1 && mv "$BLW.new" "$BLW"
  [ -s "$BLW" ] || { echo "win: hold $p: no base list to check the pak against"; rm -f "$W/$p"; continue; }
  ver=$(bash $HOME/workspace/ut4-map-converter/pak_verify.sh "$W/$p" win "$BLW" "$([ -s "$GD/lin.pak" ] && echo "$GD/lin.pak" || echo -)" 2>&1) || { echo "win: $ver"; rm -f "$W/$p"; continue; }
  echo "win: $ver"
  printf '%s\t%s\n' "$p" "$got" >> "$W/.pending.tsv"
  # a verified pak under the intended name replaces the other name variant; never retire anything when the name is only a fallback
  if [ -n "$stem" ] && [ "$p" = "$stem-WindowsNoEditor.pak" ]; then
    for alt in "$m-WindowsNoEditor.pak" "$m-Recovered-WindowsNoEditor.pak"; do [ "$alt" = "$p" ] || echo "$alt" >> "$W/.obsolete"; done
  fi
  n=$((n+1))
done
if [ -z "${DRY:-}" ] && ls "$W"/*.pak >/dev/null 2>&1; then
  if bash "$UI/scripts/publish-map-pak.sh" win "$W"/*.pak > "$W/.out" 2>&1; then
    grep -E 'uploaded|SIGN' "$W/.out"
    if [ -s "$W/.obsolete" ]; then   # drop superseded plain-named Windows paks, then re-sign
      have=$(gh release view maps-win-v2 -R ut4-hub/ut4-install --json assets -q '.assets[].name')
      while read -r ob; do echo "$have" | grep -qx "$ob" && gh release delete-asset maps-win-v2 "$ob" -R ut4-hub/ut4-install --yes && echo "removed superseded $ob"; done < <(sort -u "$W/.obsolete")
      bash "$UI/scripts/publish-map-pak.sh" --sign-only win 2>&1 | grep -E 'SIGN-OK|ERROR'
    fi
    while IFS=$'\t' read -r pk sh; do grep -v "^$pk	" "$STATE" > "$STATE.t"; printf '%s\t%s\n' "$pk" "$sh" >> "$STATE.t"; mv "$STATE.t" "$STATE"; done < "$W/.pending.tsv"
  else echo "FAIL publish-map-pak:"; tail -5 "$W/.out"; fi
  rm -f "$W"/*.pak "$W/.pending.tsv"
fi
[ -n "${DRY:-}" ] || rm -f "$W/.obsolete"; echo "win: $n new pak(s)"
