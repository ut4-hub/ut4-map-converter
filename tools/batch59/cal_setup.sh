#!/usr/bin/env bash
# cal_setup.sh <Map> </Game/dir of the stock map>    scratch copy CTRL-<Map> + viewpoints
cd /mnt/nvme/ut4/mapport && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
export MAPPORT_WORKER_ID=9
S=$1; SD=$2; M=CTRL-$S; O=$MAPPORT_WORK/oracle/cal; W=$MAPPORT_WORK; C=$MAPPORT_CONTENT; ST=$O/setup_$S.status; : > $ST
F=$C/${SD#/Game/}/${S}_BuiltData.uasset
# the copy must not keep pointing at the stock built data (a bake would overwrite it, and the pak step would drop it as base content)
mv $F $F.calhold; trap "mv -n $F.calhold $F" EXIT
MAPPORT_CAL_SRCPKG=$SD/$S MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_STATUS=$O/copy_$S.txt MAPPORT_DOCKER_NAME=ut4-cal bash $W/run_editor.sh $O/cal_copy.py $O/copy_$S.log >/dev/null
mv -n $F.calhold $F; trap - EXIT
cat $O/copy_$S.txt >> $ST
grep -q "^done" $O/copy_$S.txt || { echo "SETUP FAILED copy" >> $ST; exit 1; }
cp $C/RecoveredMaps/$M.umap $O/$M.base.umap
bash $W/export_uncooked.sh $M /Game/RecoveredMaps/$M > $O/export_$S.log 2>&1; echo "export rc=$?" >> $ST
python3 ut4-map-converter/viewpoints.py $MAPPORT_DATA/mapsrc-src/$M $O/$M.viewpoints.json --engine 5.9 --platform Linux >> $ST 2>&1
echo "viewpoints=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(len(d.get(\"viewpoints\", d)))" $O/$M.viewpoints.json)" >> $ST
echo SETUP-EXIT >> $ST
