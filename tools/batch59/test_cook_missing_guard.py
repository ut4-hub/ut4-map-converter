"""test_cook_missing_guard.py: cook_missing_guard.py: file in stock = stop; nowhere = line; screenshot = line; log missing/empty/old = NOT-RUN; Windows file; stock list."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import cook_missing_guard as G
fail = 0
def ok(n, c):
    global fail
    print(("PASS " if c else "FAIL ") + n); fail += (not c)
d = tempfile.mkdtemp(); st = d + "/stock"; ho = d + "/ho"
os.makedirs(st + "/StarterContent/Materials"); open(st + "/StarterContent/Materials/M_Rock_Sandstone.uasset", "w").write("x")
os.makedirs(ho + "/RecoveredMaps"); open(ho + "/RecoveredMaps/M_RecoveredPBR.uasset", "w").write("x")
L = lambda a, b: "LogCook: Display: Package %s has a dependency on package %s which does not exist.\n" % (a, b)
def w(name, body):
    p = d + "/" + name; open(p, "w").write(body); return p
now = time.time()
p = w("a.log", "LogCook: Display: start\n" + L("/Game/A/SM_Beam", "/Game/StarterContent/Materials/M_Rock_Sandstone") + L("/Game/A/SM_X", "/Game/Gone/T_Lost"))
v, line, rec = G.judge(p, now - 5, st, ho, "Mac", "FR-X", "overlay not active or incomplete")
ok("file in stock = FAIL, names file and asker and the hint", v == "FAIL" and "M_Rock_Sandstone" in line and "SM_Beam" in line and "overlay not active or incomplete" in line)
ok("a package in no copy goes to the record", any("T_Lost" in r for r in rec))
p = w("b.log", "LogCook: x\n" + L("/Game/A/SM_X", "/Game/Gone/T_Lost"))
v, line, rec = G.judge(p, now - 5, st, ho, "Linux", "FR-X"); ok("nowhere = OK with a record line, no stop", v == "OK" and len(rec) == 1 and "T_Lost" in rec[0])
p = w("c.log", "LogCook: x\n" + L("/Game/CWL/a", "/Game/RestrictedAssets/CWL/HighresScreenshot00036") + L("/Game/Maps/b", "/Game/RestrictedAssets/Maps/LevelShots/shot_X") + L("/Game/a", "/Game/D/Screenshot_2020-10-15_125107"))
os.makedirs(st + "/RestrictedAssets/CWL"); open(st + "/RestrictedAssets/CWL/HighresScreenshot00036.uasset", "w").write("x")
v, line, rec = G.judge(p, now - 5, st, ho); ok("screenshots and preview pictures are never a stop, even when the file exists", v == "OK" and len(rec) == 3)
p = w("d.log", "LogCook: x\n" + L("/Game/RestrictedAssets/mm/MM_Glass", "/Game/RecoveredMaps/M_RecoveredPBR"))
v, line, rec = G.judge(p, now - 5, st, ho); ok("file in the map's hand-off = FAIL", v == "FAIL" and "M_RecoveredPBR" in line)
v, line, rec = G.judge(d + "/none.log", now, st, ho); ok("log missing = NOT-RUN", v == "NOT-RUN")
v, line, rec = G.judge(w("e.log", ""), now - 5, st, ho); ok("log empty = NOT-RUN", v == "NOT-RUN")
v, line, rec = G.judge(w("f.log", "hello\n"), now - 5, st, ho); ok("not a cook log = NOT-RUN", v == "NOT-RUN")
os.utime(d + "/b.log", (now - 3600, now - 3600)); v, line, rec = G.judge(d + "/b.log", now, st, ho); ok("a log older than this cook = NOT-RUN", v == "NOT-RUN")
v, line, rec = G.judge(d + "/b.log", now, "/nonexistent/stock", ho); ok("stock content not there = NOT-RUN", v == "NOT-RUN")
sl = w("stock.txt", "/Game/StarterContent/Materials/M_Rock_Sandstone\nRestrictedAssets/X/Y\n")
v, line, rec = G.judge(d + "/a.log", 0, sl, ""); ok("stock as a package list (Mac) = FAIL", v == "FAIL" and "M_Rock_Sandstone" in line)
wf = w("cook-missing.txt", "# cook-missing\n" + L("/Game/A/SM_Beam", "/Game/StarterContent/Materials/M_Rock_Sandstone"))
v, line, rec = G.judge(wf, 0, st, ""); ok("Windows file: judged like a log", v == "FAIL")
wf = w("cook-missing0.txt", "# cook-missing\n"); v, line, rec = G.judge(wf, 0, st, ""); ok("Windows file with only the header = OK (no missing lines)", v == "OK")
sys.exit(1 if fail else 0)
