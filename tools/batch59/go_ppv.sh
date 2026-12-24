cd /mnt/nvme/ut4/mapport && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh; O=$MAPPORT_WORK/oracle/cal; M=$1
cp $MAPPORT_CONTENT/RecoveredMaps/$M.umap $O/$M.before_ppv.umap
MAPPORT_WORKER_ID=9 MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_STATUS=$O/ppvclear_$M.txt MAPPORT_DOCKER_NAME=ut4-diag bash $MAPPORT_WORK/run_editor.sh $O/cal_ppvclear.py $O/ppvclear_$M.log >/dev/null
grep -q "^done n=1" $O/ppvclear_$M.txt && FINISH_ID=9 bash $O/finish_map2.sh $M cook,pak
