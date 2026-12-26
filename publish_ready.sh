#!/usr/bin/env bash
# publish_ready.sh [--dry-run] [--only A,B] <user@host:/path/to/ready> [more ready dirs...]
# DRAIN the per-map ready records (ready_record.py) and publish what they point at.
# Run by the holder of the publishing authority, on the Mac (signing key + gh):
#   paks    -> ut4-install scripts/publish-map-pak.sh <linux|mac|win> <pak>   (maps-<plat>-v2)
#             only when the record's base_sha256 equals sha256(basepak-<plat>.txt) of client-<plat>-59-nightly
#   archive -> after a successful upload: rsync to $ARCHIVE_HOST:$ARCHIVE_DIR/<linux|win|mac>/ + SHA256SUMS line
#   bundle  -> oras push <ref> (ghcr.io/ut4-hub/mapsrc:<map>-v1); digest recorded in bundle.json
#   mapsrc  -> <Gametype>/<Map>/mapsrc in ut4-map-sources, branch mapsrc-59, pushed (no PR/merge here)
#   status  -> docs/data/status-59.json regenerated from every record seen
# Record status: ready = publish; pending = held for a check or decision (shown as pending); failed = a real failure.
# Idempotent: $STATE (default ~/.ut4-publish-59.json) remembers pak/bundle sha256 and mapsrc
# commits already published; reruns skip them.  Failed records are never published, only recorded.
# Env: UT4_INSTALL (clone with scripts/publish-map-pak.sh), MAPSRC_REPO (ut4-map-sources clone),
#      GH_TOKEN for oras (defaults to `gh auth token`, never written to disk).
set -uo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH
DRY=0; ONLY=""; SRCS=()
while [ $# -gt 0 ]; do case "$1" in --dry-run) DRY=1; shift;; --only) ONLY=",$2,"; shift 2;; *) SRCS+=("$1"); shift;; esac; done
[ ${#SRCS[@]} -gt 0 ] || { sed -n '2,14p' "$0"; exit 2; }
: "${UT4_INSTALL:=$HOME/workspace/ut4-install}" "${MAPSRC_REPO:=$HOME/workspace/ut4-map-sources-publish}" "${STATE:=$HOME/.ut4-publish-59.json}"
: "${STAGE:=${TMPDIR:-/tmp}/ut4-publish-stage}" "${ARCHIVE_HOST:=$SSH_BATCH}" "${ARCHIVE_DIR:=/mnt/nvme/ut4/maps59}"
HELPER="$UT4_INSTALL/scripts/publish-map-pak.sh"
mkdir -p "$STAGE/records"; [ -f "$STATE" ] || echo '{}' > "$STATE"
say() { echo "$(date +%T) $*"; }
st_get() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$STATE" "$1"; }
st_set() { [ $DRY = 1 ] && return 0; python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d[sys.argv[2]]=sys.argv[3]; json.dump(d,open(sys.argv[1],"w"),indent=1)' "$STATE" "$1" "$2"; }
for src in "${SRCS[@]}"; do rsync -a --include="*.json" --exclude="*" "$src/" "$STAGE/records/$(echo "$src" | tr -c 'A-Za-z0-9\n' '_')/" 2>/dev/null || say "WARN: cannot read $src"; done
# a hold file (batch59/claims/<Map>/hold beside the records) beats a ready record; fail closed when the list cannot be read
HELD=""
for src in "${SRCS[@]}"; do case "$src" in *:*/ready|*:*/ready/)
  rp=${src#*:}; rp=${rp%/}; cl="${rp%/ready}/batch59/claims"
  hl=$(ssh -n -o BatchMode=yes "${src%%:*}" "[ -d '$cl' ] || { echo LIST-OK; exit 0; }; cd '$cl' && { ls -d */hold 2>/dev/null | cut -d/ -f1; echo LIST-OK; }")
  grep -qx LIST-OK <<<"$hl" || { say "FAIL: cannot read the hold files of $src; nothing published"; exit 1; }
  HELD="$HELD"$'\n'"$hl";; esac; done
# the bot verdicts and the written exceptions of the build host, read anew in every run (publish_gate.py); without them nothing is published
GATE="$(dirname "$0")/publish_gate.py"; GD="$STAGE/gate"; rm -rf "$GD"; mkdir -p "$GD"
[ -f "$GATE" ] || { say "FAIL: publish_gate.py is missing beside publish_ready.sh; nothing published"; exit 1; }
for src in "${SRCS[@]}"; do case "$src" in *:*/ready|*:*/ready/)
  rp=${src#*:}; rp=${rp%/}; ssh -n -o BatchMode=yes "${src%%:*}" "cat '${rp%/ready}/batch59/headless.tsv'" > "$GD/headless.tsv" || { say "FAIL: cannot read the bot verdicts of $src; nothing published"; exit 1; }
  ssh -n -o BatchMode=yes "${src%%:*}" "cat '${rp%/ready}/batch59/auto/pull/remote_headless.tsv' 2>/dev/null || true" > "$GD/remote.tsv"      # verdicts of the helper test runners
  ssh -n -o BatchMode=yes "${src%%:*}" "cat '${rp%/ready}/batch59/publish_exceptions.tsv' 2>/dev/null || true" > "$GD/exceptions.tsv";; esac; done
if [ ! -d "$MAPSRC_REPO/.git" ] && [ $DRY = 0 ]; then
  GIT_LFS_SKIP_SMUDGE=1 git clone -q https://github.com/ut4-hub/ut4-map-sources.git "$MAPSRC_REPO"
fi
if [ -d "$MAPSRC_REPO/.git" ] && [ $DRY = 0 ]; then
  git -C "$MAPSRC_REPO" fetch -q origin; git -C "$MAPSRC_REPO" checkout -q -f -B mapsrc-59 "$(git -C "$MAPSRC_REPO" rev-parse -q --verify origin/mapsrc-59 >/dev/null 2>&1 && echo origin/mapsrc-59 || echo origin/main)"
fi
# current base-pak list per OS = the basepak-<plat>.txt asset on the client nightly release (cached per run)
base_rel() { case "$1" in linux) echo "${BASE_REL_LINUX:-client-linux-59-nightly}";; win) echo "${BASE_REL_WIN:-client-win-59-nightly}";; mac) echo "${BASE_REL_MAC:-client-mac-59-nightly}";; esac; }
base_sha() {
  local f="$STAGE/basepak-$1.txt"
  if [ ! -e "$f.tried" ]; then : > "$f.tried"; rm -f "$f"
    gh release download "$(base_rel "$1")" -R "${CLIENT_REPO:-ut4-hub/ut4-install}" -p "basepak-$1.txt" -O "$f" >/dev/null 2>&1 || rm -f "$f"; fi
  [ -s "$f" ] && shasum -a 256 "$f" | cut -d' ' -f1
}
rm -f "$STAGE"/basepak-*.tried
n_pend=0; n_hold=0; n_pak=0; n_arc=0; n_bun=0; n_src=0; n_fail=0
for rec in "$STAGE"/records/*/*.json; do
  [ -f "$rec" ] || continue
  eval "$(python3 - "$rec" <<'PY'
import json, sys, shlex
r = json.load(open(sys.argv[1]))
q = shlex.quote
print("MAP=%s STATUS=%s HOSTN=%s MSRC=%s GT=%s" % (q(r["map"]), q(r["status"]), q(r.get("host") or ""), q(r.get("mapsrc") or ""), q("")))
b = r.get("bundle") or {}
print("SNAME=%s" % q(r.get("source_name") or r["map"]))
print("BPATH=%s BSHA=%s BREF=%s" % (q(b.get("path") or ""), q(b.get("sha256") or ""), q(b.get("ref") or "")))
_pk = r.get("paks") or {}; _ll = (_pk.get("linux") or {}).get("level_sha256")
# a Mac/Windows pak whose level checksum is not the Linux pak's was cooked from another level: never published (paks without the field: the record's own time rule applies)
_bad = [k for k, v in _pk.items() if k != "linux" and _ll and v.get("level_sha256") and v["level_sha256"] != _ll]
print("PAKS=%s" % q(" ".join("%s|%s|%s|%s" % (k, v["path"], v["sha256"], v.get("base_sha256") or "none") for k, v in sorted(_pk.items()) if v.get("pak") != "FAILED" and k not in _bad)))
print("LVBAD=%s" % q(" ".join(_bad)))
print("RLSHA=%s" % q(((_pk.get("linux") or {}).get("sha256")) or ""))
print("REASON=%s" % q(str(r.get("reason") or "")[:200]))
print("PAKFAIL=%s" % q(" ".join("paks.%s.%s" % (k, f) for k, v in sorted(_pk.items()) for f in ("cook", "pak") if v.get(f) == "FAILED")))
PY
)"
  [ -n "$ONLY" ] && case "$ONLY" in *",$MAP,"*) ;; *) continue;; esac
  [ -z "$LVBAD" ] || { say "REFUSE $MAP $LVBAD: the pak was cooked from another level than the Linux pak (level checksums differ)"; n_hold=$((n_hold+1)); }
  if [ "$STATUS" = pending ]; then say "SKIP $MAP: pending: ${REASON:-no reason in the record}"; n_pend=$((n_pend+1)); continue; fi      # held: recorded in status-59 as pending, never published
  if [ "$STATUS" = ready ] && grep -Fqx -- "$MAP" <<<"$HELD"; then say "hold $MAP: hold file present"; n_hold=$((n_hold+1)); continue; fi
  if [ "$STATUS" != ready ]; then say "SKIP $MAP: status $STATUS: ${REASON:-no reason in the record}"; n_fail=$((n_fail+1)); continue; fi
  [ -z "$PAKFAIL" ] || say "SKIP $MAP: ready, but ${PAKFAIL} FAILED in the record (those paks are not published)"
  [ -n "$PAKS" ] || say "SKIP $MAP: ready, but the record has no pak that can be published"
  LSHA=$(for e in $PAKS; do case "$e" in linux\|*) r=${e#*|}; r=${r#*|}; echo "${r%%|*}";; esac; done)
  gl=$(python3 "$GATE" "$MAP" "$LSHA" --verdicts "$GD/headless.tsv,$GD/remote.tsv" --exceptions "$GD/exceptions.tsv" 2>&1) || { say "REFUSE $MAP: ${gl:-the gate gave no answer}"; n_hold=$((n_hold+1)); continue; }
  # ---- paks: fetch -> verify sha -> GitHub (helper) -> master archive on $ARCHIVE_HOST -> SHA256SUMS
  for e in $PAKS; do
    plat=${e%%|*}; rest=${e#*|}; ppath=${rest%%|*}; rest=${rest#*|}; psha=${rest%%|*}; pbase=${rest#*|}; pn=$(basename "$ppath")
    # Mac and Windows never go up alone: while the Linux pak of this record is not public (FAILED in the record, refused, held, upload failed), the others of the
    # same level wait (2026-12-26 FudgeFactory: Linux skipped for a FAILED cook status, the Mac pak of the new level went up; two levels online)
    if [ "$plat" = linux ]; then [ $DRY = 1 ] && DRYLIN="$MAP"
    elif [ -n "$RLSHA" ] && [ "$(st_get "pak:$MAP:linux")" != "$RLSHA" ] && [ "${DRYLIN:-}" != "$MAP" ]; then
      say "hold $MAP $plat: the Linux pak of this record (${RLSHA:0:12}) is not public; the other systems wait for it"; n_hold=$((n_hold+1)); continue; fi
    # a pak is only right for the client whose base pak it was packed against:
    # refuse anything not built against the CURRENT published base list for this OS
    want=$(base_sha "$plat")
    if [ -z "$want" ]; then say "hold $MAP $plat: no published basepak-$plat.txt on $(base_rel "$plat") yet"; n_hold=$((n_hold+1)); continue; fi
    if [ "$pbase" != "$want" ]; then say "REFUSE $MAP $plat: built against base ${pbase:0:12}, current is ${want:0:12} -> repack (rebake pak step) and rewrite the record"; n_hold=$((n_hold+1)); continue; fi
    up_done=0; ar_done=0
    [ "$(st_get "pak:$MAP:$plat")" = "$psha" ] && up_done=1
    [ "$(st_get "archive:$MAP:$plat")" = "$psha" ] && ar_done=1
    [ $up_done = 1 ] && [ $ar_done = 1 ] && continue
    case "$pn" in *-*) ;; *) say "SKIP $MAP $plat: pak name has no dash"; continue;; esac
    if [ ! -x "$HELPER" ]; then say "hold $MAP $plat pak (no $HELPER)"; continue; fi
    if [ $DRY = 1 ]; then say "DRY pak  $MAP $plat <- $HOSTN:$ppath (upload=$((1-up_done)) archive=$((1-ar_done)) -> $ARCHIVE_HOST:$ARCHIVE_DIR/$plat/)"; continue; fi
    mkdir -p "$STAGE/paks/$plat"; f="$STAGE/paks/$plat/$pn"
    case "$HOSTN" in local|"") cp "$ppath" "$f";; *) rsync -a "$HOSTN:$ppath" "$f";; esac || { say "FAIL fetch $MAP $plat"; continue; }
    [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" = "$psha" ] || { say "FAIL sha $MAP $plat (record and file differ)"; continue; }
    # a Mac/Windows pak is checked before any upload: readable, has the .umap and (when Linux has it) BuiltData, not under half the Linux size (pak_sanity.py; FR-Heist+ Windows went public with 1 entry)
    if [ "$plat" != linux ]; then
      LP=$(ls "$STAGE"/paks/linux/"$MAP"-*LinuxNoEditor.pak "$STAGE"/paks/linux/"$MAP"LinuxNoEditor.pak 2>/dev/null | head -n 1)
      san=$(python3 "$(dirname "${BASH_SOURCE[0]:-$0}")/pak_sanity.py" "$f" --linux "${LP:--}" 2>&1) || { say "$san"; n_hold=$((n_hold+1)); rm -f "$f"; continue; }
      # own imports against the pak plus the client's base list (pak_verify.sh, on the pak's own data): missing = refuse; an older level than the Linux pak = one line, no refusal
      BL="$STAGE/basepak-$plat.txt"
      if [ -s "$BL" ]; then
        ver=$(bash "$(dirname "${BASH_SOURCE[0]:-$0}")/pak_verify.sh" "$f" "$plat" "$BL" "${LP:--}" 2>&1) || { say "$ver"; n_hold=$((n_hold+1)); rm -f "$f"; continue; }
        say "$ver"
      else say "hold $MAP $plat: no base list to check the pak against"; n_hold=$((n_hold+1)); rm -f "$f"; continue; fi
    fi
    if [ $up_done = 0 ]; then
      if "$HELPER" "$plat" "$f"; then st_set "pak:$MAP:$plat" "$psha"; n_pak=$((n_pak+1)); say "pak  $MAP $plat published"; else say "FAIL publish $MAP $plat"; continue; fi
    fi
    # master copy: only after the upload succeeded; SHA256SUMS keeps one line per file name
    if rsync -a "$f" "$ARCHIVE_HOST:$ARCHIVE_DIR/$plat/$pn" && \
       ssh -n "$ARCHIVE_HOST" "cd '$ARCHIVE_DIR/$plat' && [ \"\$(sha256sum '$pn' | cut -d' ' -f1)\" = '$psha' ] && { touch SHA256SUMS; grep -v '  $pn\$' SHA256SUMS > SHA256SUMS.tmp; echo '$psha  $pn' >> SHA256SUMS.tmp; sort -k2 SHA256SUMS.tmp > SHA256SUMS; rm -f SHA256SUMS.tmp; }"; then
      st_set "archive:$MAP:$plat" "$psha"; n_arc=$((n_arc+1)); say "arch $MAP $plat -> $ARCHIVE_HOST:$ARCHIVE_DIR/$plat/"; rm -f "$f"
    else say "FAIL archive $MAP $plat"; fi
  done
  # ---- bundle
  DIGEST=""
  # an aliased map's source is already published under its source name (map_aliases.json): never a second time
  if [ "$SNAME" != "$MAP" ]; then say "source $MAP: published as $SNAME, not published again"; BPATH=""; MSRC=""; fi
  if [ -n "$BPATH" ] && ! [[ "$BREF" =~ ^ghcr\.io/ut4-hub/mapsrc:[a-z0-9][a-z0-9._-]*-v[0-9]+$ ]]; then
    say "REFUSE bundle $MAP: ref '$BREF' is not a tag of the one mapsrc package (ghcr.io/ut4-hub/mapsrc:<tag>-vN)"; n_hold=$((n_hold+1)); BPATH=""; MSRC=""
  fi
  if [ -n "$BPATH" ] && [ "$(st_get "bundle:$MAP")" != "$BSHA" ] && grep -rqs "\"sha256\": \"$BSHA\"" "$MAPSRC_REPO"/*/"$MAP"/mapsrc/bundle.json 2>/dev/null \
     && grep -qs '"published": true' "$MAPSRC_REPO"/*/"$MAP"/mapsrc/bundle.json 2>/dev/null; then
    say "bundle $MAP already published for these bytes (per the sources repo)"; [ $DRY = 1 ] || st_set "bundle:$MAP" "$BSHA"
  fi
  # a tag that the published list already has with another digest/content is never pushed over (2026-12-26: new content gets a new tag, ready_record.py / mapsrc.py next_ref)
  if [ -n "$BPATH" ] && [ "$(st_get "bundle:$MAP")" != "$BSHA" ] && [ -f "$MAPSRC_REPO/docs/data/mapsrc-published.tsv" ] \
     && awk -F'\t' -v r="$BREF" -v s="$BSHA" '$2==r && $4!=s {f=1} END{exit !f}' "$MAPSRC_REPO/docs/data/mapsrc-published.tsv"; then
    say "REFUSE bundle $MAP: tag $BREF is already published with other content (docs/data/mapsrc-published.tsv); it needs a new tag (-vN above), never an overwrite"; n_hold=$((n_hold+1)); BPATH=""; MSRC=""
  fi
  if [ -n "$BPATH" ] && [ "$(st_get "bundle:$MAP")" != "$BSHA" ]; then
    if [ $DRY = 1 ]; then say "DRY bundle $MAP -> $BREF"; else
      mkdir -p "$STAGE/bundles"; rsync -a "$HOSTN:$BPATH" "$STAGE/bundles/" && f="$STAGE/bundles/$(basename "$BPATH")" && \
      [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" = "$BSHA" ] && \
      { echo "${GH_TOKEN:-$(gh auth token)}" | oras login ghcr.io -u "${GH_USER:-ut4-hub}" --password-stdin >/dev/null 2>&1; \
        DIGEST=$(cd "$STAGE/bundles" && oras push "$BREF" --artifact-type application/vnd.ut4.mapsrc.v1 "$(basename "$f"):application/vnd.ut4.mapsrc.bundle.v1.tar+gzip" 2>&1 | grep -oE 'sha256:[0-9a-f]{64}' | tail -1); } 
      if [ -n "$DIGEST" ]; then st_set "bundle:$MAP" "$BSHA"; st_set "digest:$MAP" "$DIGEST"; n_bun=$((n_bun+1)); say "bundle $MAP $DIGEST"; rm -f "$f"; else say "FAIL bundle $MAP"; fi
    fi
  fi
  # ---- mapsrc text
  if [ -n "$MSRC" ]; then
    if [ $DRY = 1 ]; then say "DRY mapsrc $MAP <- $HOSTN:$MSRC"; else
      tmp="$STAGE/mapsrc/$MAP"; rm -rf "$tmp"; mkdir -p "$tmp"; rsync -a "$HOSTN:$MSRC/" "$tmp/" || { say "FAIL fetch mapsrc $MAP"; continue; }
      gt=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["gametype"])' "$tmp/map.json" 2>/dev/null); gt=${gt:-Other}
      d=$(st_get "digest:$MAP")
      [ -n "$d" ] && python3 - "$tmp/bundle.json" "$d" <<'PY'
import json, sys
b = json.load(open(sys.argv[1])); b["oci"]["digest"] = sys.argv[2]; b["oci"]["published"] = True
json.dump(b, open(sys.argv[1], "w"), sort_keys=True, ensure_ascii=False, indent=1); open(sys.argv[1], "a").write("\n")
PY
      # a bundle already published for these exact bytes keeps its recorded digest
      [ -f "$MAPSRC_REPO/$gt/$MAP/mapsrc/bundle.json" ] && python3 - "$MAPSRC_REPO/$gt/$MAP/mapsrc/bundle.json" "$tmp/bundle.json" <<'PY'
import json, sys
old = json.load(open(sys.argv[1])); new = json.load(open(sys.argv[2]))
if old.get("sha256") == new.get("sha256") and (old.get("oci") or {}).get("digest") and not (new.get("oci") or {}).get("digest") \
   and old["oci"].get("ref") == new["oci"].get("ref"):
    new["oci"] = old["oci"]
    json.dump(new, open(sys.argv[2], "w"), sort_keys=True, ensure_ascii=False, indent=1); open(sys.argv[2], "a").write("\n")
PY
      # copy only when the map code really differs from what the repo has (a drain with no news must not commit)
      if ! diff -rq "$tmp" "$MAPSRC_REPO/$gt/$MAP/mapsrc" >/dev/null 2>&1; then
        mkdir -p "$MAPSRC_REPO/$gt/$MAP"; rm -rf "$MAPSRC_REPO/$gt/$MAP/mapsrc"; cp -R "$tmp" "$MAPSRC_REPO/$gt/$MAP/mapsrc"; n_src=$((n_src+1))
      fi
      # the build file of this release (build_file.py, written beside the mapsrc folder at release): how the pak came to be, so the steps can be replayed; never a reason to hold the map
      bf="$STAGE/mapsrc/$MAP.build.json"; rm -f "$bf"
      if rsync -a "$HOSTN:$(dirname "$MSRC")/$MAP.build.json" "$bf" 2>/dev/null && python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$bf" 2>/dev/null; then
        if ! cmp -s "$bf" "$MAPSRC_REPO/$gt/$MAP/$MAP.build.json" 2>/dev/null; then mkdir -p "$MAPSRC_REPO/$gt/$MAP"; cp "$bf" "$MAPSRC_REPO/$gt/$MAP/$MAP.build.json"; n_src=$((n_src+1)); fi
      else say "note: no build file for $MAP yet"; fi
    fi
  fi
done
# ---- status-59.json from every record + what this state says is published
# Windows paks are cooked elsewhere from the hand-off folders: state = published (asset on the release) / cooked (win64/DONE on the share)
: "${HANDOFF:=$HOME/mnt/ut4-ddc/handoff}"
gh release view "${WIN_MAPS_REL:-maps-win-v2}" -R "${CLIENT_REPO:-ut4-hub/ut4-install}" --json assets -q '.assets[].name' > "$STAGE/win-assets.txt" 2>/dev/null || : > "$STAGE/win-assets.txt"
python3 - "$STAGE/records" "$STATE" "${MAPSRC_REPO}/docs/data/status-59.json" "$DRY" "$HANDOFF" "$STAGE/win-assets.txt" "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)" <<'PY'
import json, sys, glob, os, time
sys.path.insert(0, sys.argv[7]); import status_public    # the public file never carries host names, users, addresses or absolute paths (real names: hosts.local.env)
recs, state, out, dry = sys.argv[1], json.load(open(sys.argv[2])), sys.argv[3], sys.argv[4] == "1"
maps = {}
for f in sorted(glob.glob(os.path.join(recs, "*", "*.json"))):
    r = json.load(open(f)); m = r["map"]
    plats = {p: ("published" if state.get("pak:%s:%s" % (m, p)) == v["sha256"] else ("cooked" if v.get("pak") == "OK" else "failed"))
             for p, v in (r.get("paks") or {}).items()}
    for p in plats:
        if plats[p] == "published" and state.get("archive:%s:%s" % (m, p)) == r["paks"][p]["sha256"]: plats[p] = "published+archived"
    for p in list(plats):
        if plats[p].startswith("published") and not r["paks"][p].get("client_checked", False): plats[p] += " (not client-tested)"
    if m in maps:      # second record for the same map (another build host / OS): merge platforms
        maps[m]["platforms"].update(plats)
        if plats and maps[m]["status"] == "converted": maps[m]["status"] = "cooked"
        continue
    st = r["status"]
    maps[m] = {"status": {"ready": ("cooked" if plats else "converted"), "pending": "pending"}.get(st, "failed"), "reason": r.get("reason"),
               "engine": r.get("engine"), "origin": r.get("origin"), "platforms": plats, "checks": r.get("checks"),
               "mapsrc_bundle": state.get("digest:" + m), "built_utc": r.get("built_utc"),
               "public_name": r.get("public_name") or m, "source_name": r.get("source_name") or m, "utcc_id": r.get("utcc_id"),
               "author": r.get("author"), "level_author": r.get("level_author")}
# every map whose mapsrc is already in the sources repo is "converted" (map code exists), whether or not a 5.9 build record does
repo = os.path.dirname(os.path.dirname(os.path.dirname(out)))
for mj in sorted(glob.glob(os.path.join(repo, "*", "*", "mapsrc", "map.json"))):
    try: name = json.load(open(mj)).get("name") or os.path.basename(os.path.dirname(os.path.dirname(mj)))
    except Exception: continue
    if name not in maps:
        maps[name] = {"status": "converted", "reason": None, "engine": None, "origin": "mapsrc", "platforms": {}, "checks": None,
                      "mapsrc_bundle": state.get("digest:" + name), "built_utc": None}
handoff, win_assets = sys.argv[5], set(open(sys.argv[6]).read().split())
for m, e in maps.items():
    if e.get("status") in ("pending", "failed"): continue
    names = ("%s-WindowsNoEditor.pak" % m, "%s-Recovered-WindowsNoEditor.pak" % m)
    if any(n in win_assets for n in names): e["platforms"]["win"] = "published (not client-tested)"
    elif os.path.exists(os.path.join(handoff, m, "win64", "DONE")): e["platforms"]["win"] = "cooked"
    elif e["platforms"] and os.path.exists(os.path.join(handoff, m, "STAGED")): e["platforms"]["win"] = "staged"
maps = status_public.sanitize(maps)
_left = status_public.leaks(maps)
if _left:
    print("status-59: REFUSED, private details left after cleaning (%s); file not written" % "; ".join(_left[:5])); sys.exit(0)
doc = {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "engine": "5.9",
       "counts": {s: sum(1 for v in maps.values() if v["status"] == s) for s in ("converted", "cooked", "pending", "failed")}, "maps": maps}
print("status-59: %s" % doc["counts"])
if not dry and os.path.isdir(os.path.dirname(out)):
    try:
        prev = json.load(open(out)); same = {k: v for k, v in prev.items() if k != "generated_utc"} == {k: v for k, v in doc.items() if k != "generated_utc"}
    except Exception:
        same = False
    if same:
        print("status-59: unchanged (file left as is)")       # the timestamp alone is not a change worth a commit
    else:
        json.dump(doc, open(out, "w"), indent=1, sort_keys=True); open(out, "a").write("\n")
PY
if [ $DRY = 0 ] && [ -d "$MAPSRC_REPO/.git" ]; then
  git -C "$MAPSRC_REPO" add -A >/dev/null 2>&1
  if ! git -C "$MAPSRC_REPO" diff --cached --quiet; then
    git -C "$MAPSRC_REPO" commit -q -m "mapsrc + 5.9 status: publish batch ($n_src maps)" && git -C "$MAPSRC_REPO" push -q origin mapsrc-59 && say "pushed mapsrc-59"
  fi
fi
say "done: held/refused=$n_hold paks=$n_pak archived=$n_arc bundles=$n_bun mapsrc=$n_src pending-records=$n_pend failed-records=$n_fail dry=$DRY"
