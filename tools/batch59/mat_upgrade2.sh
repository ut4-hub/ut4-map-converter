# mat_upgrade2.sh <Map> [mapsrc root, default mapsrc-out]: rebuild the map-own material stand-ins of an already built map:
# non-opaque full Materials by type (as mat_upgrade.sh) AND MaterialInstanceConstants on their real parent
# (import_recovered.py with MAPPORT_MAT_UPGRADE=1 MAPPORT_MAT_REALPARENT=1; only OUR stand-ins / tagged instances are
# replaced, a genuine stock asset logs "mat exists (kept)").  Editor job: run it through the rerun slot, then
# finish_map2.sh <Map> prep,bake,closure,cook,pak.  Output: work-mapport/takeover/mat/<Map>/recovered.txt
# MAT_IF_COLOUR=1 (repair mode): only when the map has an opaque material with a wrong colour source (matcolor.py), else "MAT-COLOUR none" and out.
# Base dir = $MAPPORT_DATA, else host-a's.  A caller's MAPPORT_WORKER_ID / MAPPORT_MEM win.
cd "${MAPPORT_DATA:-/mnt/nvme/ut4/mapport}" && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && export MAPPORT_WORKER_ID=${MAT_ID:-${MAPPORT_WORKER_ID:-3}}
[ -z "${MAT_MEM:-}" ] || export MAPPORT_MEM=$MAT_MEM
M=$1; R=${2:-mapsrc-out}; T=$MAPPORT_WORK/takeover/mat/$M; rm -rf $T; mkdir -p $T
B=$R/$M/bundle; [ -d $B ] || B=$(ls $R/$M/*.mapsrc-bundle.tar.gz | head -1)
python3 ut4-map-converter/mapsrc.py restore $R/$M/mapsrc $B $T | tail -1
python3 - $T/recovered-assets/$M/manifest.json <<"PY"
import json, sys, os
sys.path.insert(0, os.path.join(os.environ.get("MAPPORT_WORK", ""), ""))
try:
    import matcolor as COLOR
except Exception:
    COLOR = None
p = sys.argv[1]; man = json.load(open(p)); d = os.path.dirname(p); keep = []; ni = 0; nc = 0
for e in man:
    if e.get("kind") != "material": continue
    try: j = json.load(open(os.path.join(d, e.get("file", ""))))
    except Exception: continue
    P = (j.get("properties") or {}).get("Properties") or {}
    if j.get("type") == "Material" and (str(P.get("BlendMode", "")).split("::")[-1] not in ("", "BLEND_Opaque") or "Unlit" in str(P.get("ShadingModel", ""))): keep.append(e)
    elif j.get("type") == "Material" and COLOR and COLOR.decide(j, {}).get("action") not in (None, "KEEP"): keep.append(e); nc += 1   # opaque: wrong colour source (matcolor.py)
    elif j.get("type") == "MaterialInstanceConstant" and (P.get("Parent") or {}).get("ObjectPath"): keep.append(e); ni += 1
json.dump(keep, open(p, "w"), indent=1); print("materials to rebuild: %d of %d manifest entries (%d instances)" % (len(keep), len(man), ni))
print("MAT-COLOUR %s" % (nc or "none")); open(os.path.join(d, "ncolour"), "w").write("%d\n" % nc)
PY
if [ "${MAT_IF_COLOUR:-0}" = 1 ] && [ "$(cat $T/recovered-assets/$M/ncolour 2>/dev/null)" = 0 ]; then exit 0; fi
MAPPORT_MAT_UPGRADE=1 MAPPORT_MAT_REALPARENT=${MAPPORT_MAT_REALPARENT:-1} MAPPORT_RECOVER_DIR=$T/recovered-assets/$M MAPPORT_RECOVER_CREATED=$T/created.txt MAPPORT_STATUS=$T/recovered.txt bash work-mapport/run_editor.sh ${MAPPORT_SCRIPTS:-$MAPPORT_WORK}/import_recovered.py $T/recovered.log
echo "TYPED $(grep -c "^mat TYPED" $T/recovered.txt) INSTANCE $(grep -c "^mat INSTANCE /" $T/recovered.txt) INSTANCE-ON-STANDIN $(grep -c "^mat INSTANCE-ON-STANDIN" $T/recovered.txt) INSTANCE-FALLBACK $(grep -c "^mat INSTANCE-FALLBACK" $T/recovered.txt) kept $(grep -c "^mat exists (kept)" $T/recovered.txt)"
grep "^mat [A-Z]\|^  \|built \|FAILED\|failed\|real-parent" $T/recovered.txt | cut -c1-260 | head -80; tail -1 $T/recovered.txt
