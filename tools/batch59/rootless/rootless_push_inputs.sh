#!/usr/bin/env bash
# rootless_push_inputs.sh      run on the CONTROLLER (a machine with ssh to the worker and to the batch hosts).
# Puts into <worker base>/in/ what the worker cannot read from the NFS export, piped through this machine (the worker
# needs no ssh trust to any batch host).  All parameters from the environment; no addresses are stored anywhere:
#   W_SSH, W_BASE        worker (ssh target, base dir)
#   IMG_SSH, IMAGE       a host that has the editor image; image name      -> in/editor-image.tar  (skipped if loaded)
#   UP_SSH, UP_DIR       a host + its ue59-scratch dir with *Upper dirs    -> in/uppers/{Bin,Udp,Prog,Int,Ddc}/
#   LEGS_SSH, LEGS_BASE  the batch host + its mapport base dir             -> in/work-legs/ (live legs: top-level files of
#                        work-mapport that are not per-map files or logs, plus gates/ and oracle/*.py|sh), in/ut4-map-converter/
#   MAP (optional)       -> <base>/mapsrc-out/<Map>/ from LEGS_BASE/mapsrc-out/<Map>/
# Also writes <base>/in/legs.sha256 (sha256 of every pushed leg, computed on the batch host) for later comparison.
set -euo pipefail
: "${W_SSH:?}" "${W_BASE:?}"
ssh "$W_SSH" "mkdir -p '$W_BASE/in/uppers' '$W_BASE/in/work-legs' '$W_BASE/mapsrc-out'"
if [ -n "${IMG_SSH:-}" ] && ! ssh "$W_SSH" "docker image inspect '$IMAGE' >/dev/null 2>&1"; then
  ssh "$IMG_SSH" "docker save '$IMAGE'" | ssh "$W_SSH" "cat > '$W_BASE/in/editor-image.tar'"; echo "pushed image $IMAGE"
fi
if [ -n "${UP_SSH:-}" ]; then
  for n in Bin Udp Prog Int Ddc; do
    ssh "$UP_SSH" "cd '$UP_DIR/${n}Upper' 2>/dev/null && tar cf - ." | ssh "$W_SSH" "mkdir -p '$W_BASE/in/uppers/$n' && tar xf - -C '$W_BASE/in/uppers/$n'" || echo "no ${n}Upper"
  done; echo "pushed uppers"
fi
if [ -n "${LEGS_SSH:-}" ]; then
  LW="$LEGS_BASE/work-mapport"
  sel="cd '$LW' && { find . -maxdepth 1 -type f ! -name '*.log' ! -name '*.out' ! -name '*.pid' ! -name '*.queue*' ! -name 'install.log' -size -60M | grep -vE '^\./[A-Z]+-' ; find gates -type f; find oracle -maxdepth 1 -type f \( -name '*.py' -o -name '*.sh' \); } | sort"
  ssh "$LEGS_SSH" "$sel | (cd '$LW' && xargs -d '\n' sha256sum)" | ssh "$W_SSH" "cat > '$W_BASE/in/legs.sha256'"
  ssh "$LEGS_SSH" "$sel | tar cf - -C '$LW' -T -" | ssh "$W_SSH" "tar xf - -C '$W_BASE/in/work-legs'"
  ssh "$LEGS_SSH" "cat '$LW/install.log'" | ssh "$W_SSH" "cat > '$W_BASE/in/install.log.batchhost'"
  ssh "$LEGS_SSH" "cd '$LEGS_BASE' && tar cf - --exclude=.git ut4-map-converter && git -C ut4-map-converter rev-parse HEAD >&2 && git -C ut4-map-converter status --short >&2" 2> /tmp/.rl_clone_state.$$ | ssh "$W_SSH" "tar xf - -C '$W_BASE/in'"
  ssh "$W_SSH" "cat > '$W_BASE/in/clone.state'" < /tmp/.rl_clone_state.$$; rm -f /tmp/.rl_clone_state.$$
  echo "pushed legs + clone ($(ssh "$W_SSH" "wc -l < '$W_BASE/in/legs.sha256'") files)"
  if [ -n "${MAP:-}" ]; then
    ssh "$LEGS_SSH" "tar cf - -C '$LEGS_BASE/mapsrc-out' '$MAP'" | ssh "$W_SSH" "tar xf - -C '$W_BASE/mapsrc-out'"; echo "pushed mapsrc $MAP"
  fi
fi
