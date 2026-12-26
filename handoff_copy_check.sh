#!/usr/bin/env bash
# handoff_copy_check.sh <Map> <hand-off folder> <copy root>
# The copy a cook runs on (its project's Content/ folder) must be the hand-off: every Content/ line of <hand-off>/SHA256SUMS present in <copy root> with the same checksum.
# Exit 0 = equal (one line "OK ..."); 5 = REFUSE (one line says why, naming the map): no SUMS file, no Content/ line, the level itself or an existing BuiltData file not in the SUMS, a file missing
# or different in the copy.  Names are compared as text (FR-Heist+ has a plus sign).  The same rules as mac_cook_pak.sh; the Windows cook calls this, or handoff_copy_check.ps1.
M="${1:?map}"; HAND="${2:?hand-off folder}"; COPY="${3:?copy root (the folder that holds Content/)}"
sha() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -c1-64; else shasum -a 256 "$1" | cut -c1-64; fi; }
refuse() { echo "REFUSE $M: $*"; exit 5; }
[ -s "$HAND/SHA256SUMS" ] || refuse "no SHA256SUMS in the hand-off: cannot check the copy"
n=$(grep -cE '^[0-9a-f]{64}  Content/' "$HAND/SHA256SUMS"); [ "$n" -gt 0 ] || refuse "SHA256SUMS names no Content/ file (0 files checked)"
insums() { awk -v p="$1" 'length($1)==64 && substr($0,67)==p {f=1} END{exit f?0:1}' "$HAND/SHA256SUMS"; }
insums "Content/RecoveredMaps/$M.umap" || refuse "the level Content/RecoveredMaps/$M.umap is not in SHA256SUMS"
for bd in "$HAND"/Content/*/"${M}"_BuiltData.*; do [ -e "$bd" ] || continue; r="${bd#$HAND/}"; insums "$r" || refuse "$r is in the hand-off but not in SHA256SUMS"; done
bad=$(grep -E '^[0-9a-f]{64}  Content/' "$HAND/SHA256SUMS" | while read -r h f; do g="$COPY/$f"; [ -f "$g" ] && [ "$(sha "$g")" = "$h" ] || echo "$f"; done | head -n 5)
[ -z "$bad" ] || refuse "the copy differs from the hand-off (missing or other checksum): $(echo $bad | cut -c1-300)"
cf=$(python3 "$(dirname "$0")/case_fold.py" --sums "$HAND/SHA256SUMS" 2>&1 | tail -1); case "$cf" in "CASE-FOLD-CHECK FAIL"*) refuse "$cf";; esac
echo "OK $M: the copy equals the hand-off ($n files, sha256)"
