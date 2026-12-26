#!/usr/bin/env python3
"""test_pak_sanity.py: pak_list.py / pak_sanity.py (the publish check of Windows and Mac paks).  Offline: paks are built here in the v11 layout, plus the REAL file that was public with one entry
(testdata/heist_plus_empty_windows.pak, FR-Heist+ Windows 2026-12-26: 500 bytes, only a version.txt)."""
import os, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
import pak_list
def fstr(s): b = s.encode() + b"\0"; return struct.pack("<i", len(b)) + b
def make(path, names, pad=0):
    """a v11 pak with a full directory index (the part pak_list reads); entry data is not real"""
    body = b"x" * pad; dirs = {}
    for n in names:
        n = n.replace("UnrealTournament/", "", 1); d, f = n.rsplit("/", 1); dirs.setdefault("/" + d + "/", []).append(f)
    fd = struct.pack("<i", len(dirs))
    for d, fs in dirs.items():
        fd += fstr(d) + struct.pack("<i", len(fs)) + b"".join(fstr(f) + struct.pack("<i", 0) for f in fs)
    fdoff = len(body); body += fd
    idx = fstr("../../../UnrealTournament/") + struct.pack("<iQ", len(names), 0) + struct.pack("<i", 0) + struct.pack("<i", 1) + struct.pack("<qq", fdoff, len(fd)) + b"\0" * 20 + struct.pack("<i", 0) + struct.pack("<i", 0)
    ioff = len(body); body += idx
    foot = b"\0" * 16 + b"\0" + struct.pack("<IIqq", pak_list.MAGIC, 11, ioff, len(idx)) + b"\0" * 20 + b"\0" * 160
    open(path, "wb").write(body + foot)
def run(*a):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pak_sanity.py")] + list(a), capture_output=True, text=True); return r.returncode, r.stdout.strip()
T = tempfile.mkdtemp(); fail = 0
def check(ok, name):
    global fail; print("%s %s" % ("PASS" if ok else "FAIL", name)); fail |= 0 if ok else 1
LIN = ["Content/RecoveredMaps/FR-A.umap", "Content/RecoveredMaps/FR-A_BuiltData.uasset", "Content/RecoveredMaps/FR-A_BuiltData.uexp", "Content/RecoveredMaps/CollFix/SM_X.uasset"]
make(T + "/lin.pak", ["UnrealTournament/" + n for n in LIN], pad=1000)
e = pak_list.entries(T + "/lin.pak"); check(len(e) == 4 and "unrealtournament/content/recoveredmaps/fr-a.umap" in e, "pak_list reads the full directory index (names joined with the mount point, lower case)")
real = os.path.join(HERE, "testdata", "heist_plus_empty_windows.pak")
rc, o = run(real, "--linux", T + "/lin.pak"); check(rc == 1 and o.startswith("REFUSE heist_plus_empty_windows.pak: no .umap among its 1 entries"), "the real FR-Heist+ Windows file (500 bytes, 1 entry) is refused: " + o[:80])
make(T + "/ok.pak", ["UnrealTournament/" + n for n in LIN], pad=900); rc, o = run(T + "/ok.pak", "--linux", T + "/lin.pak"); check(rc == 0 and o.startswith("OK"), "a complete platform pak passes")
OWN = "Content/RestrictedAssets/Maps/P4V/Floorpiece_01_N.uasset"; STK = "Content/RestrictedAssets/Env/Stock.uasset"
make(T + "/linf.pak", ["UnrealTournament/" + n for n in LIN + [OWN, STK]], pad=1000); open(T + "/stock.tsv", "w").write("RestrictedAssets/Env/Stock.uasset\tabc\n")
rc, o = run(T + "/ok.pak", "--linux", T + "/linf.pak", "--stock", T + "/stock.tsv"); check(rc == 1 and "1 package(s) of the map are missing" in o and "floorpiece_01_n" in o, "a floor of the map that only Linux has: refused: " + o[:110])
make(T + "/okf.pak", ["UnrealTournament/" + n for n in LIN + [OWN]], pad=1000); rc, o = run(T + "/okf.pak", "--linux", T + "/linf.pak", "--stock", T + "/stock.tsv"); check(rc == 0 and o.startswith("OK"), "a file of the original game may be missing")
make(T + "/linm.pak", ["UnrealTournament/" + n for n in LIN + ["Content/RecoveredMaps/MatFix/M_A_Rebuilt.uasset"]], pad=1000); rc, o = run(T + "/ok.pak", "--linux", T + "/linm.pak", "--stock", T + "/stock.tsv"); check(rc == 0 and "NOTE 1 replacement" in o, "a replacement material only Linux uses: a note")
rc, o = run(T + "/ok.pak", "--linux", T + "/linf.pak"); check(rc == 0 and "NOTE" in o, "without the list of original files: a note only")
make(T + "/nobd.pak", ["UnrealTournament/" + n for n in LIN if "BuiltData" not in n], pad=900); rc, o = run(T + "/nobd.pak", "--linux", T + "/lin.pak"); check(rc == 1 and "no BuiltData although the Linux pak has it" in o, "BuiltData missing while Linux has it: refused")
make(T + "/nobd2.pak", ["UnrealTournament/" + n for n in LIN if "BuiltData" not in n], pad=900); make(T + "/lin2.pak", ["UnrealTournament/" + n for n in LIN if "BuiltData" not in n], pad=900)
rc, o = run(T + "/nobd2.pak", "--linux", T + "/lin2.pak"); check(rc == 0, "no BuiltData in Linux either: fine")
make(T + "/small.pak", ["UnrealTournament/" + n for n in LIN], pad=10); make(T + "/big.pak", ["UnrealTournament/" + n for n in LIN], pad=100000)
rc, o = run(T + "/small.pak", "--linux", T + "/big.pak"); check(rc == 1 and "under 50%" in o, "under half the Linux size without a reason: refused")
rc, o = run(T + "/small.pak", "--linux", T + "/big.pak", "--reason", "Windows pak has no shaders listed twice"); check(rc == 0, "... with a written reason: passes")
open(T + "/junk.pak", "wb").write(b"not a pak" * 100); rc, o = run(T + "/junk.pak", "--linux", "-"); check(rc == 1 and "cannot read the pak" in o, "an unreadable file is refused, never judged fine")
rc, o = run(T + "/ok.pak", "--linux", T + "/junk.pak"); check(rc == 1 and "cannot read the Linux pak" in o, "an unreadable Linux pak to compare with: refused")

# pak_imports.check: imports of the pak's own packages against the pak and the client's base list (FR-CWLv9d Windows: 86 imported packages in neither)
import pak_imports
R2 = T + "/ext"; os.makedirs(R2 + "/UnrealTournament/Content/RecoveredMaps/CollFix"); os.makedirs(R2 + "/Engine/Content")
for f in ("UnrealTournament/Content/RecoveredMaps/FR-Z.umap", "UnrealTournament/Content/RecoveredMaps/CollFix/SM_Have.uasset", "Engine/Content/E_Have.uasset"): open(os.path.join(R2, f), "wb").write(b"x")
IMP = {"FR-Z.umap": ["/Game/RecoveredMaps/CollFix/SM_Have", "/Game/RecoveredMaps/CollFix/SM_Gone", "/Game/RestrictedAssets/InClient", "/Engine/E_Have", "/Script/Engine", "Class", "/Plugin/X"], "SM_Have.uasset": [], "E_Have.uasset": []}
rd = lambda p: {"imports": IMP[os.path.basename(p)]}
nread, nfail, refs, miss, nroot = pak_imports.check(R2, {"unrealtournament/content/restrictedassets/inclient.uasset"}, rd)
check([m[0] for m in miss] == ["unrealtournament/content/recoveredmaps/collfix/sm_gone"] and nread == 3 and nroot == 1, "pak_imports: an import in neither the pak nor the base list is REALLY missing; pak, base list, /Script and plugin roots are not")
nread, nfail, refs, miss, nroot = pak_imports.check(R2, {"unrealtournament/content/restrictedassets/inclient.uasset", "unrealtournament/content/recoveredmaps/collfix/sm_gone.uasset"}, rd)
check(miss == [], "pak_imports: nothing missing when the base list has it")

# a pak mounted at ../../../UnrealTournament/ extracts as Content/... (no UnrealTournament/ prefix): its own packages still count as present (the false 86 of FR-CWLv9d Windows)
R3 = T + "/ext3"; os.makedirs(R3 + "/Content/RecoveredMaps/CollFix")
for f in ("Content/RecoveredMaps/FR-Z.umap", "Content/RecoveredMaps/CollFix/SM_Have.uasset"): open(os.path.join(R3, f), "wb").write(b"x")
IMP = {"FR-Z.umap": ["/Game/RecoveredMaps/CollFix/SM_Have"], "SM_Have.uasset": []}
nread, nfail, refs, miss, nroot = pak_imports.check(R3, set(), rd)
check(miss == [] and nread == 2, "pak_imports: a pak extracted as Content/... (mount ../../../UnrealTournament/) finds its own packages")

# mount ../../../ (UnrealTournament/Content/...) and ../../../UnrealTournament/ (Content/...) both find the pak's own packages
R4 = T + "/ext4"; os.makedirs(R4 + "/UnrealTournament/Content/RecoveredMaps")
for f in ("UnrealTournament/Content/RecoveredMaps/FR-Z.umap", "UnrealTournament/Content/RecoveredMaps/FR-Z_BuiltData.uasset"): open(os.path.join(R4, f), "wb").write(b"x")
IMP = {"FR-Z.umap": ["/Game/RecoveredMaps/FR-Z_BuiltData"], "FR-Z_BuiltData.uasset": []}
check(pak_imports.check(R4, set(), rd)[3] == [], "pak_imports: mount ../../../ finds the pak's own packages")
# control: the pak's own BuiltData flagged missing = checker unsure, not missing
R5 = T + "/ext5"; os.makedirs(R5 + "/Other/RecoveredMaps")
for f in ("Other/RecoveredMaps/FR-Z.umap", "Other/RecoveredMaps/FR-Z_BuiltData.uasset"): open(os.path.join(R5, f), "wb").write(b"x")
pak_imports.check(R5, set(), rd); check(pak_imports.check.shifted == 1, "pak_imports: own package found under another folder = checker unsure (shifted), not missing")
sys.exit(fail)
