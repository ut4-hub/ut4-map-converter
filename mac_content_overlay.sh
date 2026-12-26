#!/usr/bin/env bash
# mac_content_overlay.sh: sourced by mac_cook_pak.sh.  mac_overlay_apply <overlay dir> <scratch project Content dir>
# The Mac project tree is read-only and carries outdated stock files; the right ones lie in <overlay dir> (paths relative to Content, files.txt = the list, sums.txt = "<sha256>  <path>").
# For each overlay file the folders on its path in the scratch Content become real folders full of links (to the entries of the folder they stood for), the overlay file is linked in its place.
# Everything written lies under the scratch Content dir; nothing of the project tree or the overlay is changed.  Before the cook every overlay file, seen through the scratch Content,
# must have the checksum of sums.txt: returns 7 with a message (no cook) if not, or if a listed file is missing / has no checksum.  Bash 3.2 (macOS) safe.
_ov_realdir() {      # $1 = scratch Content, $2 = relative DIRECTORY path: every folder on it becomes a real folder
  local cur="$1" rest="$2" part next tgt e
  while [ -n "$rest" ]; do
    part=${rest%%/*}; if [ "$part" = "$rest" ]; then rest=""; else rest=${rest#*/}; fi
    [ -n "$part" ] || continue
    next="$cur/$part"
    if [ -L "$next" ]; then
      tgt=$(readlink "$next"); case "$tgt" in /*) ;; *) tgt="$cur/$tgt";; esac
      [ -d "$tgt" ] || { echo "overlay: $next is a link to something that is no folder ($tgt)" >&2; return 1; }
      rm "$next" && mkdir "$next" || return 1                       # the link only (no -r: nothing behind it is touched)
      for e in "$tgt"/* "$tgt"/.[!.]*; do [ -e "$e" ] || [ -L "$e" ] || continue; ln -s "$e" "$next/$(basename "$e")" || return 1; done
    elif [ ! -e "$next" ]; then mkdir "$next" || return 1
    elif [ ! -d "$next" ]; then echo "overlay: $next is a file, not a folder" >&2; return 1
    fi
    cur="$next"
  done
  return 0
}
mac_overlay_apply() {
  local OV="$1" C="$2" list rel dir exp got n=0 h f
  [ -d "$OV" ] && [ -d "$C" ] || { echo "overlay: no overlay folder $OV or no Content $C" >&2; return 7; }
  [ -s "$OV/sums.txt" ] || { echo "overlay: no sums.txt in $OV" >&2; return 7; }
  list="$OV/files.txt"; [ -s "$list" ] || list="$OV/sums.txt"
  while IFS= read -r rel || [ -n "$rel" ]; do
    [ -n "$rel" ] || continue
    case "$list" in */sums.txt) rel=${rel#*  };; esac
    case "$rel" in /*|../*|*/../*|..) echo "overlay: unsafe path $rel" >&2; return 7;; esac
    [ -f "$OV/$rel" ] || { echo "overlay: $rel is listed but missing in $OV" >&2; return 7; }
    dir=$(dirname "$rel"); [ "$dir" = . ] || _ov_realdir "$C" "$dir" || { echo "overlay: cannot make the folders for $rel" >&2; return 7; }
    if [ -L "$C/$rel" ] || [ -f "$C/$rel" ]; then rm -f "$C/$rel"; fi
    ln -s "$OV/$rel" "$C/$rel" || { echo "overlay: cannot link $rel" >&2; return 7; }
    n=$((n+1))
  done < "$list"
  [ $n -gt 0 ] || { echo "overlay: the list names no file" >&2; return 7; }
  while IFS= read -r line || [ -n "$line" ]; do
    [ -n "$line" ] || continue; h=${line%%  *}; f=${line#*  }
    grep -qxF -- "$f" <(sed 's/^[0-9a-fA-F]*  //' "$OV/sums.txt") || continue
    got=$(shasum -a 256 "$C/$f" 2>/dev/null | cut -c1-64)
    [ "$got" = "$h" ] || { echo "overlay: $f seen through the project has checksum ${got:-none}, sums.txt says $h" >&2; return 7; }
  done < "$OV/sums.txt"
  # every file of the list must have a checksum line (else it was not checked at all)
  while IFS= read -r rel || [ -n "$rel" ]; do
    [ -n "$rel" ] || continue; case "$list" in */sums.txt) continue;; esac
    grep -qF -- "  $rel" "$OV/sums.txt" || { echo "overlay: $rel has no line in sums.txt" >&2; return 7; }
  done < "$list"
  echo "CONTENT-OVERLAY OK $n files"
  return 0
}
