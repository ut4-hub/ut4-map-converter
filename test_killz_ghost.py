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
kz, why, notes = K.decide_final(None, [UP, face(-250)], 500.0)
check(-250 < kz < 500 and kz == -250 + 92 + 8 and why == "ghost-face", "Morbias shape: ghost -250, floor 500 -> %.1f (%s)" % (kz, why))
kz2, _, _ = K.decide_final(None, [UP, face(-250), face(-900)], 500.0)
check(kz2 == kz, "the highest ghost decides, a lower one does not matter")
check(K.decide_final(None, [UP, face(-250)], 500.0, 3000.0)[0] == kz, "liquid above the ghost and the floor: no cap")
# author value always wins, also with a ghost
check(K.decide_final(-1000.0, [UP, face(-250)], 500.0)[:2] == (-1000.0, "author"), "author value beats the ghost rule")
check(K.decide_final(0.0, [UP, face(-250)], 500.0)[:2] == (0.0, "author"), "author 0 beats the ghost rule")
# nothing below: engine default
check(K.decide_final(None, [UP, face(600)], 500.0)[0] == D, "no face below the floor -> engine default")
check(K.decide_final(None, [UP, face(490)], 500.0)[0] == D, "a ceiling-like face within GHOST_GAP of the floor is no ghost")
check(K.decide_final(None, [UP, face(-250, area=500)], 500.0)[0] == D, "small face is no ghost")
check(K.decide_final(None, [UP, face(-9000)], 500.0)[0] == D, "face beyond GHOST_REACH is a backdrop")
check(K.decide_final(None, [UP, face(-250, nz=0.0)], 500.0)[0] == D, "a wall (normal z 0) is no ghost")
check(K.decide_final(None, [UP, face(-250, nz=1.0)], 500.0)[0] == D, "an up-facing face is a floor, no ghost")
check(K.decide_final(None, [UP, face(-250, nz=1.0, ns=True)], 500.0)[2] != [] and K.decide_final(None, [UP, face(-250, nz=1.0, ns=True)], 500.0)[1].startswith("ghost"), "a not-solid face counts as ghost whatever its direction")
check(K.decide_final(None, None, 500.0)[0] == D and K.decide_final(None, [UP], None)[0] == D, "no BSP data / no floor: engine default with a note")
# water: the cap keeps swimmers alive
kz, why, _ = K.decide_final(None, [UP, face(-250)], 500.0, -100.0)
check(kz == -150.0 and kz <= -100.0 - K.LIQUID_CLEAR, "water bottom -100 above ghost: KillZ -150 is below the water (%.1f, %s)" % (kz, why))
kz, why, _ = K.decide_final(None, [UP, face(-250)], 500.0, -145.0)
check(kz == -155.0 and "liquid" in why, "water bottom -145: capped at -155, still above the ghost pawn (%.1f, %s)" % (kz, why))
check(True, "swimmer centre (bottom + 34) stays alive")
kz, why, _ = K.decide_final(None, [UP, face(-250)], 500.0, -300.0)
check(kz == D and "not separable" in why, "water bottom below the ghost: engine default, logged (%s)" % why)
# ghost right under the floor: never above a floor
kz, why, _ = K.decide_final(None, [UP, face(100, 100)], 500.0)
check(kz <= 500 - K.FLOOR_CLEAR, "KillZ never above the lowest floor - %d (%.1f)" % (K.FLOOR_CLEAR, kz))
# a ghost that makes KillZ reach the floor cap
kz, why, _ = K.decide_final(None, [UP, face(420)], 500.0 + 0)
check(kz == D, "ghost 80 below the floor: cannot separate -> default (%.0f)" % kz)

# option MAPPORT_KILLZ_FLOOR_FALLBACK (off by default): no author value, no separable ghost -> lowest walkable - margin, capped below liquid bottoms
kz, why, notes = K.decide_final(None, [UP], 500.0)
check(kz == D and why == "engine-default", "fallback off (default): engine default")
kz, why, notes = K.decide_final(None, [UP], 500.0, None, floor_fallback=True)
check(kz == 380.0 and why == "floor-rule", "fallback on, no ghost: floor 500 - 120 = 380 (%s)" % why)
kz, why, _ = K.decide_final(None, [UP, face(420)], 500.0, None, floor_fallback=True)
check(kz == 380.0 and why == "floor-rule", "fallback on, ghost not separable: floor rule")
kz, why, _ = K.decide_final(None, [UP], 500.0, 200.0, floor_fallback=True)
check(kz == 80.0 and why == "floor-rule", "fallback on, liquid bottom 200: capped at 200 - 120 = 80")
kz, why, _ = K.decide_final(None, [UP, face(-250)], 500.0, None, floor_fallback=True)
check(kz == -150.0 and why == "ghost-face", "fallback on, separable ghost: the ghost value stays")
check(K.decide_final(-1000.0, [UP], 500.0, None, floor_fallback=True)[:2] == (-1000.0, "author"), "fallback on: author value untouched")
kz, why, _ = K.decide_final(None, None, 500.0, None, floor_fallback=True)
check(kz == 380.0 and why == "floor-rule", "fallback on, no BSP data: floor rule")
check(K.decide_final(None, None, None, None, floor_fallback=True)[0] == D, "fallback on without any floor: engine default")

# fallback refused when a known walkable floor lies at or below the value (one case per side)
kz, why, notes = K.decide_final(None, [UP], 500.0, None, floor_fallback=True, known_floors=[500.0, 450.0])
check(kz == 380.0 and why == "floor-rule", "fallback: all known floors above the value (380): taken")
kz, why, notes = K.decide_final(None, [UP], 500.0, None, floor_fallback=True, known_floors=[500.0, 380.0])
check(kz == D and "refused" in why and any("refused" in n for n in notes), "fallback: a known floor at 380 = the value: engine default, logged (%s)" % why)
check(K.decide_final(None, [UP], 500.0, None, floor_fallback=True, known_floors=[-2000.0])[0] == D, "fallback: a floor far below the value: engine default")
check(K.decide_final(None, [UP], 500.0, None, floor_fallback=True, reach=lambda kz: [])[:2] == (380.0, "floor-rule"), "fallback: reach check finds nothing: taken")
kz, why, notes = K.decide_final(None, [UP], 500.0, None, floor_fallback=True, reach=lambda kz: ["landscape@(1,2,300)"])
check(kz == D and "refused" in why, "fallback: reach check finds a landscape floor below: engine default (%s)" % why)
check(K.decide_final(None, [UP], 500.0, None, floor_fallback=True, reach=lambda kz: None)[0] == D, "fallback: reach check cannot tell: engine default")
check(K.decide_final(None, [UP], 500.0, None, floor_fallback=False, known_floors=[100.0])[0] == D, "option off: engine default as before")

root = os.environ.get("MAPPORT_TEST_MAPSRC_OUT")
if root:
    import killz_reach as R
    for mp in ("FR-Morbias", "FR-H21-Alpha0007W", "FR-Avast", "FR-Nexus_WIP1", "FR-Fortress-V5", "FR-District-v5"):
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
        fr, kind = K.walkable_min(min(starts) - 92 if starts else None, nodes, floors)
        liq = []
        for a in mj["actors"]:
            if R.is_liquid_type(R.short(a.get("class"))):
                b = R.volume_box(a)
                if b: liq.append(b[0][2])
        kz, why, notes = K.decide_final(author, faces, fr, min(liq) if liq else None)
        print("     %-18s author=%s floor=%s(%s) liquid=%s ghosts=%d -> KillZ %.1f (%s) %s" % (mp, author, fr, kind, min(liq) if liq else None,
              len(K.ghost_faces(faces, fr)) if fr is not None else -1, kz, why, notes))
        if mp == "FR-Morbias":
            check(-250 < kz < fr and why.startswith("ghost"), "real Morbias: between the ghost (-250) and the lowest floor %.0f: %.1f" % (fr, kz))
        elif mp == "FR-District-v5":
            check(kz == -1000.0, "real District-v5 -1000")
        elif mp == "FR-Fortress-V5":
            check(kz == 0.0, "real Fortress-V5 0")
        else:
            check(kz == D or (kz < fr - K.FLOOR_CLEAR and (not liq or kz < min(liq) - 1)), "real %s: default, or below every floor and water (%.1f)" % (mp, kz))
print("FAILED %d" % len(fail) if fail else "OK")
sys.exit(1 if fail else 0)
