#!/usr/bin/env bash
# publish_utcc.sh [--live] [--only A,B] [--no-fetch] [--batch N] <user@host:/path/to/ready | local ready dir> [more ...]
# DRAIN the MAPSRC-ONLY records of the engine-free UTCC stage (tools/utcc/utcc_records.py: record_type "mapsrc-only",
# no paks).  Sibling of publish_ready.sh, which keeps publishing the playable maps exactly as before and is not
# touched by this script; a record that is not mapsrc-only is skipped here.
#   bundle  -> oras push <ref>            ghcr.io/ut4-hub/mapsrc:<lower-case map>-v1 (one package, per-map tags)
#   mapsrc  -> <Gametype>/<Map>/mapsrc/   in the gametype repo the table tools/utcc/utcc_repos.json names
#                                         (files over gz_over_mb stored as <file>.gz, deterministic gzip)
#   index   -> <Gametype>/<Map>/index.json in ut4-map-sources (provenance, utcc url/ids, author, bundle ref + sha256
#                                         + digest, source repo + path): what the catalog reads
# DRY BY DEFAULT.  Without --live nothing is pushed, committed, cloned or written outside $STAGE: the text of each map
# is fetched into $STAGE, checked against its record and gzip'd exactly as a live run would, and one line per step
# says what a live run would do.  In dry mode `git` (except read-only queries), `oras` and `gh` are replaced by
# functions that refuse, so no code path can push.  --no-fetch: plan only, no text is fetched.
# Idempotent: $STATE remembers, per map, the bundle sha256, the mapsrc text sha256 and the index it published; a
# re-dumped or re-exported map (new sha in its record) is published again over its first version, same tag and path.
# Env (no credentials in this script or the table; pushes use the git / oras auth the machine already has):
#   UTCC_REPOS_DIR   parent dir of the local clones (default ~/workspace): <dir>/ut4-mapsrc-ctf, -dm, -misc
#   UTCC_REPO_CTF / UTCC_REPO_DM / UTCC_REPO_MISC   clone path of one repo (overrides UTCC_REPOS_DIR)
#   MAPSRC_REPO      ut4-map-sources clone (default ~/workspace/ut4-map-sources-publish, as publish_ready.sh)
#   UTCC_REPOS_CONFIG  another table;  STATE (default ~/.ut4-publish-utcc.json);  STAGE (default $TMPDIR/ut4-publish-utcc-stage)
#   GH_TOKEN for oras login (default `gh auth token`; never written to disk), GH_USER.
# Do not run it at the same moment as publish_ready.sh on the same MAPSRC_REPO clone (both check out mapsrc-59).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; LIB="$HERE/tools/utcc/utcc_publish_lib.py"
DRY=1; ONLY=""; FETCH=1; BATCH=20; SRCS=()
while [ $# -gt 0 ]; do case "$1" in --live) DRY=0; shift;; --dry-run) DRY=1; shift;; --only) ONLY=",$2,"; shift 2;; --no-fetch) FETCH=0; shift;;
  --batch) BATCH=$2; shift 2;; -*) echo "unknown option $1" >&2; exit 2;; *) SRCS+=("$1"); shift;; esac; done
[ ${#SRCS[@]} -gt 0 ] || { sed -n '2,24p' "$0"; exit 2; }
: "${STATE:=$HOME/.ut4-publish-utcc.json}" "${STAGE:=${TMPDIR:-/tmp}/ut4-publish-utcc-stage}"
CFG="${UTCC_REPOS_CONFIG:-$HERE/tools/utcc/utcc_repos.json}"; export UTCC_REPOS_CONFIG="$CFG"
say() { echo "$(date -u +%T) $*"; }
if [ $DRY = 1 ]; then
  # ---- the dry-run guard: every tool that could publish is a function that refuses
  git() { local a; for a in "$@"; do case "$a" in -C|-c) continue;; rev-parse|diff|status|ls-files|cat-file|show|log|ls-remote) command git "$@"; return;; push|commit|clone|fetch|pull|add|rm|checkout|reset|merge|tag|remote|config|init|am|apply|mv|gc|clean)
      echo "DRY-GUARD refused: git $*" >&2; return 99;; esac; done; echo "DRY-GUARD refused: git $*" >&2; return 99; }
  oras() { echo "DRY-GUARD refused: oras $*" >&2; return 99; }
  gh() { echo "DRY-GUARD refused: gh $*" >&2; return 99; }
  P="DRY "
else P=""; fi
mkdir -p "$STAGE/records" "$STAGE/mapsrc" "$STAGE/index"
[ -f "$STATE" ] || { [ $DRY = 1 ] || echo '{}' > "$STATE"; }
st_get() { [ -f "$STATE" ] || { echo ""; return; }; python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$STATE" "$1"; }
PEND="$STAGE/state.pending"; : > "$PEND"                 # state lines of work committed but not pushed yet
st_later() { printf '%s\t%s\n' "$1" "$2" >> "$PEND"; }
st_set() { [ $DRY = 1 ] && return 0; python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d[sys.argv[2]]=sys.argv[3]; json.dump(d,open(sys.argv[1],"w"),indent=1)' "$STATE" "$1" "$2"; }
st_flush() { [ $DRY = 1 ] && return 0; python3 -c 'import json,sys
d=json.load(open(sys.argv[1]))
for l in open(sys.argv[2]):
    k,v=l.rstrip("\n").split("\t",1); d[k]=v
json.dump(d,open(sys.argv[1],"w"),indent=1)' "$STATE" "$PEND"; : > "$PEND"; }
for src in "${SRCS[@]}"; do
  d="$STAGE/records/$(echo "$src" | tr -c 'A-Za-z0-9\n' '_')"; mkdir -p "$d"
  rsync -a --delete --include="*.json" --exclude="*" "$src/" "$d/" 2>/dev/null || say "WARN: cannot read $src"
done
# ---- local clones (live only): the table's repo, remote and branch; an empty repo gets its first commit from us
DIRTY=()                                                 # clones with staged work: "key|clone|remote|branch"
prep_clone() {    # <repo> <remote> <branch> <clone> [fallback branch]
  local repo="$1" remote="$2" branch="$3" clone="$4" fb="${5:-}"
  [ -e "$STAGE/clone.ok.$(echo "$clone" | tr -c 'A-Za-z0-9\n' '_')" ] && return 0
  if [ ! -d "$clone/.git" ]; then GIT_LFS_SKIP_SMUDGE=1 git clone -q "https://github.com/$repo.git" "$clone" || return 1; fi
  git -C "$clone" fetch -q "$remote" || return 1
  if git -C "$clone" rev-parse -q --verify "$remote/$branch" >/dev/null 2>&1; then git -C "$clone" checkout -q -f -B "$branch" "$remote/$branch" || return 1
  elif [ -n "$fb" ] && git -C "$clone" rev-parse -q --verify "$remote/$fb" >/dev/null 2>&1; then git -C "$clone" checkout -q -f -B "$branch" "$remote/$fb" || return 1
  elif git -C "$clone" rev-parse -q --verify HEAD >/dev/null 2>&1; then git -C "$clone" checkout -q -B "$branch" || return 1
  else git -C "$clone" symbolic-ref HEAD "refs/heads/$branch" || return 1; fi          # an empty repo: the first commit creates the branch
  : > "$STAGE/clone.ok.$(echo "$clone" | tr -c 'A-Za-z0-9\n' '_')"
}
rm -f "$STAGE"/clone.ok.*
IDX=$(python3 - "$CFG" <<'PY'
import json, sys, os
c = json.load(open(sys.argv[1]))["index"]
print("%s|%s|%s|%s" % (c["repo"], c["remote"], c["branch"], os.environ.get(c.get("clone_env") or "", "") or os.path.expanduser("~/workspace/ut4-map-sources-publish")))
PY
)
IREPO=${IDX%%|*}; r=${IDX#*|}; IREMOTE=${r%%|*}; r=${r#*|}; IBRANCH=${r%%|*}; ICLONE=${r#*|}
mark_dirty() { local e="$1" x; for x in ${DIRTY[@]+"${DIRTY[@]}"}; do [ "$x" = "$e" ] && return; done; DIRTY+=("$e"); }
flush() {         # commit + push every clone with staged work; the state is written only for what was pushed
  [ $DRY = 1 ] && return 0
  local e key clone remote branch ok=1
  for e in ${DIRTY[@]+"${DIRTY[@]}"}; do
    IFS='|' read -r key clone remote branch <<< "$e"
    if git -C "$clone" diff --cached --quiet; then continue; fi
    git -C "$clone" commit -q -m "UTCC mapsrc: $n_batch maps ($key)" && git -C "$clone" push -q "$remote" "HEAD:$branch" && say "pushed $key ($clone -> $remote $branch)" || { say "FAIL push $key ($clone): state not recorded, the next run retries"; ok=0; }
  done
  [ $ok = 1 ] && st_flush || : > "$PEND"
  DIRTY=(); n_batch=0
}
n_seen=0; n_skip=0; n_pend=0; n_fail=0; n_ref=0; n_bun=0; n_src=0; n_idx=0; n_same=0; n_batch=0
for rec in "$STAGE"/records/*/*.json; do
  [ -f "$rec" ] || continue
  eval "$(python3 "$LIB" parse "$rec" --config "$CFG")" || { say "FAIL unreadable record $rec"; n_fail=$((n_fail+1)); continue; }
  [ -n "$ONLY" ] && case "$ONLY" in *",$MAP,"*) ;; *) continue;; esac
  n_seen=$((n_seen+1))
  if [ "$RTYPE" != mapsrc-only ]; then n_skip=$((n_skip+1)); continue; fi          # a playable map: publish_ready.sh's job
  if [ "$STATUS" = pending ]; then n_pend=$((n_pend+1)); continue; fi
  if [ "$STATUS" != ready ]; then n_fail=$((n_fail+1)); continue; fi
  if [ -n "$REFUSE" ]; then say "REFUSE $MAP: $REFUSE"; n_ref=$((n_ref+1)); continue; fi
  # ---- bundle -> its tag
  DIGEST=$(st_get "digest:$MAP"); was=$(st_get "bundle:$MAP")
  if [ "$was" != "$BSHA" ]; then
    DIGEST=""; note=""; [ -n "$was" ] && note=" (replaces ${was:0:12} under the same tag; dump_version $DUMPV)"
    if [ $DRY = 1 ]; then say "DRY bundle $MAP -> $BREF sha256=${BSHA:0:12} bytes=$BSIZE <- $HOSTN:$BPATH$note"; n_bun=$((n_bun+1)); else
      mkdir -p "$STAGE/bundles"; f="$STAGE/bundles/$(basename "$BPATH")"
      case "$HOSTN" in local|"") cp "$BPATH" "$f";; *) rsync -a "$HOSTN:$BPATH" "$f";; esac && [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" = "$BSHA" ] && \
      { echo "${GH_TOKEN:-$(gh auth token)}" | oras login ghcr.io -u "${GH_USER:-ut4-hub}" --password-stdin >/dev/null 2>&1; \
        DIGEST=$(cd "$STAGE/bundles" && oras push "$BREF" --artifact-type application/vnd.ut4.mapsrc.v1 "$(basename "$f"):application/vnd.ut4.mapsrc.bundle.v1.tar+gzip" 2>&1 | grep -oE 'sha256:[0-9a-f]{64}' | tail -1); }
      rm -f "$f"
      if [ -n "$DIGEST" ]; then st_set "bundle:$MAP" "$BSHA"; st_set "digest:$MAP" "$DIGEST"; n_bun=$((n_bun+1)); say "bundle $MAP -> $BREF $DIGEST$note"
      else say "FAIL bundle $MAP (fetch, sha256 or push): text and index of this map wait for it"; n_fail=$((n_fail+1)); continue; fi
    fi
  fi
  # ---- mapsrc text -> the gametype repo
  key="$TSHA|$RREPO|$RPATH|$DIGEST"; tmp="$STAGE/mapsrc/$MAP"; prep="$STAGE/mapsrc/$MAP.prep.json"
  ikey="$TSHA|$BSHA|$DIGEST|$RREPO|$RPATH"; need_idx=1; [ "$(st_get "index:$MAP")" = "$ikey" ] && need_idx=0
  # (an index entry still to write needs the staged text's file list, so the text is staged again for it: "unchanged")
  if [ "$(st_get "mapsrc:$MAP")" = "$key" ] && [ $need_idx = 0 ]; then :
  elif [ $FETCH = 0 ]; then say "${P}mapsrc $MAP -> $RREPO:$RBRANCH $RPATH/mapsrc <- $HOSTN:$MSRC (not fetched)"; n_src=$((n_src+1))
  else
    rm -rf "$tmp" "$prep"; mkdir -p "$tmp"
    case "$HOSTN" in local|"") rsync -a "$MSRC/" "$tmp/";; *) rsync -a "$HOSTN:$MSRC/" "$tmp/";; esac || { say "FAIL fetch mapsrc $MAP"; n_fail=$((n_fail+1)); continue; }
    info=$(python3 "$LIB" prepare "$tmp" "$rec" "$prep" --config "$CFG" ${DIGEST:+--digest "$DIGEST"} 2>&1) || { say "REFUSE mapsrc $MAP: $info"; n_ref=$((n_ref+1)); rm -rf "$tmp"; continue; }
    how=$(python3 "$LIB" compare "$tmp" "$RCLONE/$RPATH/mapsrc")
    old=$(st_get "path:$MAP"); mv=""; [ -n "$old" ] && [ "$old" != "$RREPO|$RPATH" ] && mv=" (moves from $old)"
    wast=$(st_get "mapsrc:$MAP"); [ -n "$wast" ] && [ "$wast" != "$key" ] && mv="$mv (replaces the text published as ${wast:0:12})"
    say "${P}mapsrc $MAP -> $RREPO:$RBRANCH $RPATH/mapsrc $info [$how]$mv"
    if [ "$how" = unchanged ]; then n_same=$((n_same+1)); else n_src=$((n_src+1)); fi
    if [ $DRY = 0 ]; then
      prep_clone "$RREPO" "$RREMOTE" "$RBRANCH" "$RCLONE" || { say "FAIL clone $RREPO ($RCLONE)"; n_fail=$((n_fail+1)); continue; }
      if [ "$(python3 "$LIB" compare "$tmp" "$RCLONE/$RPATH/mapsrc")" != unchanged ]; then
        python3 "$LIB" install "$tmp" "$RCLONE/$RPATH/mapsrc" && git -C "$RCLONE" add -A -- "$RPATH" || { say "FAIL stage $MAP into $RCLONE"; n_fail=$((n_fail+1)); continue; }
      fi
      if [ -n "$mv" ] && [ "${old%%|*}" = "$RREPO" ] && [ -d "$RCLONE/${old#*|}" ]; then git -C "$RCLONE" rm -q -r -- "${old#*|}" || true; fi
      [ -n "$mv" ] && [ "${old%%|*}" != "$RREPO" ] && say "NOTE $MAP: its old copy in ${old%%|*} at ${old#*|} is NOT removed by this script"
      mark_dirty "$RKEY|$RCLONE|$RREMOTE|$RBRANCH"; st_later "mapsrc:$MAP" "$key"; st_later "path:$MAP" "$RREPO|$RPATH"
    fi
    [ -n "${KEEP_STAGE:-}" ] || rm -rf "$tmp"            # KEEP_STAGE=1: leave the staged text (as it would be committed) in $STAGE/mapsrc
  fi
  # ---- index entry -> ut4-map-sources
  if [ $need_idx = 1 ]; then
    if [ $DRY = 1 ]; then
      out="$STAGE/index/$RPATH/index.json"; rm -f "$out"; python3 "$LIB" index "$rec" "$prep" "$out" --config "$CFG" >/dev/null
      how=new; [ -f "$ICLONE/$RPATH/index.json" ] && { cmp -s "$out" "$ICLONE/$RPATH/index.json" && how=unchanged || how=changed; }
      say "DRY index  $MAP -> $IREPO:$IBRANCH $RPATH/index.json [$how] (staged: $out)"; n_idx=$((n_idx+1))
    elif [ -f "$prep" ]; then
      prep_clone "$IREPO" "$IREMOTE" "$IBRANCH" "$ICLONE" main || { say "FAIL clone $IREPO ($ICLONE)"; n_fail=$((n_fail+1)); continue; }
      how=$(python3 "$LIB" index "$rec" "$prep" "$ICLONE/$RPATH/index.json" --config "$CFG" ${DIGEST:+--digest "$DIGEST"}) && git -C "$ICLONE" add -- "$RPATH/index.json" || { say "FAIL index $MAP"; n_fail=$((n_fail+1)); continue; }
      old=$(st_get "path:$MAP"); [ -n "$old" ] && [ "${old#*|}" != "$RPATH" ] && [ -f "$ICLONE/${old#*|}/index.json" ] && git -C "$ICLONE" rm -q -- "${old#*|}/index.json"
      say "index  $MAP -> $IREPO:$IBRANCH $RPATH/index.json [$how]"; n_idx=$((n_idx+1))
      mark_dirty "index|$ICLONE|$IREMOTE|$IBRANCH"; st_later "index:$MAP" "$ikey"
    fi
  fi
  rm -f "$prep"
  n_batch=$((n_batch+1)); [ $n_batch -ge "$BATCH" ] && flush
done
flush
say "done: records=$n_seen bundles=$n_bun mapsrc=$n_src mapsrc-unchanged=$n_same index=$n_idx refused=$n_ref failed=$n_fail pending-records=$n_pend not-mapsrc-only=$n_skip dry=$DRY"
