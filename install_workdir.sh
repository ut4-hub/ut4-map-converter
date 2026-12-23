#!/usr/bin/env bash
# The batch runs every leg from the work dir ($MAPPORT_WORK), not from the git
# checkout.  This copies the checkout's scripts there so the two never drift
# (the drift is how legs ended up living only on the build host).
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
. "$HERE/mapport_env.sh"
mkdir -p "$MAPPORT_WORK/gates" "$MAPPORT_WORK/dumper" "$MAPPORT_WORK/oracle"
cp "$HERE"/*.py "$HERE"/*.sh "$HERE"/class_registry.json "$HERE"/basepak-mac.list "$MAPPORT_WORK/"
cp "$HERE"/gates/* "$MAPPORT_WORK/gates/" 2>/dev/null || true
cp "$HERE"/oracle/* "$MAPPORT_WORK/oracle/" 2>/dev/null || true
for d in dumper audit/dumper; do
  [ -d "$MAPPORT_WORK/$d" ] || continue
  cmp -s "$HERE/dumper/Program.cs" "$MAPPORT_WORK/$d/Program.cs" || { cp "$HERE/dumper/Program.cs" "$MAPPORT_WORK/$d/Program.cs"; echo "updated $d/Program.cs (rebuilds on next dotnet run)"; }
done
echo "installed $(ls "$HERE"/*.py | wc -l) legs into $MAPPORT_WORK"
