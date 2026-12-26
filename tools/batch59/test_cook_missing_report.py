"""test_cook_missing_report.py: cook_missing_report.py on made-up logs and folders."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import cook_missing_report as R
fail = 0
def ok(n, c):
    global fail
    print(("PASS " if c else "FAIL ") + n); fail += (not c)
d = tempfile.mkdtemp(); st = d + "/stock"; ho = d + "/ho"
for p in ("StarterContent/Materials/M_Rock_Sandstone.uasset", "StarterContent/Textures/T_Rock_Sandstone_D.uasset"): os.makedirs(os.path.dirname(st + "/" + p), exist_ok=True); open(st + "/" + p, "w").write("x")
os.makedirs(ho + "/FR-Y/Content/RestrictedAssets/X", exist_ok=True); open(ho + "/FR-Y/Content/RestrictedAssets/X/S_Door.uasset", "w").write("x")
log = d + "/FR-X_cook_mac.log"
open(log, "w").write("LogCook: Display: Package /Game/A/SM_Beam has a dependency on package /Game/StarterContent/Materials/M_Rock_Sandstone which does not exist.\n"
                     "LogCook: Display: Package /Game/A/SM_Crate has a dependency on package /Game/StarterContent/Materials/M_Rock_Sandstone which does not exist.\n"
                     "LogCook: Display: Package /Game/A/SM_Beam has a dependency on package /Game/Gone/T_Lost_N which does not exist.\n"
                     "LogCook: Display: Package /Game/A/SM_Beam has a dependency on package /Engine/Foo/Bar which does not exist.\n")
log2 = d + "/FR-Y_cook_Linux.log"; open(log2, "w").write("LogCook: Display: Package /Game/B/BP_Door has a dependency on package /Game/RestrictedAssets/X/S_Door which does not exist.\n")
rs = R.rows([log, log2], st, ho, {"FR-Y"})
ok("engine packages are not listed, the three /Game ones are", len(rs) == 3)
ok("public maps first", rs[0]["map"] == "FR-Y" and rs[0]["public"])
a = [r for r in rs if r["pkg"].endswith("M_Rock_Sandstone")][0]
ok("stock hit: material, platform Mac, asked by two packages", a["stock"] and not a["handoff"] and a["kind"] == "material" and a["platform"] == "Mac" and a["n"] == 2)
b = [r for r in rs if r["pkg"].endswith("T_Lost_N")][0]; ok("in no copy: texture, neither stock nor hand-off", not b["stock"] and not b["handoff"] and b["kind"] == "texture")
c = rs[0]; ok("hand-off hit of the map's own folder: sound, Linux", c["handoff"] and not c["stock"] and c["kind"] == "sound" and c["platform"] == "Linux")
ok("kinds", R.kind("/Game/x/SM_Pipe01_N") == "mesh" and R.kind("/Game/x/P_Fire") == "particle" and R.kind("/Game/x/BP_Door") == "blueprint" and R.kind("/Game/x/Zzz") == "other")
sys.exit(1 if fail else 0)
