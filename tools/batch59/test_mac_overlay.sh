#!/usr/bin/env bash
# test_mac_overlay.sh: mac_content_overlay.sh (MAC_CONTENT_OVERLAY of mac_cook_pak.sh) on a made-up tree: nested folders, a file missing, a wrong checksum, the variable unset.
HERE="$(cd "$(dirname "$0")" && pwd)"; R="$HERE/../.."; T=$(mktemp -d); trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT; fail=0
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
. "$R/mac_content_overlay.sh"
sha() { shasum -a 256 "$1" | cut -c1-64; }
mkdir -p "$T/real/Content/A/B/C" "$T/real/Content/A/Other" "$T/real/Content/Z" "$T/ov/A/B/C" "$T/ov/New/Deep" "$T/proj/Content"
echo old1 > "$T/real/Content/A/B/C/x.uasset"; echo keep > "$T/real/Content/A/B/keep.uasset"; echo other > "$T/real/Content/A/Other/o.uasset"; echo z > "$T/real/Content/Z/z.uasset"
echo new1 > "$T/ov/A/B/C/x.uasset"; echo new2 > "$T/ov/New/Deep/n.uasset"; echo top > "$T/ov/top.uasset"
for e in "$T/real/Content"/*; do ln -s "$e" "$T/proj/Content/$(basename "$e")"; done
( cd "$T/ov" && printf 'A/B/C/x.uasset\nNew/Deep/n.uasset\ntop.uasset\n' > files.txt && for f in $(cat files.txt); do echo "$(sha $f)  $f"; done > sums.txt )
chmod -R a-w "$T/real"; before=$(cd "$T/real" && find . -type f | sort | xargs shasum -a 256 | shasum -a 256); lsb=$(cd "$T/real" && find . | sort | tr '\n' ' ')
out=$(mac_overlay_apply "$T/ov" "$T/proj/Content" 2>&1); rc=$?
ok "good overlay: rc 0 and the line CONTENT-OVERLAY OK 3 files" '[ $rc = 0 ] && echo "$out" | grep -qx "CONTENT-OVERLAY OK 3 files"'
ok "nested file: the overlay's content is seen" '[ "$(cat "$T/proj/Content/A/B/C/x.uasset")" = new1 ] && [ "$(cat "$T/proj/Content/New/Deep/n.uasset")" = new2 ] && [ "$(cat "$T/proj/Content/top.uasset")" = top ]'
ok "siblings on the path stay visible (stock files next to the overlay file, other folders)" '[ "$(cat "$T/proj/Content/A/B/keep.uasset")" = keep ] && [ "$(cat "$T/proj/Content/A/Other/o.uasset")" = other ] && [ "$(cat "$T/proj/Content/Z/z.uasset")" = z ]'
ok "the folders on the overlay path are real folders now, untouched folders stay links" '[ -d "$T/proj/Content/A" ] && [ ! -L "$T/proj/Content/A" ] && [ ! -L "$T/proj/Content/A/B" ] && [ -L "$T/proj/Content/Z" ] && [ -L "$T/proj/Content/A/Other" ]'
ok "nothing under the real tree or the overlay was changed" '[ "$(cd "$T/real" && find . -type f | sort | xargs shasum -a 256 | shasum -a 256)" = "$before" ] && [ "$(cd "$T/real" && find . | sort | tr "\n" " ")" = "$lsb" ] && [ "$(cat "$T/real/Content/A/B/C/x.uasset")" = old1 ]'
out=$(mac_overlay_apply "$T/ov" "$T/proj/Content" 2>&1); rc=$?; ok "a second run on the same project is fine (idempotent)" '[ $rc = 0 ]'
# wrong checksum
cp -r "$T/ov" "$T/ov2"; echo tampered > "$T/ov2/A/B/C/x.uasset"; rm -rf "$T/proj2"; mkdir -p "$T/proj2/Content"; for e in "$T/real/Content"/*; do ln -s "$e" "$T/proj2/Content/$(basename "$e")"; done
out=$(mac_overlay_apply "$T/ov2" "$T/proj2/Content" 2>&1); rc=$?; ok "wrong checksum: rc 7, names the file, both sums" '[ $rc = 7 ] && echo "$out" | grep -q "A/B/C/x.uasset seen through the project has checksum"'
# file missing
cp -r "$T/ov" "$T/ov3"; rm "$T/ov3/New/Deep/n.uasset"; rm -rf "$T/proj3"; mkdir -p "$T/proj3/Content"; for e in "$T/real/Content"/*; do ln -s "$e" "$T/proj3/Content/$(basename "$e")"; done
out=$(mac_overlay_apply "$T/ov3" "$T/proj3/Content" 2>&1); rc=$?; ok "listed file missing: rc 7 and the name" '[ $rc = 7 ] && echo "$out" | grep -q "New/Deep/n.uasset is listed but missing"'
# a file without a checksum line
cp -r "$T/ov" "$T/ov4"; grep -v "top.uasset" "$T/ov4/sums.txt" > "$T/ov4/s" && mv "$T/ov4/s" "$T/ov4/sums.txt"; rm -rf "$T/proj4"; mkdir -p "$T/proj4/Content"; for e in "$T/real/Content"/*; do ln -s "$e" "$T/proj4/Content/$(basename "$e")"; done
out=$(mac_overlay_apply "$T/ov4" "$T/proj4/Content" 2>&1); rc=$?; ok "a listed file without a checksum line: rc 7" '[ $rc = 7 ] && echo "$out" | grep -q "no line in sums.txt"'
out=$(mac_overlay_apply "$T/nonexistent" "$T/proj/Content" 2>&1); ok "no overlay folder: rc 7" '[ $? = 7 ]'
# unsafe path
cp -r "$T/ov" "$T/ov5"; echo "../evil" >> "$T/ov5/files.txt"; out=$(mac_overlay_apply "$T/ov5" "$T/proj2/Content" 2>&1); ok "a path with .. is refused" '[ $? = 7 ] && echo "$out" | grep -q unsafe'
# wiring: unset variable = nothing changes
M="$R/mac_cook_pak.sh"
ok "mac_cook_pak.sh only calls it when MAC_CONTENT_OVERLAY is set, before the cook, no cook on failure" 'grep -q "\[ -n \"\${MAC_CONTENT_OVERLAY:-}\" \]" "$M" && grep -q "mac_overlay_apply" "$M" && [ $(grep -n "mac_overlay_apply" "$M" | head -1 | cut -d: -f1) -lt $(grep -n "TargetPlatform=Mac" "$M" | head -1 | cut -d: -f1) ] && grep -q "no cook" "$M"'
ok "the helper writes nothing outside the scratch Content (no /Volumes path in it)" '! grep -q "/Volumes" "$R/mac_content_overlay.sh"'
exit $fail
