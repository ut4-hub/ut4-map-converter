"""test_killz_final.py -- python3 test_killz_final.py
killz_rule.decide_final: author / kept / engine-default, today's value = the KillZ stored in the level (first build: the old rule's value).
Synthetic cases always; real maps when MAPPORT_TEST_MAPSRC_OUT (dir holding <Map>/mapsrc/map.json and <Map>/bundle/level/{bsp,nav}.json.gz) is set
(the stored values are the ones recorded in the levels on 2026-12-26)."""
import gzip, json, os, sys
import killz_rule as K
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "tools", "batch59"))
fail = []
def check(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fail.append(w)
D = K.ENGINE_DEFAULT_KILLZ
def vol(zmin, name="w"): return {"type": "UTWaterVolume", "name": name, "liquid": True, "zmin": zmin, "zmax": zmin + 100}
def fin(author=None, stored=None, floor_ref=500.0, vols=(), known=(), reach=None):
    return K.decide_final(author, stored, floor_ref, list(vols), known_floors=known, reach=reach)

# 1. author
check(fin(-1000.0, stored=-819.7, known=[-900.0])[:2] == (-1000.0, "author"), "author value wins over the stored one (District-v5 shape)")
check(fin(0.0, known=[-5.0])[:2] == (0.0, "author"), "author 0 stays, whatever lies below")
check(fin(-10000.0, stored=-2670.0, known=[-3006.0])[:2] == (-10000.0, "author"), "FFwip7 shape: author -10000")
# 2. today's value = stored
kz, src, why, _ = fin(stored=-720.0, floor_ref=-600.0, known=[-600.0, -500.0])
check((kz, src) == (-720.0, "kept"), "stored value -720, floors above: kept (%s)" % why)
kz, src, why, _ = fin(stored=1205.0, floor_ref=1250.0, vols=[vol(1000.0)], known=[1250.0, 1255.0])
check(kz == D and src == "engine-default" and "water" in why, "H21 shape: stored 1205, water bottom 1000 below it: engine default, NOT a recomputed 880 (%s)" % why)
kz, src, why, _ = fin(stored=-409.7, floor_ref=-1050.0, known=[-931.0, -981.0, -1050.0])
check(kz == D and "known walkable floor" in why, "Nexus shape: stored -409.7, floors at -931 below it: engine default (%s)" % why)
kz, src, why, _ = fin(stored=380.0, known=[380.0])
check(kz == D, "a floor exactly at the value: refused")
kz, src, why, _ = fin(stored=380.0, known=[381.0], reach=lambda k: [])
check((kz, src) == (380.0, "kept"), "KILLZ-REACH finds nothing: kept")
kz, src, why, _ = fin(stored=380.0, known=[500.0], reach=lambda k: ["landscape@(1,2,100)"])
check(kz == D and "KILLZ-REACH finds" in why, "KILLZ-REACH finds a landscape floor below: engine default (%s)" % why)
kz, src, why, _ = fin(stored=380.0, known=[500.0], reach=lambda k: None)
check(kz == D and "cannot tell" in why, "KILLZ-REACH cannot tell: engine default, reason in the log (%s)" % why)
check(fin(stored=D, known=[-5000.0], floor_ref=-5000.0, reach=lambda k: [])[:2] == (D, "kept"), "stored = engine default: stays")
# 3. first build: the old rule's value, same test
kz, src, why, _ = fin(known=[500.0, 450.0])
check((kz, src) == (380.0, "kept"), "first build: old rule floor 500 - 120 = 380, kept (%s)" % why)
kz, src, why, _ = fin(vols=[vol(450.0)], known=[500.0])
check((kz, src) == (330.0, "kept"), "first build: the old rule caps below the water bottom (330)")
kz, src, why, _ = fin(known=[500.0, 300.0])
check(kz == D and src == "engine-default", "first build: a floor below the old rule's value: engine default, no other number (%s)" % why)
check(fin(floor_ref=None, vols=[])[0] == D, "first build without any evidence: engine default")
# 4. double run: the second run reads what the first one left
def run(stored, **kw):
    return fin(stored=stored, **kw)[0]
for nm, st, kw in (("kept", -720.0, dict(floor_ref=-600.0, known=[-600.0])), ("refused", 1205.0, dict(floor_ref=1250.0, vols=[vol(1000.0)], known=[1250.0])),
                   ("author", None, dict(author=-1000.0)), ("first build", None, dict(known=[500.0])), ("first build refused", None, dict(known=[100.0]))):
    one = fin(stored=st, **kw)[0]; two = fin(stored=one, **{**kw, "author": kw.get("author")})[0]
    check(one == two, "double run (%s): %.1f then %.1f" % (nm, one, two))

root = os.environ.get("MAPPORT_TEST_MAPSRC_OUT")
if root:
    import killz_reach as R
    STORED = {"FR-Aquarium": -2488.9, "FR-Ashes01": -720.0, "FR-Grim": -1196.0, "FR-FFwip7": -2670.0, "FR-District-v5": -819.7, "FR-Fortress-V5": 6656.0,
              "FR-H21-Alpha0007W": 1205.0, "FR-Nexus_WIP1": -409.7, "FR-CanyonWIP4": -2120.0, "FR-Morbias": 230.3, "FR-ChurchAttackA3": -370.0}
    WANT = {"FR-Aquarium": (-2488.9, "kept"), "FR-Ashes01": (-720.0, "kept"), "FR-Grim": (-1196.0, "kept"), "FR-FFwip7": (-10000.0, "author"),
            "FR-District-v5": (-1000.0, "author"), "FR-Fortress-V5": (0.0, "author"), "FR-H21-Alpha0007W": (D, "engine-default"),
            "FR-Nexus_WIP1": (D, "engine-default"), "FR-CanyonWIP4": (D, "engine-default")}
    WALK = ("PlayerStart", "Pickup", "Weapon", "Ammo", "Health", "Armor", "Powerup", "FlagBase", "FlagSpawner", "DeliveryPoint", "SupplyChest", "JumpPad", "Rally")
    for mp, st in STORED.items():
        d = os.path.join(root, mp)
        try:
            mj = json.load(open(os.path.join(d, "mapsrc", "map.json"), encoding="utf-8"))
            bsp = json.load(gzip.open(os.path.join(d, "bundle", "level", "bsp.json.gz"), "rt", encoding="utf-8"))
            nav = json.load(gzip.open(os.path.join(d, "bundle", "level", "nav.json.gz"), "rt", encoding="utf-8"))
        except OSError:
            print("skip " + mp); continue
        author = K.map_json_killz(mj)
        faces = K.bsp_json_faces(bsp); nodes = sorted(R.nav_nodes(nav), key=lambda q: q[2])
        floors = sorted([(0, 0, f[0]) for f in faces if f[3] > 0.7 and f[2] >= K.BSP_MIN_AREA and not f[4]], key=lambda q: q[2])
        zs, vols = [], []
        for a in mj["actors"]:
            n = R.short(a.get("class"))
            if any(k.lower() in n.lower() for k in WALK):
                try: zs.append(R.actor_location(a)[2])
                except R.Unreadable: pass
            if R.is_liquid_type(n):
                bb = R.volume_box(a)
                if bb: vols.append({"type": n, "name": a.get("name"), "liquid": True, "zmin": bb[0][2], "zmax": bb[1][2]})
        fr, kind = K.walkable_min(min(zs) if zs else None, nodes, floors)
        def reach(kz, d=d):
            r = R.check(d, kz)
            return None if (r.get("verdict") == "FAIL" and not r.get("hits")) else ["%s@(%.0f,%.0f,%.0f)" % h[:4] for h in r.get("hits") or []]
        known = K.known_floor_list(zs, nodes, floors)
        kz, src, why, _ = K.decide_final(author, st, fr, vols, known_floors=known, reach=reach)
        kz2 = K.decide_final(author, kz, fr, vols, known_floors=known, reach=reach)[0]
        print("     %-20s author=%s stored=%s -> %.1f %s | %s" % (mp, author, st, kz, src, why))
        check(kz2 == kz, "real %s: a second run gives the same value" % mp)
        if mp in WANT:
            check(abs(kz - WANT[mp][0]) < 1.0 and src == WANT[mp][1], "real %s: %.1f %s, expected %s" % (mp, kz, src, WANT[mp]))
print("FAILED %d" % len(fail) if fail else "OK")
sys.exit(1 if fail else 0)
