#!/usr/bin/env bash
# install_hooks.sh - installs the pre-push check (private_scan.py) into the SHARED hooks dir of this repository (git common dir: every worktree uses it).
# An existing pre-push hook (e.g. git-lfs) is kept as pre-push.chain and still runs after the check.  Run it again to update; --remove undoes it.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
HD="$(cd "$(git -C "$HERE" rev-parse --git-common-dir)" && pwd)/hooks"; mkdir -p "$HD"
if [ "${1:-}" = "--remove" ]; then
  if grep -q 'ut4-private-scan' "$HD/pre-push" 2>/dev/null; then rm -f "$HD/pre-push" "$HD/private_scan.py"; [ -f "$HD/pre-push.chain" ] && mv "$HD/pre-push.chain" "$HD/pre-push"; fi
  echo "removed the private-scan pre-push hook from $HD"; exit 0
fi
if [ -f "$HD/pre-push" ] && ! grep -q 'ut4-private-scan' "$HD/pre-push"; then mv "$HD/pre-push" "$HD/pre-push.chain"; fi
cp "$HERE/private_scan.py" "$HD/private_scan.py"
cat > "$HD/pre-push" <<'HOOK'
#!/bin/sh
# ut4-private-scan: refuses a push that carries private hosts/users/addresses/paths (files of the tip, added lines and messages of the pushed commits).
# `git push --no-verify` skips it; do not.  Installed by tools/batch59/regress/install_hooks.sh.
HD=$(cd "$(dirname "$0")" && pwd)
IN=$(cat)
printf '%s\n' "$IN" | python3 "$HD/private_scan.py" --pre-push || exit 1
if [ -x "$HD/pre-push.chain" ]; then printf '%s\n' "$IN" | "$HD/pre-push.chain" "$@" || exit $?; fi
exit 0
HOOK
chmod +x "$HD/pre-push" "$HD/private_scan.py"
echo "installed the pre-push check in $HD (chains: $([ -x "$HD/pre-push.chain" ] && echo pre-push.chain || echo none))"
