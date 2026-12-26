#!/usr/bin/env bash
# test_runtime.sh: runtime.sh builds the flat run folder: folder files side by side, tools/ gates/ data in place, same names refused, a non-empty target refused.
# Runs in the flat run folder, which holds runtime.sh at its top level (RUNTIME_SH=<path> names another copy).
set -u
H="$(cd "$(dirname "$0")" && pwd)"; fail=0
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
RTS="${RUNTIME_SH:-}"; for c in "$H/../../runtime.sh" "$H/runtime.sh"; do [ -z "$RTS" ] && [ -f "$c" ] && RTS="$c"; done
[ -f "${RTS:-/nonexistent}" ] || { echo "ok   (no runtime.sh here: the run folder itself; nothing to test)"; exit 0; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/r/convert" "$T/r/tests" "$T/r/tools/batch59" "$T/r/gates" "$T/r/dumper"
cp "$RTS" "$T/r/runtime.sh"; FL=$(sed -n 's/^FOLDERS="\(.*\)"$/\1/p' "$T/r/runtime.sh"); F1=${FL%% *}
mkdir -p "$T/r/$F1"
echo 'import b' > "$T/r/$F1/a.py"; echo 'b=1' > "$T/r/$F1/b.py"; echo '#!/bin/bash' > "$T/r/$F1/run.sh"; chmod +x "$T/r/$F1/run.sh"
echo 'x' > "$T/r/tools/batch59/t.sh"; echo 'g' > "$T/r/gates/g.py"; echo 'p' > "$T/r/dumper/Program.cs"; echo '{}' > "$T/r/class_registry.json"; echo '# r' > "$T/r/README.md"
( cd "$T/r" && git init -q && git add -A && git -c user.email=t@t -c user.name=t commit -qm c ) >/dev/null 2>&1
bash "$T/r/runtime.sh" "$T/out" > "$T/o1" 2>&1; ok $? "builds the run folder"
[ -f "$T/out/a.py" ] && [ -f "$T/out/b.py" ] && [ -f "$T/out/run.sh" ] && [ ! -e "$T/out/$F1" ]; ok $? "folder files lie side by side at the top level"
[ -x "$T/out/run.sh" ]; ok $? "modes are kept"
[ -f "$T/out/tools/batch59/t.sh" ] && [ -f "$T/out/gates/g.py" ] && [ -f "$T/out/dumper/Program.cs" ] && [ -f "$T/out/class_registry.json" ] && [ -f "$T/out/README.md" ]; ok $? "tools/ gates/ dumper/ and top-level files stay where they are"
[ ! -e "$T/out/.git" ]; ok $? "no .git in the run folder"
cmp -s "$T/r/$F1/a.py" "$T/out/a.py"; ok $? "content is byte-identical"
bash "$T/r/runtime.sh" "$T/out" > "$T/o2" 2>&1; [ $? = 2 ] && grep -q REFUSED "$T/o2"; ok $? "a non-empty target is refused"
echo 'dup' > "$T/r/tests/a.py"; ( cd "$T/r" && git add -A ) >/dev/null 2>&1
bash "$T/r/runtime.sh" "$T/out2" > "$T/o3" 2>&1; rc=$?; [ $rc = 3 ] && grep -q '^a.py' "$T/o3" && [ ! -e "$T/out2/a.py" ]; ok $? "the same name in two folders is refused, nothing built"
rm "$T/r/tests/a.py"; echo 'x' > "$T/r/a.py"; ( cd "$T/r" && git add -A ) >/dev/null 2>&1
bash "$T/r/runtime.sh" "$T/out3" > "$T/o4" 2>&1; [ $? = 3 ]; ok $? "a folder file with the name of a top-level file is refused too"
rm -rf "$T/out4"; mkdir -p "$T/arch"; rm "$T/r/a.py"; ( cd "$T/r" && git add -A && git archive HEAD 2>/dev/null | tar -x -C "$T/arch" ) >/dev/null 2>&1
bash "$T/r/runtime.sh" "$T/out4" "$T/arch" > "$T/o5" 2>&1; [ -f "$T/out4/a.py" ] && [ -f "$T/out4/gates/g.py" ]; ok $? "works on an unpacked archive (no git)"
echo; [ $fail = 0 ] && echo "test_runtime: all ok" || { echo "test_runtime: $fail FAILED"; exit 1; }
