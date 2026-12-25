"""cases_a.py - level A regression cases that need fixtures cut from real dumps (pure Python, no Unreal, no host).
Each case is a function that raises AssertionError on failure; run_regress.py runs them (CASES) next to the existing test scripts.
Fixtures: fixtures/ (cut read-only from the hosts' dumps, 2026-12-25).  Add a case here for every fault class a map taught us."""
import gzip, json, os, re, subprocess, sys, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)
FX = os.path.join(HERE, "fixtures")
def read(f): return open(os.path.join(ROOT, f), encoding="utf-8").read()
def fx(n):
    p = os.path.join(FX, n)
    return json.load(gzip.open(p, "rt") if p.endswith(".gz") else open(p))

def lucalis_stairs():
    """FR-Lucalis lost 6 triangles to the old stair rule and shipped: a pak from the old rule is never ready, whatever the caller says."""
    def run(bsptex, tsv=None):
        T = tempfile.mkdtemp()
        try:
            os.makedirs(T + "/W/ready"); os.makedirs(T + "/W/batch59"); os.makedirs(T + "/R/FR-Lucalis/paks")
            open(T + "/R/FR-Lucalis/paks/FR-Lucalis-Recovered-LinuxNoEditor.pak", "w").write("pak")
            open(T + "/R/FR-Lucalis/FR-Lucalis.umap", "w").write("")
            if bsptex is not None:
                open(T + "/W/FR-Lucalis_bsptex.txt", "w").write(bsptex); os.utime(T + "/W/FR-Lucalis_bsptex.txt", (1, 1))      # the convert is older than the pak
            if tsv: open(T + "/W/batch59/stair_ok.tsv", "w").write(tsv)
            env = dict(os.environ, MAPPORT_WORK=T + "/W", MAPPORT_RECOVERED=T + "/R", MAPPORT_DATA=T)
            subprocess.run([sys.executable, os.path.join(ROOT, "ready_record.py"), "FR-Lucalis", "--from-checker"], env=env, capture_output=True, text=True, cwd=T)
            return json.load(open(T + "/W/ready/FR-Lucalis.json"))
        finally: shutil.rmtree(T)
    r = run("STAIR-DECONFLICT slices=14 drop=True\n")
    assert r["status"] == "pending" and "old stair rule" in (r["reason"] or ""), "old rule with --from-checker must stay pending: %s" % r["reason"]
    r = run("STAIR-DECONFLICT slices=14 drop=False\n")
    assert "stair" not in (r["reason"] or "").lower(), "new rule (drop=False) is not held by the stair gate: %s" % r["reason"]
    r = run("STAIR-DECONFLICT slices=0 drop=True\n")
    assert "stair" not in (r["reason"] or "").lower(), "no stair boxes: not held"
    sha = "x"
    r = run("STAIR-DECONFLICT slices=14 drop=True\n", "FR-Lucalis\t*\tdrop run at the lost pieces\n")
    assert "old stair rule" not in (r["reason"] or ""), "a stair_ok.tsv line releases it"
    assert 'MAPPORT_STAIR_DECONFLICT", "0"' in read("rebuild_bsp_textured.py"), "the drop rule is off by default"

def _killz(name):
    import killz_rule as K
    r = fx("killz_%s.json" % name)
    new, reason, notes = K.decide(r["floor"], r["margin"], r["src_killz"], r["volumes"])
    return r, new, reason

def killz_author_value_loh_iv():
    """FR-Loh-IV: the source carries KillZ -1500 (author value): it wins over the floor rule (-1092 - 120)."""
    r, new, reason = _killz("FR-Loh-IV")
    assert r["src_killz"] == -1500.0 and new == -1500.0, "author KillZ kept: got %s (%s)" % (new, reason)
    assert new == r["recorded_killz"], "the build recorded the same value"

def killz_no_author_value_ashes01_middlepoint():
    """FR-Ashes01 / FR-MiddlePoint: no KillZ in the source, no liquid volumes: floor - margin, as the builds recorded."""
    for n in ("FR-Ashes01", "FR-MiddlePoint"):
        r, new, reason = _killz(n)
        assert r["src_killz"] is None and not r["volumes"], n
        assert new == r["floor"] - r["margin"] == r["recorded_killz"], "%s: %s vs recorded %s" % (n, new, r["recorded_killz"])

def aquarium_volumes():
    """FR-Aquarium volume exports (29): the blocking-volume top-face samples and the author's gameplay properties read from the dump."""
    import bv_tops, volume_props as vp
    d = fx("aquarium_volumes.json.gz")
    ex = [{} for _ in range(d["n"])]
    for k, v in d["items"].items(): ex[int(k)] = v
    got = bv_tops.samples(ex, 4)
    assert got == d["expect_samples"], "bv_tops samples differ: %s vs %s" % (got, d["expect_samples"])
    assert got["volumes"] == 29 and got["blocking"] == 29, "29 blocking volumes"
    w = [vp.wanted(e) for e in ex if e.get("Type") in vp.PROPS]
    assert all(isinstance(x, dict) for x in w)

def aycombohon_blueprints():
    """FR-Aycombohon: its Generic_Lift Blueprints give lift columns from the author's UTReachSpec_Lift records and Lift Destination."""
    import lift_cols as lc
    d = json.load(open(os.path.join(ROOT, "testdata", "lift_aycombohon.json")))
    assert len(lc.reachspec_columns(d["specs"])) > 0
    assert lc.actor_column((0, 0, 0), ["BP_Own_C", "Generic_Lift_C"], lambda n: None) is not None, "parent class"
    assert lc.actor_column((0, 0, 0), ["BP_Own_C"], lambda n: (0, 0, d["lift2_dest"]["Z"]) if n == "Lift Destination" else None) is not None, "destination property"
    for f in ("collision_qa.py", "patch_nofloor.py"): assert "import lift_cols" in read(f), f

def city_landscape():
    """FR-City: root without RelativeScale3D = class default 128,128,256 (landscape_xform; its own test covers the numbers)."""
    j = open(os.path.join(ROOT, "test_landscape_xform.json")).read()
    assert "FR-City" in j and "FR-CanyonWIP4" in j, "the recorded landscape cases are in test_landscape_xform.json"
    import landscape_xform as lx
    assert lx.DEFAULT_SCALE == (128.0, 128.0, 256.0)

def heist_plus_name():
    """FR-Heist+: '+' is a legal map name (passed as -PACKAGE= / -PackageListFile=); spaces, brackets and umlauts are not."""
    import subprocess as sp
    def ok(n): return sp.run(["bash", os.path.join(ROOT, "map_name_ok.sh"), n], capture_output=True).returncode == 0
    assert ok("FR-Heist+") and ok("FR-Coastal"), "legal names"
    assert not ok("FR-Heist (1)") and not ok("DM-Müller") and not ok("a[b]"), "illegal names"
    rb = read("rebake.sh")
    assert "-PACKAGE=" in rb and "PackageListFile" in rb, "rebake.sh passes '+' names through -PACKAGE= / -PackageListFile="
    assert re.search(r"\*\[!A-Za-z0-9_\.\+-\]\*", rb), "rebake.sh refuses the same set"

def coastal_no_save_without_change():
    """FR-Coastal: a leg that changed nothing must not save (and so must not touch the level's timestamp / hash)."""
    s = read("fix_blitz_bases.py")
    assert re.search(r"if not DRY and CHANGED:\s*m\(\"save_map", s), "fix_blitz_bases.py saves only when CHANGED"
    r = read("rebuild_volumes.py")
    assert re.search(r"if changed:\s*\n\s*saved = ue\.save_map", r), "rebuild_volumes.py saves only when changed"

def case_differing_folders():
    """FR-LavaGiant / FR-Morbias_Gothic: Content/Textures beside Content/textures: the cook's path cache ignored case and left out
    existing files.  cook_missing.py names the packages the cook called missing although they are on disk."""
    T = tempfile.mkdtemp()
    try:
        os.makedirs(T + "/Content/Textures"); open(T + "/Content/Textures/a.uasset", "w").write("x")
        bad = "LogCook: Warning: dependency on package /Game/Textures/a which does not exist\nLogCook: dependency on package /Game/Textures/zz which does not exist\n"
        good = "LogCook: dependency on package /Game/Textures/zz which does not exist\n"
        for text, want in ((bad, "COOK-MISSING-CHECK FAIL 1 of 2"), (good, "COOK-MISSING-CHECK OK 0 of 1")):
            open(T + "/cook.log", "w").write(text)
            out = subprocess.run([sys.executable, os.path.join(ROOT, "cook_missing.py"), T + "/cook.log", T + "/Content"], capture_output=True, text=True).stdout
            assert out.startswith(want), "%r -> %r" % (want, out)
    finally: shutil.rmtree(T)
    rb = read("rebake.sh")
    assert re.search(r"-run=Cook.*?-filemapcachesize=0", rb, re.S) and 'cook_missing.py" "$W/${MAP}_cook_$PLAT.log"' in rb, "rebake.sh cooks with the path cache off and runs cook_missing.py on the cook log"
    assert "COOK-MISSING-CHECK" in read("cook_missing.py")

def no_bsp_step_platforms():
    """FR-Platforms: a map of meshes and landscape only: 11 empty Models, no ModelComponent.  That is 'no BSP', not a broken dump."""
    t = fx("platforms_types.json")
    assert t["models"] > 0 and t["models_with_vertices"] == 0 and t["model_components"] == 0, t
    f = read("fix_out_of_world.py")
    assert "NO-BSP" in f and "not any(e.get(\"Type\") == \"Model\"" in f, "fix_out_of_world.py: no vertices is fine, no Model at all is a broken dump"
    assert "BSP-NONE" in read("rebuild_bsp_textured.py"), "rebuild_bsp_textured.py has the same rule"

def volume_properties_chocolate():
    """FR-ChocolateFactory UTPainVolume_2: 75 damage/s, entry pain, 0.25 s, drown: all four reach the rebuilt volume."""
    import volume_props as vp
    E = {e["Name"]: e for e in json.load(open(os.path.join(ROOT, "testdata", "volumes_chocolate.json")))}
    w = vp.wanted(E["UTPainVolume_2"])
    assert w["DamagePerSec"] == 75.0 and w["bEntryPain"] is True and w["PainInterval"] == 0.25
    assert vp.verdict(1, 1, 4, 4, 4, [], ["V.DamagePerSec"]).startswith("VOLUME-PROPS-CHECK FAIL")

def install_hook_present():
    s = read("tools/batch59/install_legs.sh")
    assert "REGRESS_OVERRIDE" in s and "run_regress.py" in s, "install_legs.sh refuses a commit whose level A did not pass"

def level_b_never_writes_live():
    """level_b.sh works on a scratch copy only: guards present, and no path of a live level, pak, record, claim or hand-off is written."""
    b = read("tools/batch59/regress/level_b.sh")
    assert "_Regress" in b and "REFUSED: package not under _Regress" in b and "REFUSED: destination not a scratch copy" in b
    code = "\n".join(l for l in b.splitlines() if not l.lstrip().startswith("#"))
    assert code.count('mv "$f.lbtmp" "$f"') == 1, "the restore of the live files (live_back) is gone"
    code = code.replace('mv "$f.lbtmp" "$f"', "")
    for bad in ("/ready/", "claims/", "paks/", "handoff", "ready_record", "> \"$SRC\"", "mv ", "rm -rf \"$W"):
        assert bad not in code, "level_b.sh must not touch %r" % bad
    assert code.count('cp "$SRC" "$DEST"') == 1 and "rm -f \"$DEST\"" in code, "the only copy is live -> scratch, the only removal is the scratch copy"

def level_b_restores_live_lighting():
    """an editor that re-saves the live <Map>_BuiltData (and level) while saving the scratch copy: level_b.sh puts both back (FR-Ruination-Beta002, 2026-12-25)."""
    import tempfile, subprocess
    with tempfile.TemporaryDirectory() as t:
        w, c = os.path.join(t, "w"), os.path.join(t, "c"); rm = os.path.join(c, "RecoveredMaps"); os.makedirs(w); os.makedirs(rm)
        def put(f, x):
            with open(f, "w") as h: h.write(x)
        put(os.path.join(w, "mapport_env.sh"), 'MAPPORT_CONTENT="%s"\n' % c); put(os.path.join(w, "FR-T-actors.json"), "[]")
        live = os.path.join(rm, "FR-T_BuiltData.uasset"); lvl = os.path.join(rm, "FR-T.umap"); put(live, "LIGHT"); put(lvl, "LEVEL")
        put(os.path.join(w, "run_editor.sh"), 'echo changed > "%s"; echo changed > "%s"; echo "save_map ok=True" >> "$MAPPORT_STATUS"\n' % (live, lvl))
        r = subprocess.run(["bash", os.path.join(ROOT, "tools/batch59/regress/level_b.sh"), w, "FR-T", "nosave"], capture_output=True, text=True)
        assert open(live).read() == "LIGHT" and open(lvl).read() == "LEVEL", "a live file stayed changed: " + r.stdout + r.stderr
        assert "LIVE-FILE RESTORED FR-T_BuiltData.uasset" in r.stdout, r.stdout + r.stderr

def walk_judge_cut_run():
    """a client that ended early (memory limit) gives no verdict, neither 14 deaths nor a pass (FR-DormantCoast dc-top-1, 2026-12-25)"""
    import json, subprocess, sys, tempfile
    d = tempfile.mkdtemp(); sp, dg = os.path.join(d, "s.json"), os.path.join(d, "d.txt")
    E = [{"t": "warm", "p": [0, 0, 200], "l": "a"}, {"t": "drop", "p": [0, 0, 200], "l": "a"}, {"t": "drop", "p": [900, 0, 200], "l": "b"}]
    json.dump(E, open(sp, "w"))
    def tp(f, x, z): return "== frame %d teleport BugItGo\n" % f + "".join("   f%d  pose=(%d 0 %d) health=DefaultCharacter_C_21=100 move=MOVE_Walking\n" % (f + k, x, z) for k in (4, 70, 170))
    def run(t):
        open(dg, "w").write(t)
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools/batch59/walk_judge.py"), sp, dg], capture_output=True, text=True).stdout
    assert "WALK-CHECK OK died=0 of 2" in run(tp(1800, 0, 180) + tp(2000, 0, 180) + tp(2200, 900, 180))
    assert "WALK-CHECK INCONCLUSIVE died=0 of 2 not_run=1" in run(tp(1800, 0, 180) + tp(2000, 0, 180))
    assert "WALK-CHECK FAIL died=1 of 2" in run(tp(1800, 0, 180) + tp(2000, 0, -400) + tp(2200, 900, 180))
CASES = [("walk_judge_cut_run", walk_judge_cut_run), ("level_b_restores_live_lighting", level_b_restores_live_lighting), ("lucalis_stairs", lucalis_stairs), ("killz_author_value_loh_iv", killz_author_value_loh_iv),
         ("killz_no_author_value_ashes01_middlepoint", killz_no_author_value_ashes01_middlepoint), ("aquarium_volumes", aquarium_volumes),
         ("aycombohon_blueprints", aycombohon_blueprints), ("city_landscape", city_landscape), ("heist_plus_name", heist_plus_name),
         ("coastal_no_save_without_change", coastal_no_save_without_change), ("case_differing_folders", case_differing_folders),
         ("no_bsp_step_platforms", no_bsp_step_platforms), ("volume_properties_chocolate", volume_properties_chocolate),
         ("install_hook_present", install_hook_present), ("level_b_never_writes_live", level_b_never_writes_live)]
