#!/usr/bin/env bash
# gates_driver.sh <Map>...   The gates of the CURRENT pak of a map, with a fresh collision check of its own level (ON the batch host; called by gate_rerun.py as $GR_DRIVER).
# The editor tree GD_S/content (and the converter copy GD_S/co3 that holds gates/gates_final.sh, start_safe_check.py) are the driver's working trees: they are NOT in git and must stay at GD_S
# (default below); the hand-off Content of the map is laid over the tree ONLY when handoff/<Map>/LEVEL_SHA256 equals the pak's level (else the line "NO hand-off with the pak's level" and
# gate_rerun.py has refused to start us).  Result: GD_S/gc/W3-<Map>/<Map>-blitz_gates.json, the run log GD_S/gc/_run4.out.  Author dumps that are not in work-mapport are looked for in GD_DUMPS.
# GD_PRISTINE = the list of the unchanged stock files (path, sha256; default work-mapport/batch59/pristine_stock.tsv: the file must be put there, it lies in a scratch folder today).
# One container at a time (the caller serialises); the editor runs are the memory-gated ones of run_editor_mainloop.sh.
set -u
S=${GD_S:-/mnt/nvme/ut4/mapport/bpprops-scratch2}; GD_DUMPS=${GD_DUMPS:-$S/dumps}; CO=$S/co3; CT=$S/content; L=/mnt/nvme/ut4/mapport/work-mapport; R=/mnt/nvme/ut4/mapport/recovered
. /mnt/nvme/ut4/mapport/mapport_host.env
mkdir -p $S/gc; O=$S/gc/_run4.out
export MAPPORT_PRISTINE_SUMS=${GD_PRISTINE:-$L/batch59/pristine_stock.tsv}; export MAPPORT_CONTENT=$CT MAPPORT_WORK=$L MAPPORT_RECOVERED=$R UT4_DDC_COLLISION=private MAPPORT_GATES_DIR=$CO/gates MAPPORT_GATES_FORCE=1
for M in "$@"; do
  SW=$S/gc/W3-$M; rm -rf $SW; mkdir -p $SW
  for f in $L/$M-* $L/${M}_* $L/${M}.*; do [ -e "$f" ] || continue; b=$(basename $f); case "$b" in *-accounting.json|*-census.json|*blitz_gates*|*blitzgates*|*blitz_gate10*|*completeness*|${M}_cqa.txt) cp -pr $f $SW/;; *) ln -s $f $SW/$b;; esac; done
  for f in run_editor_mainloop.sh mapport_env.sh mem_gate.py notrun.py class_registry.json basepak-mac.list; do [ -e $L/$f ] && ln -s $L/$f $SW/$f; done
  rm -f $SW/${M}_blitzgates.txt $SW/${M}_blitzgates.log $SW/$M-blitz_gates_static.json $SW/$M-blitz_gates.json
  for f in $R/$M/*.umap $R/$M/*.uasset; do b=$(basename $f); rm -f "$CT/RecoveredMaps/$b"; cp -p "$f" "$CT/RecoveredMaps/$b"; done
  # the level of the build with its own packages: the hand-off Content (checked against the pak's level checksum) laid over the private tree, so the meshes are the build's
  H=/mnt/ut4-ddc/handoff/$M; PS=$(cut -c1-64 $R/$M/paks/*Linux*.level_sha256 2>/dev/null | head -1)
  if [ -d $H/Content ] && [ "$(tr -d ' \r\n' < $H/LEVEL_SHA256 2>/dev/null)" = "$PS" ]; then
    ( cd $H/Content && find . -type f ) | while read -r f; do mkdir -p "$CT/$(dirname "$f")"; rm -f "$CT/$f"; cp -p "$H/Content/$f" "$CT/$f"; done
    echo "$M overlay of the hand-off Content done (level ${PS:0:12})" >> $O
  else echo "$M NO hand-off with the pak's level: collision check uses the editor tree only" >> $O; fi
  [ -f $L/$M-actors.json ] || { N=/mnt/nvme/ut4/mapport/scratch-skyfloor/nsrc/$M/$M-actors.json; [ -f $N ] || N=$GD_DUMPS/$M-actors.json; [ -f $N ] && cp -p $N $SW/$M-actors.json; }
  # start_safe_check by hand (offline, from the author's dump)
  if [ -f $L/$M-actors.json ]; then ( cd $CO && python3 -I start_safe_check.py $L/$M-actors.json $L/${M}_rebuildvols.txt > $S/gc/$M.startsafe 2>&1 ); echo "$M startsafe rc=$? $(tail -1 $S/gc/$M.startsafe | cut -c1-200)" >> $O; fi
  # fresh collision check of this level (only where the author's points exist: truth dir + dump)
  if [ -f $L/$M-actors.json ] || [ -f $SW/$M-actors.json ]; then
    D=$S/gc/cqa4-$M; rm -rf $D; mkdir -p $D
    ( export MAPPORT_CONTENT=$CT MAPPORT_WORK=$L MAPPORT_SCRIPTS=$L MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_BASEPAK_LIST=$L/basepak-mac.list MAPPORT_MAINLOOP=1 MAPPORT_STATUS=$D/cqa.txt MAPPORT_DOCKER_NAME=ut4-bpprops-cqa MAPPORT_JSON=$([ -f $L/$M-actors.json ] && echo $L/$M-actors.json || echo $SW/$M-actors.json); [ -d $L/truth415/$M ] && export MAPPORT_TRUTH_DIR=$L/truth415/$M; nice -n 10 bash $L/run_editor_mainloop.sh $L/collision_qa.py $D/cqa.log $D/cqa.txt > $D/run.out 2>&1 )
    echo "$M cqa rc=$? $(grep -a QA-COLLISION: $D/cqa.txt | tail -1 | cut -c1-260)" >> $O
    [ -s $D/cqa.txt ] && grep -aq "QA-COLLISION:" $D/cqa.txt && { rm -f $SW/${M}_cqa.txt; cp -p $D/cqa.txt $SW/${M}_cqa.txt; }
  fi
  MAPPORT_DOCKER_NAME=ut4-bpprops-gates MAPPORT_WORKDIR=$SW MAPPORT_JSON=$SW/$M-actors.json nice -n 10 bash $CO/gates/gates_final.sh $M > $S/gc/$M.out4 2>&1; rc=$?
  echo "$M gates rc=$rc $(grep -a '^GATES-FINAL' $S/gc/$M.out4 | tail -1)" >> $O
done
echo "DONE $*" >> $O
