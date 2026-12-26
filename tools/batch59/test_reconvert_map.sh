#!/usr/bin/env bash
# test_reconvert_map.sh [<older reconvert_map.sh to compare with>]
# Runs tools/batch59/reconvert_map.sh in throw-away sandboxes (Linux; no editor, no docker, no real ssh): the build
# (build_from_mapsrc.sh) and stage_handoff.sh are stubs that write what a build writes and log their arguments and
# MAPPORT_* environment; ready_record.py, buildwarn_lines.sh, mapport_env.sh and batch59_remote_lib.sh are the real
# files; `ssh` runs its command locally and `rsync` drops the host prefix, so the "batch host" is a second sandbox dir.
#   batch-host mode   good build, failed convert
#   remote mode       good build (map with a hold file, owner naming another host), failed convert, batch host unreachable
# With an older script as argument, the batch-host cases are also run with it (its hard-wired /mnt/nvme/ut4/mapport
# rewritten to the sandbox) and the stub trace + every resulting file are compared: prints SAME or the diff (the backup
# dir and its log line are left out of the comparison; assertions cover them).
# Exit 0 = every assertion held (and no difference to the older script, unless TEST_EXPECT_DIFF names the cases
# that are meant to differ, e.g. TEST_EXPECT_DIFF=local-fail).
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"; NEW="$HERE/reconvert_map.sh"; OLD="${1:-}"
T=$(mktemp -d /tmp/reconvert-test.XXXXXX); trap 'rm -rf "$T"' EXIT
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH
M=FR-Test; FAILS=0; RSYNC=$(command -v rsync); FAKEBH=user@batch.invalid
ck() { if eval "$2"; then echo "  ok   $1"; else echo "  FAIL $1   [$2]"; FAILS=$((FAILS+1)); fi; }
mkdir -p "$T/bin"
cat > "$T/bin/ssh" <<'EOF'
#!/usr/bin/env bash
n=0; while [ $# -gt 0 ]; do case "$1" in -o) shift 2;; -n) n=1; shift;; *) break;; esac; done
h=$1; shift; echo "ssh $h $*" >> "$TRACE"
[ -f "$SBXROOT/UNREACHABLE" ] && exit 255
# a real ssh starts with a clean environment on the other side
if [ $n = 1 ]; then env -i PATH="$PATH" HOME="$HOME" TRACE="$TRACE" SBXROOT="$SBXROOT" bash -c "$*" < /dev/null; else env -i PATH="$PATH" HOME="$HOME" TRACE="$TRACE" SBXROOT="$SBXROOT" bash -c "$*"; fi
EOF
cat > "$T/bin/rsync" <<'EOF'
#!/usr/bin/env bash
a=(); while [ $# -gt 0 ]; do case "$1" in -e) shift 2;; @BH@:*) a+=("${1#@BH@:}"); shift;; *) a+=("$1"); shift;; esac; done
echo "rsync ${a[*]}" >> "$TRACE"; [ -f "$SBXROOT/UNREACHABLE" ] && exit 12
exec @RSYNC@ "${a[@]}"
EOF
sed -i "s#@BH@#$FAKEBH#g; s#@RSYNC@#$RSYNC#g" "$T/bin/rsync"
printf '#!/usr/bin/env bash\nexit 0\n' > "$T/bin/sleep"      # the lib's retry pauses
chmod +x "$T/bin/"*
# mk <dir> <built 0|1>: one host's mapport dir; built=1 adds a previous build of the map
mk() {
  local d=$1; mkdir -p "$d"/{ut4-map-converter,work-mapport/batch59/{logs,claims,checkq},work-mapport/ready,mapsrc-out,recovered,Content/RecoveredMaps,ue,uehome,handoff}
  printf 'export MAPPORT_DATA=%s MAPPORT_UE=%s/ue MAPPORT_CONTENT=%s/Content MAPPORT_UEHOME=%s/uehome MAPPORT_MEM=20g MAPPORT_HANDOFF=%s/handoff\n' "$d" "$d" "$d" "$d" "$d" > "$d/mapport_host.env"
  cp "$REPO/mapport_env.sh" "$REPO/batch59_remote_lib.sh" "$REPO/ready_record.py" "$REPO/map_name_ok.sh" "$REPO/map_aliases.json" "$d/ut4-map-converter/" 2>/dev/null; cp "$REPO/buildwarn_lines.sh" "$d/work-mapport/"
  cat > "$d/ut4-map-converter/build_from_mapsrc.sh" <<'EOF'
#!/usr/bin/env bash
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"; m=$(basename "$1")
{ echo "build_from_mapsrc.sh $* | cwd=$PWD | status_before=$([ -f "$MAPPORT_WORK/${m}_rebake.status" ] && echo present || echo absent) | $(env | grep '^MAPPORT_' | sort | tr '\n' ' ')"; } >> "$TRACE"
[ "${STUB_FAIL:-0}" = 1 ] && { echo "FATAL: stub convert failed"; exit 4; }
if [ "${STUB_FAIL_LIGHT:-0}" = 1 ]; then      # the light bake finished, the build's own check failed afterwards
  mkdir -p "$MAPPORT_RECOVERED/$m/paks"; echo "baked umap" > "$MAPPORT_CONTENT/RecoveredMaps/$m.umap"; echo "baked builtdata" > "$MAPPORT_CONTENT/RecoveredMaps/${m}_BuiltData.uasset"
  printf '  LIGHTING OK rc=1\n  COOK Linux FAILED rc=1\nREBAKE FAILED: %s\n' "$m" > "$MAPPORT_WORK/${m}_rebake.status"; echo "FATAL: stub own check failed"; exit 4
fi
mkdir -p "$MAPPORT_RECOVERED/$m/paks"; echo "new umap" > "$MAPPORT_CONTENT/RecoveredMaps/$m.umap"; echo "new builtdata" > "$MAPPORT_CONTENT/RecoveredMaps/${m}_BuiltData.uasset"
printf '  PREP-CHECK FAIL synthetic finding\n  LIGHTING OK rc=1\n  COOK Linux OK rc=1\n  PAK Linux OK 1M\nREBAKE OK: %s\n' "$m" > "$MAPPORT_WORK/${m}_rebake.status"
head -c 2097152 /dev/zero > "$MAPPORT_RECOVERED/$m/paks/$m-Recovered-LinuxNoEditor.pak"; echo '{"new": 1}' > "$MAPPORT_RECOVERED/$m/viewpoints.json"
echo "leg log" > "$MAPPORT_WORK/${m}_faithful.txt"; echo "### build_from_mapsrc done: $m"
EOF
  cat > "$d/ut4-map-converter/stage_handoff.sh" <<'EOF'
#!/usr/bin/env bash
echo "stage_handoff.sh $* | cwd=$PWD" >> "$TRACE"
case "$2" in "$SBXROOT"/*) mkdir -p "$2/$1"; echo staged > "$2/$1/STAGED";; esac      # never the real hand-off folder
EOF
  mkdir -p "$d/mapsrc-out/$M/mapsrc"; echo '{"name": "FR-Test", "mapsrc_version": 1}' > "$d/mapsrc-out/$M/mapsrc/map.json"
  if [ "$2" = 1 ]; then
    mkdir -p "$d/recovered/$M/paks"; echo "old pak" > "$d/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak"; echo '{"old": 1}' > "$d/recovered/$M/viewpoints.json"
    echo "old umap" > "$d/Content/RecoveredMaps/$M.umap"; echo "old builtdata" > "$d/Content/RecoveredMaps/${M}_BuiltData.uasset"
    printf '  LIGHTING OK rc=1\n  COOK Linux OK rc=1\n  PAK Linux OK 1M\nREBAKE OK: %s\n' "$M" > "$d/work-mapport/${M}_rebake.status"
  fi
}
# snap <dir>: every file with its content hash, times and the sandbox path normalised (two runs can be compared)
norm() { sed -E "s#$1#@SBX@#g; s#[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z#@T@#g; s#[0-9]{8}T[0-9]{6}Z#@T@#g; s#secs=[0-9]+#secs=N#g; s#\t[0-9]+\t@T@#\tN\t@T@#g; s#\"built_utc\": \"[^\"]*\"#\"built_utc\": @T@#; /^@T@ backup in /d"; }
snap() { ( cd "$1" && find . -type f ! -name TRACE ! -path './ut4-map-converter/*' ! -path './work-mapport/reconvert-backup/*' | sort | while read -r f; do printf '%s %s\n' "$f" "$(norm "$1" < "$f" | md5sum | cut -c1-12)"; done ); echo "--- trace"; norm "$1" < "$1/TRACE"; }
runlocal() {   # <script> <dir> <env...>: batch-host mode in <dir>
  local s=$1 d=$2; shift 2; ( cd /; env -i PATH="$T/bin:$PATH" HOME="$HOME" TRACE="$d/TRACE" SBXROOT="$d" MAPPORT_DATA="$d" FINISH_BD="$d" FINISH_ID=4 MAPPORT_REBAKE_NAV=1 "$@" bash "$s" $M ); echo "exit=$?" >> "$d/TRACE"
}
for case_ in local-ok local-fail; do
  echo "== $case_ (batch-host mode)"; d="$T/$case_/new"; mk "$d" 1; echo '{"status": "ready", "map": "FR-Test"}' > "$d/work-mapport/ready/$M.json"; : > "$d/TRACE"
  E=(); [ $case_ = local-fail ] && E=(STUB_FAIL=1)
  runlocal "$NEW" "$d" "${E[@]}"
  W="$d/work-mapport"; B="$W/batch59"
  if [ $case_ = local-ok ]; then
    ck "exit 0" "grep -qx 'exit=0' '$d/TRACE'"
    ck "one results line r4 rc 0 OK OK OK 2 MB" "[ \"\$(cut -f1-7 '$B/results.tsv')\" = \"\$(printf '$M\tr4\t0\tOK\tOK\tOK\t2')\" ]"
    ck "record pending, awaiting the client check" "python3 -c \"import json,sys; r=json.load(open('$W/ready/$M.json')); sys.exit(0 if r['status']=='pending' and r['reason']=='built; awaiting the client check' and r['host']=='$SSH_BATCH' else 1)\""
    ck "buildwarn carries the finding" "grep -q 'PREP-CHECK FAIL synthetic finding' '$B/claims/$M/buildwarn'"
    ck "check queue entry" "[ -f '$B/checkq/$M' ]"
    ck "hand-off staged" "grep -q \"^stage_handoff.sh $M /mnt/ut4-ddc/handoff\" '$d/TRACE'"
    ck "previous viewpoints.json put back, regenerated one kept aside" "grep -q old '$d/recovered/$M/viewpoints.json' && grep -q new '$B/logs/$M.viewpoints.regenerated.json'"
    ck "backup holds the previous pak, status, map, BuiltData and record" "bk=\$(echo '$W'/reconvert-backup/$M/*/) && grep -q 'old pak' \$bk/$M-Recovered-LinuxNoEditor.pak && grep -q 'REBAKE OK' \$bk/${M}_rebake.status && grep -q 'old umap' \$bk/$M.umap && grep -q 'old builtdata' \$bk/${M}_BuiltData.uasset && grep -q '\"status\": \"ready\"' \$bk/$M.json"
    ck "no ssh / rsync in batch-host mode" "! grep -qE '^(ssh|rsync) ' '$d/TRACE'"
  else
    ck "exit 1" "grep -qx 'exit=1' '$d/TRACE'"
    ck "record not rewritten" "grep -q '\"status\": \"ready\"' '$W/ready/$M.json'"
    ck "no check queue entry" "[ ! -f '$B/checkq/$M' ]"
    ck "log says RECONVERT FAILED" "grep -q 'RECONVERT FAILED $M' '$B/logs/$M.reconvert.log'"
  fi
  if [ -n "$OLD" ]; then
    o="$T/$case_/old"; mk "$o" 1; echo '{"status": "ready", "map": "FR-Test"}' > "$o/work-mapport/ready/$M.json"; : > "$o/TRACE"
    sed "s#/mnt/nvme/ut4/mapport#$o#g" "$OLD" > "$T/$case_/old.sh"; runlocal "$T/$case_/old.sh" "$o" "${E[@]}"
    if diff <(snap "$o") <(snap "$d") > "$T/$case_/diff"; then echo "  SAME as the older script: stub trace (arguments, cwd, MAPPORT_* environment) and all $(snap "$d" | grep -c '^\./') resulting files"
    else echo "  DIFFERENT from the older script (< older, > this one):"; sed 's/^/    /' "$T/$case_/diff" | cut -c1-400
      case " ${TEST_EXPECT_DIFF:-} " in *" $case_ "*) echo "  (expected: TEST_EXPECT_DIFF)";; *) FAILS=$((FAILS+1));; esac; fi
  fi
done
for case_ in remote-ok remote-fail remote-unreachable; do
  echo "== $case_ (remote build host; the batch host is a second dir)"; b="$T/$case_/batch"; d="$T/$case_/remote"; mk "$b" 1; mk "$d" 1; : > "$d/TRACE"
  W="$b/work-mapport"; B="$W/batch59"; mkdir -p "$B/claims/$M"
  echo '{"status": "ready", "map": "FR-Test"}' > "$W/ready/$M.json"; cp "$W/ready/$M.json" "$T/$case_/record.before"
  echo "n3 2026-12-24T00:00:00Z built on otherhost in /elsewhere" > "$B/claims/$M/owner"; echo "held for a reason" > "$B/claims/$M/hold"
  echo '{"name": "FR-Test", "mapsrc_version": 1, "edited_on_batch_host": 1}' > "$b/mapsrc-out/$M/mapsrc/map.json"; echo stale > "$d/mapsrc-out/$M/mapsrc/gone.json"
  echo '{"batch": 1}' > "$b/recovered/$M/viewpoints.json"
  E=(); [ $case_ = remote-fail ] && E=(STUB_FAIL=1)
  [ $case_ = remote-unreachable ] && sed -i 's|echo "### build_from_mapsrc done|touch "$SBXROOT/UNREACHABLE"; echo "### build_from_mapsrc done|' "$d/ut4-map-converter/build_from_mapsrc.sh"
  ( cd "$d"; env -i PATH="$T/bin:$PATH" HOME="$HOME" TRACE="$d/TRACE" SBXROOT="$d" FINISH_BH=$FAKEBH FINISH_BD="$b" MAPPORT_REBAKE_NAV=1 "${E[@]}" bash "$NEW" $M ); echo "exit=$?" >> "$d/TRACE"
  ck "hold file untouched" "[ \"\$(cat '$B/claims/$M/hold')\" = 'held for a reason' ]"
  ck "build ran here with id 25, 16g, the batch host's mapsrc" "grep -q '^build_from_mapsrc.sh $d/mapsrc-out/$M .*MAPPORT_MEM=16g.*MAPPORT_REBAKE_NAV=1.*MAPPORT_WORKER_ID=25' '$d/TRACE' && grep -q edited_on_batch_host '$d/mapsrc-out/$M/mapsrc/map.json' && [ ! -f '$d/mapsrc-out/$M/mapsrc/gone.json' ]"
  ck "batch host's viewpoints.json untouched" "grep -q batch '$b/recovered/$M/viewpoints.json'"
  case $case_ in
  remote-ok)
    ck "exit 0" "grep -qx 'exit=0' '$d/TRACE'"
    ck "pak, status and leg log on the batch host" "[ \$(stat -c %s '$b/recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak') = 2097152 ] && grep -q 'PAK Linux OK' '$W/${M}_rebake.status' && [ -f '$W/${M}_faithful.txt' ]"
    ck "results line on the batch host (r25), none here" "[ \"\$(cut -f1-7 '$B/results.tsv')\" = \"\$(printf '$M\tr25\t0\tOK\tOK\tOK\t2')\" ] && [ ! -f '$d/work-mapport/batch59/results.tsv' ]"
    ck "record written on the batch host by ready_record.py: pending" "python3 -c \"import json,sys; r=json.load(open('$W/ready/$M.json')); sys.exit(0 if r['status']=='pending' and r['reason']=='built; awaiting the client check' and r['host']=='$FAKEBH' and r['paks']['linux']['size']==2097152 else 1)\" && [ ! -f '$d/work-mapport/ready/$M.json' ]"
    ck "buildwarn on the batch host" "grep -q 'PREP-CHECK FAIL synthetic finding' '$B/claims/$M/buildwarn'"
    ck "check queue entry on the batch host" "[ -f '$B/checkq/$M' ]"
    ck "hand-off staged HERE" "grep -q \"^stage_handoff.sh $M $d/handoff | cwd=$d\" '$d/TRACE' && [ -f '$d/handoff/$M/STAGED' ]"
    ck "owner line now names this host and dir" "grep -q \"^r25 .* built on \$(hostname) in $d\$\" '$B/claims/$M/owner'"
    ck "backup HERE holds this host's previous pak, status, map, BuiltData and the batch host's record" "bk=\$(echo '$d'/work-mapport/reconvert-backup/$M/*/) && grep -q 'old pak' \$bk/$M-Recovered-LinuxNoEditor.pak && grep -q 'REBAKE OK' \$bk/${M}_rebake.status && grep -q 'old umap' \$bk/$M.umap && grep -q 'old builtdata' \$bk/${M}_BuiltData.uasset && cmp -s \$bk/$M.json '$T/$case_/record.before'"
    ck "build log and reconvert log on the batch host" "[ -s '$B/logs/$M.log' ] && grep -q 'RECONVERT OK $M' '$B/logs/$M.reconvert.log'";;
  remote-fail)
    ck "exit 1" "grep -qx 'exit=1' '$d/TRACE'"
    ck "record not rewritten" "cmp -s '$W/ready/$M.json' '$T/$case_/record.before'"
    ck "results line says rc 4" "[ \"\$(cut -f1-3 '$B/results.tsv')\" = \"\$(printf '$M\tr25\t4')\" ]"
    ck "no check queue entry, owner unchanged" "[ ! -f '$B/checkq/$M' ] && grep -q otherhost '$B/claims/$M/owner'";;
  remote-unreachable)
    ck "exit 4" "grep -qx 'exit=4' '$d/TRACE'"
    ck "nothing recorded on the batch host" "cmp -s '$W/ready/$M.json' '$T/$case_/record.before' && [ ! -f '$B/results.tsv' ] && [ ! -f '$B/checkq/$M' ] && grep -q otherhost '$B/claims/$M/owner'"
    ck "log names the copy failure" "grep -q 'could not copy the outputs' '$d/work-mapport/batch59/logs/$M.reconvert.log'";;
  esac
done

# ---- RESUME=cook: a failed full build keeps its finished level; RECONVERT_MODE=resume builds closure, cook and pak from it, and refuses when the converter or the source changed
echo "== resume (RESUME=cook)"
r="$T/resume"; d="$r/x"; mk "$d" 1; W="$d/work-mapport"; B="$W/batch59"; : > "$d/TRACE"; echo '{"status": "ready", "map": "FR-Test"}' > "$W/ready/$M.json"
echo "# level-changing converter script" > "$W/convert_x.py"
cat > "$W/rebake.sh" <<'EOF'
#!/usr/bin/env bash
echo "rebake.sh $* | steps=$MAPPORT_REBAKE_STEPS | umap=$(cat "$MAPPORT_CONTENT/RecoveredMaps/$1.umap")" >> "$TRACE"
[ "${STUB_REBAKE_FAIL:-0}" = 1 ] && { printf '  LIGHTING OK rc=1\n  COOK Linux FAILED rc=1\nREBAKE FAILED: %s\n' "$1" > "$MAPPORT_WORK/${1}_rebake.status"; exit 1; }
mkdir -p "$MAPPORT_RECOVERED/$1/paks"; head -c 2097152 /dev/zero > "$MAPPORT_RECOVERED/$1/paks/$1-Recovered-LinuxNoEditor.pak"
printf '  LIGHTING OK rc=1\n  COOK Linux OK rc=1\n  PAK Linux OK 1M\nREBAKE OK: %s\n' "$1" > "$MAPPORT_WORK/${1}_rebake.status"
EOF
runlocal "$NEW" "$d" STUB_FAIL_LIGHT=1
ck "the failed full build keeps its finished level beside the backup" "rs=\$(echo '$W'/reconvert-backup/$M/*/resume) && grep -q 'baked umap' \$rs/$M.umap && grep -q 'baked builtdata' \$rs/${M}_BuiltData.uasset && grep -q '^converter=' \$rs/RESUME && grep -q '^source=' \$rs/RESUME && grep -q 'LIGHTING OK' \$rs/rebake.status"
tar cf "$r/saved.tar" -C "$d" .                                    # the state after the failed build (the sandbox's host file holds absolute paths: every case runs in $d again)
x="$d"; back() { find "$x" -mindepth 1 -delete; tar xf "$r/saved.tar" -C "$x"; }
rs_run() { echo "garbage umap" > "$x/Content/RecoveredMaps/$M.umap"; : > "$x/TRACE"; runlocal "$NEW" "$x" RECONVERT_MODE=resume "$@"; }
back; rs_run
ck "resume: exit 0, only closure,cook,pak ran, from the saved level, no build" "grep -qx 'exit=0' '$x/TRACE' && grep -q 'steps=closure,cook,pak | umap=baked umap' '$x/TRACE' && ! grep -q '^build_from_mapsrc.sh' '$x/TRACE'"
ck "resume: the level on disk is the saved one" "grep -q 'baked umap' '$x/Content/RecoveredMaps/$M.umap'"
back; echo "# changed" >> "$x/work-mapport/convert_x.py"; rs_run
ck "resume refused when a level-changing converter script changed (no rebake, level untouched)" "! grep -qx 'exit=0' '$x/TRACE' && ! grep -q '^rebake.sh' '$x/TRACE' && grep -q 'garbage umap' '$x/Content/RecoveredMaps/$M.umap' && grep -q 'RESUME refused: the converter' '$x/work-mapport/batch59/logs/$M.log'"
back; echo '{"name": "FR-Test", "mapsrc_version": 2}' > "$x/mapsrc-out/$M/mapsrc/map.json"; rs_run
ck "resume refused when the source changed" "! grep -qx 'exit=0' '$x/TRACE' && ! grep -q '^rebake.sh' '$x/TRACE' && grep -q 'RESUME refused: the source' '$x/work-mapport/batch59/logs/$M.log'"
back; rs_run STUB_REBAKE_FAIL=1
ck "a failed resume puts the level back that stood there before it" "! grep -qx 'exit=0' '$x/TRACE' && grep -q '^rebake.sh' '$x/TRACE' && grep -q 'garbage umap' '$x/Content/RecoveredMaps/$M.umap'"
x="$r/none"; mk "$x" 1; : > "$x/TRACE"; runlocal "$NEW" "$x" RECONVERT_MODE=resume
ck "resume with nothing saved is refused" "! grep -qx 'exit=0' '$x/TRACE' && grep -q 'RESUME refused: no saved level' '$x/work-mapport/batch59/logs/$M.log'"
# ---- a FAILED repair leaves the map's own files as they were (FR-LavaGiant 2026-12-26: a nav repair rewrote a mesh, ended rc 28; the next repair died at the hand-off check)
echo "== failed repair puts back its own files"
x="$T/ownrestore/x"; mk "$x" 1; W="$x/work-mapport"; B="$W/batch59"; : > "$x/TRACE"; echo '{"status": "ready", "map": "FR-Test"}' > "$W/ready/$M.json"
H="$x/handoff"; C="$x/Content/RecoveredMaps"; echo '{}' > "$W/$M-actors.json"; cp "$REPO/handoff_files_check.py" "$W/"
for r in FR-Test/Content/RecoveredMaps FR-Other/Content/RecoveredMaps; do mkdir -p "$H/$r/MatFix"; done
for f in $M.umap ${M}_BuiltData.uasset; do cp "$C/$f" "$H/$M/Content/RecoveredMaps/$f"; done
mkdir -p "$C/MatFix"; echo "dragon mesh" > "$C/MatFix/dragon_N.uasset"; echo "own mesh" > "$C/SM_FR_Test_BSP_0_N.uasset"; echo "master pbr A" > "$C/M_RecoveredPBR.uasset"
for f in MatFix/dragon_N.uasset SM_FR_Test_BSP_0_N.uasset M_RecoveredPBR.uasset; do cp "$C/$f" "$H/$M/Content/RecoveredMaps/$f"; done; cp "$C/M_RecoveredPBR.uasset" "$H/FR-Other/Content/RecoveredMaps/"
cat > "$W/rebake.sh" <<'EOF'
#!/usr/bin/env bash
echo "rebake.sh $* | steps=$MAPPORT_REBAKE_STEPS" >> "$TRACE"
if [ "${STUB_REBAKE_FAIL:-0}" = 1 ]; then   # the nav step (cas_flags.py) rewrites owned meshes; another step touched a shared master; then the run died
  echo "dragon mesh REWRITTEN" > "$MAPPORT_CONTENT/RecoveredMaps/MatFix/dragon_N.uasset"; echo "master pbr B" > "$MAPPORT_CONTENT/RecoveredMaps/M_RecoveredPBR.uasset"
  printf 'REBAKE FAILED: %s\n' "$1" > "$MAPPORT_WORK/${1}_rebake.status"; exit 1
fi
EOF
runlocal "$NEW" "$x" RECONVERT_MODE=repair REPAIR_ONLY=nav HANDOFF_DIR="$H" STUB_REBAKE_FAIL=1
ck "the failed repair exits non-zero" "! grep -qx 'exit=0' '$x/TRACE' && grep -q '^rebake.sh' '$x/TRACE'"
ck "the owned mesh the run rewrote is back, byte for byte" "grep -qx 'dragon mesh' '$C/MatFix/dragon_N.uasset'"
ck "the shared master stays as the run left it" "grep -qx 'master pbr B' '$C/M_RecoveredPBR.uasset'"
ck "one log line per file: OWN-RESTORED for the mesh, OWN-NOTE for the master" "grep -q 'OWN-RESTORED MatFix/dragon_N.uasset' '$B/logs/$M.reconvert.log' && grep -q 'OWN-NOTE shared file M_RecoveredPBR.uasset' '$B/logs/$M.reconvert.log' && [ \$(grep -c 'OWN-RESTORED' '$B/logs/$M.reconvert.log') = 1 ]"
ck "the backup holds the snapshot of the own files" "grep -q 'dragon_N.uasset' \$(echo '$W'/reconvert-backup/$M/*/own/manifest.tsv)"
: > "$x/TRACE"; runlocal "$NEW" "$x" RECONVERT_MODE=repair REPAIR_ONLY=nav HANDOFF_DIR="$H" STUB_REBAKE_FAIL=0
ck "the NEXT repair is not refused at the hand-off check (a NOTE for the shared master only)" "grep -q '^rebake.sh' '$x/TRACE' && ! grep -q 'own files on this host are not the hand-off' '$B/logs/$M.log'"
[ $FAILS = 0 ] && echo "ALL OK" || echo "$FAILS FAILED"; [ $FAILS = 0 ]
