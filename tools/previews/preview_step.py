#!/usr/bin/env python3
"""One unattended pass of the map preview clips (run from the publish loop; safe to run any time).

Collects finished clips from the GPU hosts, commits them to ut4-map-sources (docs/previews/video/,
docs/data/videos-59.json), checks that they are live, then gives every published map that has no
clip for its current pak to a host and starts that host's preview_worker.sh.  A new or rebuilt pak
has a new sha256, so it gets a new clip by itself.

Env: PREVIEW_HOSTS "ssh-target[:weight] ..."   PREVIEW_STATE local state dir (default ./preview-state)
     PREVIEW_REMOTE work dir on the hosts (default /mnt/nvme/ut4/previews)
Options: --plan prints the work list and changes nothing.
"""
import fcntl, json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.abspath(os.environ.get("PREVIEW_STATE", "preview-state"))
REMOTE = os.environ.get("PREVIEW_REMOTE", "/mnt/nvme/ut4/previews")
SITE = "https://ut4-hub.github.io/ut4-map-sources/"
REPO = "ut4-hub/ut4-map-sources"
CLONE = os.path.join(STATE, "ut4-map-sources")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=kw.pop("timeout", 600), **kw)


def must(cmd, **kw):
    r = sh(cmd, **kw)
    if r.returncode:
        raise RuntimeError("%s: %s" % (" ".join(cmd[:4]), (r.stderr or r.stdout).strip()[-300:]))
    return r.stdout


def clone():
    if not os.path.isdir(os.path.join(CLONE, ".git")):
        env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
        must(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", "https://github.com/%s.git" % REPO, CLONE], env=env)
        must(["git", "-C", CLONE, "sparse-checkout", "set", "docs/data", "docs/previews/video"], env=env)
    must(["git", "-C", CLONE, "fetch", "-q", "origin", "main"])
    must(["git", "-C", CLONE, "reset", "-q", "--hard", "origin/main"], env=dict(os.environ, GIT_LFS_SKIP_SMUDGE="1"))


def load(path, default):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def published():
    """-> (work list [(key, map, sha, url)], {key: sha}, maps without a card)"""
    rel = json.loads(must(["gh", "api", "repos/ut4-hub/ut4-install/releases/tags/maps-linux-v2"]))
    assets = [json.loads(line) for line in must(["gh", "api", "--paginate", "repos/ut4-hub/ut4-install/releases/%d/assets?per_page=100" % rel["id"],
                                                 "--jq", ".[]|{name,digest,browser_download_url}"]).splitlines() if line.strip()]
    cards = load(os.path.join(CLONE, "docs/data/maps.json"), {})["maps"]
    status = load(os.path.join(CLONE, "docs/data/status-59.json"), {}).get("maps", {})
    by = {}
    for m in cards:
        for n in [m["name"]] + (m.get("variants") or []):
            l = by.setdefault(n.lower(), [])
            if m not in l:
                l.append(m)
    rank = lambda m: (0 if m.get("bucket") in ("epic", "repo") else 2) + (1 if m.get("status") == "todo" else 0)
    work, shas, nocard = [], {}, []
    for a in assets:
        mm = re.match(r"(.+)-LinuxNoEditor\.pak$", a["name"])
        if not mm or not str(a.get("digest")).startswith("sha256:"):
            continue
        name = re.sub(r"-Recovered$", "", mm.group(1), flags=re.I)
        card = min(by.get(name.lower(), []), key=rank, default=None)
        if card and card.get("orig"):
            continue
        if not card:
            nocard.append(name)
        sha = a["digest"][7:]
        work.append((name, name, sha, a["browser_download_url"]))
        shas[name] = sha
    order = {"FR": 0, "CTF": 1}
    work.sort(key=lambda w: (order.get(w[0].split("-")[0], 2), w[0].lower()))
    # a status record that says published while there is no pak cannot be filmed: report it
    have = {k.lower() for k in shas}
    gone = [n for n, e in status.items() if e.get("status") == "cooked" and n.lower() not in have
            and not min(by.get(n.lower(), []), key=rank, default={}).get("orig")]
    if gone:
        print("cooked in status-59 but no public Linux pak: %s" % " ".join(sorted(gone)))
    return work, shas, nocard


def hosts():
    out = []
    for h in os.environ.get("PREVIEW_HOSTS", "").split():
        t, _, w = h.partition(":")
        out.append((t, int(w or 1)))
    return out


def collect(shas):
    new = {}
    for h, _ in hosts():
        d = os.path.join(STATE, "in", re.sub(r"\W", "_", h))
        os.makedirs(d, exist_ok=True)
        r = sh(["rsync", "-a", "--delete", "-e", " ".join(SSH), "--include=*.mp4", "--include=*.jpg", "--include=*.sha",
                "--exclude=*", "%s:%s/out/" % (h, REMOTE), d + "/"])
        if r.returncode:
            print("collect %d failed: %s" % (hosts().index((h, _)), r.stderr.strip()[-200:]))
        for f in os.listdir(d):
            if f.endswith(".sha"):
                key = f[:-4]
                sha = open(os.path.join(d, f)).read().strip()
                if sha == shas.get(key) and all(os.path.isfile(os.path.join(d, key + e)) for e in (".mp4", ".jpg")):
                    new[key] = (sha, os.path.join(d, key))
    return new


def publish(new):
    index = os.path.join(CLONE, "docs/data/videos-59.json")
    for attempt in range(4):
        clone()
        doc = load(index, {})
        todo = {k: v for k, v in new.items() if doc.get(k, {}).get("pak_sha256") != v[0]}
        if not todo:
            return []
        os.makedirs(os.path.join(CLONE, "docs/previews/video"), exist_ok=True)
        for key, (sha, src) in todo.items():
            for ext in (".mp4", ".jpg"):
                shutil.copyfile(src + ext, os.path.join(CLONE, "docs/previews/video", key + ext))
            doc[key] = {"mp4": "previews/video/%s.mp4" % key, "poster": "previews/video/%s.jpg" % key, "pak_sha256": sha}
        with open(index, "w") as f:
            json.dump(dict(sorted(doc.items())), f, indent=1)
            f.write("\n")
        must(["git", "-C", CLONE, "add", "--sparse", "docs/previews/video", "docs/data/videos-59.json"])
        must(["git", "-C", CLONE, "commit", "-q", "-m", "catalog: preview clips (%d maps)" % len(todo)])
        if sh(["git", "-C", CLONE, "push", "-q", "origin", "HEAD:main"]).returncode == 0:
            return sorted(todo)
        time.sleep(10)
    raise RuntimeError("push refused four times")


def verify():
    """every listed clip once on the live site: index entry, video and poster with the committed sizes"""
    seen_path = os.path.join(STATE, "verified.json")
    seen = load(seen_path, {})
    try:
        live = json.load(urllib.request.urlopen(SITE + "data/videos-59.json?t=%d" % time.time(), timeout=30))
    except Exception as ex:
        print("live index not there yet (%s)" % ex)
        return
    bad = []
    for key, e in live.items():
        if seen.get(key) == e["pak_sha256"]:
            continue
        ok = True
        for field in ("mp4", "poster"):
            local = os.path.join(CLONE, "docs", e[field])
            try:
                url = SITE + urllib.parse.quote(e[field]) + "?v=" + e["pak_sha256"][:8]
                data = urllib.request.urlopen(url, timeout=60).read()
                ok &= os.path.isfile(local) and data == open(local, "rb").read()
            except Exception:
                ok = False
        if ok:
            seen[key] = e["pak_sha256"]
        else:
            bad.append(key)
    json.dump(seen, open(seen_path, "w"), indent=0)
    print("live and verified: %d of %d%s" % (len(seen), len(live), (" ; not yet: " + " ".join(bad[:8])) if bad else ""))


def assign(work):
    doc = load(os.path.join(CLONE, "docs/data/videos-59.json"), {})
    pending = [w for w in work if doc.get(w[0], {}).get("pak_sha256") != w[2]]
    up = []
    for h, weight in hosts():
        r = sh(SSH + [h, "mkdir -p %s/bin %s/out && cat %s/current 2>/dev/null; echo ---; cat %s/failed.tsv 2>/dev/null; true" % ((REMOTE,) * 4)])
        if r.returncode:
            continue
        cur, _, failed = r.stdout.partition("---\n")
        up.append((h, weight, cur.strip(), failed))
    if not up:
        print("no host reachable")
        return pending, []
    counts = {}
    for _, _, _, failed in up:
        for line in failed.splitlines():
            p = line.split("\t")
            if len(p) > 3:
                counts[(p[0], p[1])] = counts.get((p[0], p[1]), 0) + 1
    dead = [w for w in pending if counts.get((w[0], w[2]), 0) >= 2]
    busy = {c for _, _, c, _ in up}
    lists = {h: [w for w in pending if w[0] == c] for h, _, c, _ in up}
    slots = [h for h, weight, _, _ in up for _ in range(weight)]
    i = 0
    for w in pending:
        if w[0] not in busy and w not in dead:
            lists[slots[i % len(slots)]].append(w)
            i += 1
    for h, _, _, _ in up:
        must(["rsync", "-a", "-e", " ".join(SSH), HERE + "/", "%s:%s/bin/" % (h, REMOTE)])
        must(SSH + [h, "cat > %s/todo.tmp && mv %s/todo.tmp %s/todo.tsv" % ((REMOTE,) * 3)],
             input="".join("\t".join(w) + "\n" for w in lists[h]))
        if lists[h]:
            must(SSH + [h, "cd %s || exit 1; if [ ! -e STOP ]; then setsid nohup bash bin/preview_worker.sh . >> worker.out 2>&1 < /dev/null & fi" % REMOTE])
    return pending, dead


def main():
    os.makedirs(STATE, exist_ok=True)
    lock = open(os.path.join(STATE, "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return
    clone()
    work, shas, nocard = published()
    if "--plan" in sys.argv:
        for w in work:
            print(w[0])
        print("maps: %d (%s)" % (len(work), ", ".join("%s %d" % (p, sum(w[0].split("-")[0].upper() == p for w in work)) for p in ("FR", "CTF", "DM"))))
        print("without a card: %d %s" % (len(nocard), " ".join(nocard)))
        return
    done = publish(collect(shas))
    if done:
        print("published %d: %s" % (len(done), " ".join(done)))
        time.sleep(90)          # Pages rebuild
    verify()
    pending, dead = assign(work)
    print("published maps %d, clips missing or stale %d, given up %d%s" % (len(work), len(pending), len(dead), (": " + " ".join(w[0] for w in dead)) if dead else ""))


if __name__ == "__main__":
    main()
