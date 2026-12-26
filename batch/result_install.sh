#!/usr/bin/env bash
# result_install.sh <Map> <from dir> <work dir> <installed pak>
# The gate result (and the loss list and guard report that belong to it) is made on the BUILDING host; the release tool reads it on the batch host.  <from dir> holds the copies
# fetched from the building host with <Map>-results.sha256 (sha256sum of the files, written there).  Installed into <work dir> only when
#   - the checksum list matches the fetched files,
#   - the result's pak_sha256 is that of the pak installed here (<installed pak>), and
#   - no result already there is for the same pak and newer (never over a result for another pak that is the one installed: that cannot happen, ours is only taken for the installed pak).
# A result for another pak is NOT installed (it stays in <from dir>).  Output: one line, "INSTALLED ..." (rc 0), "KEPT ..." (rc 0, nothing to do) or "REFUSED ..." (rc 1).
set -u
M="${1:?map}"; F="${2:?from dir}"; W="${3:?work dir}"; P="${4:?pak}"
J="$F/$M-blitz_gates.json"; [ -s "$J" ] || { echo "KEPT $M: no gate result came from the building host"; exit 0; }
[ -s "$F/$M-results.sha256" ] && ( cd "$F" && sha256sum -c --quiet "$M-results.sha256" >/dev/null 2>&1 ) || { echo "REFUSED $M: the checksum list of the fetched results does not match (or is missing)"; exit 1; }
[ -f "$P" ] || { echo "REFUSED $M: the installed pak $P is not here"; exit 1; }
PS=$(sha256sum "$P" | cut -c1-64)
RS=$(python3 -I -c 'import json,sys; print(str(json.load(open(sys.argv[1])).get("pak_sha256") or "").strip())' "$J" 2>/dev/null)
[ -n "$RS" ] || { echo "REFUSED $M: the gate result names no pak_sha256"; exit 1; }
[ "$RS" = "$PS" ] || { echo "REFUSED $M: the gate result is for pak ${RS:0:12}, the installed pak is ${PS:0:12}: not installed"; exit 1; }
D="$W/$M-blitz_gates.json"
if [ -s "$D" ]; then
  OS=$(python3 -I -c 'import json,sys; print(str(json.load(open(sys.argv[1])).get("pak_sha256") or "").strip())' "$D" 2>/dev/null)
  if [ "$OS" = "$PS" ] && [ "$D" -nt "$J" ]; then echo "KEPT $M: the result here is for the same pak and newer"; exit 0; fi
fi
for f in "$M-blitz_gates.json" "$M-loss-ok.txt" "${M}_collguard_Linux.txt"; do
  [ -s "$F/$f" ] || continue
  cp -p "$F/$f" "$W/$f.new.$$" && mv -f "$W/$f.new.$$" "$W/$f" || { echo "REFUSED $M: could not install $f"; exit 1; }
done
echo "INSTALLED $M: gate result for pak ${PS:0:12} (checksums checked)"
