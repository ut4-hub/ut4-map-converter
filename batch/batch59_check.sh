#!/usr/bin/env bash
# batch59_check.sh <build host user@ip> <build host mapport dir> <client dir> <previews dir>   (runs on the client-check host)
# Client-check loop of the 5.9 batch: for every map the build workers queued,
# fetch the Linux pak + viewpoints, run ut4view by full package path against
# the 5.9 client (with the catalog preview in the report), and rewrite the
# map's ready record on the build host:
#   ready    map loaded, 0 missing packages, 0 unbuilt light interactions, verdict PASS, not too dark
#            (in-map shots only - overview and spectator-camera shots are left out: mean near-black
#            share <= DARK_MEAN=0.10, at most one shot > DARK_SHOT=0.40, none > DARK_MAX_SHOT=0.60), no build-time finding
#   pending  loaded but verdict WARN (needs a look)  -- reason says why
#   failed   did not load / crashed / missing packages / unbuilt lighting (unless claims/<Map>/acceptunbuilt gives a reason)
# Stop: touch ./CHECK_STOP in the working directory.
# SEVERAL LOOPS MAY SHARE THE QUEUE (one per GPU host).  A map is checked by exactly one of them: before a queue entry is
# processed the loop claims it on the build host (mkdir batch59/checkclaims/<Map>, taken under a flock; the dir holds
# "owner" = label, pid, start time, and the queue entry's mtime), an entry claimed by another loop is skipped, and the
# claim goes when the queue entry goes.  A claim is taken over only when it is older than CLAIM_STALE_S (default 3600 s,
# longer than the longest possible check: two tries of the 900 s wall limit) or when its owner is this loop's own dead
# predecessor (same label, pid not running here).  A map queued again WHILE it is being checked stays queued.
# Env: CHECK_LABEL (default: hostname) names this loop in the claim, the 12th results column and the record note;
#      BH_LOCAL=1 when this loop runs ON the build host (no ssh to itself); CHECK_PAUSE_LOCK=<file>: take no new map
#      while somebody holds a flock on that file (the Lightmass bake lock on a build host);
#      SCORECHECK=1 (default) bot match for FR-/CTF-/DM- maps after a passed check, 0 = off, all = every map,
#      defer = not on this loop's GPU: a map that passed stays pending "awaiting the bot match" and is queued in
#      batch59/scoreq for the loops with SCORECHECK=1|all, which take it when the check queue is empty (see the
#      "bot match" block below); SCORECHECK_HOLD=0 (default) = REPORT-ONLY: the bot-match verdict goes into the record
#      note ("bot match: OK captures=N | OK route=yes | FAIL <reason> | NOTJUDGED <why>"), results column 14 and
#      batch59/botmatch/<Map> on the build host, and never holds a map - with SCORECHECK=defer the map goes ready on its
#      check verdict and the loop that plays the match adds the result to the record afterwards (score_note.py);
#      SCORECHECK_HOLD=1 = holding (a FAIL / no verdict keeps the map pending); IDLE_PREF=1 (default): a loop whose host already runs a UT client container waits
#      20-40 s before it claims, so a loop on an idle GPU takes the map first.
set -uo pipefail
BH="$1"; BD="$2"; C="$3"; PREV="${4:-}"; HERE="$(cd "$(dirname "$0")" && pwd)"; OUT="$PWD"
# packages the BASE pak itself lacks and the release gate (ut4-install tests/client/check-map-paks.sh) allowlists too:
# an editor-only modeling-tools plugin material behind the engine's debug-line material; no visible effect in game
KNOWN_GAPS="${KNOWN_GAPS:-/MeshModelingToolsetExp/Materials/GetDisplacementVectorForDepthBias}"
LABEL="${CHECK_LABEL:-$(hostname)}"; CL="$BD/work-mapport/batch59/checkclaims"
# bot-match decision functions (score_wanted / score_retry / score_decide); without the file no map gets a bot match
if [ -f "$HERE/batch59_notjudged.sh" ]; then . "$HERE/batch59_notjudged.sh"; else notjudged_kind() { :; }; fi
if [ -f "$HERE/batch59_score_decide.sh" ]; then . "$HERE/batch59_score_decide.sh"; else score_wanted() { return 1; }; score_deferred() { return 1; }; fi
# the build host: over ssh, or this host itself (BH_LOCAL=1).  bh "<command>" runs it there without stdin; BHP prefixes a path for rsync/scp
if [ "${BH_LOCAL:-0}" = 1 ]; then bh() { bash -c "$1" < /dev/null; }; BHP=""; else bh() { ssh -n "$BH" "$1"; }; BHP="$BH:"; fi
Q0="$BD/work-mapport/batch59/checkq"; QS="$BD/work-mapport/batch59/scoreq"; Q="$Q0"; RES="$OUT/results.tsv"; [ -f "$RES" ] || printf 'map\tverdict\tloaded\tmissing\tunbuilt\tdark_max\tdark_mean\tstatus\tchecked_utc\n' > "$RES"
# The client under test is the PUBLISHED one (what players get), kept current: CLIENT_SYNC_CMD (the installer's sync
# against the client dir) runs between checks when the last sync is older than CLIENT_SYNC_S; every result line and
# record note carries the client's hash (sha256 of its executable, 12 hex), so a verdict names the build it judged.
client_hash() { f=$(find "$C/UnrealTournament/Binaries/Linux" -maxdepth 1 -type f -size +1M 2>/dev/null | sort | head -1); x=$([ -n "$f" ] && sha256sum "$f" | cut -c1-12 || echo unknown); mf="$C/../.installed-manifest.tsv"; [ -f "$mf" ] && echo "exe:$x/manifest:$(sha256sum "$mf" | cut -c1-12)" || echo "exe:$x"; }
client_sync() {
  [ -n "${CLIENT_SYNC_CMD:-}" ] || return 0
  now=$(date +%s); last=$(cat "$OUT/.client_sync" 2>/dev/null || echo 0)
  [ $((now - last)) -ge "${CLIENT_SYNC_S:-3600}" ] || return 0
  before=$(client_hash)
  if bash -c "$CLIENT_SYNC_CMD" > "$OUT/client_sync.log" 2>&1 < /dev/null; then echo "$now" > "$OUT/.client_sync"; else echo "$(date -u +%FT%TZ) client sync FAILED (see client_sync.log); checking with the client as it is" >> "$OUT/client_sync.history"; fi
  after=$(client_hash); [ "$before" = "$after" ] || echo "$(date -u +%FT%TZ) client $before -> $after" >> "$OUT/client_sync.history"
}
# qclaim: the command that, ON the build host, claims the next queue entry nobody holds (no public version first, then oldest) and prints "<Map>\t<entry mtime>"
# (nothing when the queue is empty or everything in it is claimed).  All claiming runs under one flock there, so two loops
# never take the same entry; the mkdir is what an observer sees.  $1 = pids of this label's loops alive on this host.
qclaim() { cat <<EOF
mkdir -p $CL && cd $Q 2>/dev/null || exit 0
exec 8>$CL/.lock; flock 8; now=\$(date +%s)
# maps without a public version first, then the rest, each oldest first (release list of auto/unpublished.py; without the list plain age)
P=$BD/work-mapport/batch59/auto/release/linux.tsv; pub=" \$(sed -n 's/-Recovered-LinuxNoEditor[.]pak.*//p' "\$P" 2>/dev/null | tr '\n' ' ')"
# the maps named in p3first.list come first in the list's order, then the rest as before; the CTF maps (name CTF-*) only after every other entry (Blitz first, 2026-12-26)
{ { grep -v '^#' $BD/work-mapport/batch59/auto/p3first.list 2>/dev/null | while IFS= read -r m; do [ -f "\$m" ] && echo "\$m"; done; ls -tr | while IFS= read -r m; do case "\$pub" in *" \$m "*) ;; *) echo "\$m";; esac; done; ls -tr | while IFS= read -r m; do case "\$pub" in *" \$m "*) echo "\$m";; esac; done; } | awk '!s[\$0]++' > $CL/.order.\$\$; grep -v '^CTF-' $CL/.order.\$\$; grep '^CTF-' $CL/.order.\$\$; rm -f $CL/.order.\$\$; } | while IFS= read -r m; do
  c=$CL/\$m; [ -f "\$m" ] || continue
  # a map with a build queue row (queued, running or blocked: a rebuild or repair is coming, the pak is about to change) gets no look here, unless a reviewer named it in p3first.list
  if grep -v '^#' $BD/work-mapport/batch59/auto/build.queue 2>/dev/null | awk -F'\t' -v m="\$m" '\$3==m{f=1} END{exit !f}' && ! grep -qxF -- "\$m" $BD/work-mapport/batch59/auto/p3first.list 2>/dev/null; then continue; fi
  # a map whose client memory runs away (claims/<Map>/noclient, or a hold that says "client memory") gets no client from this loop until the file is gone: it would only be killed by the cap again
  if [ -f $BD/work-mapport/batch59/claims/\$m/noclient ] || grep -qi 'client memory' $BD/work-mapport/batch59/claims/\$m/hold 2>/dev/null; then continue; fi
  if [ -d "\$c" ]; then
    { read -r ol op ot _ < "\$c/owner"; } 2>/dev/null || { ol=; op=; ot=\$(stat -c %Y "\$c"); }
    why=""
    [ \$((now - \${ot:-0})) -gt ${CLAIM_STALE_S:-3600} ] && why="older than ${CLAIM_STALE_S:-3600} s"
    [ "\$ol" = "$LABEL" ] && case " $1 " in *" \$op "*) ;; *) why="its owner (this label, pid \$op) is gone";; esac
    [ -n "\$why" ] || continue
    echo "\$(date -u +%FT%TZ) $LABEL pid $$ takes over the claim of \$m (\$ol pid \$op since \$ot): \$why" >> $CL/takeover.log
    rm -rf "\$c"
  fi
  mkdir "\$c" 2>/dev/null || continue
  qm=\$(stat -c %y "\$m"); echo "$LABEL $$ \$now \$qm" > "\$c/owner"; printf '%s\t%s\n' "\$m" "\$qm"; break
done
EOF
}
# qdrop: the command that drops the queue entry of $M unless it was queued again since the claim; qrel: drops this loop's claim
qdrop() { echo "[ \"\$(stat -c %y $Q/$M 2>/dev/null)\" = \"$QM\" ] && rm -f $Q/$M"; }
qrel() { echo "{ read -r ol op _ < $CL/$M/owner; } 2>/dev/null; [ \"\$ol \$op\" = \"$LABEL $$\" ] && rm -rf $CL/$M; true"; }
# recinfo: the command that, ON the build host, prints "<Linux pak file name>\t<origin>\t<map dir holding mapsrc/>" of $M.
# The pak stem is the map's own: batch maps pack as <Map>-Recovered-LinuxNoEditor.pak, maps built from found source
# (origin upgrade-5.8 / mapsrc-src: FR-Fort5, CTF-EyeofRa58, CTF-Castle, DM-*) as <Map>-LinuxNoEditor.pak.  Taken from the
# record's paks.linux.path when that file exists, else whichever of the two exists (Recovered first); origin and mapsrc
# dir are the record's, so a re-check does not rewrite a found-source record as a batch one.  Never an empty field.
recinfo() { cat <<EOF
python3 - "$M" "$BD" <<'PY'
import json, os, re, sys
M, BD = sys.argv[1], sys.argv[2]; pd = os.path.join(BD, "recovered", M, "paks")
try: j = json.load(open(os.path.join(BD, "work-mapport", "ready", M + ".json")))
except Exception: j = {}
cand = [os.path.basename(((j.get("paks") or {}).get("linux") or {}).get("path") or ""), M + "-Recovered-LinuxNoEditor.pak", M + "-LinuxNoEditor.pak"]
ok = [c for c in cand if c in (cand[1], cand[2]) and os.path.isfile(os.path.join(pd, c))]
o = j.get("origin") or "mapsrc"; o = o if re.fullmatch(r"[A-Za-z0-9._-]+", o) else "mapsrc"
ms = j.get("mapsrc") or ""; ms = os.path.dirname(ms) if ms.endswith("/mapsrc") and os.path.isdir(ms) else os.path.join(BD, "mapsrc-out", M)
print("%s\\t%s\\t%s" % (ok[0] if ok else cand[1], o, ms))
PY
EOF
}
# bhin "<command>": the same as bh, but with this call's stdin passed on (a script fed to `python3 -` on the build host)
if [ "${BH_LOCAL:-0}" = 1 ]; then bhin() { bash -c "$1"; }; else bhin() { ssh "$BH" "$1"; }; fi
# score_row <gate line>: the results-row field: the line cut to 300 characters, its memory figures kept when the cut loses them
score_row() { local a m; a=$(printf '%s' "${1:--}" | sed 's/ run=.*//' | cut -c1-300); m=$(printf '%s' "$1" | grep -oE "mem_peak_mb=[^ ]+ mem_end_mb=[^ ]+"); case "$a" in *"${m:-$a}"*) printf '%s' "$a";; *) printf '%s | %s' "$a" "$m";; esac; }
# score_run: the bot match of $M (pak $PWD/$PAKF) with its re-run rules (batch59_score_decide.sh score_again: a run
# without a verdict or a FAIL under GPU overlap once more; "attackers never leave their start" / "nobody moves" once
# more; a Flag Run match that started before the flag existed ("NOTJUDGED flag-late") once more over two rounds;
# and when a stuck match REPEATS the verdict says so and a line goes to batch59/score_alerts.tsv on the build host:
# utc, map, loop, pak sha256 (12), verdict, run dir).  Sets scline = the gate line the decision is taken on.
score_run() {
  local t=0 l stuckn=0 xenv=""; scline=""
  while :; do
    t=$((t+1))
    # shellcheck disable=SC2086  # xenv = "NAME=value ..." of score_env (a two-round match after a flag-late run)
    l=$(SCORE_GATE_WAIT_S="${SCORE_GATE_WAIT_S:-300}" SCORE_DOCKER_ARGS="${SCORE_DOCKER_ARGS:-${UT4VIEW_DOCKER_ARGS:-}}" env $xenv bash "$HERE/batch59_score_check.sh" "$M" "$PWD/$PAKF" "$C" "$PWD/score" 2>> score.detail | tail -1 | tr -d "'" | cut -c1-1200)
    echo "$l" >> score.line; scline="$l"; score_stuck "$l" && stuckn=$((stuckn+1)); xenv=$(score_env "$l")
    score_again "$t" "$stuckn" "$l" || break
  done
  scline=$(score_final "$scline" "$stuckn"); rm -rf score/*/saved 2>/dev/null
  if score_alert "$scline"; then bh "printf '%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n' '$(date -u +%FT%TZ)' '$M' '$LABEL' '$(sha256sum "$PAKF" | cut -c1-12)' '$(score_short "$scline")' '$(hostname):$(printf '%s' "$scline" | sed -n 's/.* run=//p')' >> $BD/work-mapport/batch59/score_alerts.tsv"; fi
}
# botnote "<text>" [--file-only]: the bot-match result of $M's fetched pak to the build host (score_note.py there:
# batch59/botmatch/<Map>, and - without --file-only - the note of the map's READY record, nothing else of it)
botnote() { bhin "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 - '$M' '$LABEL' '$(sha256sum "$PAKF" | cut -d' ' -f1)' '$(printf '%s' "$1" | tr -d "'")' ${2:-}" < "$HERE/score_note.py" 2>&1 | tail -1; }
# is somebody holding a flock on file $1 (this host)?  read from /proc/locks, the lock itself is not touched
lock_held() { read -r d i <<<"$(stat -c '%D %i' "$1" 2>/dev/null)"; [ -n "${i:-}" ] || return 1; d=$((16#$d)); grep -q "FLOCK.* $(printf '%02x:%02x' $((d >> 8)) $((d & 255))):$i " /proc/locks 2>/dev/null; }
while [ ! -f "$OUT/CHECK_STOP" ]; do
  # the queue's priority list (named maps first) for the client lock queue of this host (client_queue.sh reads <lock>.first); a failed copy keeps the old list
  { bh "cat $BD/work-mapport/batch59/auto/p3first.list 2>/dev/null" > "${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}.first.new" && mv -f "${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}.first.new" "${UT4_CLIENT_LOCK:-/tmp/ut4-client.lock}.first"; } 2>/dev/null || true
  client_sync; CH=$(client_hash)
  # no client start unless its cap plus CHECK_KEEP_G (6) GB of memory are available (builds and other clients run beside it); CHECK_MEMAVAIL_G is the test hook
  _cg=$(printf '%s' "${UT4VIEW_DOCKER_ARGS-}" | sed -n 's/.*--memory[ =]\([0-9]*\)g.*/\1/p'); _av="${CHECK_MEMAVAIL_G:-$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo 2>/dev/null || echo 99)}"
  if [ "$_av" -lt $(( ${_cg:-12} + ${CHECK_KEEP_G:-6} )) ]; then echo "[check] only ${_av} GB available, the client cap needs ${_cg:-12}+${CHECK_KEEP_G:-6}: waiting"; sleep 60; continue; fi
  if [ -n "${CHECK_PAUSE_LOCK:-}" ] && lock_held "$CHECK_PAUSE_LOCK"; then sleep 30; continue; fi
  # idle preference: the loop that holds a map's claim also runs its bot match, which doubles the client time per map;
  # a loop that sees another UT client container on its OWN host (a tester's run, another loop's) lets the other loops
  # claim first by waiting a short random time.  No cross-host coordination beyond the claim itself.
  if [ "${IDLE_PREF:-1}" = 1 ] && docker ps --format '{{.Names}}' 2>/dev/null | grep -qE '^ut4(view|ct)-'; then sleep $((20 + RANDOM % 21)); fi
  Q="$Q0"; IFS=$'\t' read -r M QM <<<"$(bh "$(qclaim "$(pgrep -f "bash batch59_chec[k].sh" | tr '\n' ' ')")" | head -1)"
  # nothing in the check queue: a loop that runs bot matches (SCORECHECK 1|all) takes a map another loop passed and
  # deferred (batch59/scoreq, same claim logic); it gets the full check again here, then its bot match
  if [ -z "$M" ] && case "${SCORECHECK:-1}" in 0|defer) false;; esac; then
    Q="$QS"; IFS=$'\t' read -r M QM <<<"$(bh "$(qclaim "$(pgrep -f "bash batch59_chec[k].sh" | tr '\n' ' ')")" | head -1)"
  fi
  if [ -z "$M" ]; then sleep "${CHECK_IDLE_S:-60}"; continue; fi
  # one check per request: this loop's own last row of the map is newer than the queue entry (a request, a new pak, a rebuild touches the entry later): the entry is a duplicate (a look repeated 3 min after its PASS, 2026-12-26)
  _lr=$(awk -F'\t' -v m="$M" '$1==m && $2!="botmatch" {t=$9} END{print t}' "$RES" 2>/dev/null); _ls=$(date -u -d "${_lr:-1970-01-01T00:00:00Z}" +%s 2>/dev/null || echo 0); _qs=$(bh "stat -c %Y $Q/$M 2>/dev/null" | head -1)
  if [ "${CHECK_DEDUP:-1}" = 1 ] && [ "$Q" = "$Q0" ] && [ "${_ls:-0}" -gt 0 ] && [ "${_qs:-9999999999}" -le "$_ls" ]; then echo "[check] $M: the queue entry is older than this loop's last result ($_lr): dropped as a duplicate"; bh "$(qdrop); $(qrel)"; cd "$OUT"; continue; fi
  # the two loop steps for this pak with no agent alive (collision row + gate rerun, auto/loop_steps.sh): detached, time-limited, one at a time, a failure never reaches this loop; LOOP_STEPS=0 switches it off
  [ "${LOOP_STEPS:-1}" = 1 ] && [ -f "$HERE/auto/loop_steps.sh" ] && { ( cd "$OUT" && nohup setsid bash "$HERE/auto/loop_steps.sh" "$M" "$BH" "$BD" "${BH_LOCAL:-0}" >> "$OUT/loop_steps.log" 2>&1 < /dev/null & ) 2>/dev/null; true; }
  mkdir -p "$OUT/$M"; cd "$OUT/$M"
  IFS=$'\t' read -r PAKF RORIGIN RMAPSRC <<<"$(bh "$(recinfo)" | head -1)"
  PAKF=${PAKF:-$M-Recovered-LinuxNoEditor.pak}; RORIGIN=${RORIGIN:-mapsrc}; RMAPSRC=${RMAPSRC:-$BD/mapsrc-out/$M}
  rsync -a "$BHP$BD/recovered/$M/paks/$PAKF" . && scp -q "$BHP$BD/recovered/$M/viewpoints.json" . || { bh "$(qdrop); $(qrel)"; cd "$OUT"; continue; }
  # REPORT-ONLY (SCORECHECK_HOLD=0, the default) and the entry comes from batch59/scoreq: the map already went ready (or
  # not) on the other loop's check verdict; this loop only plays the bot match and adds its result to the record's note
  # (score_note.py: status, holds, acceptances and the other notes stay as they are).  No second check, no record call.
  if [ "$Q" = "$QS" ] && [ "${SCORECHECK_HOLD:-0}" != 1 ]; then
    if [ -f "$HERE/batch59_score_check.sh" ] && [ -f "$HERE/score_note.py" ]; then
      score_run
      asc=$(bh "head -1 $BD/work-mapport/batch59/claims/$M/acceptscore 2>/dev/null" | tr -d "'" | cut -c1-160)
      IFS=$'\t' read -r sck sct <<<"$(score_decide "$scline" "$asc")"
      bno=$(botnote "$sct"); echo "$(date -u +%FT%TZ) $M | $sct | $bno" >> "$OUT/botnote.log"
      bh "$(qdrop); $(qrel)"
      printf '%s\t-\t-\t-\t-\t-\t-\t%s\t%s\t%s\t-\t%s\t%s\t%s\n' "$M" "botmatch" "$(date -u +%FT%TZ)" "$CH" "$LABEL" "$(score_row "$scline")" "$(score_short "$scline")" >> "$RES"
    else bh "$(qrel)"; sleep "${CHECK_IDLE_S:-60}"; fi
    rm -f "$PAKF" viewpoints.json; cd "$OUT"; continue
  fi
  P=""; for e in jpg png; do [ -n "$PREV" ] && [ -f "$PREV/$M.$e" ] && P="$PREV/$M.$e"; done
  # LOOKS AND DROPS IN ONE CLIENT START (CHECK_DROPS=1, off by default): the map's phase 3 drop probe (the dropq.list points, or the ones p3spec.py makes) rides in the same ut4view run, AFTER the last
  # picture (the views, their frames and the shots are unchanged; ut4view.sh undoes the look run's god mode / gravity / hidden meshes first).  Its result is appended to the build host's
  # dropq.log exactly as the drop probe writes it (header "== utc Map run pak=<md5 12>", KillZ, VOLUME-CLIENT, samples), so the phase 3 drop job finds it and does not start a second client.
  # Not done when this pak already has a complete drop result.  A client that crashes during the probe gets ONE more run without it (the pictures are the check).  Nothing here changes a verdict.
  TAILON=0; DROPON=0; unset UT4VIEW_TAIL_CMDS UT4VIEW_TAIL_FRAMES; TX=""; TF=""; DROPQ="$BD/verify59-n3/floor3"
  if [ "${CHECK_DROPS:-0}" = 1 ] && [ -f "$HERE/droptail.sh" ]; then
    pm5=$(md5sum < "$PAKF" | cut -c1-12)
    if [ "$(bh "grep -c \" $M .* pak=$pm5\" $DROPQ/dropq.log 2>/dev/null; true" | tail -1)" = 0 ]; then
      DL=$(bh "grep -m1 '^$M|' $DROPQ/dropq.list 2>/dev/null")
      if [ -z "$DL" ] && [ -f "$HERE/p3spec.py" ]; then bhin "P3S_BASE=$BD python3 - drop $M --write" < "$HERE/p3spec.py" > /dev/null 2>&1; DL=$(bh "grep -m1 '^$M|' $DROPQ/dropq.list 2>/dev/null"); fi
      if [ -n "$DL" ]; then
        IFS='|' read -r _ _ DPA DPB DPC <<<"$DL"; { read -r TX; read -r TF; } < <(LOOKS_BEFORE=1 bash "$HERE/droptail.sh" cmds "$DPA" "$DPB" "$DPC")
        [ -n "${TF:-}" ] && [ "${#TX}" -lt 12000 ] && { TAILON=1; DROPON=1; export UT4VIEW_TAIL_CMDS="$TX" UT4VIEW_TAIL_FRAMES="$TF"; }
      fi
    fi
  fi
  # WALKS TOO (CHECK_WALKS=1, off by default): the map's volrisk walk probe (spec on the build host; p3spec.py makes one when none exists) follows the drop tail in the SAME client start (walktail.sh): looks, drops and
  # walks with one cold start and one map load.  Not added when this pak already has a walk result, the spec is missing, or the command list would be too long; a crash in the tail gets the usual one retry without it.
  WALKON=0
  if [ "${CHECK_WALKS:-0}" = 1 ] && [ -f "$HERE/walktail.sh" ]; then
    pm5w=$(md5sum < "$PAKF" | cut -c1-12); WQ="$BD/verify59-n3"
    if [ "$(bh "grep -c \" $M .* pak=$pm5w\" $WQ/floor3/walkq.log 2>/dev/null; true" | tail -1)" = 0 ]; then
      bh "test -f $WQ/volrisk/specs/$M.json" || { [ -f "$HERE/p3spec.py" ] && bhin "P3S_BASE=$BD python3 - walk $M --write" < "$HERE/p3spec.py" > /dev/null 2>&1; }
      if bh "cat $WQ/volrisk/specs/$M.json" > walk.spec.json 2>/dev/null && [ -s walk.spec.json ]; then
        { read -r WX; read -r WF; } < <(BASE="${TF:-0}" WT_FIRST=$([ "$DROPON" = 1 ] && echo 0 || echo 1) LOOKS_BEFORE=1 bash "$HERE/walktail.sh" cmds walk.spec.json)
        if [ -n "${WF:-}" ] && [ "$(( ${#TX} + ${#WX} ))" -lt 12000 ]; then TX="${TX:+$TX,}$WX"; TF=$(( ${TF:-0} + WF )); TAILON=1; WALKON=1; export UT4VIEW_TAIL_CMDS="$TX" UT4VIEW_TAIL_FRAMES="$TF"; fi
      fi
    fi
  fi
  # the client sometimes dies at startup, before any map code (SIGSEGV in FSlateTextureAtlas): one retry when the map never loaded
  CLMEM=""; _OLDDA="${UT4VIEW_DOCKER_ARGS-}"; _HADDA="${UT4VIEW_DOCKER_ARGS+x}"
  for _try in 1 2; do
    [ $_try = 2 ] && export UT4VIEW_WARM=1100 || unset UT4VIEW_WARM      # second try waits longer before the first teleport
    UT4VIEW_EXTRA_CMDS="705:DumpUnbuiltLightInteractions,712:getall BrushComponent BrushBodySetup,790:getall BrushComponent BrushBodySetup" UT4VIEW_MAPURL="/Game/RecoveredMaps/$M" bash "$HERE/ut4view.sh" -P "$PWD/$PAKF" ${P:+-p "$P"} -o "$PWD/view" -r v1 "$C" "$M" "$PWD/viewpoints.json" > view.log 2>&1
    # one line per client START (starts.log: utc, label, map, try, exe, client rc, SIGSEGV in the log, GPU): the retry keeps only the last log, this file keeps the count (crash rate per host and chip)
    printf '%s\t%s\t%s\ttry%s\t%s\t%s\tsigsegv=%s\t%s\n' "$(date -u +%FT%TZ)" "$LABEL" "$M" "$_try" "$CH" "$(grep -o 'client rc=[0-9]*' view.log | tail -1)" "$(grep -a -c 'Unhandled Exception: SIGSEGV' "view/v1/$M/stdout.log" 2>/dev/null)" "$(grep -a -m1 'DeviceName' "view/v1/$M/stdout.log" 2>/dev/null | sed 's/.*DeviceName: //' | cut -c1-50)" >> "$OUT/starts.log"
    # the client was killed by its memory cap: ONE repeat with 24 GB (CHECK_OOM_CAP_G) when the host keeps 8 GB free beyond it; the results row says "client-memory=24g" so that a look which passes only at the higher cap does not pass as clean
    if grep -q " oom=true" view.log && [ -z "$CLMEM" ]; then
      _AV="${CHECK_MEMAVAIL_G:-$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo 2>/dev/null || echo 0)}"; _CG="${CHECK_OOM_CAP_G:-24}"
      if [ "${_AV:-0}" -ge $(( _CG + ${CHECK_OOM_KEEP_G:-8} )) ]; then
        CLMEM="client-memory=${_CG}g"; cp view.log view.oom.log; export UT4VIEW_DOCKER_ARGS="--memory ${_CG}g --memory-swap ${_CG}g --cpu-shares 256"; echo "[check] $M: client killed by its memory cap, repeating once with ${_CG}g (${_AV} GB available)"; continue
      fi
    fi
    # also retried: shots taken while the view was still on the map's intro camera (the teleport did not take yet)
    grep -q "map loaded=True" view.log && ! grep -q "camera ended" "view/v1/$M/index.json" 2>/dev/null && break; cp view.log view.try$_try.log; cp "view/v1/$M/stdout.log" stdout.try$_try.log 2>/dev/null
  done
  if [ -n "$_HADDA" ]; then export UT4VIEW_DOCKER_ARGS="$_OLDDA"; else unset UT4VIEW_DOCKER_ARGS; fi
  # the memory gate gave no client start (ut4view.sh exit 75): no result for the map; the claim is released and the queue entry stays, the loop tries again after a minute
  if grep -q "memory gate: no start" view.log 2>/dev/null; then echo "[check] $M: the memory gate gave no client start: claim released, back later"; bh "$(qrel)"; cd "$OUT"; sleep 60; continue; fi
  if [ "$TAILON" = 1 ] && grep -q "crashed=True" view.log; then
    cp view.log view.tailcrash.log; cp "view/v1/$M/stdout.log" stdout.tailcrash.log 2>/dev/null; TAILON=0; DROPON=0; WALKON=0; unset UT4VIEW_TAIL_CMDS UT4VIEW_TAIL_FRAMES
    UT4VIEW_EXTRA_CMDS="705:DumpUnbuiltLightInteractions,712:getall BrushComponent BrushBodySetup,790:getall BrushComponent BrushBodySetup" UT4VIEW_MAPURL="/Game/RecoveredMaps/$M" bash "$HERE/ut4view.sh" -P "$PWD/$PAKF" ${P:+-p "$P"} -o "$PWD/view" -r v1 "$C" "$M" "$PWD/viewpoints.json" > view.log 2>&1
  fi
  L="view/v1/$M/stdout.log"; V=$(grep -oE ": (PASS|WARN|FAIL) " view.log | tail -1 | tr -d ': ')
  loaded=$(grep -c "map loaded=True" view.log); miss=$(grep -a "a dependent package" "$L" 2>/dev/null | grep -a -c -v -E "$KNOWN_GAPS"); gap=$(grep -a "a dependent package" "$L" 2>/dev/null | grep -a -c -E "$KNOWN_GAPS"); unb=$(grep -a "Primitives with unbuilt" "$L" 2>/dev/null | grep -o "[0-9]*$" | tail -1)
  # NOT JUDGED (batch59_notjudged.sh): the client was killed by the container's memory cap (ut4view.sh "oom=true"), or it
  # crashed before the map loaded even on the second try.  Neither is a verdict on the map (the client reaches the cap on
  # stock maps too on these GPUs): no record is written and the queue entry STAYS (only the claim is released), with a
  # count in batch59/checknotjudged/<Map> on the build host and a results line "NOTJUDGED client-oom|client-crash"; the
  # NOTJUDGED_MAX-th (3) such run in a row makes the map pending with a reason that says so.  A judged check clears the count.
  NJF="$BD/work-mapport/batch59/checknotjudged/$M"; njk=$(notjudged_kind view.log "$loaded" "$L")
  if [ -n "$njk" ]; then
    IFS=$'\t' read -r nja njt <<<"$(notjudged_decide "$njk" "$(bh "cat $NJF 2>/dev/null" | head -1)")"
    if [ "$nja" = retry ]; then
      bh "mkdir -p $BD/work-mapport/batch59/checknotjudged && echo $njt > $NJF; $(qrel)"; njs="NOTJUDGED $njk"
    else
      bh "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 ut4-map-converter/ready_record.py $M --mapsrc '$RMAPSRC' --origin $RORIGIN --host $BH --hold '$njt; client $CH; report $(hostname):$PWD/view.log' >/dev/null && { rm -f $NJF; $(qdrop); }; $(qrel)"; njs=pending
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$M" NOTJUDGED "$loaded" - - - - "$njs" "$(date -u +%FT%TZ)" "$CH" - "$LABEL${CLMEM:+ $CLMEM}" "$njk ${njt}" >> "$RES"
    rm -f "$PAKF"; rm -rf view/v1/$M/paks view/v1/$M/saved view/v1/$M/esaved view/v1/$M/home 2>/dev/null
    cd "$OUT"; continue
  fi
  # the client's "Primitives with unbuilt interactions: N" line can be split by another thread's output
  # (FR-CWLv9d: "Primitives with unbuilUE_PROFILER!BUGIT:..." and later "t interactions: 0"): take the tail fragment then
  if [ -z "$unb" ] && grep -a -q "Primitives with unbuil" "$L" 2>/dev/null; then unb=$(grep -a -oE "(^|[a-z])t interactions: [0-9]+$" "$L" | grep -o "[0-9]*$" | tail -1); fi
  miss=${miss:-0}; unb=${unb:-NA}
  # errors only a client can show: materials without shaders (drawn grey) and error lines that not every map has (client_log_scan.py)
  logerr=""; [ -f "$HERE/client_log_scan.py" ] && logerr=$(python3 "$HERE/client_log_scan.py" "$L" 2>/dev/null | tail -1 | tr -d "'" | cut -c1-240); case "$logerr" in "CLIENT-LOG WARN"*) ;; *) logerr="";; esac
  # reviewed acceptance of unbuilt lighting (claims/<Map>/acceptunbuilt, first line = reason): a found-source map keeps its
  # author's lighting build, which 5.9 reports as unbuilt interactions (FR-Fort5: 1091 primitives).  With the file the map
  # is not failed for it and a ready record's note carries the reason and the MEASURED count; every other rule (missing
  # packages, dark share, findings, holds) applies unchanged.  Without the file unbuilt lighting fails a map as before.
  unbraw=$unb; unbnote=""
  if [ "$unb" != NA ] && [ "$unb" -gt 0 ] 2>/dev/null; then
    au=$(bh "head -1 $BD/work-mapport/batch59/claims/$M/acceptunbuilt 2>/dev/null" | tr -d "'" | cut -c1-200)
    [ -n "$au" ] && { unbnote="$au; $unb primitives unbuilt on 5.9"; unb=0; }
  fi
  # dark-area share per shot (near-black pixels, from the harness's own metrics).  Reference runs: stock and
  # correctly lit maps stay <= 0.21 in every shot (mean <= 0.08); a map with a black shell had 8 of 10 shots > 0.5
  # (mean 0.69); one with only its terrain black had a 0.58 shot (mean 0.13).
  # Only viewpoints INSIDE the map count: overview and spectator-camera shots look at the map from outside, and a
  # map without a sky is then mostly black void (FR-Aycombohon: 0.83 / 0.69 / 0.52 on a correctly lit map).
  read -r dmax dmean dn vout <<<"$(python3 - "view/v1/$M/index.json" viewpoints.json "${DARK_SHOT:-0.40}" <<'PY'
import json, sys
try:
    vps = json.load(open(sys.argv[2])); vps = vps.get("viewpoints", vps) if isinstance(vps, dict) else vps
    outside = {i for i, v in enumerate(vps) if v.get("kind") in ("overview", "map_camera")}
    df = [v["metrics"]["dark_frac"] for i, v in enumerate(json.load(open(sys.argv[1]))["viewpoints"]) if "metrics" in v and v.get("index", i) not in outside]
    # a WARN that comes only from "mostly black" outside shots is the same void, not a finding
    fl = [(i, v) for i, v in enumerate(json.load(open(sys.argv[1]))["viewpoints"]) if v.get("problems") or v.get("warnings")]
    void_only = bool(fl) and all(v.get("index", i) in outside and not v.get("warnings") and all(p.startswith(("mostly black", "no image variance")) for p in v["problems"]) for i, v in fl)   # a fully black outside shot also reports "no image variance" (FR-ChocolateFactory's overview)
    print("%.2f %.2f %d %s" % (max(df), sum(df) / len(df), sum(1 for x in df if x > float(sys.argv[3])), "voidonly" if void_only else ("darkonly" if fl and all(not v.get("warnings") and all(p.startswith("mostly black") for p in v["problems"]) for _i, v in fl) else "-")))
except Exception:
    print("NA NA 0 -")
PY
)"
  # too dark = mean > DARK_MEAN, or two or more in-map shots > DARK_SHOT, or any one > DARK_MAX_SHOT (one dim room is not a finding)
  [ "$V" = WARN ] && [ "${vout:-}" = voidonly ] && V=PASS
  dark=ok; python3 -c "import sys; sys.exit(0 if (float('$dmean') > ${DARK_MEAN:-0.10} or int('${dn:-0}') >= 2 or float('$dmax') > ${DARK_MAX_SHOT:-0.60}) else 1)" 2>/dev/null && dark=DARK
  [ "$dmax" = NA ] && dark=unknown
  bw=$(bh "cat $BD/work-mapport/batch59/claims/$M/buildwarn 2>/dev/null" | tr -d "'")      # no cut here: the accept filters below work on whole findings
  # reviewed acceptance of the build's floor findings (claims/<Map>/acceptfloornodes, first line = reason): the
  # FLOORNODE-CHECK FAIL / HOLEPATCH-CHECK FAIL items (qa_findings.py through buildwarn_lines.sh) leave the build
  # findings, the reason and the accepted counts go into the ready note; every other finding still holds the map
  afn=$(bh "head -1 $BD/work-mapport/batch59/claims/$M/acceptfloornodes 2>/dev/null" | tr -d "'" | cut -c1-160); fnnote=""
  if [ -n "$afn" ] && printf '%s' "$bw" | grep -qE '(FLOORNODE(-NOSOURCE)?|HOLEPATCH)-CHECK FAIL'; then
    fnnote="floor findings accepted: $afn ($(printf '%s' "$bw" | grep -oE '(FLOORNODE(-NOSOURCE)?|HOLEPATCH)-CHECK FAIL [0-9]+( of [0-9]+)?' | sed 's/-CHECK FAIL//' | tr '\n' ',' | sed 's/,$//'))"
    bw=$(printf '%s' "$bw" | sed -E 's/(^|; )(FLOORNODE(-NOSOURCE)?|HOLEPATCH)-CHECK FAIL[^;]*//g; s/^; //')   # FLOORACCEPT-FILTER
  fi
  # the same for the floor guard of the rebake (floor_check.py, "FLOOR-CHECK FAIL ..."): claims/<Map>/acceptfloor,
  # first line = reason (e.g. a stray PlayerStart the game never uses)
  afl=$(bh "head -1 $BD/work-mapport/batch59/claims/$M/acceptfloor 2>/dev/null" | tr -d "'" | cut -c1-160)
  if [ -n "$afl" ] && printf '%s' "$bw" | grep -qE '(^|; )FLOOR-CHECK FAIL'; then
    fnnote="${fnnote:+$fnnote; }floor check accepted: $afl ($(printf '%s' "$bw" | grep -oE 'FLOOR-CHECK FAIL fall=[0-9]+ deep=[0-9]+ high=[0-9]+' | sed 's/FLOOR-CHECK FAIL //'))"
    bw=$(printf '%s' "$bw" | sed -E 's/(^|; )FLOOR-CHECK FAIL[^;]*//g; s/^; //')   # FLOORCHECK-ACCEPT-FILTER
  fi
  # an incomplete navmesh (bots cannot path: offline play and hubs fill with bots) holds the map, unless accepted for
  # that map with a reason in claims/<Map>/acceptnav (e.g. a deliberately bot-less map)
  nv=$(bh "head -1 $BD/work-mapport/${M}_navstatus.txt 2>/dev/null; echo; head -1 $BD/work-mapport/batch59/claims/$M/acceptnav 2>/dev/null" | tr -d "'")
  navst=$(printf '%s\n' "$nv" | sed -n 1p); navok=$(printf '%s\n' "$nv" | sed -n 2p | cut -c1-160); navnote=""
  if [ "$navst" = nav_incomplete ]; then if [ -n "$navok" ]; then navnote="navmesh incomplete, accepted: $navok"; else bw="${bw:+$bw; }navmesh incomplete (bots cannot path)"; fi; fi
  # every HARD finding of the map's self-audit holds the map (a source actor class no leg builds = actors missing from
  # the map: jump pads, team doors, bridges...), unless accepted per finding with a reason in claims/<Map>/accepthard
  # (lines "<Class>: <reason>").  The audit said so all along; nothing read it (199 actors on 13 maps, 2026-12-25).
  hd=$(bh "python3 $BD/work-mapport/audit_hard.py $BD/recovered/$M/$M-selfaudit.json $BD/work-mapport/batch59/claims/$M/accepthard 2>/dev/null" | tr -d "'")
  hardhold=$(printf '%s\n' "$hd" | sed -n 1p | cut -c1-400); hardnote=$(printf '%s\n' "$hd" | sed -n 2p | cut -c1-300)
  [ -n "$hardhold" ] && bw="${bw:+$bw; }audit HARD: $hardhold"
  # an explicit hold (claims/<Map>/hold = reason): the map stays pending whatever this check finds, until somebody removes
  # the file (e.g. the 16 maps with objectives at fallback coordinates, 2026-12-25: fixed only when a bot match captures)
  hf=$(bh "head -1 $BD/work-mapport/batch59/claims/$M/hold 2>/dev/null" | tr -d "'" | cut -c1-300)
  [ -n "$hf" ] && bw="${bw:+$bw; }HOLD: $hf"
  # a standing note (claims/<Map>/note, first line): a reviewed remark that must stay with the record across re-checks
  # (e.g. "extra objective actors from a converter fallback"); it is appended to a ready record's note every time
  snote=$(bh "head -1 $BD/work-mapport/batch59/claims/$M/note 2>/dev/null" | tr -d "'" | cut -c1-300)
  # blocking volumes that do not block (T3D-imported volumes without a collision body: the pawn falls through invisible
  # floors and walls the author placed): second, short client run that drops the pawn onto up to BVDROP_N sampled top
  # faces of the dump's pawn-blocking BlockingVolumes (bv_tops.py reads <Map>-actors.json on the host that built the
  # map: the owner line of a host-b-built map names its dir on this host).  A map without such volumes is not run.
  # The same run then teleports the pawn into one UTGameVolume when the dump has any (bvtops.json "gamevol"): the
  # volume must show up as the capsule's PhysicsVolume or the character's LastGameVolume ("gamevol=set").
  # A fall or "gamevol=none" is a finding unless accepted with a reason in claims/<Map>/acceptbvdrop.  BVDROP=0 switches the test off.
  bvline=""
  if [ "${BVDROP:-1}" = 1 ] && [ "$loaded" = 1 ] && [ -f "$HERE/batch59_bvdrop.sh" ] && [ -f "$HERE/bv_tops.py" ]; then
    od=$(bh "sed -n 's/.*built on [^ ]* in \([^ ]*\).*/\1/p' $BD/work-mapport/batch59/claims/$M/owner 2>/dev/null" | head -1)
    if [ -n "$od" ] && [ -f "$od/work-mapport/$M-actors.json" ]; then python3 -I "$HERE/bv_tops.py" "$od/work-mapport/$M-actors.json" "${BVDROP_N:-4}" > bvtops.json 2>/dev/null
    elif [ "${BH_LOCAL:-0}" = 1 ]; then python3 -I "$HERE/bv_tops.py" "$BD/work-mapport/$M-actors.json" "${BVDROP_N:-4}" > bvtops.json 2>/dev/null
    else ssh "$BH" "python3 - $BD/work-mapport/$M-actors.json ${BVDROP_N:-4}" < "$HERE/bv_tops.py" > bvtops.json 2>/dev/null; fi
    if grep -q '"name"' bvtops.json 2>/dev/null; then
      bvline=$(bash "$HERE/batch59_bvdrop.sh" "$C" "$M" "$PWD/$PAKF" "$PWD/viewpoints.json" "$PWD/bvtops.json" "$PWD/bvdrop" v1 2> bvdrop.detail | tail -1 | tr -d "'" | cut -c1-240)
      echo "$bvline" > bvdrop.line; rm -rf bvdrop/view/v1/$M/paks bvdrop/view/v1/$M/saved bvdrop/view/v1/$M/esaved bvdrop/view/v1/$M/home 2>/dev/null
      abv=$(bh "head -1 $BD/work-mapport/batch59/claims/$M/acceptbvdrop 2>/dev/null" | tr -d "'" | cut -c1-160)
      case "$bvline" in "BV-DROP FAIL"*) [ -n "$abv" ] || bw="${bw:+$bw; }volumes without a collision body: blocking volumes do not block or a game volume does not register the pawn (${bvline#BV-DROP FAIL })";; esac
    fi
  fi
  # a material the game replaced by the default material (e.g. "missing usage flag StaticLighting! Default Material will
  # be used in game", or "Failed to compile Material for platform ..."): the surface renders as the grey grid.  A finding
  # unless allowlisted (a stock accessory material; materials of the client's own base pak are the client's to fix).
  # a STOCK material (base-game content shipped in the map pak, not under a map folder) that fails to compile on 5.9
  STOCK_NOCOMPILE='Content/RestrictedAssets/(Epic|Environments|Effects|Weapons|Proto|Tutorials?|UI|Pickups|Character)/[^ ]*\.uasset: Failed to compile'
  dm=$(grep -a "Default Material will be used" "$L" 2>/dev/null | grep -a -v -E "${MATERIAL_FALLBACK_OK:-/CustomAccessories/Materials/M_Sunglasses|Paks/UnrealTournament-[A-Za-z]+\.pak/|$STOCK_NOCOMPILE}" | sed -E 's/.*Material ([^ ]+)\.[^ .]+ missing.*/\1/; s/.*\/([^\/]+)\.uasset: Failed to compile.*/\1(compile failed)/; s#.*/##' | sort -u | tr '\n' ' ' | tr -d "'" | cut -c1-200)
  [ -n "$dm" ] && bw="${bw:+$bw; }default material used in game for: $dm"
  # do the map's volumes exist in the cooked game (volume_client.py)?  No list although the build has volumes = a finding too.
  if [ -f "$HERE/volume_client.py" ]; then
    LG="view/v1/$M/saved/Logs/UnrealTournament.log"; [ -s "$LG" ] || LG="$L"      # the game's own log file (stdout.log has cut lines)
    vcl=$(python3 "$HERE/volume_client.py" "$LG" | head -1 | tr -d "'" | cut -c1-240); echo "$vcl" > volume.line
    case "$vcl" in
      "VOLUME-CLIENT FAIL"*) bw="${bw:+$bw; }volumes that do nothing in the game: ${vcl#VOLUME-CLIENT FAIL }";;
      "VOLUME-CLIENT OK"*) :;;
      *) vn=$(bh "grep -aho 'volumes=[0-9]*' $BD/work-mapport/${M}_rebuildvols.txt 2>/dev/null | tail -1" | tr -dc 0-9); [ "${vn:-0}" -gt 0 ] && bw="${bw:+$bw; }${vcl:-VOLUME-CLIENT UNKNOWN} (the build has $vn volumes)";;
    esac
  fi
  # allowlisted WITH a note: a stock material that does not compile on 5.9 (cosmetic; on the 5.9.1 list)
  sg=$(grep -a "Default Material will be used" "$L" 2>/dev/null | grep -a -E "$STOCK_NOCOMPILE" | sed -E 's/.*\/([^\/]+)\.uasset: Failed to compile.*/\1/' | sort -u | tr '\n' ' ' | tr -d "'" | cut -c1-160)
  stockgap=""; [ -n "$sg" ] && stockgap="stock material(s) that do not compile on 5.9 draw as the default material (5.9.1): $sg"
  # reviewed acceptance of a WARN that consists only of camera-pose warnings and/or "looks like engine checkerboard"
  # (an author's own WorldGridMaterial graybox, e.g. FR-CastleRush: 1083 BSP surfaces) (claims/<Map>/acceptwarn = reason),
  # e.g. FR-BrokenStreet: the first shot is taken before the player has a pawn; spawn verified by hand
  # A second line "dimshots: name1,name2" in that file extends the acceptance to a reviewed dim/dark shot: the harness's
  # "mostly black" / "no image variance" problems on EXACTLY those viewpoints (FR-ChurchAttackA3: start_blue).  Nothing else
  # is covered: missing packages, unbuilt lighting, default-material findings and the dark-share rule are judged as always.
  awf=$(bh "cat $BD/work-mapport/batch59/claims/$M/acceptwarn 2>/dev/null" | tr -d "'")
  aw=$(printf '%s\n' "$awf" | head -1 | cut -c1-200); awnote=""
  awshots=$(printf '%s\n' "$awf" | sed -n 's/^dimshots: *//p' | head -1 | tr -d ' ' | cut -c1-200)
  if [ "$V" = WARN ] && [ -n "$aw" ] && python3 -c "
import json,sys
v=json.load(open('view/v1/$M/index.json'))['viewpoints']
dim=set(n for n in '$awshots'.split(',') if n)
ok=lambda x,p: p.startswith('looks like engine checkerboard') or (x.get('name') in dim and p.startswith(('mostly black','no image variance')))
sys.exit(0 if all(all(ok(x,p) for p in (x.get('problems') or [])) and all(w.startswith('camera ended') for w in (x.get('warnings') or [])) for x in v) else 1)" 2>/dev/null; then V=PASS; awnote="$aw"; fi
  # reviewed acceptance of a dark scene (claims/<Map>/acceptdark holds the reason): bypasses the dark rule only
  ad=$(bh "cat $BD/work-mapport/batch59/claims/$M/acceptdark 2>/dev/null" | tr -d "'" | head -1 | cut -c1-300); adflag="--accept-dark none"
  if [ "$dark" = DARK ] && [ -n "$ad" ]; then adflag="--accept-dark '$ad (dark share max/mean $dmax/$dmean)'"; dark=ok; [ "$V" = WARN ] && [ "${vout:-}" = darkonly ] && V=PASS; fi
  # bot match (batch59_score_check.sh, 240 game seconds, 6 bots): can bots play the map's objective at all?  Run after
  # the map passed the client check proper, by the loop that holds its claim, on FR-/CTF-/DM- maps (score_wanted,
  # SCORECHECK).  FR/CTF: a flag capture (or a routed carrier); DM: kills; "bots have no route" = dead navigation data.
  # REPORT-ONLY (SCORECHECK_HOLD=0): the verdict is a note.  HOLDING (=1): a FAIL holds the map (pending) unless claims/<Map>/acceptscore gives a reason (a map its author made bot-less);
  # a run without a verdict (client killed, did not start) or a FAIL under GPU overlap is repeated once; no verdict
  # after that holds too.  Output next to the check's: score/<run>/{stdout.log,run.txt,verdict.txt}, score.line.
  scline=""; scnote=""; sq=""; scshort="-"
  # the headless server's verdict for exactly this pak (last line of the map with its checksum)
  hsha=$(sha256sum "$PAKF" 2>/dev/null | cut -d' ' -f1); hver=$(bh "grep -F '$hsha' $BD/work-mapport/batch59/auto/phase3.list 2>/dev/null | tail -1 | cut -f1,3" | awk -F'\t' -v m="$M" '$1 == m { print $2 }')
  hwait=0; if [ -z "$hver" ] && [ "$(bh "grep -c -F -- '$hsha' $BD/work-mapport/batch59/auto/test.queue $BD/work-mapport/batch59/auto/test.pushed 2>/dev/null | awk -F: '{n+=\$NF} END{print n+0}'" | tail -1)" -gt 0 ]; then hwait=1; fi      # no verdict yet, but the checksum is waiting for / in the headless test
  if [ "$V" = PASS ] && type score_judged >/dev/null 2>&1 && score_judged "$hsha" "$hver" "$hwait"; then
    if [ -n "$hver" ]; then scnote="bot match: judged by the headless server ($hver), not played again in the client"; scshort="server:$hver"; else scnote="bot match: the headless server's match for this pak is queued or running; not played in the client (the release gate needs the server's verdict)"; scshort="server:pending"; fi
  elif [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = PASS ] && [ -f "$HERE/batch59_score_check.sh" ] && score_wanted "$M"; then
    score_run
    asc=$(bh "head -1 $BD/work-mapport/batch59/claims/$M/acceptscore 2>/dev/null" | tr -d "'" | cut -c1-160)
    IFS=$'\t' read -r sck sct <<<"$(score_decide "$scline" "$asc")"; scshort=$(score_short "$scline")
    [ -f "$HERE/score_note.py" ] && botnote "$sct" --file-only >> "$OUT/botnote.log" 2>&1
    case "$sck" in hold) bw="${bw:+$bw; }$sct";; note) scnote="$sct";; esac
  fi
  # REPORT-ONLY on a loop whose GPU cannot run the bot match (SCORECHECK=defer, SCORECHECK_HOLD=0): the map goes ready on
  # its check verdict.  A bot-match result for THIS pak already on the build host (batch59/botmatch/<Map>, sha256 equal)
  # is its note; otherwise the note says "queued" and the map gets a batch59/scoreq entry for a loop that can play it.
  if [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = PASS ] && [ "$dark" = ok ] && [ -z "$bw" ] && score_deferred "$M" && [ "${SCORECHECK_HOLD:-0}" != 1 ]; then
    bm=$(bh "head -1 $BD/work-mapport/batch59/botmatch/$M 2>/dev/null" | tr -d "'")
    if [ -n "$(printf '%s' "$bm" | cut -f4)" ] && [ "$(printf '%s' "$bm" | cut -f3)" = "$(sha256sum "$PAKF" | cut -d' ' -f1)" ]; then scnote=$(printf '%s' "$bm" | cut -f4 | cut -c1-400); scshort=$(printf '%s' "$scnote" | sed -E 's/^bot match: //; s/ \((kills=|accepted: ).*//')
    else scnote=$(score_queued_note); scshort=queued; sq="mkdir -p $QS && : > $QS/$M;"; fi
  fi
  [ "${gap:-0}" -gt 0 ] && bwgap="; known client gap: editor plugin material (not in the base pak, no effect in game)" || bwgap=""
  bw=$(printf '%s' "$bw" | awk 'BEGIN { FS = OFS = "; " } { for (i = 1; i <= NF; i++) $i = substr($i, 1, 200) } 1')   # BW-ITEM-CUT: only now, per finding, for the note
  note="ut4view ${V:-none}, missing=$miss, unbuilt=$unbraw${unbnote:+ (accepted)}${logerr:+; $logerr}, dark max/mean=$dmax/$dmean${bw:+; build: $bw}$bwgap; client $CH; report $(hostname):$PWD/view/v1/$M/report.html"
  if [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = PASS ] && { [ "$dark" != ok ] || [ -n "$bw" ]; }; then st=pending; flag="--checked linux --hold 'needs a look (too dark or a build-time finding): $note'"
  elif [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = PASS ] && score_deferred "$M" && [ "${SCORECHECK_HOLD:-0}" = 1 ] && [ -z "$(bh "head -1 $BD/work-mapport/batch59/claims/$M/acceptscore 2>/dev/null")" ]; then
    # HOLDING mode, and this loop's GPU cannot run the bot match (SCORECHECK=defer): everything else passed; the map stays pending until
    # a loop with SCORECHECK=1 has checked it and run its bot match (queue batch59/scoreq)
    st=pending; flag="--checked linux --hold 'check passed on $LABEL (missing=0, unbuilt=$unbraw, dark max/mean=$dmax/$dmean); awaiting the bot match'"; sq="mkdir -p $QS && : > $QS/$M;"
  elif [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = PASS ]; then st=ready; nt="${bwgap:+known client gap: editor plugin material}"; nt="$nt${awnote:+${nt:+; }$awnote}"; nt="$nt${stockgap:+${nt:+; }$stockgap}"; nt="$nt${navnote:+${nt:+; }$navnote}"; nt="$nt${unbnote:+${nt:+; }$unbnote}"; nt="$nt${hardnote:+${nt:+; }audit HARD accepted: $hardnote}"; nt="$nt${fnnote:+${nt:+; }$fnnote}"; nt="$nt${scnote:+${nt:+; }$scnote}"; nt="$nt${snote:+${nt:+; }$snote}"; nt="$nt${nt:+; }checked with client $CH on $LABEL"; flag="--checked linux --from-checker $adflag${nt:+ --note '$nt'}"; [ "${CHECK_SETS_READY:-0}" = 1 ] || { st=pending; flag="--checked linux --hold 'look passed, waits for drop, bot verdict and the reviewer (release_map.py): $nt'"; }
  elif [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = WARN ]; then st=pending; flag="--checked linux --hold '$note'"
  else st=failed; flag="--fail 'client check: $note'"; fi
  bh "cd $BD && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh && python3 ut4-map-converter/ready_record.py $M --mapsrc '$RMAPSRC' --origin $RORIGIN --host $BH $flag >/dev/null && { rm -f $NJF; ${sq:-} $(qdrop); }; $(qrel)"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$M" "${V:--}" "$loaded" "$miss" "$unbraw" "$dmax" "$dmean" "$st" "$(date -u +%FT%TZ)" "$CH" "${bvline:--}" "$LABEL${CLMEM:+ $CLMEM}" "$(score_row "$scline")" "$scshort" >> "$RES"
  if [ "$TAILON" = 1 ] && [ "$loaded" = 1 ]; then
    GCUT=""; [ "$WALKON" = 1 ] && GCUT=$(grep -a -o 'CsvExecCommand : echo P3WALK" \[Frame [0-9]*\]' "$L" | head -1 | grep -o '[0-9]*\]' | tr -d ']')       # the drop part of the log ends where the walk part begins
    if [ "$DROPON" = 1 ]; then
      if GVD_CUT="${GCUT:-}" GVD_SIDE=before bash "$HERE/droptail.sh" res "$L" "$M" "v1-$LABEL" "$PAKF" "$DPA" "$DPB" "$DPC" > drop_v1.res 2>> drop_v1.err; then
        sed -i "1s/\$/ host=$LABEL looks-and-drops/" drop_v1.res; bhin "cat >> $DROPQ/dropq.log" < drop_v1.res; echo "$(date -u +%FT%TZ) $M drop result from the check run appended to dropq.log: $(sed -n 3p drop_v1.res | cut -c1-60)" >> "$OUT/drops.log"
      else echo "$(date -u +%FT%TZ) $M drop part of the check run incomplete: $(tail -1 drop_v1.res | cut -c1-100): the phase 3 drop job will run it" >> "$OUT/drops.log"; fi
    fi
    if [ "$WALKON" = 1 ]; then
      if bash "$HERE/walktail.sh" res "$L" "$M" "v1-$LABEL" "$PAKF" walk.spec.json > walk_v1.res 2>> walk_v1.err; then
        sed -i "1s/\$/ host=$LABEL looks-and-walks/" walk_v1.res; bhin "cat >> $WQ/floor3/walkq.log" < walk_v1.res; echo "$(date -u +%FT%TZ) $M walk result from the check run appended to walkq.log: $(grep WALK-CHECK walk_v1.res | cut -c1-60)" >> "$OUT/drops.log"
      else echo "$(date -u +%FT%TZ) $M walk part of the check run incomplete: $(tail -1 walk_v1.res | cut -c1-100): the phase 3 walk job will run it" >> "$OUT/drops.log"; fi
    fi
  fi
  rm -f "$PAKF"; rm -rf view/v1/$M/paks view/v1/$M/saved view/v1/$M/esaved view/v1/$M/home 2>/dev/null
  cd "$OUT"
done
