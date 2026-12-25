# bvstate.sh <workdir> <contentdir>: per built map, was the merged blocking-volume mesh removed and were volume bodies rebuilt after it?
W=$1; C=$2
for f in $W/*_faithful.txt; do M=$(basename $f _faithful.txt); [ -s $C/RecoveredMaps/$M.umap ] || continue
  l=$f; [ $W/${M}_faithful_lights.txt -nt $f ] && l=$W/${M}_faithful_lights.txt
  rm=$(grep -a "^removed=" $l | tail -1 | grep -c "merged-bv-mesh"); bv=$(grep -a "blocking volumes cooked" $l | tail -1 | sed 's/.*cooked(with hulls)=//')
  v=$W/${M}_rebuildvols.txt; vs=none; newer=-
  if [ -s $v ]; then vs=$(grep -a "VOLUME-BODIES" $v | tail -1 | cut -c1-90); [ $v -nt $l ] && newer=after-restore || newer=BEFORE-restore; fi
  st=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("status"))' $W/ready/$M.json 2>/dev/null)
  echo "$M|bvmesh_removed=$rm|bv=$bv|$newer|$vs|record=${st:-none}"
done
