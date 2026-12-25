#!/usr/bin/env bash
# mapport_mounts.sh [--check]     (picknode-02; installed as /mnt/nvme/ut4/mapport-w/mapport_mounts.sh)
# The node2 build workers' view of the shared engine tree: a READ-ONLY bind mount of it plus five scratch
# overlays (see mapport_host.env there and HANDOFF-5.9.md "Worker on node2").  None of them survives a reboot.
# This (re)creates whatever is missing (sudo -n mount) and checks what the workers rely on; idempotent.
# Exit 0 = all there; non-zero with a message = a worker must not build.  --check only looks, mounts nothing.
# batch59_worker_remote.sh runs it at start and before every claim.
set -u
D="${MAPPORT_DATA:-/mnt/nvme/ut4/mapport-w}"; S=$D/ue59-scratch; U="${MAPPORT_UE_SHARED:-/mnt/nvme/ut4/ue59}"
CHECK=0; [ "${1:-}" = "--check" ] && CHECK=1
bad=0; say() { echo "mapport_mounts: $*" >&2; }
exec 8>"$S/.mounts.lock"; flock 8                     # two workers may start together
[ -d "$U/Engine" ] || { say "FAIL shared engine tree $U is not there"; exit 1; }
ro() { findmnt -rn -o OPTIONS --target "$D/ue59-ro" 2>/dev/null | tr , '\n' | grep -qx ro; }
if ! mountpoint -q "$D/ue59-ro"; then
  if [ $CHECK = 1 ]; then say "MISSING $D/ue59-ro (read-only bind of $U)"; bad=1
  else mkdir -p "$D/ue59-ro"; sudo -n mount --bind "$U" "$D/ue59-ro" && say "mounted $D/ue59-ro" || { say "FAIL mount --bind $U $D/ue59-ro"; bad=1; }; fi
fi
if mountpoint -q "$D/ue59-ro" && ! ro; then
  [ $CHECK = 1 ] || sudo -n mount -o remount,bind,ro "$D/ue59-ro"
  ro || { say "FAIL $D/ue59-ro is mounted but NOT read-only"; bad=1; }
fi
# ov <name> <dir below the engine tree>: overlay lower = the shared dir (never written), upper/work in ue59-scratch
ov() {
  local m="$S/$1Merged"
  mountpoint -q "$m" && return 0
  if [ $CHECK = 1 ]; then say "MISSING $m (overlay on $U/$2)"; bad=1; return 1; fi
  mkdir -p "$m" "$S/$1Upper" "$S/$1Work"
  sudo -n mount -t overlay overlay -o "lowerdir=$U/$2,upperdir=$S/$1Upper,workdir=$S/$1Work" "$m" && say "mounted $m" || { say "FAIL overlay $m on $U/$2"; bad=1; }
}
ov Int UnrealTournament/Intermediate
ov Bin Engine/Binaries/Linux
ov Prog Engine/Programs
ov Ddc UnrealTournament/DerivedDataCache
ov Udp Engine/Plugins/Messaging/UdpMessaging
# what the mounts must show: the engine, and the Lightmass files this host's tree lacks (kept in the upper dirs)
for f in "$D/ue59-ro/Engine/Build/Build.version" "$S/BinMerged/UnrealLightmass" "$S/BinMerged/libembree4.so.4" "$S/BinMerged/libtbb.so.12" \
         "$S/BinMerged/AgentInterface.dll" "$S/UdpMerged/UdpMessaging.uplugin" "$S/UdpMerged/Binaries/Linux/libUnrealLightmass-UdpMessaging.so"; do
  [ -e "$f" ] || { say "FAIL $f is not there"; bad=1; }
done
# the shared DDC / hand-off share (an fstab mount, not ours): without it the hand-off would land in a local dir
[ -z "${MAPPORT_DDC:-}" ] || timeout 20 test -f "$MAPPORT_DDC/.ut4-ddc" || { say "FAIL shared DDC $MAPPORT_DDC is not mounted (no .ut4-ddc)"; bad=1; }
exit $bad
