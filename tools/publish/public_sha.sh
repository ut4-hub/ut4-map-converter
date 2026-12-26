#!/bin/bash
# Prints the sha256 of the PUBLIC pak of a map, read from the release's file list.
# usage: public_sha.sh <Map>... [--rel maps-linux-v2]   |   public_sha.sh --all
# exit 1 if any named map is not public. Never use recovered/ or ready/ for "public".
set -u
REL=maps-linux-v2; ALL=0; M=()
while [ $# -gt 0 ]; do case "$1" in --rel) REL=$2; shift 2;; --all) ALL=1; shift;; *) M+=("$1"); shift;; esac; done
[ $ALL = 1 ] || [ ${#M[@]} -gt 0 ] || { echo "usage: $0 <Map>... | --all [--rel TAG]" >&2; exit 2; }
R=$(/usr/bin/grep -m1 -oE 'R=[^ ;]+' "$HOME/ut4-publish/pull-map.sh" | cut -d= -f2 | tr -d '"')
L=$(gh release view "$REL" -R "$R" --json assets -q '.assets[] | select(.name|endswith(".pak")) | .name+"\t"+(.digest//"NO-DIGEST")') || { echo "cannot read release $REL" >&2; exit 3; }
L=$(printf '%s\n' "$L" | /usr/bin/sed -E 's/(-Recovered)?-(LinuxNoEditor|WindowsNoEditor|MacNoEditor)\.pak//; s/sha256://')
# an empty or short list is a failed read, never "not public" (three wrong NOT-PUBLIC answers on 2026-12-26)
N=$(printf '%s\n' "$L" | grep -c .); [ "$REL" != maps-linux-v2 ] || [ "$N" -ge 50 ] || { echo "ERROR: only $N paks read from $REL of '$R': list incomplete, NO answer" >&2; exit 3; }
for m in ${M[@]+"${M[@]}"}; do case "$m" in *.pak|*/*) echo "ERROR: '$m' is not a map name" >&2; exit 2;; esac
  # a bare name never matches the list and looked like "not public" (Loh-IV, HornWood04, 2026-12-26)
  case "$m" in [A-Z]*-*) [ -z "$(printf '%s\n' "$L" | awk -F'\t' -v m="-$m" 'index($1,m)&&substr($1,length($1)-length(m)+1)==m')" ] || { echo "ERROR: '$m' lacks its prefix (FR-, CTF-, DM- ...): NO answer" >&2; exit 2; };; *) echo "ERROR: '$m' lacks its prefix (FR-, CTF-, DM- ...): NO answer" >&2; exit 2;; esac; done
[ $ALL = 1 ] && { printf '%s\n' "$L"; exit 0; }
rc=0
for m in "${M[@]}"; do l=$(printf '%s\n' "$L" | awk -F'\t' -v m="$m" '$1==m'); if [ -n "$l" ]; then printf '%s\n' "$l"; else printf '%s\tNOT-PUBLIC (of %s paks read)\n' "$m" "$N"; rc=1; fi; done
exit $rc
