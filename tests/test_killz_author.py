"""test_killz_author.py -- python3 test_killz_author.py
The author's kill height (killz_rule.author_killz / decide_author): actors dump first, then mapsrc/map.json; a value found is set exactly;
no value = the engine default; nothing readable = KillZUnreadable (the step fails).
Synthetic cases always.  Real maps too when MAPPORT_TEST_MAPSRC_OUT (dir holding <Map>/mapsrc/map.json) is set;
MAPPORT_TEST_DUMPS (dir holding <Map>-actors.json) is optional."""
import json, os, sys
import killz_rule as K

fail = []
def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fail.append(what)

def dump(kz=None, ws=True):
    props = {"bAllowSideSwitching": True}
    if kz is not None:
        props["KillZ"] = kz
    return ([{"Type": "UTWorldSettings", "Name": "UTWorldSettings", "Outer": "PersistentLevel", "Properties": props}] if ws else []) + \
           [{"Type": "PlayerStart", "Name": "PlayerStart_0", "Outer": "PersistentLevel", "Properties": {}}]

def mapjson(kz=None, ws=True):
    props = {} if kz is None else {"KillZ": kz}
    return {"actors": ([{"class": "/Script/UnrealTournament.UTWorldSettings", "name": "WorldSettings", "props": props}] if ws else []) +
                      [{"class": "/Script/UnrealTournament.UTPlayerStart", "name": "S0", "props": {}}]}

def final(exports, mj):
    a, src, notes = K.author_killz(exports, mj)
    kz, why = K.decide_author(a)
    return kz, why, src

# District-v5: map.json KillZ -1000, no actors.json.  The old rule gave floor - 120 = -819.7 (floor -699.7).
kz, why, src = final(None, mapjson(-1000.0))
check(kz == -1000.0 and why == "author" and src == "map.json", "District-v5: map.json KillZ -1000, no dump -> -1000 (%s, %s)" % (why, src))
check(K.decide_old(-699.7, 120) == -819.7 and kz != K.decide_old(-699.7, 120), "District-v5: the old rule would have given -819.7")
# Fortress-V5: the author's value is 0 (a real value, not 'none')
kz, why, src = final(dump(0.0), mapjson(0.0))
check(kz == 0.0 and why == "author", "Fortress-V5: author KillZ 0 -> 0 exactly")
kz, why, src = final(None, mapjson(0.0))
check(kz == 0.0 and why == "author", "Fortress-V5 (map.json only): 0 -> 0")
# a map with actors.json
kz, why, src = final(dump(-500.0), None)
check(kz == -500.0 and src == "actors.json", "dump only: -500 exactly")
kz, why, src = final(dump(-500.0), mapjson(-900.0))
check(kz == -500.0 and src == "actors.json", "dump and map.json differ: the dump is used")
kz, why, src = final(dump(None), mapjson(-1000.0))
check(kz == -1000.0, "dump has none, map.json has one: the value found is set")
# no author value, both readable -> engine default, never floor - 120 (H21-Alpha0007W, Avast, Nexus_WIP1 shape)
for nm, ex, mj in (("both readable, none", dump(None), mapjson(None)), ("dump only, none", dump(None), None), ("map.json only, none", None, mapjson(None))):
    kz, why, src = final(ex, mj)
    check(kz == K.ENGINE_DEFAULT_KILLZ and why == "engine-default", "no author value (%s) -> engine default %.0f" % (nm, kz))
# neither readable -> fail with a clear message
for nm, ex, mj in (("both missing", None, None), ("dump without WorldSettings, no map.json", dump(None, ws=False), None),
                   ("both without WorldSettings", dump(None, ws=False), mapjson(None, ws=False)), ("junk", {"x": 1}, {"actors": 5})):
    try:
        K.author_killz(ex, mj); check(False, "%s must raise" % nm)
    except K.KillZUnreadable as e:
        check("unknown" in str(e) and len(str(e)) > 20, "%s -> KillZUnreadable: %s" % (nm, e))
try:
    K.author_killz(dump("x"), None); check(False, "non-numeric KillZ must raise")
except K.KillZUnreadable:
    check(True, "non-numeric KillZ is unreadable")
# a dump that is unreadable but map.json readable: map.json decides
kz, why, src = final(dump(None, ws=False), mapjson(-1000.0))
check(kz == -1000.0 and src == "map.json", "dump without WorldSettings falls back to map.json")

# real maps
root = os.environ.get("MAPPORT_TEST_MAPSRC_OUT"); dumps = os.environ.get("MAPPORT_TEST_DUMPS")
if root:
    want = {"FR-District-v5": -1000.0, "FR-Fortress-V5": 0.0, "FR-Avast": K.ENGINE_DEFAULT_KILLZ, "FR-H21-Alpha0007W": K.ENGINE_DEFAULT_KILLZ,
            "FR-Nexus_WIP1": K.ENGINE_DEFAULT_KILLZ, "FR-Morbias": K.ENGINE_DEFAULT_KILLZ}
    for mp, w in sorted(want.items()):
        p = os.path.join(root, mp, "mapsrc", "map.json")
        if not os.path.exists(p):
            print("skip %s (no map.json)" % mp); continue
        ex = None
        if dumps and os.path.exists(os.path.join(dumps, mp + "-actors.json")):
            ex = json.load(open(os.path.join(dumps, mp + "-actors.json"), encoding="utf-8"))
        kz, why, src = final(ex, json.load(open(p, encoding="utf-8")))
        check(kz == w, "real %s: %.1f (%s, %s), expected %.1f" % (mp, kz, why, src, w))
print("FAILED %d" % len(fail) if fail else "OK")
sys.exit(1 if fail else 0)
