#!/usr/bin/env python3
"""utcc_migrate_repos.py [--live] [--verify] [--state FILE] [--config utcc_repos.json]

Move every map that sits in the WRONG gametype repo to the repo the table (utcc_repos.json) names for its gametype.
The gametype of a published map is its top folder (<Gametype>/<Map>/mapsrc), so the plan is read from the local
clones alone: clone of repo A holds <G>/<M>, the table sends gametype G to repo B != A  =>  move A -> B, same path.

DRY BY DEFAULT: prints the plan and the counts per move (from -> to); runs no git command that writes, touches no file.
--live, in this order (no force-push, no history rewrite; stops at the first failure, and every step is safe to repeat):
  0. refuses while a publish_utcc.sh is running or a clone has uncommitted changes
  1. git fetch in every clone; the three gametype clones must equal their remote branch (fast-forwarded if only behind);
     the index clone (ut4-map-sources) is rebased onto its remote branch if it holds unpushed commits
  2. destination repos first: copy <G>/<M> in, one commit per destination, push
  3. only then the source repos: git rm <G>/<M>, one commit per source, push
  4. ut4-map-sources: <G>/<M>/index.json of each moved map gets the new source.repo / source.url (one commit, push);
     a map with no index entry yet is left to the next publish_utcc.sh run, which writes it with the new table
  5. the state file (publish_utcc.sh's $STATE): mapsrc:/path:/index: values of the moved maps get the new repo, so the
     next run sees them unchanged; the old file is kept as <state>.before-migrate-<utc>
--verify: for every map the plan WOULD move or (after a live run, from the state backup list) HAS moved: the index
entry's source.repo/path must exist in that repo's remote branch and be absent from the other two.
Clones: as publish_utcc.sh (UTCC_REPOS_DIR or UTCC_REPO_CTF/DM/MISC, MAPSRC_REPO).  No credentials here.
"""
import os, sys, json, shutil, subprocess, collections, time, filecmp
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import utcc_lib

def opt(args, name, default=None):
    if name in args:
        i = args.index(name); v = args[i + 1]; del args[i:i + 2]; return v
    return default

def git(clone, *a, check=True, live_only=True):
    if live_only and not LIVE:
        raise SystemExit("BUG: a writing git command in dry mode: git %s" % " ".join(a))
    r = subprocess.run(["git", "-C", clone] + list(a), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit("STOP: git -C %s %s failed: %s" % (clone, " ".join(a), (r.stderr or r.stdout).strip()[-300:]))
    return r

def gitq(clone, *a):
    """read-only query, allowed in dry mode"""
    return git(clone, *a, check=False, live_only=False)

def plan_moves(cfg, env=None):
    """[(map, gametype path 'G/M', from key, to key)] from the local clones"""
    moves = []
    for key, ent in sorted(cfg["repos"].items()):
        clone = utcc_lib.clone_path(ent, env)
        if not os.path.isdir(clone): continue
        for g in sorted(os.listdir(clone)):
            if g.startswith(".") or not os.path.isdir(os.path.join(clone, g)): continue
            for m in sorted(os.listdir(os.path.join(clone, g))):
                if not os.path.isdir(os.path.join(clone, g, m, "mapsrc")): continue
                want = utcc_lib.repo_for(m, g, cfg, env)
                if want["key"] != key: moves.append((m, "%s/%s" % (g, m), key, want["key"]))
    return moves

def same_tree(a, b):
    c = filecmp.dircmp(a, b)
    if c.left_only or c.right_only or c.funny_files: return False
    _m, mis, err = filecmp.cmpfiles(a, b, c.common_files, shallow=False)
    return not mis and not err and all(same_tree(os.path.join(a, d), os.path.join(b, d)) for d in c.common_dirs)

def index_clone(cfg, env=None):
    env = os.environ if env is None else env; c = cfg["index"]
    return env.get(c.get("clone_env") or "", "") or os.path.expanduser("~/workspace/ut4-map-sources-publish")

def retarget_index(path, new):
    """point an index entry at the repo it now lives in; -> True when the file changed"""
    e = json.load(open(path, encoding="utf-8")); s = e.get("source") or {}
    want = dict(s, repo=new["repo"], branch=new["branch"], url="https://github.com/%s/tree/%s/%s" % (new["repo"], new["branch"], s.get("path") or (new["path"] + "/mapsrc")))
    if want == s: return False
    e["source"] = want
    open(path, "w", encoding="utf-8").write(json.dumps(e, indent=1, sort_keys=True, ensure_ascii=False) + "\n"); return True

def retarget_state(state, moves, cfg):
    """state dict -> number of values changed (mapsrc:<M> = TSHA|REPO|PATH|DIGEST, path:<M> = REPO|PATH, index:<M> = TSHA|BSHA|DIGEST|REPO|PATH)"""
    n = 0
    for m, path, _f, t in moves:
        repo = cfg["repos"][t]["repo"]
        for k, i in (("mapsrc:" + m, 1), ("path:" + m, 0), ("index:" + m, 3)):
            v = state.get(k)
            if not v: continue
            p = v.split("|")
            if len(p) > i and p[i] != repo:
                p[i] = repo; state[k] = "|".join(p); n += 1
    return n

def main():
    global LIVE
    args = sys.argv[1:]; LIVE = "--live" in args; verify = "--verify" in args
    cfg = utcc_lib.load_config(opt(args, "--config")); statep = opt(args, "--state") or os.environ.get("STATE") or os.path.expanduser("~/.ut4-publish-utcc.json")
    listp = opt(args, "--moved-list")
    R = {k: dict(e, key=k, clone=utcc_lib.clone_path(e)) for k, e in cfg["repos"].items()}
    IC = index_clone(cfg); I = cfg["index"]
    moves = plan_moves(cfg)
    if listp and os.path.exists(listp):                     # --verify after a live run: the maps that run moved
        moves = [tuple(l.rstrip("\n").split("\t")) for l in open(listp) if l.strip()]
    cnt = collections.Counter((f, t) for _m, _p, f, t in moves)
    for m, p, f, t in moves: print("%s %-44s %s -> %s" % ("MOVED" if listp else ("move " if LIVE else "DRY move"), p, R[f]["repo"], R[t]["repo"]))
    for (f, t), n in sorted(cnt.items()): print("COUNT %s -> %s: %d" % (R[f]["repo"], R[t]["repo"], n))
    print("TOTAL maps to move: %d   (clones: %s; index clone: %s; state: %s)" % (len(moves), ", ".join("%s=%s" % (k, r["clone"]) for k, r in sorted(R.items())), IC, statep))
    if verify:
        bad = 0
        for m, p, f, t in moves:
            ip = os.path.join(IC, p, "index.json"); src = (json.load(open(ip)).get("source") or {}) if os.path.exists(ip) else None
            where = [k for k, r in sorted(R.items()) if gitq(r["clone"], "cat-file", "-e", "%s/%s:%s/mapsrc/bundle.json" % (r["remote"], r["branch"], p)).returncode == 0]
            ok = where == [t] and (src is None or (src.get("repo") == R[t]["repo"] and src.get("path") == p + "/mapsrc"))
            pushed = src is not None and gitq(IC, "diff", "--quiet", "%s/%s" % (I["remote"], I["branch"]), "--", p + "/index.json").returncode == 0
            bad += not ok
            print("VERIFY %-44s in remote branch of: %s | index entry: %s%s -> %s" % (p, ",".join(where) or "none", "%s %s" % (src.get("repo"), src.get("path")) if src else "none yet (next publish run writes it)",
                  "" if src is None else (" (pushed)" if pushed else " (NOT pushed yet)"), "OK" if ok else "NOT MIGRATED"))
        print("VERIFY done: %d maps, %d not at their table repo" % (len(moves), bad)); sys.exit(1 if bad else 0)
    if not LIVE or not moves:
        print("dry run: nothing was changed" if not LIVE else "nothing to move"); return
    # ---- 0. guards
    if subprocess.run(["pgrep", "-f", "publish_utcc.sh"], capture_output=True).returncode == 0: raise SystemExit("STOP: a publish_utcc.sh is running")
    for r in list(R.values()) + [dict(clone=IC)]:
        if not os.path.isdir(os.path.join(r["clone"], ".git")): raise SystemExit("STOP: no clone at %s" % r["clone"])
        if git(r["clone"], "status", "--porcelain").stdout.strip(): raise SystemExit("STOP: uncommitted changes in %s" % r["clone"])
    # ---- 1. fetch; gametype clones must be their remote branch
    for r in R.values():
        git(r["clone"], "fetch", "-q", r["remote"]); git(r["clone"], "merge", "-q", "--ff-only", "%s/%s" % (r["remote"], r["branch"]))
        if git(r["clone"], "rev-parse", "HEAD").stdout != git(r["clone"], "rev-parse", "%s/%s" % (r["remote"], r["branch"])).stdout:
            raise SystemExit("STOP: %s has commits that are not on %s/%s" % (r["clone"], r["remote"], r["branch"]))
    moves = plan_moves(cfg)                                 # the plan of the fetched trees
    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    listp = statep + ".moved-" + ts + ".tsv"; open(listp, "w").write("".join("\t".join(x) + "\n" for x in moves)); print("moved-list: %s" % listp)
    # ---- 2. destinations
    for t in sorted(set(x[3] for x in moves)):
        d = R[t]; n = 0
        for m, p, f, _t in [x for x in moves if x[3] == t]:
            src, dst = os.path.join(R[f]["clone"], p), os.path.join(d["clone"], p)
            if os.path.isdir(dst):
                if not same_tree(src, dst): raise SystemExit("STOP: %s exists in %s with other content" % (p, d["repo"]))
            else:
                os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copytree(src, dst)
            git(d["clone"], "add", "-A", "--", p); n += 1
        if git(d["clone"], "diff", "--cached", "--quiet", check=False).returncode != 0:
            git(d["clone"], "commit", "-q", "-m", "UTCC mapsrc: %d maps moved here from the other gametype repos (routing by gametype, not by name prefix)" % n)
        git(d["clone"], "push", "-q", d["remote"], "HEAD:%s" % d["branch"]); print("pushed destination %s (%d maps)" % (d["repo"], n))
    # ---- 3. sources
    for f in sorted(set(x[2] for x in moves)):
        s = R[f]; mine = [x for x in moves if x[2] == f]
        for m, p, _f, t in mine: git(s["clone"], "rm", "-q", "-r", "--", p)
        git(s["clone"], "commit", "-q", "-m", "UTCC mapsrc: %d maps moved to their gametype repo (%s)" % (len(mine), ", ".join(sorted(set(R[x[3]]["repo"] for x in mine)))))
        git(s["clone"], "push", "-q", s["remote"], "HEAD:%s" % s["branch"]); print("pushed source %s (%d maps removed)" % (s["repo"], len(mine)))
    # ---- 4. index entries
    git(IC, "fetch", "-q", I["remote"])
    if git(IC, "rev-parse", "-q", "--verify", "%s/%s" % (I["remote"], I["branch"]), check=False).returncode == 0:
        r = git(IC, "rebase", "-q", "%s/%s" % (I["remote"], I["branch"]), check=False)
        if r.returncode != 0:
            git(IC, "rebase", "--abort", check=False); raise SystemExit("STOP after the repo moves: %s does not rebase onto %s/%s; index entries and state NOT updated: run again" % (IC, I["remote"], I["branch"]))
    n = 0
    for m, p, f, t in moves:
        ip = os.path.join(IC, p, "index.json")
        if os.path.exists(ip) and retarget_index(ip, dict(R[t], path=p)): git(IC, "add", "--", p + "/index.json"); n += 1
    if n: git(IC, "commit", "-q", "-m", "UTCC index: %d maps now in their gametype repo" % n)
    if git(IC, "rev-parse", "HEAD").stdout != gitq(IC, "rev-parse", "%s/%s" % (I["remote"], I["branch"])).stdout:
        git(IC, "push", "-q", I["remote"], "HEAD:%s" % I["branch"])
    print("index entries updated: %d (of %d moved maps; the rest have none yet)" % (n, len(moves)))
    # ---- 5. state
    if os.path.exists(statep):
        st = json.load(open(statep)); shutil.copy2(statep, statep + ".before-migrate-" + ts)
        c = retarget_state(st, moves, cfg); json.dump(st, open(statep, "w"), indent=1); print("state: %d values retargeted (backup %s)" % (c, statep + ".before-migrate-" + ts))
    print("MIGRATED %d maps; verify with: --verify --moved-list %s" % (len(moves), listp))

LIVE = False
if __name__ == "__main__":
    main()
