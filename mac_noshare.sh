#!/usr/bin/env bash
# mac_noshare.sh: sourced by mac_cook_pak.sh and mac_cook_remote.sh.  The Mac cooks without any network share (an smb/nfs mount that hangs blocks even a "test -d").
#   mac_netmounts            the mount points of network file systems, from the output of mount(8) (reads no path, cannot block on a hung share)
#   mac_on_netmount <path>   0 if the path (as written, no stat, no symlink resolving) is below a network mount point or below $HOME/mnt
#   mac_noshare_assert <label> <path>   prints FATAL and returns 6 if it is
#   mac_ddc_prepare <dir> <max GB>      local cache: <dir>/Buckets exists (the private collision records need it), the folder stays under the limit (oldest files go first)
mac_netmounts() { mount 2>/dev/null | awk '/\((smbfs|nfs|afpfs|webdav|cifs|fuse\.sshfs|osxfuse|macfuse)[,)]/ { s=$0; sub(/^.* on /, "", s); sub(/ \(.*$/, "", s); print s }'; }
mac_on_netmount() {
  local p="$1" m; case "$p" in /*) ;; *) p="$PWD/$p";; esac
  case "$p/" in "${HOME:-/nonexistent}/mnt/"*) return 0;; esac
  while IFS= read -r m; do [ -n "$m" ] || continue; case "$p/" in "${m%/}/"*) return 0;; esac; done <<EOT
$(mac_netmounts)
EOT
  return 1
}
mac_noshare_assert() { if mac_on_netmount "$2"; then echo "FATAL: $1 ($2) is on a network share: the Mac cooks from local folders only"; return 6; fi; return 0; }
mac_ddc_prepare() {
  local d="$1" max="${2:-0}" kb lim over f
  mkdir -p "$d/Buckets" || return 1
  [ -e "$d/.ut4-ddc" ] || : > "$d/.ut4-ddc"
  [ "$max" -gt 0 ] 2>/dev/null || [ -n "${MAC_DDC_LIMIT_KB:-}" ] || return 0
  lim=$(( max * 1024 * 1024 )); [ -z "${MAC_DDC_LIMIT_KB:-}" ] || lim=$MAC_DDC_LIMIT_KB; kb=$(du -sk "$d" 2>/dev/null | cut -f1); [ "${kb:-0}" -gt "$lim" ] || return 0
  over=$(( kb - lim * 8 / 10 ))                      # go down to 80 % of the limit
  # oldest first (modification time); files only, symlinks are not followed
  if [ "$(uname)" = Darwin ]; then SF="-f"; SX='%m %z %N'; else SF="-c"; SX='%Y %s %n'; fi
  find "$d" -type f ! -name .ut4-ddc -exec stat $SF "$SX" {} + 2>/dev/null | sort -n | while IFS= read -r line; do
    [ "$over" -gt 0 ] || break; sz=${line#* }; f=${sz#* }; sz=${sz%% *}; rm -f -- "$f" && over=$(( over - (sz + 1023) / 1024 )); done
  return 0
}
