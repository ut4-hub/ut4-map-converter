# vis_test.sh <Map> <tag> <name=value>: bake a batch map with one WorldSettings Lightmass value changed into a scratch pak, then restore the map
cd /mnt/nvme/ut4/mapport && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
export MAPPORT_WORKER_ID=9 MAPPORT_BAKE_LOCK=$MAPPORT_WORK/batch59/bake.lock
M=$1; T=$2; SET=$3; O=$MAPPORT_WORK/oracle/cal; W=$MAPPORT_WORK; C=$MAPPORT_CONTENT; K=$O/keep_$M; ST=$O/vis_${M}_$T.status; : > $ST
rm -rf $K; mkdir -p $K; cp $C/RecoveredMaps/$M.umap $C/RecoveredMaps/${M}_BuiltData.uasset $W/${M}_rebake.status $K/; cp -a $MAPPORT_RECOVERED/$M/cooked $K/cooked
MAPPORT_CAL_SET="$SET" MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_STATUS=$O/set_${M}_$T.txt MAPPORT_DOCKER_NAME=ut4-cal bash $W/run_editor.sh $O/cal_set.py $O/set_${M}_$T.log >/dev/null; cat $O/set_${M}_$T.txt >> $ST
MAPPORT_REBAKE_OUT=$O/paks_$T MAPPORT_REBAKE_STEPS=bake,cook,pak bash $W/rebake.sh $M Linux > $O/vis_${M}_$T.log 2>&1; echo "rc=$?" >> $ST
grep -E "LIGHTING|Importance|COOK L|PAK Linux (OK|F)|REBAKE" $O/vis_${M}_$T.log | cut -c1-170 >> $ST
cp $K/$M.umap $K/${M}_BuiltData.uasset $C/RecoveredMaps/; cp $K/${M}_rebake.status $W/; rm -rf $MAPPORT_RECOVERED/$M/cooked; cp -a $K/cooked $MAPPORT_RECOVERED/$M/cooked; chmod -R u+w $MAPPORT_RECOVERED/$M/cooked $C/RecoveredMaps/$M.umap $C/RecoveredMaps/${M}_BuiltData.uasset; cp $K/$M.umap $K/${M}_BuiltData.uasset $MAPPORT_RECOVERED/$M/ 2>/dev/null
echo "restored" >> $ST; echo VIS-EXIT >> $ST
