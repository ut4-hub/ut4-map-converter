# mac_stock_union.sh: sourced by mac_cook_pak.sh.  stock_union <stock dir> <project dir>: link every stock file the project dir lacks; files already there stay; only links are made, nothing is removed.
stock_union() {
  local s="$1" d="$2" e b
  for e in "$s"/*; do
    [ -e "$e" ] || continue; b=$(basename "$e")
    if [ -d "$e" ] && [ -d "$d/$b" ] && [ ! -L "$d/$b" ]; then stock_union "$e" "$d/$b" || return 1
    elif [ ! -e "$d/$b" ] && [ ! -L "$d/$b" ]; then ln -s "$e" "$d/$b" || return 1; fi
  done
  return 0
}
