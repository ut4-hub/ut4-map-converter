#!/usr/bin/env python3
"""map_account.py <Map> --work <work dir> [--pak <Linux pak>] [--out <dir>] [--tsv]   -- the account of one converted map: what the author put into the map and what the saved level holds.

Offline, read only: the author's dump (<Map>-actors.json), the accounting the census wrote (<Map>-accounting.json: why a class is replaced / left out) and the SAVED LEVEL
(the umap + uexp inside the Linux pak, read by pak_level_compare / cooked_pkg: no editor, no property decoder).  REPORT ONLY: no gate, nothing waits for it.

Per map one table, every row says converted / replaced (by what) / left out (why) / UNACCOUNTED / NOT COUNTED:
  objects      the author's level actors per class against the actors of that class in the saved level (count against count).  Short = fewer in the level:
               the reason comes from the accounting (editor-only, known gap, substituted by a leg, handled but not in the level = CLAIMED-NOT-IN-LEVEL), none = UNACCOUNTED.
  components   the same for component classes (StaticMeshComponent, lights, audio ...).
  meshes       the author's StaticMesh references (component by component) against the references in the saved level, name for name (the converter's _N copies count as the original).
  scripts      the level-script class: present in the dump; its events/graph are NOT COUNTED (the dump holds only the class reference).
  settings     properties that differ from the class default: NOT COUNTED (cooked properties are unversioned and no reader exists here; volumes: volume_credit.py).
  assets       the map-pak / base asset census (mappak_assets): NOT COUNTED when the dumper census was not an input of the accounting.
  sublevels    streaming levels of the author against the level.
A missing input is never read as zero losses: the row says NOT COUNTED and the total line says how many rows were not counted.
Exit 0 always (report only); 2 = no author dump or no readable level at all.
"""
import argparse, collections, importlib.util, json, os, re, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

def _load(name):
    sp = importlib.util.spec_from_file_location(name + "_ma", os.path.join(HERE, name + ".py")); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m

# classes of the level that the converter does not place as actors and that carry no play or look of the map (the registry's editor-only list is read too)
STRUCTURAL = {"ModelComponent", "Level", "World", "WorldSettings", "UTWorldSettings", "Package", "MetaData", "ObjectRedirector"}
# what makes a class matter for play (the rest is looks)
PLAY_WORDS = ("Volume", "Pickup", "Door", "Pad", "Lift", "Teleport", "Spawner", "Delivery", "PlayerStart", "Start", "Trigger", "Weapon", "Armor", "Health", "Jump", "Blocking",
              "Flag", "Objective", "Matinee", "Mover", "Elevator", "Blitz", "Rally", "Shield", "Base", "Zone", "Kill", "Water", "Pain", "Physics", "Navigation", "PathNode", "ReachSpec")

def ckey(e):
    """class name of an author dump entry: the Type, or for 'UObject' (Blueprint classes) the class name of ClassPath"""
    t = str(e.get("Type") or "")
    if t in ("UObject", ""):
        cp = str(e.get("ClassPath") or "")
        return cp.rsplit(".", 1)[-1] if cp else "UObject"
    return t

def mesh_of(entry):
    p = (entry.get("Properties") or {}).get("StaticMesh")
    if isinstance(p, dict):
        m = re.search(r"'([^'.]+)'?\s*$", str(p.get("ObjectName", ""))) or re.search(r"([A-Za-z0-9_]+)'?$", str(p.get("ObjectName", "")))
        return m.group(1) if m else None
    return None

def norm_mesh(n):
    n = str(n or "")
    return n[:-2] if n.endswith("_N") else n

def author_inventory(dump):
    """-> actors Counter(class), actor names {name: class}, components Counter(class), mesh uses Counter(name), streaming levels, level-script classes, entries with settings"""
    actors = {}
    for e in dump:
        if e.get("Outer") == "PersistentLevel" and e.get("Name"): actors[e["Name"]] = ckey(e)
    cls = collections.Counter(actors.values())
    comp = collections.Counter(); meshes = collections.Counter(); settings = 0
    for e in dump:
        t = str(e.get("Type") or "")
        if e.get("Outer") in actors and t.endswith("Component"):
            comp[t] += 1
            if t.endswith("StaticMeshComponent"):
                m = mesh_of(e)
                if m: meshes[norm_mesh(m)] += 1
        if e.get("Outer") == "PersistentLevel" or e.get("Outer") in actors:
            settings += len([k for k in (e.get("Properties") or {}) if k not in ("RootComponent", "BlueprintCreatedComponents", "AttachParent", "CreationMethod")])
    loc = {}
    for e in dump:
        pr = e.get("Properties")
        if isinstance(pr, dict) and isinstance(pr.get("RelativeLocation"), dict): loc.setdefault(e.get("Outer"), pr["RelativeLocation"])
    pos = collections.defaultdict(list)
    for n, c in actors.items():
        l = loc.get(n)
        if l and len(pos[c]) < 3: pos[c].append("%d,%d,%d" % tuple(round(l.get(k, 0)) for k in "XYZ"))
    stream = sum(1 for e in dump if "LevelStreaming" in str(e.get("Type") or ""))
    scripts = [n for n, c in actors.items() if c.endswith("_C") and c.startswith(("FR-", "CTF-", "DM-", "LD", "DOM-", "ASR-", "BR-"))]
    return {"actors": cls, "names": actors, "components": comp, "meshes": meshes, "streaming": stream, "scripts": scripts, "settings": settings, "pos": pos, "script_parts": sum(1 for e in dump if e.get("Outer") in set(scripts) and not str(e.get("Name", "")).startswith("Default__"))}

def level_inventory(pak, mp):
    pl = _load("pak_level_compare"); cp = _load("cooked_pkg")
    data = pl.level(pak, mp)
    fd, path = tempfile.mkstemp(suffix=".umap"); os.write(fd, data); os.close(fd)
    try: r = cp.read(path)
    finally: os.unlink(path)
    ex = r["exports"]; lvl = [i + 1 for i, e in enumerate(ex) if e["class"] == "Level"]
    actors = collections.Counter(); comp = collections.Counter(); owner_actor = {}
    for i, e in enumerate(ex):
        if e["outer"] in lvl and e["class"] not in STRUCTURAL: actors[e["class"]] += 1; owner_actor[i + 1] = True
    for e in ex:
        if e["class"].endswith("Component") and owner_actor.get(e["outer"]): comp[e["class"]] += 1
    _c, mesh_by_owner = pl.describe(data)
    meshes = collections.Counter()
    for owner, items in mesh_by_owner.items():
        for _cn, refs in items:
            for m in refs: meshes[norm_mesh(m)] += 1
    stream = sum(1 for e in ex if "LevelStreaming" in e["class"])
    return {"actors": actors, "components": comp, "meshes": meshes, "streaming": stream, "exports": len(ex)}

# classes the converter does not place as themselves but whose replacement can be SEEN in the saved level: class -> (what is looked for, text)
def replacement_in_level(cls, level, mp):
    names = list(level["meshes"])
    if cls == "Landscape":
        hit = [m for m in names if "Landscape" in m or "_Land" in m]
        return ("the terrain mesh " + hit[0]) if hit else None
    if cls == "Model":
        hit = [m for m in names if "_BSP_" in m]
        return ("%d BSP meshes (%s ...)" % (len(hit), hit[0])) if hit else None
    if cls in ("AtmosphericFog", "SkyLight", "ExponentialHeightFog"):
        hit = [c for c in ("SkyAtmosphere", "ExponentialHeightFog", "SkyLight") if level["actors"].get(c)]
        return ("level classes " + ",".join(hit)) if hit and cls == "AtmosphericFog" else None
    return None

VOLUME_STAND_INS = ("UTCustomPhysicsVolume", "PhysicsVolume", "UTWaterVolume", "UTPainVolume", "BlockingVolume", "UTKillZVolume")

def family_cover(cls, missing, author, level):
    """a Blueprint variant (BP_RallyPointHW_C, BP_GenericProximityDoor2_C, UTRedFlagBase_C ...) the converter builds as the stock class of its family: the level holds MORE of a
    family class (name prefix of the variant, >= 8 characters) than the author's own count of it.  Volumes: the physics-volume stand-ins.  -> text or None"""
    pool = []
    if cls.endswith("Volume"): pool = [c for c in VOLUME_STAND_INS if c != cls]
    else:
        base = cls[:-2] if cls.endswith("_C") else cls
        base2 = re.sub(r"\d+$", "", base)
        pool = [c for c in level["actors"] if c != cls and len(c) > 8 and (base.startswith(c[:-2] if c.endswith("_C") else c) or (base2 and (c[:-2] if c.endswith("_C") else c) == base2))]
        if cls.startswith("UT") and cls.endswith("FlagBase_C"): pool += [c for c in level["actors"] if "FlagBase" in c and c != cls]
    got = 0; used = []
    for c in pool:
        extra = level["actors"].get(c, 0) - author["actors"].get(c, 0)
        if extra > 0: got += extra; used.append("%s +%d" % (c, extra))
    return ("by the family class (%s) seen in the saved level" % ", ".join(used)) if used and got >= missing else None

def reason_for(cls, acc_by_class, registry):
    """why a class is short in the level: (status, text) from the accounting dispositions of the class (None = nothing known)"""
    d = acc_by_class.get(cls)
    if d:
        top = collections.Counter(x.get("disposition") for x in d).most_common(1)[0][0]
        ex = next(x for x in d if x.get("disposition") == top)
        if top == "editor-only": return "left out", "editor-only" + ((": " + ex["note"]) if ex.get("note") else "")
        if top == "known-gap": return "left out", "known gap (%s): %s" % (ex.get("severity"), ex.get("note", ""))
        if top == "substituted": return "replaced", "by %s: %s" % (ex.get("leg"), ex.get("note", ""))
        if top == "gameplay-spawned": return "replaced", "by the gameplay leg (%s)" % ex.get("leg")
        if top == "gameplay-skipped": return "left out", "BP class not in the base pak: " + ex.get("note", "")
        if top == "handled": return "CLAIMED-NOT-IN-LEVEL", "accounting says handled by %s, the saved level holds fewer" % ex.get("leg")
        return "UNACCOUNTED", top
    r = (registry or {})
    if cls in (r.get("editor_only") or []): return "left out", "editor-only (registry)"
    if cls in (r.get("substituted") or {}): return "replaced", "by %s (registry, no accounting file): %s" % (r["substituted"][cls].get("leg"), r["substituted"][cls].get("note", ""))
    if cls in (r.get("known_gap") or {}): return "left out", "known gap (registry): %s" % r["known_gap"][cls].get("note", "")
    return "UNACCOUNTED", "no leg, no registry entry"

def account(author, level, acc, registry, counted, lvlcalls=None):
    """pure core: -> rows [{section, key, author, level, status, why, effect}], notes [text]"""
    rows = []; byc = collections.defaultdict(list)
    for n, d in ((acc or {}).get("actors", {}).get("dispositions") or {}).items(): byc[d.get("class")].append(d)
    for c, n in sorted(author["actors"].items()):
        if c in STRUCTURAL: continue
        have = level["actors"].get(c, 0)
        eff = "play" if any(w in c for w in PLAY_WORDS) else "looks"
        if have >= n: rows.append(dict(section="objects", key=c, author=n, level=have, status="converted", why="", effect=eff)); continue
        st, why = reason_for(c, byc, registry)
        if c == author.get("map", "") + "_C":
            if lvlcalls is None: st, why = "NOT COUNTED", "level script: its events were not read (no lvlcalls): NOT called editor-only"
            elif any(ev.get("calls") for ev in lvlcalls.get("events", [])): st, why = "UNACCOUNTED", "level script HAS events with calls (%d): not carried to the level" % sum(1 for ev in lvlcalls["events"] if ev.get("calls"))
            elif author.get("script_parts"): st, why = "UNACCOUNTED", "level script is not empty (%d component/graph objects, e.g. timelines): not carried" % author["script_parts"]
            else: st, why = "left out", "level script is empty (no event with a call, no component): editor-only"
        fam = family_cover(c, n - have, author, level)
        if fam and st in ("CLAIMED-NOT-IN-LEVEL", "UNACCOUNTED"): st, why = "replaced", fam
        rep = replacement_in_level(c, level, author.get("map", ""))
        if rep and st in ("CLAIMED-NOT-IN-LEVEL", "UNACCOUNTED"): st, why = "replaced", "by " + rep + " (seen in the saved level)"
        if st in ("left out", "replaced") and c in ("Model", "NavMeshBoundsVolume", "LightmassImportanceVolume", "LevelBounds"): eff = "none"
        rows.append(dict(section="objects", key=c, author=n, level=have, status=st if not have else "partial: " + st, why=why, effect=eff, pos=";".join(author.get("pos", {}).get(c, []))))
    for c, n in sorted(author["components"].items()):
        have = level["components"].get(c, 0)
        if have >= n: rows.append(dict(section="components", key=c, author=n, level=have, status="converted", why="", effect="looks")); continue
        rows.append(dict(section="components", key=c, author=n, level=have, status="short", why="owner actor replaced or left out (see objects), or component dropped: %d fewer" % (n - have),
                         effect="play" if any(w in c for w in ("Box", "Capsule", "Sphere", "Brush", "Audio", "Light")) and "Light" not in c else "looks"))
    lost = []
    for m, n in sorted(author["meshes"].items()):
        have = level["meshes"].get(m, 0)
        if have < n: lost.append((m, n, have))
    tot_a = sum(author["meshes"].values()); tot_short = sum(n - h for _m, n, h in lost)
    rows.append(dict(section="meshes", key="StaticMesh references", author=tot_a, level=tot_a - tot_short, status="converted" if not lost else "short",
                     why="; ".join("%s %d->%d" % x for x in lost[:12]) + (" ..." if len(lost) > 12 else ""), effect="looks"))
    for m, n, h in lost: rows.append(dict(section="meshes", key=m, author=n, level=h, status="short", why="", effect="looks"))
    rows.append(dict(section="scripts", key="level script", author=len(author["scripts"]), level=None,
                     status="NOT COUNTED", why="class is in the dump (%s); its events and graph are not in the dump" % ",".join(author["scripts"][:2]) if author["scripts"] else "no level script class found", effect="play?"))
    rows.append(dict(section="settings", key="properties differing from the class default", author=author["settings"], level=None, status="NOT COUNTED",
                     why="cooked properties are not readable here (no decoder); volumes: volume_credit.py", effect="play?"))
    mp = (acc or {}).get("mappak_assets") or {}; ci = (acc or {}).get("census_inputs") or {}
    if acc is None: rows.append(dict(section="assets", key="map-pak and base assets", author=None, level=None, status="NOT COUNTED", why="no accounting file for this map", effect="looks"))
    elif ci.get("census") is None or not mp.get("total"):
        rows.append(dict(section="assets", key="map-pak and base assets", author=None, level=None, status="NOT COUNTED", why="the dumper census was not an input of the accounting", effect="looks"))
    else: rows.append(dict(section="assets", key="map-pak and base assets", author=mp.get("total"), level=mp.get("total"), status="counted", why=json.dumps(mp.get("by_disposition")), effect="looks"))
    if lvlcalls is not None: rows += starter_rows(author, lvlcalls)
    st = "converted" if level["streaming"] >= author["streaming"] else "UNACCOUNTED"
    rows.append(dict(section="sublevels", key="streaming levels", author=author["streaming"], level=level["streaming"], status=st, why="" if st == "converted" else "fewer streaming levels in the saved level", effect="play"))
    return rows

def starter_rows(author, lvlcalls):
    """level-script rows from <Map>-lvlcalls.json (lvl_calls.py, the original pak's level blueprint): per MatineeActor of the author 'starter found: <volume/button event>' or 'start not found'"""
    rows = []; started = {}
    for ev in (lvlcalls or {}).get("events", []):
        for c in ev.get("calls", []):
            if str(c.get("fn")) in ("Play", "Reverse", "Stop") or str(c.get("target", "")).startswith("MatineeActor"):
                started.setdefault(c.get("target"), []).append("%s %s%s" % (ev.get("volume"), ev.get("event"), (" (" + ",".join(c.get("when") or []) + ")") if c.get("when") else ""))
    for n, cl in sorted(author["names"].items()):
        if cl != "MatineeActor": continue
        st = started.get(n)
        rows.append(dict(section="scripts", key=n, author=1, level=None, status="starter found" if st else "start not found",
                         why="; ".join(st) if st else "no bound event or call in the level script (may be started from outside or never)", effect="play?"))
    return rows

def verdict(r):
    """kept / replaced (rule) / LOST / NOT COUNTED for one row"""
    st = r["status"]
    if st == "converted": return "kept", ""
    if st == "NOT COUNTED": return "NOT COUNTED", r["why"]
    if st == "starter found": return "kept", r["why"]
    if "replaced" in st: return "replaced", r["why"]
    if st.endswith("left out") or st == "left out":
        return ("LOST", r["why"]) if ("known gap" in r["why"] or "BP class not in" in r["why"]) else ("replaced", r["why"])
    return "LOST", (st + ": " + r["why"]).strip(": ")

def play_flag(r):
    return "play" if r["effect"] in ("play", "play?") else ("none" if r["effect"] == "none" else "looks")

def write_tsv(mp, rows, path):
    with open(path, "w") as f:
        f.write("map\tsection\tclass\tauthor\tlevel\tverdict\tplay_or_looks\tposition\trule_or_reason\n")
        for r in rows:
            v, why = verdict(r)
            f.write("%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n" % (mp, r["section"], r["key"], r["author"], r["level"], v, play_flag(r), r.get("pos", ""), (why or "").replace("\t", " ")[:200]))

def account_line(mp, rows):
    c = collections.Counter(verdict(r)[0] for r in rows)
    lost_play = sum(1 for r in rows if verdict(r)[0] == "LOST" and play_flag(r) == "play")
    return "ACCOUNT %s: kept=%d replaced=%d LOST=%d (play-relevant %d) NOT-COUNTED=%d" % (mp, c["kept"], c["replaced"], c["LOST"], lost_play, c["NOT COUNTED"])

def totals(rows):
    t = collections.Counter(); play = collections.Counter()
    for r in rows:
        s = r["status"]; k = "converted" if s == "converted" else "not counted" if s == "NOT COUNTED" else ("UNACCOUNTED" if s.endswith("UNACCOUNTED") or s == "CLAIMED-NOT-IN-LEVEL" or "CLAIMED" in s else
             "replaced" if "replaced" in s else "left out" if "left out" in s else "short" if s.startswith("short") or s.startswith("partial") else "other")
        if r["section"] == "objects": t["objects " + k] += 1
        elif r["section"] == "components": t["components " + k] += 1
        else: t[r["section"] + " " + k] += 1
        if k in ("UNACCOUNTED", "short") and r["effect"] == "play" and r["section"] in ("objects",): play[r["key"]] += (r["author"] or 0) - (r["level"] or 0)
    return t, play

def run(mp, work, pak, out=None, dump_path=None, lvlcalls_path=None):
    dp = dump_path or os.path.join(work, mp + "-actors.json")
    if not os.path.exists(dp): return None, "no author dump %s" % dp
    dump = json.load(open(dp, encoding="utf-8"))
    if not pak:
        rec = os.environ.get("MAPPORT_RECOVERED") or os.path.join(os.path.dirname(os.path.abspath(work)), "recovered")
        cand = [os.path.join(rec, mp, "paks", f) for f in (mp + "-Recovered-LinuxNoEditor.pak", mp + "-LinuxNoEditor.pak")]
        pak = next((c for c in cand if os.path.exists(c)), cand[0])
    try: lvl = level_inventory(pak, mp)
    except Exception as ex: return None, "cannot read the saved level: %r" % (ex,)
    try: acc = json.load(open(os.path.join(work, mp + "-accounting.json")))
    except Exception: acc = None
    try: reg = json.load(open(os.path.join(work, "class_registry.json")))
    except Exception: reg = None
    ai = author_inventory(dump); ai["map"] = mp
    try: lc = json.load(open(lvlcalls_path)) if lvlcalls_path else None
    except Exception: lc = None
    rows = account(ai, lvl, acc, reg, True, lc)
    return rows, None

def every(work, out, only=None, public=None):
    """all maps with a dump and a Linux pak in this work dir -> per-map files + <out>/account-by-class.tsv (the converter's work list) + <out>/account-maps.tsv"""
    maps = sorted(f[:-len("-actors.json")] for f in os.listdir(work) if f.endswith("-actors.json"))
    if only: maps = [m for m in maps if m in only]
    by = collections.defaultdict(lambda: {"maps": [], "short": 0, "effect": set(), "status": collections.Counter()})
    lines = []; skipped = []
    for m in maps:
        rows, err = run(m, work, None)
        if rows is None: skipped.append("%s\t%s" % (m, err)); continue
        t, _p = totals(rows)
        lines.append("%s\t%s" % (m, ", ".join("%s=%d" % kv for kv in sorted(t.items()))))
        os.makedirs(out, exist_ok=True)
        json.dump({"map": m, "rows": rows, "totals": t}, open(os.path.join(out, m + "-account.json"), "w"), indent=1)
        for r in rows:
            if r["section"] not in ("objects", "components") or r["status"] == "converted": continue
            k = (r["section"], r["key"]); b = by[k]; b["maps"].append(m); b["short"] += (r["author"] or 0) - (r["level"] or 0); b["effect"].add(r["effect"]); b["status"][r["status"]] += 1
    pub = public or set()
    play = lambda b: (0 if "play" in b["effect"] else 1, 0 if any(m in pub for m in b["maps"]) else 1)
    with open(os.path.join(out, "account-by-class.tsv"), "w") as f:
        f.write("section\tclass\tmaps\tpublic maps\tobjects short\taffects\tstatus\texample maps (public first)\n")
        for (sec, c), b in sorted(by.items(), key=lambda kv: (play(kv[1]), -len(kv[1]["maps"]))):
            ms = sorted(b["maps"], key=lambda m: (m not in pub, m))
            f.write("%s\t%s\t%d\t%d\t%d\t%s\t%s\t%s\n" % (sec, c, len(b["maps"]), sum(1 for m in b["maps"] if m in pub), b["short"], "/".join(sorted(b["effect"])), "; ".join("%s x%d" % kv for kv in b["status"].most_common(3)), ",".join(ms[:4])))
    open(os.path.join(out, "account-maps.tsv"), "w").write("\n".join(lines) + "\n")
    if skipped: open(os.path.join(out, "account-skipped.tsv"), "w").write("\n".join(skipped) + "\n")
    return len(lines), len(skipped)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("map", nargs="?", default=""); ap.add_argument("--work", required=True); ap.add_argument("--pak"); ap.add_argument("--out"); ap.add_argument("--dump", help="author dump (actors.json) when it is not <work>/<Map>-actors.json"); ap.add_argument("--lvlcalls", help="<Map>-lvlcalls.json (lvl_calls.py): adds starter found / start not found rows for Matinees"); ap.add_argument("--tsv", help="write the per-map tsv (class, count, position, kept/replaced/LOST, play or looks) to this file"); ap.add_argument("--all", action="store_true"); ap.add_argument("--every", action="store_true"); ap.add_argument("--public", help="file: map<TAB>public pak sha or NOT-PUBLIC per line")
    a = ap.parse_args()
    if a.every:
        pub = set(l.split("\t")[0] for l in open(a.public) if "\tNOT-PUBLIC" not in l and l.strip()) if a.public else None; n, k = every(a.work, a.out or "account-out", None, pub); print("ACCOUNT-EVERY maps=%d skipped=%d -> %s" % (n, k, a.out or "account-out")); return 0
    rows, err = run(a.map, a.work, a.pak, None, a.dump, a.lvlcalls)
    if rows is None: print("ACCOUNT %s: %s" % (a.map, err)); return 2
    t, play = totals(rows)
    for r in rows:
        if r["status"] == "converted" and not a.all: continue
        print("%-10s %-44s author=%-6s level=%-6s %-34s %s [%s]" % (r["section"], r["key"][:44], r["author"], r["level"], r["status"], r["why"][:160], r["effect"]))
    if a.tsv: write_tsv(a.map, rows, a.tsv)
    print(account_line(a.map, rows))
    print("ACCOUNT-TOTAL %s: %s" % (a.map, ", ".join("%s=%d" % kv for kv in sorted(t.items()))))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        json.dump({"map": a.map, "rows": rows, "totals": t}, open(os.path.join(a.out, a.map + "-account.json"), "w"), indent=1)
    return 0

if __name__ == "__main__":
    sys.exit(main())
