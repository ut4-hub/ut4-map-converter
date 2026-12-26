#!/usr/bin/env bash
# test_zn_precheck.sh: the early WRONG-HOST check (convert_map.sh step [3.01] + zn_precheck.py), without an editor.
#   A. the step of convert_map.sh (cut out by its markers) with a fake run_editor.sh: RO=1 + a bad mesh -> exit 29 and the FATAL WRONG-HOST line; RO=1 + OK -> 0;
#      RO unset -> the editor leg is not started at all; RO=1 without a done marker -> exit 28
#   B. zn_precheck.py with a fake unreal / ue_compat: a converter-built zero-normal mesh outside RecoveredMaps, without _N clone, in a read-only tree is WRONG-HOST;
#      with a _N clone, under RecoveredMaps, or in a writable tree it is not
set -u
HERE="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
ok() { echo "PASS $1"; }; bad() { echo "FAIL $1"; fail=1; }
# --- A
awk '/^# a host whose content tree is read-only \(a lent machine/{p=1} p{print} /^fi$/{if(p){exit}}' "$HERE/convert_map.sh" > "$T/step.sh"
[ -s "$T/step.sh" ] && ok "the step is in convert_map.sh" || bad "step not found in convert_map.sh"
mkdir -p "$T/sc" "$T/w"; : > "$T/sc/zn_precheck.py"
cat > "$T/sc/run_editor.sh" <<'R'
#!/usr/bin/env bash
echo ran > "$W/editor_started"; cat "$FAKE_STATUS" > "$MAPPORT_STATUS" 2>/dev/null; exit 0
R
run() { ( set -u; export SC="$T/sc" W="$T/w" MAP=M FAKE_STATUS="$T/fake.txt"; step_dead() { echo "FATAL: DEAD-STEP $1"; exit 28; }; rm -f "$T/w/editor_started"; . "$T/step.sh"; exit 0 ) 2>&1; }
printf 'ZN-PRE /Game/X/Y: 100%% zero normals, no _N clone, read-only content here (x)\nZN-PRECHECK WRONG-HOST n=1\ndone\n' > "$T/fake.txt"
out=$(MAPPORT_CONTENT_RO=1 run); rc=$?; [ $rc = 29 ] && echo "$out" | grep -q "FATAL: WRONG-HOST" && ok "RO=1 + bad mesh: exit 29 with the WRONG-HOST line" || bad "RO=1 bad mesh rc=$rc: $out"
printf 'ZN-PRECHECK OK\ndone\n' > "$T/fake.txt"; MAPPORT_CONTENT_RO=1 run > /dev/null; rc=$?; [ $rc = 0 ] && ok "RO=1 + OK: the build goes on" || bad "RO=1 OK rc=$rc"
printf 'ZN-PRECHECK WRONG-HOST n=1\ndone\n' > "$T/fake.txt"; rm -f "$T/w/editor_started"; ( unset MAPPORT_CONTENT_RO; run ) > /dev/null; rc=$?
[ $rc = 0 ] && [ ! -f "$T/w/editor_started" ] && ok "RO not set: the leg is not started at all" || bad "RO unset: rc=$rc started=$([ -f $T/w/editor_started ] && echo yes)"
: > "$T/fake.txt"; MAPPORT_CONTENT_RO=1 run > /dev/null; rc=$?; [ $rc = 28 ] && ok "no done marker: the build stops (28)" || bad "no done marker rc=$rc"
# --- B
mkdir -p "$T/fk"
cat > "$T/fk/unreal.py" <<'U'
def log(*a): pass
class SystemLibrary:
    @staticmethod
    def quit_editor(): pass
U
cat > "$T/fk/ue_compat.py" <<'U'
import json, os
D = json.load(open(os.environ["FAKE_CASE"]))
def load_map(p): pass
def visible_zero_normal_meshes(actors=None, log=None): return [tuple(x) for x in D["meshes"]]
def converter_built(p, a=None): return p not in D.get("stock", [])
def asset_exists(p): return p in D.get("exists", [])
def asset_unwritable(p): return "" if D.get("writable") else "read-only content here (fake)"
U
zcase() { echo "$2" > "$T/case.json"; rm -f "$T/st.txt"; FAKE_CASE="$T/case.json" MAPPORT_OUTPKG=/Game/RecoveredMaps/M MAPPORT_STATUS="$T/st.txt" PYTHONPATH="$T/fk" python3 -I -c "
import sys; sys.path.insert(0, '$T/fk'); exec(open('$HERE/zn_precheck.py').read())" > /dev/null 2>&1; grep -q "$3" "$T/st.txt" && grep -q "^done" "$T/st.txt" && ok "$1" || bad "$1: $(cat $T/st.txt 2>/dev/null | tr '\n' '|')"; }
zcase "shared mesh, no _N, read-only tree: WRONG-HOST" '{"meshes":[["/Game/Assault/Statue",1.0]]}' "ZN-PRECHECK WRONG-HOST n=1"
zcase "with a _N clone: OK" '{"meshes":[["/Game/Assault/Statue",1.0]],"exists":["/Game/Assault/Statue_N"]}' "ZN-PRECHECK OK"
zcase "under RecoveredMaps: OK" '{"meshes":[["/Game/RecoveredMaps/M/SM_X",1.0]]}' "ZN-PRECHECK OK"
zcase "writable tree: OK" '{"meshes":[["/Game/Assault/Statue",1.0]],"writable":true}' "ZN-PRECHECK OK"
zcase "stock mesh: OK" '{"meshes":[["/Game/Stock/Mesh",1.0]],"stock":["/Game/Stock/Mesh"]}' "ZN-PRECHECK OK"
exit $fail
