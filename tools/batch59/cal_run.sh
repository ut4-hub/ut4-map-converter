#!/usr/bin/env bash
# cal_run.sh <Map> <tag> [name=value,...]    bake the scratch copy from its pristine base with ONE changed setting -> $O/paks_<tag>/
cd /mnt/nvme/ut4/mapport && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
export MAPPORT_WORKER_ID=9 MAPPORT_BAKE_LOCK=$MAPPORT_WORK/batch59/bake.lock
S=$1; T=$2; SET=${3:-}; M=CTRL-$S; O=$MAPPORT_WORK/oracle/cal; W=$MAPPORT_WORK; C=$MAPPORT_CONTENT; ST=$O/run_${S}_$T.status; : > $ST
cp $O/$M.base.umap $C/RecoveredMaps/$M.umap
if [ -n "$SET" ]; then
  MAPPORT_CAL_SET="$SET" MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_STATUS=$O/set_${S}_$T.txt MAPPORT_DOCKER_NAME=ut4-cal bash $W/run_editor.sh $O/cal_set.py $O/set_${S}_$T.log >/dev/null
  cat $O/set_${S}_$T.txt >> $ST; grep -q "^done" $O/set_${S}_$T.txt || { echo "RUN FAILED set" >> $ST; exit 1; }
fi
STEPS=bake,cook,pak; [ -s $W/$M-closure.txt ] || STEPS=bake,closure,cook,pak
MAPPORT_REBAKE_OUT=$O/paks_$T MAPPORT_REBAKE_STEPS=$STEPS bash $W/rebake.sh $M Linux > $O/run_${S}_$T.log 2>&1; echo "rebake rc=$?" >> $ST
grep -E "LIGHTING|Lightmass on|COOK L|PAK Linux (OK|F)|REBAKE|built data" $O/run_${S}_$T.log | cut -c1-200 >> $ST
echo RUN-EXIT >> $ST
