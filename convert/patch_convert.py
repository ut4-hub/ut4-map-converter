"""Fold the client-collision legs into convert_map.sh (idempotent)."""
src = open("convert_map.sh").read()
if "collision_localize" in src:
    print("already patched")
    raise SystemExit

# --- [11.6] truth dump + localize, right after the force_collision leg -------
anchor1 = '''echo "=== [12/16] lights"'''
leg1 = '''echo "=== [11.6] client-side collision localize (base-pak skew fix)"
# THE SKEW: the client resolves stock packages from the BASE pak; collision
# edits in the editor tree never reach it.  Stock meshes cooked into the base
# pak with ZERO simple prims are PASS-THROUGH for pawns in the client (the
# FR-Horus stairs bug) even when editor-side raycast/sweep QA passes.
# Fix: clone such meshes into /Game/RecoveredMaps/CollFix with complex-as-
# simple and repoint the map (self-contained: clones ship in the map pak).
# Authenticity: meshes the ORIGINAL 4.15 pak carried WITHOUT collision stay
# pass-through (matches the original game) unless walk-critical.
python3 $W/refs_from_dump.py "$MAPPORT_JSON" $W/$MAP-meshrefs.txt || true
if [ -s "$W/$MAP-meshrefs.txt" ]; then
  (cd $W/dumper && nix-shell -p dotnet-sdk_9 --run \\
    "DOTNET_ROLL_FORWARD=Major ZLIBNG_PATH='$ZLIBNG_PATH' dotnet run -c Release --no-build dumppkg '$PAKDIR' '$W/truth415/$MAP' $(tr '\\n' ' ' < $W/$MAP-meshrefs.txt)") \\
    >/dev/null 2>&1 || echo "WARN: dumppkg truth extraction returned nonzero"
fi
MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_TRUTH_DIR=$W/truth415/$MAP \\
  MAPPORT_COLLFIX_CREATED=$W/$MAP-collfix-created.txt \\
  MAPPORT_STATUS=$W/${MAP}_cloc.txt bash $W/run_editor.sh $W/collision_localize.py $W/${MAP}_cloc.log
grep -q "^done" $W/${MAP}_cloc.txt || { echo "FATAL: collision_localize leg failed"; exit 20; }

echo "=== [12/16] lights"'''
assert anchor1 in src
src = src.replace(anchor1, leg1)

# --- [15.5] player-model collision QA gate, right after qa_gate --------------
anchor2 = '''echo "=== [16/16] export to $OUT"'''
leg2 = '''echo "=== [15.5] collision QA (client-model census + player-sweep probes)"
# Pawns move by SWEEPS against SIMPLE collision; line traces hit COMPLEX.  This
# gate (a) statically fails any base-pak mesh a StaticMeshActor uses that the
# CLIENT will resolve with zero sweep collision, (b) physically sweep-probes
# every stair/ramp tread + a full-map grid in a ticking editor.  Hard gate.
MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_TRUTH_DIR=$W/truth415/$MAP \\
  MAPPORT_MAINLOOP=1 MAPPORT_STATUS=$W/${MAP}_cqa.txt \\
  bash $W/run_editor_mainloop.sh $W/collision_qa.py $W/${MAP}_cqa.log $W/${MAP}_cqa.txt
grep -q "QA-COLLISION: PASS" $W/${MAP}_cqa.txt || { echo "FATAL: COLLISION QA FAILED for $MAP"; cat $W/${MAP}_cqa.txt | grep -E "CLIENT-PASSTHROUGH|TREAD-FAIL|GRID-FAIL" | head -20; exit 21; }

echo "=== [16/16] export to $OUT"'''
assert anchor2 in src
src = src.replace(anchor2, leg2)

# --- export CollFix clones for provenance ------------------------------------
anchor3 = '''cp $W/$MAP-deps.json "$OUT/deps.json" 2>/dev/null || true'''
leg3 = '''if [ -d "$PROJ_CONTENT/RecoveredMaps/CollFix" ]; then
  mkdir -p "$OUT/CollFix"
  cp "$PROJ_CONTENT/RecoveredMaps/CollFix/"*.uasset "$OUT/CollFix/" 2>/dev/null || true
fi
cp $W/$MAP-deps.json "$OUT/deps.json" 2>/dev/null || true'''
assert anchor3 in src
src = src.replace(anchor3, leg3)

open("convert_map.sh", "w").write(src)
print("patched convert_map.sh")
