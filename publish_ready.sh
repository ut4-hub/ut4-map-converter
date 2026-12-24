#!/usr/bin/env bash
# publish_ready.sh [--dry-run] [--only A,B] <user@host:/path/to/ready> [more ready dirs...]
# DRAIN the per-map ready records (ready_record.py) and publish what they point at.
# Run by the holder of the publishing authority, on the Mac (signing key + gh):
#   paks    -> ut4-install scripts/publish-map-pak.sh <linux|mac|win> <pak>   (maps-<plat>-v2)
#   bundle  -> oras push <ref> (ghcr.io/ut4-hub/mapsrc:<map>-v1); digest recorded in bundle.json
#   mapsrc  -> <Gametype>/<Map>/mapsrc in ut4-map-sources, branch mapsrc-59, pushed (no PR/merge here)
#   status  -> docs/data/status-59.json regenerated from every record seen
# Idempotent: $STATE (default ~/.ut4-publish-59.json) remembers pak/bundle sha256 and mapsrc
# commits already published; reruns skip them.  Failed records are never published, only recorded.
# Env: UT4_INSTALL (clone with scripts/publish-map-pak.sh), MAPSRC_REPO (ut4-map-sources clone),
#      GH_TOKEN for oras (defaults to `gh auth token`, never written to disk).
set -uo pipefail
DRY=0; ONLY=""; SRCS=()
while [ $# -gt 0 ]; do case "$1" in --dry-run) DRY=1; shift;; --only) ONLY=",$2,"; shift 2;; *) SRCS+=("$1"); shift;; esac; done
[ ${#SRCS[@]} -gt 0 ] || { sed -n '2,14p' "$0"; exit 2; }
: "${UT4_INSTALL:=$HOME/workspace/ut4-install}" "${MAPSRC_REPO:=$HOME/workspace/ut4-map-sources-publish}" "${STATE:=$HOME/.ut4-publish-59.json}"
: "${STAGE:=${TMPDIR:-/tmp}/ut4-publish-stage}"
HELPER="$UT4_INSTALL/scripts/publish-map-pak.sh"
mkdir -p "$STAGE/records"; [ -f "$STATE" ] || echo '{}' > "$STATE"
say() { echo "$(date +%T) $*"; }
st_get() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$STATE" "$1"; }
st_set() { [ $DRY = 1 ] && return 0; python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d[sys.argv[2]]=sys.argv[3]; json.dump(d,open(sys.argv[1],"w"),indent=1)' "$STATE" "$1" "$2"; }
for src in "${SRCS[@]}"; do rsync -a "$src/" "$STAGE/records/$(echo "$src" | tr -c 'A-Za-z0-9\n' '_')/" 2>/dev/null || say "WARN: cannot read $src"; done
if [ ! -d "$MAPSRC_REPO/.git" ] && [ $DRY = 0 ]; then
  GIT_LFS_SKIP_SMUDGE=1 git clone -q https://github.com/ut4-hub/ut4-map-sources.git "$MAPSRC_REPO"
fi
if [ -d "$MAPSRC_REPO/.git" ] && [ $DRY = 0 ]; then
  git -C "$MAPSRC_REPO" fetch -q origin; git -C "$MAPSRC_REPO" checkout -q -B mapsrc-59 "$(git -C "$MAPSRC_REPO" rev-parse -q --verify origin/mapsrc-59 >/dev/null 2>&1 && echo origin/mapsrc-59 || echo origin/main)"
fi
n_pak=0; n_bun=0; n_src=0; n_fail=0
for rec in "$STAGE"/records/*/*.json; do
  [ -f "$rec" ] || continue
  eval "$(python3 - "$rec" <<'PY'
import json, sys, shlex
r = json.load(open(sys.argv[1]))
q = shlex.quote
print("MAP=%s STATUS=%s HOSTN=%s MSRC=%s GT=%s" % (q(r["map"]), q(r["status"]), q(r.get("host") or ""), q(r.get("mapsrc") or ""), q("")))
b = r.get("bundle") or {}
print("BPATH=%s BSHA=%s BREF=%s" % (q(b.get("path") or ""), q(b.get("sha256") or ""), q(b.get("ref") or "")))
print("PAKS=%s" % q(" ".join("%s|%s|%s" % (k, v["path"], v["sha256"]) for k, v in sorted((r.get("paks") or {}).items()) if v.get("pak") != "FAILED")))
PY
)"
  [ -n "$ONLY" ] && case "$ONLY" in *",$MAP,"*) ;; *) continue;; esac
  if [ "$STATUS" != ready ]; then n_fail=$((n_fail+1)); continue; fi
  # ---- paks
  for e in $PAKS; do
    plat=${e%%|*}; rest=${e#*|}; ppath=${rest%%|*}; psha=${rest#*|}
    [ "$(st_get "pak:$MAP:$plat")" = "$psha" ] && continue
    case "$(basename "$ppath")" in *-*) ;; *) say "SKIP $MAP $plat: pak name has no dash"; continue;; esac
    if [ ! -x "$HELPER" ]; then say "hold $MAP $plat pak (no $HELPER yet)"; continue; fi
    if [ $DRY = 1 ]; then say "DRY pak  $MAP $plat <- $HOSTN:$ppath"; continue; fi
    mkdir -p "$STAGE/paks/$plat"; rsync -a "$HOSTN:$ppath" "$STAGE/paks/$plat/" || { say "FAIL fetch $MAP $plat"; continue; }
    f="$STAGE/paks/$plat/$(basename "$ppath")"
    [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" = "$psha" ] || { say "FAIL sha $MAP $plat"; continue; }
    if "$HELPER" "$plat" "$f"; then st_set "pak:$MAP:$plat" "$psha"; n_pak=$((n_pak+1)); say "pak  $MAP $plat published"; rm -f "$f"; else say "FAIL publish $MAP $plat"; fi
  done
  # ---- bundle
  DIGEST=""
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
      mkdir -p "$MAPSRC_REPO/$gt/$MAP"; rm -rf "$MAPSRC_REPO/$gt/$MAP/mapsrc"; cp -R "$tmp" "$MAPSRC_REPO/$gt/$MAP/mapsrc"; n_src=$((n_src+1))
    fi
  fi
done
# ---- status-59.json from every record + what this state says is published
python3 - "$STAGE/records" "$STATE" "${MAPSRC_REPO}/docs/data/status-59.json" "$DRY" <<'PY'
import json, sys, glob, os, time
recs, state, out, dry = sys.argv[1], json.load(open(sys.argv[2])), sys.argv[3], sys.argv[4] == "1"
maps = {}
for f in sorted(glob.glob(os.path.join(recs, "*", "*.json"))):
    r = json.load(open(f)); m = r["map"]
    plats = {p: ("published" if state.get("pak:%s:%s" % (m, p)) == v["sha256"] else ("cooked" if v.get("pak") == "OK" else "failed"))
             for p, v in (r.get("paks") or {}).items()}
    maps[m] = {"status": "failed" if r["status"] != "ready" else ("cooked" if plats else "converted"), "reason": r.get("reason"),
               "engine": r.get("engine"), "origin": r.get("origin"), "platforms": plats, "checks": r.get("checks"),
               "mapsrc_bundle": state.get("digest:" + m), "built_utc": r.get("built_utc")}
doc = {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "engine": "5.9",
       "counts": {s: sum(1 for v in maps.values() if v["status"] == s) for s in ("converted", "cooked", "failed")}, "maps": maps}
print("status-59: %s" % doc["counts"])
if not dry and os.path.isdir(os.path.dirname(out)):
    json.dump(doc, open(out, "w"), indent=1, sort_keys=True); open(out, "a").write("\n")
PY
if [ $DRY = 0 ] && [ -d "$MAPSRC_REPO/.git" ]; then
  git -C "$MAPSRC_REPO" add -A >/dev/null 2>&1
  if ! git -C "$MAPSRC_REPO" diff --cached --quiet; then
    git -C "$MAPSRC_REPO" commit -q -m "mapsrc + 5.9 status: publish batch ($n_src maps)" && git -C "$MAPSRC_REPO" push -q origin mapsrc-59 && say "pushed mapsrc-59"
  fi
fi
say "done: paks=$n_pak bundles=$n_bun mapsrc=$n_src failed-records=$n_fail dry=$DRY"
