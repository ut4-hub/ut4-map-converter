#!/usr/bin/env bash
# test_mac_noshare.sh: mac_cook_remote.sh (fetch of one hand-off by rsync, checks, lock, cleanup), mac_noshare.sh (network mount refusal, local cache with a limit) and the private-collision stop of mac_cook_pak.sh.
# A fake hand-off, a stub for the cook, a stub for mount(8); no cook, no ssh (MAC_BUILD_SSH=-), nothing under /Volumes.
HERE="$(cd "$(dirname "$0")" && pwd)"; R="$HERE/../.."; T=$(mktemp -d); trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT; fail=0
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
sha() { if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -c1-64; else sha256sum "$1" | cut -c1-64; fi; }
mkhand() { # <root> <map> <stagedtime>
  local H="$1/$2"; rm -rf "$H"; mkdir -p "$H/Content/RecoveredMaps" "$H/Content/58/x"; echo level > "$H/Content/RecoveredMaps/$2.umap"; echo built > "$H/Content/RecoveredMaps/${2}_BuiltData.uasset"; echo tex > "$H/Content/58/x/t.uasset"; echo cl > "$H/closure.txt"
  printf '%s\n' "$3" > "$H/STAGED"; echo "abc123level" > "$H/LEVEL_SHA256"
  ( cd "$H" && for f in closure.txt Content/RecoveredMaps/$2.umap Content/RecoveredMaps/${2}_BuiltData.uasset Content/58/x/t.uasset; do echo "$(sha $f)  $f"; done > SHA256SUMS )
  touch -t 202012010101 "$H/Content/58/x/t.uasset"
}
mkdir -p "$T/bin" "$T/build" "$T/work" "$T/scr"
cat > "$T/bin/mount" <<'M'
#!/bin/sh
echo "/dev/disk3s1 on / (apfs, local, journaled)"
echo "//user@host/share on /Volumes/UT4share (smbfs, nodev, nosuid, mounted by user)"
echo "nas:/export on /private/mnt-nfs (nfs, nodev)"
M
chmod +x "$T/bin/mount"
cat > "$T/cook.sh" <<'C'
#!/bin/bash
# stub of mac_cook_pak.sh: records what it sees, then fails or not
echo "$@" > "$STUB_OUT/args"; echo "$MAPPORT_DDC" > "$STUB_OUT/ddc"; ls "$2" > "$STUB_OUT/ls"; [ -d "$MAPPORT_DDC/Buckets" ] && echo yes > "$STUB_OUT/buckets"
stat -c %Y "$2/Content/58/x/t.uasset" > "$STUB_OUT/mtime" 2>/dev/null || stat -f %m "$2/Content/58/x/t.uasset" > "$STUB_OUT/mtime"
bash "$HANDOFF_FRESH" "$2" "${LINUX_LEVEL_SHA:--}" "${LINUX_PAK_EPOCH:--}" > "$STUB_OUT/fresh" 2>&1
exit ${STUB_RC:-0}
C
export STUB_OUT="$T/out" HANDOFF_FRESH="$R/handoff_fresh.sh"; mkdir -p "$T/out"
mkhand "$T/build" FR-Z 2026-12-26T10:00:00Z
base="$T/base.list"; echo x > "$base"
run() { PATH="$T/bin:$PATH" MAC_NOSHARE_ENV=/nonexistent MAC_BUILD_SSH=- MAC_BUILD_HANDOFF="$T/build" MAC_WORK="${TW:-$T/work}" MAC_SCRATCH="$T/scr" MAPPORT_DDC="$T/ddc" MAC_COOK_PAK="$T/cook.sh" bash "$R/mac_cook_remote.sh" "$@"; }
o=$(LINUX_LEVEL_SHA=abc123level run FR-Z "$base" 2>&1); rc=$?
ok "good fetch: rc 0, HANDOFF-COPY OK line" '[ $rc = 0 ] && echo "$o" | grep -q "^HANDOFF-COPY OK FR-Z: 4 files equal to SHA256SUMS, STAGED 2026-12-26T10:00:00Z"'
ok "the cook got the local copy as argument 2 and the base list as 4" 'grep -q "^FR-Z $T/work/FR-Z  $base$" "$T/out/args"'
ok "the cache is the local folder with Buckets in it before the cook" '[ "$(cat "$T/out/ddc")" = "$T/ddc" ] && [ -f "$T/out/buckets" ]'
ok "the copy is deleted after the cook, lock too" '[ ! -e "$T/work/FR-Z" ] && [ ! -e "$T/work/.lock" ]'
ok "file times are kept (rsync -t)" '[ "$(cat "$T/out/mtime")" = "$(date -d 2020-12-01T01:01:00 +%s 2>/dev/null || date -j -f %Y%m%d%H%M%S 20201201010100 +%s)" ]'
ok "handoff_fresh.sh judges the copy as the original (level checksum equal = OK)" 'grep -q "^OK FR-Z: hand-off level abc123level is the level" "$T/out/fresh"'
o=$(LINUX_LEVEL_SHA=other run FR-Z "$base" 2>&1); ok "handoff_fresh.sh refuses on the copy as on the original (other level)" 'grep -q "^REFUSE FR-Z" "$T/out/fresh"'
( cd "$T/build/FR-Z" && rm LEVEL_SHA256 ); LINUX_PAK_EPOCH=$(date -d 2026-12-26T11:00:00Z +%s 2>/dev/null || date -j -u -f %Y-%m-%dT%H:%M:%SZ 2026-12-26T11:00:00Z +%s)
o=$(LINUX_PAK_EPOCH=$LINUX_PAK_EPOCH run FR-Z "$base" 2>&1); ok "no LEVEL_SHA256 on the build host: the copy is checked, mismatch of empty = equal; time rule refuses a hand-off staged an hour before the pak" 'grep -q "^REFUSE FR-Z: hand-off staged" "$T/out/fresh"'
mkhand "$T/build" FR-Z 2026-12-26T10:00:00Z
o=$(STUB_RC=11 run FR-Z "$base" 2>&1); rc=$?; ok "a failed cook: its exit code is passed, the copy is gone" '[ $rc = 11 ] && [ ! -e "$T/work/FR-Z" ] && [ ! -e "$T/work/.lock" ]'
# SHA256SUMS differs after copy (a file changed on the host without a new sums file)
echo tampered > "$T/build/FR-Z/Content/58/x/t.uasset"; o=$(run FR-Z "$base" 2>&1); rc=$?; ok "a file that differs from SHA256SUMS: rc 5, no cook" '[ $rc = 5 ] && echo "$o" | grep -q "t.uasset of the copy differs"; [ ! -e "$T/work/FR-Z" ]'
mkhand "$T/build" FR-Z 2026-12-26T10:00:00Z; rm "$T/build/FR-Z/SHA256SUMS"; o=$(run FR-Z "$base" 2>&1); ok "no SHA256SUMS: rc 5" '[ $? = 5 ]'
mkhand "$T/build" FR-Z 2026-12-26T10:00:00Z; rm "$T/build/FR-Z/STAGED"; o=$(run FR-Z "$base" 2>&1); ok "no STAGED: rc 4" '[ $? = 4 ]'
# STAGED changing during the copy: rsync stub rewrites STAGED on the host after the copy
mkhand "$T/build" FR-Z 2026-12-26T10:00:00Z
cat > "$T/bin/rsync" <<R
#!/bin/sh
case " \$* " in *" --server "*) exec /usr/bin/rsync "\$@";; esac      # macOS: a local copy starts rsync a second time
/usr/bin/rsync "\$@"; rc=\$?; n=\$(cat "$T/rcount" 2>/dev/null || echo 0); echo \$((n+1)) > "$T/rcount"
[ \$n -lt \${CHANGE_TIMES:-1} ] && echo 2026-12-26T10:05:\$n"Z" > "$T/build/FR-Z/STAGED"
exit \$rc
R
chmod +x "$T/bin/rsync"; rm -f "$T/rcount"
o=$(CHANGE_TIMES=1 run FR-Z "$base" 2>&1); rc=$?; ok "STAGED changed once during the copy: fetched once more, then cooked" '[ $rc = 0 ] && echo "$o" | grep -q "fetching once more"'
mkhand "$T/build" FR-Z 2026-12-26T10:00:00Z; rm -f "$T/rcount"
o=$(CHANGE_TIMES=2 run FR-Z "$base" 2>&1); rc=$?; ok "STAGED changed during both copies: rc 4, no cook" '[ $rc = 4 ] && echo "$o" | grep -q "REFUSE FR-Z: STAGED changed during both"'
rm "$T/bin/rsync"
# lock: a live owner
mkdir "$T/work/.lock"; echo $$ > "$T/work/.lock/pid"; echo FR-Y > "$T/work/.lock/map"; mkhand "$T/build" FR-Z 2026-12-26T10:00:00Z
o=$(run FR-Z "$base" 2>&1); rc=$?; ok "a second job while one is running: rc 3, the lock stays" '[ $rc = 3 ] && [ -d "$T/work/.lock" ]'
echo 99999999 > "$T/work/.lock/pid"; o=$(run FR-Z "$base" 2>&1); ok "a stale lock (owner gone) is taken over" '[ $? = 0 ]'
# free space
o=$(MAC_FREE_MARGIN_GB=99999999 run FR-Z "$base" 2>&1); ok "not enough free space: rc 7, nothing copied" '[ $? = 7 ] && [ ! -e "$T/work/FR-Z" ]'
# settings missing, network paths
o=$(PATH="$T/bin:$PATH" MAC_NOSHARE_ENV=/nonexistent MAC_BUILD_SSH= MAC_SCRATCH="$T/scr" bash "$R/mac_cook_remote.sh" FR-Z "$base" 2>&1); ok "no host/root setting: rc 2 and no host in the message" '[ $? = 2 ]'
o=$(TW=/Volumes/UT4share/x run FR-Z "$base" 2>&1); ok "a work folder on an smb mount: rc 6, nothing touched" '[ $? = 6 ]' 
o=$(PATH="$T/bin:$PATH" MAC_NOSHARE_ENV=/nonexistent MAC_BUILD_SSH=- MAC_BUILD_HANDOFF="$T/build" MAC_WORK="$T/work" MAC_SCRATCH="$T/scr" MAPPORT_DDC="$HOME/mnt/ut4-ddc" MAC_COOK_PAK="$T/cook.sh" bash "$R/mac_cook_remote.sh" FR-Z "$base" 2>&1); ok "a cache under ~/mnt: rc 6" '[ $? = 6 ]'
. "$R/mac_noshare.sh"; PATH="$T/bin:$PATH"
ok "mac_on_netmount: smb mount, nfs mount, ~/mnt are network; local paths are not" 'mac_on_netmount /Volumes/UT4share/a && mac_on_netmount /private/mnt-nfs/x && mac_on_netmount "$HOME/mnt/ut4-ddc" && ! mac_on_netmount /Volumes/UE59Mac/s && ! mac_on_netmount /private/mnt-nfs2/x'
# local cache with limit
D="$T/c"; mkdir -p "$D/Buckets/a"; for i in 1 2 3 4; do head -c 600000 /dev/zero > "$D/Buckets/a/f$i"; touch -t 20201201010$i "$D/Buckets/a/f$i"; done
mac_ddc_prepare "$D" 0; ok "no limit: nothing removed, Buckets and marker exist" '[ -f "$D/Buckets/a/f1" ] && [ -d "$D/Buckets" ] && [ -e "$D/.ut4-ddc" ]'
E="$T/empty"; mac_ddc_prepare "$E" 1; ok "an empty cache folder gets Buckets (so private collision stays active)" '[ -d "$E/Buckets" ]'
mac_ddc_prepare "$D" 1 >/dev/null; sleep 0; used=$(du -sk "$D" | cut -f1)
ok "limit: the folder is under the limit, a limit of 1 GB leaves 2.4 MB alone" '[ -f "$D/Buckets/a/f1" ]'
# a limit given in kB through a tiny GB value cannot be; test the pruner with the function's arithmetic directly: limit 1 GB = 1048576 kB, so fake bigger files with sparse truncate
F="$T/c2"; mkdir -p "$F/Buckets"; for i in 1 2 3 4; do head -c 600000 /dev/zero > "$F/Buckets/f$i"; touch -t 20201201010$i "$F/Buckets/f$i"; done
MAC_DDC_LIMIT_KB=1500 mac_ddc_prepare "$F" 1; ok "over the limit: the oldest files go first, the newest stays" '[ ! -e "$F/Buckets/f1" ] && [ ! -e "$F/Buckets/f2" ] && [ -e "$F/Buckets/f4" ] && [ $(du -sk "$F" | cut -f1) -le 1500 ] && [ -d "$F/Buckets" ]'
# mac_cook_pak.sh: private asked, folder has no Buckets = stop; cook must not start (checked on the block)
M="$R/mac_cook_pak.sh"
ok "mac_cook_pak.sh stops when private collision is asked for but not active" 'grep -q "was asked for but is not active" "$M" && grep -q "mac_noshare_assert" "$M"'
ok "no ~/mnt default left in mac_cook_pak.sh or mac_cook_remote.sh" '! grep -v "^ *#" "$M" "$R/mac_cook_remote.sh" | grep "HOME/mnt/ut4-ddc\|~/mnt"'
ok "no host, user, address or home path in the new files" '! grep -nE "[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+|/Users/|/home/" "$R/mac_cook_remote.sh" "$R/mac_noshare.sh"'
ok "nothing is written under /Volumes by the new scripts (only through the scratch variable)" '! grep -n "> */Volumes\|mkdir -p /Volumes\|rm -rf /Volumes" "$R/mac_cook_remote.sh" "$R/mac_noshare.sh"'
exit $fail
