#!/usr/bin/env bash
# calview.sh <label> <Map> <mode> <mapurl> <viewpoints.json> [local pak]   ut4view twice: auto exposure (<label>-a) and eye adaptation off (<label>-f)
cd /mnt/nvme/ut4/mapport/verify59/cal; L=$1; M=$2; MODE=$3; URL=$4; VP=$5; PAK=${6:-}
C=/mnt/nvme/ut4/ue59/UnrealTournament/Saved/StagedBuilds/Linux
for x in a f; do
  EX="705:DumpUnbuiltLightInteractions"; [ $x = f ] && EX="$EX,${CAL_FIXCMD:-60:ShowFlag.EyeAdaptation 0}"
  UT4VIEW_EXTRA_CMDS="$EX" UT4VIEW_MAPURL=$URL bash ../harness/ut4view.sh ${PAK:+-P $PAK} -m $MODE -o $PWD/view -r $L-$x $C $M $VP > view_$L-$x.log 2>&1
  D=view/$L-$x/$M
  python3 - $D/index.json "$L-$x $(grep -oE "(PASS|FAIL|WARN) \(.*" view_$L-$x.log | tail -1 | cut -c1-40) missing=$(grep -a -c "a dependent package" $D/stdout.log) unbuilt=$(grep -a "Primitives with unbuilt" $D/stdout.log | grep -o "[0-9]*$" | tail -1)" <<PY
import json, sys
try:
    v = [x.get("metrics") or {} for x in json.load(open(sys.argv[1]))["viewpoints"]]
    ml = [x.get("mean_luma", -1) for x in v]; df = [x.get("dark_frac", -1) for x in v]
    print(sys.argv[2]); print("  luma", " ".join("%3d" % round(a) for a in ml), "| mean %.1f" % (sum(ml) / len(ml))); print("  dark", " ".join("%.2f" % a for a in df), "| mean %.3f" % (sum(df) / len(df)))
except Exception as ex: print(sys.argv[2], "NO METRICS", ex)
PY
  rm -rf $D/paks $D/saved $D/esaved $D/home
done
