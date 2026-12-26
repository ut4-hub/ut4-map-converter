#!/usr/bin/env bash
# handoff_ok.sh <worker base dir> [<batch host ssh target> | local]
# Can a build on this host hand its level off?  Exit 0 = yes, else 1 with ONE line why.  lane.sh asks at its start and before every claim of a build lane (not a push lane: the Mac
# delivers those): a lane whose hand-off cannot arrive must not build (2026-12-26: a build host built 15 maps whose hand-off failed with "Permission denied", a buildwarn line nobody read).
# Same rule as handoff_once in batch59_remote_lib.sh: a writable local hand-off folder (MAPPORT_HANDOFF, default /mnt/ut4-ddc/handoff) or a share to push to
# (MAPPORT_HANDOFF_PUSH=user@host:/dir, default <batch host>:/mnt/ut4-ddc/handoff, MAPPORT_HANDOFF_SHARE overrides the path), which must be writable there.
BASE="${1:?base dir}"; BH="${2:-local}"
eval "$( ( set +u; [ -f "$BASE/mapport_host.env" ] && . "$BASE/mapport_host.env" >/dev/null 2>&1; printf 'LH=%q PUSH=%q SHARE=%q' "${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}" "${MAPPORT_HANDOFF_PUSH:-}" "${MAPPORT_HANDOFF_SHARE:-/mnt/ut4-ddc/handoff}" ) )"
if [ -z "$PUSH" ] && [ -d "$LH" ] && [ -w "$LH" ]; then echo "hand-off folder $LH is writable"; exit 0; fi
[ -n "$PUSH" ] || { if [ "$BH" = local ]; then PUSH="local:$SHARE"; else PUSH="$BH:$SHARE"; fi; }
host="${PUSH%%:*}"; dir="${PUSH#*:}"
if [ "$host" = local ]; then [ -d "$dir" ] && [ -w "$dir" ] && { echo "hand-off folder $dir is writable"; exit 0; }; echo "NO hand-off target: $dir is not a writable folder here and no push target is set"; exit 1; fi
if ssh -o BatchMode=yes -o ConnectTimeout=15 "$host" "[ -d '$dir' ] && [ -w '$dir' ]" 2>/dev/null; then echo "hand-off share $dir on the batch host is writable (pushed there)"; exit 0; fi
echo "NO hand-off target: $LH is not writable here and $dir on the batch host cannot be written (or the host cannot be reached)"; exit 1
