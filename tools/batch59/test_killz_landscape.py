#!/usr/bin/env python3
"""test_killz_landscape.py: KILLZ-REACH reads a landscape without a Landscape actor (FR-Mars: landscape.json rootLoc / rootScale), a rotated landscape (FR-CanyonWIP4:
roll -2.8) and a level whose Model objects have no built faces (FR-MoonPatrol).  python3 tools/batch59/test_killz_landscape.py   (exit 0 = every case held)"""
import gzip, json, os, shutil, struct, sys, tempfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import killz_reach as K
import test_killz_reach as T

fail = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond: fail.append(what)


def png16(path, rows):
    h, w = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + b"".join(struct.pack(">H", v) for v in r) for r in rows)
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


HIGH, LOW = 32768 + 51, 32768 - 1536          # z = (H - 32768) / 128 * 100: +40 and -1200


def land_map(root, actor=None, rot=None, root_tf=True):
    T.build(root, author=-3000.0, floors=(), nodes=((0, 0, 100),), start_z=100.0)
    os.makedirs(os.path.join(root, "bundle", "heightmaps"))
    png16(os.path.join(root, "bundle", "heightmaps", "c.png"), [[HIGH, HIGH, LOW, LOW, LOW] for _ in range(5)])
    ls = {"components": [{"bx": -1, "by": -1, "file": "heightmaps/c.png"}]}
    if root_tf: ls.update({"rootLoc": [0, 0, 0], "rootScale": [100.0, 100.0, 100.0]})
    json.dump(ls, open(os.path.join(root, "mapsrc", "landscape.json"), "w"))
    if actor:
        m = json.load(open(os.path.join(root, "mapsrc", "map.json")))
        p = {"RelativeLocation": {"X": 0, "Y": 0, "Z": 0}, "RelativeScale3D": {"X": 100.0, "Y": 100.0, "Z": 100.0}}
        if rot: p["RelativeRotation"] = rot
        m["actors"].append({"class": "/Script/Landscape.Landscape", "name": "Landscape_1", "props": {"RootComponent": {"$ref": "Landscape_1.Root"}},
                            "sub": [{"id": "Landscape_1.Root", "class": "/Script/Engine.SceneComponent", "props": p}]})
        json.dump(m, open(os.path.join(root, "mapsrc", "map.json"), "w"))


def run(**kw):
    d = tempfile.mkdtemp()
    try:
        land_map(d, **kw)
        return K.check(d, -500.0)
    finally:
        shutil.rmtree(d, ignore_errors=True)


r = run(actor=True)
check(r["verdict"] == "FAIL" and any(h[0] == "landscape" for h in r["hits"]), "a landscape with its actor: terrain below ours that a walker reaches is a hit (%s)" % (r["details"][:90],))
r = run(actor=False)
check(r["verdict"] == "FAIL" and any(h[0] == "landscape" for h in r["hits"]), "no Landscape actor: rootLoc / rootScale of landscape.json are used, same hit (%s)" % (r["details"][:90],))
r = run(actor=False, root_tf=False)
check(r["verdict"] == "FAIL" and "UNREADABLE" in r["details"] and "rootLoc" in r["details"], "no actor and no stored transform: UNREADABLE with its reason (%s)" % (r["details"][:90],))
r = run(actor=True, rot={"Pitch": 0.0, "Roll": -2.8125, "Yaw": 0.0})
check(r["verdict"] == "FAIL" and any(h[0] == "landscape" for h in r["hits"]), "a landscape rolled by -2.8 degrees is read, not UNREADABLE (%s)" % (r["details"][:90],))
# the rotation really moves the samples: yaw 90 turns (x, y) into (-y, x)
d = tempfile.mkdtemp()
try:
    land_map(d, actor=True, rot={"Pitch": 0.0, "Roll": 0.0, "Yaw": 90.0})
    acts = json.load(open(os.path.join(d, "mapsrc", "map.json")))["actors"]
    s, n, step = K.landscape_samples(d, acts)
    d2 = tempfile.mkdtemp()
    land_map(d2, actor=True)
    s0, _, _ = K.landscape_samples(d2, json.load(open(os.path.join(d2, "mapsrc", "map.json")))["actors"])
    shutil.rmtree(d2, ignore_errors=True)
    ok = all(abs(a[0] - (-b[1])) < 1e-6 and abs(a[1] - b[0]) < 1e-6 and abs(a[2] - b[2]) < 1e-6 for a, b in zip(s, s0))
    check(ok and len(s) == 25, "yaw 90 turns every sample (x, y) into (-y, x), z unchanged")
finally:
    shutil.rmtree(d, ignore_errors=True)
# a level whose Model objects carry no built faces (FR-MoonPatrol): a note, not UNREADABLE
d = tempfile.mkdtemp()
try:
    T.build(d, author=-3000.0, floors=(), nodes=((0, 0, 100),), start_z=100.0)
    with gzip.open(os.path.join(d, "bundle", "level", "bsp.json.gz"), "wt") as f:
        json.dump({"objects": [{"class": "/Script/Engine.Model", "data": {"Nodes": [], "Surfs": [], "VertexBuffer": {}}}] * 2}, f)
    r = K.check(d, -500.0)
    check(r["verdict"] == "OK", "Model objects without built faces: no BSP floors, the check goes on (%s)" % (r["details"][:80],))
    with gzip.open(os.path.join(d, "bundle", "level", "bsp.json.gz"), "wt") as f:
        json.dump({"objects": []}, f)
    r = K.check(d, -500.0)
    check(r["verdict"] == "FAIL" and "UNREADABLE no level Model" in r["details"], "no Model object at all: still UNREADABLE with its reason")
finally:
    shutil.rmtree(d, ignore_errors=True)
print("FAILED %d" % len(fail) if fail else "OK")
sys.exit(1 if fail else 0)
