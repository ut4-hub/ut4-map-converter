#!/usr/bin/env bash
# test_write_probe.sh: mapport_write_probe (one-second container, every folder the build writes to takes a file) and mapport_rw (write rights after a restore) from mapport_env.sh,
# with a fake docker that runs the probe script in the test's own folders; and that the restores and both build drivers call them.   bash tools/batch59/test_write_probe.sh
set -u
H="$(cd "$(dirname "$0")" && pwd)"; R="$H/../.."; fail=0
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=$((fail+1)); fi; }
T=$(mktemp -d); trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/a" "$T/b"
# fake docker: runs the script after "-c" with the folders after "_" here (a container path would not exist); FAKE_DOCKER_RC = the docker itself fails
cat > "$T/bin/docker" <<'D'
#!/bin/sh
[ -n "${FAKE_DOCKER_RC:-}" ] && exit "$FAKE_DOCKER_RC"
while [ $# -gt 0 ] && [ "$1" != "-c" ]; do shift; done
shift; s="$1"; shift; exec sh -c "$s" "$@"
D
# macOS has no timeout(1): the test then uses a stand-in that just runs the command
command -v timeout >/dev/null || { printf "#!/bin/sh\nwhile case \"\$1\" in -*) true;; *) false;; esac; do shift; done\nshift; exec \"\$@\"\n" > "$T/bin/timeout"; chmod +x "$T/bin/timeout"; }
chmod +x "$T/bin/docker"; export PATH="$T/bin:$PATH"
sed -n '/^mapport_rw() {/,/^# mapport_docker /p' "$R/mapport_env.sh" | sed '$d' > "$T/fn.sh"
grep -q mapport_write_probe "$T/fn.sh"; ok $? "both functions are in mapport_env.sh"
. "$T/fn.sh"
export MAPPORT_UE=/x MAPPORT_CONTENT=/x MAPPORT_DATA=/x MAPPORT_UEHOME=/x MAPPORT_EDITOR_IMAGE=img
export MAPPORT_WRITE_PROBE_DIRS="$T/a $T/b"
out=$(mapport_write_probe); rc=$?; [ $rc = 0 ] && [ -z "$out" ] && [ -z "$(find "$T/a" "$T/b" -type f)" ]; ok $? "probe: every folder writable = 0, nothing printed, probe files removed ($rc)"
chmod 555 "$T/b"; out=$(mapport_write_probe); rc=$?; [ $rc = 1 ] && [ "$out" = "WRITE-PROBE FAIL $T/b" ]; ok $? "probe: one read-only folder = 1 and it is named ($rc: $out)"
chmod 555 "$T/a"; out=$(mapport_write_probe); [ "$out" = "WRITE-PROBE FAIL $T/a $T/b" ]; ok $? "probe: two folders are both named"
chmod 755 "$T/a" "$T/b"
export MAPPORT_WRITE_PROBE_DIRS="$T/new/deeper"; out=$(mapport_write_probe); rc=$?; [ $rc = 0 ] && [ -d "$T/new/deeper" ]; ok $? "probe: a folder that does not exist yet is made and written ($rc)"
export MAPPORT_WRITE_PROBE_DIRS="$T/a"; out=$(FAKE_DOCKER_RC=125 mapport_write_probe); rc=$?; [ $rc = 1 ] && echo "$out" | grep -q 'WRITE-PROBE FAIL the probe container did not run'; ok $? "probe: a container that does not run is a failure with a reason, not a pass ($rc)"
out=$(MAPPORT_WRITE_PROBE=0 FAKE_DOCKER_RC=125 mapport_write_probe); rc=$?; [ $rc = 0 ]; ok $? "probe: MAPPORT_WRITE_PROBE=0 switches it off"
# a NEW folder under a read-only parent (the laptop's Content/MyContent): an existing folder that is read-only is exactly the failing case; a new one is made and removed again
mkdir -p "$T/cont/MyContent" "$T/cont/Maps"; export MAPPORT_WRITE_PROBE_DIRS="$T/cont/MyContent/+ $T/cont/Maps/+"
out=$(mapport_write_probe); rc=$?; [ $rc = 0 ] && [ -z "$(ls -A "$T/cont/MyContent" "$T/cont/Maps" | grep -v ':$')" ]; ok $? "probe: a new folder under Content/MyContent and Maps is made, written and removed again ($rc)"
chmod 555 "$T/cont/MyContent"; out=$(mapport_write_probe); rc=$?; [ $rc = 1 ] && [ "$out" = "WRITE-PROBE FAIL $T/cont/MyContent" ]; ok $? "probe: a read-only Content/MyContent is named, Maps (writable) is not ($rc: $out)"
chmod 755 "$T/cont/MyContent"
grep -q 'MyContent/+' "$R/mapport_env.sh" && grep -q 'CONTENT_RO:-0}" = 1 \] || dirs="$dirs /ue/UnrealTournament/Content/MyContent' "$R/mapport_env.sh"; ok $? "the default list probes MyContent and Maps unless the content is read-only by design; RecoveredMaps always"
# mapport_rw: the mode of a copied level
mkdir -p "$T/c/sub"; echo l > "$T/c/L.umap"; echo m > "$T/c/sub/M.uasset"; chmod 444 "$T/c/L.umap" "$T/c/sub/M.uasset"; chmod 555 "$T/c/sub"
mapport_rw "$T/c" "$T/does-not-exist"; echo more >> "$T/c/L.umap" && echo more >> "$T/c/sub/M.uasset" && : > "$T/c/sub/new"; ok $? "mapport_rw: files and folders of a restored tree are writable again, a missing path is no error"
# cp -p of a read-only source carries r--r--r-- along; with mapport_rw it does not
echo lvl > "$T/src.umap"; chmod 444 "$T/src.umap"; cp -p "$T/src.umap" "$T/dst1.umap"; [ $(( 8#$(stat -c %a "$T/dst1.umap" 2>/dev/null || stat -f %Lp "$T/dst1.umap") & 8#200 )) = 0 ]; ok $? "premise: cp -p keeps a read-only mode"
mapport_rw "$T/dst1.umap"; ( echo x >> "$T/dst1.umap" ); ok $? "... and mapport_rw undoes it"
# the wiring: drivers and restore points
for f in convert_map.sh rebake.sh; do grep -q 'mapport_write_probe' "$R/$f" && grep -q 'WRONG-HOST' "$R/$f"; ok $? "$f runs the write probe and ends with WRONG-HOST"; done
grep -q 'exit 29' "$R/convert_map.sh" && grep -n 'mapport_write_probe' "$R/convert_map.sh" | head -1 | grep -q .; ok $? "convert_map.sh: probe failure is exit 29 (the driver gives the map to another host, no try used)"
chk() { grep -qE "$2" "$R/$1"; ok $? "restore point $1 sets the write rights ($3)"; }
chk tools/batch59/job_navlast_pass.sh 'mapport_rw "\$U/\$M.umap"' "objective-pass restore"
chk tools/batch59/job_bp_repair.sh 'mapport_rw "\$U/\$M.umap"' "failed-repair restore"
chk tools/batch59/reconvert_map.sh 'chmod u\+w "\$d/\$f.tmp"' "repair restore from the backup"
chk tools/batch59/reconvert_map.sh 'chmod u\+w "\$BK/' "backup copies are never read-only"
chk stage_handoff.sh 'chmod -R u\+w "\$H/\$_d"' "kept hand-off folders"
chk tools/batch59/vis_test.sh 'chmod -R u\+w' "visual test put-back"
chk tools/batch59/auto/push_job_fp.sh 'chmod -R u\+w Content/RecoveredMaps' "hand-off into the laptop's content"
chk tools/batch59/auto/push_job_fp.sh 'rsync -a --chmod=u\+w' "delivery of the recovered folder"
chk tools/batch59/rootless/rootless_worker_setup.sh 'chmod -R u\+w "\$S/\$1"' "rootless upper layers"
for f in repair_standin_materials.py package_and_push.sh rebake.sh; do grep -q 'os.chmod(d.*0o200\|os.chmod(dst.*0o200' "$R/$f"; ok $? "$f: shutil.copy2 is followed by u+w"; done
echo "$fail failed"; exit $((fail>0))
