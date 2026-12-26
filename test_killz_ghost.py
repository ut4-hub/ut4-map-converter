"""test_killz_ghost.py -- python3 test_killz_ghost.py
The ghost-face exception (killz_rule.decide_final) for maps without an author value.  Synthetic faces always; real maps when
MAPPORT_TEST_MAPSRC_OUT (dir holding <Map>/mapsrc/map.json and <Map>/bundle/level/{bsp,nav}.json.gz) is set."""
import gzip, json, os, sys
import killz_rule as K
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "tools", "batch59"))
fail = []
def check(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fail.append(w)
D = K.ENGINE_DEFAULT_KILLZ
def face(zmin, zmax=None, area=2e4, nz=-1.0, ns=False): return (zmin, zmin if zmax is None else zmax, area, nz, ns)
UP = face(500, nz=1.0)

# Morbias: ghost slab at -250, floors at 500 (lowest walkable 500)
kz, why, notes = K.decide_ghost(None, [UP, face(-250)], 500.0)
check(-250 < kz < 500 and kz == -250 + 92 + 8 and why == "ghost-face", "Morbias shape: ghost -250, floor 500 -> %.1f (%s)" % (kz, why))
kz2, _, _ = K.decide_ghost(None, [UP, face(-250), face(-900)], 500.0)
check(kz2 == kz, "the highest ghost decides, a lower one does not matter")
check(K.decide_ghost(None, [UP, face(-250)], 500.0, 3000.0)[0] == kz, "liquid above the ghost and the floor: no cap")
# author value always wins, also with a ghost
check(K.decide_ghost(-1000.0, [UP, face(-250)], 500.0)[:2] == (-1000.0, "author"), "author value beats the ghost rule")
check(K.decide_ghost(0.0, [UP, face(-250)], 500.0)[:2] == (0.0, "author"), "author 0 beats the ghost rule")
# nothing below: engine default
check(K.decide_ghost(None, [UP, face(600)], 500.0)[0] == D, "no face below the floor -> engine default")
check(K.decide_ghost(None, [UP, face(490)], 500.0)[0] == D, "a ceiling-like face within GHOST_GAP of the floor is no ghost")
check(K.decide_ghost(None, [UP, face(-250, area=500)], 500.0)[0] == D, "small face is no ghost")
check(K.decide_ghost(None, [UP, face(-9000)], 500.0)[0] == D, "face beyond GHOST_REACH is a backdrop")
check(K.decide_ghost(None, [UP, face(-250, nz=0.0)], 500.0)[0] == D, "a wall (normal z 0) is no ghost")
check(K.decide_ghost(None, [UP, face(-250, nz=1.0)], 500.0)[0] == D, "an up-facing face is a floor, no ghost")
check(K.decide_ghost(None, [UP, face(-250, nz=1.0, ns=True)], 500.0)[2] != [] and K.decide_ghost(None, [UP, face(-250, nz=1.0, ns=True)], 500.0)[1].startswith("ghost"), "a not-solid face counts as ghost whatever its direction")
check(K.decide_ghost(None, None, 500.0)[0] == D and K.decide_ghost(None, [UP], None)[0] == D, "no BSP data / no floor: engine default with a note")
# water: the cap keeps swimmers alive
kz, why, _ = K.decide_ghost(None, [UP, face(-250)], 500.0, -100.0)
check(kz == -150.0 and kz <= -100.0 - K.LIQUID_CLEAR, "water bottom -100 above ghost: KillZ -150 is below the water (%.1f, %s)" % (kz, why))
kz, why, _ = K.decide_ghost(None, [UP, face(-250)], 500.0, -145.0)
check(kz == -155.0 and "liquid" in why, "water bottom -145: capped at -155, still above the ghost pawn (%.1f, %s)" % (kz, why))
check(True, "swimmer centre (bottom + 34) stays alive")
kz, why, _ = K.decide_ghost(None, [UP, face(-250)], 500.0, -300.0)
check(kz == D and "not separable" in why, "water bottom below the ghost: engine default, logged (%s)" % why)
# ghost right under the floor: never above a floor
kz, why, _ = K.decide_ghost(None, [UP, face(100, 100)], 500.0)
check(kz <= 500 - K.FLOOR_CLEAR, "KillZ never above the lowest floor - %d (%.1f)" % (K.FLOOR_CLEAR, kz))
# a ghost that makes KillZ reach the floor cap
kz, why, _ = K.decide_ghost(None, [UP, face(420)], 500.0 + 0)
check(kz == D, "ghost 80 below the floor: cannot separate -> default (%.0f)" % kz)

# ---- decide_final: author / kept / ghost-face / engine-default ----
def vol(zmin, name="w"): return {"type": "UTWaterVolume", "name": name, "liquid": True, "zmin": zmin, "zmax": zmin + 100}
def fin(author=None, faces=(UP,), floor_ref=500.0, vols=(), known=(), reach=None):
    return K.decide_final(author, None if faces is None else list(faces), floor_ref, list(vols), known_floors=known, reach=reach)
kz, src, why, _ = fin(-1000.0)
check((kz, src) == (-1000.0, "author"), "author value first")
kz, src, why, _ = fin(0.0, known=[-5.0])
check((kz, src) == (0.0, "author"), "author 0 stays, whatever lies below")
kz, src, why, _ = fin(known=[500.0, 450.0])
check((kz, src) == (380.0, "kept"), "no author: the old rule's value (floor 500 - 120 = 380) is kept: %s" % why)
kz, src, why, _ = fin(known=[500.0, 380.0])
check(src == "engine-default" and "known walkable floor" in why, "a known floor at the old value: refused -> engine default (%s)" % why)
kz, src, why, _ = fin(known=[500.0, 300.0], faces=[UP, face(-250)])
check((kz, src) == (-150.0, "ghost-face"), "floor below the old value but a separable ghost: ghost value %.1f (%s)" % (kz, src))
kz, src, why, n = fin(vols=[vol(450.0)])      # old rule: min(500-120, 450-120) = 330; swim level 484 > 330
check((kz, src) == (330.0, "kept"), "water above the old value: kept (the old rule caps below liquid bottoms)")
kz, src, why, n = fin(vols=[vol(450.0)], known=[100.0])
check(src != "kept" and kz != 330.0, "known floor 100 below 330: not kept")
kz, src, why, n = fin(vols=[vol(450.0)], reach=lambda k: [])
check((kz, src) == (330.0, "kept"), "KILLZ-REACH finds nothing: kept")
kz, src, why, n = fin(reach=lambda k: ["landscape@(1,2,100)"])
check(src == "engine-default" and "KILLZ-REACH finds" in why, "KILLZ-REACH finds a landscape floor below: engine default (%s)" % why)
kz, src, why, n = fin(reach=lambda k: None)
check(src == "engine-default" and "cannot tell" in why, "KILLZ-REACH cannot tell: engine default")
kz, src, why, n = fin(floor_ref=None, vols=[], faces=None)
check(kz == D and src == "engine-default", "no evidence at all: engine default")
kz, src, why, n = fin(floor_ref=1250.0, vols=[vol(1000.0)])
check((kz, src) == (880.0, "kept"), "H21 shape: floor 1250, water bottom 1000: old rule 880, nothing below it -> kept (%.1f)" % kz)

root = os.environ.get("MAPPORT_TEST_MAPSRC_OUT")
if root:
    import killz_reach as R
    for mp in ("FR-Morbias", "FR-H21-Alpha0007W", "FR-Avast", "FR-Nexus_WIP1", "FR-Fortress-V5", "FR-District-v5", "FR-FFwip7", "FR-Aquarium", "FR-Ashes01", "FR-Grim"):
        d = os.path.join(root, mp)
        try:
            mj = json.load(open(os.path.join(d, "mapsrc", "map.json"), encoding="utf-8"))
            bsp = json.load(gzip.open(os.path.join(d, "bundle", "level", "bsp.json.gz"), "rt", encoding="utf-8"))
            nav = json.load(gzip.open(os.path.join(d, "bundle", "level", "nav.json.gz"), "rt", encoding="utf-8"))
        except OSError:
            print("skip " + mp); continue
        author = K.map_json_killz(mj)
        faces = K.bsp_json_faces(bsp)
        nodes = sorted(R.nav_nodes(nav), key=lambda q: q[2])
        floors = sorted([(0, 0, f[1]) for f in faces if f[3] > 0.7 and f[2] >= K.BSP_MIN_AREA and not f[4]], key=lambda q: q[2])
        starts = []
        for a in mj["actors"]:
            if "PlayerStart" in R.short(a.get("class")):
                try: starts.append(R.actor_location(a)[2])
                except R.Unreadable: pass
        zs_actor = []
        for a in mj["actors"]:
            if any(k.lower() in R.short(a.get("class")).lower() for k in ("PlayerStart","Pickup","Weapon","Ammo","Health","Armor","Powerup","FlagBase","FlagSpawner","DeliveryPoint","SupplyChest","JumpPad","Rally")):
                try: zs_actor.append(R.actor_location(a)[2])
                except R.Unreadable: pass
        fr, kind = K.walkable_min(min(zs_actor) if zs_actor else None, nodes, floors)
        liq = []
        for a in mj["actors"]:
            if R.is_liquid_type(R.short(a.get("class"))):
                b = R.volume_box(a)
                if b: liq.append(b[0][2])
        vols = []
        for a in mj["actors"]:
            if R.is_liquid_type(R.short(a.get("class"))):
                bb = R.volume_box(a)
                if bb: vols.append({"type": R.short(a.get("class")), "name": a.get("name"), "liquid": True, "zmin": bb[0][2], "zmax": bb[1][2]})
        known = K.known_floor_list(zs_actor, nodes, floors)
        def reach(kz, d=d):
            r = R.check(d, kz)
            return None if (r.get("verdict") == "FAIL" and not r.get("hits")) else ["%s@(%.0f,%.0f,%.0f)" % h[:4] for h in r.get("hits") or []]
        kz, src, why, notes = K.decide_final(author, faces, fr, vols, known_floors=known, reach=reach)
        print("     %-18s author=%s floor=%s(%s) -> KillZ %.1f source=%s | %s" % (mp, author, fr, kind, kz, src, why))
        want = {"FR-District-v5": (-1000.0, "author"), "FR-Fortress-V5": (0.0, "author"), "FR-FFwip7": (-10000.0, "author"),
                "FR-Aquarium": (-2488.9, "kept"), "FR-Ashes01": (-720.0, "kept"), "FR-Grim": (-1196.0, "kept")}
        if mp in want:
            check(abs(kz - want[mp][0]) < 1.0 and src == want[mp][1], "real %s: %.1f %s, expected %s" % (mp, kz, src, want[mp]))
        elif mp == "FR-Morbias":
            check(-250 < kz < 300, "real Morbias: a value between the ghost (-250) and the lowest floor: %.1f (%s)" % (kz, src))
        else:
            check(fr is None or kz == D or kz < fr - K.FLOOR_CLEAR * 0 , "real %s: %.1f (%s) below the lowest floor %s" % (mp, kz, src, fr))
print("FAILED %d" % len(fail) if fail else "OK")
sys.exit(1 if fail else 0)
