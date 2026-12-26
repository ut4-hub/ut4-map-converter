import sys
import grid_rule as g
ok = bad = 0
def check(n, c):
    global ok, bad
    print(("PASS " if c else "FAIL ") + n); ok += c; bad += (not c)
A = ((100, 200, 300), (0, 90, 0), (1, 1, 1))
check("stock, unchanged, same placement = as in the original", g.classify(True, False, A, A)[0])
check("counter-case: custom mesh with no collision still fails", not g.classify(False, False, A, A)[0] and g.classify(False, False, A, A)[1] == "custom mesh")
check("stock mesh moved by 40 uu is not 'as in the original'", not g.classify(True, False, ((140, 200, 300), (0, 90, 0), (1, 1, 1)), A)[0])
check("stock mesh with our override is not 'as in the original'", not g.classify(True, True, A, A)[0])
check("unknown author placement is not 'as in the original'", not g.classify(True, False, A, None)[0])
check("yaw 90 vs -270 is the same rotation", g.same_placement(A, ((100, 200, 300), (0, -270, 0), (1, 1, 1))))
check("scale 1.2 vs 1.0 differs", not g.same_placement(A, ((100, 200, 300), (0, 90, 0), (1.2, 1, 1))))
dump = [{"Outer": "SMA_1", "Type": "StaticMeshComponent", "Properties": {"RelativeLocation": {"X": 1, "Y": 2, "Z": 3}, "RelativeRotation": {"Yaw": 45}}},
        {"Outer": "SMA_2", "Type": "BoxComponent", "Properties": {}}]
t = g.author_transform(dump, "SMA_1")
check("author_transform reads loc/rot, defaults scale 1", t == ((1, 2, 3), (0.0, 45, 0.0), (1.0, 1.0, 1.0)))
check("author_transform: no static mesh component = None", g.author_transform(dump, "SMA_2") is None and g.author_transform(dump, "none") is None)
bp = {"/Game/Foo/Bar"}
check("stock: in the base pak list", g.is_stock("/Game/Foo/Bar", bp))
check("stock: Epic root not in the list (Chill WinterTree_2)", g.is_stock("/Game/RestrictedAssets/Environments/Chill/ProtoType/Meshes/Trees/WinterTree_2", bp))
check("counter-case: a map's own mesh is never stock", not g.is_stock("/Game/tidu/FR-Poundhouse/PH_RallyPoint", bp) and not g.is_stock("/Game/RecoveredMaps/SM_X", bp) and not g.is_stock(None, bp))
print("%d passed, %d failed" % (ok, bad)); sys.exit(1 if bad else 0)
