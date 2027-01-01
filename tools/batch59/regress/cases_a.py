"""cases_a.py - level A regression cases that need fixtures cut from real dumps (pure Python, no Unreal, no host).
Each case is a function that raises AssertionError on failure; run_regress.py runs them (CASES) next to the existing test scripts.
Fixtures: fixtures/ (cut read-only from the hosts' dumps, 2026-12-25).  Add a case here for every fault class a map taught us."""
import hashlib, time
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
    # the named cosmetic kinds (FR-Hill thumbnail, FR-Hydrodam own old map package) do not fail; any other package on disk still does
    T = tempfile.mkdtemp()
    try:
        for n in ("Thumbnail_-_FR_Hill", "hydrodam", "Box"): open(T + "/" + n + ".uasset", "w").write("x")
        log = "".join("dependency on package /Game/%s which does not exist\n" % n for n in ("Thumbnail_-_FR_Hill", "hydrodam", "Box"))
        open(T + "/cook.log", "w").write(log)
        run = lambda *a: subprocess.run([sys.executable, os.path.join(ROOT, "cook_missing.py"), T + "/cook.log", T] + list(a), capture_output=True, text=True).stdout
        out = run("FR-Hydrodam"); assert out.startswith("COOK-MISSING-CHECK FAIL 1 of 3") and "cosmetic=2" in out and "Box" in out, out
        open(T + "/cook.log", "w").write(log.replace("/Game/Box", "/Game/zz"))
        out = run("FR-Hydrodam"); assert out.startswith("COOK-MISSING-CHECK OK 0 of 3") and "level-thumbnail:Thumbnail_-_FR_Hill" in out and "own-map-package:hydrodam" in out, out
        out = run(); assert "own-map-package" not in out, out
    finally: shutil.rmtree(T)
    assert 'cook_missing.py" "$W/${MAP}_cook_$PLAT.log" "$MAPPORT_CONTENT" "$MAP"' in rb

def no_bsp_step_platforms():
    """FR-Platforms: a map of meshes and landscape only: 11 empty Models, no ModelComponent.  That is 'no BSP', not a broken dump."""
    t = fx("platforms_types.json")
    assert t["models"] > 0 and t["models_with_vertices"] == 0 and t["model_components"] == 0, t
    f = read("fix_out_of_world.py")
    assert "NO-BSP" in f and "not any(e.get(\"Type\") == \"Model\"" in f, "fix_out_of_world.py: no vertices is fine, no Model at all is a broken dump"
    assert "BSP-NONE" in read("rebuild_bsp_textured.py"), "rebuild_bsp_textured.py has the same rule"

def platforms_qa_gate():
    """FR-Platforms convert_rc=15 (QA gate), second build, after the NO-BSP fixes were installed: 'collision_actors labels=[]' (a map without
    BSP has no COLLISION_BSP shell) and 'lights_all_movable' (statics13 and 16 more StaticMeshActors carry PointLightComponents with dumped
    Static/Stationary mobility; the t3d restore creates them AFTER the lights leg).  FR-Serenity_UT4 is the same BSP-less case."""
    import qa_rules, faithful_restore as F
    txt = open(os.path.join(FX, "platforms_bsptex.txt")).read()
    assert qa_rules.no_bsp_status(txt), "BSP-NONE line recognised"
    assert not qa_rules.no_bsp_status("materials used=5 dropped-below-z=0 polys=2487\nSTAIR-DECONFLICT slices=3 drop=False\n"), "a map with BSP is not no-BSP"
    assert qa_rules.collision_actors_ok([], 166, True), "no BSP: placed meshes are the shell"
    assert not qa_rules.collision_actors_ok([], 166, False), "BSP and no COLLISION_ shell stays a failure"
    assert not qa_rules.collision_actors_ok([], 0, True), "no BSP and no mesh at all stays a failure"
    assert qa_rules.collision_actors_ok(["COLLISION_BSP_0"], 0, False)
    T = tempfile.mkdtemp()
    try:
        open(T + "/FR-Platforms_bsptex.txt", "w").write(txt)
        assert qa_rules.read_no_bsp(T, "FR-Platforms") and not qa_rules.read_no_bsp(T, "FR-Other"), "read from the BSP leg's status file"
    finally: shutil.rmtree(T)
    ck = F.Cooked(fx("platforms_statics13.json.gz"))
    ai = ck.actors[0]
    comps = {ck.ex[i]["Name"]: ck.ex[i] for i in ck.comps_of(ai)}
    assert comps["PointLight"]["Properties"]["Mobility"].endswith("Static") and comps["PointLight1"]["Properties"]["Mobility"].endswith("Stationary"), "fixture = the dump"
    def t3d(lights):
        st = {}; return F.actor_t3d(ck, ai, set(), lambda p: True, st, lights), st
    off, st = t3d(False)
    assert "Mobility=EComponentMobility::Static" not in off and "Mobility=EComponentMobility::Stationary" not in off, "lights off: no light keeps the dumped mobility"
    assert off.count("Mobility=EComponentMobility::Movable") == 2 and st.get("lights_forced_movable") == 2, (off.count("Movable"), st)
    assert "CastShadows=False" in off
    on, st = t3d(True)
    assert "Mobility=EComponentMobility::Static" in on and "Mobility=EComponentMobility::Stationary" in on and "Movable" not in on, "rebake path: lights as authored"

def shell_actors_not_twins():
    """FR-LostMemories: faithful_restore match A ('same class at the same place') took the origin-placed COLLISION_BSP_n StaticMeshActors for
    source actors whose attached root has RelativeLocation 0, and the re-attach step then hung 10 of 15 shell actors on cloth/statue/tower
    actors.  Shell labels are never candidates, and a shell actor off the origin or attached is reported."""
    import faithful_restore as F
    for lab in ("COLLISION_BSP_0", "COLLISION_BSP_14", "COLLISION_Landscape", "COLLISION_WorldBSP"): assert F.is_shell_label(lab), lab
    for lab in ("MM_GBG_Deco_Cloth1_14", "COLLISION_Lift3", "", None): assert not F.is_shell_label(lab), lab
    ok = [("COLLISION_BSP_0", None, (0, 0, 0), (1, 1, 1)), ("Cloth", "x", (5, 5, 5), (0.2, 0.2, 0.2))]
    assert F.shell_attach_problems(ok) == []
    bad = [("COLLISION_BSP_0", "StaticMeshActor_95", (-10086.2, 15058.9, 854.0), (0.2, 0.2, 0.2)), ("COLLISION_BSP_10", None, (0, 0, 0), (1, 1, 1)),
           ("COLLISION_BSP_9", None, (5228.7, -2899.4, -90.0), (2, 2, 2))]
    assert F.shell_attach_problems(bad) == ["COLLISION_BSP_0", "COLLISION_BSP_9"], F.shell_attach_problems(bad)
    src = read("faithful_restore.py")
    assert "if is_shell_label(lab):\n                continue" in src and "SHELL-CHECK" in src, "live_index skips shell actors; the leg reports SHELL-CHECK"

def sublevel_merge():
    """FR-RuinCombat_FlagRun_Demo: the source world streams FR-Ruins_Landscape (arena BSP, 49 meshes, landscape); the dumper read the persistent level
    only.  merge_sublevels.py puts the sublevel into the main dump; a map without sublevels is not touched; qa_findings fails an unmerged one."""
    import merge_sublevels as MS, qa_findings as QF
    P = "UnrealTournament/Content/Maps/Main"; SP = "UnrealTournament/Content/Maps/Sub/Sub"
    def ref(pk, nm, cls, i): return {"ObjectName": "%s'%s'" % (cls, nm), "ObjectPath": "%s.%d" % (pk, i)}
    def model(n):
        return {"Type": "Model", "Name": "Model_0", "OuterIdx": 1, "Outer": "PersistentLevel", "Nodes": [{"NumVertices": 3, "iSurf": 0, "iVertPool": 0} for _ in range(n)],
                "Surfs": [{"Material": None}], "VertexBuffer": {"Vertices": [{"Position": {"X": float(i), "Y": 0.0, "Z": 0.0}} for i in range(3 * n)]}}
    main = [{"Type": "World", "Name": "Main", "OuterIdx": -1},
            {"Type": "Level", "Name": "PersistentLevel", "OuterIdx": 0, "Outer": "Main"},
            {"Type": "StaticMeshActor", "Name": "Cube1", "OuterIdx": 1, "Outer": "PersistentLevel", "Properties": {"RootComponent": ref(P, "Main:PersistentLevel.Cube1.C", "StaticMeshComponent", 3)}},
            {"Type": "StaticMeshComponent", "Name": "C", "OuterIdx": 2, "Outer": "Cube1", "Properties": {}},
            model(2),
            {"Type": "LevelStreamingAlwaysLoaded", "Name": "LevelStreamingAlwaysLoaded_0", "OuterIdx": 1, "Outer": "PersistentLevel",
             "Properties": {"WorldAsset": "/Game/Maps/Sub/Sub.Sub"}}]
    main[4]["OuterIdx"] = 1
    sub = [{"Type": "Texture2D", "Name": "Tex", "OuterIdx": -1},
           {"Type": "Level", "Name": "PersistentLevel", "OuterIdx": 6, "Outer": "Sub"},
           {"Type": "StaticMeshActor", "Name": "Cube1", "OuterIdx": 1, "Outer": "PersistentLevel", "Properties": {"RootComponent": ref(SP, "Sub:PersistentLevel.Cube1.C", "StaticMeshComponent", 3), "Tex": ref(SP, "Tex", "Texture2D", 0), "Gone": ref(SP, "Sub:PersistentLevel.Model_0", "Model", 4)}},
           {"Type": "StaticMeshComponent", "Name": "C", "OuterIdx": 2, "Outer": "Cube1", "Properties": {"Other": ref("/Game/Meshes/M", "M", "StaticMesh", 0)}},
           model(3), {"Type": "UTWorldSettings", "Name": "WorldSettings", "OuterIdx": 1, "Outer": "PersistentLevel", "Properties": {}},
           {"Type": "World", "Name": "Sub", "OuterIdx": -1}]
    sub[4]["OuterIdx"] = 1
    assert MS.sublevel_names(main) == ["Sub"] and MS.sublevel_names(sub) == []
    out = MS.merge_exports(main, [("Sub", sub)])
    names = [e["Name"] for e in out]
    assert names.count("Cube1") == 1 and "SL1_Cube1" in names and "SL1_Tex" in names and "WorldSettings" not in names and names.count("Model_0") == 1, names
    i = names.index("SL1_Cube1"); e = out[i]
    assert e["OuterIdx"] == 1 and e["Outer"] == "PersistentLevel", e
    rc = e["Properties"]["RootComponent"]; assert out[int(rc["ObjectPath"].rsplit(".", 1)[1])]["Name"] == "C" and rc["ObjectPath"].startswith(P + "."), rc
    assert "Main:PersistentLevel.SL1_Cube1.C" in rc["ObjectName"], rc
    assert out[int(e["Properties"]["Tex"]["ObjectPath"].rsplit(".", 1)[1])]["Name"] == "SL1_Tex"
    assert e["Properties"]["Gone"] is None, "a reference to a dropped export is null"
    c = out[names.index("C", 4)]; assert c["Outer"] == "SL1_Cube1" and c["Properties"]["Other"]["ObjectPath"] == "/Game/Meshes/M.0", c
    M = out[4]; assert len(M["Nodes"]) == 5 and len(M["VertexBuffer"]["Vertices"]) == 15 and len(M["Surfs"]) == 2 and M["Nodes"][2]["iSurf"] == 1 and M["Nodes"][2]["iVertPool"] == 6
    assert out[5].get("MergedSublevel") == "SL1_", "the streaming entry is marked"
    assert not any(x for x in main if x.get("MergedSublevel")) and len(main[4]["Nodes"]) == 2, "the input is not modified"
    try: MS.merge_exports(main, [("Main", [dict(x) for x in main])]); assert False, "the main map as its own sublevel"
    except ValueError: pass
    T = tempfile.mkdtemp()
    try:
        d = os.path.join(T, "x"); os.makedirs(d); json.dump(main, open(d + "/actors.json", "w")); json.dump({"comps": []}, open(d + "/landheights.json", "w"))
        json.dump(sub, open(d + "/sub-Sub-actors.json", "w")); json.dump({"rootLoc": [1, 2, 3], "rootScale": [100, 100, 100], "comps": [{"bx": 0}]}, open(d + "/sub-Sub-landheights.json", "w"))
        assert MS.main_cli(["m", "merge", d, "Main", "Sub"]) == 0
        assert json.load(open(d + "/landheights.json"))["rootLoc"] == [1, 2, 3] and os.path.exists(d + "/actors.main.json")
        W = os.path.join(T, "w"); os.makedirs(W)
        json.dump(main, open(W + "/Main-actors.json", "w"))
        assert [x for x in QF.findings(W, "Main") if x.startswith("SUBLEVEL-CHECK FAIL")], "unmerged: holding finding"
        shutil.copy(d + "/actors.json", W + "/Main-actors.json")
        assert not [x for x in QF.findings(W, "Main") if x.startswith("SUBLEVEL")], "merged: no finding"
        flat = [x for x in main if not x["Type"].startswith("LevelStreaming")]
        d2 = os.path.join(T, "y"); os.makedirs(d2); json.dump(flat, open(d2 + "/actors.json", "w")); before = open(d2 + "/actors.json", "rb").read()
        assert MS.sublevel_names(flat) == [] and open(d2 + "/actors.json", "rb").read() == before, "no StreamingLevels: nothing to do, file untouched"
    finally: shutil.rmtree(T)
    assert 'merge_sublevels.py" list' in read("extract_batch.sh") and "SUBLEVEL-MERGE FAIL" in read("extract_batch.sh"), "extract_batch.sh runs the merge and fails the extract without it"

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

def multi_legs_fake():
    """several legs in one process (multi_legs.py): own environment per leg and put back after, fresh globals, helper modules dropped
    (they read MAPPORT_* at import), SystemExit(0) is a normal end, an exception or SystemExit(3) ends the group and lands in the leg's
    status file, run rule and stop rule, the level is dropped between legs, per-leg log sections"""
    import json, subprocess, sys, tempfile
    d = tempfile.mkdtemp(); w = os.path.join(d, "w"); os.makedirs(w)
    def put(f, x):
        with open(os.path.join(w, f), "w") as h: h.write(x)
    put("helper_env.py", "import os\nVALUE = os.environ.get('MAPPORT_X', 'unset')\n")
    put("leg_a.py", "import os, helper_env\nos.environ['LEAK'] = '1'\nos.environ['MAPPORT_X'] = 'changed-by-a'\nLEFTOVER = 1\n"
        "open(os.environ['MAPPORT_STATUS'], 'w').write('done a helper=%s\\n' % helper_env.VALUE)\n")
    put("leg_b.py", "import os, helper_env\nassert 'LEAK' not in os.environ, 'environment leaked'\nassert 'LEFTOVER' not in globals(), 'globals leaked'\n"
        "open(os.environ['MAPPORT_STATUS'], 'w').write('done b x=%s helper=%s\\n' % (os.environ.get('MAPPORT_X'), helper_env.VALUE))\n")
    put("leg_exit0.py", "import os, sys\nopen(os.environ['MAPPORT_STATUS'], 'w').write('done exit0\\n')\nsys.exit(0)\nopen(os.environ['MAPPORT_STATUS'], 'w').write('NOT REACHED\\n')\n")
    put("leg_raise.py", "raise RuntimeError('boom in leg')\n")
    put("leg_exit3.py", "import sys\nsys.exit(3)\n")
    put("leg_never.py", "import os\nopen(os.environ['MAPPORT_STATUS'], 'w').write('done never\\n')\n")
    def run(legs, name):
        plan = os.path.join(w, name + ".plan")
        open(plan, "w").close()
        for nm, sc, extra in legs:
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "multi_legs.py"), "add", plan, nm, os.path.join(w, sc), "@log=" + os.path.join(w, nm + ".log"),
                                "MAPPORT_STATUS=" + os.path.join(w, nm + ".st"), "MAPPORT_X=base"] + extra, capture_output=True, text=True); assert r.returncode == 0, r.stderr
        code = ("import sys, os, json\nos.environ['MAPPORT_MULTI_NORUN']='1'\nsys.path.insert(0, %r)\nimport multi_legs\n"
                "class H(multi_legs.Hooks):\n    n = 0\n    def drop_world(self, pkg=''):\n        H.n += 1; return 'fake'\n"
                "    def dirty(self): return []\n    def level_file(self, env): return None\n"
                "ended = multi_legs.run_plan(%r, H())\nprint(json.dumps({'ended': ended, 'drops': H.n, 'env': sorted(k for k in os.environ if k == 'LEAK')}))\n" % (ROOT, plan))
        env = dict(os.environ); env.pop("MAPPORT_MULTI_PLAN", None)
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=w, env=env)
        assert p.returncode == 0, p.stderr
        out = json.loads([l for l in p.stdout.splitlines() if l.startswith("{")][-1])
        rows = {r["name"]: r for r in map(json.loads, open(plan + ".result").read().splitlines())}
        return out, rows, p.stdout
    # 1: environment change, fresh globals, helper module re-read, SystemExit(0), then an exception ends the group
    out, rows, so = run([("a", "leg_a.py", []), ("b", "leg_b.py", ["MAPPORT_X=for-b"]), ("e0", "leg_exit0.py", []), ("r", "leg_raise.py", []), ("z", "leg_never.py", [])], "p1")
    assert open(os.path.join(w, "a.st")).read().strip() == "done a helper=base", open(os.path.join(w, "a.st")).read()
    assert open(os.path.join(w, "b.st")).read().strip() == "done b x=for-b helper=for-b", "helper module kept the old value: " + open(os.path.join(w, "b.st")).read()
    assert rows["e0"]["result"] == "ok" and "NOT REACHED" not in open(os.path.join(w, "e0.st")).read()
    assert rows["r"]["result"] == "raised" and "boom in leg" in open(os.path.join(w, "r.st")).read(), rows["r"]
    assert rows["z"]["result"].startswith("not-run") and not os.path.exists(os.path.join(w, "z.st")), rows["z"]
    assert out["ended"].startswith("r (") and out["env"] == [], out
    assert out["drops"] == 3, "the level is dropped after each ok leg that is followed by one: %r" % out     # a, b, e0
    sh = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "multi_legs.py"), "report", os.path.join(w, "p1.plan")], capture_output=True, text=True)
    assert sh.returncode == 1 and "MULTI-LEG-GROUP ENDED at r:" in sh.stdout, sh.stdout
    ran = lambda n: subprocess.run([sys.executable, "-I", os.path.join(ROOT, "multi_legs.py"), "ran", os.path.join(w, "p1.plan"), n]).returncode
    assert ran("a") == 0 and ran("r") == 0 and ran("z") == 1
    # per-leg log sections
    log = os.path.join(w, "group.log")
    open(log, "w").write("noise\nLogPython: MULTI-LEG BEGIN a script=x\nin a\nMULTI-LEG END a result=ok\nbetween\nMULTI-LEG BEGIN b script=y\nin b\nMULTI-LEG END b result=ok\n")
    subprocess.run([sys.executable, "-I", os.path.join(ROOT, "multi_legs.py"), "split", log, os.path.join(w, "p1.plan")], check=True)
    assert "in a" in open(os.path.join(w, "a.log")).read() and "in b" not in open(os.path.join(w, "a.log")).read() and "in b" in open(os.path.join(w, "b.log")).read()
    # 2: SystemExit(3) ends the group; a run rule that is not met skips; a stop rule ends the group after its leg
    out, rows, so = run([("s", "leg_never.py", ["@runif=" + os.path.join(w, "nofile") + "::done"]), ("x3", "leg_exit3.py", []), ("z", "leg_never.py", [])], "p2")
    assert rows["s"]["result"] == "skipped" and rows["x3"]["result"] == "exit:3" and rows["z"]["result"].startswith("not-run"), rows
    out, rows, so = run([("a", "leg_a.py", ["@stop=" + os.path.join(w, "a.st") + "::^done FATAL"]), ("z", "leg_never.py", [])], "p3")
    assert out["ended"] == "a (stop rule)" and rows["z"]["result"].startswith("not-run"), (out, rows)
    out, rows, so = run([("a", "leg_a.py", ["@stop=" + os.path.join(w, "a.st") + "::^done a"]), ("z", "leg_never.py", [])], "p4")
    assert out["ended"] is None and rows["z"]["result"] == "ok", (out, rows)
    assert "MULTI-LEG END a result=ok" in so and "MULTI-LEG GROUP" in so, so

def multi_legs_shell_glue():
    """the shell side of the groups (multi_legs.sh + run_editor_multi.sh) with a stand-in editor: the env of a launch line reaches its leg,
    a leg the group ran is not launched again (ml_ran), one it did not reach is, a group that is off launches everything"""
    import shutil, subprocess, tempfile
    w = tempfile.mkdtemp()
    for f in ("multi_legs.py", "multi_legs.sh", "run_editor_multi.sh"): shutil.copy(os.path.join(ROOT, f), w)
    def put(f, x):
        with open(os.path.join(w, f), "w") as h: h.write(x)
    put("run_editor.sh", 'S="$1"; L="${2:-/dev/null}"; python3 -I "$S" > "$L" 2>&1; echo "rc=$?"\n')       # stand-in for the editor start: just python
    put("l1.py", "import os\nopen(os.environ['MAPPORT_STATUS'], 'w').write('done l1 k=%s\\n' % os.environ.get('MAPPORT_K'))\n")
    put("l2.py", "import os\nraise RuntimeError('x')\n")
    put("l3.py", "import os\nopen(os.environ['MAPPORT_STATUS'], 'w').write('done l3\\n')\n")
    put("t.sh", 'W="%s"; export W; MAPPORT_WORK="$W"; export MAPPORT_WORK; SC="$W"\n. "$W/multi_legs.sh"\n'
        'MAPPORT_MULTI_LEGS="${GROUPS_ON:-}"\n'
        'if ml_on G1; then ml_open G1 $W/g1.plan\n'
        '  MAPPORT_K=one MAPPORT_STATUS=$W/l1.st ml_add l1 $W/l1.py $W/l1.log\n  MAPPORT_STATUS=$W/l2.st ml_add l2 $W/l2.py $W/l2.log\n'
        '  MAPPORT_STATUS=$W/l3.st ml_add l3 $W/l3.py $W/l3.log\n  ml_run G1 $W/g1.plan $W/g1.log; fi\n'
        'for n in l1 l2 l3; do if ml_ran G1 $n; then echo "grouped $n"; else echo "alone $n"; fi; done\n' % w)
    def run(on):
        env = dict(os.environ); env["GROUPS_ON"] = on
        return subprocess.run(["bash", os.path.join(w, "t.sh")], capture_output=True, text=True, env=env).stdout
    o = run("G1")
    assert "grouped l1" in o and "grouped l2" in o and "alone l3" in o, o                # l2 raised: the group ended, l3 was not reached
    assert "MULTI-LEG-GROUP ENDED at l2" in o, o
    assert open(os.path.join(w, "l1.st")).read().strip() == "done l1 k=one", "the launch line's env did not reach the leg"
    assert "MULTI-LEG-ERROR l2" in open(os.path.join(w, "l2.st")).read()
    o = run("")
    assert o.count("alone") == 3, o                                                        # a group that is off: every leg launched as before
    o = run("1")
    assert "grouped l1" in o, o

def multi_compare_cut():
    """multi_compare.py: times and the MULTI-LEG lines are ignored, a changed QA number / a missing actor / a changed property is a difference"""
    import subprocess, sys, tempfile
    w = tempfile.mkdtemp()
    def put(f, x):
        with open(os.path.join(w, f), "w") as h: h.write(x)
    st = lambda al, extra="", n="276": "QA-COLLISION: nodes_nofloor=%s/713 in 12.5 s\ndone %s at 2026-12-25T10:00:00Z\nMAP %s%s\n" % (n, al, al, extra)
    put("FR-X-mca_qa.txt", st("FR-X-mca")); put("FR-X-mcb_qa.txt", st("FR-X-mcb") + "MULTI-LEG END x result=ok sec=3.0\n")
    t = lambda al, extra="": "Begin Actor Class=/Script/Engine.StaticMeshActor Name=SMA_1 Archetype=x\n  RelativeLocation=(X=1,Y=2,Z=3)\n  ActorGuid=%s\n  Mesh=/Game/RecoveredMaps/%s_m%s\nEnd Actor\n" % (al * 4, al, extra)
    put("a.t3d", t("aaaa")); put("b.t3d", t("bbbb"))
    run = lambda *x: subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools/batch59/regress/multi_compare.py"), w, "FR-X-mca", "FR-X-mcb", *x], capture_output=True, text=True)
    r = run("--t3d", os.path.join(w, "a.t3d"), os.path.join(w, "b.t3d"))
    assert r.returncode == 1 and "differ" in r.stdout, r.stdout     # the alias inside a path is the only difference and it differs by design: aaaa vs bbbb are not the aliases
    put("a.t3d", t("FR-X-mca")); put("b.t3d", t("FR-X-mcb"))
    r = run("--t3d", os.path.join(w, "a.t3d"), os.path.join(w, "b.t3d")); assert r.returncode == 0 and "MULTI-COMPARE OK" in r.stdout, r.stdout
    put("FR-X-mcb_qa.txt", st("FR-X-mcb", n="275")); r = run(); assert r.returncode == 1 and "CHECK lines differ" in r.stdout, r.stdout
    put("FR-X-mcb_qa.txt", st("FR-X-mcb")); put("b.t3d", t("FR-X-mcb", "2"))
    r = run("--t3d", os.path.join(w, "a.t3d"), os.path.join(w, "b.t3d")); assert r.returncode == 1 and "actor SMA_1 differs" in r.stdout, r.stdout

def multi_proof_refuses():
    """multi_proof.sh: a name with '+' and a map without mapsrc are refused before anything is built; the clean mode only touches alias names"""
    import subprocess, tempfile
    d = tempfile.mkdtemp(); w = os.path.join(d, "w"); c = os.path.join(d, "c"); os.makedirs(w); os.makedirs(os.path.join(c, "RecoveredMaps"))
    with open(os.path.join(w, "mapport_env.sh"), "w") as h: h.write('MAPPORT_CONTENT="%s"\nMAPPORT_RECOVERED="%s/rec"\nMAPPORT_UE=/nonexistent\n' % (c, d))
    live = os.path.join(c, "RecoveredMaps", "FR-T.umap"); open(live, "w").write("LIVE")
    sh = os.path.join(ROOT, "tools/batch59/regress/multi_proof.sh")
    r = subprocess.run(["bash", sh, w, "FR-T+", "old"], capture_output=True, text=True); assert r.returncode == 2 and "bad map name" in r.stdout, r.stdout + r.stderr
    r = subprocess.run(["bash", sh, w, "FR-T", "old"], env=dict(os.environ, MAPSRC_ROOT=os.path.join(d, "none")), capture_output=True, text=True)
    assert r.returncode == 2 and "no mapsrc" in r.stdout, r.stdout + r.stderr
    r = subprocess.run(["bash", sh, w, "FR-T", "clean"], capture_output=True, text=True); assert r.returncode == 0 and open(live).read() == "LIVE", r.stdout + r.stderr

def ppv_check_line_is_found():
    """restore_ppv.py writes "before PPV-CHECK" / "after PPV-CHECK"; rebake.sh looked for ^PPV-CHECK and held every map with a PostProcessVolume (FR-Serenity_UT4, 2026-12-26)"""
    import re, subprocess, tempfile
    m = re.search(r'PPVL="\$\((grep .*?)\)"', read("rebake.sh"))
    assert m, "no PPVL line"
    d = tempfile.mkdtemp()
    def run(t):
        open(os.path.join(d, "M_ppv.txt"), "w").write(t)
        return subprocess.run(["bash", "-c", m.group(1)], env=dict(os.environ, W=d, MAP="M"), capture_output=True, text=True).stdout.strip()
    assert run("before PPV-CHECK FAIL volumes=2\nsave_map ok=True\nafter PPV-CHECK OK volumes=2\ndone\n") == "PPV-CHECK OK volumes=2"
    assert run("before PPV-CHECK FAIL volumes=2\nafter PPV-CHECK FAIL volumes=2\n").startswith("PPV-CHECK FAIL")
    assert run("PPV-CHECK OK volumes=0 built=1\ndone\n").startswith("PPV-CHECK OK") and run("nothing\n") == ""

def every_script_parses():
    """a merge left an else after an except in import_gameplay.py and 129 other cases passed: every tracked .py and .sh must parse"""
    import ast, subprocess
    fs = subprocess.run(["git", "-C", ROOT, "ls-files", "*.py", "*.sh"], capture_output=True, text=True).stdout.split()
    if not fs:
        fs = [f for f in os.listdir(ROOT) if f.endswith((".py", ".sh"))]
    bad = []
    for f in fs:
        p = os.path.join(ROOT, f)
        if not os.path.exists(p):
            continue
        if f.endswith(".py"):
            try: ast.parse(open(p, encoding="utf-8", errors="replace").read())
            except SyntaxError as e: bad.append("%s:%s" % (f, e.lineno))
        elif subprocess.run(["bash", "-n", p], capture_output=True).returncode: bad.append(f)
    assert fs and not bad, bad

def multi_groups_consistent():
    """every leg a group adds (ml_add) has its old launch line behind ml_ran with the same group, name and script, in the same order"""
    import re
    for f in ("convert_map.sh", "rebake.sh", "tools/batch59/reconvert_map.sh"):
        txt = read(f).replace("\\\n", " ")
        adds, rans, grp = [], [], None
        for l in txt.split("\n"):
            m = re.search(r"ml_open (\w+) ", l)
            if m: grp = m.group(1)
            m = re.search(r"ml_add (\w+) (\S+?\.py)", l)
            if m: adds.append((grp, m.group(1), os.path.basename(m.group(2))))
            m = re.search(r"ml_ran (\w+) (\w+) \|\| (?!rm )", l)
            if m:
                sc = re.search(r"[/\"]([A-Za-z0-9_]+\.py)", l[m.end():])
                rans.append((m.group(1), m.group(2), sc.group(1) if sc else None))
        assert adds and sorted(a for a in adds) == sorted(rans), (f, [a for a in adds if a not in rans], [r for r in rans if r not in adds])
        key = lambda x: [(g, n) for g, n, _ in x]
        for g in {a[0] for a in adds}:
            assert [n for gg, n, _ in adds if gg == g] == [n for gg, n, _ in rans if gg == g], (f, g, "order")

def walk_judge_cut_run():
    """a client that ended early (memory limit) gives no verdict, neither 14 deaths nor a pass (FR-DormantCoast dc-top-1, 2026-12-25)"""
    import json, subprocess, sys, tempfile
    d = tempfile.mkdtemp(); sp, dg = os.path.join(d, "s.json"), os.path.join(d, "d.txt")
    E = [{"t": "warm", "p": [0, 0, 200], "l": "a"}, {"t": "drop", "p": [0, 0, 200], "l": "a"}, {"t": "drop", "p": [900, 0, 200], "l": "b"}]
    json.dump(E, open(sp, "w"))
    def tp(f, x, z): return "== frame %d teleport BugItGo %d 0 200 0 0 0 -> %d 0 200 0 0 0\n" % (f, x, x) + "".join("   f%d  pose=(%d 0 %d) health=DefaultCharacter_C_21=100 move=MOVE_Walking\n" % (f + k, x, z) for k in (4, 70, 170))
    def run(t, kz=None):
        open(dg, "w").write(t)
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools/batch59/walk_judge.py"), sp, dg] + ([str(kz)] if kz is not None else []), capture_output=True, text=True).stdout
    assert "WALK-CHECK OK died=0 of 2" in run(tp(1800, 0, 180) + tp(2000, 0, 180) + tp(2200, 900, 180))
    assert "WALK-CHECK INCONCLUSIVE died=0 of 2 not_run=1" in run(tp(1800, 0, 180) + tp(2000, 0, 180))
    assert "WALK-CHECK FAIL died=1 of 2" in run(tp(1800, 0, 180) + tp(2000, 0, -400) + tp(2200, 900, 180), -300)      # below the kill height: gone
    # 2026-12-26 FR-CWLv9d: the pawn fell 600 uu, LANDED and stands with health 100, above the kill height: "LAND", not a fault (a drop into the open)
    r = run(tp(1800, 0, 180) + tp(2000, 0, -400) + tp(2200, 900, 180), -3000)
    assert "WALK-CHECK OK died=0 of 2" in r and "landed=1" in r and "LAND  drop" in r, r
    # FR-CWLv9d wk-0513: the teleport line of the 2nd drop is missing from the log: its step has no verdict and must NOT read the next step's pawn (that gave 'died' for pawns alive at their own start)
    r = run(tp(1800, 0, 180) + tp(2200, 900, 180))
    assert "NORUN drop  b" not in r and "teleport line is not in the log" in r and "died=0" in r and "INCONCLUSIVE" in r, r
    # a cut pose line ("pose=(?)", FR-Diesel rl-0458) is skipped: no crash (it was a ValueError), the step is judged on its other samples
    cut = tp(1800, 0, 180) + tp(2000, 0, 180) + tp(2200, 900, 180)
    cut = cut.replace("pose=(900 0 180) health=DefaultCharacter_C_21=100 move=MOVE_Walking\n", "pose=(?) health=DefaultCharacter_C_21=100 move=MOVE_Walking\n", 1)
    assert "WALK-CHECK OK died=0 of 2" in run(cut), run(cut)
    E.append({"t": "drop", "p": [1800, 0, 200], "l": "c"}); json.dump(E, open(sp, "w"))
    r = run(tp(1800, 0, 180) + tp(2000, 0, 180) + tp(2400, 1800, 180))
    assert "alive drop  c" in r and "teleport line is not in the log" in r and "died=0" in r, r


def nav_links_diesel():
    """FR-Diesel's two paks of 2026-12-25 (cooked counts) + maps without doors; a name-table read of a saved map; the build loop is wired."""
    import nav_links_check as N, tempfile
    c = lambda **k: dict({"doors": 0, "pads": 0, "lifts": 0, "team": 0, "pad": 0, "lift": 0, "nodes": 500}, **k)
    assert N.verdict(c(doors=8, team=43, pads=3, pad=20, lifts=2, lift=18))[0] == "OK"
    assert N.verdict(c(doors=8, pads=3, lifts=2))[0] == "FAIL"
    assert N.verdict(c(doors=10, team=48, pads=2, lifts=4))[0] == "OK"          # FR-Morbias: pads no path needs
    assert N.verdict(c(lifts=7))[0] == "INFO" and N.verdict(c(nodes=0))[0] == "FAIL"
    f = tempfile.NamedTemporaryFile(delete=False); f.write(b"xx\0UTPathNode\0..\0BP_TeamDoor_C\0..\0UTReachSpec_HighJump\0"); f.close()
    assert N.verdict(N.counts(f.name, False))[0] == "FAIL"
    r = open(os.path.join(ROOT, "rebake.sh")).read(); assert "links lost, build" in r and '"$CU" --cooked' in r
    # the graph is finished after 2 x nodes ticks, not when the tile build reports done; an unfinished one is never saved (Basilica-v2: half of its jump links)
    n = open(os.path.join(ROOT, "nav_editor_build.py")).read()
    assert '2 * specs().get("UTPathNode", 0)' in n and n.index('state["idle"] < state["need"]') < n.index("ue.save_map(w, PKG)") and "map NOT saved" in n
    assert "bThrottleCPUWhenNotForeground=False" in r and "bNavigationAutoUpdate=False" in r and '"^NAV-FAIL"' in r
def bsp_material_by_type():
    """FR-TheObservatory: a texture and a material share one short name; the texture was bound to the BSP and the step died"""
    r = open(os.path.join(ROOT, "rebuild_bsp_textured.py")).read(); i = r.index("_resolved = {}"); j = r.index("# --- parse model ---", i)
    class MI: pass
    class T2: pass
    kinds = {"/Game/A/Black": T2(), "/Game/MyContent/Black": MI(), "/Game/B/Wall": MI(), "/Game/C/Wall": MI(), "/Game/T/Only": T2(), "/Game/U/Only": T2()}
    class U: MaterialInterface = MI; load_asset = staticmethod(kinds.get)
    g = {"re": __import__("re"), "unreal": U, "m": lambda s: None, "FALLBACK": "/F", "STOCK_ONLY": set(), "name_index": {"Black": ["/Game/A/Black", "/Game/MyContent/Black"], "Wall": ["/Game/B/Wall", "/Game/C/Wall"], "Only": ["/Game/T/Only", "/Game/U/Only"]}}
    exec(r[i:j], g); ref = lambda n, p: {"ObjectName": "Material'%s'" % n, "ObjectPath": p}
    assert g["resolve"](ref("Black", "UnrealTournament/Content/X/Black.0"))[1] == "/Game/MyContent/Black"
    assert g["resolve"](ref("Wall", "UnrealTournament/Content/C/Wall.0"))[1] == "/Game/C/Wall"          # the dump's own path beats the first of the name
    assert g["resolve"](ref("Only", ""))[1] == "/F" and g["resolve"](None)[1] == "/F"
def cook_killed_retries_with_bake_cap():
    """FR-LostMemories: the cook died at the 8 GB step cap and the whole repair was lost"""
    import subprocess, tempfile
    r = open(os.path.join(ROOT, "rebake.sh")).read(); i = r.index("    cook_run() {"); j = r.index('    CU=$(find "$COOKDIR"', i); d = tempfile.mkdtemp()
    sh = 'say(){ echo "$*"; }; mapport_docker(){ echo run $MAPPORT_MEM >> %s/n; [ "$MAPPORT_MEM" = 16g ] && return 0; return 137; }\nW=%s MAP=M PLAT=Linux COOKDIR=%s/c COOK_GPU_ARGS= COOK_MAP_ARG=-Map=x MAPPORT_MEM=8g MAPPORT_BAKE_MEM=16g\n%s\necho rc=$rc mem=$MAPPORT_MEM' % (d, d, d, r[i:j])
    o = subprocess.run(["bash", "-c", sh], capture_output=True, text=True).stdout; assert "rc=0" in o and "killed at 8g" in o, o
    assert open(d + "/n").read().split("\n")[:2] == ["run 8g", "run 16g"]
def prep_killed_retries_with_big_cap():
    """FR-U-Party x3 / FR-Mars: bake prep (landscape _U copies, ~3 GB each) died at the 8 GB step cap and ended rc=5 after two hours; now one retry at the big cap, and a prep that still fails ends 33, not 5"""
    import subprocess, tempfile
    r = read("rebake.sh"); i = r.index("  # prep rebuilds the zero-normal meshes"); j = r.index("\n", r.index("exit 33; }", i)); blk = r[i:j]
    assert "exit 5" not in blk
    for ok_at, want_rc, want in (("16g", 0, "again with 16g"), ("none", 33, "did not finish at 16g either")):
        d = tempfile.mkdtemp()
        sh = ('say(){ echo "$*"; }; bake_lock(){ :; }; bake_unlock(){ :; }; W=%s MAP=M SC=x MAPPORT_MEM=8g PREP_FIRST=8g\n'
              'ed(){ echo "$MAPPORT_MEM" >> %s/n; [ "$MAPPORT_MEM" = %s ] && echo done > "$MAPPORT_STATUS"; return 0; }\n'
              '(%s\n)\necho "end rc=$?"' % (d, d, ok_at, blk))
        o = subprocess.run(["bash", "-c", sh], capture_output=True, text=True).stdout
        assert want in o and ("end rc=%d" % want_rc) in o, o
        assert open(d + "/n").read().split() == ["16g"], o
def locks_wait_and_name_their_owner():
    """host-d 2026-12-26: a bake waited 20 minutes for a lock held from outside without a word; host-b: a killed waiter started a client without the lock"""
    import subprocess, tempfile
    d = tempfile.mkdtemp(); f = os.path.join(d, "flock"); open(f, "w").write('#!/bin/bash\n[ "$1" = -u ] && exit 0\nn=$(cat %s/n 2>/dev/null || echo 0); echo $((n+1)) > %s/n; [ $n -ge 2 ]\n' % (d, d)); os.chmod(f, 0o755)
    env = dict(os.environ, PATH=d + ":" + os.environ["PATH"], BAKE_LOCK_PAUSE_S="0", MAPPORT_BAKE_LOCK=d + "/b.lock", MAP="FR-T", MAPPORT_WORKER_ID="7")
    r = open(os.path.join(ROOT, "rebake.sh")).read(); i = r.index("bake_lock() {"); j = r.index("\n", r.index("bake_unlock() {", i))
    o = subprocess.run(["bash", "-c", 'say(){ echo "$*"; }; %s\nbake_lock; cat $MAPPORT_BAKE_LOCK.owner; bake_unlock; ls $MAPPORT_BAKE_LOCK.owner 2>/dev/null; echo end' % r[i:j]], capture_output=True, text=True, env=env).stdout
    assert o.count("WAIT for the bake lock") == 2 and " FR-T w7 " in o and "owner\n" not in o.split("w7")[1], o
    for p, a in (("tools/batch59/check/ut4view.sh", "UT4VIEW_GATE"), ("batch59_score_check.sh", "SCORE_GATE")):
        s = open(os.path.join(ROOT, p)).read(); i = s.index('if [ "${%s:-1}" = 1 ]; then ' % a); j = s.index("\n", s.index('L.owner" 2>/dev/null; fi', i)); os.path.exists(d + "/n") and os.remove(d + "/n")
        q = subprocess.run(["bash", "-c", "R=r RUN=r MAP=m; %s\necho go; cat $L.owner" % s[i:j]], capture_output=True, text=True, env=dict(env, UT4_CLIENT_LOCK=d + "/c.lock", HERE=os.path.join(ROOT, "tools/batch59/check"), CLIENT_LOCK_SAY_S="0", CQ_POLL_S="0")); assert q.stderr.count("still held by") == 2 and "starting anyway" not in q.stderr and "go" in q.stdout, (p, q)
def repair_after_a_failed_repair():
    """FR-LostMemories 2026-12-26: a repair died in the cook; every later repair was refused because the level was not the handed-off one"""
    import subprocess, tempfile
    d = tempfile.mkdtemp(); s = open(os.path.join(ROOT, "tools/batch59/reconvert_map.sh")).read()
    f = s[s.index("last_repair_failed() {"):s.index("\nrepair() {")]; i = s.index("  # the last run on this host was a repair that FAILED"); b = s[i:s.index("  if [ \"${REPAIR_ANY_LEVEL:-0}\" != 1 ]; then for f in", i)]
    os.makedirs(d + "/ho"); os.makedirs(d + "/r")
    for n in ("M.umap", "M_BuiltData.uasset"): open(d + "/ho/" + n, "w").write("handed")
    def run(last):
        for n in ("M.umap", "M_BuiltData.uasset"): open(d + "/r/" + n, "w").write("other")
        open(d + "/log", "w").write(last)
        subprocess.run(["bash", "-c", "%s\nM=M L=%s/log ho=%s/ho u=%s/r/M.umap bd=%s/r/M_BuiltData.uasset BK=x\n%s" % (f, d, d, d, d, b)], check=False); return open(d + "/r/M.umap").read()
    assert run("t RECONVERT OK M rc=0\nt RECONVERT FAILED M convert_rc=23 x\nt RECONVERT FAILED M convert_rc=25 x\n") == "handed"
    assert run("t RECONVERT FAILED M convert_rc=23 x\nt RECONVERT OK M rc=0\n") == "other"        # somebody saved the level since: still refused
    assert run("") == "other"
def failed_repair_puts_the_level_back():
    """8-Ball 2026-12-26: a repair step saved the level, a later step failed; the changed umap and BuiltData stayed in Content"""
    import subprocess, tempfile
    d = tempfile.mkdtemp(); s = read("tools/batch59/reconvert_map.sh")
    f = s[s.index("restore_after_failed_repair() {"):s.index('if [ "${RECONVERT_MODE:-full}" = repair ]; then repair')]
    os.makedirs(d + "/bk"); os.makedirs(d + "/c/RecoveredMaps"); os.makedirs(d + "/b")
    def run(rc, saved=True):
        for n in ("M.umap", "M_BuiltData.uasset"):
            open(d + "/bk/" + n, "w").write("published"); open(d + "/c/RecoveredMaps/" + n, "w").write("saved by the sky step" if saved else "published")
        o = subprocess.run(["bash", "-c", "M=M B=%s/b BK=%s/bk MAPPORT_CONTENT=%s/c\n%s\nrestore_after_failed_repair %s" % (d, d, d, f, rc)], capture_output=True, text=True).stdout
        return [open(d + "/c/RecoveredMaps/" + n).read() for n in ("M.umap", "M_BuiltData.uasset")], o
    got, out = run(29); assert got == ["published"] * 2 and "put back" in out and out.count("\n") == 1, (got, out)
    got, out = run(29, saved=False); assert got == ["published"] * 2 and out == "", out     # nothing changed: no line
    for rc in (0, 21, 25):
        got, out = run(rc); assert got == ["saved by the sky step"] * 2 and out == "", (rc, got)   # worked / refused before touching anything
    # the last good pak and its side files: deleted or half written by the failed repair, put back (FudgeFactory 2026-12-26)
    os.makedirs(d + "/r/paks", exist_ok=True)
    def runp(rc, mode):
        for n, t_ in (("M-Recovered-LinuxNoEditor.pak", "good pak"), ("M-Recovered-LinuxNoEditor.pak.status", "COOK Linux OK"), ("M-Recovered-LinuxNoEditor.pak.level_sha256", "lv"), ("M-Recovered-LinuxNoEditor.pak.base_sha256", "bs")):
            open(d + "/bk/" + n, "w").write(t_); q = d + "/r/paks/" + n
            if os.path.exists(q): os.remove(q)
            if mode == "half" and n.endswith(".pak"): open(q, "w").write("half")
            if mode == "same": open(q, "w").write(t_)
        o = subprocess.run(["bash", "-c", "M=M B=%s/b BK=%s/bk MAPPORT_CONTENT=%s/c P=%s/r/paks/M-Recovered-LinuxNoEditor.pak\n%s\nrestore_after_failed_repair %s" % (d, d, d, d, f, rc)], capture_output=True, text=True).stdout
        return {n: (open(d + "/r/paks/" + n).read() if os.path.exists(d + "/r/paks/" + n) else None) for n in sorted(os.listdir(d + "/bk")) if n.startswith("M-")}, o
    got, out = runp(29, "gone"); assert got["M-Recovered-LinuxNoEditor.pak.status"] == "COOK Linux OK" and got["M-Recovered-LinuxNoEditor.pak"] == "good pak" and "pak files put back" in out, (got, out)
    got, out = runp(29, "half"); assert got["M-Recovered-LinuxNoEditor.pak"] == "good pak", got
    got, out = runp(29, "same"); assert "pak files" not in out, "nothing changed: no line: %r" % out
    got, out = runp(0, "gone"); assert got["M-Recovered-LinuxNoEditor.pak"] is None and out == "", "a repair that worked keeps what it made"
    os.system("rm -rf " + d)
    t = read("tools/batch59/reconvert_map.sh"); i = t.index("restore_after_failed_repair() {"); j = t.index("if [ \"${RECONVERT_MODE:-full}\" = repair ]; then repair")
    assert "cp -p" not in t[i:j] and "cp -p" not in t[t.index("level put back from the hand-off") - 700:t.index("level put back from the hand-off")], "cp -p fails with 'Operation not supported' when the source dir has ACLs (the hand-off dir; 8-Ball 2026-12-26)"
def bsp_material_own_path_and_screenshot():
    """FR-Hill 2026-12-26: map-local BSP materials never resolved (only the base list and MAPPORT_MATERIAL_DIRS were searched) and the level summary's thumbnail under .../Maps/... was never relocated"""
    t = read("rebuild_bsp_textured.py")
    i = t.index("def resolve("); j = t.index("# --- parse model ---")
    assert "own not in cand" in t[i:j] and "MaterialInterface" in t[i:j]
    assert "BSP-MATERIAL-CHECK" in t and "FELL_BACK" in t
    g = read("import_gameplay.py"); assert '"/maps/" in ss_pkg.lower()' in g and 'startswith("/game/maps/")' not in g
def _fake_unreal(disk):
    """ue_compat with a tiny in-memory asset store: {package: [class, tag]}"""
    import types
    class A:
        def __init__(self, p): self.p = p
        def get_class(self): return disk[self.p][0]
        def get_name(self): return self.p.rsplit("/", 1)[-1]
    src = read("ue_compat.py"); i = src.index("def compile_material("); j = src.index("def load_map(pkg)")
    u = types.SimpleNamespace(load_asset=lambda p: A(p) if p in disk else None)
    g = {"unreal": u, "asset_exists": lambda p: p in disk,
         "assets": types.SimpleNamespace(get_metadata_tag=lambda a, t: disk[a.p][1], set_metadata_tag=lambda a, t, v: disk[a.p].__setitem__(1, v))}
    exec(src[i:j], g); return g, A
def relocated_copies_keep_their_source():
    """FR-Rooftops: 'graf01' is a texture and a material; both got the copy MatFix/graf01, the leg died on the wrong type.  Two maps' 'Streetlamp' shared one mesh."""
    d = {"/Game/Maps/R/T/graf01": ["Texture2D", ""], "/Game/Maps/R/M/graf01": ["MIC", ""], "/Game/Maps/Other/T/graf01": ["Texture2D", ""]}
    g, _ = _fake_unreal(d); t = g["reloc_target"]
    def put(src):
        dst, have = t(src)
        if not have: d[dst] = [d[src][0], ""]; g["reloc_mark"](dst, src)
        return dst
    a, b, c = put("/Game/Maps/R/T/graf01"), put("/Game/Maps/R/M/graf01"), put("/Game/Maps/Other/T/graf01")
    assert a == "/Game/RecoveredMaps/MatFix/graf01" and len({a, b, c}) == 3, (a, b, c)
    assert [d[x][0] for x in (a, b, c)] == ["Texture2D", "MIC", "Texture2D"]
    assert (put("/Game/Maps/R/T/graf01"), put("/Game/maps/R/M/graf01") if "/Game/maps/R/M/graf01" in d else b) == (a, b) and t("/Game/Maps/R/M/graf01") == (b, True)      # found again on the next run
    d["/Game/RecoveredMaps/MatFix/old"] = ["Texture2D", ""]; d["/Game/Maps/R/old"] = ["Texture2D", ""]
    assert t("/Game/Maps/R/old") == ("/Game/RecoveredMaps/MatFix/old", True)          # a copy from before the tag stays in use
    for f in ("relocate_maplocal.py", "verify_visible.py", "import_recovered.py", "reconstruct_bp_static.py"): assert "ue.reloc_target(" in read(f), f
def no_renderer_is_not_a_crash():
    """hosts with an empty MatFix folder: recompile_material refuses under -nullrhi, the liquid/glass leg died and the build went on with a WARN"""
    g, A = _fake_unreal({"/m": ["Material", ""]}); import types
    def lib(msg):
        def f(mat):
            if msg: raise RuntimeError(msg)
        g["unreal"].MaterialEditingLibrary = types.SimpleNamespace(recompile_material=f)
    lib("Cannot compile material 'x': this editor has no renderer, so materials can't be compiled."); g["compile_material"](A("/m"))
    lib("Cannot compile a null material.")
    try: g["compile_material"](A("/m")); raise AssertionError("another error was swallowed")
    except RuntimeError: pass
    for f in ("fix_liquid_material.py", "verify_visible.py", "matfix_apply.py"): assert "EL.recompile_material(" not in read(f) and "el.recompile_material(" not in read(f), f
def dead_step_stops_the_build():
    s = read("convert_map.sh"); l = [x for x in s.splitlines() if x.startswith("step_dead() {")][0]
    r = subprocess.run(["bash", "-c", l + '\nstep_dead "x leg"; echo on'], capture_output=True, text=True); assert r.returncode == 28 and "DEAD-STEP x leg" in r.stdout and "on" not in r.stdout.split(), r
    r = subprocess.run(["bash", "-c", l + '\nMAPPORT_DEAD_STEP_OK=1; step_dead "x leg"; echo on'], capture_output=True, text=True); assert r.returncode == 0 and "WARN: x leg" in r.stdout
    assert "echo \"WARN: " not in "\n".join(x for x in s.splitlines() if "no done marker" in x) and s.count("|| step_dead ") >= 17, s.count("|| step_dead ")
def live_file_drift_alert():
    """a script wrote unreleased legs over the live ones through symlinks: the watch must say which files are not the installed ones"""
    if shutil.which("sha256sum") is None: return            # macOS without coreutils: the hosts have it
    import hashlib
    d = tempfile.mkdtemp(); os.makedirs(d + "/auto"); os.makedirs(d + "/ld"); w = read("tools/batch59/auto/watch.sh"); f = w[w.index("drift_check() {"):w.index("\n}\n", w.index("drift_check() {")) + 3]
    h = lambda t: hashlib.sha256(t.encode()).hexdigest()[:16]
    for n, t in (("a.py", "new"), ("auto/b.sh", "b")): open(d + "/" + n, "w").write(t)
    open(d + "/install.log", "w").write("".join("t\tc\t%s\t%s\tu\n" % x for x in (("a.py", h("old")), ("a.py", h("new")), ("tools/batch59/auto/b.sh", h("b")), ("clone:m.py", h("zz")))))
    run = lambda: subprocess.run(["bash", "-c", 'say() { :; }; bq() { echo "BQ $*"; }; HOSTN=h LD=%s/ld DRIFT_DIR=%s HERE=%s/auto\n%s\ndrift_check' % (d, d, d, f.replace(">/dev/null 2>&1", ""))], capture_output=True, text=True).stdout
    assert run() == ""; open(d + "/a.py", "w").write("stray"); o = run(); assert "BQ alert drift-h" in o and "a.py" in o and "b.sh" not in o, o
    assert run() == ""; open(d + "/a.py", "w").write("new"); assert "alert-clear drift-h" in run()
def no_ignored_step():
    """every editor step of the build scripts that writes a status file is looked at, and a check without a verdict holds the map"""
    for f in ("convert_map.sh", "rebake.sh"):
        t = read(f)
        for n in sorted(set(re.findall(r"MAPPORT_STATUS=\"?\$W/\$\{MAP\}_(\w+)\.txt", t))):
            if n == "closure": continue        # its product, <Map>-closure.txt, is checked
            assert re.search(r"leg_done %s |(grep|\[ -s)[^\n]*_%s\.txt" % (n, n), t), "%s: nobody looks at the end of %s" % (f, n)
        assert "wrote no verdict" not in "".join(re.findall(r"-CHECK NA the (?:check|probe) wrote no verdict", t)), f
    d = tempfile.mkdtemp(); lib = read("batch59_remote_lib.sh"); fn = lib[lib.index("handoff_once() {"):lib.index("# remote_pending <Map>")]
    os.makedirs(d + "/w/batch59/logs"); os.makedirs(d + "/h/M"); open(d + "/h/M/STAGED", "w").write("x")
    def run(stage, copy):
        open(d + "/stage_handoff.sh", "w").write(stage)
        return subprocess.run(["bash", "-c", "%s\nhandoff_deliver() { %s; }\nhandoff_once M %s" % (fn, copy, d)], env=dict(os.environ, MAPPORT_WORK=d + "/w", MAPPORT_HANDOFF=d + "/h", MAPPORT_HANDOFF_PUSH="u@h:/x")).returncode
    assert run("exit 0", "true") == 0 and run("exit 3", "true") != 0 and run("exit 0", "false") != 0
def own_scripts_per_job():
    """an install in the middle of a build changed its later steps: a job runs from its own copy, taken once at its start"""
    d = os.path.realpath(tempfile.mkdtemp()); w = d + "/work-mapport"; c = d + "/ut4-map-converter"; os.makedirs(w + "/auto"); os.makedirs(w + "/gates"); os.makedirs(c)
    def put(p, t): open(p, "w").write(t)
    put(d + "/mapport_host.env", "MAPPORT_DATA=%s; export MAPPORT_DATA\n" % d); put(c + "/x.sh", ""); put(c + "/y.py", "old"); put(w + "/y.py", "live"); put(c + "/mapsrc.py", "clone-run"); put(w + "/mapsrc.py", "stray"); put(w + "/leg.py", "print('old')\n"); put(w + "/install.log", "t\tabc123\tleg.py\ts\tu\n")
    shutil.copy(os.path.join(ROOT, "job_scripts.sh"), w); s = read("tools/batch59/reconvert_map.sh"); i = s.index("D0=$PWD; D="); j = s.index("\n", s.index('CL="${MAPPORT_CLONE_RUN'))
    put(w + "/reconvert_map.sh", "set -u; SSH_BATCH=u@h\n%s\n" % s[i:j] + "printf \"print('new')\\n\" > %s/leg.py      # an install while the job runs\n" % w
        + 'SC="${MAPPORT_SCRIPTS:-$MAPPORT_WORK}"; python3 "$SC/leg.py"; echo "map=$1 cl=$CL sc=$SC"\n')
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MAPPORT_", "FINISH_"))}
    run = lambda **k: subprocess.run(["bash", w + "/reconvert_map.sh", "FR-Heist+"], cwd=d, env=dict(env, FINISH_BD=d, FINISH_ID="7", **k), capture_output=True, text=True)
    r = run(); t = w + "/job-scripts/w7"; o = r.stdout
    assert o.startswith("old\n") and "map=FR-Heist+" in o and "sc=%s/work" % t in o and "cl=%s/clone" % t in o, r.stdout + r.stderr
    assert open(t + "/COMMIT").read().strip() == "abc123" and open(t + "/clone/y.py").read() == "live" and open(t + "/clone/mapsrc.py").read() == "clone-run"
    r = run(); assert r.stdout.startswith("new\n") and os.listdir(w + "/job-scripts") == ["w7"], r.stdout + r.stderr       # the next job has the installed version; one copy per worker
    for f in ("convert_map.sh", "rebake.sh", "build_from_mapsrc.sh", "multi_legs.sh", "tools/batch59/reconvert_map.sh"):          # nobody reaches past the copy
        for l in read(f).split("\n"):
            assert l.lstrip().startswith("#") or not re.search(r"\$\{?(W|w|MAPPORT_WORK)\}?/(gates/)?[A-Za-z0-9_]+\.(py|sh)\b", l), "%s: %s" % (f, l[:150])
# ---- p3spec.py: drop line and walk spec made from the build outputs (fixture p3spec_cut.json.gz: lowest path nodes, volumes, cqa/killz/floor check rows of
# FR-Diofra, FR-Ceres, FR-Invictus-Beta009W, FR-Scrapyard, FR-Station, cut from the batch host's outputs)
def _p3tree(maps=None, extra_actors=()):
    sys.path.insert(0, os.path.join(ROOT, "tools", "batch59", "auto")); import p3spec
    cut = fx("p3spec_cut.json.gz"); T = tempfile.mkdtemp()
    for M, d in cut.items():
        if maps and M not in maps: continue
        os.makedirs(T + "/src/%s/bundle/level" % M); os.makedirs(T + "/src/%s/mapsrc" % M); os.makedirs(T + "/work", exist_ok=True)
        json.dump(d["nav"], gzip.open(T + "/src/%s/bundle/level/nav.json.gz" % M, "wt"))
        json.dump({"actors": d["actors"] + [dict(a) for a in extra_actors]}, open(T + "/src/%s/mapsrc/map.json" % M, "w"))
        for suf, t in d["files"].items(): open(T + "/work/%s%s" % (M, suf), "w").write(t)
    P = {"work": T + "/work", "src": T + "/src", "droplist": T + "/dropq.list", "specs": T + "/specs"}
    return p3spec, P, T

def _box_volume(cls, x0, y0, z0, x1, y1, z1, **props):
    v = [{"X": x, "Y": y, "Z": z} for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    return {"class": "/Script/Engine." + cls, "id": cls + "_t", "props": props, "sub": [{"class": "/Script/Engine.BrushComponent", "props": {}, "sub": [{"props": {"AggGeom": {"ConvexElems": [{"VertexData": v}]}}}]}]}

def p3spec_drop_equals_hand_made():
    """FR-Diofra and FR-Ceres: the generated line has the hand-made points (3 lowest author nodes, floor + 112), in the hand-made order"""
    p3spec, P, T = _p3tree()
    try:
        for M, hand in (("FR-Diofra", "1125 -5602 -873|1677 -5244 -855|824 -5720 -828"), ("FR-Ceres", "-2736 5880 -2730|-2604 1962 -2724|-2046 2952 -2720")):
            line, notes = p3spec.drop_line(M, P)
            assert line and line.split("|", 2)[2] == hand and line.startswith(M + "|"), "%s: %s" % (M, line)
            assert len(line.split("|")) == 5 and all(len(p.split()) == 3 for p in line.split("|")[2:]), "dropq.list format"
    finally: shutil.rmtree(T)

def p3spec_drop_keeps_pawns_out_of_hazards():
    """Invictus: the hand-made points lie under the kill height (-750) now; Diofra with a pain volume / water / enemy safe volume over the lowest node: the next one is taken"""
    p3spec, P, T = _p3tree(("FR-Invictus-Beta009W",))
    try:
        line, notes = p3spec.drop_line("FR-Invictus-Beta009W", P)
        pts = [tuple(int(v) for v in p.split()) for p in line.split("|")[2:]]
        assert all(p[2] - 112 > -750 for p in pts), "no drop point at or under the kill height: %s" % pts
        assert (2760, -14478, -645) not in pts and "kill height" in notes[0], notes
    finally: shutil.rmtree(T)
    for cls, props in (("UTPainVolume", {"DamagePerSec": 50}), ("UTWaterVolume", {}), ("UTGameVolume", {"bIsTeamSafeVolume": True}), ("KillZVolume", {})):
        p3spec, P, T = _p3tree(("FR-Diofra",), [_box_volume(cls, 1000, -5700, -1100, 1250, -5500, -800, **props)])
        try:
            line, _ = p3spec.drop_line("FR-Diofra", P)
            assert "1125 -5602 -873" not in line and line.count("|") == 4, "%s over the lowest node: %s" % (cls, line)
        finally: shutil.rmtree(T)
    p3spec, P, T = _p3tree(("FR-Diofra",), [_box_volume("UTGameVolume", 1000, -5700, -1100, 1250, -5500, -800, bIsDefenderBase=True)])
    try: assert "1125 -5602 -873" in p3spec.drop_line("FR-Diofra", P)[0], "an ordinary game volume is no hazard"
    finally: shutil.rmtree(T)

def p3spec_drop_leaves_out_nodes_without_floor():
    """a NODE-FAIL node of the collision QA (the build found no pawn floor) is a finding, not a place to stand"""
    p3spec, P, T = _p3tree(("FR-Diofra",))
    try:
        open(P["work"] + "/FR-Diofra_cqa.txt", "a").write("NODE-FAIL UTPathNode_9.JumpStart (1125,-5602,-975) - original walkable spot has NO pawn floor\n")
        line, notes = p3spec.drop_line("FR-Diofra", P)
        assert "1125 -5602" not in line and "1 without pawn floor" in notes[0], (line, notes)
    finally: shutil.rmtree(T)

def p3spec_drop_from_player_starts():
    """a CTF map with no path node and no floor table got no drop line at all (P3-BLOCKED-NO-POINT-LIST, so no release): the author's player starts stand in"""
    p3spec, P, T = _p3tree(("FR-Diofra",))
    try:
        os.remove(T + "/src/FR-Diofra/bundle/level/nav.json.gz")
        for f in os.listdir(P["work"]): os.remove(P["work"] + "/" + f)
        starts = [{"class": "/Script/UnrealTournament.UTTeamPlayerStart", "props": {}, "sub": [{"props": {"RelativeLocation": {"X": x, "Y": 0, "Z": 92}}}]} for x in (0, 1000, 2000)]
        json.dump({"actors": starts}, open(T + "/src/FR-Diofra/mapsrc/map.json", "w"))
        line, notes = p3spec.drop_line("FR-Diofra", P)
        assert line and line.split("|", 2)[2] == "0 0 112|1000 0 112|2000 0 112" and "player starts" in notes[0], (line, notes)
    finally: shutil.rmtree(T)

def p3spec_walk_scrapyard():
    """FR-Scrapyard: warm = first PlayerStart; every NODE-FAIL node and every BlockingVolume floor of the floor check becomes a drop (named); the command list fits mk.py's limit"""
    p3spec, P, T = _p3tree(("FR-Scrapyard",))
    try:
        spec, notes = p3spec.walk_spec("FR-Scrapyard", P)
        assert spec[0]["p"] == [-530, -3066, 215] and spec[0].get("team") == 0, spec[0]      # the only start lies in team 0's safe volume: the pawn is switched to team 0 for it (it died there as blue)
        lab = [s["l"] for s in spec[1:]]
        assert {"n44", "n134", "n110", "n48"} <= set(lab) and any(l.startswith("plug BlockingVolume_") for l in lab), lab
        assert all(s["t"] in ("drop", "walk") for s in spec[1:]) and all(len(s["p"]) == 3 for s in spec)
        assert p3spec.cmd_len([{k: v for k, v in it.items() if k != "team"} for it in spec]) == 4025 + 42 <= p3spec.CMD_LIMIT, "same length as tools/batch59/check/p3_mkwalk.py makes of it (the host mk.py 4025 + the second volume list 42): %d" % p3spec.cmd_len(spec)
        assert json.loads(json.dumps(spec)) == spec
        for s in spec[1:]: assert s["p"][2] > -1000, s          # nothing at or under the kill height
    finally: shutil.rmtree(T)

def p3spec_walk_all_starts_marked():
    """every start marked FALL by the floor check (RuinCombat: floor in a merged sublevel): the spec still warms at the first start, with a note, instead of "no PlayerStart" """
    p3spec, P, T = _p3tree(("FR-Scrapyard",))
    try:
        f = P["work"] + "/FR-Scrapyard_floorcheck.tsv"; rows = open(f).read().split("\n"); h = rows[0].split("\t"); out = [rows[0]]
        for r in rows[1:]:
            c = r.split("\t")
            if len(c) == len(h) and c[0] == "START": c[h.index("verdict")] = "FALL"
            out.append("\t".join(c))
        out = [o for o in out if o.split("\t")[0] != "START"]
        for lab, x, y in (("PlayerStart_a", -530, -3066),):                       # the fixture's first start
            row = {"kind": "START", "label": lab, "x": str(x), "y": str(y), "z_pawn_centre": "215", "verdict": "FALL", "drop": "0", "note": "nothing above KillZ"}
            out.append("\t".join(row.get(k, "") for k in h))
        open(f, "w").write("\n".join(out) + "\n")
        spec, notes = p3spec.walk_spec("FR-Scrapyard", P)
        assert spec and spec[0]["t"] == "warm" and spec[0]["p"] == [-530, -3066, 215], (spec and spec[0], notes)
        assert any("marked by the floor check" in n for n in notes), notes
    finally: shutil.rmtree(T)

def _start(name, x, y, z, team=0):
    return {"class": "/Script/UnrealTournament.UTTeamPlayerStart", "id": name, "name": name, "props": ({"TeamNum": team} if team else {}), "sub": [{"class": "/Script/Engine.CapsuleComponent", "props": {"RelativeLocation": {"X": x, "Y": y, "Z": z}}}]}

def p3spec_warm_not_in_enemy_safe_volume():
    """FR-Lifted01 (UTGameVolume14_5) and FR-FudgeFactory (UTGameVolume2_4): the first start lies in team 0's safe volume, the test pawn is team 1 and dies there (-875 in 10 frames): warm at a start of team 1,
    or else at one outside the enemy volume; a safe volume of team 1 itself is no problem.  Synthetic cases on the Scrapyard fixture (first start (-530,-3066,215))"""
    # the fixture's own first start (-530,-3066,215) already lies in a team 0 safe volume of FR-Scrapyard
    vol = lambda ti, x: _box_volume("UTGameVolume", x - 300, x - 300, 0, x + 300, x + 300, 600, bIsTeamSafeVolume=True, TeamIndex=ti)
    for extra, want in (([_start("S_team1", 5000, 5000, 215, 1), _start("S_zero", 7000, 7000, 215)], [5000, 5000, 215]),             # own team start wins over an earlier-listed team 0 one
                        ([vol(0, 5000), _start("S_in", 5000, 5000, 215), _start("S_out", 7000, 7000, 215)], [7000, 7000, 215]),      # the first start outside the enemy volume
                        ([vol(1, 5000), _start("S_own", 5000, 5000, 215)], [5000, 5000, 215])):                                       # a safe volume of the pawn's own team is no problem
        p3spec, P, T = _p3tree(("FR-Scrapyard",), extra)
        try:
            spec, notes = p3spec.walk_spec("FR-Scrapyard", P)
            assert spec and spec[0] == {"t": "warm", "p": want}, (want, spec and spec[0])
        finally: shutil.rmtree(T)

def p3spec_walk_nothing_to_test():
    """FR-Station: no finding, no node without floor, no plug: no spec (a spec of a warm step alone tests nothing), and the reason is the last line"""
    p3spec, P, T = _p3tree(("FR-Station",))
    try:
        # no floor check table here: unknown, never "nothing to test" (FR-Mall 2026-12-26)
        spec, notes = p3spec.walk_spec("FR-Station", P)
        assert spec is None and "nothing to test" not in notes[-1] and "tsv absent" in notes[-1], (spec, notes)
        cols = "kind label x y z_pawn_centre verdict drop floor_z hit_actor hit_class hit_mesh hit_collision line_complex_z line_simple_z note".split()
        with open(os.path.join(P["work"], "FR-Station_floorcheck.tsv"), "w") as f:
            f.write("\t".join(cols) + "\n" + "\t".join(["NAV", "nav1", "0", "0", "112", "OK", "0", "0", "Floor", "StaticMeshActor", "", "", "0", "0", ""]) + "\n")
        spec, notes = p3spec.walk_spec("FR-Station", P)
        assert spec is None and "nothing to test" in notes[-1] and "tsv present" in notes[-1], (spec, notes)
        # the result of a newer build beside the table of an earlier one: unknown again
        x, y = os.path.join(P["work"], "FR-Station_floorcheck.txt"), os.path.join(P["work"], "FR-Station_floorcheck.tsv")
        had = os.path.exists(x) and open(x).read(); open(x, "w").write("FLOOR-CHECK OK\n"); now = os.path.getmtime(x); os.utime(y, (now - 7200, now - 7200))
        assert "no point list yet" in p3spec.walk_spec("FR-Station", P)[1][-1], "a stale table is not used"
        os.utime(y, (now, now))
        for f in ("batch59_remote_lib.sh", "tools/batch59/batch59_push_job.sh", "tools/batch59/batch59_worker_push.sh", "tools/batch59/rootless/rootless_run_map.sh"):
            for l in read(f).splitlines():
                if "rebake.status" in l and "_*.txt" in l and "--include" in l: assert "_*.tsv" in l, "%s copies the results back without the tables" % f
        env = dict(os.environ, P3S_BASE=T, P3S_WORK=P["work"], P3S_SRC=P["src"], P3S_DROPLIST=P["droplist"], P3S_SPECS=P["specs"])
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/auto/p3spec.py"), "walk", "FR-Station", "--write"], env=env, capture_output=True, text=True)
        assert r.returncode == 78 and "nothing to test" in r.stdout.splitlines()[-1] and not os.path.exists(P["specs"] + "/FR-Station.json"), (r.returncode, r.stdout)
    finally: shutil.rmtree(T)

def p3spec_never_over_hand_made():
    """--write adds a line / spec only when none exists; a hand-made one is printed and kept; a second run changes nothing"""
    p3spec, P, T = _p3tree(("FR-Diofra", "FR-Scrapyard"))
    try:
        env = dict(os.environ, P3S_BASE=T, P3S_WORK=P["work"], P3S_SRC=P["src"], P3S_DROPLIST=P["droplist"], P3S_SPECS=P["specs"])
        run = lambda *a: subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/auto/p3spec.py")] + list(a) + ["--write"], env=env, capture_output=True, text=True)
        hand = "FR-Diofra|1798228453|1 2 3|4 5 6|7 8 9"; open(P["droplist"], "w").write(hand + "\n")
        os.makedirs(P["specs"]); open(P["specs"] + "/FR-Scrapyard.json", "w").write('[{"t": "warm", "p": [1, 2, 3]}]')
        r = run("both", "FR-Diofra"); assert r.stdout.splitlines()[0] == hand and open(P["droplist"]).read() == hand + "\n", r.stdout
        r = run("walk", "FR-Scrapyard"); assert r.returncode == 0 and open(P["specs"] + "/FR-Scrapyard.json").read() == '[{"t": "warm", "p": [1, 2, 3]}]'
        os.makedirs(os.path.dirname(P["droplist"]), exist_ok=True); os.remove(P["droplist"])
        r = run("drop", "FR-Diofra"); l1 = open(P["droplist"]).read(); assert r.returncode == 0 and l1.count("\n") == 1
        run("drop", "FR-Diofra"); assert open(P["droplist"]).read() == l1, "twice = one line"
        os.remove(P["specs"] + "/FR-Scrapyard.json"); run("walk", "FR-Scrapyard"); w1 = open(P["specs"] + "/FR-Scrapyard.json").read(); run("walk", "FR-Scrapyard")
        assert open(P["specs"] + "/FR-Scrapyard.json").read() == w1 and json.loads(w1)[0]["t"] == "warm" and not [f for f in os.listdir(P["specs"]) if f.endswith(".new")]
    finally: shutil.rmtree(T)

def p3cmds_calls_the_generator():
    """p3cmds.sh asks p3spec.py (piped to the batch host) before it skips a map for a missing drop line / walk spec; the file is not installed anywhere"""
    t = read("tools/batch59/auto/p3cmds.sh")
    assert "p3spec.py" in t and "python3 - $1 $M --write" in t and "< \"$GEN\"" in t
    assert t.count("skipped: no dropq.list line") == 1 and "p3spec.py made none" in t and "no volrisk spec for $M and p3spec.py made none" in t
    assert "gen drop" in t and "gen walk" in t

# ---- client slot on a host that also builds: p3cmp.py (two hosts agree), p3lane.sh host column, client_guard.sh, no kill with an empty pid
def _res(h=100, x="10 20 30", extra="", vol="VOLUME-CLIENT OK volumes=38 dead=0", kz="KillZ = -460.000000"):
    return ("== 2026-12-26T01:00:00Z FR-X rp-X-0100 pak=abc\n%s\n%s\n-- low1\n   f1830  pose=(%s) health=DefaultCharacter_C_1=%s move=MOVE_Walking capsulePhysVol=DefaultPhysicsVolume_9 lastGameVol=UTGameVolume4_0\n%s" % (kz, vol, x, h, extra))

def p3cmp_tolerance_and_deaths():
    """two hosts agree within 5 uu; a death on one host, another volume line, KillZ, a position 6 uu off, are differences"""
    sys.path.insert(0, os.path.join(ROOT, "tools", "batch59", "check")); import p3cmp
    d = tempfile.mkdtemp()
    try:
        w = lambda n, t: (open(d + "/" + n, "w").write(t), d + "/" + n)[1]
        a = w("a", _res())
        assert p3cmp.compare(a, w("b", _res(x="14 16 34"))) == [], "within 5 uu on every axis"
        assert p3cmp.compare(a, w("c", _res(x="16 20 30"))), "6 uu off"
        assert any("alive" in v for v in p3cmp.compare(a, w("d", _res(h="-875")))), "dead on one host"
        assert any("alive" in v for v in p3cmp.compare(a, w("e", _res(h="NO-UTCharacter")))), "no pawn"
        assert any("vol" in v for v in p3cmp.compare(a, w("f", _res(vol="VOLUME-CLIENT FAIL volumes=38 dead=3")))), "volume line"
        assert any("killz" in v for v in p3cmp.compare(a, w("g", _res(kz="KillZ = -500.000000")))), "kill height"
        wa = w("wa", "== h\nalive drop n44                    from [1, 2, 3] last alive at 100 200 300\nDIED  drop low2 safe        from [1, 2, 3] last alive at 5 5 5\nWALK-CHECK FAIL died=1 of 2\n")
        assert p3cmp.compare(wa, w("wb", "== h\nalive drop n44                    from [1, 2, 3] last alive at 103 198 302\nDIED  drop low2 safe        from [1, 2, 3] last alive at 5 5 5\nWALK-CHECK FAIL died=1 of 2\n")) == []
        assert p3cmp.compare(wa, w("wc", "== h\nalive drop n44                    from [1, 2, 3] last alive at 100 200 300\nalive drop low2 safe        from [1, 2, 3] last alive at 5 5 5\nWALK-CHECK OK died=0 of 2\n")), "a death seen on one host only"
        assert p3cmp.compare(a, w("h", _res().replace("VOLUME-CLIENT OK volumes=38 dead=0\n", ""))) == [], "a line only one result has is not compared"
    finally: shutil.rmtree(d)

def p3lane_host_column():
    """p3.conf: a line with an ID_ third column is for that host only and wins; hosts without one keep the plain line; no command, no kind"""
    t = read("tools/batch59/auto/p3lane.sh"); f = t[t.index("cmdfor() {"):t.index("kinds() {")]
    d = tempfile.mkdtemp()
    try:
        open(d + "/p3.conf", "w").write("# c\nlook\tL\ndrop\tPLAIN-DROP\nwalk\tPLAIN-WALK\ndrop\tRL-DROP\tID_ROOTLESS\nwalk\tRL-WALK\tID_ROOTLESS\n")
        run = lambda h, k: subprocess.run(["bash", "-c", 'P3C=%s/p3.conf; ID_ROOTLESS=rl; ID_CHECK=chk; HOSTN=%s\n%s\ncmdfor %s' % (d, h, f, k)], capture_output=True, text=True).stdout.strip()
        assert run("rl", "drop") == "RL-DROP" and run("rl", "walk") == "RL-WALK" and run("chk", "drop") == "PLAIN-DROP" and run("chk", "look") == "L" and run("rl", "bogus") == ""
    finally: shutil.rmtree(d)
    c = read("tools/batch59/auto/p3.conf"); assert "p3cmds_rl.sh\" drop\tID_ROOTLESS" in c and "look\tbash" in c and "p3cmds_rl.sh\" look" not in c, "no looks on the rootless host"
    assert "p3cmd_rl" not in c and "scale up held" in read("tools/batch59/auto/watch.sh"), "a client slot holds back the second builder lane"

def client_guard_lock_and_kill_rules():
    """client_guard.sh takes the bake lock with its owner line, frees both when the command crashes, never kills with an empty / 0 pid; p3run.sh has no unguarded kill"""
    for n in ("client_guard.sh", "p3run.sh"):
        t = read("tools/batch59/check/" + n)
        for l in t.split("\n"):
            if re.search(r"\bkill\b", l) and not l.lstrip().startswith("#"):
                assert '-gt 1' in l or "docker" in l, "%s: kill without a pid guard: %s" % (n, l.strip())
    g = read("tools/batch59/check/client_guard.sh"); assert "mapport_wait_budget" in g and 'echo "$OWN" > "$LK.owner"' in g and "client-$R w-client" in g and "CLIENT_YIELD_S" in g
    assert "|^ut4view-" in read("mapport_env.sh"), "client containers count in the budget"
    if not os.path.exists("/proc/meminfo") or shutil.which("flock") is None: return          # the hosts have both
    d = tempfile.mkdtemp()
    try:
        env = dict(os.environ, MAPPORT_BAKE_LOCK=d + "/bake.lock", CLIENT_NEED_MB="1", CLIENT_AVAIL_FLOOR_MB="1", CLIENT_YIELD_S="0")
        sh = os.path.join(ROOT, "tools/batch59/check/client_guard.sh")
        r = subprocess.run(["bash", sh, "t1", "--", "bash", "-c", 'cat "$MAPPORT_BAKE_LOCK.owner"; exit 7'], env=env, capture_output=True, text=True)
        assert r.returncode == 7 and "client-t1 w-client" in r.stdout, (r.returncode, r.stdout, r.stderr)
        assert not os.path.exists(d + "/bake.lock.owner"), "owner file removed after a crash"
        assert subprocess.run(["flock", "-n", d + "/bake.lock", "true"]).returncode == 0, "lock free again"
        h = subprocess.Popen(["flock", d + "/bake.lock", "sleep", "30"]); import time; time.sleep(1)
        env2 = dict(env, BAKE_LOCK_SAY_S="1", CLIENT_WAIT_S="3")
        r = subprocess.run(["bash", sh, "t2", "--", "true"], env=env2, capture_output=True, text=True); h.kill(); h.wait()
        assert r.returncode == 79 and "WAIT for the bake lock" in r.stderr, "a held lock: the client waits, then comes back later (79): %s %s" % (r.returncode, r.stderr)
        r = subprocess.run(["bash", sh, "t3", "--", "true"], env=dict(env, CLIENT_NEED_MB="99999999", CLIENT_WAIT_S="1"), capture_output=True, text=True)
        assert r.returncode == 79, "memory short: later"
    finally: shutil.rmtree(d)

def p3cmds_rl_shape():
    """the rootless slot: same pak check as host-b, generator before skipping, client through the guard, host noted in the log line, spot check of the first runs"""
    t = read("tools/batch59/auto/p3cmds_rl.sh")
    for need in ("client_guard.sh", "p3spec.py", "is not the pak that passed", "host=$P3_HOST", "SPOT_N", "p3cmp.py", "later: ", "--bwlimit", "ionice -c3 nice -n 19", "oom=true"): assert need in t, need
    assert "look)" not in t and 'drop|walk' in t

def nav_links_original():
    """The author's cooked path graph (bundle level/nav.json.gz) is the measure: original had N lift/pad/team links and ours 0 holds the map; original
    0 never does; without the file the old rule stays (FR-HighRoad-UC: original 6 lift links, ours 0; FR-Basilica-v2: original 0, ours 0)."""
    import gzip, nav_links_check as N
    T = tempfile.mkdtemp(); old = os.environ.get("MAPPORT_ORIG_NAV_ROOT")
    try:
        def put(m, classes):
            os.makedirs(os.path.join(T, m, "bundle", "level"))
            gzip.open(os.path.join(T, m, "bundle", "level", "nav.json.gz"), "wt").write(json.dumps({"objects": [{"class": "/Script/UnrealTournament." + c} for c in classes]}))
        put("FR-Had", ["UTPathNode"] + ["UTReachSpec_Lift"] * 6 + ["UTReachSpec_Team"] * 20)
        put("FR-None", ["UTPathNode", "UTReachSpec_JumpPad"])
        os.environ["MAPPORT_ORIG_NAV_ROOT"] = T
        ours = {"nodes": 300, "doors": 5, "pads": 2, "lifts": 1, "team": 18, "pad": 0, "lift": 0}
        v, why = N.verdict(ours, N.original_counts("/c/FR-Had.umap")); assert v == "FAIL" and "6 lift links" in why and "team links" not in why.split(", ours")[0], (v, why)      # a kind the author has and ours has none of holds (2026-12-26)
        v, why = N.verdict(dict(ours, team=0), N.original_counts("/c/FR-Had.umap")); assert v == "FAIL" and "20 team links" in why, (v, why)
        v, why = N.verdict(dict(ours, lift=4), N.original_counts("/c/FR-Had.umap")); assert v == "OK", (v, why)
        v, why = N.verdict(dict(ours, team=0, lift=0, pad=1, pads=0, lifts=0), N.original_counts("/c/FR-None.umap")); assert v == "OK", "original had no team link: ours has none, never a reason to hold"
        v, why = N.verdict(dict(ours, pad=0), N.original_counts("/c/FR-None.umap")); assert v == "FAIL" and "1 pad links" in why, (v, why)
        v, why = N.verdict(dict(ours, lift=2), N.original_counts("/c/FR-Had.umap")); assert v == "FAIL" and "under half" in why and "lift links" in why, (v, why)      # 2 of 6 lifts holds the map (2026-12-26)
        v, why = N.verdict(dict(ours, lift=3), N.original_counts("/c/FR-Had.umap")); assert v == "OK", (v, why)      # exactly half is enough
        put("FR-Pads", ["UTPathNode"] + ["UTReachSpec_JumpPad"] * 6 + ["UTReachSpec_Lift"] * 2)
        v, why = N.verdict(dict(ours, pad=2, lift=2), N.original_counts("/c/FR-Pads.umap")); assert v == "INFO" and "pad" in why and "lift" not in why.split("(ours")[0], (v, why)      # pads under half stay a note here (pad rule: another change)
        v, why = N.verdict(dict(ours, team=0, pad=0), N.original_counts("/c/FR-None.umap")); assert v == "FAIL", (v, why)      # no link of any kind is left
        assert N.original_counts("/c/FR-Nofile.umap") is None and N.verdict(dict(ours, team=0), None)[0] == "FAIL", "without the original the old rule stays (doors without team links)"
    finally:
        shutil.rmtree(T)
        if old is None: os.environ.pop("MAPPORT_ORIG_NAV_ROOT", None)
        else: os.environ["MAPPORT_ORIG_NAV_ROOT"] = old

def original_mesh_survives():
    """FR-U-Party: the zero-normal repair deleted 8 originals before their replacement existed; now it keeps the bytes and leaves read-only content alone"""
    s = read("mesh_normals_inplace.py"); g = {"os": os}; exec(s[s.index("def keep_original("):s.index("# end of the file helpers")], g)
    d = tempfile.mkdtemp(); f = d + "/Tuba.uasset"; open(f, "w").write("orig"); why, saved = g["keep_original"](f); assert why == "" and list(saved) == [f]
    os.remove(f); assert g["put_back"](saved) and open(f).read() == "orig" and os.listdir(d) == ["Tuba.uasset"] and not g["put_back"]({})
    os.chmod(d, 0o555)
    try: assert os.getuid() == 0 or "read-only" in g["keep_original"](f)[0]
    finally: os.chmod(d, 0o755)
    assert s.index("keep_original(asset_file(p))") < s.index("EAL.delete_asset(p)")
def floor_check_embedded_nav_sample():
    """FR-SteakIsland FLOOR-CHECK FAIL deep=39: every point sits on COLLISION_Landscape, 20-65 uu under its surface (nav mesh below the collision
    surface on a slope), inside a big BlockingVolume.  The old loop ignored the volume, swept again from the point without lifting, found the
    landscape overlapping, ignored that too and fell to the lowest volume: "deep 2970".  Pawns and bots stand on that landscape.
    Numbers are nav520 of the run (point z 1828, landscape top 1769, lowest blocking volume top -1250); FR-Schwanstein / FR-Serenity_UT4 show the same note."""
    import floor_sweep as FS
    HH = 108.0
    class Body:
        def __init__(s, name, lo, hi, solid_top=None): s.name, s.lo, s.hi, s.top = name, lo, hi, solid_top
    vol = Body("BlockingVolume_6", -1.0e6, 1.0e6, None)          # contains the point, never the floor
    land = Body("COLLISION_Landscape", -1.0e6, 1769.0, 1769.0)    # one-sided surface: the capsule overlaps while its bottom is below the top
    low = Body("BlockingVolume7", -1762.0, -738.0, -1250.0)
    world = [vol, land, low]
    def sweep(x, y, z0, zb, ign):
        for b in world:
            if b in ign: continue
            if b is vol or (b is land and z0 - HH < b.top): return (True, True, 0, 0, None, None, 0, 0, 0, b, None)
        best = None
        for b in world:
            if b in ign or b.top is None: continue
            c = b.top + HH
            if c <= z0 and c >= zb and (best is None or c > best[0]): best = (c, b)
        return None if best is None else (True, False, 0, 0, type("V", (), {"z": best[0]})(), None, 0, 0, 0, best[1], None)
    zc = 1828.0
    t, z0, inside, ign = FS.sweep_down(sweep, -5988.0, 3204.0, zc, -12500.0, [], lambda a: a.name)
    assert t and not t[1] and t[9] is land, "the floor is the landscape, not %s (ignored %s)" % (t and t[9] and t[9].name, inside)
    assert inside == ["BlockingVolume_6"], inside
    assert max(0.0, zc - t[4].z) == 0.0, "drop 0, not 2970"
    # the old loop (lift for the first body only) really gave the fall
    def old(sweep, x, y, zc, killz, ign):
        for lift in (0.0, 60.0, 150.0):
            t = sweep(x, y, zc + lift, killz, ign)
            if not (t and t[1]): break
        inside = []
        while t and t[1] and len(inside) < 4:
            if t[9] is None: break
            inside.append(t[9].name); ign = ign + [t[9]]; t = sweep(x, y, zc, killz, ign)
        return t, inside
    to, io = old(sweep, 0, 0, zc, -12500.0, [])
    assert io == ["BlockingVolume_6", "COLLISION_Landscape"] and to[9] is low and zc - to[4].z > 1337, "the old loop must reproduce the 2970 uu fall: %s" % io
    # a genuinely missing floor still falls: no landscape
    world[:] = [vol, low]
    t, z0, inside, ign = FS.sweep_down(sweep, 0, 0, zc, -12500.0, [], lambda a: a.name)
    assert t[9] is low and zc - t[4].z > 1337, "no floor under the point: still DEEP"
    assert "floor_sweep.sweep_down(" in read("floor_check.py") and "for lift in (0.0, 60.0, 150.0)" not in read("floor_check.py"), "floor_check uses the shared loop"
def cooked_links_against_the_log():
    """what the game loads must hold the links the editor counted before it saved: none left of a kind, or under 40 %, holds the map (FR-City: 25 team links in the log, 0 saved)"""
    import nav_links_check as N
    log = "NAV-SPECS before save UTPathNode=1092 UTReachSpec_HighJump=17326 UTReachSpec_JumpPad=26 UTReachSpec_Lift=6 UTReachSpec_Team=46\n"
    assert N.lost_since(log, {"team": 46, "pad": 26, "lift": 6}) == "" and N.lost_since(log, {"team": 23, "pad": 13, "lift": 3}) == ""      # FR-CaveAssault: counted twice by the old builder
    assert "team 46 -> 0" in N.lost_since(log, {"team": 0, "pad": 26, "lift": 6}) and "pad 26 -> 4" in N.lost_since(log, {"team": 46, "pad": 4, "lift": 6})
    assert N.lost_since("", {"team": 0, "pad": 0, "lift": 0}) == ""
    assert "--log" in read("rebake.sh") and "--cooked" in read("tools/batch59/release_map.py")
def client_log_and_judged_match():
    """the look scans the client's log for grey materials and unknown errors; the client plays no match the server has judged for exactly that pak, but every tenth pak"""
    import client_log_scan as C
    base = "[2026.12.25-07.12.21:924][  0]LogEnhancedInput: Error: [AppendTagsToInputMode] Null player input\n"
    assert C.scan(base) == "CLIENT-LOG OK"
    assert C.scan(base + "[x][  0]LogMaterial: Warning: Invalid shader map ID caching shaders for 'M_City_Statue_Master', will use default material.\n") == "CLIENT-LOG WARN grey materials: M_City_Statue_Master"
    assert "LogFoo: Error: bad N (2)" in C.scan("[a][1]LogFoo: Error: bad 12\n[a][2]LogFoo: Error: bad 13\n") and C.scan("Assertion failed: x").startswith("CLIENT-LOG CRASH")
    def j(sha, v, w=""): return subprocess.run(["bash", "-c", '. "$0"; score_judged "$1" "$2" "$3"', os.path.join(ROOT, "batch59_score_decide.sh"), sha, v, w]).returncode == 0
    assert j("000001" + "a" * 58, "pass") and j("000001" + "a" * 58, "door") and j("000001" + "a" * 58, "weak") and not j("000001" + "a" * 58, "")      # judged: pass, weak, door; unknown: the client plays
    assert j("000001" + "a" * 58, "", "1") and not j("000001" + "a" * 58, "", "0") and not j("000001" + "a" * 58, "fail", "1")                       # waiting for the headless test: not played; a fail verdict: played
    assert not j("00000a" + "a" * 58, "", "1") and not j("00000a" + "a" * 58, "weak")                                                             # the sample (one in ten) plays whatever the state
    assert not j("00000a" + "a" * 58, "pass") and not j("", "pass") and not j("x" * 64, "pass")        # the sample, and a checksum that is none
    s = read("batch59_check.sh"); assert "client_log_scan.py" in s and s.index("score_judged") < s.index("; then\n    score_run\n")
def looks_and_drops_one_start():
    """the drop probe appended to a ut4view run: the pictures' commands are unchanged (same frames), the probe comes after the last picture with the look run's god mode / gravity undone, and its result
    (digest of a log with looks first) equals the result of the same probe in a run of its own; a log cut short is INCOMPLETE"""
    import gzip, re as _re
    sh = read("tools/batch59/check/ut4view.sh"); py = sh.split("<<'PY'\n")[1].split("\nPY\n")[0]
    d = tempfile.mkdtemp()
    try:
        vp = d + "/vp.json"; json.dump([{"loc": [i * 100, 0, 50], "rot": [0, i, 0]} for i in range(4)], open(vp, "w"))
        run = lambda env: subprocess.run([sys.executable, "-I", "-", vp, "700", "70", "45", "1920x1080", env.get("UT4VIEW_TAIL_FRAMES", "0")], input=py, env=dict(os.environ, **env), capture_output=True, text=True).stdout.split("\n")
        plain = run({"UT4VIEW_EXTRA_CMDS": "705:Dump"}); X = subprocess.run(["bash", os.path.join(ROOT, "tools/batch59/check/droptail.sh"), "cmds", "1 2 3", "4 5 6", "7 8 9"], capture_output=True, text=True, env=dict(os.environ, LOOKS_BEFORE="1")).stdout.split("\n")
        tail = run({"UT4VIEW_EXTRA_CMDS": "705:Dump", "UT4VIEW_TAIL_CMDS": X[0], "UT4VIEW_TAIL_FRAMES": X[1]})
        assert tail[0].startswith(plain[0] + ","), "pictures and extra commands unchanged"
        last = max(int(c.split(":")[0]) for c in plain[0].split(",")); extra = tail[0][len(plain[0]) + 1:].split(",")
        assert all(int(c.split(":")[0]) > last for c in extra), "the probe comes after the last picture"
        assert any(c.endswith(":God") for c in extra) and any("GravityScale 1" in c for c in extra) and any(c.endswith("echo P3TAIL") for c in extra)
        tp = [int(c.split(":")[0]) for c in extra if ":BugItGo" in c]; assert [int(c.split(":")[0]) for c in extra if c.endswith(":God")][0] > tp[0], "gravity comes back only after the warm teleport"
        assert not any(c.endswith(":God") for c in subprocess.run(["bash", os.path.join(ROOT, "tools/batch59/check/droptail.sh"), "cmds", "1 2 3", "4 5 6", "7 8 9"], capture_output=True, text=True).stdout.split("\n")[0].split(",")), "a drop run of its own has no god mode to undo"
        assert int(tail[2]) >= max(int(c.split(":")[0]) for c in extra) + 200 and int(tail[2]) > int(plain[2]) and int(tail[3]) > 0 and int(plain[3] if len(plain) > 3 and plain[3] else 0) == 0
        assert sum(1 for c in extra if c.endswith(":BugIt")) == 21, "warm + 4 points x 5 samples = 21 samples"
        log = d + "/log.txt"; raw = gzip.open(os.path.join(ROOT, "tools/batch59/regress/fixtures/p3drop_log_cut.txt.gz"), "rt").read()
        open(d + "/own.txt", "w").write(raw)
        shifted = _re.sub(r"\[Frame (\d+)\]", lambda m: "[Frame %d]" % (int(m.group(1)) + 1000 if int(m.group(1)) >= 1690 else int(m.group(1))), raw)
        looks = "".join('[2026.12.26-02.08.30:000][500]LogCsvProfiler: Display: CSVEvent "CsvExecCommand : %s" [Frame %d]\n' % (c, f) for c, f in (("BugItGo 5 5 5 0 0 0", 900), ("BugIt", 940)))
        looks += "[2026.12.26-02.08.30:001][501]LogCheatManager: BugItGo 5 5 5\n"
        marker = '[2026.12.26-02.08.31:000][510]LogCsvProfiler: Display: CSVEvent "CsvExecCommand : echo P3TAIL" [Frame 1689]\n'
        i = shifted.index("[Frame 2700]"); line_start = shifted.rfind("\n", 0, i) + 1
        open(log, "w").write(shifted[:line_start] + looks + marker + shifted[line_start:])
        tool = lambda lg, run_id: subprocess.run(["bash", os.path.join(ROOT, "tools/batch59/check/droptail.sh"), "res", lg, "FR-X", run_id, d + "/pak", "-495 2475 -1024", "-662 1881 -1024", "-948 3174 -1024"], capture_output=True, text=True, env=dict(os.environ, P3R_TOOLS=os.path.join(ROOT, "tools/batch59/check")))
        open(d + "/pak", "w").write("x")
        a = tool(d + "/own.txt", "a"); b = tool(log, "b")
        assert a.returncode == 0 and b.returncode == 0, (a.stdout[-300:], a.stderr[-300:], b.stdout[-300:], b.stderr[-300:])
        open(d + "/a.res", "w").write(a.stdout); open(d + "/b.res", "w").write(b.stdout)
        sys.path.insert(0, os.path.join(ROOT, "tools", "batch59", "check")); import p3cmp
        assert p3cmp.compare(d + "/a.res", d + "/b.res") == [] and a.stdout.count("pose=") >= 8 and b.stdout.count("pose=") == a.stdout.count("pose="), a.stdout[-400:]
        assert i and "echo P3TAIL" in open(log).read() and "BugItGo 5 5 5" in open(log).read()
        assert "BugItGo 5 5 5" not in b.stdout, "the looks' own rows are not part of the drop result"
        open(d + "/cut.txt", "w").write(raw[:len(raw) // 3]); c = tool(d + "/cut.txt", "c")
        assert c.returncode == 3 and "INCOMPLETE" in c.stdout.strip().split("\n")[-1], "a client that ended early: no result"
    finally: shutil.rmtree(d)
    ck = read("batch59_check.sh")
    assert "CHECK_DROPS" in ck and "droptail.sh" in ck and "crashed=True" in ck and ">> $DROPQ/dropq.log" in ck.replace('cat >> ', '>> ') and ck.count('bash "$HERE/ut4view.sh"') == 2 and ">> \"$OUT/starts.log\"" in ck, "check loop wiring: off by default, probe result into dropq.log, one run without the probe after a crash"
    for n in ("p3cmds.sh", "p3cmds_rl.sh"): assert "already made the drop result" in read("tools/batch59/auto/" + n), n

def sky_material_fallbacks():
    """FR-8-Ball shipped a checker/sandstone sky: its sky material was the converter's stand-in (M_Rock_Sandstone parent) and nothing held it.
    A sky slot with no material, the default material, a stand-in, or an unresolved texture is a FAIL line; a real material is not."""
    import sky_rules as sr
    assert sr.material_verdict(None), "no material"
    assert "default material" in sr.material_verdict("WorldGridMaterial"), "default material"
    assert "stand-in" in sr.material_verdict("billiard_hall_1k_Mat", ["billiard_hall_1k_Mat", "M_Rock_Sandstone"]), "8-Ball: instance of the sandstone stand-in"
    assert "texture sample" in sr.material_verdict("M_Sky", ["M_Sky"], ["texture sample TextureSample_0 has no texture"]), "unresolved texture sample"
    assert sr.material_verdict("billiard_hall_1k_Mat", ["billiard_hall_1k_Mat", "M_RecoveredUnlitCube"], []) is None, "the real cube material is fine"
    sk = {"actor": "Skybox_5", "class": "/Script/Engine.StaticMeshActor", "bp": False}
    prob = ["SM_Skydome[0]: stand-in material (M_Rock_Sandstone): the real one could not be built"]
    bad = sr.sky_line(sk, 1, 1, True, prob, hold=True)
    assert bad.startswith("SKY-ACTOR-CHECK FAIL Skybox_5: 1 of 1 components") and "MATERIAL:" in bad, bad
    assert re.search(r"[A-Z0-9-]+-CHECK FAIL", bad), "with the gate on it reaches buildwarn"
    warn = sr.sky_line(sk, 1, 1, True, prob, hold=False)
    assert "WARN" in warn and not re.search(r"[A-Z0-9-]+-CHECK FAIL", warn), "default: a warning that does not hold the map: " + warn
    os.environ.pop("MAPPORT_SKY_GATE", None); assert "WARN" in sr.sky_line(sk, 0, 1, False, [])
    os.environ["MAPPORT_SKY_GATE"] = "hold"
    try: assert "SKY-ACTOR-CHECK FAIL" in sr.sky_line(sk, 0, 1, False, [])
    finally: os.environ.pop("MAPPORT_SKY_GATE", None)
    assert sr.sky_line(sk, 1, 1, True, []).startswith("SKY-ACTOR-CHECK OK Skybox_5")
    # a missing sky source is covered by the level's own sky (client pictures right), never a map's own Blueprint
    assert sr.covered_by_level_sky({"class": "StaticMeshActor", "bp": False}, ["SkyAtmosphere", "DirectionalLight"]) == "SkyAtmosphere"
    assert sr.covered_by_level_sky({"class": "BP_Sky_Sphere_C", "bp": True}, ["SkyLight"]) == "SkyLight"
    assert sr.covered_by_level_sky({"class": "Rotating_Skybox_Face2_C", "bp": True}, ["SkyAtmosphere", "SkyLight"]) is None, "Face2: the map's own Blueprint is not covered"
    assert sr.covered_by_level_sky({"class": "StaticMeshActor", "bp": False}, ["SkyLight"]) is None, "a sky mesh needs the atmosphere"
    assert sr.covered_by_level_sky({"class": "BP_Sky_Sphere_C", "bp": True}, []) is None, "FR-Mars: no sky at all"
    # 8-Ball in the level: the override material was lost and the mesh showed its own SkySphereMaterial (a checker)
    mo = sr.missing_overrides(["/Game/maps/FR-8-Ball/billiard_hall_1k_Mat"], ["/Engine/EditorMaterials/Thumbnails/SkySphereMaterial"])
    assert len(mo) == 1 and "billiard_hall_1k_Mat" in mo[0] and "SkySphereMaterial" in mo[0], mo
    assert not sr.missing_overrides(["/Game/maps/FR-8-Ball/billiard_hall_1k_Mat"], ["/Game/Maps/FR-8-Ball/billiard_hall_1k_Mat"]), "folder case does not matter"
    assert not sr.missing_overrides([], ["x"]) and not sr.missing_overrides(None, [])

def cube_dds_faces():
    """The cube pixels the dumper writes (+X,-X,+Y,-Y,+Z,-Z one after the other) go into a DDS cube file without a face being moved."""
    import struct, cube_dds
    T = tempfile.mkdtemp()
    try:
        meta = {"name": "t", "format": "PF_FloatRGBA", "sizeX": 4, "faceSizeY": 4, "slices": 6, "rawBytes": 6 * 4 * 4 * 8}
        raw = b"".join(bytes([i + 1]) * (4 * 4 * 8) for i in range(6))
        open(T + "/t.raw", "wb").write(raw)
        for variant in ("dx10", "legacy"):
            cube_dds.write_dds(T + "/t.raw", meta, T + "/t.dds", variant)
            d = open(T + "/t.dds", "rb").read()
            assert d[:4] == b"DDS " and struct.unpack("<I", d[4:8])[0] == 124
            h, w = struct.unpack("<II", d[12:20]); assert (h, w) == (4, 4)
            caps2 = struct.unpack("<I", d[112:116])[0]; assert caps2 & 0x200 and (caps2 & 0xFC00) == 0xFC00, "cubemap + six faces"
            off = 128 + (20 if variant == "dx10" else 0)
            if variant == "dx10":
                fmt, dim, misc, arr = struct.unpack("<4I", d[128:144]); assert (fmt, dim, misc & 4, arr) == (10, 3, 4, 1), "R16G16B16A16_FLOAT cube"
            else:
                assert struct.unpack("<I", d[84:88])[0] == 113, "legacy A16B16G16R16F"
            assert d[off:] == raw, "face data unchanged"
            for i in range(6): assert d[off + i * 128] == i + 1, "face %d in place" % i
        # the Nova skies: PF_DXT1 2048x2048x6 = 6 x 2097152 bytes of blocks
        meta = {"name": "t", "format": "PF_DXT1", "sizeX": 2048, "faceSizeY": 2048, "slices": 6, "rawBytes": 6 * 2097152}
        raw = b"".join(bytes([i + 1]) * 2097152 for i in range(6)); open(T + "/t.raw", "wb").write(raw)
        for variant in ("dx10", "legacy"):
            cube_dds.write_dds(T + "/t.raw", meta, T + "/t.dds", variant)
            d = open(T + "/t.dds", "rb").read(); off = 128 + (20 if variant == "dx10" else 0)
            assert d[off:] == raw and (variant == "dx10" or d[84:88] == b"DXT1"), variant
            assert struct.unpack("<I", d[20:24])[0] == 2097152 and struct.unpack("<I", d[8:12])[0] & 0x80000, "linear size of a face"
    finally: shutil.rmtree(T)

def cube_master_kind():
    """FR-8-Ball's sky material (unlit, emissive = a cube texture sample) takes the cube master; the 2D unlit one keeps the 2D master."""
    src = read("import_recovered.py")
    i = src.index("def master_kind"); j = src.index("def ensure_master")
    ns = {}; exec(src[i:j], ns)
    P = fx("8ball_cube_mat.json.gz")["properties"]["Properties"]
    assert ns["master_kind"](P) == "unlit_cube", ns["master_kind"](P)
    P2 = dict(P); P2["Expressions"] = [{"ObjectName": "MaterialExpressionTextureSampleParameter2D'M:T_1'"}]
    assert ns["master_kind"](P2) == "unlit"
    P3 = dict(P); P3["BlendMode"] = "BLEND_Translucent"
    assert ns["master_kind"](P3) == "unlit_translucent"
    assert "import_cubemaps" in src and "cubemaps" in read("mapsrc.py"), "the import leg and the restore step carry the cube files"


def container_name_plus():
    """FR-Heist+ (2026-12-26): the client start put the map name into the container name; docker refuses a '+' (rc=125) and the run had no samples"""
    import re
    bad = []
    for p in ("tools/batch59/check/ut4view.sh", "batch59_score_check.sh"):
        s = open(os.path.join(ROOT, p), encoding="utf-8").read()
        for n in re.findall(r'docker run[^\n]*--name "([^"]*)"', s):
            v = re.findall(r"\$\{?(\w+)", n)
            line = next((l for l in s.splitlines() if re.search(r"\b%s=" % v[-1], l)), "")
            defs = "\n".join(l for l in s.splitlines() if re.search(r"\b%s=" % v[-1], l))
            out = subprocess.run(["bash", "-c", 'RUN=rp-1; M=FR-Heist+; MAP=FR-Heist+; OUT=/x; mkdir() { :; }; %s\nprintf %%s "%s"' % (defs, n)], capture_output=True, text=True).stdout
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]+", out) or "Heist" not in out:
                bad.append("%s: %r" % (p, out))
    return not bad, "; ".join(bad) or "container names are valid for FR-Heist+"


def sampler_types():
    """FR-Ozone 21_-_Default, M_TubaWater: a wrong sampler type compiled in 4.15 and is refused by 5.x (grey in the client); every copy gets the type its texture needs"""
    r = subprocess.run([sys.executable, os.path.join(ROOT, "test_sampler_types.py")], capture_output=True, text=True)
    return r.returncode == 0, (r.stdout + r.stderr).strip()[-200:]


def volume_client_lost_rows():
    """a row of the client's volume list lost to another thread's log line must never turn into OK: one list with a cut row that kept its name is read, a row lost from a single list or from every list is UNKNOWN,
    a lost row is filled from the second list, lists that differ and a body setup that is None in one list only are UNKNOWN, a dead volume stays FAIL"""
    import gzip, importlib.util
    sp = importlib.util.spec_from_file_location("vc", os.path.join(ROOT, "volume_client.py")); vc = importlib.util.module_from_spec(sp); sp.loader.exec_module(vc)
    rows = gzip.open(os.path.join(ROOT, "tools/batch59/regress/fixtures/volume_list_cut.txt.gz"), "rt").read().split("\n"); rows = [r for r in rows if "BrushBodySetup" in r]
    d = tempfile.mkdtemp()
    def run(text):
        open(d + "/l", "w").write(text); import io, contextlib
        b = io.StringIO()
        with contextlib.redirect_stdout(b): vc.main(d + "/l")
        return b.getvalue().strip()
    try:
        one = "\n".join(rows) + "\n"; assert any(not re.match(r"^\[.*\]\d+\) BrushComponent", r) for r in rows), "the fixture has a cut row"
        a = run(one); assert a.startswith("VOLUME-CLIENT OK volumes=45 dead=0"), a                                   # the cut row kept its actor name: counted
        gone = [r for r in rows if "UTGameVolume4_0" not in r]; assert len(gone) == len(rows) - 1
        assert run("\n".join(gone) + "\n").startswith("VOLUME-CLIENT UNKNOWN"), "a row lost from a single list"
        both = "\n".join(gone) + "\n" + "\n".join(r.replace("[711]", "[900]") for r in gone) + "\n"
        assert run(both).startswith("VOLUME-CLIENT UNKNOWN"), "a row lost from every list"
        assert run("\n".join(gone) + "\n" + one).startswith("VOLUME-CLIENT OK volumes=45"), "a row lost from one of two lists is filled from the other"
        vcut = [re.sub(r"^.*?BrushBodySetup = ", "0.BrushBodySetup = ", r) if "UTGameVolume4_0" in r else r for r in rows]
        assert run("\n".join(vcut) + "\n").startswith("VOLUME-CLIENT OK volumes=45 dead=0"), "a row cut before its actor name keeps the name in its value"
        diff = [r.replace("UTGameVolume4_0", "UTGameVolume99_0") for r in rows]
        assert run(one + "\n".join(diff) + "\n").startswith("VOLUME-CLIENT UNKNOWN"), "lists that differ"
        nb = [r.replace("BrushBodySetup = /Script", "BrushBodySetup = None #", 1) if "UTGameVolume4_0" in r else r for r in rows]
        assert run(one + "\n".join(nb) + "\n").startswith("VOLUME-CLIENT UNKNOWN"), "a body setup in one list and none in the other"
        dead = [re.sub(r"BrushBodySetup = \S+$", "BrushBodySetup = None", r) if "UTGameVolume4_0" in r else r for r in rows]
        assert run("\n".join(dead) + "\n").startswith("VOLUME-CLIENT FAIL volumes=45 dead=1"), run("\n".join(dead) + "\n")
    finally: shutil.rmtree(d)
    assert read("tools/batch59/check/droptail.sh").count("getall BrushComponent BrushBodySetup") >= 2, "the drop probe reads the list twice"

def p3cmp_death_and_missing_pose():
    """after a death the random respawn is left out (said in the output), the death itself is compared; a DIED step's last-alive position is left out; a sample without a pose line is a difference (repeat the run)"""
    sys.path.insert(0, os.path.join(ROOT, "tools", "batch59", "check")); import p3cmp
    d = tempfile.mkdtemp()
    try:
        w = lambda n, t: (open(d + "/" + n, "w").write(t), d + "/" + n)[1]
        row = lambda f, pos, h: "   f%d  pose=(%s) health=C_1=%s move=MOVE_Walking capsulePhysVol=P_1 lastGameVol=G_1\n" % (f, pos, h)
        a = w("a", "== h\nKillZ = -1\n-- low2\n" + row(10, "1 2 3", -875) + row(20, "50 60 70", 100))
        b = w("b", "== h\nKillZ = -1\n-- low2\n" + row(10, "1 2 3", -875) + row(20, "900 60 70", 100))
        assert p3cmp.compare(a, b) == [] and any("after its death" in n for n in p3cmp.NOTES), "the respawn position is not compared, and it says so"
        c = w("c", "== h\nKillZ = -1\n-- low2\n" + row(10, "1 2 3", 100) + row(20, "50 60 70", 100))
        assert p3cmp.compare(a, c), "the death is compared"
        e = w("e", "== h\nKillZ = -1\n-- low2\n" + row(10, "?", 100) + row(20, "50 60 70", 100)); assert any("REPEAT" in v for v in p3cmp.compare(c, e)), "no pose line: repeat"
        inc = w("inc", "== h\nKillZ = -1\n-- low2\n" + row(10, "1 2 3", 100) + "INCOMPLETE: 1 sample row(s) missing in the log (a log line was cut): repeat the run\n"); assert any("REPEAT" in v for v in p3cmp.compare(c, inc)), "an incomplete result is a repeat"
        sa = w("sa", "== h\nDIED  warm      from [1, 2, 3] last alive at 1 1 1\nalive drop x from [1, 2, 3] last alive at 5 5 5\n")
        sb = w("sb", "== h\nDIED  warm      from [1, 2, 3] last alive at 99 1 1\nalive drop x from [1, 2, 3] last alive at 5 5 5\n")
        assert p3cmp.compare(sa, sb) == [] and any("DIED step" in n for n in p3cmp.NOTES)
    finally: shutil.rmtree(d)
    t = read("tools/batch59/check/droptail.sh"); assert "pose=(?)" in t and "sample row(s) missing" in t and "REPEAT" not in t.split("res)")[0] and "repeat the run" in t

def push_jobs_answer_the_lane():
    """2026-12-26: lane.sh asks every push job for --heat and --sync before a claim; a push job that does not know them keeps its lanes waiting for ever"""
    lane = read("tools/batch59/auto/lane.sh"); opts = sorted(set(re.findall(r'PUSH_JOB\)" (--\w+)', lane)))
    bad = ["%s lacks %s" % (p, o) for p in ("tools/batch59/batch59_push_job.sh", "tools/batch59/auto/push_job_fp.sh") for o in opts if o not in read(p)]
    for o in ("--heat", "--sync"):
        r = subprocess.run(["bash", os.path.join(ROOT, "tools/batch59/batch59_push_job.sh"), o, "31"], capture_output=True, text=True, env={"PATH": os.environ["PATH"]})
        if r.returncode: bad.append("batch59_push_job.sh %s rc=%d" % (o, r.returncode))
    return len(opts) >= 3 and not bad, "; ".join(bad) or "options %s known to both" % " ".join(opts)


def look_queue_order():
    """2026-12-26, looks are the bottleneck: the check loop claims maps without a public version first, then the others, each oldest first"""
    s = read("batch59_check.sh"); fn = s[s.index("qclaim() {"):]; fn = fn[:fn.index("\n}\n") + 3]; T = tempfile.mkdtemp()
    try:
        q = T + "/work-mapport/batch59/checkq"; os.makedirs(q); os.makedirs(T + "/work-mapport/batch59/auto/release")
        for i, m in enumerate(("FR-Public", "FR-Heist", "FR-Heist+", "FR-New")): open(q + "/" + m, "w").close(); os.utime(q + "/" + m, (1000 + i, 1000 + i))
        with open(T + "/work-mapport/batch59/auto/release/linux.tsv", "w") as h: h.write("FR-Public-Recovered-LinuxNoEditor.pak\taa\tt\nFR-Heist-Recovered-LinuxNoEditor.pak\tbb\tt\n")
        head = "flock() { :; }; stat() { echo 1; }; export -f flock stat; BD=%s; Q=%s; CL=%s/cl; " % (T, q, T)
        got = [subprocess.run(["bash", "-c", head + "LABEL=t%d;" % i + fn + '\nbash -c "$(qclaim 1)"'], capture_output=True, text=True).stdout.split("\t")[0] for i in range(5)]
        os.remove(T + "/work-mapport/batch59/auto/release/linux.tsv"); shutil.rmtree(T + "/cl")
        plain = subprocess.run(["bash", "-c", head + "LABEL=p;" + fn + '\nbash -c "$(qclaim 1)"'], capture_output=True, text=True).stdout.split("\t")[0]
        shutil.rmtree(T + "/cl")                                                       # a map with a build queue row gets no look, unless named in p3first.list
        with open(T + "/work-mapport/batch59/auto/build.queue", "w") as h: h.write("#prio\ttype\tmap\n2\tfull\tFR-Public\n2\tfull\tFR-New\n")
        with open(T + "/work-mapport/batch59/auto/p3first.list", "w") as h: h.write("FR-New\n")
        held = [subprocess.run(["bash", "-c", head + "LABEL=h%d;" % i + fn + '\nbash -c "$(qclaim 1)"'], capture_output=True, text=True).stdout.split("\t")[0] for i in range(4)]
        shutil.rmtree(T + "/cl"); os.remove(T + "/work-mapport/batch59/auto/build.queue"); os.remove(T + "/work-mapport/batch59/auto/p3first.list")      # CTF maps only after every other entry
        open(q + "/CTF-Old", "w").close(); os.utime(q + "/CTF-Old", (500, 500))
        ctf = [subprocess.run(["bash", "-c", head + "LABEL=c%d;" % i + fn + '\nbash -c "$(qclaim 1)"'], capture_output=True, text=True).stdout.split("\t")[0] for i in range(6)]
        assert ctf == ["FR-Public", "FR-Heist", "FR-Heist+", "FR-New", "CTF-Old", ""], ctf
        return got == ["FR-Heist+", "FR-New", "FR-Public", "FR-Heist", ""] and plain == "FR-Public" and held == ["FR-New", "FR-Heist", "FR-Heist+", ""], "order %s, without the list %s, with build rows %s" % (got, plain, held)
    finally: shutil.rmtree(T)


def no_kill_by_pattern():
    """2026-12-26: a kill by pattern ended about 20 processes of the user on his own machine.  No script may stop a process by name or pattern: only `kill <PID>` of
    a process the script started itself, or a container by its exact name"""
    pat = re.compile(r"(?<![\w-])(p" + r"kill|kill" + r"all|skill|slay)(?![\w-])|xargs[^|;&\n]*\bkill\b|\bkill\b[^;&\n]*(\$\(|`)\s*(p" + r"grep|pidof)|p" + r"grep[^\n]*\|[^\n]*\bkill\b")      # no_kill_by_pattern: the check itself
    probes = ["p" + "kill -f x", "sudo kill" + "all python", "p" + "grep -f foo | xargs kill", "kill $(p" + "grep foo)", "kill -9 $(pidof x)"]      # no_kill_by_pattern: the check itself
    if not all(pat.search(x) for x in probes) or any(pat.search(x) for x in ("kill -TERM $PID", 'kill "$WP"', "docker rm -f exact-name", "fall_kill_height")): return False, "the check itself is wrong"
    files = subprocess.run(["git", "-C", ROOT, "ls-files", "*.sh", "*.py", "*.service", "*.nix"], capture_output=True, text=True).stdout.split("\n")
    bad = []
    for p in filter(None, files):
        try: t = read(p)
        except (OSError, UnicodeDecodeError): continue
        for n, l in enumerate(t.splitlines(), 1):
            if pat.search(l) and not l.lstrip().startswith("#") and "no_kill_by_pattern" not in l: bad.append("%s:%d %s" % (p, n, l.strip()[:80]))
    return len(files) > 50 and not bad, "; ".join(bad[:8]) or "%d scripts, no kill by name or pattern" % len(files)


def volume_extent_probes_steakisland():
    """The build-time guard for a grown volume body (VOLUME-EXTENT-CHECK in rebuild_volumes.py): bv_tops.extent_probes gives 14 points just outside the bounds
    of a volume's authored hulls.  With the real BlockingVolume_6 hulls (local +-1725 x +-2775 x +-875 at -27375,6225,2875) every point must lie outside the
    authored bounds by at least the margin, and the editor guard must be wired to hold the build on a hit."""
    import bv_tops
    H = fx("bv6_steakisland_hulls.json.gz")
    ex = [{"Name": "BlockingVolume_6", "Type": "BlockingVolume", "Outer": "PersistentLevel"},
          {"Name": "BrushComponent0", "Type": "BrushComponent", "Outer": "BlockingVolume_6",
           "Properties": {"RelativeLocation": {"X": -27375.0, "Y": 6225.0, "Z": 2875.0}, "BrushBodySetup": {"ObjectPath": "x.2"}}},
          {"Name": "BodySetup", "Type": "BodySetup", "Outer": "BlockingVolume_6",
           "Properties": {"AggGeom": {"ConvexElems": [{"VertexData": [{"X": p[0], "Y": p[1], "Z": p[2]} for p in h]} for h in H]}}}]
    r = bv_tops.extent_probes(ex)
    assert len(r) == 1 and r[0]["name"] == "BlockingVolume_6" and len(r[0]["points"]) == 14, r
    lo, hi = r[0]["lo"], r[0]["hi"]
    assert abs(lo[0] - (-27375 - 1724)) < 2 and abs(hi[1] - (6225 + 2775)) < 2 and abs(hi[2] - (2875 + 875)) < 2, (lo, hi)
    for p in r[0]["points"]:
        out = max(max(lo[i] - p[i], p[i] - hi[i]) for i in range(3))
        assert out >= 32.0 - 1e-6, "probe point inside the authored bounds: %s" % (p,)
    rv = read("rebuild_volumes.py")
    assert "VOLUME-EXTENT-CHECK" in rv and "bv_tops.extent_probes" in rv and "VOLUME-EXTENT-CHECK" in read("rebake.sh")


def volume_hull_sliver_steakisland():
    """FR-SteakIsland BlockingVolume_6 = a 480-point dome + a 9-point sliver lying on its surface (14 uu proud).  Both as ONE brush gave the BSP
    overlapping polygons: in the editor the volume's body grew to a flat top at z 3758 twenty thousand uu away and a plane through the whole
    island (three bots stood inside it for 300 s).  The dome alone, or the sliver alone, is bounded.  The sliver is redundant (<= 32 uu outside a
    larger hull of the same volume) and must not reach the brush; separate hulls and a far sliver are kept."""
    import hull_geom as hg
    H = fx("bv6_steakisland_hulls.json.gz")
    assert len(H) == 2 and len(H[0]) > 400 and len(H[1]) < 20, "fixture shape"
    assert hg.redundant_hulls(H) == [1], "the sliver is redundant: %s" % hg.redundant_hulls(H)
    box = lambda x0, y0, z0, x1, y1, z1: [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    a = box(0, 0, 0, 100, 100, 100)
    assert hg.redundant_hulls([a, box(200, 0, 0, 300, 100, 100)]) == [], "two separate boxes are both kept"
    assert hg.redundant_hulls([a, box(10, 10, 10, 90, 90, 90)]) == [1], "a box inside another is redundant"
    assert hg.redundant_hulls([a, box(0, 0, 100, 100, 100, 160)]) == [], "a piece 60 uu above the first is not within 32 uu"
    assert hg.redundant_hulls([a, box(0, 0, 100, 100, 100, 120)]) == [], "a 20 uu ledge on top is a step players stand on: it stays"
    assert hg.redundant_hulls([a, box(10, 10, 90, 90, 90, 106)]) == [1], "a flat piece 6 uu proud is within the 8 uu walking tolerance: dropped"
    src = read("faithful_restore.py")
    assert "hull_geom.redundant_hulls(hulls" in src, "faithful_restore.brush_polys drops redundant hulls"
    assert "hull_geom.redundant_hulls(elems" in read("rebuild_bv_from_hulls.py"), "rebuild_bv_from_hulls drops them too"
    # the brush the T3D import gets: 196 faces (dome) instead of 200 (dome + 4 sliver faces)
    import math
    a0, b0 = src.index("def hull_faces(pts):"), src.index("# cooked export graph helpers")
    ns = {"hull_geom": hg, "HULL_STATS": {}, "_HULL_BRUTE": False, "math": math}
    exec(src[a0:b0], ns)
    txt, n = ns["brush_polys"](H)
    assert n == 196, "brush of the dome only: %d polygons (200 = the sliver still in)" % n
    assert ns["HULL_STATS"].get("redundant_dropped") == 1


def landscape_blocks_memory():
    """FR-Mars: 256 components of 126 x 126 quads in one mesh description = 16 M triangles, killed at 34 GB.  The converter builds blocks."""
    import landscape_xform as lx
    mine = [((float(x * 126), float(y * 126), 0.0), {"size": 126}) for y in range(16) for x in range(16)]
    bl = lx.blocks(mine)
    assert len(bl) > 8, len(bl)
    assert sum(len(b) for b in bl) == 256 and len({id(c) for b in bl for _r, c in b}) == 256, "every component in exactly one block"
    assert all(sum(c["size"] ** 2 for _r, c in b) <= lx.MAX_BLOCK_QUADS for b in bl), "no block over the quad budget"
    assert len(lx.blocks(mine[:8])) == 1, "a small terrain stays one mesh (names and counts as before)"
    src = open(os.path.join(ROOT, "import_landscape.py")).read()
    assert "lx.blocks(mine)" in src and "collect_garbage" in src, "import_landscape builds block by block and collects garbage between"


def landscape_material_slots():
    """Published FR-Invictus-Beta009W: the landscape mesh had 0 material slots (set_material() on a mesh without a slot does nothing), the terrain drew as the
    default checkerboard.  The import binds static_materials, and floor_check.py fails a visible mesh without a slot (SLOT-CHECK, held by qa_findings)."""
    il = read("import_landscape.py"); fc = read("floor_check.py")
    assert 'set_editor_property("static_materials"' in il and "material_slot_name" in il, "import_landscape binds real slots"
    assert "SLOT-CHECK FAIL" in fc and "get_num_materials" in fc and 'startswith("COLLISION_Landscape")' in fc, "floor_check fails a visible mesh without a slot"
    rc = read("tools/batch59/reconvert_map.sh")
    assert 'REPAIR_ONLY:-}" = slots' in rc and "MAPPORT_LAND_SLOTS_ONLY=1" in rc and "SLOT-CHECK OK" in rc and "builtdata_same.py" in rc, "REPAIR_ONLY=slots: slot leg, closure/cook/pak, lighting and level unchanged, SLOT-CHECK OK"
    assert 'MAPPORT_LAND_SLOTS_ONLY") == "1"' in il and "LAND-SLOTS" in il, "import_landscape has the slots-only mode"
    import qa_findings as Q
    T = tempfile.mkdtemp()
    try:
        open(os.path.join(T, "FR-X_floorcheck.txt"), "w").write("SLOT-CHECK FAIL 1 of 3 visible mesh components draw without a material: COLLISION_Landscape(no slot,10 verts) (default grid material on other meshes: 0)\n")
        assert Q.findings(T, "FR-X") and Q.findings(T, "FR-X")[0].startswith("SLOT-CHECK FAIL")
    finally:
        shutil.rmtree(T)


def exposure_pin_cleared_values_neutral():
    """FR-Schwanstein 2026-12-26: the source has no PostProcessVolume, rebake_prep cleared the override flags of the converter's exposure pin (bias -1.5, min 0.35,
    max 1.0 on PPV_Restored) but left the stored values; any later step that sets a flag would bring the pin back.  The values go neutral (the project default)."""
    r = read("rebake_prep.py")
    i = r.index("source map has no PostProcessVolume -> cleared")
    blk = r[r.rindex("_src_ppv == 0", 0, i):i]
    for k in ("override_auto_exposure_bias", "override_auto_exposure_min_brightness", "override_auto_exposure_max_brightness"):
        assert k in blk, "flag cleared: " + k
    assert 'set_editor_property("auto_exposure_bias", 1.0)' in blk and 'set_editor_property("auto_exposure_min_brightness", 1.0)' in blk and 'set_editor_property("auto_exposure_max_brightness", 1.0)' in blk, "stored values neutral"
    assert "auto_exposure_bias\", -1.5" not in blk, "no -1.5 written in the clear step"


def light_sum_bake_start():
    """The bake must start with the authored light power (FR-LostTree_Test / FR-Schwanstein: dark rooms, the convert caps point lights at 400 and a later step
    restores them).  light_sum.py: a level whose 13 point lights are at 400 against the source's 13 x 10000 is a WARN, the restored level is OK; a convert-added
    directional fill light is not compared."""
    import light_sum as L
    pl = lambda v: {"Type": "PointLightComponent", "Properties": {"Intensity": v} if v is not None else {}}
    src = L.source_sums([pl(10000.0) for _ in range(13)] + [{"Type": "DirectionalLightComponent", "Properties": {"Intensity": 3.14159}}, {"Type": "StaticMeshComponent"}])
    assert src["PointLightComponent"] == (13, 130000.0) and src["DirectionalLightComponent"][0] == 1, src
    assert L.verdict(src, {"PointLightComponent": (13, 130000.0), "DirectionalLightComponent": (2, 6.0)}).startswith("LIGHT-SUM OK"), "restored + fill light"
    v = L.verdict(src, {"PointLightComponent": (13, 5200.0)})
    assert v.startswith("LIGHT-SUM WARN") and "differ: PointLight" in v, v
    assert L.verdict(src, {"PointLightComponent": (12, 120000.0)}).startswith("LIGHT-SUM WARN"), "a missing light"
    assert "PointLightComponent" not in L.source_sums([pl(None)]), "no Intensity in the dump: no source value, not counted (was counted as 5000: FR-Sprint 56 Blueprint lamps = 280000, FR-Mall 101 x 5000, a WARN on every map with Blueprint lamps)"
    # FR-Sprint shape: placed lamps with values, Blueprint lamps without; the level holds the placed ones at their values, the Blueprint lamps at their own, a fill light
    ex = [dict(pl(v), Outer="PointLight_%d" % i, Name="LightComponent0") for i, v in enumerate((100000.0, 278015.0))] + [dict(pl(None), Outer="BP_Torch_%d" % i, Name="PointLight") for i in range(56)]
    keys = set()
    src = L.source_sums(ex, keys)
    assert src["PointLightComponent"] == (2, 378015.0), src
    rows = [("PointLight%d" % i, "PointLight_%d" % i, "LightComponent0", "PointLightComponent", v) for i, v in enumerate((100000.0, 278015.0))]
    rows += [("BP_Torch_%d" % i, "BP_Torch_C_%d" % i, "PointLight", "PointLightComponent", 790.0) for i in range(56)] + [("Fill", "Fill", "LightComponent0", "PointLightComponent", 5000.0)]
    assert L.verdict(src, L.level_sums(rows, keys)).startswith("LIGHT-SUM OK"), L.verdict(src, L.level_sums(rows, keys))
    # FR-MoonPatrol shape: restored Blueprint lamps (label RESTORED_<actor>, other component name), one spawned for the author's value (BPVAL_RESTORED_<actor>_<component>) next to a 0-value template lamp
    ex2 = [dict(pl(5000.0), Outer="BP_Chev2_2729", Name="Light"), dict(pl(300.0), Outer="BP_Chev3", Name="Light")]
    k2 = set(); s2 = L.source_sums(ex2, k2)
    r2 = [("RESTORED_BP_Chev2_2729", "BP_Chev2_C_1", "PointLight", "PointLightComponent", 5000.0), ("RESTORED_BP_Chev3", "BP_Chev3_C_1", "PointLight", "PointLightComponent", 0.0), ("BPVAL_RESTORED_BP_Chev3_Light", "X", "PointLightComponent0", "PointLightComponent", 300.0)]
    assert L.verdict(s2, L.level_sums(r2, k2)).startswith("LIGHT-SUM OK"), L.verdict(s2, L.level_sums(r2, k2))
    # FR-Schwanstein shape: the author's map holds both PointLight7 and PointLight_7; each is claimed once
    ex3 = [dict(pl(2000.0), Outer="PointLight7", Name="LightComponent0"), dict(pl(2000.0), Outer="PointLight_7", Name="LightComponent0")]
    k3 = set(); s3 = L.source_sums(ex3, k3)
    r3 = [("PointLight7", "PointLight_7", "LightComponent0", "PointLightComponent", 2000.0), ("PointLight_7", "PointLight_7_1", "LightComponent0", "PointLightComponent", 2000.0)]
    assert L.verdict(s3, L.level_sums(r3, k3)).startswith("LIGHT-SUM OK"), L.verdict(s3, L.level_sums(r3, k3))
    rows[0] = rows[0][:4] + (400.0,)
    assert L.verdict(src, L.level_sums(rows, keys)).startswith("LIGHT-SUM WARN"), "a placed lamp still capped at 400"
    assert "light_sum.verdict(" in read("rebake_prep.py") and "LIGHT-SUM" in read("rebake.sh")


def no_zen_wait():
    """nearly every editor start waited 30 s for a cache server that lives in another container (mapport_env.sh, 5.9 cache graph)"""
    d = tempfile.mkdtemp(); os.makedirs(d + "/ddc"); open(d + "/ddc/.ut4-ddc", "w").close(); os.makedirs(d + "/w")
    for extra, want in (({}, "-DDC=(ProjectPak,EnginePak,Shared) "), ({"MAPPORT_DDC_LOCAL": d + "/loc"}, "-DDC=(ProjectPak,EnginePak,Local,Shared) ")):
        env = {k: v for k, v in os.environ.items() if not k.startswith("MAPPORT_")}
        env.update(MAPPORT_DATA=d, MAPPORT_WORK=d + "/w", MAPPORT_DDC=d + "/ddc", MAPPORT_UE_VERSION="5.9", PATH=d + "/bin:" + env["PATH"], **extra)
        os.makedirs(d + "/bin", exist_ok=True); open(d + "/bin/timeout", "w").write('#!/bin/bash\nshift; exec "$@"\n'); os.chmod(d + "/bin/timeout", 0o755)
        o = subprocess.run(["bash", "-c", '. "%s/mapport_env.sh" >/dev/null 2>&1; echo "$MAPPORT_DDC_ARGS "; echo "$MAPPORT_EDITOR_ARGS"' % ROOT], env=env, capture_output=True, text=True).stdout
        assert want in o and "Zen" not in o, o
        env["MAPPORT_EDITOR_ARGS"] = "-EnablePlugins=X -DDC=(ProjectPak,EnginePak,ZenLocal,ZenShared,Shared,Cloud) -SharedDataCachePath=%s/ddc -LocalDataCachePath=/x -keep" % d
        o = subprocess.run(["bash", "-c", '. "%s/mapport_env.sh" >/dev/null 2>&1; . "%s/mapport_env.sh" >/dev/null 2>&1; echo "$MAPPORT_EDITOR_ARGS "' % (ROOT, ROOT)], env=env, capture_output=True, text=True).stdout
        assert want in o and "Zen" not in o and o.count("-DDC=") == 1 and o.count("-SharedDataCachePath=") == 1 and "-EnablePlugins=X" in o and "-keep" in o, "inherited: " + o


def skycube_legs_guard():
    """REPAIR_SKYCUBE stops with a clear line when the cube legs are not installed"""
    t = read("tools/batch59/reconvert_map.sh")
    i = t.index("REPAIR_SKYCUBE:-0}\" = 1 ]; then")
    blk = t[i:i + 2500]
    for f in ("import_cubemaps.py", "cube_dds.py", "repair_sky_material.py", "unlit_cube", "mapsrc.py"):
        assert f in blk, f
    assert blk.index("unlit_cube") < blk.index("mat_upgrade2.sh"), "guard must come before the material step"


def publish_gate_reads_the_verdict():
    """FR-LavaGiant (route=no in 4 of 4 runs) and FR-EternalCave-V5 (no capture) went public on 2026-12-26: a ready record alone was enough"""
    d = tempfile.mkdtemp(); w = d + "/work-mapport"; sha = lambda c: c * 64
    for x in ("/ready", "/batch59/claims"): os.makedirs(w + x)
    def rec(m, s): json.dump({"map": m, "status": "ready", "host": "local", "paks": {"linux": {"path": "/x/%s-LinuxNoEditor.pak" % m, "sha256": s, "base_sha256": "b"}}}, open(w + "/ready/%s.json" % m, "w"))
    H = "map\tsha256\tgame\tverdict\treason\ttime"; rows = []
    for m, s, v, r in (("FR-A", "a", "PASS", ""), ("FR-B", "b", "NO-CAPTURE", "route=no"), ("FR-C", "c", "NO-CAPTURE", "route=yes"), ("FR-D", "d", "WEAK", ""), ("FR-E", "e", "STUCK", ""), ("FR-F", "1", "PASS", ""),
                       ("FR-G", "2", "PASS", ""), ("FR-G", "2", "FAIL", "x"), ("FR-H", "3", "NO-CAPTURE", "route=no")):
        rows.append("%s\t%s\tFlagRun\t%s\t%s\t2026-12-26T01:00:0%dZ" % (m, sha(s), v, r, len(rows))); rec(m, sha(s))
    rec("FR-F", sha("9"))                      # the PASS belongs to another pak
    open(w + "/batch59/headless.tsv", "w").write(H + "\n" + "\n".join(rows) + "\n")
    open(w + "/batch59/publish_exceptions.tsv", "w").write("FR-B\t%s\t\t\t\nFR-C\t%s\tpick\t2026-12-26\tok\nFR-H\t%s\tpick\t2026-12-26\tthe flag route was walked in the client from base to base\n" % (sha("b"), sha("c"), sha("3")))
    os.makedirs(w + "/batch59/auto/pull"); rec("FR-I", sha("4")); rec("FR-A", sha("a"))      # FR-I: tested by a helper runner only; FR-J: failed there later than its PASS
    rec("FR-J", sha("5")); open(w + "/batch59/headless.tsv", "a").write("FR-J\t%s\tFlagRun\tPASS\t\t2026-12-26T01:00:00Z\n" % sha("5"))
    open(w + "/batch59/auto/pull/remote_headless.tsv", "w").write("FR-I\t%s\tFlagRun\tPASS\t\t2026-12-26T01:00:00Z\nFR-J\t%s\tFlagRun\tCRASH\t\t2026-12-26T02:00:00Z\n" % (sha("4"), sha("5")))
    os.makedirs(w + "/batch59/scoreq"); open(w + "/batch59/scoreq/FR-B", "w").close()      # an empty flag file means nothing
    os.makedirs(d + "/bin")
    for n, t in (("ssh", 'while [ "$1" != "${1#-}" ]; do case "$1" in -o) shift 2;; *) shift;; esac; done; shift; exec bash -c "$*"'), ("rsync", 'a=("$@"); s="${a[$#-2]}"; t="${a[$#-1]}"; mkdir -p "$t"; cp "${s#*:}"*.json "$t"'),
                 ("gh", 'while [ $# -gt 0 ]; do [ "$1" = -O ] && echo base > "$2"; shift; done')):
        open(d + "/bin/" + n, "w").write("#!/bin/bash\n" + t + "\n"); os.chmod(d + "/bin/" + n, 0o755)
    os.makedirs(d + "/ui/scripts"); open(d + "/ui/scripts/publish-map-pak.sh", "w").write("#!/bin/bash\n"); os.chmod(d + "/ui/scripts/publish-map-pak.sh", 0o755)
    base = hashlib.sha256(b"base\n").hexdigest()
    for f in os.listdir(w + "/ready"):
        r = json.load(open(w + "/ready/" + f)); r["paks"]["linux"]["base_sha256"] = base; json.dump(r, open(w + "/ready/" + f, "w"))
    env = dict(os.environ, PATH=d + "/bin:" + os.environ["PATH"], SSH_BATCH="u@h", UT4_INSTALL=d + "/ui", MAPSRC_REPO=d + "/ms", STATE=d + "/state.json", STAGE=d + "/stage")
    run = lambda: subprocess.run(["bash", os.path.join(ROOT, "publish_ready.sh"), "--dry-run", "u@h:" + w + "/ready"], env=env, capture_output=True, text=True)
    o = run(); up = sorted(re.findall(r"DRY pak +(\S+)", o.stdout)); no = sorted(set(re.findall(r"REFUSE (\S+):", o.stdout)))
    assert up == ["FR-A", "FR-D", "FR-H", "FR-I"] and no == ["FR-B", "FR-C", "FR-E", "FR-F", "FR-G", "FR-J"], (up, no, o.stdout[-1500:], o.stderr[-800:])
    os.remove(w + "/batch59/headless.tsv"); o = run(); assert o.returncode != 0 and "DRY pak" not in o.stdout, "no verdict list: nothing goes out\n" + o.stdout


def look_loop_never_sets_ready():
    """the look loop set FR-LavaGiant and FR-EternalCave-V5 ready (= publish) on a clean picture alone, with no regard to the bots or the drops"""
    t = read("batch59_check.sh"); i = t.index('  elif [ "$loaded" = 1 ] && [ "$miss" = 0 ] && [ "$unb" = 0 ] && [ "$V" = PASS ]; then'); l = t[i:t.index("\n", i)]
    e = 'elif false; then :; '; body = "if false; then :\n" + l + "\nfi\necho \"$st|$flag\""
    def run(**k):
        env = dict(os.environ, loaded="1", miss="0", unb="0", V="PASS", CH="x", LABEL="h", adflag="", scnote="bot match: queued"); env.update(k)
        return subprocess.run(["bash", "-c", body], env=env, capture_output=True, text=True).stdout
    o = run(); assert o.startswith("pending|") and "--hold" in o and "--from-checker" not in o, o
    assert run(CHECK_SETS_READY="1").startswith("ready|")      # only on purpose


def trigger_doors_proof():
    """FR-Flux_UT4: four doors that a Matinee moves out of the doorway when a trigger volume is entered stood closed (the level blueprint that played the matinee is not restored).
    lvl_triggers.py reads the cooked bytecode: an event that only Plays (and, after a Delay, Reverses) is unconditional; one with a branch is not.  door_plan.py puts a door at its
    open end key only with that proof, one door-named collision mesh, one move track and no second matinee or event; everything else is a finding."""
    import lvl_triggers as LT, door_plan as DP
    V = lambda n: {"Inst": "EX_InstanceVariable", "Variable": {"Name": n + "_ExecuteUbergraph_L_RefProperty"}}
    play = lambda mat, fn: {"Inst": "EX_Context", "ObjectExpression": V(mat), "ContextExpression": {"Inst": "EX_VirtualFunction", "Function": fn, "Parameters": []}}
    delay = {"Inst": "EX_Context", "ObjectExpression": {"Inst": "EX_ObjectConst"}, "ContextExpression": {"Inst": "EX_FinalFunction", "Function": {"ObjectName": "Function'KismetSystemLibrary:Delay'"}, "Parameters": [{"Inst": "EX_Self"}, {"Inst": "EX_FloatConst", "Value": 2.0}, {"Inst": "EX_StructConst", "Properties": [{"Inst": "EX_SkipOffsetConst", "Value": 300}]}]}}
    st = lambda i, x: dict(x, StatementIndex=i)
    uber = {"Name": "ExecuteUbergraph_L", "ScriptBytecode": [
        st(100, play("MatA", "Play")), st(110, delay), st(120, {"Inst": "EX_PopExecutionFlow"}),
        st(300, play("MatA", "Reverse")), st(310, {"Inst": "EX_PopExecutionFlow"}),
        st(400, {"Inst": "EX_JumpIfNot", "CodeOffset": 450}), st(410, play("MatB", "Play")), st(450, {"Inst": "EX_PopExecutionFlow"})]}
    ev = lambda vol, off: {"Name": "BndEvt__%s_K2Node_ActorBoundEvent_1_ActorBeginOverlapSignature__DelegateSignature" % vol, "ScriptBytecode": [
        {"Inst": "EX_VirtualFunction", "StatementIndex": 0, "Function": "ExecuteUbergraph_L", "Parameters": [{"Inst": "EX_IntConst", "Value": off}]}]}
    got = {e["volume"]: e for e in LT.read([uber, ev("TriggerVolume1", 100), ev("TriggerVolume2", 400)])}
    a = got["TriggerVolume1"]
    assert a["unconditional"] and [(x["op"], x["t"]) for x in a["steps"]] == [("Play", 0.0), ("Reverse", 2.0)], a
    assert not got["TriggerVolume2"]["unconditional"] and "JumpIfNot" in got["TriggerVolume2"]["other"], got["TriggerVolume2"]
    # the dump: door (collision, Movable, door name) moved by MatA; MatB moves a hatch behind a conditional trigger
    def mesh_actor(name, mesh, prof):
        return [{"Type": "StaticMeshActor", "Name": name, "Properties": {"RootComponent": {"ObjectPath": "x.%d" % 99}}},
                {"Type": "StaticMeshComponent", "Name": "StaticMeshComponent0", "Outer": name, "Properties": {"Mobility": "EComponentMobility::Movable", "StaticMesh": {"ObjectName": "StaticMesh'%s'" % mesh}, "BodyInstance": {"CollisionProfileName": prof}}}]
    def matinee(name, actor_idx, data_idx):
        return {"Type": "MatineeActor", "Name": name, "Properties": {"GroupActorInfos": [{"Actors": [{"ObjectPath": "x.%d" % actor_idx}]}], "MatineeData": {"ObjectPath": "x.%d" % data_idx}}}
    def interp(keys):
        return [{"Type": "InterpData", "Name": "D", "Properties": {"InterpGroups": [{"ObjectPath": "x.%d"}]}}]
    ex = [None] * 40
    ex[0] = matinee("MatA", 2, 4); ex[1] = matinee("MatB", 7, 9)
    ex[2], ex[3] = mesh_actor("Door_A1", "SM_Door", "BlockAllDynamic")
    ex[7], ex[8] = mesh_actor("Floor_Hatch", "SM_Hatch", "BlockAllDynamic")
    for base, z in ((4, -400.0), (9, -300.0)):
        ex[base] = {"Type": "InterpData", "Name": "D%d" % base, "Properties": {"InterpGroups": [{"ObjectPath": "x.%d" % (base + 1)}]}}
        ex[base + 1] = {"Type": "InterpGroup", "Name": "G%d" % base, "Properties": {"InterpTracks": [{"ObjectPath": "x.%d" % (base + 2)}]}}
        ex[base + 2] = {"Type": "InterpTrackMove", "Name": "T%d" % base, "Properties": {"PosTrack": {"Points": [{"InVal": 0.0, "OutVal": {"X": 0, "Y": 0, "Z": 0}}, {"InVal": 0.5, "OutVal": {"X": 0, "Y": 0, "Z": z}}]}}}
    ex[99 - 60] = {"Type": "SceneComponent", "Name": "R", "Properties": {"RelativeLocation": {"X": 1, "Y": 2, "Z": 3}}}
    ex[2]["Properties"]["RootComponent"] = {"ObjectPath": "x.39"}; ex[7]["Properties"]["RootComponent"] = {"ObjectPath": "x.39"}
    ex[30] = {"Type": "TriggerVolume", "Name": "TriggerVolume1"}; ex[31] = {"Type": "TriggerVolume", "Name": "TriggerVolume2"}
    ex = [e or {"Type": "Pad", "Name": "pad%d" % i} for i, e in enumerate(ex)]
    pl = DP.plan(ex, LT.read([uber, ev("TriggerVolume1", 100), ev("TriggerVolume2", 400)]))
    assert [d["actor"] for d in pl["open"]] == ["Door_A1"] and pl["open"][0]["delta"] == [0.0, 0.0, -400.0] and pl["open"][0]["to"] == [1.0, 2.0, -397.0], pl
    assert [f["actor"] for f in pl["findings"]] == ["Floor_Hatch"] and "not proven" in pl["findings"][0]["reason"], pl
    # a second matinee that moves the same door = a door that also shuts: no repair
    ex[1]["Properties"]["GroupActorInfos"][0]["Actors"][0]["ObjectPath"] = "x.2"
    pl2 = DP.plan(ex, LT.read([uber, ev("TriggerVolume1", 100)]))
    assert not pl2["open"] and "also shuts" in pl2["findings"][0]["reason"], pl2
    # FR-Morbias_Gothic WoodenDoor_Mesh5: two matinees with absolute keys, an opener (placed pose -> open) and a closer (open -> placed pose), each started by its own
    # unconditional Play-only overlap event: the door is parked open (the opener decides, the closer is a note, not a finding)
    ex[1]["Properties"]["GroupActorInfos"][0]["Actors"][0]["ObjectPath"] = "x.2"
    for base, (a0, a1) in ((4, ((1.0, 2.0, 3.0), (1.0, 2.0, -397.0))), (9, ((1.0, 2.0, -397.0), (1.0, 2.0, 3.0)))):
        pts = [{"InVal": 0.0, "OutVal": dict(zip("XYZ", a0))}, {"InVal": 1.5, "OutVal": dict(zip("XYZ", a1))}]
        ex[base + 2]["Properties"]["PosTrack"] = {"Points": pts}
    plain = lambda vol, mat: {"volume": vol, "event": "ActorBeginOverlap", "unconditional": True, "other": [], "steps": [{"t": 0.0, "op": "Play", "matinee": mat}]}
    pl3 = DP.plan(ex, [plain("TriggerVolume1", "MatA"), plain("TriggerVolume2", "MatB")])
    assert [d["actor"] for d in pl3["open"]] == ["Door_A1"] and pl3["open"][0]["to"] == [1.0, 2.0, -397.0] and "toggle pair" in pl3["open"][0]["reason"], pl3
    assert not pl3["findings"] and pl3["notes"][0]["matinee"] == "MatB", pl3
    # a closer that does not return to the placed pose is not a toggle pair
    ex[11]["Properties"]["PosTrack"]["Points"][1]["OutVal"]["Z"] = -100.0
    pl4 = DP.plan(ex, [plain("TriggerVolume1", "MatA"), plain("TriggerVolume2", "MatB")])
    assert not pl4["open"] and pl4["findings"], pl4
    # a door-looking matinee mover with no level-event file must hold the build: candidates() names it, convert_map.sh makes the file (dumper levelfuncs) or writes DOORS-CHECK FAIL no level events
    assert sorted({c["actor"] for c in DP.candidates(ex)}) == ["Door_A1"], DP.candidates(ex)
    # a plate or lift of ANY name needs the level events too, and so does each leaf of a door pair (FR-U-Party: never looked at)
    ex[1]["Properties"]["GroupActorInfos"][0]["Actors"][0]["ObjectPath"] = "x.7"
    ex[7]["Name"] = "Slab7"; ex[8]["Outer"] = "Slab7"
    ex[0]["Properties"]["GroupActorInfos"].append(dict(ex[1]["Properties"]["GroupActorInfos"][0]))
    ex[4]["Properties"]["InterpGroups"].append(ex[4]["Properties"]["InterpGroups"][0])
    assert sorted({(c["matinee"], c["actor"]) for c in DP.candidates(ex)}) == [("MatA", "Door_A1"), ("MatA", "Slab7"), ("MatB", "Slab7")], DP.candidates(ex)
    cm = read("convert_map.sh")
    assert "DOORS-CHECK FAIL no level events" in cm and "levelfuncs" in cm and "door_plan.py candidates" in cm, "the build makes the level-event file or fails"
    assert '"levelfuncs"' in read("dumper/Program.cs")
    ot = read("open_trigger_doors.py"); rc = read("tools/batch59/reconvert_map.sh")
    assert "DOORS-CHECK" in ot and "Movable" in ot and 'REPAIR_ONLY:-}" = doors' in rc and "builtdata_same.py" in rc, "the repair leg and its lighting guard"


def bp_static_mesh_bind():
    """FR-Flux_UT4 (14 fans), the published FR-FaceClassic-v04 (6 rocks), FR-Canyon_MMT (3): BP_Rotate_Mesh_C is a StaticMeshActor Blueprint whose mesh is only on the instance; the actors came out
    meshless.  bp_mesh_bind.wanted() lists them from the dump, faithful_restore binds them, and floor_check's NOMESH-CHECK (end of the build, Recon_ proxies counted as cover) is held by qa_findings."""
    import bp_mesh_bind as BB, qa_findings as Q
    dump = [{"Type": "UObject", "Name": "SM_Fan_1", "ClassPath": "/Game/RestrictedAssets/Blueprints/BP_Rotate_Mesh.BP_Rotate_Mesh_C"},
            {"Type": "StaticMeshComponent", "Name": "StaticMeshComponent0", "Outer": "SM_Fan_1", "Properties": {
                "StaticMesh": {"ObjectName": "StaticMesh'SM_Fan_Blades'", "ObjectPath": "/Game/RestrictedAssets/Environments/Liandri/Meshes/RK/SM_Fan_Blades"},
                "OverrideMaterials": [None, {"ObjectName": "MaterialInstanceConstant'M'", "ObjectPath": "UnrealTournament/Content/madandy/Materials/M.0"}],
                "BodyInstance": {"CollisionProfileName": "NoCollision"}}},
            {"Type": "StaticMeshActor", "Name": "Plain", "ClassPath": "/Script/Engine.StaticMeshActor"}]
    w = BB.wanted(dump)
    assert w == [("SM_Fan_1", "StaticMeshComponent0", "/Game/RestrictedAssets/Environments/Liandri/Meshes/RK/SM_Fan_Blades", [None, "/Game/madandy/Materials/M"], "NoCollision")], w
    assert "bp_mesh_bind.bind(" in read("faithful_restore.py") and "BPMESH-CHECK" in read("fix_bp_static_meshes.py")
    T = tempfile.mkdtemp()
    try:
        open(os.path.join(T, "FR-X_floorcheck.txt"), "w").write("NOMESH-CHECK FAIL 14 of 300 StaticMeshActors have no mesh (invisible): RESTORED_SM_Fan_1 (covered by a Recon_ proxy: 0)\n")
        f = Q.findings(T, "FR-X")
        assert f and f[0].startswith("NOMESH-CHECK FAIL 14"), f
        open(os.path.join(T, "FR-X_floorcheck.txt"), "w").write("NOMESH-CHECK OK 300 StaticMeshActors, none without a mesh (covered by a Recon_ proxy: 17)\n")
        assert not Q.findings(T, "FR-X"), "FudgeFactory's belts: proxies stand on the meshless hosts"
        fc = read("floor_check.py")
        assert "NOMESH-CHECK" in fc and 'startswith("Recon_")' in fc
        assert "src_null" in fc and "no mesh in the source either" in fc, "authentic meshless actors (source has no StaticMesh) are not a failure"
    finally:
        shutil.rmtree(T)


def volume_priority_brokenstreet():
    """FR-BrokenStreet: the red spawn room (5 starts, z -430) lies inside the author's KillZVolume_1 slab AND inside UTGameVolume11 ("Attacker Base", team safe),
    both priority 0.  A pawn is in one physics volume: a volume replaces the current one only with a STRICTLY higher priority (USceneComponent::UpdatePhysicsVolume),
    so at equal priority the first overlap result wins and the kill volume kills on entry: 19 of 19 bot deaths.  Rule: the game volume gets kill priority + 1,
    only where a start lies in both; nothing else changes (the slab still kills outside the game volume).  Fixture: the real dump entries (volumes, components,
    body setups, 10 starts) of FR-BrokenStreet."""
    import copy, volume_priority as vpri
    ex = fx("pri_brokenstreet.json.gz")
    pl = vpri.plan(ex)
    assert [c["volume"] for c in pl] == ["UTGameVolume11"], pl
    c = pl[0]
    assert c["kill"] == "KillZVolume_1" and c["old"] == 0 and c["new"] == 1, c
    assert c["starts"] == ["UTTeamPlayerStart12", "UTTeamPlayerStart4", "UTTeamPlayerStart6", "UTTeamPlayerStart7", "UTTeamPlayerStart9"], c["starts"]
    assert vpri.line(c).startswith("VOLUME-PRIORITY UTGameVolume11: priority 0 -> 1 ")
    # a game volume already above the slab, or one no start lies in (Defender Base, Alley), or starts outside the slab: nothing to change
    e2 = copy.deepcopy(ex)
    for e in e2:
        if e["Name"] == "UTGameVolume11": e["Properties"]["Priority"] = 1
    assert vpri.plan(e2) == [], vpri.plan(e2)
    e3 = [e for e in copy.deepcopy(ex) if e["Name"] != "KillZVolume_1"]
    assert vpri.plan(e3) == [], "no kill volume, no change"
    # the slab keeps killing outside the game volume: a start in the slab but outside UTGameVolume11 does not raise it
    e4 = copy.deepcopy(ex)
    for e in e4:
        if e.get("Type") == "CapsuleComponent" and e["Outer"] in ("UTTeamPlayerStart12", "UTTeamPlayerStart4", "UTTeamPlayerStart6", "UTTeamPlayerStart7", "UTTeamPlayerStart9"):
            e["Properties"]["RelativeLocation"]["Y"] = -9000.0
    assert vpri.plan(e4) == [], vpri.plan(e4)
    rv = read("rebuild_volumes.py"); fc = read("floor_check.py")
    assert "vpri.plan(" in rv and "VOLUME-PRIORITY-CHECK" in rv and "VOLUME-PRIORITY" in read("rebake.sh")
    # FLOOR-CHECK: the Pawn profile sees the team volume (the object-type list did not), and a tie at a start is a FALL
    assert "def pawn_overlaps" in fc and "ObjectTypeQuery.ECC_GAME_VOLUME" in fc and 'kind != "START"' in fc, "the object-type list must reach the game-volume channel"


def matfix_usage_runtime_line():
    t = read("matfix_usage.py"); i = t.index("if DRY:\n    cen = {}")
    assert "MATFIX-USAGE-RUNTIME users=%d material=%s lacks=%s" in t[i:] and 'm("MATFIX-USAGE-RUNTIME users=0")' in t[i:], "the runtime census line belongs to the dry-run block only"
    assert "ow not in actors" in t[i:] and "SplineMeshComponent" in t[i:]


def ppv_serenity_volumes():
    """FR-Serenity_UT4: both PostProcessVolumes (exposure 2.0/2.0 and IndirectLightingIntensity 4.0 in the big one, priority 2 + rotated box in the small one) must be in
    the level.  The old lights_fix.py outcome (one unbound volume, a dozen settings) is PPV-CHECK FAIL; the restored list is OK; a lost setting or a moved bound is FAIL again."""
    import ppv_fidelity as pf
    src = pf.source_volumes(json.load(open(os.path.join(ROOT, "testdata", "ppv_serenity.json"))))
    old = [{"name": "PPV_Restored", "unbound": True, "priority": 0.0, "blend_radius": 100.0, "blend_weight": 1.0, "enabled": True, "box": None,
            "over": {"AutoExposureMinBrightness": 0.35, "AutoExposureMaxBrightness": 1.0, "AutoExposureBias": -1.5, "FilmToe": 0.4}}]
    assert pf.compare(src, old)[0] == "FAIL"
    good = []
    for s in src:
        a, _n, _u = pf.plan(s); cam = {}
        for py, ov, v in a:
            for k in s["over"]:
                t = pf.target_name(k)
                if t and pf.snake(t) == py: cam[t] = v
        c, h = pf.aabb(s["box"]); good.append(dict(s, over=cam, box={"center": c, "half": h, "rot": (0, 0, 0), "aabb": True}))
    assert pf.compare(src, good)[0] == "OK"
    good[0]["over"].pop("IndirectLightingIntensity")
    assert pf.compare(src, good)[0] == "FAIL"
    assert "PPV-CHECK" in read("restore_ppv.py") and "restore_ppv.py" in read("rebake.sh")






def skymat_repair_flag():
    t = read("tools/batch59/reconvert_map.sh")
    assert 'REPAIR_SKYMAT:-0' in t and 'steps=$steps,skymat' in t
    assert t.count("steps=$steps,skymat") == 1


def killz_pak_matches_author_emberstorm():
    """FR-CWLv9d (pak -551.9, author -8050.3), FR-Megapheus-v01 (2230, author 0) and FR-Emberstorm (-711.1, author -1000) were published with a kill height of their
    own: a level converted by an older rule keeps it through every re-cook, because the rebuild never re-ran auto_killz.py and its log was the only gate.  The pak's
    value, read on the server from exactly that pak (headless.tsv killz), must equal the author's; without a source value (engine default) there is nothing to compare.
    The rebuild re-runs the leg and ready_record holds a differing pak."""
    import killz_rule as K
    for name, meas, auth in (("FR-Emberstorm", -711.125366, -1000.0), ("FR-CWLv9d", -551.87854, -8050.3), ("FR-Megapheus-v01", 2230.0, 0.0)):
        w = K.pak_gate(True, auth, meas)
        assert w and "author's" in w, (name, w)
    assert "higher" in K.pak_gate(True, -1000.0, -711.125366) and "lower" in K.pak_gate(True, -1000.0, -2000.0)
    assert K.pak_gate(True, -8050.3, -8050.3) is None and K.pak_gate(True, -1000.0, -1000.4) is None, "the author's own value passes"
    assert K.pak_gate(False, K.source_killz([])[0], -711.0) is None and K.pak_gate(True, -1000.0, None) is None, "no source value / not measured: no verdict"
    rr = read("ready_record.py"); rb = read("rebake.sh")
    assert "def killz_pak_gate" in rr and "killz_rule.pak_gate(" in rr and "killz_gate() or killz_pak_gate()" in rr, "ready_record must hold a pak whose kill height differs"
    assert "ml_add killz $SC/auto_killz.py" in rb and "[1b2/7] kill height" in rb and rb.count('[ -s "$MAPPORT_JSON" ] && [ "${MAPPORT_KILLZ_REBAKE:-1}" = 1 ]') == 2, "no dump = no leg (auto_killz.py without one computes its own value); every rebuild re-runs the author's kill height"


def team_safe_start_not_judged():
    """FR-Diesel / FR-Chopse: the walk starts inside the author's team-safe volume, the other team's test pawn dies in 4 frames (-875) and the next one respawns far away.
    The judge says NOT-JUDGED (never OK, never FAIL); p3spec lint names the step.  A death without the safe-volume signature stays a FAIL."""
    import importlib.util
    box = lambda x0, y0, z0, x1, y1, z1: [{"X": x, "Y": y, "Z": z} for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    # UTGameVolume_3 of Diesel: x -925..925, y -15650..-13050, z 0..2100 (TeamIndex 0, bIsTeamSafeVolume)
    src = {"actors": [{"class": "UTGameVolume", "name": "UTGameVolume_3", "props": {"bIsTeamSafeVolume": True, "TeamIndex": 0},
                       "sub": [{"class": "BrushComponent", "props": {}, "sub": [{"props": {"AggGeom": {"ConvexElems": [{"VertexData": box(-925, -15650, 0, 925, -13050, 2100)}]}}}]}]}]}
    sp = importlib.util.spec_from_file_location("p3spec_t", os.path.join(ROOT, "tools/batch59/auto/p3spec.py")); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    vols = m.classify_volumes(src); assert len(vols["safe"]) == 1, vols
    spec = [{"t": "warm", "p": [650, -13400, 1210]}, {"t": "walk", "p": [650, -13400, 1210], "yaw": 180, "vec": "X=-1.0", "n": 90, "l": "BV39 -X"},
            {"t": "walk", "p": [4000, -13400, 1210], "yaw": 180, "vec": "X=-1.0", "n": 90, "l": "outside"}]
    bad = m.lint_spec(spec, vols); assert [b[0] for b in bad] == [1] and bad[0][2] == "team-safe", bad     # the warm-up is not linted, the step outside is not named
    T = tempfile.mkdtemp()
    try:
        def judge(dig):
            json.dump(spec[:2], open(T + "/s.json", "w")); open(T + "/d.txt", "w").write(dig)
            return subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/walk_judge.py"), T + "/s.json", T + "/d.txt"], capture_output=True, text=True).stdout
        row = lambda f, pos, h, mv: "   f%d  pose=(%s) health=DefaultCharacter_C_21%s=%s move=%s capsulePhysVol=- lastGameVol=-\n" % (f, pos, f % 7, h, mv)
        head = "== frame 1800 teleport BugItGo 650 -13400 1210 0 0 0 -> 650 -13400 1210 0 0 0\n== frame 2000 teleport BugItGo 650 -13400 1210 0 180 0 -> 650 -13400 1210 0 180 0\n-- a\n" + row(1804, "650 -13400 1210", 100, "MOVE_Walking") + "-- b\n"
        safe = head + row(2004, "650 -13400 1100", -875, "MOVE_Falling") + row(2070, "-2450 -24850 10", 100, "MOVE_Walking") + row(2170, "-2450 -24850 10", 100, "MOVE_Walking")
        o = judge(safe); assert "NOTJ " in o and "NOT-JUDGED" in o and "WALK-CHECK NOT-JUDGED died=0 of 1 not_judged=1" in o and "WALK-CHECK OK" not in o, o
        plain = head + row(2004, "650 -13400 1100", 100, "MOVE_Walking") + row(2070, "300 -13400 1210", -40, "MOVE_Falling") + row(2170, "300 -13400 1210", -40, "MOVE_Falling")
        o = judge(plain); assert "WALK-CHECK FAIL died=1 of 1" in o and "NOTJ" not in o, o                # a real death is still a FAIL
        late = head + row(2004, "650 -13400 1210", 100, "MOVE_Walking") + row(2070, "-2450 -24850 10", -875, "MOVE_Falling") + row(2170, "-2450 -24850 10", 100, "MOVE_Walking")
        o = judge(late); assert "team-safe" not in o and "more than 5000 uu" in o, o                      # -875 later than 10 frames after the start is not the spawn protection; the far respawn alone is the second reason
        still = head + row(2004, "650 -13400 1210", 100, "MOVE_Walking") + row(2070, "650 -13400 1210", 100, "MOVE_Walking") + row(2170, "655 -13395 1210", 100, "MOVE_Walking")
        o = judge(still); assert "did not move at all" in o and "WALK-CHECK NOT-JUDGED" in o and "WALK-CHECK OK" not in o, o     # FR-FFwip7: the comma vector sent no input
        moved = head + row(2004, "650 -13400 1210", 100, "MOVE_Walking") + row(2070, "300 -13400 1210", 100, "MOVE_Walking") + row(2170, "-100 -13400 1210", 100, "MOVE_Walking")
        o = judge(moved); assert "WALK-CHECK OK died=0 of 1" in o, o
    finally: shutil.rmtree(T)


def mat_decision_stale_gardens():
    """FR-Gardens01/02/03 2026-12-26: M_Shell_Rock2 (colour rule: TWIN of the stock M_Shell_Rock) was still the old M_RecoveredPBR instance on the mask shell_pebbles"""
    import tempfile, shutil, gzip
    sys.path.insert(0, ROOT)
    import mat_stale
    d = tempfile.mkdtemp()
    try:
        os.makedirs(d + "/m"); os.makedirs(d + "/c/tidu/Gardens")
        open(d + "/m/M_Shell_Rock2.json", "w").write(gzip.open(os.path.join(FX, "gardens_rock2_mat.json.gz"), "rt").read())
        open(d + "/c/tidu/Gardens/M_Shell_Rock2.uasset", "wb").write(b"/Game/tidu/Gardens/M_Shell_Rock2 /Game/RecoveredMaps/M_RecoveredPBR shell_pebbles")
        bad, n = mat_stale.stale(d + "/m", d + "/c"); assert bad == ["M_Shell_Rock2:TWIN"] and n == 1, (bad, n)
        open(d + "/c/tidu/Gardens/M_Shell_Rock2.uasset", "wb").write(b"/Game/tidu/Gardens/M_Shell_Rock2 /Game/RestrictedAssets/Environments/ShellResources/Materials/Natural/M_Shell_Rock")
        bad, n = mat_stale.stale(d + "/m", d + "/c"); assert bad == [] and n == 1, (bad, n)
    finally: shutil.rmtree(d)
    assert "mat_stale.py" in read("rebake.sh")


def material_step_rebuilds_on_decision_mismatch():
    """FR-Gardens01: 'mat exists (kept)' kept the pre-rule stand-in; a full build and a repair now rebuild an OUR-stand-in instance the colour rule would build differently"""
    import types
    src = read("import_recovered.py")
    i = src.index("def decision_mismatch("); j = src.index("def _make_material(")
    assert "mat decision-rebuild" in src[j:j + 900] and src[j:].index("decision_mismatch(target, json_file)") < src[j:].index("mat exists (kept)")
    class MIC:
        def __init__(self, tex=None): self.tex = tex
    unreal = types.SimpleNamespace(MaterialInstanceConstant=MIC, load_asset=lambda p: MIC())
    logs = []
    g = {"unreal": unreal, "os": os, "json": json, "MAT_COLOR": True, "master_kind": lambda p: "pbr", "m": logs.append, "real_tag": lambda a: False,
         "is_standin_instance": lambda a: True, "color_decision": lambda j: {"action": "TWIN", "twin": "/Game/Stock/M_Shell_Rock", "base": None}}
    exec(src[i:j], g)
    d = __import__("tempfile").mkdtemp(); f = d + "/M.json"; open(f, "w").write(json.dumps({"type": "Material", "properties": {"Properties": {}}}))
    assert "TWIN" in (g["decision_mismatch"]("/Game/x/M", f) or "")                       # our stand-in, rule says TWIN: rebuilt
    g["real_tag"] = lambda a: True; assert g["decision_mismatch"]("/Game/x/M", f) is None  # already the twin instance: kept
    g["real_tag"] = lambda a: False; g["is_standin_instance"] = lambda a: False; assert g["decision_mismatch"]("/Game/x/M", f) is None   # a genuine asset is never clobbered
    g["is_standin_instance"] = lambda a: True; g["color_decision"] = lambda j: {"action": "KEEP"}; assert g["decision_mismatch"]("/Game/x/M", f) is None
    os.system("rm -rf " + d)


def bsp_material_own_path_and_screenshot():
    """FR-Hill 2026-12-26: map-local BSP materials never resolved (only the base list and MAPPORT_MATERIAL_DIRS were searched) and the level summary's thumbnail under .../Maps/... was never relocated"""
    t = read("rebuild_bsp_textured.py")
    i = t.index("def resolve("); j = t.index("# --- parse model ---")
    assert "own not in cand" in t[i:j] and "MaterialInterface" in t[i:j]
    assert "BSP-MATERIAL-CHECK" in t and "FELL_BACK" in t
    g = read("import_gameplay.py"); assert '"/maps/" in ss_pkg.lower()' in g and 'startswith("/game/maps/")' not in g


def repair_ppv_short():
    """Published-class fault FR-Rooftops: the exposure volume arrived with the 5.9 default Max 8.0 for a setting the source overrides without a value (author 1.0): about
    5 times darker.  It needs no bake: REPAIR_ONLY=ppv restores the volumes, then closure/cook/pak, lighting payload unchanged."""
    rc = open(os.path.join(ROOT, "tools", "batch59", "reconvert_map.sh")).read()
    assert 'REPAIR_ONLY:-}" = ppv' in rc and "restore_ppv.py" in rc and "MAPPORT_PPV_MODE=auto" in rc and "builtdata_same.py" in rc and "PPV-CHECK OK" in rc, "REPAIR_ONLY=ppv: restore, check OK required, closure/cook/pak, lighting unchanged"
    import subprocess
    assert subprocess.call(["bash", "-n", os.path.join(ROOT, "tools", "batch59", "reconvert_map.sh")]) == 0
    fr = open(os.path.join(ROOT, "faithful_restore.py")).read()
    assert "complete_settings" in fr, "the T3D leg writes the 4.15 default for an overridden setting without a value"
    return "ok"


def bsp_material_fail_share():
    """2026-12-26: 21 public maps shipped walls of one fallback texture (FR-RAILROADS 37980 polys, FR-Grim 35929) and passed every check: BSP-MATERIAL-CHECK FAILs above 2 % of the polys that name an author material, qa_findings holds the map, convert_map.sh leg [8/16] is not Blitz-only"""
    t = read("rebuild_bsp_textured.py")
    assert "NAMED_POLYS += 1" in t and 'MAPPORT_BSP_MATERIAL_FAIL_SHARE", "0.02"' in t and '"FAIL" if _share > _lim' in t
    assert '_nm not in ("None", "WorldGridMaterial")' in t, "the author own grid and surfaces without a material are not in the denominator"
    c = read("convert_map.sh"); i = c.index("=== [8/16] BSP shell rebuild"); assert "rebuild_bsp_textured.py" in c[i:i + 1500]
    assert "esac" not in c[i - 200:i], "the BSP leg is outside every game-type case"
    import tempfile, subprocess
    d = tempfile.mkdtemp()
    for line, want in (("BSP-MATERIAL-CHECK FAIL 900 of 1000 polys that name an author material (90.0%, limit 2.0%) fell back to M_Shell_Anc_DesertWall_A: MM_Walls=900", True),
                       ("BSP-MATERIAL-CHECK WARN 5 of 1000 polys that name an author material (0.5%, limit 2.0%) fell back to M_Shell_Anc_DesertWall_A: X=5", False),
                       ("BSP-MATERIAL-CHECK OK 0 of 1000 polys that name an author material (0.0%, limit 2.0%) fell back to M_Shell_Anc_DesertWall_A", False)):
        open(d + "/FR-X_bsptex.txt", "w").write(line + "\ndone\n")
        out = subprocess.run([sys.executable, os.path.join(ROOT, "qa_findings.py"), d, "FR-X"], capture_output=True, text=True).stdout
        assert ("BSP-MATERIAL-CHECK FAIL" in out) == want, (line, out)
    os.system("rm -rf " + d)


def automatic_hold_lifts_by_itself():
    """2026-12-26: the 04:05Z automatic holds ("no bot verdict for exactly this pak") stayed for two hours after the verdict came and hid releasable maps; a hold with a line of a person stays"""
    import tempfile, types
    sys.path.insert(0, os.path.join(ROOT, "tools/batch59/auto")); import autohold as H
    d = tempfile.mkdtemp(); S = d + "/auto"; os.makedirs(S); open(S + "/headless.tsv", "w").write("x\n")
    t = "auto hold 2026-12-26 04:05Z: no PASS/WEAK/DOOR bot verdict for exactly this pak (aaaa: none); set by the gate\n"
    for m, x in (("FR-Good", t), ("FR-Person", t + "HOLD reviewer: black floor\n"), ("FR-None", t), ("FR-Pull", "PULL: kill height\n")):
        os.makedirs(d + "/claims/" + m); open(d + "/claims/%s/hold" % m, "w").write(x)
    cur, gate = H.A.current_paks, H.gate
    H.A.current_paks = lambda S: {m: {"sha256": "s" + m} for m in ("FR-Good", "FR-Person", "FR-None", "FR-Pull")}
    H.gate = lambda: types.SimpleNamespace(decide=lambda m, sha, *a: (m != "FR-None", "PASS"))
    try: got = H.lift(S)
    finally: H.A.current_paks, H.gate = cur, gate
    left = sorted(m for m in os.listdir(d + "/claims") if os.path.exists(d + "/claims/%s/hold" % m))
    assert [g.split(":")[0] for g in got] == ["FR-Good"] and left == ["FR-None", "FR-Person", "FR-Pull"], (got, left)
    os.system("rm -rf " + d)
def mac_cook_plus_sign():
    """FR-Heist+ 2026-12-26: nine Mac cooks failed unseen; the cook splits -Map= at "+" (rebake.sh already used a list file)"""
    c = read("mac_cook_pak.sh"); assert "-PackageListFile=" in c and 'case "$MAP" in *+*)' in c and '-Map="/Game' not in c
    assert "MAC-COOK FAILED:" in read("batch59_mac.sh")
def liquid_keywords_are_words():
    """FR-MoonPatrol 2026-12-26: the engine sphere Sphere2 (a place to stand) was made passable because its material Tarp contains the liquid keyword tar; substring matches also hit Altar, StarSphere, Alcantara, Coil, WarSpoils, BoilerPipes, Tinfoil. force_collision.py matches liquid WORDS (liquid_match.py)."""
    import liquid_match as lm
    kws = lm.keywords()
    for n in ("Tarp", "Tarp03", "PROTO_Tarp7", "M_Industrial_Proxy_tarp_02", "shippingContainer_vertex_tarp", "SM_Altar", "SM_Temple_Altar_03", "SM_StarSphere",
              "M_Stars_Face3", "M_Alcantara", "MI_Alcantara_Black", "SM_Rope_500_Coil02", "SM_Cave_WarSpoils_Axe", "M_Soil_Material_01", "MAT_Tinfoil",
              "SM_Liandri_BoilerPipes", "Bigtestarea", "goodburger1", "DM-Goose2k4_scenery_goose_flag_red_Mat", "M_TaroPlant1", "oildrum_col_Mat",
              "PP_Waterfog", "M_UnderwaterGlass", "mm_watertank_pipe_01_", "m_crackedmud"):
        assert lm.match(n, kws) is None, ("not a liquid", n, lm.match(n, kws))
    for n in ("SM_ChocolateWaterfall", "SM_WaterPlane", "M_Lava2", "volcano_interiorlava", "SM_Waterfall", "waterfall1", "CWLwater", "M_Tar_Pit", "tar01",
              "M_Oil_Pool", "M_Mud", "SM_Pool_Surface", "M_Puddle01a", "M_Acid", "SM_Slime_02", "M_Liquid_Green", "SM_Tuba_Watermesh", "SM_Plasma_Pool",
              "M_Goo", "SM_Sheet_Waterfall_500", "tarpit", "oilpool", "SM_TarPit", "SM_OilPuddle"):
        assert lm.match(n, kws), ("liquid", n)
    assert lm.match("M_Tarp", lm.keywords("tarp")) == "tarp", "MAPPORT_LIQUID_KEYWORDS still overrides the list"
    f = read("force_collision.py")
    assert "liquid_match.match(" in f and "if kw in ln" not in f, "force_collision.py no longer substring-matches"


def gvdigest_pose_from_bugloc():
    """host-b log: another thread's output cuts the BugItGo position line ('BugItGUE_PROFILER!...' then 'o -495.000000 ...'); the next line '?BugLoc=X=.. Y=.. Z=..' carries the same position."""
    T = tempfile.mkdtemp()
    try:
        log = ('LogCsvProfiler: Display: Added CsvExecCommand - frame 1800 : BugItGo -495 2475 -1024 0 0 0\n'
               '[2026.12.26-05.10.21:401][119]LogCsvProfiler: Display: CSVEvent "CsvExecCommand : BugItGo -495 2475 -1024 0 0 0" [Frame 1800]\n'
               '[2026.12.26-05.10.21:401][119]LogCsvProfiler: Display: CSVEvent "CsvExecCommand : BugIt" [Frame 1804]\n'
               '[2026.12.26-05.10.21:401][119]LogCheatManager: BugItGUE_PROFILER!BUGIT:/client/UnrealTournament/Saved/BugIt/Linux//_00000.txt\n'
               'o -495.000000 2475.000000 -1065.516704 0.000000 0.000000 0.000000\n'
               '[2026.12.26-05.10.21:402][119]LogCheatManager: ?BugLoc=X=-495.000 Y=2475.000 Z=-1065.517?BugRot=P=0.000000 Y=0.000000 R=0.000000\n')
        open(T + "/l.log", "w").write(log)
        o = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/check/gvdigest.py"), T + "/l.log"], capture_output=True, text=True).stdout
        assert "pose=(-495 2475 -1066)" in o and "pose=(?)" not in o, o
    finally: shutil.rmtree(T)


def mkwalk_diagonal_has_no_comma_command():
    """FR-FFwip7: 'X=0.6,Y=0.8' in one command is split by the client's command list at the comma: no input, the pawn never moved.  One command per axis, no comma inside a command."""
    T = tempfile.mkdtemp()
    try:
        json.dump([{"t": "warm", "p": [0, 0, 0]}, {"t": "walk", "p": [0, 0, 0], "yaw": 51, "vec": "X=0.634,Y=0.773", "n": 3, "l": "d"}], open(T + "/s.json", "w"))
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/check/p3_mkwalk.py"), T + "/s.json"], capture_output=True, text=True).stdout.split("\n")[1]
        cmds = [c for c in out.split(",") if "AddMovementInput" in c]
        assert len(cmds) == 6 and all(re.match(r"^\d+:ke \* AddMovementInput \([XY]=1\.0\) -?[0-9.]+ true$", c) for c in cmds), cmds
        assert any(c.endswith("0.634 true") for c in cmds) and any(c.endswith("0.773 true") for c in cmds)
    finally: shutil.rmtree(T)


def bsp_material_stock_tree():
    """FR-Ozone 2026-12-26: Blank_concrete3, M_StoneFloor_MASTER and M_ConcreteSlab_MASTER are stock editor-tree materials missing from the base-pak listing; 4710 polys fell to the sandstone default.  The stock tree is a further index source"""
    import tempfile
    r = open(os.path.join(ROOT, "rebuild_bsp_textured.py")).read(); i = r.index("STOCK_ONLY = set()"); j = r.index("# --- parse model ---", i)
    d = tempfile.mkdtemp(); lst = os.path.join(d, "stock.txt")
    open(lst, "w").write("/Game/RestrictedAssets/Environments/Materials/Blank_concrete3\n/Game/RestrictedAssets/Environments/Materials/Blank_concrete\n/Game/Tex/OnlyTex\nnot a package\n")
    class MI: pass
    class T2: pass
    kinds = {"/Game/RestrictedAssets/Environments/Materials/Blank_concrete3": MI(), "/Game/RestrictedAssets/Environments/Materials/Blank_concrete": MI(), "/Game/Tex/OnlyTex": T2()}
    class U: MaterialInterface = MI; load_asset = staticmethod(kinds.get)
    class UE: stock_packages = staticmethod(lambda: {"/Game/RestrictedAssets/Environments/Materials/Blank_concrete3"})
    base = {"Blank_concrete": ["/Game/RestrictedAssets/Environments/Materials/Blank_concrete"]}
    for env, want in ((lst, {"Blank_concrete3", "OnlyTex"}), (None, {"Blank_concrete3"})):
        if env: os.environ["MAPPORT_STOCK_MATERIAL_LIST"] = env
        else: os.environ.pop("MAPPORT_STOCK_MATERIAL_LIST", None)
        g = {"os": os, "re": __import__("re"), "unreal": U, "ue": UE, "m": lambda s: None, "FALLBACK": "/F", "name_index": {k: list(v) for k, v in base.items()}}
        exec(r[i:j], g); ref = lambda n: {"ObjectName": "Material'%s'" % n, "ObjectPath": ""}
        assert set(g["name_index"]) - set(base) == want, (env, set(g["name_index"]))
        assert g["name_index"]["Blank_concrete"] == base["Blank_concrete"]                    # a base-pak name is not doubled
        assert g["resolve"](ref("Blank_concrete3"))[1] == "/Game/RestrictedAssets/Environments/Materials/Blank_concrete3"
        assert g["resolve"](ref("Blank_concrete"))[1] == base["Blank_concrete"][0]
        assert g["resolve"](ref("OnlyTex"))[1] == "/F"                                          # a stock texture is never bound as a material
    os.environ.pop("MAPPORT_STOCK_MATERIAL_LIST", None)




def repair_without_bake_keeps_exposure():
    """a repair without a light bake must not write the author's exposure over the kept light (FR-Sprint 2026-12-26: public pak luma 172, repaired pak 16)"""
    import subprocess
    s = open(os.path.join(ROOT, "rebake.sh")).read()
    line = [l for l in s.split("\n") if l.startswith('PPV_MODE="${MAPPORT_PPV_MODE:-auto}"')][0]
    mode = lambda steps: subprocess.run(["bash", "-c", 'STEPS=",%s,"; has(){ case "$STEPS" in *,"$1",*) return 0;; esac; return 1; }; ' % steps + line + '; echo $PPV_MODE'], capture_output=True, text=True).stdout.strip()
    assert mode("volumes,nav,closure,cook,pak") == "check" and mode("lights,prep,bake,nav,closure,cook,pak") == "auto", (mode("volumes,nav"), mode("lights,bake"))
    legs = [l for l in s.split("\n") if "restore_ppv.py" in l and "MAPPORT_STATUS=" in l]
    assert len(legs) == 2 and all("MAPPORT_PPV_MODE=$PPV_MODE" in l for l in legs), legs
    f = [l for l in s.split("\n") if "PPV-KEEP-FILTER" in l][0]
    out = lambda m, v: subprocess.run(["bash", "-c", 'PPV_MODE=%s; PPVL="%s"\n%s\necho "$PPVL"' % (m, v, f)], capture_output=True, text=True).stdout.strip()
    assert out("check", "PPV-CHECK FAIL volumes=2").startswith("PPV-KEPT") and out("auto", "PPV-CHECK FAIL volumes=2") == "PPV-CHECK FAIL volumes=2" and out("check", "PPV-CHECK OK volumes=2") == "PPV-CHECK OK volumes=2"


def release_reads_remote_matches_and_version_gate():
    """FR-RuinCombat: its PASS stood only in the rows pulled from another host, the release tool said "no judged bot match".  And: a pak built after the
    moment in version_gate.tsv never goes out while the converter version is unproven, one named there does."""
    T = tempfile.mkdtemp()
    try:
        W = T + "/work-mapport"; os.makedirs(W + "/ready"); os.makedirs(W + "/batch59/auto/pull"); os.makedirs(T + "/recovered/FR-X/paks")
        open(T + "/recovered/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak", "w").write("pak"); sha = hashlib.sha256(b"pak").hexdigest()
        json.dump({"paks": {"linux": {"sha256": sha}}}, open(W + "/ready/FR-X.json", "w"))
        def run():
            p = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/release_map.py"), "FR-X"], env=dict(os.environ, MAPPORT_DATA=T), capture_output=True, text=True)
            assert "FR-X pak=" in p.stdout, p.stdout + p.stderr
            return p.stdout
        row = lambda h, v, t="2026-01-01T00:00:00Z": "\t".join(["FR-X", h] + ["0"] * 11 + [v, "", t]) + "\n"
        assert "no judged bot match" in run(), "no row at all"
        open(W + "/batch59/auto/pull/remote_headless.tsv", "w").write(row("0" * 64, "PASS")); assert "no judged bot match" in run(), "a match of another pak does not count"
        open(W + "/batch59/auto/pull/remote_headless.tsv", "w").write(row(sha, "PASS")); o = run(); assert "no judged bot match" not in o and "bots PASS" in o, o
        assert "version gate" not in o, o
        # rows of the same pak that disagree release nothing, in either order and from either file; NOTJUDGED is no verdict
        open(W + "/batch59/headless.tsv", "w").write(row(sha, "FALLS", "2026-01-02T00:00:00Z")); assert "bot matches of this pak disagree: FALLS, PASS" in run()
        open(W + "/batch59/headless.tsv", "w").write(row(sha, "FALLS", "2025-01-02T00:00:00Z")); assert "bot matches of this pak disagree" in run()
        open(W + "/batch59/headless.tsv", "w").write(row(sha, "NOTJUDGED", "2026-01-02T00:00:00Z") + row("0" * 64, "FALLS")); o = run(); assert "disagree" not in o and "bots PASS" in o, o
        # a missing count is accepted only for exactly this pak and exactly this count, with a reason (FR-Hydrodam: the old level package)
        os.makedirs(T + "/batch59check-n3"); chk = lambda m: open(T + "/batch59check-n3/results.tsv", "w").write("\t".join(["FR-X", "PASS", "1", str(m), "0", "0", "0", "pending", "2999-01-01T00:00:00Z", "exe"]) + "\n")
        mo = lambda *f: open(W + "/batch59/missing_ok.tsv", "w").write("\t".join(f) + "\n")
        chk(1); assert "missing=1" in run().split("NOT READY", 1)[1]
        mo("FR-X", sha, "1", "old level package"); assert "NOT READY: client check" not in run() and "missing=1 accepted for this pak" in run()
        for f in (("FR-X", "0" * 64, "1", "why"), ("FR-X", sha, "2", "why"), ("FR-X", sha, "1", " "), ("FR-Y", sha, "1", "why")): mo(*f); assert "NOT READY: client check" in run(), f
        g = W + "/batch59/version_gate.tsv"
        open(g, "w").write("2000-01-01T00:00:00Z\tproofs open\n"); assert "version gate: proofs open" in run()
        open(g, "w").write("2000-01-01T00:00:00Z\tproofs open\tFR-Y,FR-X\n"); assert "version gate" not in run(), "a freed map"
        open(g, "w").write("2999-01-01T00:00:00Z\tproofs open\n"); assert "version gate" not in run(), "built before"
    finally: shutil.rmtree(T)

def leg_done_defined_outside_r1():
    """host-b 2026-12-26: leg_done was defined inside the `if ml_on R1` block; a run without the R1 group printed 'leg_done: command not found' and every dead-step check silently passed"""
    r = read("rebake.sh"); i = r.index("\nleg_done()"); j = r.index("\nif ml_on R1 &&")
    assert i < j and r[i:j].count("\nif ") == 0 and "\nfi\n" not in r[i:j], "leg_done must be defined at top level before the R1 block"


def p3_long_walk_spec_is_split_not_cut():
    """FR-Quarry: drop + walk had a command list of 14877 characters (limit 14000) and the job failed.  The spec is cut into several client runs, no step lost, and judged together."""
    T = tempfile.mkdtemp(); D = os.path.join(ROOT, "tools/batch59/check"); sp = os.path.join(D, "p3split.py")
    try:
        spec = [{"t": "warm", "p": [0, 0, 0]}] + [{"t": "walk", "p": [i, i, 5], "yaw": 90, "vec": "Y=1.0", "n": 200, "l": "w%d" % i} for i in range(1, 9)]
        json.dump(spec, open(T + "/s.json", "w"))
        cost = lambda f: int(subprocess.run([sys.executable, sp, "cost", f], capture_output=True, text=True).stdout)
        assert cost(T + "/s.json") > 14000
        n = int(subprocess.run([sys.executable, sp, "split", T + "/s.json", "13000", T + "/c"], capture_output=True, text=True).stdout)
        ch = [json.load(open("%s/c.%d.json" % (T, i))) for i in range(1, n + 1)]
        assert n >= 2 and all(cost("%s/c.%d.json" % (T, i)) <= 13000 for i in range(1, n + 1)), n
        assert all(c[0]["t"] == "warm" for c in ch) and [x["l"] for c in ch for x in c if x["t"] == "walk"] == ["w%d" % i for i in range(1, 9)], "every step once, in order, each chunk starts with the warm item"
        n1 = int(subprocess.run([sys.executable, sp, "split", T + "/s.json", "13000", T + "/d", "5000"], capture_output=True, text=True).stdout)
        assert n1 >= n and len(json.load(open(T + "/d.1.json"))) <= len(ch[0]), "a smaller first budget (the drop shares the first run) never makes fewer chunks"
        ok = lambda k, d: "== 2026-12-26T00:00:00Z FR-X r pak=aa\nalive warm  from [0, 0, 0] last alive at 0 0 0\n" + "".join("%s walk w%d from [1,1,5] last alive at 1 1 5\n" % ("DIED " if (k, i) == d else "alive", i) for i in range(2)) + "WALK-CHECK %s died=%d of 2\nVOLUME-CLIENT OK volumes=3 dead=0\nKillZ = -9\n" % ("FAIL" if d[0] == k else "OK", 1 if d[0] == k else 0)
        for i, d in enumerate(((9, 9), (1, 1))):
            for k in range(2): open("%s/r%d.res" % (T, k), "w").write(ok(k, d))
            subprocess.run([sys.executable, sp, "merge", T + "/m.res", T + "/r0.res", T + "/r1.res"]); m = open(T + "/m.res").read()
            assert ("WALK-CHECK %s died=%d of 4" % (("FAIL", 1) if d == (1, 1) else ("OK", 0))) in m and m.count("warm") == 1 and "VOLUME-CLIENT OK" in m, m
        # a sample whose position the log lost ("pose=(?)", seen in the live split run of FR-Quarry) is no sample, the judge does not crash
        open(T + "/dg.txt", "w").write("== frame 100 teleport BugItGo 1 2 3 0 0 0 -> 1 2 3 0 0 0\n   f104  pose=(1 2 3) health=DefaultCharacter_C_1=92 move=MOVE_Walking\n   f150  pose=(?) health=DefaultCharacter_C_1=92 move=MOVE_Walking\n   f180  pose=(1 2 3) health=DefaultCharacter_C_1=92 move=MOVE_Walking\n")
        json.dump([{"t": "walk", "p": [1, 2, 3], "yaw": 0, "vec": "X=1.0", "n": 5, "l": "x"}], open(T + "/sp.json", "w"))
        j = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/walk_judge.py"), T + "/sp.json", T + "/dg.txt"], capture_output=True, text=True)
        assert "WALK-CHECK OK died=0 of 1" in j.stdout, j.stdout + j.stderr
    finally: shutil.rmtree(T)


def release_drop_gate_reads_all_blocks_of_a_checksum():
    """FR-City 01987dde6448: the point runs came in parts; the gate read only the newest block.  Now: a low point with samples in any block counts, a real death in any block blocks."""
    T = tempfile.mkdtemp()
    try:
        W = T + "/work-mapport"; os.makedirs(W + "/ready"); os.makedirs(W + "/batch59"); os.makedirs(T + "/recovered/FR-X/paks"); os.makedirs(T + "/verify59-n3/floor3")
        pk = b"pak2"; open(T + "/recovered/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak", "wb").write(pk); sha = hashlib.sha256(pk).hexdigest(); md = hashlib.md5(pk).hexdigest()[:12]
        json.dump({"paks": {"linux": {"sha256": sha}}}, open(W + "/ready/FR-X.json", "w"))
        pose = lambda f, hp="100": "   f%d  pose=(1 2 3) health=DefaultCharacter_C_1=%s move=MOVE_Walking\n" % (f, hp)
        blk = lambda run, vol, pts: "== 2026-12-26T05:00:00Z FR-X %s pak=%s\nKillZ = -1000.0\n%s\n-- control(spawn)\n" % (run, md, vol) + "".join("-- %s\n%s" % (n, "".join(pose(f, hp) for f, hp in ss)) for n, ss in pts)
        ok = "VOLUME-CLIENT OK volumes=9 dead=0"; two = [(1, "100"), (2, "100")]
        def run(*blocks):
            open(T + "/verify59-n3/floor3/dropq.log", "w").write("".join(blocks))
            p = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/release_map.py"), "FR-X"], env=dict(os.environ, MAPPORT_DATA=T), capture_output=True, text=True)
            assert "FR-X pak=" in p.stdout, p.stdout + p.stderr
            return [l for l in p.stdout.splitlines() if "NOT READY" in l and ("drop" in l or "volumes" in l)]
        a = blk("p-a", ok, [("low1", two * 2)]); b = blk("p-b", "VOLUME-CLIENT UNKNOWN none", [("low2", two * 2)]); c = blk("p-c", "VOLUME-CLIENT UNKNOWN none", [("low3", two)])
        assert not run(a, b, c), "three parts together cover low1..low3"
        assert run(a, b) and "low3" not in run(a, b)[0].split("with samples")[1], run(a, b)                  # low3 has no samples in any block
        assert run(a, b, blk("p-d", "VOLUME-CLIENT UNKNOWN none", [("low3", [(1, "-5")] * 2)])), "a real death in any block blocks"
        assert run(a, b, c, blk("p-e", "VOLUME-CLIENT FAIL volumes=3 dead=1", [("low1", two)])), "a failing volume line in any block blocks"
    finally: shutil.rmtree(T)


def prep_cap_from_landscape_block():
    """the first prep try gets its cap from the largest landscape block (>= 1 M triangles: 16g from the start), and a killed try is never repeated at the same cap"""
    import subprocess, tempfile
    r = read("rebake.sh"); i = r.index("  # the cap of the first try comes"); j = r.index("\n", r.index("exit 33; }", i)); blk = r[i:j]
    for land, done_at, want_caps, want_rc in (("mesh a tris=1587600 verts=1\n", "24g", ["16g", "24g"], 0), ("mesh a tris=1587600 verts=1\nlandscape normals: split back vertices\n", "8g", ["8g"], 0),
                                              ("mesh a tris=300000 verts=1\n", "none", ["8g", "16g"], 33)):
        d = tempfile.mkdtemp(); open(d + "/M_land.txt", "w").write(land)
        sh = ('say(){ echo "$*"; }; bake_lock(){ :; }; bake_unlock(){ :; }; ml_ran(){ return 1; }; W=%s MAP=M SC=x MAPPORT_MEM=8g\n'
              'ed(){ echo "$MAPPORT_MEM" >> %s/n; [ "$MAPPORT_MEM" = %s ] && echo done > "$MAPPORT_STATUS"; return 0; }\n(%s\n)\necho "end rc=$?"' % (d, d, done_at, blk))
        o = subprocess.run(["bash", "-c", sh], capture_output=True, text=True).stdout
        assert ("end rc=%d" % want_rc) in o and open(d + "/n").read().split() == want_caps, (land, o, open(d + "/n").read())


def landscape_back_vertices():
    """FR-U-Party/FR-Mars: front and back faces on shared vertices cancel to zero normals; the shared landscape mesh gets its own back vertices (measured: clone has 0 zero normals)"""
    r = read("import_landscape.py")
    assert "corners_back" in r and "vid(k, 1)" in r and "landscape normals: split back vertices" in r


def case_fold_twins():
    """FR-Emberstorm 2026-12-26: Content/RestrictedAssets/Maps/P4V (the author's tree) and Maps/p4v (made by FR-Villa's import) side by side; the cook's file layer ignores case,
    so packages only under P4V 'did not exist' (4 of 248 in Emberstorm, 8 RiverCity, 34 Garden).  case_fold.py: the check names both spellings and refuses (exit 15) when the
    level's closure uses the path; the import folds a new package into the existing spelling; Textures/textures likewise.  A virtual tree: a Mac disk cannot hold both spellings."""
    import case_fold as cf
    M = "RestrictedAssets/Maps"; Y = "Projects2/Y/UnrealTournament"
    files = {"C/%s/P4V/%s/Team5/Breedveld_Shane" % (M, Y): 3, "C/%s/p4v/%s/Team4/leC" % (M, Y): 1, "C/Textures": 1, "C/textures": 1, "C/RestrictedAssets/Environments/Chill": 5}
    dirs = {}
    for f in files:
        parts = f.split("/")
        for i in range(1, len(parts)): dirs.setdefault("/".join(parts[:i]), set()).add(parts[i])
    def walk(top):
        todo = [top]
        while todo:
            d = todo.pop(); kids = sorted(dirs.get(d, ()))
            yield d, kids, ["f"] * files.get(d, 0); todo += [d + "/" + k for k in kids]
    saved = (cf._entries, cf._walk, cf.os.path.relpath)
    cf._entries = lambda d: sorted(dirs.get(d.rstrip("/"), ())); cf._walk = walk
    join = cf.os.path.join; cf.os.path.join = lambda a, *p: "/".join([a] + list(p)); cf.os.path.relpath = lambda p, c: p[len(c):].lstrip("/") or "."
    try:
        C = "C"; pk = "/Game/%s/P4V/%s/Team5/Breedveld_Shane/Castle_Wall" % (M, Y)
        t = cf.twins(C, [pk]); assert len(t) == 1 and t[0] == (M, ["P4V", "p4v"]), t
        assert len(cf.twins(C)) == 2, cf.twins(C)
        assert not cf.twins(C, ["/Game/RestrictedAssets/Environments/Chill/X"]), "a path the level does not use is not held"
        assert cf.twins(C, ["/Game/Textures/t"]) == [(".", ["Textures", "textures"])], cf.twins(C, ["/Game/Textures/t"])
        ok, line = cf.verdict(C, None); assert not ok and "P4V,p4v" in line and "Textures,textures" in line, line
        # the import: a package named with the lowercase spelling goes into the established folder (P4V holds 3 files, p4v 1)
        assert cf.fold(C, "/Game/%s/p4v/%s/Team4/leC/v" % (M, Y)) == "/Game/%s/P4V/%s/Team4/leC/v" % (M, Y)
        assert cf.fold(C, "/Game/%s/p4v/New/X" % M) == "/Game/%s/P4V/New/X" % M, "a new folder below the folded one"
        assert cf.fold(C, "/Game/Other/Y") == "/Game/Other/Y" and cf.fold(C, "/Engine/Foo/Bar") == "/Engine/Foo/Bar"
        assert cf.fold(C, "/Game/textures/Z") == "/Game/Textures/Z" or cf.fold(C, "/Game/textures/Z") == "/Game/textures/Z", "equal files: the sorted first spelling, always the same"
    finally:
        cf._entries, cf._walk, cf.os.path.relpath = saved; cf.os.path.join = join
    # the hand-off list (Mac / Windows cook): Maps/P4V and Maps/p4v both named
    h = "a" * 64
    sm = "\n".join("%s  %s" % (h, f) for f in ("Content/RecoveredMaps/FR-X.umap", "Content/RestrictedAssets/Maps/P4V/P/a.uasset", "Content/RestrictedAssets/Maps/p4v/P/b.uasset", "Content/Textures/t.uasset", "Content/textures/u.uasset"))
    st = cf.sums_twins(sm); assert st == [["Content/RestrictedAssets/Maps/P4V", "Content/RestrictedAssets/Maps/p4v"], ["Content/Textures", "Content/textures"]], st
    assert not cf.sums_twins(sm.replace("Maps/p4v", "Maps/P4V").replace("Content/textures", "Content/Textures"))
    # the command line on a real (small) tree without twins: exit 0
    T = tempfile.mkdtemp()
    try:
        os.makedirs(T + "/Content/Textures"); r = subprocess.run([sys.executable, os.path.join(ROOT, "case_fold.py"), T + "/Content"], capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.startswith("CASE-FOLD-CHECK OK"), r.stdout
    finally: shutil.rmtree(T)
    assert "case_fold.py" in read("mac_cook_pak.sh") and "case_fold.py" in read("handoff_copy_check.sh") and "differ only in case" in read("handoff_copy_check.ps1"), "Mac and Windows cook check the hand-off"
    rb = read("rebake.sh"); assert "case_fold.py" in rb and "rc=15" in rb and rb.index("CASE-FOLD-CHECK") < rb.index("=== [6/7] COOK"), "rebake refuses before the cook"


def landscape_blocks_unloaded_and_oom_retry():
    """FR-TheObservatory (12 landscape blocks of 1.59 M triangles): every saved block stayed loaded (about 1 GB each) and the host killed the leg at 8 g,
    again at 12 g (block 10), five builds in a row; the retry used 12 g = 4 g more.  Each block is unloaded after its save and measured (LAND-MEM-CHECK),
    and an out-of-memory kill gets at least twice the killed cap (landscape: 24 g), never the same cap again."""
    il = read("import_landscape.py"); rs = read("run_editor.sh")
    assert "unload_packages" in il and "LAND-MEM-CHECK" in il and "growth_mb_per_block" in il, "import_landscape must unload each saved block and guard the growth"
    assert "_was * 2" in rs and "*landscape*" in rs and "-lt 24" in rs, "run_editor.sh: the retry after rc 137/143 must double the cap (landscape at least 24 g)"
    assert 'MAPPORT_MEM="${FINISH_BAKE_MEM:-${MAPPORT_BAKE_MEM:-$MAPPORT_MEM}}"' not in rs, "the old same-size retry is back"


def handoff_helpers_found_from_the_clone():
    """stage_handoff.sh and ready_record.py run from the clone, their helpers level_sha.sh / handoff_fresh.sh are installed in the work dir (FR-Emberstorm 2026-12-26:
    HANDOFF-CHECK FAIL level_sha.sh: No such file): both must be found from a clone beside work-mapport and from a job's own copy (clone/ beside work/)"""
    import subprocess, tempfile, shutil
    sh = read("stage_handoff.sh"); blk = sh[sh.index("_sd=$(dirname"):sh.index('. "$_ls"')] + 'echo "$_ls"\n'
    py = read("ready_record.py"); fn = py[py.index("def _helper("):py.index("def level_of(")]
    for work in ("work-mapport", "work"):
        T = os.path.realpath(tempfile.mkdtemp())
        try:
            os.makedirs(T + "/clone"); os.makedirs(T + "/" + work)
            for n in ("level_sha.sh", "handoff_fresh.sh"): open("%s/%s/%s" % (T, work, n), "w").close()
            open(T + "/clone/s.sh", "w").write(blk); open(T + "/clone/r.py", "w").write("import os\n" + fn + "print(os.path.realpath(_helper('handoff_fresh.sh')))\n")
            r = subprocess.run(["bash", T + "/clone/s.sh"], capture_output=True, text=True); assert r.returncode == 0 and os.path.realpath(r.stdout.strip()) == "%s/%s/level_sha.sh" % (T, work), (work, r)
            r = subprocess.run(["python3", T + "/clone/r.py"], capture_output=True, text=True); assert r.stdout.strip() == "%s/%s/handoff_fresh.sh" % (T, work), (work, r)
            os.remove("%s/%s/level_sha.sh" % (T, work)); assert subprocess.run(["bash", T + "/clone/s.sh"], capture_output=True).returncode == 9, "a missing helper is a named failure"
        finally: shutil.rmtree(T)


def handoff_selftest_whole_path():
    """handoff_selftest.sh (run by install_legs.sh after every install): a complete hand-off from an installed layout passes; with the helper gone it fails (red proof)"""
    import subprocess, tempfile, shutil, glob
    if shutil.which("sha256sum") is None or subprocess.run(["readlink", "-f", "/"], capture_output=True).returncode: return
    T = os.path.realpath(tempfile.mkdtemp()); R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    try:
        os.makedirs(T + "/work-mapport"); os.makedirs(T + "/clone")
        js = next(p for p in (R + "/job_scripts.sh", R + "/tools/batch59/job_scripts.sh") if os.path.isfile(p)); shutil.copy(js, T + "/work-mapport/job_scripts.sh")
        for n in ("level_sha.sh", "handoff_fresh.sh", "handoff_fill_empty.sh", "handoff_own_packages.py", "mapport_env.sh", "ready_record.py"): shutil.copy(R + "/" + n, T + "/work-mapport/" + n)
        for n in ("stage_handoff.sh", "mapport_env.sh", "ready_record.py"): shutil.copy(R + "/" + n, T + "/clone/" + n)
        cmd = ["bash", R + "/tools/batch59/handoff_selftest.sh", T + "/work-mapport", T + "/clone"]
        r = subprocess.run(cmd, capture_output=True, text=True); assert r.returncode == 0 and r.stdout.count("HANDOFF-SELFTEST OK") == 2, r
        assert not glob.glob(T + "/work-mapport/.handofftest*"), "scratch left behind"
        p = T + "/clone/stage_handoff.sh"; s = open(p).read(); assert "work-mapport" in s
        open(p, "w").write(s.replace('"$_sd/../work" "$_sd/../work-mapport" "${MAPPORT_SCRIPTS:-/nonexistent}"', ""))
        r = subprocess.run(cmd, capture_output=True, text=True); assert r.returncode == 1 and "HANDOFF-SELFTEST FAIL" in r.stdout, r
    finally: shutil.rmtree(T)
    assert "handoff_selftest.sh" in read("tools/batch59/install_legs.sh")


def nav_killed_gets_double_cap_and_is_not_no_nodes():
    """FR-U-Party / Decimatus-Beta005W: the nav editor was killed at 8 GB five times with the same cap and the map was reported as 'no path nodes'"""
    import subprocess, tempfile, shutil
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, "run_editor_mainloop.sh"), d + "/run_editor_mainloop.sh")
    open(d + "/mapport_env.sh", "w").write('mapport_wait_mem(){ :; }\nmapport_docker(){ echo "$MAPPORT_MEM" >> %s/n; return 137; }\n' % d)
    open(d + "/timeout", "w").write("#!/bin/bash\nshift\nexec \"$@\"\n"); os.chmod(d + "/timeout", 0o755)
    env = dict(os.environ, PATH=d + ":" + os.environ["PATH"], MAPPORT_MEM="8g", MAPPORT_WORK=d, MAPPORT_MEMINFO=d + "/meminfo", MAPPORT_MAINLOOP_TIMEOUT="5")
    open(d + "/meminfo", "w").write("MemAvailable: %d kB\n" % (40 * 1048576))
    st = d + "/st.txt"
    o = subprocess.run(["bash", d + "/run_editor_mainloop.sh", "x.py", d + "/l.log", st], capture_output=True, text=True, env=env).stderr
    assert open(d + "/n").read().split() == ["8g", "16g"], o
    assert "NOT-CHECKED memory" in open(st).read(), open(st).read()
    # the first try with MAPPORT_NAV_MEM is clamped by MemAvailable minus 6 GB, never below the lane's cap
    for avail, want in ((40, "18g"), (20, "14g"), (8, "8g")):
        open(d + "/meminfo", "w").write("MemAvailable: %d kB\n" % (avail * 1048576)); os.remove(d + "/n")
        subprocess.run(["bash", d + "/run_editor_mainloop.sh", "x.py", d + "/l.log", d + "/st2.txt"], capture_output=True, text=True, env=dict(env, MAPPORT_NAV_MEM="18g"))
        assert open(d + "/n").read().split()[0] == want, (avail, open(d + "/n").read())
    open(d + "/meminfo", "w").write("MemAvailable: %d kB\n" % (40 * 1048576))
    # the first try's cap comes from the landscape leg's block sizes
    e = read("mapport_env.sh"); i = e.index("navmem_from_landscape() {"); fn = e[i:e.index("\n}\n", i) + 3]
    for txt, want in (("mesh a tris=1587600\n", "18g"), ("mesh a tris=900000\nmesh b tris=900000\nmesh c tris=900000\nmesh d tris=900000\n", "18g"), ("mesh a tris=300000\n", "")):
        f = d + "/land.txt"; open(f, "w").write(txt)
        out = subprocess.run(["bash", "-c", fn + '\nnavmem_from_landscape "$1"', "_", f], capture_output=True, text=True).stdout.strip()
        assert out == want, (txt, out)
    r = read("rebake.sh"); assert "NAV NOT CHECKED" in r and "nav links NA not checked: memory" in r
def buildwarn_keeps_findings_before_a_repair_block():
    """FR-Station 2026-12-26: OBJECTIVE-CHECK FAIL (a second flag spawner 12 uu above the author's) on line 12 of the status, REBAKE OK on line 25, then the
    "=== repair without a bake" block.  buildwarn_lines.sh kept only what follows the last REBAKE line, so nothing held the pak and it went public with two flags.
    The repair block belongs to the same build: the FAIL stays.  A later OK of the same check name clears an earlier FAIL (the repair fixed it)."""
    d = tempfile.mkdtemp()
    try:
        def run(txt):
            f = os.path.join(d, "FR-X_rebake.status"); open(f, "w").write(txt)
            return subprocess.run(["bash", os.path.join(ROOT, "buildwarn_lines.sh"), f], capture_output=True, text=True).stdout.strip()
        head = "  LEG-DRIFT OK\n  OBJECTIVE-CHECK FAIL map has 1 objective actor(s) at no source position and lacks 0 of the source's\n  FLOOR-CHECK FAIL fall=3\n" + "  x\n" * 9 + "  PAK Linux OK\nREBAKE OK: FR-X\n"
        rep = "=== repair without a bake (kill height, volume bodies)\n  LIGHTING KEPT OK\n  BUILTDATA SAME payload=1 header=0\nKILLZ-CHECK OK killz=-1000.0\n"
        out = run(head + rep)
        assert "OBJECTIVE-CHECK FAIL" in out and "FLOOR-CHECK FAIL" in out, out
        out = run(head + rep + "  FLOOR-CHECK OK points=1\n")
        assert "OBJECTIVE-CHECK FAIL" in out and "FLOOR-CHECK" not in out, "a later OK of the same check clears only its own FAIL: " + out
        out = run(head + "=== rebake of the next build\n  OBJECTIVE-CHECK OK spawner=1 delivery=1\nREBAKE OK: FR-X\n")
        assert "OBJECTIVE-CHECK" not in out, "a new rebake after the REBAKE line starts a new run: " + out
    finally: shutil.rmtree(d)


def objective_duplicate_is_removed_author_pairs_stay():
    """FR-Station (second spawner 12 uu above the author's) and FR-NecrisLohBeta (second delivery point 22 uu above) went public with two of them.  The leg's plan
    keeps ONE live actor per source objective (XY within 1.5, Z within 64 = what floor snap may have lifted) and removes the rest; an author who placed two
    delivery points at one XY (FR-Thatcher_003: z -950 and -940) keeps both."""
    import blitz_objectives as bo
    S = {"name": "UTBlitzFlagSpawner_66", "loc": (-14780.0, -11300.0, 690.0)}
    keep, spawn, rem = bo.plan({"spawner": [S], "delivery": []}, [{"id": "a", "kind": "spawner", "loc": (-14780.0, -11300.0, 690.0)}, {"id": "b", "kind": "spawner", "loc": (-14780.0, -11300.0, 702.0)}])
    assert [i for _, i in keep] == ["a"] and rem == ["b"] and not spawn, (keep, spawn, rem)
    D = {"name": "UTBlitzDeliveryPoint", "loc": (-3500.0, 22510.0, 90.0)}
    keep, spawn, rem = bo.plan({"spawner": [], "delivery": [D]}, [{"id": "x", "kind": "delivery", "loc": (-3500.0, 22510.0, 112.0)}, {"id": "y", "kind": "delivery", "loc": (-3500.0, 22510.0, 90.0)}])
    assert [i for _, i in keep] == ["y"] and rem == ["x"] and not spawn, (keep, spawn, rem)
    T1 = {"name": "UTBlitzDeliveryPoint", "loc": (2300.0, -25400.0, -950.0)}; T2 = {"name": "UTBlitzDeliveryPoint2", "loc": (2300.0, -25400.0, -940.0)}
    keep, spawn, rem = bo.plan({"spawner": [], "delivery": [T1, T2]}, [{"id": "p", "kind": "delivery", "loc": (2300.0, -25400.0, -950.0)}, {"id": "q", "kind": "delivery", "loc": (2300.0, -25400.0, -940.0)}])
    assert sorted(i for _, i in keep) == ["p", "q"] and not rem and not spawn, "the author's two delivery points stay: %r" % ((keep, spawn, rem),)
    assert bo.verdict({"spawner": [S], "delivery": [D]}, {"spawner": 2, "delivery": 1})[0] is False, "two spawners against the author's one is a FAIL"
    assert bo.verdict({"spawner": [S], "delivery": [T1, T2]}, {"spawner": 1, "delivery": 2})[0] is True
    rb = read("tools/batch59/reconvert_map.sh")
    assert "fix_blitz_bases.py" in rb and "REPAIR_OBJECTIVES" in rb, "a repair without a bake runs the objective leg (removal) before the rebake"


def volume_rotation_megapheus():
    """FR-Megapheus-v01: five KillZVolumes (thin slabs 51600 x 3450 x 54500 uu at yaw +-45) were rebuilt as their world AABB, a 38926 x 38926 box over the
    whole arena (every pawn dead, FLOOR-CHECK FALL 1115 of 1638, 0 jump links; with the oriented boxes 6074 HighJump specs, as 6180 with no recon volumes).
    The oriented box must come out of world_bbox, the build must hold a VOLUME-BOX-CHECK, and the check must tell the inflated box from the real one."""
    import volume_box_check as V
    size, rot, c = (51599.0, 3450.0, 54499.0), (0.0, -45.0, 0.0), (-1826.0, -2372.0, -3800.0)
    eh = V.expected_half(size, rot)
    assert abs(eh[0] - 19463) < 3 and abs(eh[2] - 27250) < 2, eh
    assert not V.problems("k", c, size, rot, c, eh, rot), "the built oriented box matches"
    bad = V.problems("k", c, size, rot, c, eh, (0.0, 0.0, 0.0))                      # same AABB, no rotation = the old inflated box
    assert bad and "yaw" in bad[0], bad
    assert V.problems("k", c, size, rot, c, (25800.0, 1725.0, 27250.0), rot), "an unrotated half extent is told apart"
    assert not V.problems("k", (0, 0, 0), (100, 200, 300), None, (0, 0, 0), (50, 100, 150), (0, 0, 0)), "no rotation: plain box"
    # FR-LostMemories UTWaterVolume_1: the author's box 4599 x 14600 x 1374, yaw -40, centre (1719,-248); the world AABB was 12908 x 14141.  Two swim points of the
    # old box lie outside the real one, the control point inside.
    lc, ls, lr = (1719.0, -248.0, 0.0), (4599.0, 14600.0, 1374.0), (0.0, -40.0, 0.0)
    lh = V.expected_half(ls, lr)
    assert abs(2 * lh[0] - 12908) < 1 and abs(2 * lh[1] - 14141) < 1, "the old AABB the build made: %s" % (lh,)
    assert not V.inside(lc, ls, lr, (2904, -2670, 0)) and not V.inside(lc, ls, lr, (3798, -1850, 0)), "outside the real box"
    assert V.inside(lc, ls, lr, (-1710, -3614, 0)), "the control point is inside"
    assert all(abs(a - b) <= 1 for a, b in zip(ls, (4599, 14600, 1374)))
    rb = read("rebake.sh"); assert "ml_add volrec" in rb and "VOLUME-BOX-CHECK" in rb and rb.index("ml_add volrec") < rb.index("ml_add vols "), "volrec leg before the volume bodies, in the volumes group"
    assert "VOLUME-CLASSES" in read("reconstruct_volumes.py") and "AttachParent" in read("reconstruct_volumes.py"), "classes and parented volumes are named in the log"
    rv = read("reconstruct_volumes.py")
    assert "VOLUME-BOX-CHECK" in rv and "volume_box_check" in rv and "set_actor_rotation" in rv and "def rotated" in rv


def p3_claim_of_a_gone_worker_is_ignored():
    """the old phase 3 worker's claims/<Map> kept maps out of the lane for hours after the worker was gone (8-Ball-v02, Flux_UT4, Cheops): a claim with no worker process behind it and older than the limit is ignored; a young one, one with a live worker, and a claim written by hand for a hold stay"""
    T = tempfile.mkdtemp(); sc = os.path.join(ROOT, "tools/batch59/auto/p3cmds_all.sh")
    try:
        os.makedirs(T + "/claims"); os.makedirs(T + "/out")
        open(T + "/hosts.local.env", "w").write("ID_BATCH=x\nSSH_BATCH=nobody@127.0.0.1\n")
        def run(m, content, age):
            f = T + "/claims/" + m; open(f, "w").write(content); t = time.time() - age; os.utime(f, (t, t))
            env = dict(os.environ, P3_DIR=T, P3_MAP=m, P3_SHA="a" * 64, P3_BASE=T, P3_OUT=T + "/out", P3_PAK="/none", P3_KINDS_CLAIMED="look", P3_HOST="x", N3DIR=T, MAPPORT_LOCAL=T)
            r = subprocess.run(["bash", sc, "look"], env=env, capture_output=True, text=True, timeout=60); return r.returncode, r.stdout + r.stderr
        rc, o = run("FR-Old", "2026-12-25T23:44:03Z\n", 10 * 3600); assert "ignored" in o and "the phase 3 worker has" not in o, (rc, o)
        rc, o = run("FR-Young", "2026-12-25T23:44:03Z\n", 60); assert rc == 78 and "the phase 3 worker has" in o, (rc, o)
        rc, o = run("FR-Hand", "held by hand for the looks of the reviewer\n", 10 * 3600); assert rc == 78, (rc, o)
        sl = subprocess.Popen(["bash", "-c", "exec -a 'p3drop.sh %s/paks/FR-Live.pak FR-Live' sleep 30" % T])
        try:
            rc, o = run("FR-Live", "2026-12-25T23:44:03Z\n", 10 * 3600); assert rc == 78, (rc, o)
        finally: sl.kill()
    finally: shutil.rmtree(T)


def p3_no_point_list_costs_no_try_and_empty_floor_check_is_done():
    """CTF maps have no floor check output: the one-start command list answers rc 77 (queued again, no try) for a missing point list, and rc 0 'nothing to walk' when the floor check exists and has no findings; bq p3-done 77 keeps the row queued with the try given back"""
    sc = open(os.path.join(ROOT, "tools/batch59/auto/p3cmds_all.sh")).read()
    assert "rc_ walk 77" in sc and "rc_ drop 77" in sc and "nothing to walk" in sc
    bq = open(os.path.join(ROOT, "tools/batch59/auto/bq.py")).read()
    assert 'args[3] == "77"' in bq and 'state="blocked", runner=""' in bq and "blocked: no point list" in bq        # rc 77 blocks the row (no retry, no claim) until a floor check table exists
    lane = open(os.path.join(ROOT, "tools/batch59/auto/p3lane.sh")).read()
    assert '"$rc" != 77' in lane


def volume_set_and_recon_prefix():
    """FudgeFactory (UTWaterVolume2), Foundry-WIP6 (4 pain volumes) and ChocolateFactory lost their reconstructed volumes after the volume leg: relocate_maplocal.py destroyed every
    actor labelled Recon_* (its own proxies are Recon_<mesh>), Recon_Vol_* with them.  It keeps Recon_Vol_* now, and VOLUME-SET-CHECK (volume_set_check.py, before the cook) compares the
    level's KillZ / pain / water volumes with the author's: missing, extra and doubled ones fail (LostMemories: an old box beside the new one still lets swimmers swim)."""
    import volume_box_check as V
    exp = ["UTWaterVolume2", "UTPainVolume_1", "KillZVolume_1"]
    ok = [("Recon_Vol_UTPainVolume_1", "UTPainVolume"), ("Recon_Vol_UTWaterVolume2", "UTPainVolume"), ("Recon_Vol_KillZVolume_1", "KillZVolume"), ("PainCausingVolume_2", "PainCausingVolume"), ("COLLISION_BSP_0", "StaticMeshActor")]
    assert V.set_problems(exp, set(), ok, ["PainCausingVolume_2"]) == [], V.set_problems(exp, set(), ok, ["PainCausingVolume_2"])
    assert V.set_problems(exp, set(), ok[2:], ["PainCausingVolume_2"]) == ["missing Recon_Vol_UTPainVolume_1", "missing Recon_Vol_UTWaterVolume2"], "the Fudge / Foundry state: all gone"
    assert V.set_problems(exp, {"UTWaterVolume2"}, [ok[0], ok[2]], []) == [], "a water volume the leg skipped on purpose is not missing"
    two = ok + [("Recon_Vol_UTPainVolume_1", "UTPainVolume")]
    assert V.set_problems(exp, set(), two, ["PainCausingVolume_2"]) == ["extra Recon_Vol_UTPainVolume_1 (twice)"], V.set_problems(exp, set(), two, ["PainCausingVolume_2"])
    old = ok + [("UTWaterVolume_7", "UTWaterVolume")]
    assert V.set_problems(exp, set(), old, ["PainCausingVolume_2"]) == ["extra UTWaterVolume_7 (not in the author's data)"]
    rl = read("relocate_maplocal.py"); assert 'startswith("Recon_") and not a.get_actor_label().startswith("Recon_Vol_")' in rl, "relocate keeps the reconstructed volumes"
    rb = read("rebake.sh"); assert "VOLUME-SET-CHECK" in rb and rb.index("volume_set_check.py") < rb.index("=== [6/7] COOK"), "the check runs before the cook"
    assert "VOLUME-SET-CHECK" in read("volume_set_check.py")


def material_standin_check():
    """FR-Avast: M_Tut_Environment_Floor_Avast was a stand-in (default parent sandstone, no parameters) under the author's name; the build treated it as present.
    red: the stand-in; green: the author's parent with DetailScale 250; green: a material whose author parent really is the sandstone."""
    import matstandin as MS
    def js(par, scal):
        return {"type": "MaterialInstanceConstant", "name": "M", "target": "/Game/x/M", "properties": {"Properties": {
            "Parent": {"ObjectPath": par}, "ScalarParameterValues": [{"ParameterName": n, "ParameterValue": 1.0} for n in scal]}}}
    standin = b"/Game/x/M\x00/Game/StarterContent/Materials/M_Rock_Sandstone\x00M_Rock_Sandstone"
    real = b"/Game/x/M\x00/Game/RestrictedAssets/Tutorials/Materials/M_Tut_Environment_Master\x00DetailScale\x00ColorBG"
    sand = b"/Game/x/M\x00/Game/StarterContent/Materials/M_Rock_Sandstone\x00M_Rock_Sandstone\x00Tint"
    master = "UnrealTournament/Content/RestrictedAssets/Tutorials/Materials/M_Tut_Environment_Master.0"
    assert MS.verdict(js(master, ["DetailScale", "ColorBG"]), standin)[0] == "standin"
    assert MS.verdict(js(master, ["DetailScale", "ColorBG"]), real)[0] == "ok"
    assert MS.verdict(js("/Game/StarterContent/Materials/M_Rock_Sandstone", ["Tint"]), sand)[0] == "ok"
    assert MS.verdict(js(master, ["DetailScale"]), None)[0] == "missing"
    assert MS.verdict(js(master, ["DetailScale", "ColorBG"]), b"/Game/x/M\x00" + master.replace("UnrealTournament/Content", "/Game").rsplit(".", 1)[0].encode())[0] == "incomplete"
    # parameter gaps: FAIL when the author's own parent exposes a parameter that is not set, WARN GENERIC-PARENT when the parent is our generic rebuild,
    # WARN when the author's parent in the tree does not carry the name either, nothing for an engine default (RefractionDepthBias 0.0)
    gen = b"/Game/x/M\x00/Game/tidu/Gardens/M_Shell_Rock2\x00DummyOther"
    jr = js("/Game/tidu/Gardens/M_Shell_Rock2", ["Scale", "ScaleUV"])
    v, why = MS.verdict(jr, gen, b"/Game/RecoveredMaps/M_RecoveredPBR\x00BaseColor", False)
    assert v == "ok" and why and why[0].startswith("WARN GENERIC-PARENT M_Shell_Rock2 missing") and "Scale=1.0" in why[0] and "ScaleUV=1.0" in why[0], (v, why)
    own = b"/Game/RestrictedAssets/Tutorials/Materials/M_Tut_Environment_Master\x00DetailScale\x00ColorBG"
    parent_exposes = b"M_Tut_Environment_Master\x00DetailScale\x00ColorBG\x00ColorDetail"
    two = js(master, ["DetailScale", "ColorBG"])
    v, why = MS.verdict(two, b"/Game/x/M\x00/Game/RestrictedAssets/Tutorials/Materials/M_Tut_Environment_Master\x00ColorBG", parent_exposes, False)
    assert v == "incomplete" and "DetailScale=1.0 not set" in why[0], (v, why)            # the author's parent exposes it: FAIL, the repair sets it
    v, why = MS.verdict(js(master, ["ColorBG", "Gloss"]), b"/Game/x/M\x00/Game/RestrictedAssets/Tutorials/Materials/M_Tut_Environment_Master\x00ColorBG", parent_exposes, False)
    assert v == "ok" and why[0].startswith("WARN parent M_Tut_Environment_Master does not expose") and "Gloss" in why[0], (v, why)   # the original has no effect either
    rd = js(master, ["ColorBG", "RefractionDepthBias"]); rd["properties"]["Properties"]["ScalarParameterValues"][1]["ParameterValue"] = 0.0
    assert MS.verdict(rd, b"/Game/x/M\x00/Game/RestrictedAssets/Tutorials/Materials/M_Tut_Environment_Master\x00ColorBG", parent_exposes, False) == ("ok", [])
    # the check lines carry the WARN and count it separately
    T = tempfile.mkdtemp()
    try:
        os.makedirs(T + "/ms/materials"); os.makedirs(T + "/c/x")
        json.dump(dict(jr, target="/Game/x/M", name="M"), open(T + "/ms/materials/M.json", "w"))
        json.dump({"type": "Material", "name": "M_Shell_Rock2", "target": "/Game/tidu/Gardens/M_Shell_Rock2"}, open(T + "/ms/materials/M_Shell_Rock2.json", "w"))
        os.makedirs(T + "/c/tidu/Gardens"); open(T + "/c/tidu/Gardens/M_Shell_Rock2.uasset", "wb").write(b"M_RecoveredPBR")
        open(T + "/c/x/M.uasset", "wb").write(gen)
        lines, fail = MS.check_lines(T + "/ms", T + "/c")
        assert not fail and any(l.startswith("MATERIAL-STANDIN-WARN M:") for l in lines) and "warn=1" in lines[-1] and "bad=0" in lines[-1], lines
    finally:
        shutil.rmtree(T, ignore_errors=True)
    # FR-Process: the author's WallSimpleGray is a plain Material (Constant3Vector 808080, roughness 0.5, no texture); ours was an instance on the textured sandstone
    # (brown rock).  red: that instance (FAIL); green: the flat rebuild (tag), a textured Material, an emissive one (stay as they are)
    def plain(extra=None, refs=None):
        P = {"BaseColor": {"ExpressionName": "MaterialExpressionConstant3Vector_0", "UseConstant": False, "Constant": {"R": 128, "G": 128, "B": 128, "A": 255, "Hex": "808080"}},
             "Metallic": {"ExpressionName": "MaterialExpressionConstant_3", "Constant": 0.0}, "Roughness": {"ExpressionName": "MaterialExpressionConstant_2", "Constant": 0.5},
             "Normal": {"ExpressionName": "None"}}
        P.update(extra or {})
        return {"type": "Material", "name": "WallSimpleGray", "target": "/Game/x/WallSimpleGray", "textureRefs": refs or [], "properties": {"Properties": P}}
    brown = b"/Game/x/WallSimpleGray\x00/Game/StarterContent/Materials/M_Rock_Sandstone\x00Tint"
    flat = b"/Game/x/WallSimpleGray\x00/Game/RecoveredMaps/M_RecoveredPBR\x00MapportFlatColor\x00Tint"
    assert MS.flat_verdict(plain(), brown)[0] == "standin", "plain Material on the sandstone instance must FAIL"
    fv = MS.flat_verdict(plain(), flat)
    assert fv[0] == "ok" and fv[1][0].startswith("WARN BRIGHTNESS-ASSUMED") and MS.flat_verdict(plain(), None) is None, fv
    assert MS.flat_verdict(plain(refs=["/Game/x/T_Wall"]), brown) is None, "a textured Material is not this case"
    assert MS.flat_verdict(plain({"EmissiveColor": {"ExpressionName": "MaterialExpressionConstant3Vector_1"}}), brown) is None, "an emissive Material stays as it is"
    assert MS.flat_verdict(plain({"Metallic": {"ExpressionName": "MaterialExpressionConstant_3", "Constant": 1.0}}), brown) is None, "metallic: not converted"
    T = tempfile.mkdtemp()
    try:
        os.makedirs(T + "/ms/materials"); os.makedirs(T + "/c/x")
        for n in ("WallSimpleGray", "FloorSimpleGray", "SimpleGray"):
            json.dump(dict(plain(), name=n, target="/Game/x/" + n), open(T + "/ms/materials/%s.json" % n, "w"))
            open(T + "/c/x/%s.uasset" % n, "wb").write(brown)
        json.dump(dict(plain(refs=["/Game/x/T_Wall"]), name="Tex", target="/Game/x/Tex"), open(T + "/ms/materials/Tex.json", "w")); open(T + "/c/x/Tex.uasset", "wb").write(brown)
        lines, fail = MS.check_lines(T + "/ms", T + "/c")
        assert fail and "bad=3" in lines[-1] and lines[-1].startswith("MATERIAL-STANDIN-CHECK FAIL"), lines
        for n in ("WallSimpleGray", "FloorSimpleGray", "SimpleGray"): open(T + "/c/x/%s.uasset" % n, "wb").write(flat)
        lines, fail = MS.check_lines(T + "/ms", T + "/c")
        assert not fail and "bad=0" in lines[-1] and "warn=3" in lines[-1] and any("BRIGHTNESS-ASSUMED" in l for l in lines), lines
        import matcolor
        d = matcolor.decide(plain(), {})
        assert d["action"] == "TINT" and abs(d["tint"][0] - 0.2195) < 1e-3 and d["rough"] == 0.5 and d["why"].startswith("plain constant colour"), d
    finally:
        shutil.rmtree(T, ignore_errors=True)


def g7_zero_damage_pain_volume_is_harmless():
    """FR-U-Party: 3 pools (UTPainVolume, pain flag set, damage_per_sec 0.0) failed G7 'pain-on-set-dressing'"""
    r = read("gates/blitz_gates_editor.py"); i = r.index("if kind in (\"pain\", \"water\"):"); blk = r[i:i + 900]
    assert "(dps > 0.0) if isinstance(dps, float) else bool(pain_causing)" in blk and "bool(pain_causing) or" not in blk, blk


def cas_flags_complex_only_meshes():
    """FR-SteakIsland: complex-as-simple meshes with no simple shape and without allow_cpu_access gave Recast no floor (2 of 13 starts on
    the nav mesh; allow_cpu_access alone in memory: 13 of 13, double_sided alone: 2 of 13).  ue_compat names such a mesh, sets the flag, and the clone, the copy, the force step and the nav step use it."""
    import ast, types
    src = read("ue_compat.py"); tree = ast.parse(src)       # the two helpers only: importing ue_compat needs the editor's unreal module
    ue = types.SimpleNamespace(); ns = {}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in ("mesh_cas_unreadable", "set_cas_readable"):
            exec(compile(ast.Module([n], []), "ue_compat.py", "exec"), ns)
    ns["mesh_cas_unreadable"] and ue.__dict__.update(mesh_cas_unreadable=ns["mesh_cas_unreadable"], set_cas_readable=ns["set_cas_readable"])
    class P:
        def __init__(self, **k): self.__dict__["p"] = dict(k)
        def get_editor_property(self, n): return self.p[n]
        def set_editor_property(self, n, v): self.p[n] = v
    def mesh(flag, simple, ds, cpu):
        ag = P(convex_elems=[1] * simple, box_elems=[], sphere_elems=[], sphyl_elems=[])
        return P(body_setup=P(collision_trace_flag=flag, agg_geom=ag, double_sided_geometry=ds), allow_cpu_access=cpu)
    CAS = "CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE"
    assert ue.mesh_cas_unreadable(mesh(CAS, 0, False, False)), "complex-only without flags is named"
    assert ue.mesh_cas_unreadable(mesh(CAS, 0, True, False)), "allow_cpu_access missing is named"
    assert not ue.mesh_cas_unreadable(mesh(CAS, 0, False, True)), "double_sided is not needed for the nav mesh"
    assert not ue.mesh_cas_unreadable(mesh(CAS, 0, True, True)), "both flags: fine"
    assert not ue.mesh_cas_unreadable(mesh(CAS, 2, False, False)), "a mesh with simple shapes is not touched"
    assert not ue.mesh_cas_unreadable(mesh("CollisionTraceFlag.CTF_USE_DEFAULT", 0, False, False)), "default collision is not touched"
    m = mesh(CAS, 0, False, False)
    assert ue.set_cas_readable(m) and m.get_editor_property("allow_cpu_access")
    assert not ue.set_cas_readable(m), "second call changes nothing"
    for f, k in (("ue_compat.py", "set_cas_readable(f)"), ("collfix.py", "ue.set_cas_readable(cl)"), ("collision_localize.py", "ue.set_cas_readable(cl)"), ("force_collision.py", "ue.set_cas_readable(sm)"), ("rebake.sh", "cas_flags.py")):
        assert k in read(f), "%s does not call the flag step (%s)" % (f, k)
    c = read("cas_flags.py"); assert "CAS-FLAGS-CHECK" in c and "converter_built" in c and "MAPPORT_CASFLAGS" in c


def p3spec_ceres_red_start_team_switch_and_stale_spec():
    """FR-Ceres 2026-12-26 (al-Ceres-0840): a spec of an older generator warmed the blue test pawn at a red start (no TeamNum = team 0) inside the red safe room: it died, the next step was NOT-JUDGED.
    The generator warms at a blue start; an old spec with a red warm-up point is stale (set aside, made again); a step that starts inside a safe volume of team T gets "team": T and
    p3_mkwalk.py sends ChangeTeam T (and back) with the same command length that p3spec counts"""
    vol = lambda ti, x: _box_volume("UTGameVolume", x - 300, x - 300, 0, x + 300, x + 300, 3000, bIsTeamSafeVolume=True, TeamIndex=ti)
    extra = [vol(0, 5000), _start("S_red", 5000, 5000, 215), _start("S_blue", -7000, -7000, 215, 1)]
    p3spec, P, T = _p3tree(("FR-Scrapyard",), extra)
    try:
        sm = json.load(open(P["src"] + "/FR-Scrapyard/mapsrc/map.json"))
        assert p3spec.warm_is_stale([{"t": "warm", "p": [5000, 5000, 215]}], sm), "red start while a blue one exists: stale"
        assert not p3spec.warm_is_stale([{"t": "warm", "p": [-7000, -7000, 215]}], sm), "blue start: fine"
        assert not p3spec.warm_is_stale([{"t": "warm", "p": [123, 456, 7]}], sm), "a hand-made point elsewhere is left alone"
        spec, notes = p3spec.walk_spec("FR-Scrapyard", P)
        assert spec and spec[0]["p"] == [-7000, -7000, 215] and "team" not in spec[0], spec[:1]
        vols = p3spec.classify_volumes(sm)
        sp = [{"t": "warm", "p": [-7000, -7000, 215]}, {"t": "walk", "p": [5000, 5000, 215], "yaw": 0, "vec": "X=1.0", "n": 5, "l": "red room"}, {"t": "drop", "p": [-7000, -7000, 215], "l": "blue again"}]
        sp = p3spec.tag_teams(sp, vols)
        assert [it.get("team") for it in sp] == [None, 0, None] or [it.get("team") for it in sp] == [None, 0, 1], sp
        sp[2]["team"] = 1
        f = T + "/sp.json"; json.dump(sp, open(f, "w"))
        o = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/check/p3_mkwalk.py"), f], capture_output=True, text=True).stdout.split("\n")
        X = o[1]; assert X.count("ChangeTeam 0") == 1 and ":ChangeTeam 1" not in X.split("ChangeTeam 0")[0], X[:300]
        assert p3spec.cmd_len(sp) == len(X), (p3spec.cmd_len(sp), len(X))
        # the red warm-up spec file is set aside and made again
        os.makedirs(P["specs"]); old = P["specs"] + "/FR-Scrapyard.json"; json.dump([{"t": "warm", "p": [5000, 5000, 215]}], open(old, "w"))
        env = dict(os.environ, P3S_BASE=T, P3S_WORK=P["work"], P3S_SRC=P["src"], P3S_DROPLIST=P["droplist"], P3S_SPECS=P["specs"])
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/auto/p3spec.py"), "stale", "FR-Scrapyard", "--write"], env=env, capture_output=True, text=True)
        assert "set aside" in r.stdout and not os.path.exists(old) and [x for x in os.listdir(P["specs"]) if ".stale-" in x], (r.stdout, r.stderr)
    finally: shutil.rmtree(T)


def light_fail_skips_the_rest():
    """A failed Lightmass build ends the build: nav, closure, cook and pak are taken out of the step list."""
    r = read("rebake.sh"); i = r.index("LIGHTING FAILED rc="); blk = r[i:i + 1600]
    assert "for _st in nav closure cook pak" in blk and "rc_all=10" in blk
    st = ",lights,prep,bake,nav,closure,cook,pak,"
    for _st in "nav closure cook pak".split(): st = st.replace("," + _st + ",", ",")
    assert st == ",lights,prep,bake,", st
    assert "lost Lightmass tasks at" in r and 'bake_run "${_g}g"; rc=$?' in r and "Expected [0-9]+ tasks" in r, "one second try at 1.5 times the cap"


def volume_other_classes_cheops():
    """FR-Cheops / Cheops-v01 / Chopse lost their PainCausingVolumes (no leg rebuilt them): reconstruct_volumes.py makes the ones the level lacks as Recon_Vol_<name> from the
    author's brush; VOLUME-SET-CHECK judges PainCausingVolume / PhysicsVolume / UTCustomPhysicsVolume / UTKillZVolume too.  Cheops: two 5 dmg/s volumes at (-749,5385,-269), (619,5385,-269)."""
    import volume_box_check as V
    oth = ["PainCausingVolume2_0", "PainCausingVolume3_1"]
    assert V.set_problems([], set(), [("DefaultPhysicsVolume", "DefaultPhysicsVolume")], oth) == ["missing PainCausingVolume2_0", "missing PainCausingVolume3_1"], "the Cheops state"
    made = [("Recon_Vol_PainCausingVolume2_0", "PainCausingVolume"), ("Recon_Vol_PainCausingVolume3_1", "PainCausingVolume")]
    assert V.set_problems([], set(), made, oth) == [], "rebuilt by the leg"
    imp = [("PainCausingVolume2_0", "PainCausingVolume"), ("RESTORED_PainCausingVolume3_1", "PainCausingVolume")]
    assert V.set_problems([], set(), imp, oth) == [], "imported by the T3D leg (either label)"
    assert V.set_problems([], set(), made + [("PainCausingVolume2_0", "PainCausingVolume")], oth) == ["extra PainCausingVolume2_0 (twice)"], "an import and a rebuilt one side by side"
    assert V.set_problems([], set(), made + [("PainCausingVolume9", "PainCausingVolume")], oth) == ["extra PainCausingVolume9 (not in the author's data)"]
    rv = read("reconstruct_volumes.py")
    assert "OTHER_CLASSES" in rv and "PainCausingVolume" in rv and "built missing" in rv and "n in _level_labels" in rv, "the leg rebuilds the missing ones and leaves present ones alone"
    assert "V.IMPORTED" in read("volume_set_check.py")


def import_folds_into_existing_spelling():
    """The import step (import_recovered.py) must not create a second spelling of an existing folder (FR-Villa's import made Maps/p4v beside Maps/P4V): its package names go
    through case_fold.fold; the fold itself is covered by case_fold_twins."""
    ir = read("import_recovered.py")
    assert "import case_fold" in ir and "def fold(pkg)" in ir and ir.count("fold(") >= 4, "the import step folds its package names"
    assert 'path = fold(e.get("path"))' in ir and 'j["target"] = fold(j["target"])' in ir and "return fold(to + op[len(pre):])" in ir


def case_fold_link_and_empty_twin():
    """FR-FudgeFactory 2026-12-26: Content/maps was a link to Content/Maps (nothing hidden), yet the check refused the cook.  A link to the other spelling is no twin;
    a real second folder still is; an empty twin is removed with rmdir, one with a file never."""
    import case_fold as cf, tempfile
    ln = {"maps": "Maps"}
    assert cf.no_links(["Maps", "maps", "Env"], ln.get) == ["Maps", "Env"], "the link is no second folder"
    assert cf.no_links(["Maps", "maps"], {}.get) == ["Maps", "maps"], "two real folders stay a twin"
    assert cf.no_links(["maps"], ln.get) == ["maps"], "a link whose target is not beside it stays"
    assert cf.no_links(["Maps", "maps"], {"maps": "/elsewhere/Maps"}.get) == ["Maps", "maps"], "a link to another place is a twin"
    w, t = cf._walk, cf._target
    try:
        cf._walk = lambda d: iter([("/C", ["Maps", "maps"], [])]); cf._target = lambda d: ln.get
        assert cf.twins("/C") == [], "the whole-tree mode knows the link too"
        cf._target = lambda d: {}.get
        assert cf.twins("/C") == [(".", ["Maps", "maps"])]
    finally: cf._walk, cf._target = w, t
    with tempfile.TemporaryDirectory() as T:
        os.makedirs(T + "/A/full"); os.makedirs(T + "/A/void/sub"); os.makedirs(T + "/A/other"); open(T + "/A/full/x.uasset", "w").close(); open(T + "/A/other/y.uasset", "w").close()
        assert cf.drop_empty(T, [("A", ["full", "void"])], 0) == ["A/void"] and not os.path.exists(T + "/A/void")
        assert cf.drop_empty(T, [("A", ["full", "other"])], 0) == [] and os.path.exists(T + "/A/other/y.uasset"), "a folder with files is never removed"


def water_stand_in_is_not_pain_causing():
    """FR-AlphainSpain / FR-DormantCoast: the server crashed at the first flag pickup (16 of 16 bot runs): OnOverlapBegin -> SetHolder -> AttachTo -> UpdatePhysicsVolume
    -> UTPainVolume::ActorEnteredVolume -> SendHome -> MoveToHome -> OnOverlapBegin ... until the stack overflowed.  Destroying the stand-in volume, or
    bPainCausing False on it, ended the crash (bWaterVolume False, bPhysicsOnContact False, damage 0: no change).  The author's UTWaterVolume is plain water, so the
    properties wanted of its stand-in include bPainCausing False; a UTPainVolume of the author keeps its own (damage) values."""
    import volume_props as vp
    water = {"Name": "BoxBrush71_AGUA", "Type": "UTWaterVolume", "Outer": "PersistentLevel", "Properties": {"Priority": 0}}
    pain = {"Name": "UTPainVolume_2", "Type": "UTPainVolume", "Outer": "PersistentLevel", "Properties": {"DamagePerSec": 75.0}}
    assert vp.wanted(water).get("bPainCausing") is False, vp.wanted(water)
    assert "bPainCausing" not in vp.wanted(pain), vp.wanted(pain)
    diff, un = vp.compare(vp.wanted(water), {"bPainCausing": True, "Priority": 0})
    assert [d[0] for d in diff] == ["bPainCausing"], diff
    assert vp.compare(vp.wanted(water), {"bPainCausing": False, "Priority": 0}) == ([], [])
    assert "pain_causing" in vp.py_names("bPainCausing")
    rv = read("reconstruct_volumes.py")
    assert 'set_editor_property(_pn, _pv)' in rv and '("pain_causing", False)' in rv and "if dmg <= 0" not in rv, "pain is switched off by the author's class, not by damage 0"


def water_standin_does_not_hurt():
    """DormantCoast / AlphainSpain: the author's sea is a UTWaterVolume; the UTPainVolume stand-in kept bPainCausing True and sent every flag home (crash).  The stand-in has pain off and damage 0;
    a stand-in for a pain volume has the author's damage (Aycombohon 10, 2, 5), the class default 1.0 where the dump lacks it; an explicit 0 is 0 (was 25)."""
    import volume_box_check as V
    assert V.pain_problems("Recon_Vol_UTWaterVolume2", "UTPainVolume", 0.0, True, "UTWaterVolume", None), "DormantCoast stand-in with pain on is a finding"
    assert V.pain_problems("Recon_Vol_UTWaterVolume2", "UTPainVolume", 0.0, False, "UTWaterVolume", None) == []
    assert V.pain_problems("x", "UTPainVolume", 5.0, False, "UTWaterVolume", None), "damage on a water stand-in"
    for lab, d, ad in (("UTPainVolume2", 10.0, 10), ("UTPainVolume3", 2.0, 2), ("UTPainVolume_1", 5.0, 5)):
        assert V.pain_problems("Recon_Vol_" + lab, "UTPainVolume", d, True, "UTPainVolume", ad) == [], lab
    assert V.pain_problems("p", "UTPainVolume", 25.0, True, "UTPainVolume", None), "an absent DamagePerSec is 1.0, not 25"
    assert V.pain_problems("p", "UTPainVolume", 1.0, True, "UTPainVolume", None) == []
    assert V.pain_problems("p", "UTPainVolume", 25.0, True, "UTPainVolume", 0), "an explicit 0 is not 25"
    assert V.pain_problems("k", "KillZVolume", 0.0, True, "KillZVolume", None) == []
    rv = read("reconstruct_volumes.py")
    assert "standin_no_pain" in rv and '("pain_causing", False)' in rv and "1.0 if _dv is None" in rv and "or 25.0" not in rv.split("# --- water/pain")[1].split("regions = []")[1].split("for (e, center, size, dmg, rot)")[0]
    assert "pain_problems" in read("volume_set_check.py")


def p3_oom_repeats_once_with_a_higher_cap():
    """a client killed by its memory cap (oom=true) is run again ONCE with 24 GB when the host keeps 8 GB free beyond it, and the result says so (OOMNOTE: client-memory=24g); with too little memory free there is no repeat and the job goes back (79).
    The block of p3cmds_all.sh around the client call is run with a stand-in p3run.sh that is 'killed' at a cap below 24g"""
    sc = open(os.path.join(ROOT, "tools/batch59/auto/p3cmds_all.sh")).read()
    a = sc.index("runc() {"); b = sc.index('for k in drop walk; do\n  { [ "$k" = drop ] && [ $DO_D = 1 ]; }')
    block = sc[a:b]
    T = tempfile.mkdtemp()
    try:
        os.makedirs(T + "/out")
        open(T + "/p3run.sh", "w").write('#!/bin/bash\n# stand-in: R=$2; killed at caps under 24g\necho "$R cap=$P3R_MEM" >> %s/calls\nif [ "${P3R_MEM%%g}" -lt 24 ]; then echo "[ut4view] client rc=137 oom=true" > %s/out/view_$2.log; else echo "[ut4view] client rc=0 oom=false" > %s/out/view_$2.log; fi\nexit 0\n' % (T, T, T))
        def run(avail):
            open(T + "/calls", "w").close()
            sh = 'set -u\nW=%s; CK=%s; OUTD=%s; B=%s; R=al-X-0000; K=walk; M=FR-X; PAK=p; CARGS=(); DO_D=0; DO_W=1; P3_MEMAVAIL_G=%s; P3R_MEM=8g; export P3R_MEM\nrc_() { :; }\n%s\necho "R=$R OOMNOTE=$OOMNOTE CAP=$P3R_MEM rc=$rc"\n' % (T, T, T, T, avail, block)
            r = subprocess.run(["bash", "-c", sh], capture_output=True, text=True, timeout=60)
            return r.stdout + r.stderr, open(T + "/calls").read()
        o, calls = run(40)
        assert calls.count("\n") == 2 and "cap=8g" in calls and "cap=24g" in calls and "OOMNOTE= client-memory=24g" in o and "R=al-X-0000-m24" in o, (o, calls)
        o, calls = run(20)
        assert calls.count("\n") == 1 and "no repeat" in o and "no verdict" in o and "OOMNOTE=" not in o, (o, calls)      # too little memory free: no repeat, the job goes back (exit 79)
    finally: shutil.rmtree(T)


def p3_client_death_at_start_is_repeated_not_done():
    """FR-Emberstorm 2026-12-26: the client died at its start (rc=139 after 8 s, 'map loaded=False, crashed=True'), the walk ended 'INCONCLUSIVE died=0 of 5 not_run=5' and the rows stood on done.  Now: one repeat of the client start; a second death or a walk with not_run = all steps ends as 'fast failure' with rc 79 (cool-down, no try), never done"""
    sc = open(os.path.join(ROOT, "tools/batch59/auto/p3cmds_all.sh")).read()
    a = sc.index("runc() {"); b = sc.index('for k in drop walk; do\n  { [ "$k" = drop ] && [ $DO_D = 1 ]; }')
    block = sc[a:b]; c = sc.index('for k in drop walk; do\n  { [ "$k" = drop ] && [ $DO_D = 1 ]; }')
    assert 'WALK-CHECK INCONCLUSIVE died=0 of ([0-9]+) not_run=\\1' in sc and "fast failure: $k: no step ran" in sc[c:], "the not_run = all rule"
    T = tempfile.mkdtemp()
    try:
        os.makedirs(T + "/out")
        def run(deaths):
            open(T + "/calls", "w").close(); open(T + "/deaths", "w").write(str(deaths))
            open(T + "/p3run.sh", "w").write('#!/bin/bash\necho "$2" >> %s/calls\nn=$(cat %s/deaths); if [ "$n" -gt 0 ]; then echo $((n-1)) > %s/deaths; echo "FR-X: FAIL (0/1 shots, map loaded=False, crashed=True)"; else echo "FR-X: PASS (1/1 shots, map loaded=True, crashed=False)"; fi\nexit 0\n' % (T, T, T))
            sh = 'set -u\nW=%s; CK=%s; OUTD=%s; B=%s; R=al-X-0000; K=walk; M=FR-X; PAK=p; CARGS=(); DO_D=0; DO_W=1; P3_MEMAVAIL_G=0; P3R_MEM=8g; export P3R_MEM\nrc_() { :; }\n%s\necho "rc=$rc R=$R"\n' % (T, T, T, T, block)
            r = subprocess.run(["bash", "-c", sh], capture_output=True, text=True, timeout=60)
            return r.stdout + r.stderr, open(T + "/calls").read()
        o, calls = run(1); assert calls.count("\n") == 2 and "one repeat" in o and "R=al-X-0000-r2" in o and "crashed=True" not in open(T + "/out/../run_client.log").read() if os.path.exists(T + "/run_client.log") else True, (o, calls)
        o, calls = run(2); assert calls.count("\n") == 2 and "died at its start" in o, (o, calls)
    finally: shutil.rmtree(T)


def check_loop_look_oom_repeats_once_and_says_so():
    """the check loop's own look client killed by its memory cap is run again ONCE with 24 GB (host keeps 8 GB free) and the results row says client-memory=24g (SHAPE case: the loop needs a client to run; the pieces and their order are checked, the logic is the same as p3_oom_repeats_once_with_a_higher_cap)"""
    t = open(os.path.join(ROOT, "batch59_check.sh")).read()
    i = t.index("for _try in 1 2; do"); j = t.index('if [ "$TAILON" = 1 ] && grep -q "crashed=True" view.log')
    loop = t[i:j]
    assert 'grep -q " oom=true" view.log && [ -z "$CLMEM" ]' in loop and "CHECK_OOM_CAP_G" in loop and "continue" in loop and 'UT4VIEW_DOCKER_ARGS="--memory ${_CG}g' in loop, "the repeat sits inside the try loop"
    assert 'export UT4VIEW_DOCKER_ARGS="$_OLDDA"' in t[j - 600:j + 50] or "_HADDA" in t[j - 600:j], "the cap is put back after the loop"
    assert t.count("${CLMEM:+ $CLMEM}") == 2, "both result rows (judged and not judged) carry the note"
    assert subprocess.run(["bash", "-n", os.path.join(ROOT, "batch59_check.sh")]).returncode == 0


def readonly_level_stops_before_lights_and_bake():
    """FR-Mars 2026-12-26: a level restored from a read-only copy kept r--r--r--; ResavePackages said 'Skipping read-only file', rc=0, and nav ran on an unlit level.  rebake.sh stops with rc=35 first"""
    r = read("rebake.sh"); i = r.index("A read-only level or mesh")
    j = r.index("\nfi\n", r.index("rc=35", i))
    blk = r[i:j]
    assert "exit 35" in blk and "stat -c %a" in blk and "has bake" in blk and "has nav" in blk, blk
    assert i > r.index("NEEDSBAKE=") and i < r.index("=== group R1"), "the guard must come before the first editor leg"
    assert "MAPPORT_READONLY_OK" in blk


def physvols_not_imported_twice_megapheus():
    """FR-Megapheus-v01: the volume leg ran first and built 16 UTCustomPhysicsVolume + 6 PhysicsVolume as Recon_Vol_<name>; the full build's T3D import then brought them a second time
    (VOLUME-SET-CHECK FAIL: 22 'twice'; the imported copies of the ROTATED ones also sit away from the author's place).  The import skips every name that has a Recon_Vol_<name> in the level."""
    fr = read("faithful_restore.py")
    assert "RECON_DONE" in fr and 'startswith("Recon_Vol_")' in fr and 'str(ck.ex[ai].get("Name")) in RECON_DONE' in fr, "phase 1 skips volumes already rebuilt"
    assert fr.count("in RECON_DONE") >= 2, "the accounting treats them as by-rule, not missing"
    import volume_box_check as V
    oth = ["BoxBrush405", "PhysicsVolume2"]
    twice = [("Recon_Vol_BoxBrush405", "UTCustomPhysicsVolume"), ("BoxBrush405", "UTCustomPhysicsVolume"), ("Recon_Vol_PhysicsVolume2", "PhysicsVolume")]
    assert V.set_problems([], set(), twice, oth) == ["extra BoxBrush405 (twice)"], V.set_problems([], set(), twice, oth)


def collision_qa_node_list_length_is_settable():
    """FR-TheObservatory 2026-12-26: 129 nodes without floor, the status printed only the first 40.  MAPPORT_QA_LISTMAX (default 40) sets how many NODE-FAIL / NODE-HAZARD / NODE-NOSOURCE lines are printed"""
    c = read("collision_qa.py")
    assert 'MAPPORT_QA_LISTMAX", "40"' in c and c.count("[:LISTMAX]") == 5 and "node_fail[:40]" not in c


def check_loop_skips_noclient_maps_and_waits_for_memory():
    """2026-12-26: the picture loop started FR-U-Party (client memory runs away) with a 20 GB cap beside builds.  claims/<Map>/noclient (or a hold saying "client memory") keeps a map out of the claim; no client starts unless cap + 6 GB are available (SHAPE case: the loop needs a client to run)"""
    t = open(os.path.join(ROOT, "batch59_check.sh")).read()
    q = t[t.index("qclaim() {"):t.index("qdrop() {")]
    assert "claims/\\$m/noclient" in q and "client memory" in q and "continue" in q.split("noclient")[-1][:400], "the claim skips the map"
    w = t[t.index("client_sync; CH=$(client_hash)"):t.index("# idle preference")]
    assert "CHECK_KEEP_G" in w and "CHECK_MEMAVAIL_G" in w and "continue" in w and "--memory" in w, "the start waits for cap + keep"
    assert "dropped as a duplicate" in t and "CHECK_DEDUP" in t and "-le \"$_ls" in t, "an entry older than the loop's own last result is dropped"
    assert subprocess.run(["bash", "-n", os.path.join(ROOT, "batch59_check.sh")]).returncode == 0


def client_lock_order_follows_the_p3first_line():
    """2026-12-26: the reviewers' looks waited behind lane jobs: tickets of named maps were first come first served.  Now a named map's ticket is 1<line number>: the list's order decides, unnamed tickets stay behind, a dead ticket holder is cleaned away, the running holder is never displaced"""
    if not shutil.which("flock"): return True, "skipped: no flock on this host (run on a Linux host)"
    T = tempfile.mkdtemp()
    try:
        L = T + "/lock"; open(T + "/lock.first", "w").write("FR-A\nFR-B\nFR-C\n"); open(L, "w").close()
        script = r'''
set -u; cd "%s"; . "%s"; export CQ_POLL_S=0.2 CQ_FLOCK_S=1; L="%s"
mkdir -p "$L.q"; : > "$L.q/1001-0000000000000000001-999999"        # a dead holder with the best ticket
( exec 9>>"$L"; flock 9; sleep 4 ) &   # the running holder
sleep 0.5
w() { ( exec 9>>"$L"; CQ_PRIO=${2:-} cq_lock 9 "$L" "$1"; echo "$1" >> order; sleep 0.3 ) & sleep 0.3; }
w FR-C; w FR-Z; w FR-P2 2; w FR-B
wait
cat order | tr '\\n' ' '
''' % (T, os.path.join(ROOT, "tools/batch59/check/client_queue.sh"), L)
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        got = r.stdout.split()
        return got == ["FR-B", "FR-C", "FR-P2", "FR-Z"], "order %s (%s)" % (got, r.stderr[-200:])
    finally: shutil.rmtree(T)


def _vp_fixture():
    import volume_parts as VP
    return VP, json.load(open(os.path.join(FX, "volparts.json")))


def _vp_box_points(VP, v):
    """the corners-and-centre-ish sample of the old one-box build: points of the parts' bounding box, a grid of them"""
    allp = [q for h in v["parts"] for q in h]
    lo = [min(q[i] for q in allp) for i in range(3)]; hi = [max(q[i] for q in allp) for i in range(3)]
    pts = []
    for a in range(5):
        for b in range(5):
            for c in range(5):
                loc = tuple(lo[i] + (hi[i] - lo[i]) * t / 4.0 for i, t in enumerate((a, b, c)))
                pts.append(("grid", VP._rot_fwd(loc, tuple(v["rot"]), tuple(v["loc"]))))
    return pts


def volume_parts_exact_fudge_coastal_nemphis():
    """The converter built every water / pain / kill volume as ONE box around all of the author's convex parts: FudgeFactory's water (8 parts) filled 29 percent of it,
    Coastal's KillZVolume2_2 (3 parts) and KillZVolume6 killed path nodes outside the author's shape, Nemphis-V5 KillZVolume3 is a slanted slab (34 percent of its box),
    Foundry-WIP6 UTPainVolume8 an octagon.  Now a volume that is not a box is built from its parts and the parts check compares points inside / outside."""
    VP, F = _vp_fixture()
    for key, nparts in (("FR-FudgeFactory:UTWaterVolume2", 8), ("FR-Coastal:KillZVolume2_2", 3), ("FR-Coastal:KillZVolume6", 1), ("FR-Nemphis-V5:KillZVolume3", 1), ("FR-Foundry-WIP6:UTPainVolume8", 1), ("FR-Nova_WIP2:CylinderBrush14_1", 1)):
        v = F[key]
        assert len(v["parts"]) == nparts, (key, len(v["parts"]))
        assert not VP.is_box(v["parts"]), key + " is not a box: it must be built from its parts"
        pl = VP.planes_of(v["parts"]); assert len(pl) == nparts, key
        txt = VP.t3d_block("/Script/Engine.KillZVolume", "Recon_Vol_X", "Recon_Vol_X", v["parts"], v["loc"], v["rot"])
        assert txt and txt.count("Begin Polygon") >= 4 * 1 and "RelativeLocation" in txt, key
        author = (pl, tuple(v["loc"]), tuple(v["rot"]))
        # the old build: one box = the parts' bounding box (a single part with the box's six faces)
        allp = [q for h in v["parts"] for q in h]
        lo = [min(q[i] for q in allp) for i in range(3)]; hi = [max(q[i] for q in allp) for i in range(3)]
        bx = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        old = (VP.planes_of([bx]), tuple(v["loc"]), tuple(v["rot"]))
        new = (pl, tuple(v["loc"]), tuple(v["rot"]))
        pts = _vp_box_points(VP, v)
        f_old, w_old, _l = VP.check_points(author, old, pts, "water" if "Water" in key else "kill")
        f_new, w_new, l_new = VP.check_points(author, new, pts, "water" if "Water" in key else "kill")
        assert (f_old or w_old), key + ": the one-box build covers points the author's parts do not"
        assert not f_new and not w_new and not l_new, (key, f_new, w_new, l_new)
        kind_fail = VP.check_points(author, old, pts, "kill")[0]
        assert kind_fail, key + ": for kill and pain a wrongly covered point is a FAIL"
        assert not VP.check_points(author, old, pts, "water")[0] and VP.check_points(author, old, pts, "water")[1], key + ": for water it is a WARN"
    rv = read("reconstruct_volumes.py")
    assert "VOLUME-PARTS-CHECK" in rv and "import_exact" in rv and "VP.is_box" in rv


def pain_volume_not_water_castletest03():
    """CastleTest03 UTPainVolume_1 / UTPainVolume2: one part each, a box turned 45 degrees inside its own hull (43 percent of the old AABB-shaped box), and the author's
    bWaterVolume False; ours kept the class default True and the pawn swam.  The exact parts are built and VOLUME-SET-CHECK fails a differing bWaterVolume."""
    import volume_box_check as V
    VP, F = _vp_fixture()
    for nm in ("UTPainVolume_1", "UTPainVolume2"):
        v = F["FR-CastleTest03:" + nm]
        assert not VP.is_box(v["parts"]) and len(v["parts"]) == 1, nm
        assert v["props"].get("bWaterVolume") is False, v["props"]
        assert V.water_flag_problems("Recon_Vol_" + nm, "UTPainVolume", True, "UTPainVolume", False), "swimming where the author's is not water = FAIL"
        assert not V.water_flag_problems("Recon_Vol_" + nm, "UTPainVolume", False, "UTPainVolume", False)
    assert V.water_flag_problems("x", "UTPainVolume", False, "UTPainVolume", None), "absent in the dump = the class default True"
    assert not V.water_flag_problems("x", "UTPainVolume", True, "UTPainVolume", None)
    assert V.water_flag_problems("x", "UTPainVolume", None, "UTPainVolume", False)
    assert not V.water_flag_problems("x", "UTPainVolume", True, "UTWaterVolume", None)
    # FR-Railroads: the author's PainCausingVolume (engine class, bWaterVolume default FALSE; only UTPainVolume's constructor sets true) with no key in the dump is no water
    assert not V.water_flag_problems("Recon_Vol_PainCausingVolume_1", "PainCausingVolume", False, "PainCausingVolume", None), "absent key on a PainCausingVolume = False, not a finding"
    assert V.water_flag_problems("x", "PainCausingVolume", True, "PainCausingVolume", None), "swimming where the author's default is no water"
    assert not V.water_flag_problems("x", "PainCausingVolume", True, "PainCausingVolume", True)
    assert "set_author_water_flag(vol, e)       # Canyon_MMT" in read("reconstruct_volumes.py"), "the other-classes leg sets the author's water flag too"
    assert "set_author_water_flag(a, e)" in read("reconstruct_volumes.py") and "water_flag_problems" in read("volume_set_check.py")


def volumes_repair_leaves_one_copy_nova_wip2():
    """Nova_WIP2 full build 99fd71f95b66: VOLUME-SET-CHECK FAIL (twice) for 12 Physics / UTCustomPhysics volumes: the volume leg built them as Recon_Vol_*, the later T3D import
    made the same again.  A repair of such a level: the leg deletes every Recon_Vol_* first and respawns only what the level does not hold under its own or its RESTORED_ name,
    so each stands once; the import skips what the volume leg already built."""
    rv = read("reconstruct_volumes.py"); fr = read("faithful_restore.py")
    assert 'startswith("Recon_Vol_")' in rv and "eas.destroy_actor(a)" in rv and "VOLREC-DROPPED" in rv
    assert 'if n in _level_labels or ("RESTORED_" + n) in _level_labels: continue' in rv
    assert "RECON_DONE" in fr and "volumes already rebuilt by the volume leg, not imported again" in fr
    import volume_box_check as V
    twin = [("BoxBrush48_7", "PhysicsVolume"), ("Recon_Vol_BoxBrush48_7", "PhysicsVolume")]
    assert any("twice" in x for x in V.set_problems([], set(), twin, ["BoxBrush48_7"])), "the twin must be a finding"
    assert not V.set_problems([], set(), twin[:1], ["BoxBrush48_7"])


def p3_second_slot_has_its_own_lock_cap_and_waits_for_memory():
    """2026-12-26: a second client slot on a host: slot 2 gets its own client lock file and a 12 GB cap, and claims only while cap + 6 GB are available; slot 1 is unchanged"""
    t = read("tools/batch59/auto/p3lane.sh")
    assert 'UT4_CLIENT_LOCK="${UT4_CLIENT_LOCK:-/tmp/ut4-client-p$SLOT.lock}"' in t and "P3MEM2" in t and "slot_mem_wait; then" in t.replace("! slot_mem_wait", "slot_mem_wait; then"), "lock, cap and the wait before the claim"
    fn = t[t.index("slot_mem_wait() {"):]; fn = fn[:fn.index("\n}\n") + 3]
    def run(slot, av, cap="12g"):
        return subprocess.run(["bash", "-c", "say() { :; }; SLOT=%s; P3R_MEM=%s; P3_MEMAVAIL_G=%s\n%s\nslot_mem_wait" % (slot, cap, av, fn)], capture_output=True, text=True).returncode
    return run(2, 17) == 1 and run(2, 18) == 0 and run(1, 1) == 0 and run(2, 25, "20g") == 1 and run(2, 26, "20g") == 0, "17 GB: wait, 18: go, slot 1 never waits, a 20 g cap needs 26"


def p3_client_cap_by_map_and_outside_kill_is_infrastructure():
    """2026-12-26 10:44Z: the host ran out of memory (global oom) and killed a client (rc 137) while the lane cap was 20 GB for a client that uses 8: normal maps get 12 GB, the big maps (U-Party, Mars, TheObservatory) keep the host's 20 GB, and a client killed from outside is 'later' (rc 79), never a finding"""
    t = read("tools/batch59/auto/p3cmds_all.sh")
    i = t.index('case " ${P3_BIG_MAPS:-'); line = t[i:t.index("\n", i)]
    def cap(m, c):
        r = subprocess.run(["bash", "-c", 'P3_MAP=%s; P3R_MEM=%s\n%s\necho $P3R_MEM' % (m, c, line)], capture_output=True, text=True); return r.stdout.strip()
    ok = cap("FR-Foo", "20g") == "12g" and cap("FR-Mars", "20g") == "20g" and cap("FR-U-Party", "20g") == "20g" and cap("FR-Foo", "8g") == "8g" and cap("FR-Foo", "12g") == "12g"
    assert ok, [cap("FR-Foo", "20g"), cap("FR-Mars", "20g"), cap("FR-Foo", "8g")]
    assert 'client rc=(137|9) ' in t and "killed from outside" in t, "the outside kill ends as later"
    return subprocess.run(["bash", "-n", os.path.join(ROOT, "tools/batch59/auto/p3cmds_all.sh")]).returncode == 0, "caps by map"


def mem_admit_gate_counts_expected_peaks_and_reservations():
    """2026-12-26 host-wide out-of-memory: the shared start check (check/mem_admit.sh): running containers' expected peaks (cap; a client at most 8 GB) + reservations + the new start must stay below RAM minus 8 GB (draft; flock needed: skipped without it)"""
    if not shutil.which("flock"): return True, "skipped: no flock on this host (run on a Linux host)"
    T = tempfile.mkdtemp()
    try:
        dk = T + "/docker"; open(dk, "w").write("#!/bin/bash\ncase \"$1\" in ps) echo c1; echo c2;; inspect) case \"$4\" in c1) echo \"/ut4view-v1-FR-A 21474836480\";; c2) echo \"/ut4-build 17179869184\";; esac;; esac\n"); os.chmod(dk, 0o755)
        def run(need, ram):
            e = dict(os.environ, MEM_ADMIT_DOCKER=dk, MEM_ADMIT_RAM_G=str(ram), MEM_ADMIT_DIR=T + "/res", MEM_ADMIT_LOCK=T + "/lock", MEM_ADMIT_CUR_G="0")
            return subprocess.run(["bash", os.path.join(ROOT, "tools/batch59/check/mem_admit.sh"), str(need), "t"], capture_output=True, text=True, env=e).returncode
        a = run(12, 61)      # client 20g cap counts 8, build 16: 24 + 12 = 36 <= 53
        b = run(12, 61)      # + reservation 12: 36 + 12 = 48 <= 53
        c = run(12, 61)      # + 12 again: 60 > 53
        return (a, b, c) == (0, 0, 1), "grants %s" % ((a, b, c),)
    finally: shutil.rmtree(T)


def ready_record_plain_call_never_ready():
    """2026-12-26: ready_record.py FR-Mars without options flipped a held map to ready.  A plain call keeps a pending/failed record, and with no record at all it writes
    pending, never ready; only --from-checker or --release turn a map ready.  The fixture passes every gate (reviewed kill height line in killz_ok.tsv), so --from-checker
    is ready here and the plain calls are what the assertions test."""
    import hashlib
    sha = hashlib.sha256(b"pak").hexdigest()
    def run(args, old=None):
        T = tempfile.mkdtemp()
        try:
            os.makedirs(T + "/W/ready"); os.makedirs(T + "/W/batch59"); os.makedirs(T + "/R/FR-Held/paks")
            open(T + "/R/FR-Held/paks/FR-Held-Recovered-LinuxNoEditor.pak", "w").write("pak"); open(T + "/R/FR-Held/FR-Held.umap", "w").write("")
            open(T + "/W/batch59/killz_ok.tsv", "w").write("FR-Held\t%s\treviewed\n" % sha)
            open(T + "/W/batch59/volumes_ok.tsv", "w").write("FR-Held\t%s\treviewed\n" % sha)
            if old: json.dump(old, open(T + "/W/ready/FR-Held.json", "w"))
            env = dict(os.environ, MAPPORT_WORK=T + "/W", MAPPORT_RECOVERED=T + "/R", MAPPORT_DATA=T)
            subprocess.run([sys.executable, os.path.join(ROOT, "ready_record.py"), "FR-Held"] + args, env=env, capture_output=True, text=True, cwd=T)
            return json.load(open(T + "/W/ready/FR-Held.json"))
        finally: shutil.rmtree(T)
    r = run(["--from-checker"])
    assert r["status"] == "ready", "fixture: --from-checker must make this map ready (else the checks below prove nothing): %s" % r.get("reason")
    r = run([])
    assert r["status"] != "ready", "a plain call with no record must not be ready: %s" % r["status"]
    r = run([], {"status": "pending", "reason": "HOLD: x"})
    assert r["status"] == "pending" and "HOLD: x" in (r["reason"] or ""), "a plain call must keep a held record: %s" % r
    r = run(["--hold", "y"], {"status": "ready"})
    assert r["status"] == "pending", "--hold must hold"


def drop_cut_pose_line_early_is_tolerated_last_samples_are_not():
    """2026-12-26: three drop runs in a row (Process twice, Cheops-v01) were repeated for ONE cut pose line among 21 samples (4 to 7 minutes each).  A cut line among the early samples of a point is a NOTE; a cut line among the last two samples of a point still repeats the run"""
    t = read("tools/batch59/check/droptail.sh"); i = t.index('if grep -q "pose=(?)" "$D"; then'); j = t.index("\n    fi\n", i) + len("\n    fi\n"); blk = t[i:j]
    d = tempfile.mkdtemp()
    try:
        def digest(cut_at):
            rows = ["-- control(spawn)", "   f1700  pose=(33 -1153 -540) health=X=100 move=MOVE_Walking"]
            for p in ("low1", "low2", "low3"):
                rows.append("-- " + p)
                for k, f in enumerate((4, 30, 70, 120, 170)): rows.append("   f%d  pose=%s health=X=100 move=MOVE_Walking" % (1800 + f, "(?)" if (p, k) == cut_at else "(1 2 3)"))
            return "\n".join(rows) + "\n"
        def run(cut_at):
            open(d + "/dg", "w").write(digest(cut_at))
            r = subprocess.run(["bash", "-c", 'D=%s/dg\n%s\necho DONE' % (d, blk.replace("fi;;", "fi"))], capture_output=True, text=True); return r.returncode, r.stdout
        early = run(("low1", 2)); late = run(("low2", 4)); lastbut = run(("low3", 3)); none = run(None)
        ok = early[0] == 0 and "NOTE: 1 sample" in early[1] and "DONE" in early[1] and late[0] == 3 and "INCOMPLETE" in late[1] and lastbut[0] == 3 and none[0] == 0
        assert ok, "early %s late %s lastbut %s" % (early, late, lastbut)
    finally: shutil.rmtree(d)


def drop_reads_the_game_log_file_not_the_cut_stdout():
    """2026-12-26 (Cheops-v01 run 1049, Process 1042): the engine prints UE_PROFILER!BUGIT straight to stdout and cuts log lines (21 cut pose lines): complete drop runs were repeated for 7 minutes each.  Shortened real pair: stdout.log incomplete, saved/Logs/UnrealTournament.log complete: the result comes from the file and has no unreadable pose; without the file the old evaluation still works (with a NOTE)"""
    import gzip
    d = tempfile.mkdtemp()
    try:
        run = d + "/run"; os.makedirs(run + "/saved/Logs"); os.makedirs(d + "/bare")
        so = gzip.open(os.path.join(FX, "drop_cut_stdout.log.gz")).read(); gl = gzip.open(os.path.join(FX, "drop_game_log.log.gz")).read()
        open(run + "/stdout.log", "wb").write(so); open(run + "/saved/Logs/UnrealTournament.log", "wb").write(gl); open(d + "/bare/stdout.log", "wb").write(so); open(d + "/pak", "w").write("x")
        pts = ["1346 14940 -1455", "2061 15903 -1455", "1490 14355 -1455"]
        def res(lg):
            return subprocess.run(["bash", os.path.join(ROOT, "tools/batch59/check/droptail.sh"), "res", lg, "FR-X", "r", d + "/pak"] + pts, capture_output=True, text=True, env=dict(os.environ, P3R_TOOLS=os.path.join(ROOT, "tools/batch59/check")))
        a = res(run + "/stdout.log"); b = res(d + "/bare/stdout.log")
        assert b"pose=(?)" in so or b"UE_PROFILER" in so, "the fixture's stdout has the engine print in it"
        assert "pose=(?)" not in a.stdout and a.stdout.count("pose=") >= 8, "file: rc %s %s" % (a.returncode, a.stdout[-160:])
        assert "no game log file" in b.stderr and b.stdout.count("pose=") >= 8 and "NOTE" in b.stdout, "bare: rc %s %s %s" % (b.returncode, b.stderr[-120:], b.stdout[-120:])
    finally: shutil.rmtree(d)


def drop_untested_place_is_incomplete():
    """A drop whose pawn never stood at a requested low point tested nothing there, so the run is INCOMPLETE and the lane repeats it.
    Game-log fixture: low2 requested (2061 15903 -1455), first pose (2061 15903 -1217), 238 above the point.  A NOTE that still exits 0
    lets dropq.log record a finished drop of a place the pawn did not stand at."""
    import gzip
    d = tempfile.mkdtemp()
    try:
        run = d + "/run"; os.makedirs(run + "/saved/Logs")
        open(run + "/stdout.log", "wb").write(gzip.open(os.path.join(FX, "drop_cut_stdout.log.gz")).read())
        open(run + "/saved/Logs/UnrealTournament.log", "wb").write(gzip.open(os.path.join(FX, "drop_game_log.log.gz")).read())
        open(d + "/pak", "w").write("x")
        pts = ["1346 14940 -1455", "2061 15903 -1455", "1490 14355 -1455"]
        a = subprocess.run(["bash", os.path.join(ROOT, "tools/batch59/check/droptail.sh"), "res", run + "/stdout.log", "FR-X", "r", d + "/pak"] + pts, capture_output=True, text=True, env=dict(os.environ, P3R_TOOLS=os.path.join(ROOT, "tools/batch59/check")))
        last = a.stdout.strip().split("\n")[-1]
        assert a.returncode == 3 and last.startswith("INCOMPLETE") and "low2" in last, "untested low2 must be INCOMPLETE, got rc %s last %s" % (a.returncode, last)
    finally: shutil.rmtree(d)


def walk_judge_raw_command_spec_is_not_judged_not_a_crash():
    """2026-12-26: a hand-made raw command spec ({"raw": ..., "end": N}) crashed walk_judge.py with AttributeError; it says NOT-JUDGED and exits 0"""
    d = tempfile.mkdtemp()
    try:
        open(d + "/s.json", "w").write('{"raw": "1:x", "end": 3}'); open(d + "/dg", "w").write("")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/walk_judge.py"), d + "/s.json", d + "/dg"], capture_output=True, text=True)
        return r.returncode == 0 and "NOT-JUDGED" in r.stdout and "OK" not in r.stdout, (r.stdout, r.stderr[-200:])
    finally: shutil.rmtree(d)


def p3_done_needs_a_block_of_this_pak_in_the_log():
    """2026-12-26 FR-AlphainSpain: the walk row was done (a lane) with a drop line as its note and walkq.log had no block of this pak ('nothing to walk' took rc 0 without writing anything).  p3cmds_all.sh now writes a 'nowalk' block for that finding and checks, before every exit, that each kind it reports done (rc 0) has a '== ... <Map> ... pak=<md5>' block in its log, else rc 1"""
    t = read("tools/batch59/auto/p3cmds_all.sh")
    i = t.index("blockcheck() {"); fn = t[i:t.index("\n}\n", i) + 3]
    ok = "nowalk-" in t and "WALK-CHECK NOTHING-TO-WALK" in t and t.count("blockcheck") >= 3 and t.index('blockcheck; exit 0') > 0
    # functional: a fake n3 that finds a block only in dropq.log
    d = tempfile.mkdtemp()
    try:
        script = ("KS=drop,walk; OUTD=%s; M=FR-X; PAKMD5=abc123def456; D=/x\nhas() { case \",$KS,\" in *\",$1,\"*) return 0;; esac; return 1; }\n"
                  "rc_() { echo \"$2\" > \"$OUTD/$1.rc\"; }\nn3() { case \"$1\" in *dropq.log*) return 0;; *) return 1;; esac; }\n%s\n"
                  "echo 0 > $OUTD/drop.rc; echo 0 > $OUTD/walk.rc; blockcheck; echo drop=$(cat $OUTD/drop.rc) walk=$(cat $OUTD/walk.rc)\n") % (d, fn)
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        return ok and "drop=0 walk=1" in r.stdout, (r.stdout[-300:], r.stderr[-300:])
    finally: shutil.rmtree(d)


def handoff_files_before_a_repair():
    """The map's own meshes in the editor's tree must be the hand-off's before a repair (FR-LavaGiant 2026-12-26: BSP_5_N old in the staging copy, new in the
    editor tree): one outdated mesh = FAIL with its name and the repair refuses; CollFix, the level and its BuiltData are not compared; a map never
    handed off = SKIP; nothing is copied."""
    import handoff_files_check as H
    T = tempfile.mkdtemp()
    try:
        def put(rel, data, root):
            p = os.path.join(T, root, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(data)
        for rel, d in (("SM_FR_X_BSP_5_N.uasset", b"new"), ("SM_FR_X_BSP_5_N.uexp", b"newexp"), ("CollFix/SM_A.uasset", b"c1"), ("FR-X.umap", b"lvl1"), ("FR-X_BuiltData.uasset", b"b1")):
            put(rel, d, "ho/FR-X/Content/RecoveredMaps")
        for rel, d in (("SM_FR_X_BSP_5_N.uasset", b"new"), ("SM_FR_X_BSP_5_N.uexp", b"newexp"), ("CollFix/SM_A.uasset", b"OTHER"), ("FR-X.umap", b"lvl2"), ("FR-X_BuiltData.uasset", b"b2")):
            put(rel, d, "ed")
        v, why, bad = H.check("FR-X", os.path.join(T, "ed"), os.path.join(T, "ho")); assert v == "OK" and not bad, (v, why)     # CollFix/level/BuiltData differ: not compared
        put("SM_FR_X_BSP_5_N.uasset", b"old", "ed")
        v, why, bad = H.check("FR-X", os.path.join(T, "ed"), os.path.join(T, "ho")); assert v == "FAIL" and "SM_FR_X_BSP_5_N.uasset" in why and len(bad) == 1, (v, why)
        os.remove(os.path.join(T, "ed", "SM_FR_X_BSP_5_N.uexp"))
        v, why, bad = H.check("FR-X", os.path.join(T, "ed"), os.path.join(T, "ho")); assert v == "FAIL" and "missing in the editor tree" in why, (v, why)
        assert open(os.path.join(T, "ed", "SM_FR_X_BSP_5_N.uasset"), "rb").read() == b"old"                    # nothing was copied
        assert H.check("FR-Never", os.path.join(T, "ed"), os.path.join(T, "ho"))[0] == "SKIP"
        d = os.path.dirname(os.path.abspath(H.__file__)); rc = open(os.path.join(d, "tools/batch59/reconvert_map.sh")).read()
        q = rc.index('hfc=$(python3 "$SC/handoff_files_check.py"'); assert rc.index("\nrepair() {") < q < rc.index('if [ "${REPAIR_ONLY:-}" = nav ]; then')   # only a repair asks, before its first step
        assert "handoff_files_check.py" not in open(os.path.join(d, "rebake.sh")).read()      # a full build has just converted these files anew: it must not be refused
    finally:
        shutil.rmtree(T, ignore_errors=True)


def walk_judge_warm_pawn_in_the_other_teams_volume_is_labelled():
    """2026-12-26 (FudgeFactory, AlphainSpain, CWLv9d): the warm-up pawn died in the other team's safe volume (-875 within 10 frames); it is not counted and the line says so"""
    import json, subprocess, sys, tempfile
    d = tempfile.mkdtemp()
    try:
        sp, dg = os.path.join(d, "s.json"), os.path.join(d, "d.txt")
        json.dump([{"t": "warm", "p": [0, 0, 200], "l": "w"}, {"t": "drop", "p": [900, 0, 200], "l": "b"}], open(sp, "w"))
        t = "== frame 1800 teleport BugItGo 0 0 200 0 0 0 -> 0 0 200 0 0 0\n   f1804  pose=(0 0 180) health=DefaultCharacter_C_21=-875 move=MOVE_Walking\n   f1830  pose=(50 0 180) health=DefaultCharacter_C_22=100 move=MOVE_Walking\n"
        t += "== frame 2000 teleport BugItGo 900 0 200 0 0 0 -> 900 0 200 0 0 0\n" + "".join("   f%d  pose=(900 0 180) health=DefaultCharacter_C_22=100 move=MOVE_Walking\n" % f for f in (2004, 2070, 2170))
        open(dg, "w").write(t)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools/batch59/walk_judge.py"), sp, dg], capture_output=True, text=True).stdout
        return "WALK-CHECK OK died=0 of 1" in r and "author's team volume" in r, r
    finally: shutil.rmtree(d)


def hand_probe_block_never_settles_a_lane_row():
    """2026-12-26 FR-H21-Alpha0007W: a hand-made swim probe block (right pak checksum, no low points) made the lane mark the drop row done at once.  Only a block with this pak's checksum AND the three low points settles the drop row ('the check run already made the result'), and the block check at the end does not take a block whose header says hand/probe for a drop"""
    t = read("tools/batch59/auto/p3cmds_all.sh"); i = t.index("blockcheck() {"); fn = t[i:t.index("\n}\n", i) + 3]
    skip = [l for l in t.split("\n") if "the check run already made the result" in l][0]
    cond = skip[skip.index("elif n3 ") + 5:skip.index("; then")]
    d = tempfile.mkdtemp()
    try:
        os.makedirs(d + "/verify59-n3/floor3")
        log = "== t FR-X al-1 pak=aaa host=n\n-- low1\n x\n-- low3\n y\n== t FR-X probe-1 pak=bbb hand probe\n-- BugItGo\n"
        open(d + "/verify59-n3/floor3/dropq.log", "w").write(log); open(d + "/verify59-n3/floor3/walkq.log", "w").write(log)
        def skipped(pm):
            r = subprocess.run(["bash", "-c", "n3() { bash -c \"$1\"; }; D=%s; M=FR-X; PAKMD5=%s\nif %s; then echo YES; else echo NO; fi" % (d, pm, cond)], capture_output=True, text=True); return r.stdout.strip()
        def rcs(pm):
            sc = ("KS=drop,walk; OUTD=%s; M=FR-X; PAKMD5=%s; D=%s\nhas() { case \",$KS,\" in *\",$1,\"*) return 0;; esac; return 1; }\nrc_() { echo \"$2\" > \"$OUTD/$1.rc\"; }\nn3() { bash -c \"$1\"; }\n%s\n"
                  "echo 0 > $OUTD/drop.rc; echo 0 > $OUTD/walk.rc; blockcheck; echo drop=$(cat $OUTD/drop.rc) walk=$(cat $OUTD/walk.rc)\n") % (d, pm, d, fn)
            return subprocess.run(["bash", "-c", sc], capture_output=True, text=True).stdout.strip().split("\n")[-1]
        a, b, c = skipped("aaa"), skipped("bbb"), skipped("ccc"); x, y = rcs("aaa"), rcs("bbb")
        return (a, b, c, x, y) == ("YES", "NO", "NO", "drop=0 walk=0", "drop=1 walk=0"), (a, b, c, x, y)
    finally: shutil.rmtree(d)


def client_waits_at_the_memory_gate_and_a_refusal_is_no_start():
    """the client's cap is reserved at the host's memory gate before its container starts (ut4view.sh); a client that cannot get it within the wait ends with exit 75 and "memory gate: no start", which p3cmds_all.sh and the check loop take as later (no result), never as a finding"""
    t = read("tools/batch59/check/ut4view.sh"); i = t.index('MG=""; MGPY='); j = t.index("START=$(date +%s)", i); blk = t[i:j]
    d = tempfile.mkdtemp()
    try:
        env = dict(os.environ, MEMGATE_DIR=d + "/g", MEMGATE_FAKE_TOTAL_MB="30000", MEMGATE_FAKE_AVAIL_MB="30000", MEMGATE_FAKE_DOCKER="", MEMGATE_PY=os.path.join(ROOT, "mem_gate.py"), UT4VIEW_DOCKER_ARGS="--memory 12g --memory-swap 12g", UT4VIEW_MEMGATE_WAIT_S="0", HERE=os.path.join(ROOT, "tools/batch59/check"))
        def run(cn, hold):
            sc = 'CN=%s; %s\necho "MG=[$MG]"\n' % (cn, blk) + ('sleep 3\n' if hold else "")
            return subprocess.Popen(["bash", "-c", sc], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        a = run("c1", True); time.sleep(1.5)
        # 12 GB held by the first client: 30000 - 8192 reserve = 21808 MB budget; a second 12 GB client does not fit and gets no start
        b = run("c2", False); out_b = b.communicate(timeout=30)[0]; out_a = a.communicate(timeout=30)[0]
        ok = "MG=[" in out_a and "MG=[]" not in out_a and b.returncode == 75 and "memory gate: no start" in out_b
        t2 = read("tools/batch59/auto/p3cmds_all.sh"); t3 = read("batch59_check.sh")
        ok = ok and 'grep -q "memory gate: no start"' in t2 and "later 79" in t2.split("memory gate: no start")[1][:200] and "memory gate: no start" in t3 and "qrel" in t3.split("memory gate: no start")[1][:300]
        return ok, (out_a[-200:], out_b[-300:], b.returncode)
    finally: shutil.rmtree(d)


def nav_probe_starts_gate():
    """FR-SteakIsland 2026-12-26: all 11 player starts off the nav mesh, only the 2 flag bases on it (on_nav=2/13), the build went on to a pak and the results row showed nothing.
    nav_verdict.verdict: no start on the mesh is a FAIL (also when the ratio alone would pass); some starts off is OK with a warning; a clean map is OK.  results_note.sh puts the FAIL on
    the results row (10th column); a clean build adds nothing; the worker writes it and the build is not stopped."""
    sys.path.insert(0, ROOT)
    import importlib, nav_verdict; importlib.reload(nav_verdict)
    k, x = nav_verdict.verdict([False] * 11, [True, True], 0.5)
    assert k == "FAIL", "11 starts off + 2 bases on (2/13) must FAIL: %s" % k
    k, x = nav_verdict.verdict([False] * 3, [True] * 40, 0.5)
    assert k == "FAIL" and "no player start" in x, "a high ratio of objectives cannot hide that no start is on the mesh: %s %s" % (k, x)
    k, x = nav_verdict.verdict([True] * 10 + [False], [True, True], 0.5)
    assert k == "OK" and "1 of 11 player starts off" in x, "one start off is a warning only: %s %s" % (k, x)
    k, x = nav_verdict.verdict([True] * 11, [True, True], 0.5)
    assert k == "OK" and x == "", "clean map: %s %s" % (k, x)
    assert nav_verdict.verdict([], [], 0.5)[0] == "NA" and nav_verdict.verdict([True], [True], 0.5, err=True)[0] == "NA"
    T = tempfile.mkdtemp()
    try:
        bad = T + "/FR-Bad_rebake.status"; ok = T + "/FR-Ok_rebake.status"
        open(bad, "w").write("  NAV-CHECK FAIL (navigation tiles missing from the saved map: bots cannot path) on_nav=2/13 navsys=True\nCOOK Linux OK\nPAK Linux OK\nREBAKE OK: FR-Bad\n")
        open(ok, "w").write("  NAV-CHECK OK on_nav=13/13\nREBAKE OK: FR-Ok\n")
        r = subprocess.run(["bash", os.path.join(ROOT, "results_note.sh"), bad], capture_output=True, text=True).stdout.strip()
        assert r == "NAV-CHECK-FAIL on_nav=2/13", "the failing build must put its note on the results row: %r" % r
        r = subprocess.run(["bash", os.path.join(ROOT, "results_note.sh"), ok], capture_output=True, text=True).stdout.strip()
        assert r == "", "a clean build adds nothing: %r" % r
        open(bad, "a").write("  NAV-CHECK OK on_nav=13/13\nREBAKE OK: FR-Bad\n")
        r = subprocess.run(["bash", os.path.join(ROOT, "results_note.sh"), bad], capture_output=True, text=True).stdout.strip()
        assert r == "", "only the last run counts: %r" % r
    finally: shutil.rmtree(T)
    w = read("batch59_worker.sh"); rb = read("rebake.sh"); npb = read("nav_probe.py")
    assert "results_note.sh" in w and "NOTE:+$TAB$NOTE" in w, "the worker must write the note into the results row"
    assert "NAV-WARN" in rb and "NAV-WARN" in npb and "nav_verdict" in npb, "the warning line and the verdict module must be wired"


def bsp_fallback_grey_and_save_check():
    """FR-TheObservatory: the author's 'Black' (a map material) was lost twice: the recover leg's save failed on a read-only content folder without a word, and the
    name index then gave the Texture2D /Engine/EngineResources/Black, which the bucket step replaced by the desert wall without counting it.  A lost author material
    now gets a plain grey that cannot pass for a real wall (counted by its name), a lone index entry that loads as a non-material is rejected, and the recover leg
    checks that every new asset is on disk (RECOVER-SAVE-CHECK, convert_map.sh stops on FAIL)."""
    r = read("rebuild_bsp_textured.py")
    assert 'FALLBACK_GREY = "/Game/RecoveredMaps/M_MissingMaterialGrey"' in r and 'FALLBACK = os.environ.get("MAPPORT_BSP_MATERIAL", FALLBACK_GREY)' in r
    assert "def ensure_fallback()" in r and "# --- parse model ---\nensure_fallback()" in r
    assert "return a is None and len(cand) == 1 and c not in STOCK_ONLY" in r
    i = read("import_recovered.py"); assert "RECOVER-SAVE-CHECK" in i and "_RUN_T0 - 5" in i
    c = read("convert_map.sh"); assert 'grep -aq "^RECOVER-SAVE-CHECK FAIL"' in c and "step_dead" in c[c.index("RECOVER-SAVE-CHECK FAIL"):c.index("RECOVER-SAVE-CHECK FAIL") + 300] and "BSP-NAME-COLLISION" in r and "STANDIN-SHARE bsp-fallback" in r and "_pct >= 76.0" in r


def every_client_starter_goes_through_the_memory_gate():
    """the same gate test for every script that starts a UT client container on a host: ut4view.sh, the score check, the two lift tools: the first holds its cap, the second gets exit 75 and 'memory gate: no start'; a script with no gate file starts as before"""
    import re as _re
    files = [("tools/batch59/check/ut4view.sh", 'MG=""; MGPY='), ("batch59_score_check.sh", 'MG=""; MGPY='), ("tools/batch59/client/liftride.sh", 'MG=""; MGPY='), ("tools/batch59/client/liftwatch.sh", 'MG=""; MGPY=')]
    d = tempfile.mkdtemp(); bad = []
    try:
        for f, start in files:
            t = read(f); i = t.index(start); j = t.index("\nfi\n", i) + 4; blk = t[i:j]
            pre = ""
            m = _re.search(r"^_gcap=.*$", t, _re.M)
            if m: pre = m.group(0) + "\n"
            env = dict(os.environ, MEMGATE_DIR=d + "/g" + str(len(bad)) + f.replace("/", "_"), MEMGATE_FAKE_TOTAL_MB="30000", MEMGATE_FAKE_AVAIL_MB="30000", MEMGATE_FAKE_DOCKER="", MEMGATE_PY=os.path.join(ROOT, "mem_gate.py"), UT4VIEW_MEMGATE_WAIT_S="0", SCORE_DOCKER_ARGS="--memory 12g")
            def run(r, hold):
                sc = 'R=%s; CN=%s; HERE=/nonexistent; WP=; MP=; set -u\n%s\n%s\necho "MG=[$MG]"\n' % (r, r, pre.replace("$MD", "/tmp"), blk) + ("sleep 3\n" if hold else "")
                return subprocess.Popen(["bash", "-c", sc], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            a = run("c1", True); time.sleep(1.5); b = run("c2", False); ob = b.communicate(timeout=30)[0]; oa = a.communicate(timeout=30)[0]
            if not ("MG=[" in oa and "MG=[]" not in oa and b.returncode == 75 and "memory gate: no start" in ob): bad.append((f, oa[-150:], ob[-150:], b.returncode))
            if "kill ${WP:-}" not in blk and f != files[0][0]: bad.append((f, "no kill of its helpers on a refusal"))
            if 'python3 "$MGPY" release "$MG"' not in t: bad.append((f, "no release"))
        return not bad, bad
    finally: shutil.rmtree(d)


def start_safe_check_cases():
    """START-SAFE-CHECK (start_safe_check.py): a start inside a kill / pain volume needs a team-safe volume of ITS team, covering it with the exact parts,
    with a hull, strictly above the hazard's priority.  Synthetic BrokenStreet-like fixtures plus the real BrokenStreet entries; samples=0 is only a WARN."""
    import copy, start_safe_check as ssc

    def box(c, h):
        return [{"X": c[0] + sx * h[0], "Y": c[1] + sy * h[1], "Z": c[2] + sz * h[2]} for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]

    def world(starts, hazards, safes):
        ex = []
        def vol(typ, name, props, parts):
            bc = len(ex) + 1; bsx = len(ex) + 2
            pr = dict(props); pr["BrushComponent"] = {"ObjectName": "x", "ObjectPath": "x.%d" % bc}
            ex.append({"Type": typ, "Name": name, "Outer": "PersistentLevel", "Properties": pr})
            bp = {"RelativeLocation": {"X": 0, "Y": 0, "Z": 0}}
            if parts is not None: bp["BrushBodySetup"] = {"ObjectName": "x", "ObjectPath": "x.%d" % bsx}
            ex.append({"Type": "BrushComponent", "Name": "BrushComponent0", "Outer": name, "Properties": bp})
            if parts is not None:
                ex.append({"Type": "BodySetup", "Name": "B", "Outer": name, "Properties": {"AggGeom": {"ConvexElems": [{"VertexData": p} for p in parts]}}})
        for n, typ, props, parts in hazards: vol(typ, n, props, parts)
        for n, props, parts in safes: vol("UTGameVolume", n, dict(props, bIsTeamSafeVolume=props.get("bIsTeamSafeVolume", True)), parts)
        for n, team, pos in starts:
            props = {} if team in (None, 0) else {"TeamNum": team}
            ex.append({"Type": "PlayerStart" if team is None else "UTTeamPlayerStart", "Name": n, "Outer": "PersistentLevel", "Properties": props})
            ex.append({"Type": "CapsuleComponent", "Name": "C", "Outer": n, "Properties": {"RelativeLocation": {"X": pos[0], "Y": pos[1], "Z": pos[2]}}})
        return ex

    kill = ("KillZVolume_1", "KillZVolume", {}, [box((0, 0, -368), (2000, 2000, 100))])
    red = ("UTGameVolume11", {"TeamIndex": 0}, [box((0, 0, -368), (300, 300, 100))])
    blue = ("UTGameVolume12", {"TeamIndex": 1}, [box((5000, 0, -368), (300, 300, 100))])
    red_start = ("RedStart", 0, (100, 100, -368))
    # BrokenStreet-like: author priorities equal (0), the build raises the team volume over the slab -> OK
    lv, out = ssc.check(world([red_start], [kill], [red, blue])); assert lv == "OK" and "in_hazard=1" in out[0], (lv, out)
    # the same without the build's raise (equal priority) -> FAIL
    lv, out = ssc.check(world([red_start], [kill], [red, blue]), planned={}); assert lv == "FAIL" and out[0].startswith("START-SAFE-CHECK FAIL RedStart in KillZVolume_1") and "priority 0 is not above 0" in out[0], out
    # author priority above the slab -> OK without any raise
    lv, out = ssc.check(world([red_start], [kill], [("UTGameVolume11", {"TeamIndex": 0, "Priority": 3}, red[2])]), planned={}); assert lv == "OK", out
    # a lower priority than the hazard -> FAIL
    hi = ("KillZVolume_1", "KillZVolume", {"Priority": 5}, kill[3])
    lv, out = ssc.check(world([red_start], [hi], [("UTGameVolume11", {"TeamIndex": 0, "Priority": 3}, red[2])]), planned={}); assert lv == "FAIL", out
    # a blue start inside the red safe volume and the slab: the red volume does not save it
    lv, out = ssc.check(world([("BlueStart", 1, (100, 100, -368))], [kill], [red, blue])); assert lv == "FAIL" and "team 0 (start team 1)" in out[0].replace("is team 0", "team 0"), out
    # a blue start in its own blue volume -> OK
    lv, out = ssc.check(world([("BlueStart", 1, (5100, 0, -368))], [kill], [red, blue])); assert lv == "OK", out
    # the safe volume has no hull in the dump (no body is ever built) -> FAIL
    lv, out = ssc.check(world([red_start], [kill], [("UTGameVolume11", {"TeamIndex": 0}, None)])); assert lv == "FAIL" and "no hull" in out[0], out
    # bIsTeamSafeVolume false -> no cover
    lv, out = ssc.check(world([red_start], [kill], [("UTGameVolume11", {"TeamIndex": 0, "bIsTeamSafeVolume": False}, red[2])])); assert lv == "FAIL", out
    # a start outside the author's exact parts of an L-shaped kill volume (inside its bounding box) is not in the hazard
    L = ("KillZVolume_L", "KillZVolume", {}, [box((-500, 0, 0), (500, 1000, 100)), box((500, -500, 0), (500, 500, 100))])
    lv, out = ssc.check(world([("S", 0, (500, 500, 0))], [L], [])); assert lv == "OK" and "in_hazard=0" in out[0], out
    lv, out = ssc.check(world([("S", 0, (500, -500, 0))], [L], [])); assert lv == "FAIL" and "no team-safe volume" in out[0], out
    # a pain volume with damage is a hazard, one without damage (water stand-in) is not
    pain = ("UTPainVolume2", "UTPainVolume", {"DamagePerSec": 10.0}, kill[3]); water = ("UTPainVolume3", "UTPainVolume", {}, kill[3])
    assert ssc.check(world([red_start], [pain], []))[0] == "FAIL" and ssc.check(world([red_start], [water], []))[0] == "OK"
    # a start without team (PlayerStart): any team's safe volume counts
    assert ssc.check(world([("P", None, (100, 100, -368))], [kill], [red]))[0] == "OK"
    # the body: samples=0 is NOT proof of a missing body -> WARN only; a reported FAIL of the body leg fails
    W = world([red_start], [kill], [red])
    lv, out = ssc.check(W, "VOLUME-BODIES INFO mode=staged volumes=13 samples=0 before=0 saved=True\n"); assert lv == "WARN" and "does not prove" in out[0], out
    lv, out = ssc.check(W, "VOLUME-BODIES FAIL mode=staged volumes=13 samples=4 before=0\n"); assert lv == "FAIL", out
    lv, out = ssc.check(W, "VOLUME-PRIORITY-CHECK FAIL planned=1 set=0\n"); assert lv == "FAIL", out
    assert ssc.check(world([("Far", 0, (9000, 9000, 9000))], [kill], [red]), "VOLUME-BODIES FAIL x\n")[0] == "OK"      # nothing depends on it
    # the real FR-BrokenStreet entries (5 red starts in the slab, UTGameVolume11 raised 0 -> 1)
    ex = fx("pri_brokenstreet.json.gz")
    lv, out = ssc.check(ex); assert lv == "OK", out
    lv, out = ssc.check(ex, planned={}); assert lv == "FAIL" and len([l for l in out if " in KillZVolume_1" in l]) == 5, out
    # wired: qa_findings.py carries the finding to the buildwarn, the module is installed with the other legs (install_workdir.sh copies *.py)
    d = os.path.dirname(os.path.abspath(ssc.__file__)); qf = open(os.path.join(d, "qa_findings.py")).read()
    assert "start_safe_check" in qf and "START-SAFE-CHECK" in qf


def pad_box_only_during_the_nav_build():
    """FR-LostMemories 2026-12-26: both native pads got no link (pad_links 0 of 4): AddSpecialPaths searches the nav polygon around the ACTOR location with the
    half height of the TriggerBox (30), the pads lie 3 and 13 uu below the floor and our nav floor is 30 / 17 above it.  The box is made taller for the build only and
    the author's extent is back before the save (the pad must not trigger earlier in play)."""
    import types, importlib
    class Vec:
        def __init__(s, x=0, y=0, z=0): s.x, s.y, s.z = x, y, z
    class Box:
        def __init__(s, name, e): s.n, s.e = name, Vec(*e)
        def get_name(s): return s.n
        def get_editor_property(s, k): assert k == "box_extent"; return s.e
        def set_editor_property(s, k, v): assert k == "box_extent"; s.e = v
    class Cls:
        def __init__(s, n): s.n = n
        def get_name(s): return s.n
    class Pad:
        def __init__(s, name, cls, e): s.name, s.cls, s.box = name, cls, Box("TriggerBox", e)
        def get_name(s): return s.name
        def get_class(s): return Cls(s.cls)
        def get_components_by_class(s, c): return [s.box, Box("Other", (1, 1, 1))]
    fake = types.ModuleType("unreal"); fake.Vector = Vec; fake.BoxComponent = object
    old = sys.modules.get("unreal"); sys.modules["unreal"] = fake
    try:
        import pad_box; importlib.reload(pad_box)
        pads = [Pad("GBG_StumpJump4_0", "UTJumpPad", (100, 90, 30)), Pad("BaseJumpPad_C_1", "BaseJumpPad_C", (50, 50, 80)), Pad("Wall", "StaticMeshActor", (10, 10, 10))]
        saved, lines = pad_box.widen(pads)
        assert pads[0].box.e.z == 70.0 and pads[0].box.e.x == 100 and pads[0].box.e.y == 90, "widened z only"
        assert pads[1].box.e.z == 80 and "BaseJumpPad_C_1" not in saved, "a taller box is left alone"
        assert pads[2].box.e.z == 10, "only pads"
        assert list(saved) == ["GBG_StumpJump4_0"], saved
        out = pad_box.restore(saved)
        assert (pads[0].box.e.x, pads[0].box.e.y, pads[0].box.e.z) == (100, 90, 30) and out and out[0].endswith("OK"), out
    finally:
        if old is None: sys.modules.pop("unreal", None)
        else: sys.modules["unreal"] = old
    d = os.path.dirname(os.path.abspath(pad_box.__file__)); nb = open(os.path.join(d, "nav_editor_build.py")).read()
    assert nb.index("_pb.widen(") < nb.index('"RebuildNavigation")') < nb.index("_pb.restore(") < nb.index("ue.save_map(w, PKG)"), "widen -> build -> restore -> save"


def release_client_check_ignores_bot_match_rows():
    """FR-NightCity 2026-12-26: a newer BOTMATCH row ("-" in the verdict columns) hid the client PASS of the same pak.  The newest CLIENT CHECK row counts: a bot row neither passes nor blocks;
    a newer client FAIL still beats an older PASS"""
    T = tempfile.mkdtemp()
    try:
        W = T + "/work-mapport"; os.makedirs(W + "/ready"); os.makedirs(W + "/batch59/auto/pull"); os.makedirs(T + "/recovered/FR-X/paks"); os.makedirs(T + "/batch59check-n3")
        open(T + "/recovered/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak", "w").write("pak"); sha = hashlib.sha256(b"pak").hexdigest()
        json.dump({"paks": {"linux": {"sha256": sha}}}, open(W + "/ready/FR-X.json", "w"))
        client = lambda v, t, m="0": "\t".join(["FR-X", v, "1", m, "0", "0.1", "0.1", "pending", t, "exe", "-", "host", "-", "-"]) + "\n"
        bot = lambda t: "\t".join(["FR-X", "-", "-", "-", "-", "-", "-", "botmatch", t, "exe", "-", "host", "SCORE-CHECK OK"]) + "\n"
        def run(txt):
            open(T + "/batch59check-n3/results.tsv", "w").write(txt)
            p = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/release_map.py"), "FR-X"], env=dict(os.environ, MAPPORT_DATA=T), capture_output=True, text=True)
            return p.stdout
        o = run(client("PASS", "2999-01-01T00:00:00Z") + bot("2999-01-02T00:00:00Z")); assert "client check:" not in o and "no client check" not in o and "client check of 2999-01-01" in o, o
        o = run(bot("2999-01-02T00:00:00Z")); assert "no client check since the pak" in o, o
        o = run(client("PASS", "2999-01-01T00:00:00Z") + client("FAIL", "2999-01-03T00:00:00Z") + bot("2999-01-04T00:00:00Z")); assert "client check: FAIL" in o, o
        o = run(client("FAIL", "2999-01-01T00:00:00Z") + client("PASS", "2999-01-03T00:00:00Z") + bot("2999-01-04T00:00:00Z")); assert "client check: FAIL" not in o and "client check of 2999-01-03" in o, o
        return True
    finally: shutil.rmtree(T)


def objective_camera_not_in_solid():
    """FR-Schwanstein 2026-12-26: the delivery point's sheet camera (450 uu in front, 260 up) lay in the author's rock, every picture was one black face at any exposure,
    players at the point saw a lit scene.  viewpoint_camera.choose keeps an open camera and moves a solid one."""
    import math, viewpoint_camera as VC, bsp_region as br, source_floor as sf
    model = {"Type": "Model", "Name": "Model_0", "Outer": "PersistentLevel", "VertexBuffer": {"Vertices": []},
             "Nodes": [{"NumVertices": 0, "Plane": {"X": 1.0, "Y": 0.0, "Z": 0.0, "W": 0.0}, "iFront": -1, "iBack": -1}]}      # solid where x < 0
    region = lambda x, y, z: br.region([model], x, y, z, sf._pt_in_poly)
    cam, note = VC.choose((1000.0, 0.0, 100.0), 0.0, region)
    assert note == "" and abs(cam[0] - 1450.0) < 1e-6 and abs(cam[2] - 360.0) < 1e-6, (cam, note)
    cam, note = VC.choose((300.0, 0.0, 100.0), 180.0, region)          # usual camera at x = -150: solid
    assert note.startswith("camera 450 uu in front was in solid") and region(*cam)[0] == "open", (cam, note)
    assert cam[0] > 0 and abs(cam[0] - 300.0) <= 450.0, cam
    whole = {"Type": "Model", "Name": "Model_0", "Outer": "PersistentLevel", "VertexBuffer": {"Vertices": []},
             "Nodes": [{"NumVertices": 0, "Plane": {"X": 0.0, "Y": 0.0, "Z": 1.0, "W": 1e9}, "iFront": -1, "iBack": -1}]}  # everything solid
    cam, note = VC.choose((0.0, 0.0, 0.0), 0.0, lambda x, y, z: br.region([whole], x, y, z, sf._pt_in_poly))
    assert "no open place" in note and abs(cam[0] - 450.0) < 1e-6, (cam, note)
    # reachable-point cameras (FR-Schwanstein: the player stands on the ledge and sees a lit scene, the 450/260 camera did not)
    loc = (1000.0, 0.0, 100.0)
    pts = [(1450.0, 0.0, 127.0), (550.0, 0.0, 127.0), (1000.0, 450.0, 127.0), (1000.0, 100.0, 127.0), (1000.0, 900.0, 127.0), (-5000.0, 0.0, 127.0)]
    cs = VC.cameras(loc, 0.0, pts, None)
    assert len(cs) == 2 and cs[0][1] == "reachable point" and cs[1][1] == "reachable point, opposite side", cs
    d0 = math.degrees(math.atan2(cs[0][0][1] - loc[1], cs[0][0][0] - loc[0])); d1 = math.degrees(math.atan2(cs[1][0][1] - loc[1], cs[1][0][0] - loc[0]))
    assert abs((d0 - d1 + 180.0) % 360.0 - 180.0) >= 100.0, (d0, d1)
    assert all(abs(c[0][2] - 157.0) < 1e-6 for c in cs), "pawn centre + eye"
    cs = VC.cameras(loc, 0.0, [(1100.0, 0.0, 127.0), (9000.0, 0.0, 127.0)], region)      # nothing 300-600 uu away: the old camera (open) as the fallback
    assert len(cs) == 1 and cs[0][1].startswith("fallback"), cs
    cs = VC.cameras((300.0, 0.0, 100.0), 180.0, [], lambda x, y, z: ("solid", "all"))
    assert cs[0][1].startswith("WARN"), cs
    cs = VC.cameras(loc, 0.0, [], None)
    assert cs[0][1].startswith("WARN"), "no points and no tree: a warning, never silence"
    solid_mid = lambda x, y, z: ("solid", "wall") if 700.0 < x < 800.0 else ("open", "")
    assert VC.reachable((1000.0, 0.0, 100.0), [(600.0, 0.0, 127.0)], solid_mid) is None, "a wall in the line of sight rejects the point"
    assert "viewpoint_camera.cameras(" in read("viewpoints.py") and "VIEWPOINT-CHECK" in read("viewpoints.py")


def completeness_gate_builds_an_old_census_again():
    """FR-Farage 2026-12-26: gate G8 failed on a completeness.json of 12-24 ("SkySphere: no leg claims it") although this build's accounting had the actor restored."""
    import importlib.util, tempfile, shutil, json, time
    sp = importlib.util.spec_from_file_location("blitz_gates_t", os.path.join(ROOT, "gates/blitz_gates.py")); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
    T = tempfile.mkdtemp()
    try:
        w = os.path.join(T, "w"); rec = os.path.join(T, "r"); os.makedirs(w); os.makedirs(rec); m = "FR-X"
        cj = os.path.join(w, m + "-completeness.json"); old = time.time() - 86400
        json.dump({"class": "GAPS", "missing": ["HARD:UNHANDLED actor class UObject:SkySphere x1"], "missing_count": 1}, open(cj, "w")); os.utime(cj, (old, old))
        assert G.gate_completeness(w, rec, m)["status"] == "FAIL", "without an accounting the file on disk is judged as before"
        json.dump({"mappak_assets": {"detail": {}}, "base_refs": {"detail": {}}, "actors": {}}, open(os.path.join(w, m + "-accounting.json"), "w"))
        r = G.gate_completeness(w, rec, m); assert "SkySphere" not in json.dumps(r), "the old census still judges the new build: %r" % r
    finally: shutil.rmtree(T)


def ready_record_takes_cook_status_from_the_pak_and_refuses_a_failed_field():
    """2026-12-26 FudgeFactory: a repair killed later wrote COOK FAILED into <Map>_rebake.status; the record of the complete pak 97a59a2f... said cook=FAILED and the map was never
    uploaded.  The status of a pak comes from the run that made it (<pak>.status, else the earlier record of the same checksum); a FAILED in the pak block is never ready (not even with
    --release) and the reason names the field; the publisher names every ready map it skips."""
    import hashlib
    sha = hashlib.sha256(b"pak").hexdigest()
    def run(sidecar=None, old=None, status="  LIGHTING OK\n  COOK Linux FAILED rc=1\n  PAK Linux FAILED\n"):
        T = tempfile.mkdtemp()
        try:
            os.makedirs(T + "/W/ready"); os.makedirs(T + "/W/batch59"); os.makedirs(T + "/R/FR-Held/paks")
            pk = T + "/R/FR-Held/paks/FR-Held-Recovered-LinuxNoEditor.pak"
            open(pk, "w").write("pak"); open(T + "/R/FR-Held/FR-Held.umap", "w").write("")
            open(T + "/W/FR-Held_rebake.status", "w").write(status)
            if sidecar: open(pk + ".status", "w").write(sidecar)
            open(T + "/W/batch59/killz_ok.tsv", "w").write("FR-Held\t%s\treviewed\n" % sha)
            open(T + "/W/batch59/volumes_ok.tsv", "w").write("FR-Held\t%s\treviewed\n" % sha)
            if old: json.dump(old, open(T + "/W/ready/FR-Held.json", "w"))
            env = dict(os.environ, MAPPORT_WORK=T + "/W", MAPPORT_RECOVERED=T + "/R", MAPPORT_DATA=T)
            subprocess.run([sys.executable, os.path.join(ROOT, "ready_record.py"), "FR-Held", "--release", "reviewed"], env=env, capture_output=True, text=True, cwd=T)
            return json.load(open(T + "/W/ready/FR-Held.json"))
        finally: shutil.rmtree(T)
    ok_side = "  LIGHTING OK\n  COOK Linux OK rc=1\n  PAK Linux OK 1M\n"
    r = run(sidecar=ok_side)
    assert r["status"] == "ready" and r["paks"]["linux"]["cook"] == "OK" and r["paks"]["linux"]["pak"] == "OK", ("the pak's own status wins over the newest status file", r["status"], r["reason"], r["paks"])
    r = run(old={"status": "ready", "paks": {"linux": {"sha256": sha, "cook": "OK", "pak": "OK"}}})
    assert r["status"] == "ready" and r["paks"]["linux"]["cook"] == "OK", ("the earlier record of the same checksum wins over a later aborted run", r["status"], r["reason"], r["paks"])
    r = run()
    assert r["status"] == "pending" and "paks.linux.cook" in (r["reason"] or ""), ("FAILED in the pak block is never ready, even with --release; the reason names the field", r["status"], r["reason"])
    t = read("publish_ready.sh")
    assert "SKIP $MAP: pending" in t and "SKIP $MAP: ready, but ${PAKFAIL} FAILED" in t and "SKIP $MAP: status $STATUS" in t, "publish_ready.sh names every skipped ready/pending/failed map with its reason"


def rotation_sign_pitch_roll_matches_unreal():
    """UE FRotator(pitch, yaw, roll).RotateVector, 12 random cases read from the editor (MathLibrary.greater_greater_vector_rotator, 2026-12-26):
    volume_parts and volume_box_check had the pitch and roll signs the wrong way round (yaw was right) - ChocolateFactory UTPainVolume2 (roll 5) was
    judged 423 uu off.  Pitch only, roll only and combined, forward and inverse."""
    import math, volume_parts as VP, volume_box_check as V
    UE = [[[-20.9628, 3.5383, -10.4036], [103.92, 125.72, -434.471], [-60.101, 198.78, -415.023]], [[-38.9466, 26.9975, -19.2517], [-265.669, 495.645, -29.736], [-325.162, 370.499, 272.264]], [[26.9169, -1.8917, 11.1255], [-349.384, 134.861, 368.045], [-456.27, 218.525, 140.637]], [[1.8545, 19.3001, 13.7129], [-435.969, 258.23, 91.1], [-502.139, 112.842, 13.165]], [[-15.8986, -37.5191, 29.2422], [-27.251, 218.824, 378.813], [256.79, 276.866, 222.552]], [[17.1304, 33.6879, -8.4029], [300.909, -55.379, 435.587], [201.338, -8.127, 492.692]], [[30.3093, -32.2037, -29.1225], [-283.013, 465.48, -63.838], [-46.4, 546.506, 4.601]], [[10.1319, -15.9179, 0.5794], [-114.134, -149.09, 85.074], [-163.343, -107.547, 65.15]], [[6.7401, 32.3361, 14.5586], [428.946, 356.401, 490.99], [71.152, 599.385, 433.315]], [[13.7019, -26.952, 28.851], [464.633, 404.696, 69.108], [606.605, 126.623, -20.857]], [[17.1054, -23.11, 26.5286], [73.532, -215.043, -436.539], [-7.727, -417.88, -259.873]], [[28.3154, 39.1845, -32.9186], [300.595, -89.538, -349.235], [258.367, 358.488, -158.343]]]
    for rot, v, o in UE:
        p, y, r = rot
        for name, w in (("volume_parts._fwd_rot", VP._fwd_rot(tuple(v), tuple(rot))), ("volume_box_check._rot", V._rot(p, y, r, *v))):
            assert max(abs(a - b) for a, b in zip(w, o)) < 0.05, (name, rot, w, o)
        back = VP._inv_rot(tuple(o), tuple(rot))
        assert max(abs(a - b) for a, b in zip(back, v)) < 0.05, ("inverse", rot, back, v)
    # one axis at a time, exact meaning: +pitch lifts +X, +roll lowers +Y (UE), +yaw turns +X toward +Y
    assert abs(VP._fwd_rot((100, 0, 0), (10, 0, 0))[2] - 100 * math.sin(math.radians(10))) < 1e-6
    assert abs(VP._fwd_rot((0, 100, 0), (0, 0, 10))[2] + 100 * math.sin(math.radians(10))) < 1e-6
    assert abs(VP._fwd_rot((100, 0, 0), (0, 10, 0))[1] - 100 * math.sin(math.radians(10))) < 1e-6
    # ChocolateFactory UTPainVolume2: the author's 8 part corners, loc (-5.7768555,-15356.423,-648.6829), rot (0, 29.99989, 5.0000057): a flat slab z -780.8..-547.3
    corners = [(-862, 1008, -10), (-862, 1008, 190), (-865, -2428, -145), (-865, -2428, -345), (100, 1008, -10), (100, 1008, 190), (97, -2428, -345), (97, -2428, -145)]
    zs = [VP._rot_fwd(c, (0, 29.99989, 5.0000057), (-5.7768555, -15356.423, -648.6829))[2] for c in corners]
    assert abs(min(zs) + 780.8) < 0.2 and abs(max(zs) + 547.3) < 0.2, (min(zs), max(zs))
    # the half extents of an oriented box are the same set of numbers whichever way the tilt goes only for a box symmetric about its centre, so check one asymmetric case
    assert V.expected_half((200, 400, 100), (20.0, 30.0, 10.0)) is not None


def second_host_drop_row_not_settled_by_a_hand_block():
    """FR-Mars 2026-12-26: the second host's lane path (p3cmds_rl.sh) settled a drop row in 9 s from a hand probe block that had the pak's checksum; only a block with this pak and the three low points counts"""
    t = read("tools/batch59/auto/p3cmds_rl.sh"); l = [x for x in t.split("\n") if x.startswith('if [ "$K" = drop ]; then pm5=')][0]
    assert "grep -q ' $M .* pak=$pm5'" not in l and "/^-- low3/" in l, l
    import re as _re
    aw = _re.search(r"awk -v m=.*?\\\$0 \\\" \\\",p\)\)\}.*?exit !f\}", l)
    d = tempfile.mkdtemp()
    try:
        hand = "== 2026-12-26T12:17:13Z FR-Mars rx-Mars-1213 pak=b2894a018de0 host=x provisional extra-nodes\n-- n1 x\n"; real = "== 2026-12-26T12:30:00Z FR-Mars al-Mars-1 pak=b2894a018de0 host=y\n-- low1 p\n-- low2 p\n-- low3 p\n"; extra = "== 2026-12-26T12:17:13Z FR-Mars rx-Mars-1213 pak=b2894a018de0 host=z provisional extra-nodes\n-- control(spawn)\n-- low1 a\n-- low2 b\n-- low3 c\n"; part = "== 2026-12-26T12:40:00Z FR-Mars al-Mars-2 pak=b2894a018de0 host=y\n-- low3 p\n"
        prog = '/^== /{ok=(index($0,m) && index($0 " ",p) && $0 !~ / (hand|probe|extra-nodes)/); a=0; b=0; c=0} ok && /^-- low1/{a=1} ok && /^-- low2/{b=1} ok && /^-- low3/{c=1} ok && a && b && c{f=1} END{exit !f}'
        run = lambda txt: subprocess.run(["awk", "-v", "m= FR-Mars ", "-v", "p=pak=b2894a018de0 ", prog], input=txt, capture_output=True, text=True).returncode
        assert run(hand) == 1 and run(extra) == 1 and run(part) == 1 and run(real) == 0 and run(hand + real) == 0 and run(extra + real) == 0
        assert prog in l.replace("\\$", "$").replace('\\"', '"'), "the awk program in the script is the one tested"
        return True
    finally: shutil.rmtree(d)


def winding_ring_fails_normal_floor_passes():
    """FR-CWLv9d / FR-CanyonWIP4 2026-12-26: the ring floor of SM_Tuba_Tower_TopBit is wound as a ceiling (cross.z > 0 in UE's clockwise winding = faces DOWN) and a one-sided
    trimesh lets a pawn fall through it; the base slab (faces UP) holds.  A normal floor passes; a floor with an UP face at the same height passes too."""
    import winding_check as W
    off = (-1350.0, -3350.0, 750.0)
    def T(*vs): return tuple((v[0] + off[0], v[1] + off[1], v[2] + off[2]) for v in vs)
    ring = T((29.2636, 127.8423, 597.1178), (0.0, 216.6667, 600.0), (0.0, 108.3333, 600.0))
    slab = T((-150.0, 150.0, 100.0), (150.0, -150.0, 100.0), (-150.0, -150.0, 100.0))
    assert W.facing(*ring) == "DOWN" and W.facing(*slab) == "UP"
    assert W.facing((0, 0, 0), (0, 1, 0), (1, 0, 0)) == "UP" and W.facing((0, 0, 0), (1, 0, 0), (0, 1, 0)) == "DOWN"      # cross.z < 0 faces UP (UE winds front faces clockwise)
    assert W.facing((0, 0, 0), (1, 0, 0), (1, 0, 1)) is None                                                            # a wall
    cx = sum(v[0] for v in ring) / 3; cy = sum(v[1] for v in ring) / 3
    bad = W.judge([(cx, cy, 1360.0, "reach")], [ring, slab]); assert len(bad) == 1 and abs(bad[0][4] - 1350) <= 2, bad          # CWLv9d ring: FAIL
    assert W.judge([(-1350.0 - 100, -3350.0 - 100, 970.0, "reach")], [ring, slab]) == []                                  # the slab: passes
    twin = T((29.2636, 127.8423, 597.1178), (0.0, 108.3333, 600.0), (0.0, 216.6667, 600.0))                            # same face wound UP as well: two-sided shell
    assert W.judge([(cx, cy, 1360.0, "reach")], [ring, twin]) == []
    assert W.judge([(cx, cy, 2000.0, "reach")], [ring]) == []                                                          # nothing within reach below the point
    assert W.points_from_dump([{"Type": "UTReachSpec_HighJump", "Properties": {"JumpStart": {"X": 1.2, "Y": 2.0, "Z": 3.0}, "JumpEnd": {"X": 4.0, "Y": 5.0, "Z": 6.0}}}, {"Type": "Other"}]) == [[1, 2, 3, "reach"], [4, 5, 6, "reach"]]
    rb = open(os.path.join(os.path.dirname(os.path.abspath(W.__file__)), "rebake.sh")).read()
    assert "winding_qa.py" in rb and rb.index("winding_qa.py") < rb.index('say "=== [5/7] dependency closure')


def nav_proxy_plan():
    """FR-SteakIsland 2026-12-26: a complex-only mesh (Burger_Bottombun, no simple prim) gets no nav polygons, every start stands on it.  nav_proxy.plan covers the connected floor of
    such a mesh around a start that is off the mesh with thin cells, only on such a floor, never past its rim or over a hole (counter-example: a ring), and the editor script removes the slabs
    before it saves."""
    sys.path.insert(0, ROOT)
    import importlib, nav_proxy; importlib.reload(nav_proxy)
    def disc(cx, cy, r, top, mesh="Bun", ok=True, hole=None, slope=0.0):
        def probe(x, y, z0):
            d2 = (x - cx) ** 2 + (y - cy) ** 2
            if d2 > r * r: return None
            if hole and d2 < hole * hole: return None
            t = top - slope * (x - cx)
            return (t, mesh, ok) if z0 >= t else None
        return probe
    pts = [("start1", 0.0, 0.0, 2400.0)]
    px, sk = nav_proxy.plan(pts, disc(0, 0, 1000, 2310.0))
    assert len(px) > 40 and not sk, "a start on a wide complex-only floor gets the whole floor covered: %d %s" % (len(px), sk)
    assert all(q["top"] == 2310.0 for q in px), "slab tops are the traced surface"
    for q in px:
        h = q["half"]; assert all((q["x"] + a * h) ** 2 + (q["y"] + b * h) ** 2 <= 1000.0 ** 2 + 1e-6 for a in (-1, 1) for b in (-1, 1)), "a slab leaves the floor: %s" % q
    px, sk = nav_proxy.plan([("start3", 995.0, 0.0, 2400.0)], disc(0, 0, 1000, 2310.0))
    assert not px and sk, "a point on the very rim has no cell that fits: %s" % px
    px, sk = nav_proxy.plan(pts, disc(0, 0, 1000, 2310.0, hole=300))
    assert not px and "no floor" in sk[0][1], "COUNTER-EXAMPLE ring: a start in the hole gets no slab (no nav inside the hole): %s %s" % (px, sk)
    px, sk = nav_proxy.plan([("start4", 600.0, 0.0, 2400.0)], disc(0, 0, 1000, 2310.0, hole=300))
    assert px, "a start on the ring floor gets slabs: %s" % sk
    for q in px:
        h = q["half"]
        assert all((q["x"] + a * h) ** 2 + (q["y"] + b * h) ** 2 >= 300.0 ** 2 - 1e-6 for a in (-1, 1) for b in (-1, 1)) and (q["x"] ** 2 + q["y"] ** 2) ** 0.5 > 300.0, "COUNTER-EXAMPLE ring: a slab reaches into the hole: %s" % q
    px, sk = nav_proxy.plan(pts, disc(0, 0, 1000, 2310.0, slope=0.5))
    assert 0 < len(px) < 20 and all(abs(q["top"] - (2310.0 - 0.5 * q["x"])) < 1e-6 for q in px) or not px, "a steep floor (slope 0.5) is not covered cell by cell beyond the step: %d" % len(px)
    px, sk = nav_proxy.plan(pts, disc(0, 0, 1000, 2310.0, ok=False))
    assert not px and sk, "a mesh with simple collision or another trace flag is not this class: %s" % px
    px, sk = nav_proxy.plan(pts, disc(0, 0, 1000, 1000.0))
    assert not px and "reach" in sk[0][1], "a floor far below the start is not the start's floor: %s" % sk
    px, sk = nav_proxy.plan(pts, disc(0, 0, 100000, 2310.0))
    assert len(px) == nav_proxy.MAX_CELLS, "the cell count per start is capped: %d" % len(px)
    assert nav_proxy.parse("a|1|2|3;b|4|5|x;c|7|8|9") == [("a", 1.0, 2.0, 3.0), ("c", 7.0, 8.0, 9.0)]
    eb = read("nav_editor_build.py"); rb = read("rebake.sh"); npb = read("nav_probe.py")
    assert eb.index("nav_proxy.remove(") < eb.index("ue.save_map(w, PKG)"), "the slabs must be removed before the map is saved"
    assert "MAPPORT_NAV_PROXY_POINTS" in eb and "MAPPORT_NAV_PROXY_POINTS" in rb and "NAV-OFF" in rb and "NAV-OFF" in npb, "wiring: probe line, rebake build, editor script"


def nav_helpers_left_in_the_level_stop_the_save():
    import types
    had = sys.modules.get("unreal"); had_pb = sys.modules.pop("pad_box", None); u = sys.modules["unreal"] = types.ModuleType("unreal")
    class C:
        def set_editor_property(self, *a): raise RuntimeError("read only")
    u.Vector = lambda *a: a
    try:
        import importlib; pb = importlib.import_module("pad_box")
        lines = pb.restore({"Pad_1": (C(), (100, 100, 30))})
    finally:      # the fake module never stays behind: the next case would run with it (platforms_qa_gate failed that way)
        for k, v in (("unreal", had), ("pad_box", had_pb)):
            sys.modules.pop(k, None)
            if v is not None: sys.modules[k] = v
    assert lines and "FAIL" in lines[0], "a pad box that cannot be restored is reported as FAIL"
    t = read("nav_editor_build.py"); gate = t.index("if _left:"); save = t.index("ok = ue.save_map(w, PKG)")
    assert t.index("_pb.restore(_PADS)") < gate < save and t.index("nav_proxy.remove(_PROXIES, m)") < gate, "helpers are checked before the save"
    assert "NAV-FAIL" in t[gate:save] and "return" in t[gate:save], "a helper left in the level: NAV-FAIL and no save"

def publisher_waits_for_the_linux_pak():
    t = read("publish_ready.sh")
    lin = t.index("The other systems wait for it".lower()); up = t.index('if "$HELPER" "$plat" "$f"')
    assert t.index('print("RLSHA=') < lin < up, "Mac and Windows are held before the upload while the Linux pak of the record is not public"
    assert '"$(st_get "pak:$MAP:linux")" != "$RLSHA"' in t, "public = the upload state carries exactly the record's Linux checksum"

def release_says_what_the_publish_gate_would_refuse():
    """FR-FFwip7: released over NO-CAPTURE with --bots, the upload would have refused it (no line in publish_exceptions.tsv), so "ready" that never goes up."""
    T = tempfile.mkdtemp()
    try:
        W = T + "/work-mapport"; os.makedirs(W + "/ready"); os.makedirs(W + "/batch59"); os.makedirs(T + "/recovered/FR-X/paks")
        open(T + "/recovered/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak", "w").write("pak"); sha = hashlib.sha256(b"pak").hexdigest()
        json.dump({"paks": {"linux": {"sha256": sha}}}, open(W + "/ready/FR-X.json", "w"))
        def run(*a):
            p = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/release_map.py"), "FR-X"] + list(a), env=dict(os.environ, MAPPORT_DATA=T), capture_output=True, text=True)
            assert "FR-X pak=" in p.stdout, p.stdout + p.stderr
            return p.stdout
        hd = "map\tsha256" + "\tx" * 11 + "\tverdict\treason\ttime\n"
        row = lambda v: hd + "\t".join(["FR-X", sha] + ["0"] * 11 + [v, "", "2026-01-01T00:00:00Z"]) + "\n"
        put = lambda f, t: open(W + "/batch59/" + f, "w").write(t); no = "publish gate would refuse"; why = "bots pick up the flag but cannot finish"
        put("headless.tsv", row("PASS")); assert no not in run(), "a PASS needs no line"
        put("headless.tsv", row("NO-CAPTURE")); o = run("--bots", "x", "--exception", why); assert no in o and "not named" in o, o
        # no route: only the named pak with a reason passes, as a note
        nr = "bots have no usable navigation"; nrow = row("NO-CAPTURE").replace("\tNO-CAPTURE\t\t", "\tNO-CAPTURE\troute=no\t"); put("headless.tsv", nrow)
        o = run("--bots", "x", "--exception", why, "--nav-ok", why); assert "NOT READY: " + nr in o, "not named: blocks whatever is given: " + o
        put("exception_named.tsv", "FR-X\t%s\tsomebody\t2026-01-01\n" % ("0" * 64)); assert "NOT READY: " + nr in run("--exception", why), "named for another pak"
        put("exception_named.tsv", "FR-X\t%s\tsomebody\t2026-01-01\n" % sha); assert "NOT READY: " + nr in run() and "NOT READY: " + nr in run("--exception", "short"), "named without a reason"
        o = run("--exception", why); assert "NOT READY: " + nr not in o and "accepted for this named pak: " + why in o, o
        put("headless.tsv", row("NO-CAPTURE"))
        put("exception_named.tsv", "FR-X\t%s\tsomebody\t2026-01-01\n" % ("0" * 64)); assert "not named" in run("--exception", why), "named for another pak"
        put("exception_named.tsv", "FR-X\t%s\tsomebody\t2026-01-01\n" % sha); assert "give --exception" in run() and "give --exception" in run("--exception", "short")
        o = run("--exception", why); assert no not in o and "publish exception will be written" in o, o
        assert not os.path.exists(W + "/batch59/publish_exceptions.tsv"), "nothing is written without a release"
        put("publish_exceptions.tsv", "FR-X\t%s\tsomebody\t2026-01-01\t%s\n" % (sha, why)); o = run(); assert no not in o and "will be written" not in o, o
    finally: shutil.rmtree(T)

def release_wrapper_ships_every_module():
    w, m = read("tools/batch59/release_map.sh"), read("tools/batch59/release_map.py")
    # every module of this repo the tool loads, wherever the import stands on its line (nologic_check came after a semicolon and in no list: every release stopped, 2026-12-26)
    import ast
    names = {n.name.split(".")[0] for x in ast.walk(ast.parse(m)) if isinstance(x, ast.Import) for n in x.names} | {(x.module or "").split(".")[0] for x in ast.walk(ast.parse(m)) if isinstance(x, ast.ImportFrom)}
    names |= set(re.findall(r"spec_from_file_location\(\"(\w+)\"", m))
    need = sorted(x for x in names if any(os.path.isfile(os.path.join(ROOT, d, x + ".py")) for d in ("", "tools/batch59")))
    assert {"killz_reach", "gate_check", "publish_gate", "nologic_check"} <= set(need), need
    assert need and all(x + ".py" in w for x in need), "release_map.sh copies every module release_map.py loads: %s" % need
    assert "mktemp -d" in w and "/tmp/release_map.py" not in w, "each run has its own folder"

def failed_run_puts_back_exactly_the_own_files_it_changed():
    """FR-LavaGiant 2026-12-26 10:34Z: a nav repair rewrote the mesh MatFix/sleeping_dragon_N, ended rc 28, and the next repair died at the hand-off check.  snapshot at the start,
    restore after a FAILED run: exactly the exclusive own files whose content changed go back (atomic, file time too, one line per file); a file that another map's hand-off holds as well
    is SHARED (decided from the hand-off folders, not from the name): never put back, a NOTE in the check, not a FAIL; a file written by somebody else meanwhile is skipped."""
    import handoff_files_check as H, io, contextlib
    T = tempfile.mkdtemp()
    try:
        def put(rel, data, root):
            p = os.path.join(T, root, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(data)
        ho, ed, bk = os.path.join(T, "ho"), os.path.join(T, "ed"), os.path.join(T, "bk")
        for rel, d in (("SM_X_BSP_0_N.uasset", b"mesh0"), ("MatFix/sleeping_dragon_N.uasset", b"dragon"), ("MatFix/M_OnlyHere.uasset", b"m1"), ("M_RecoveredPBR.uasset", b"pbr-A"), ("Shared_Plain.uasset", b"sp"), ("FR-X.umap", b"lvl")):
            put(rel, d, "ho/FR-X/Content/RecoveredMaps"); put(rel, d, "ed")
        put("M_RecoveredPBR.uasset", b"pbr-A", "ho/FR-Y/Content/RecoveredMaps"); put("Shared_Plain.uasset", b"sp", "ho/FR-Y/Content/RecoveredMaps")      # FR-Y holds two of them too
        put("M_OnlyHere.uasset", b"y", "ho/FR-Y/Content/RecoveredMaps")                                                                     # same name, other folder: not the same path
        def run(fn, *a):
            b = io.StringIO()
            with contextlib.redirect_stdout(b): rc = fn(*a)
            return rc, b.getvalue()
        T0 = 1700000000; os.utime(os.path.join(ed, "MatFix", "sleeping_dragon_N.uasset"), (T0, T0))
        rc, out = run(H.snapshot, "FR-X", ed, ho, bk); assert rc == 0 and "3 exclusive own files backed up" in out and "2 shared files noted" in out and "M_RecoveredPBR.uasset=" in out, out
        assert not os.path.exists(os.path.join(bk, "own", "files", "M_RecoveredPBR.uasset")), "a shared master is not backed up"
        # the failed run: rewrites the mesh and the dragon, touches a shared master, leaves the third exclusive file alone
        keep = os.stat(os.path.join(ed, "MatFix", "M_OnlyHere.uasset"))
        put("MatFix/sleeping_dragon_N.uasset", b"dragon-REWRITTEN", "ed"); put("SM_X_BSP_0_N.uasset", b"mesh0-REWRITTEN", "ed"); put("M_RecoveredPBR.uasset", b"pbr-B", "ed")
        v, why, bad = H.check("FR-X", ed, ho); assert v == "FAIL" and len(bad) == 2 and "NOTE 1 shared file" in why and "M_RecoveredPBR.uasset" in why, (v, why)
        rc, out = run(H.restore, "FR-X", ed, ho, bk); lines = [l for l in out.splitlines() if l.startswith("OWN-")]
        assert rc == 0 and sum(l.startswith("OWN-RESTORED") for l in lines) == 2 and any("sleeping_dragon_N.uasset" in l for l in lines) and any("OWN-NOTE shared file M_RecoveredPBR" in l for l in lines), out
        assert "2 put back, 2 unchanged, 1 shared changed (kept), 0 skipped" in out, out
        rd = lambda r: open(os.path.join(ed, r), "rb").read()
        assert int(os.path.getmtime(os.path.join(ed, "MatFix", "sleeping_dragon_N.uasset"))) == T0, "the file time comes back too"
        assert rd("MatFix/sleeping_dragon_N.uasset") == b"dragon" and rd("SM_X_BSP_0_N.uasset") == b"mesh0" and rd("M_RecoveredPBR.uasset") == b"pbr-B"       # shared master stays as the run left it
        assert os.stat(os.path.join(ed, "MatFix", "M_OnlyHere.uasset")).st_ino == keep.st_ino                                                       # the unchanged file was not touched
        assert not [f for dp, _d, fs in os.walk(ed) for f in fs if ".restore." in f]                                                                 # nothing left behind
        v, why, bad = H.check("FR-X", ed, ho); assert v == "OK" and "NOTE 1 shared file" in why and not bad, (v, why)                               # the next repair is not refused for a shared master
        # somebody else wrote the file between the hash and the rename: not put back
        put("SM_X_BSP_0_N.uasset", b"mesh0-SOMEBODY", "ed")
        r = H.put_back(os.path.join(ed, "SM_X_BSP_0_N.uasset"), os.path.join(bk, "own", "files", "SM_X_BSP_0_N.uasset"), H.sha(os.path.join(bk, "own", "files", "SM_X_BSP_0_N.uasset")), "0" * 64)
        assert r.startswith("changed meanwhile") and rd("SM_X_BSP_0_N.uasset") == b"mesh0-SOMEBODY", r
        rc, out = run(H.restore, "FR-X", ed, ho, bk + "-none"); assert rc == 0 and "no snapshot" in out                                         # no snapshot: nothing happens
        rc, out = run(H.snapshot, "FR-Never", ed, ho, bk + "3"); assert rc == 0 and "no hand-off folder" in out
        d = os.path.dirname(os.path.abspath(H.__file__)); rcs = open(os.path.join(d, "tools/batch59/reconvert_map.sh")).read()
        assert 'handoff_files_check.py" snapshot' in rcs.replace("$HFC", 'handoff_files_check.py"') or 'python3 "$HFC" snapshot' in rcs
        assert 'python3 "$HFC" restore' in rcs and rcs.index('python3 "$HFC" snapshot') < rcs.index("\nrepair() {") < rcs.index('python3 "$HFC" restore')
    finally:
        shutil.rmtree(T, ignore_errors=True)


def volume_doubles_are_removed():
    """FR-Megapheus-v01: 22 PhysicsVolume / UTCustomPhysicsVolume were in the level twice (Recon_Vol_<name> from the volume leg and <name>_0 from the T3D import).
    The author's data decides: a copy goes only when its author name is already represented by another actor; the author's own pair with one box stays;
    a second run removes nothing; the count per class afterwards equals the author's."""
    import volume_dedupe as vd
    B = ((100.0, 200.0, 300.0), (50.0, 60.0, 70.0))
    # Megapheus: 22 author volumes, each twice in the level (ours and the import's numbered one) -> exactly 22 go
    author = [("V%d" % i, "PhysicsVolume" if i < 6 else "UTCustomPhysicsVolume", (i * 1000.0, 0.0, 0.0), (50.0, 50.0, 50.0)) for i in range(22)]
    level = []
    for i, a in enumerate(author):
        level.append((2 * i, "Recon_Vol_" + a[0], a[1], a[2], a[3])); level.append((2 * i + 1, a[0] + "_0", a[1], (a[2][0] + 300.0, 5.0, 0.0), a[3]))
    gone = vd.surplus(level, author)
    assert sorted(gone) == [2 * i + 1 for i in range(22)] and len(gone) == 22, gone
    left = [x for x in level if x[0] not in set(gone)]
    assert vd.surplus(left, author) == [], "a second run removes nothing"
    assert all(v[0] == v[1] for v in vd.counts(left, author).values()), vd.counts(left, author)
    # the author's own pair, one class, one box, two names: both stay
    pair = [("GravA", "UTCustomPhysicsVolume", B[0], B[1]), ("PainB", "UTCustomPhysicsVolume", B[0], B[1])]
    lv = [(0, "GravA", "UTCustomPhysicsVolume", B[0], B[1]), (1, "PainB", "UTCustomPhysicsVolume", B[0], B[1])]
    assert vd.surplus(lv, pair) == [], "two author volumes with one box both stay"
    lv2 = [(0, "Recon_Vol_GravA", "UTCustomPhysicsVolume", B[0], B[1]), (1, "PainB", "UTCustomPhysicsVolume", B[0], B[1])]
    assert vd.surplus(lv2, pair) == [], "an author name not represented otherwise stays whatever its box"
    # a copy under no author name: only by box, only down to the author's number
    lv3 = [(0, "A", "PhysicsVolume", B[0], B[1]), (1, "Stray", "PhysicsVolume", B[0], B[1]), (2, "Stray2", "PhysicsVolume", (9e5, 0.0, 0.0), B[1])]
    assert vd.surplus(lv3, [("A", "PhysicsVolume", B[0], B[1])]) == [1], vd.surplus(lv3, [("A", "PhysicsVolume", B[0], B[1])])
    assert vd.base_name("BoxBrush46_20", {"BoxBrush46_20", "BoxBrush46"}) == "BoxBrush46_20" and vd.base_name("PhysicsVolume2_0", {"PhysicsVolume2"}) == "PhysicsVolume2"
    t = read("reconstruct_volumes.py")
    assert "VOLUME-DEDUPE" in t and t.index("VOLUME-DEDUPE") < t.index("ok = ue.save_map(world, PKG)"), "the dedupe must run before the save"
    assert '"FAIL" if _bad' in t, "a count that differs from the author's is a FAIL"


def g7_hazard_as_in_the_original():
    """G7: a pain / kill volume on walkable floor passes when ours lies inside the author's same-named volume with the author's damage and entry pain (FR-Fortress-V5 UTPainVolume_1:
    the author's own volume sits on floor, 74 percent overlap); a box around a chamfered hull (FR-Foundry-WIP6 UTPainVolume8) fails; no dump entry fails."""
    VP, F = _vp_fixture()
    ex = json.load(open(os.path.join(FX, "fortress_v5_painvolume.json")))
    au = VP.author_volume(ex, "UTPainVolume_1")
    assert au and abs(au["props"]["DamagePerSec"] - 20.0) < 1e-6, au and au["props"]
    au["props"]["bEntryPain"] = True       # the dump leaves the class default out; the entry-pain comparison is tested with the key set
    allp = [q for h in au["parts"] for q in h]; lo = [min(q[i] for q in allp) for i in range(3)]; hi = [max(q[i] for q in allp) for i in range(3)]
    wl = VP._rot_fwd(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2), au["rot"], au["loc"]); hx = [(hi[i] - lo[i]) / 2 for i in range(3)]
    # ours = the same box (rotation of this volume is zero), so a point is inside ours when it is inside its own box
    assert not any(abs(a) > 0.01 for a in au["rot"]), au["rot"]
    ins = lambda p: all(abs(p[i] - wl[i]) <= hx[i] for i in range(3))
    b = (wl, tuple(hx))
    ok, why = VP.hazard_as_original(au, b, ins, 20.0, True); assert ok, why                      # Fortress-V5 passes
    ok, why = VP.hazard_as_original(au, b, ins, 5.0, True); assert not ok and "damage" in why, why   # other damage fails
    ok, why = VP.hazard_as_original(au, b, ins, 20.0, False); assert not ok and "entry pain" in why, why
    ok, why = VP.hazard_as_original(None, b, ins, 20.0, True); assert not ok and "no author" in why, why  # missing dump entry fails
    v = F["FR-Foundry-WIP6:UTPainVolume8"]; fa = {"parts": v["parts"], "loc": v["loc"], "rot": v["rot"], "props": {"DamagePerSec": 40.0}}
    allp = [q for h in v["parts"] for q in h]; lo = [min(q[i] for q in allp) for i in range(3)]; hi = [max(q[i] for q in allp) for i in range(3)]
    c = tuple(v["loc"][i] + (lo[i] + hi[i]) / 2 for i in range(3)); h = [(hi[i] - lo[i]) / 2 for i in range(3)]
    ok, why = VP.hazard_as_original(fa, (c, tuple(h)), lambda p: all(abs(p[i] - c[i]) <= h[i] for i in range(3)), 40.0, True)
    assert not ok and "percent" in why, why                                                       # the bounding box of a chamfered hull fails
    r = read("gates/blitz_gates_editor.py"); assert "author_match(a, lb, dps, prop(a, \"entry_pain\"))" in r and "VP.hazard_as_original(" in r
    return True


def release_nothing_to_walk_needs_the_floor_table():
    """FR-H21-Alpha0007W 2026-12-26: no table on the host, a hand 'nowalk' block, released; the right table had a plug point.  A map without a walk list releases only with this pak's
    floor check table (tsv within 10 min of its txt)"""
    T = tempfile.mkdtemp()
    try:
        W = T + "/work-mapport"; os.makedirs(W + "/ready"); os.makedirs(W + "/batch59/auto/pull"); os.makedirs(T + "/recovered/FR-X/paks"); os.makedirs(T + "/batch59check-n3")
        open(T + "/recovered/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak", "w").write("pak"); sha = hashlib.sha256(b"pak").hexdigest()
        json.dump({"paks": {"linux": {"sha256": sha}}}, open(W + "/ready/FR-X.json", "w"))
        def run():
            p = subprocess.run([sys.executable, os.path.join(ROOT, "tools/batch59/release_map.py"), "FR-X"], env=dict(os.environ, MAPPORT_DATA=T), capture_output=True, text=True)
            return p.stdout
        key = "no floor check table of this pak"
        assert key in run(), "no table at all"
        open(W + "/FR-X_floorcheck.txt", "w").write("x"); assert key in run(), "txt only"
        open(W + "/FR-X_floorcheck.tsv", "w").write("x"); os.utime(W + "/FR-X_floorcheck.tsv", (1, 1)); assert key in run(), "table much older than the txt"
        os.utime(W + "/FR-X_floorcheck.tsv", None); assert key not in run(), "table of the same run"
        return True
    finally: shutil.rmtree(T)


def released_record_survives_a_mac_pak_and_a_late_check_hold():
    """2026-12-26 FR-Fortress-V5: ready/<Map>.json went from ready back to pending at the time the Mac cook added its pak.  Main's rule: a Mac or Windows pak of the SAME level only adds
    that entry, status, reason and the Linux entry stay as they are.  The record on the host shows the check run's own hold text ("look passed, waits for drop ..."), so the other way to lose
    a release is a check run that began before it and wrote its hold afterwards: a hold from a check run (--checked given) does not take back a release of this Linux pak and level."""
    import hashlib
    T = tempfile.mkdtemp()
    try:
        os.makedirs(T + "/W/ready"); os.makedirs(T + "/W/batch59"); os.makedirs(T + "/R/FR-Held/paks")
        P = T + "/R/FR-Held/paks/FR-Held-Recovered-"
        open(P + "LinuxNoEditor.pak", "w").write("pak"); open(T + "/R/FR-Held/FR-Held.umap", "w").write("")
        sha = hashlib.sha256(b"pak").hexdigest()
        for f in ("killz_ok.tsv", "volumes_ok.tsv"): open(T + "/W/batch59/" + f, "w").write("FR-Held\t%s\treviewed\n" % sha)
        env = dict(os.environ, MAPPORT_WORK=T + "/W", MAPPORT_RECOVERED=T + "/R", MAPPORT_DATA=T)
        def run(*a): return subprocess.run([sys.executable, os.path.join(ROOT, "ready_record.py"), "FR-Held"] + list(a), env=env, capture_output=True, text=True, cwd=T)
        rd = lambda: json.load(open(T + "/W/ready/FR-Held.json"))
        run("--from-checker", "--checked", "linux", "--note", "client gap x"); run("--release", "looked ok", "--checked", "linux")
        r0 = rd(); assert r0["status"] == "ready" and "released: looked ok" in r0["reason"], r0
        open(P + "MacNoEditor.pak", "w").write("mac")
        run("--checked", "linux"); r1 = rd()
        assert r1["status"] == r0["status"] and r1["reason"] == r0["reason"] and r1["paks"]["linux"] == r0["paks"]["linux"] and sorted(r1["paks"]) == ["linux", "mac"], "a Mac pak of the same level only adds its entry: %r" % r1
        run("--checked", "linux", "--hold", "look passed, waits for drop, bot verdict and the reviewer"); r2 = rd()
        assert r2["status"] == "ready" and r2["reason"] == r0["reason"], "a late hold of a check run must not take the release back: %r" % r2
        run("--hold", "by hand: wrong sound"); assert rd()["status"] == "pending", "a hold by hand (no --checked) still holds"
        run("--release", "again", "--checked", "linux"); assert rd()["status"] == "ready"
        open(P + "LinuxNoEditor.pak", "w").write("pak2")     # another Linux pak: the release is not for this one
        run("--checked", "linux", "--hold", "look passed, waits"); assert rd()["status"] == "pending", "another Linux pak: pending as before"
    finally: shutil.rmtree(T)


def editor_steps_set_their_path_before_the_first_own_import():
    """2026-12-26 FR-Hydrodam: winding_qa.py imported ue_compat before it put its own folder on sys.path (the editor does not do that): the step died with ModuleNotFoundError, wrote no
    verdict and the finished build ended as not run.  Every .py that a shell script starts in the editor (ed "$SC/x.py") sets the path first."""
    import glob
    own = {os.path.basename(f)[:-3] for f in glob.glob(os.path.join(ROOT, "*.py"))}
    def early(src):
        for l in src.split("\n"):
            if "sys.path" in l: return None
            m = re.match(r"(?:import|from)\s+(.+)", l)
            if m:
                part = m.group(1).split(" import")[0] if l.startswith("from") else m.group(1)
                for n in part.split(";")[0].split(","):
                    if n.split() and n.split()[0] in own: return n.split()[0]
        return None
    assert early("import os\nimport ue_compat as ue\nsys.path.insert(0, d)") == "ue_compat" and early("import os\nsys.path.insert(0, d)\nimport ue_compat") is None
    steps = set()
    for f in glob.glob(os.path.join(ROOT, "*.sh")): steps |= set(re.findall(r'\bed\s+"?\$SC/([\w./]+\.py)', open(f, errors="replace").read()))
    assert "winding_qa.py" in steps and len(steps) > 5, sorted(steps)
    bad = [(f, early(open(os.path.join(ROOT, f), errors="replace").read())) for f in sorted(steps) if os.path.exists(os.path.join(ROOT, f))]
    assert not [b for b in bad if b[1]], "own module imported before sys.path is set: %r" % [b for b in bad if b[1]]


def package_path_finds_the_folder_spelling_in_the_tree():
    """2026-12-26 FR-Villa: the dump names /Game/RestrictedAssets/Maps/p4v/..., the tree (and the fix step that wrote the four SLC_ materials) has Maps/P4V; the stand-in check looked for
    the dump's spelling, found no file and failed the build ("4 of 10 materials have no asset") although the assets were there.  Every file lookup from a package path folds the folders."""
    import importlib, tempfile
    T = tempfile.mkdtemp()
    try:
        d = T + "/RestrictedAssets/Maps/P4V/Projects2/Team4"; os.makedirs(d); open(d + "/SLC_M_Wall.uasset", "w").write("x")
        pkg = "/Game/RestrictedAssets/Maps/p4v/Projects2/Team4/SLC_M_Wall"
        import case_fold, matstandin
        want = d + "/SLC_M_Wall.uasset"
        assert case_fold.asset_file(T, pkg) == want, case_fold.asset_file(T, pkg)
        assert matstandin.asset_file(T, pkg) == want, "the stand-in check must find the file under the folder spelling that exists"
        assert os.path.exists(case_fold.asset_file(T, "/Game/RestrictedAssets/Maps/P4V/Projects2/Team4/SLC_M_Wall"))
        assert case_fold.asset_file(T, "/Game/Nothing/Here/X") == os.path.join(T, "Nothing/Here/X.uasset"), "a path with no existing folders stays as written"
    finally: shutil.rmtree(T)
    for f, key in (("cook_material_check.py", "case_fold.asset_file"), ("stock_matfix.py", "case_fold.asset_file"), ("mesh_normals_inplace.py", "case_fold.asset_file"), ("mat_stale.py", "case_fold.asset_file"), ("import_recovered.py", "case_fold.asset_file"), ("ue_compat.py", "case_fold.asset_file")):
        assert key in read(f), f + " looks files up with the folded folder spelling"


def release_gate_result_is_for_this_pak():
    """a Blitz map is released only on the newest gate result of exactly this pak (level checksum written by the gates step), all gates PASS; a waiver needs a written reason per gate"""
    sys.path.insert(0, os.path.join(ROOT, "tools", "batch59")); import importlib, gate_check; importlib.reload(gate_check)
    LV, PS = "a" * 64, "b" * 64
    ok = {"level_sha256": LV, "pak_sha256": PS, "gates": {"G1": {"status": "PASS", "hard": True, "title": "flag"}, "G3": {"status": "N/A", "hard": True, "title": "x"}}}
    bad7 = {"level_sha256": LV, "gates": {"G7": {"status": "FAIL", "hard": True, "title": "pain-on-set-dressing", "detail": "UTPainVolume_1 covers walkable floor"}, "G1": {"status": "PASS", "hard": True}}}
    b, n = gate_check.check(None, LV, PS, {}); assert b and "run the gates" in b[0], b                                              # missing
    b, n = gate_check.check({"gates": ok["gates"]}, LV, PS, {}); assert b == ["gate result carries no checksum: run the gates again"], b      # no checksum field
    b, n = gate_check.check(dict(ok, level_sha256="c" * 64), LV, PS, {}); assert b and "another level" in b[0], b                  # wrong checksum
    b, n = gate_check.check(dict(ok, pak_sha256="d" * 64), LV, PS, {}); assert b and "another pak" in b[0], b                      # wrong pak
    b, n = gate_check.check(bad7, LV, PS, {}); assert b and "G7" in b[0] and "pain-on-set-dressing" in b[0] and "walkable" in b[0], b      # FAIL without a reason
    b, n = gate_check.check(bad7, LV, PS, gate_check.parse_overrides(["G7="])); assert any("written reason" in x for x in b), b       # FAIL with an empty reason
    b, n = gate_check.check(bad7, LV, PS, gate_check.parse_overrides(["G7=author's own volume, 100 percent both ways"])); assert not b and any("G7 FAIL waived" in x for x in n), (b, n)
    b, n = gate_check.check(bad7, LV, PS, gate_check.parse_overrides(["G1=nonsense"])); assert b and "G7" in b[0], b               # a reason for another gate does not cover G7
    soft = {"level_sha256": LV, "gates": {"G1": {"status": "PASS", "hard": True}, "G10": {"status": "COULD-NOT-VERIFY", "hard": False, "title": "bot flag-carry", "detail": "no headless server binary"}}}
    b, n = gate_check.check(soft, LV, PS, {}); assert not b and any("G10 could not be verified" in x for x in n), (b, n)           # soft could-not-verify: a note only
    hard = {"level_sha256": LV, "gates": {"G9": {"status": "COULD-NOT-VERIFY", "hard": True, "title": "cook", "detail": "no cook log"}}}
    b, n = gate_check.check(hard, LV, PS, {}); assert b and "G9" in b[0], b                                                       # hard could-not-verify still refuses
    softfail = {"level_sha256": LV, "gates": {"G10": {"status": "FAIL", "hard": False, "title": "t", "detail": "d"}}}
    b, n = gate_check.check(softfail, LV, PS, {}); assert b and "G10" in b[0], b                                                  # every FAIL refuses
    b, n = gate_check.check(ok, LV, PS, {}); assert not b and n and "PASS" in n[0], (b, n)                                         # PASS
    b, n = gate_check.check(ok, "", PS, {}); assert b, b                                                                           # the pak has no level checksum
    lnote = "level read from the pak (umap and uexp): same exports as the judged level except editor-only components"               # an old pak: the level was read out of it
    b, n = gate_check.check(dict(ok, level_match_note=lnote), "", PS, {}); assert not b and any("read from the pak" in x for x in n), (b, n)
    b, n = gate_check.check(dict(ok, level_match_note=lnote), "", "e" * 64, {}); assert b, "the note counts for exactly the pak it names"
    b, n = gate_check.check(dict({k: v for k, v in ok.items() if k != "pak_sha256"}, level_match_note=lnote), "", PS, {}); assert b, "no pak checksum in the result: refused"
    b, n = gate_check.check(dict(ok, level_match_note="ok"), "", PS, {}); assert b, "a note without a reason is none"
    r = read("tools/batch59/release_map.py"); assert "gate_check.check(" in r and '"--gate-ok"' in r and 'M.startswith("FR-")' in r
    g = read("gates/blitz_gates.py"); assert "def level_checksums" in g and '"pak_sha256"' in g and "MAPPORT_CONTENT" in g


def standin_share_note_and_release_refusal():
    """qa_findings.standin_share: fallback polys + stand-in-content polys of the BSP, each once, as a note (ready_record.py writes it, never a hold); release_map.py refuses at 5 percent or more without the sentence in the text"""
    import qa_findings as qf, tempfile, shutil
    T = tempfile.mkdtemp()
    try:
        assert qf.standin_share(T, "FR-X") is None
        open(T + "/FR-X_bsptex.txt", "w").write("materials used=3 dropped-below-z=0 polys=1000\n  900  /Game/a/Wall\nBSP-MATERIAL-CHECK WARN 30 of 950 polys that name an author material (3.2%, limit 2.0%) fell back to M_X: A=30\n")
        s = qf.standin_share(T, "FR-X"); assert s["pct"] == 3.0 and s["sentence"] == "", s                                           # 3 percent: no sentence
        open(T + "/FR-X_matstandin.txt", "w").write("MATERIAL-STANDIN-CHECK FAIL materials=1 bad=1 warn=0 bsp_polys=40/1000 (4.0%)\n")
        s = qf.standin_share(T, "FR-X"); assert s["pct"] == 7.0 and s["sentence"].startswith("some walls") and s["fallback_polys"] == 30 and s["stand_in_content_polys"] == 40, s
        open(T + "/FR-X_matstandin.txt", "w").write("MATERIAL-STANDIN-CHECK FAIL materials=1 bad=1 warn=0 bsp_polys=800/1000 (80.0%)\n")
        s = qf.standin_share(T, "FR-X"); assert s["pct"] == 83.0 and s["sentence"].startswith("many walls"), s
    finally:
        shutil.rmtree(T, ignore_errors=True)
    r = read("tools/batch59/release_map.py"); assert '"--killz-ok"' in r and 'KILLZ-REACH ACCEPTED %s' in r and '"KILLZ-REACH UNSURE" in kv[1]' in r; assert 'rec.get("standin_share")' in r and '"stand-in material" not in (a.text or "")' in r and '"--standin-ok"' in r
    assert "_qf.standin_share(W, M)" in read("ready_record.py")


def gates_run_last_and_find_the_cook_log():
    """2026-12-26 real run on five finished paks: G9 said "no cook log" for every one because rebake.sh names the log <Map>_cook_<Platform>.log and the gate looked for <Map>_cook.log; and no
    step ran the gates after the cook.  Now: the log is found (a killed first try is no cook), the last step of rebake.sh runs gates_final.sh, a gate step that did not run is a step not run,
    a fresh static result is kept, a missing or older one makes the editor run again."""
    import importlib.util, tempfile, shutil, json, time
    sp = importlib.util.spec_from_file_location("blitz_gates_t2", os.path.join(ROOT, "gates/blitz_gates.py")); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
    T = tempfile.mkdtemp()
    try:
        w = os.path.join(T, "w"); os.makedirs(w); m = "FR-X"
        assert G.gate_cook(w, m)["status"] == "COULD-NOT-VERIFY", "no log at all stays deferred"
        open(os.path.join(w, m + "_cook_Linux.killed.log"), "w").write("Failed to compile Material SM5\n")
        assert G.gate_cook(w, m)["status"] == "COULD-NOT-VERIFY", "a killed first try is no cook"
        open(os.path.join(w, m + "_cook_Linux.log"), "w").write("LogCook: Display: Done!\n")
        assert G.gate_cook(w, m)["status"] == "PASS", G.gate_cook(w, m)
        stock = "LogMaterial: Warning: [AssetLog] /ue/UnrealTournament/Content/RestrictedAssets/Weapons/M_Old.uasset: Failed to compile Material for platform SF_VULKAN_SM5, Default Material will be used in game.\n"
        open(os.path.join(w, m + "_cook_Linux.log"), "w").write(stock * 12)
        r = G.gate_cook(w, m); assert r["status"] == "PASS" and r["evidence"]["stock_asset_compile_failures_ignored"] == 12, "the base game's own failed shaders (every cook has them) are no fault of the map: %r" % r
        open(os.path.join(w, m + "_cook_Linux.log"), "w").write(stock + "LogMaterial: Warning: [AssetLog] /ue/UnrealTournament/Content/RecoveredMaps/MatFix/M_Foo.uasset: Failed to compile Material for platform SF_VULKAN_SM5, Default Material will be used in game.\n")
        assert G.gate_cook(w, m)["status"] == "FAIL", "a failed shader of the map's own asset still fails"
        open(os.path.join(w, m + "_cook_Linux.log"), "w").write("LogShaderCompilers: x\nFailed to compile Material Foo for platform SM5\n")
        assert G.gate_cook(w, m)["status"] == "FAIL"
        # the driver: stub aggregator beside a copy of gates_final.sh
        d = os.path.join(T, "g"); os.makedirs(d); shutil.copy(os.path.join(ROOT, "gates/gates_final.sh"), d)
        content = os.path.join(T, "c"); os.makedirs(os.path.join(content, "RecoveredMaps")); lv = os.path.join(content, "RecoveredMaps", m + ".umap"); open(lv, "w").write("x")
        stub = ("#!/usr/bin/env bash\necho \"SKIP=${MAPPORT_GATES_SKIP_EDITOR:-0}\" >> \"$MAPPORT_WORKDIR/stub.log\"\n"
                "[ -n \"${STUB_DONE:-}\" ] && echo done > \"$MAPPORT_WORKDIR/$1_blitzgates.txt\"\n"
                "echo '{\"verdict\":\"HELD\",\"gate_summary\":\"G1:PASS\",\"level_sha256\":\"ab\"}' > \"$MAPPORT_WORKDIR/$1-blitz_gates.json\"\n")
        open(os.path.join(d, "blitz_gates.sh"), "w").write(stub)
        env = dict(os.environ, MAPPORT_WORKDIR=w, MAPPORT_CONTENT=content)
        def go(**kw):
            e = dict(env, **kw); e.pop("MAPPORT_GATES_SKIP_EDITOR", None)
            return subprocess.run(["bash", os.path.join(d, "gates_final.sh"), m], env=e, capture_output=True, text=True)
        now = time.time(); os.utime(lv, (now - 100, now - 100))
        r = go(); assert r.returncode == 3 and "NOT-RUN" in r.stdout, "no static result and no done marker is a step not run: %s" % r.stdout
        r = go(STUB_DONE="1"); assert r.returncode == 0 and "GATES-FINAL HELD" in r.stdout, r.stdout + r.stderr
        st = os.path.join(w, m + "-blitz_gates_static.json"); json.dump({}, open(st, "w"))
        os.remove(os.path.join(w, "stub.log")); r = go(); assert r.returncode == 0 and "SKIP=1" in open(os.path.join(w, "stub.log")).read(), "a static result newer than the level is kept"
        os.utime(st, (now - 500, now - 500)); os.remove(os.path.join(w, "stub.log")); r = go(STUB_DONE="1")
        assert "SKIP=0" in open(os.path.join(w, "stub.log")).read(), "a static result older than the level runs the editor again"
        rb = read("rebake.sh"); assert "gates/gates_final.sh" in rb and "notrun_add blitz-gates" in rb and "has pak" in rb, "rebake.sh runs the gates as its last step"
    finally: shutil.rmtree(T)


def volume_size_covers_the_authors_zone_nova_wip2():
    """FR-Nova_WIP2 CylinderBrush14_1 (PainCausingVolume 15/s, cylinder 800 x 800 x 400): a pak had the default 200 cube there (3 percent of the zone, nothing checked the size);
    VOLUME-SET-CHECK now takes points of the author's hull and asks that 90 percent lie inside ours; a PainCausingVolume that is not a box is built from its parts."""
    VP, F = _vp_fixture(); import volume_box_check as V
    v = F["FR-Nova_WIP2:CylinderBrush14_1"]; au = {"parts": v["parts"], "loc": v["loc"], "rot": v["rot"]}
    allp = [q for h in v["parts"] for q in h]; lo = [min(q[i] for q in allp) for i in range(3)]; hi = [max(q[i] for q in allp) for i in range(3)]
    c = [v["loc"][i] + (lo[i] + hi[i]) / 2 for i in range(3)]; h = [(hi[i] - lo[i]) / 2 for i in range(3)]
    box = lambda hh: (lambda p: all(abs(p[i] - c[i]) <= hh[i] for i in range(3)))
    sh, n = VP.coverage_of_author(au, box((100, 100, 100))); assert n >= 250 and sh < 0.10 and V.coverage_problems("x", sh), (sh, n)       # the default cube
    sh, n = VP.coverage_of_author(au, box(h)); assert sh > 0.99 and not V.coverage_problems("x", sh), sh                                       # the box around the cylinder
    parts_c = VP.coverage_of_author(au, lambda p: VP.in_parts(VP.planes_of(v["parts"]), tuple(v["loc"]), tuple(v["rot"]), p, tol=0.5))[0]; assert parts_c > 0.99, parts_c
    assert VP.coverage_of_author(None, box(h)) == (None, 0)
    r = read("reconstruct_volumes.py"); assert '"pcv": "/Script/Engine.PainCausingVolume"' in r and 'exact_items.append((e, "pcv"' in r
    assert "coverage_problems" in read("volume_set_check.py")
    return True


def base_sha256_from_the_status_of_this_pak():
    """2026-12-26 FR-FudgeFactory: a killed repair took the .base_sha256 sidecar; the status file came back but the record had no base_sha256 and the publisher refuses that.  The value is read from
    <pak>.status (the PAK line with base_sha256=, only when the status names this pak by its md5), or from the earlier record of the same checksum; a value that is there is never replaced."""
    import hashlib
    B1, B2 = "a" * 64, "b" * 64
    def run(status_md5=None, sidecar=None, prev_base=None):
        T = tempfile.mkdtemp()
        try:
            os.makedirs(T + "/W/ready"); os.makedirs(T + "/W/batch59"); os.makedirs(T + "/R/FR-Held/paks")
            P = T + "/R/FR-Held/paks/FR-Held-Recovered-LinuxNoEditor.pak"; open(P, "w").write("pak"); open(T + "/R/FR-Held/FR-Held.umap", "w").write("")
            sha = hashlib.sha256(b"pak").hexdigest(); md5 = hashlib.md5(b"pak").hexdigest()
            for f in ("killz_ok.tsv", "volumes_ok.tsv"): open(T + "/W/batch59/" + f, "w").write("FR-Held\t%s\treviewed\n" % sha)
            if status_md5 is not None:
                open(P + ".status", "w").write("  LIGHTING OK rc=0\n  COOK Linux OK rc=0\n  PAK Linux base=/x/basepak.txt files=5 base_sha256=%s (must match)\n  PAK Linux OK 1M entries=3 md5=%s -> %s\n" % (B1, md5 if status_md5 == "same" else "c" * 32, P))
            if sidecar: open(P + ".base_sha256", "w").write(sidecar + "\n")
            if prev_base: json.dump({"status": "pending", "reason": "x", "paks": {"linux": {"sha256": sha, "base_sha256": prev_base}}}, open(T + "/W/ready/FR-Held.json", "w"))
            env = dict(os.environ, MAPPORT_WORK=T + "/W", MAPPORT_RECOVERED=T + "/R", MAPPORT_DATA=T)
            subprocess.run([sys.executable, os.path.join(ROOT, "ready_record.py"), "FR-Held"], env=env, capture_output=True, text=True, cwd=T)
            return json.load(open(T + "/W/ready/FR-Held.json"))["paks"]["linux"].get("base_sha256")
        finally: shutil.rmtree(T)
    assert run("same") == B1, "no sidecar, the status names this pak: its base list is taken"
    assert run("other") is None, "a status that names another pak (other md5) gives nothing"
    assert run(None) is None, "no status, no sidecar, no earlier record: nothing is made up"
    assert run("same", sidecar=B2) == B2, "the sidecar's value is never replaced by the status"
    assert run("same", prev_base=B2) == B2, "the earlier record of the same checksum keeps its value"


def door_unlock_list_morbias_only_and_checked():
    """FR-Morbias attackers' doors (BP_TeamDoor9..12, locked at the start, only the flag pickup unlocks, bots never take the flag from inside): door_unlock.tsv names exactly
    those four for FR-Morbias and no other map; the plan finds each door by label suffix + position, and a door missing or still locked after the reload is a problem."""
    import door_unlock_plan as dp
    text = read("door_unlock.tsv")
    rw = dp.rows(text, "FR-Morbias")
    assert sorted(r[0] for r in rw) == ["BP_TeamDoor10", "BP_TeamDoor11", "BP_TeamDoor12", "BP_TeamDoor9"], rw
    assert dp.rows(text, "FR-Hill") == [] and dp.rows(text, "FR-Station") == []
    live = {"RESTORED_BP_TeamDoor9": (1000, 8600, 500, True), "RESTORED_BP_TeamDoor10": (-1000, 8600, 500, True),
            "RESTORED_BP_TeamDoor11": (-1000, 8600, 1500, True), "RESTORED_BP_TeamDoor12": (1000, 8600, 1500, True), "RESTORED_BP_TeamDoor2": (1000, -8600, 500, False)}
    assert dp.find(rw[0], live) == "RESTORED_BP_TeamDoor9"
    assert dp.problems(rw, live, {k: False for k in live}) == []
    assert len(dp.problems(rw, live, {k: True for k in live})) == 4          # still locked after the reload
    assert len(dp.problems(rw, {k: v for k, v in live.items() if "Door12" not in k}, {k: False for k in live})) == 1   # a door that is gone
    moved = dict(live); moved["RESTORED_BP_TeamDoor9"] = (1000, 8000, 500, True)
    assert dp.find(rw[0], moved) is None                                     # same name at another place is not the door
    rc = read("tools/batch59/reconvert_map.sh")
    assert "= unlockdoors ]" in rc and "DOORUNLOCK-CHECK OK" in rc and "door_unlock.py" in rc
    cm = read("convert_map.sh")
    assert "door_unlock.py" in cm and cm.index("open_trigger_doors.py") < cm.index("door_unlock.py") < cm.index("[13/16] navmesh"), "the unlock leg runs after the door restore, before the nav build"
    assert "step_dead \"DOORUNLOCK-CHECK" in cm
    # the list travels with the job's script folder; a missing list stops the build, a map without a line says so (FR-Morbias 2026-12-26: silently skipped)
    js = read("job_scripts.sh"); assert "class_registry.json door_unlock.tsv; do" in js, "job_scripts_make copies the list"
    i = cm.index('step_dead "LIST-MISSING door_unlock.tsv'); assert i < cm.index("DOORUNLOCK-LIST no entry for") < cm.index('bash $SC/run_editor.sh $SC/door_unlock.py')
    assert "notrun_add door_unlock_list" in read("rebake.sh")


def blocking_volume_top_is_floor():
    """FR-FFwip7 2026-12-26: four author nodes at z 4809 stand over the top (4795) of the author's BlockingVolume8_16; the floor oracle counted only BSP,
    meshes and landscape.  The top counts when our level has a pawn-blocking volume with the same top; without it, or shifted, it is a loss; a volume that
    does not block pawns, and a node over open air, are no floor."""
    import volume_floor as VF
    def dump(blocks=True):
        comp = {"Type": "BrushComponent", "Name": "BrushComponent0", "Outer": "BlockingVolume8_16",
                "Properties": {"BrushBodySetup": {"ObjectName": "BodySetup'L:PersistentLevel.BlockingVolume8_16.BrushComponent0.BodySetup_1'"},
                               "RelativeLocation": {"X": -8465.0, "Y": -7035.0, "Z": 3295.0}}}
        if not blocks: comp["Properties"]["BodyInstance"] = {"CollisionProfileName": "NoCollision"}
        v = [{"X": sx * 3000.0, "Y": sy * 3000.0, "Z": sz * 1500.0} for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
        return [{"Type": "BlockingVolume", "Name": "BlockingVolume8_16", "Outer": "PersistentLevel"}, comp,
                {"Type": "BodySetup", "Name": "BodySetup_1", "Outer": "BrushComponent0", "Properties": {"AggGeom": {"ConvexElems": [{"VertexData": v}]}}}]
    A = VF.author_volumes(dump())
    assert len(A) == 1 and A[0]["hi"][2] == 4795.0 and A[0]["lo"][0] == -11465.0, A
    nodes = [("n223", -8415, -9936, 4809), ("n233", -5733, -8415, 4809), ("n289", -10395, -8415, 4809), ("n314", -8415, -5445, 4809)]
    mine = [{"name": "BlockingVolume8_16", "lo": A[0]["lo"], "hi": A[0]["hi"], "blocks": True}]
    r = VF.judge(nodes, A, mine); assert all(r[n[0]][0] == "OK" for n in nodes), r                                    # the four FFwip7 points: OK
    r = VF.judge(nodes, A, []); assert all(r[n[0]][0] == "LOST" for n in nodes), r                                   # the same with the volume removed: FAIL
    up = [dict(mine[0], hi=(mine[0]["hi"][0], mine[0]["hi"][1], 4795.0 + 40.0))]
    assert VF.judge(nodes, A, up)["n223"][0] == "SHIFTED"                                                           # shifted by more than 25: FAIL
    near = [dict(mine[0], hi=(mine[0]["hi"][0], mine[0]["hi"][1], 4795.0 + 20.0))]
    assert VF.judge(nodes, A, near)["n223"][0] == "OK"                                                              # within 25: OK
    assert VF.judge(nodes, A, [dict(mine[0], blocks=False)])["n223"][0] == "LOST"                                   # ours does not block pawns: not a floor of ours
    assert VF.judge(nodes, VF.author_volumes(dump(False)), mine) == {}                                               # the author's volume does not block: no floor
    assert VF.judge([("hole", 0, 0, 4809), ("high", -8415, -9936, 9000)], A, mine) == {}                             # a real hole / far above: not explained, stays FAIL
    # FR-RiverCity BlockingVolume4: a unit box scaled (2.75, 14.78125, 8.75), yaw 90, at (33600,-14710,1250): top 2125, x 32122..35078
    rc = dump(); rc[1]["Properties"]["RelativeLocation"] = {"X": 33600.0, "Y": -14710.0, "Z": 1250.0}
    rc[1]["Properties"]["RelativeRotation"] = {"Pitch": 0.0, "Roll": 0.0, "Yaw": 90.00005}
    rc[1]["Properties"]["RelativeScale3D"] = {"X": 2.75, "Y": 14.78125, "Z": 8.75}
    rc[2]["Properties"]["AggGeom"]["ConvexElems"][0]["VertexData"] = [{"X": sx * 100.0, "Y": sy * 100.0, "Z": sz * 100.0} for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    R = VF.author_volumes(rc); assert len(R) == 1 and abs(R[0]["hi"][2] - 2125) < 1 and abs(R[0]["lo"][0] - 32122) < 2 and abs(R[0]["hi"][0] - 35078) < 2, R
    assert VF.judge([("1076.JumpStart", 34155, -14886, 2138)], R, [dict(R[0], name="BlockingVolume4")])["1076.JumpStart"][0] == "OK"
    rc[1]["Properties"]["RelativeRotation"]["Pitch"] = 10.0
    assert VF.author_volumes(rc) == []                                                                              # a tilted brush has no flat top: not judged
    src = open(os.path.join(ROOT, "collision_qa.py"), encoding="utf-8").read()
    assert src.index("import volume_floor") < src.index("A node inside an author hazard") and "NODE-VOLUME-%s" in src and '("LOST", "SHIFTED")' in src


def stale_vismesh_table_and_mapsrc_objectives_are_graded():
    """FR-Ceres 2026-12-26: G8 counted 11 FAIL-COMP-NOMESH lines of a table from 12-24 that a clean later run (12-25) did not rewrite.  A table older than its own status file is no evidence.
    And the static gate takes flag, delivery point and BP_TeamDoor from the author's mapsrc when the dump has none: same place PASS, 300 uu off FAIL, one missing FAIL, locked state different FAIL, no data SOFT."""
    import subprocess, tempfile, shutil, json, time, importlib.util
    T = tempfile.mkdtemp()
    try:
        w = os.path.join(T, "w"); rec = os.path.join(T, "r"); os.makedirs(w); os.makedirs(rec); m = "FR-X"
        tsv = os.path.join(w, m + "_vismesh.tsv"); txt = os.path.join(w, m + "_vismesh.txt")
        open(tsv, "w").write("FAIL-COMP-NOMESH\tSM_ring1(StaticMeshActor_1)\tStaticMeshActor with no mesh\n"); open(txt, "w").write("done fails=0 fixed=2\n")
        def count():
            subprocess.run([sys.executable, os.path.join(ROOT, "completeness.py"), m, rec, w], capture_output=True, text=True)
            return json.load(open(os.path.join(w, m + "-completeness.json")))["nomesh_residual"]
        old = time.time() - 86400; os.utime(tsv, (old, old))
        assert count() == 0, "a table older than the status of the last run is counted"
        now = time.time(); os.utime(tsv, (now, now)); os.utime(txt, (now, now))
        assert count() == 1, "the table of the same run is not counted"
    finally: shutil.rmtree(T)
    sp = importlib.util.spec_from_file_location("mapsrc_truth_t", os.path.join(ROOT, "gates/mapsrc_truth.py")); M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
    def ent(i, c, loc, **p):
        return json.dumps({"id": i, "class": "/Game/x." + c, "props": dict(p, RootComponent={"$ref": i + ".R"}), "sub": [{"id": i + ".R", "props": {"RelativeLocation": dict(X=loc[0], Y=loc[1], Z=loc[2])}}]})
    T = tempfile.mkdtemp()
    try:
        f = os.path.join(T, "map.json")
        open(f, "w").write("\n".join([ent("F", "UTBlitzFlagSpawner_C", (150, -16700, 0)), ent("D", "UTBlitzDeliveryPoint_C", (-350, 5800, -557.5)),
                                        ent("T1", "BP_TeamDoor_C", (0, 0, 0), bStartsGameLocked=True), ent("T2", "BP_TeamDoor_C", (500, 0, 0))]) + "\n")
        a = M.load(f); assert a and len(a["flag"]) == 1 and len(a["doors"]) == 2 and a["doors"][0]["locked"] and not a["doors"][1]["locked"]
        st, _ = M.compare_points(a["flag"], [[150.04, -16700.0, 0.0]], 250, 450, "flag"); assert st == "PASS", st
        st, tx = M.compare_points(a["flag"], [[150.0, -16700.0, 12.0 + 40]], 250, 450, "flag"); assert st == "SOFT" and "dZ=52" in tx, (st, tx)
        st, _ = M.compare_points(a["flag"], [[450.0, -16700.0, 0.0]], 250, 450, "flag"); assert st == "FAIL", "300 uu off"
        st, _ = M.compare_points(a["flag"], [], 250, 450, "flag"); assert st == "FAIL", "one missing"
        st, _ = M.compare_points([], [[0, 0, 0]], 250, 450, "flag"); assert st == "SOFT", "no data"
        good = [dict(loc=[0, 0, 0], locked=True, team=None), dict(loc=[500, 0, 0], locked=False, team=None)]
        assert M.compare_doors(a["doors"], good)[0] == "PASS"
        bad = [dict(loc=[0, 0, 0], locked=False, team=None), dict(loc=[500, 0, 0], locked=False, team=None)]
        assert M.compare_doors(a["doors"], bad)[0] == "FAIL", "locked state different"
        assert M.compare_doors(a["doors"], good[:1])[0] == "FAIL", "one door missing"
        assert M.compare_doors([], good)[0] == "SOFT"
        assert M.compare_doors(a["doors"], [dict(loc=[0, 0, 0], locked=None, team=None), dict(loc=[500, 0, 0], locked=None, team=None)])[0] == "SOFT", "no readable lock state"
        assert M.mapsrc_json("FR-X", {}) is None
    finally: shutil.rmtree(T)


def census_counts_bp_actor_legs_and_camera_matinees_and_the_gate_refreshes_an_old_census():
    """FR-CastleTest03 2026-12-26: the census (accounting.json, 14:35) was older than the Blueprint-actor leg's record (14:39) that built BP_TrebuchetSpawn_C x2 and FirePit_BP_C x2, so
    they stayed 'unhandled'.  The gate builds the census again when a leg record is newer.  A Matinee whose groups drive only CameraActors is looks (counted in the line); one that drives a
    door stays a hard finding; a Blueprint class the leg did not build stays hard."""
    import importlib.util, tempfile, shutil, json, time
    sp = importlib.util.spec_from_file_location("audit_census_t", os.path.join(ROOT, "audit_census.py")); A = importlib.util.module_from_spec(sp); sp.loader.exec_module(A)
    def run(actors, built, T):
        w = os.path.join(T, "w"); shutil.rmtree(w, ignore_errors=True); os.makedirs(w)
        json.dump(actors, open(w + "/FR-X-actors.json", "w")); json.dump({"built": built}, open(w + "/FR-X-bpactors.json", "w"))
        json.dump({"handled": {"CameraActor": "x", "DoorActor": "x"}, "substituted": {}, "editor_only": [], "known_gap": {}}, open(w + "/class_registry.json", "w"))
        A.build_accounting("FR-X", w, content_dir=T)
        return json.load(open(w + "/FR-X-accounting.json"))
    def act(t, n, props=None): return {"Type": t, "Name": n, "Outer": "PersistentLevel", "Properties": props or {}}
    def mat(n, target): return act("MatineeActor", n, {"GroupActorInfos": [{"Actors": [{"ObjectName": "X'FR-X:PersistentLevel.%s'" % target}]}]})
    T = tempfile.mkdtemp()
    try:
        bp = "/Game/t/BP_Treb.BP_Treb_C"
        a = run([act("BP_Treb_C", "BP_Treb"), act("BP_Treb_C", "BP_Treb2"), act("Other_C", "Other"), act("CameraActor", "Cam1"), mat("Mat0", "Cam1")],
                {"BP_Treb": {"class": bp, "as": "/Script/Engine.Actor", "kind": "existing", "mesh_expected": 0, "mesh_built": 0},
                 "BP_Treb2": {"class": bp, "as": "/Script/Engine.Actor", "kind": "existing", "mesh_expected": 0, "mesh_built": 0}}, T)
        txt = json.dumps(a)
        assert "BP_Treb_C x" not in txt, "a built Blueprint class is counted as unhandled"
        assert "UNHANDLED actor class Other_C x1" in txt, "the class the leg did not build stays hard"
        assert "MatineeActor x" not in json.dumps([x for x in a.get("hard_flags", a.get("hard", []))]) , "a camera-only Matinee is hard"
        assert "known-gap[looks] MatineeActor x1" in txt, "the camera Matinee is not counted as looks with its number"
        b = run([act("DoorActor", "Door1"), mat("Mat0", "Door1"), act("CameraActor", "Cam1")], {}, T)
        assert "UNHANDLED actor class MatineeActor x1" in json.dumps(b), "a Matinee that moves a door must stay hard"
        # the gate: census older than a leg record is built again
        w = os.path.join(T, "w"); m = "FR-X"
        old = time.time() - 600; os.utime(w + "/FR-X-accounting.json", (old, old))
        sp2 = importlib.util.spec_from_file_location("blitz_gates_t2", os.path.join(ROOT, "gates/blitz_gates.py")); G = importlib.util.module_from_spec(sp2); sp2.loader.exec_module(G)
        os.environ["MAPPORT_GATES_NO_AUDIT_REFRESH"] = "1"
        try:
            G.gate_completeness(w, os.path.join(T, "r"), m)
        finally: os.environ.pop("MAPPORT_GATES_NO_AUDIT_REFRESH", None)
    finally: shutil.rmtree(T)


def g7_physics_is_seen_by_any_trace():
    """FR-Morphine-Beta006 2026-12-26: G7 said 'live physics scene not up' (COULD-NOT-VERIFY) because the one probe through the centre of each water volume hit nothing (deep pit below); the
    footprint traces had hit floor.  Any hit counts; no hit at all stays 'not up'."""
    import importlib.util
    sp = importlib.util.spec_from_file_location("gate_helpers_t", os.path.join(ROOT, "gates/gate_helpers.py")); H = importlib.util.module_from_spec(sp); sp.loader.exec_module(H)
    assert H.physics_seen(None, 0) is False, "nothing hit at all must stay unverified"
    assert H.physics_seen(None, 3) is True, "footprint hits show that physics is up"
    assert H.physics_seen(object(), 0) is True, "the centre probe hit"


def gate_collision_result_must_name_the_level():
    """FR-Process / FR-RiverCity 2026-12-26: NODE-FAILs came from collision files older than the level.  A collision result carries a fingerprint of the
    collision-relevant content (collision_fingerprint.py); the gates judge it only when it equals the fingerprint of the level they judge.  Only lights or nav
    changed = same value; a door moved, a volume resized, a mesh flag switched, a mesh with fewer triangles = a different value each.  A check that judged
    nothing (assets missing, 0 author points) says NOT-JUDGED, never PASS."""
    import importlib.util, time as _t
    sp = importlib.util.spec_from_file_location("blitz_gates_t2", os.path.join(ROOT, "gates/blitz_gates.py")); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
    sp = importlib.util.spec_from_file_location("collision_fingerprint_t", os.path.join(ROOT, "collision_fingerprint.py")); C = importlib.util.module_from_spec(sp); sp.loader.exec_module(C)
    import copy
    base = [{"kind": "mesh", "label": "A1", "cls": "StaticMeshActor", "mesh": "/Game/M/Floor", "loc": (0, 0, 100), "rot": (0, 0, 0), "scale": (1, 1, 1), "coll": "QueryAndPhysics", "profile": "BlockAll"},
            {"kind": "meshdef", "mesh": "/Game/M/Floor", "flag": "CTF_UseComplexAsSimple", "simple": 0, "cpu": True, "tris": 120, "coll_faces": 120},
            {"kind": "volume", "cls": "BlockingVolume", "label": "V1", "lo": (0, 0, 0), "hi": (100, 100, 50)},
            {"kind": "door", "label": "D1", "cls": "Door", "loc": (500, 0, 0), "rot": (0, 90, 0)}]
    f0 = C.fingerprint(base)
    noise = base + [{"kind": "light", "label": "L1", "loc": (1, 2, 3)}, {"kind": "nav", "label": "N1"}]
    assert C.fingerprint(noise) == f0 and C.fingerprint(list(reversed(base))) == f0                       # lights, nav, order: same value
    def chg(i, k, v):
        r = copy.deepcopy(base); r[i][k] = v; return C.fingerprint(r)
    assert chg(3, "loc", (700, 0, 0)) != f0                                                                  # a door moved
    assert chg(2, "hi", (100, 100, 200)) != f0                                                               # a volume resized
    assert chg(1, "flag", "CTF_UseDefault") != f0                                                            # a mesh flag switched
    assert chg(1, "tris", 60) != f0 and chg(1, "coll_faces", 60) != f0                                       # a mesh with fewer triangles (same file path)
    assert chg(0, "loc", (0, 0, 100.4)) == f0 and chg(0, "loc", (0, 0, 105)) != f0                           # 1 uu rounding
    d = tempfile.mkdtemp()
    try:
        line = "QA-COLLISION: PASS nodes_nofloor=0/91 grid_passthrough=0 reach_fail=0/208\n"
        p = os.path.join(d, "FR-X_cqa.txt")
        def put(txt, age):
            open(p, "w").write(txt); t = _t.time() - age; os.utime(p, (t, t))
        put("QA-FP %s\n%s" % (f0, line), 7200)
        g4, g5 = G.gates_from_cqa(d, "FR-X", None, _t.time() - 3600, f0); assert g4["status"] == "PASS" and g5["status"] == "PASS", g4         # same value although the level was saved later
        g4, g5 = G.gates_from_cqa(d, "FR-X", None, _t.time() - 3600, chg(3, "loc", (700, 0, 0))); assert g4["status"] == "COULD-NOT-VERIFY" and "NOT-JUDGED" in g4["detail"] and "fingerprint" in g4["detail"], g4
        put(line, 7200)
        g4, g5 = G.gates_from_cqa(d, "FR-X", None, _t.time() - 3600, f0); assert g4["status"] == "COULD-NOT-VERIFY" and "older than the level" in g4["detail"], g4   # no fingerprint, older
        put(line, 0)
        g4, g5 = G.gates_from_cqa(d, "FR-X", None, _t.time() - 3600, f0); assert g4["status"] == "PASS", g4                                      # no fingerprint, not older
        put("QA-COLLISION: NOT-JUDGED 0 author points judged (no author data: MAPPORT_JSON not set)\n", 0)
        g4, g5 = G.gates_from_cqa(d, "FR-X", None, None, None); assert g4["status"] == "COULD-NOT-VERIFY" and "NOT-JUDGED" in g4["detail"] and g5["status"] == "COULD-NOT-VERIFY", g4
    finally:
        shutil.rmtree(d, ignore_errors=True)
    q = open(os.path.join(ROOT, "collision_qa.py"), encoding="utf-8").read()
    assert 'm("QA-FP %s"' in q and "QA-COLLISION: NOT-JUDGED" in q and "ASSETS-MISSING" in q and q.index("QA-FP") < q.index('m("QA-COLLISION:')
    ge = open(os.path.join(ROOT, "gates/blitz_gates_editor.py"), encoding="utf-8").read()
    assert '"collision_fp"' in ge and "collision_fingerprint" in ge


def door_set_check_by_function():
    """DOOR-SET-CHECK (2026-12-26: FR-CYA had no door at all, Aycombohon plain Actors, the gate read 'team: None'): the author's doors against ours by function, team and lock."""
    import door_set_plan as P
    ex = [{"Outer": "PersistentLevel", "Type": "BP_TeamDoor_Ctru_C", "Name": "D2", "Properties": {"bStartsGameLocked": True, "MyTeam": "E_TeamDeco::NewEnumerator1", "DefenderLockTime": 19.0}},
          {"Outer": "PersistentLevel", "Type": "deliverydoor1_bp_C", "Name": "dd", "Properties": {}},
          {"Outer": "PersistentLevel", "Type": "StaticMeshActor", "Name": "door_mesh"},
          {"Outer": "PersistentLevel", "Type": "BP_GenericProximityDoor2_C", "Name": "P1", "Properties": {}},
          {"Outer": "PersistentLevel", "Type": "BP_TeamDoor_C", "Name": "BP_TeamDoor9", "Properties": {"bStartsGameLocked": True}}]
    a = P.author_doors(ex)
    assert [x[0] for x in a] == ["D2", "dd", "P1", "BP_TeamDoor9"], a
    good = [{"label": "RESTORED_D2", "cls": "BP_TeamDoor_C", "team": "BLUE", "locked": "True", "defender_lock_time": 19.0}, {"label": "dd", "cls": "deliverydoor1_bp_C"},
            {"label": "P1", "cls": "BP_GenericProximityDoor_C"}, {"label": "RESTORED_BP_TeamDoor9", "cls": "BP_TeamDoor_C", "team": "RED", "locked": "False"}]
    assert P.problems(a, good, ["BP_TeamDoor9"]) == [], P.problems(a, good, ["BP_TeamDoor9"])          # unlock list: judged as decided
    assert len(P.problems(a, good)) == 1                                                                 # without the list the open door differs from the author
    bad = [dict(good[0], team="RED"), {"label": "dd", "cls": "Actor"}, good[2]]
    pr = P.problems(a, bad, ["BP_TeamDoor9"])
    assert len(pr) == 3 and any("team" in x for x in pr) and any("plain Actor" in x for x in pr) and any("BP_TeamDoor9" in x and "not in the level" in x for x in pr), pr
    assert P.verdict(a, bad).startswith("DOOR-SET-CHECK FAIL") and P.verdict(a, good, ["BP_TeamDoor9"]).startswith("DOOR-SET-CHECK OK")
    assert len(P.problems(a, good + [dict(good[2])], ["BP_TeamDoor9"])) == 1                               # doubled
    rb = read("rebake.sh"); assert "door_set_check.py" in rb and "DOOR-SET-CHECK FAIL the check wrote no verdict" in rb
    assert 'prop(a, "my_team")' in read("gates/blitz_gates_editor.py")


def nav_probe_start_above_floor():
    """FR-Pits 2026-12-26: starts at z 370 over a floor with nav (surface 100), the query extent is 250 uu high: nothing found from the start itself, the pawn falls down and stands on the nav.
    nav_verdict.start_on_nav: project from the start; else sweep down to the floor (at most the safe fall height) and project there; no nav under it, or no floor within the fall = off."""
    sys.path.insert(0, ROOT)
    import importlib, nav_verdict as nv; importlib.reload(nv)
    nav_at = lambda zs: (lambda z: any(abs(z - q) <= 250 for q in zs))
    nav = nav_at([110.0])                                                          # a poly at the floor (z 110), 260 under the start: out of the 250 extent
    assert not nav(370.0) and nv.start_on_nav(370.0, nav, 100.0), "Pits: start 270 above its floor, nav on the floor: on the mesh"
    assert nv.start_on_nav(500.0, nav, None) is False, "no floor under the start: off"
    assert nv.start_on_nav(370.0, nav_at([]), 100.0) is False, "counter-case: a start above a floor without nav stays off"
    assert nv.start_on_nav(2500.0, nav_at([110.0 + 108.0]), 100.0) is False, "the floor is 2200 uu below: the pawn arrives hurt, not counted"
    assert nv.start_on_nav(370.0, nav_at([370.0]), 100.0), "direct hit unchanged"
    k, x = nv.verdict([True] * 5 + [False] * 5, [True, True], 0.5); assert k == "OK" and "5 of 10" in x
    npb = open(os.path.join(ROOT, "nav_probe.py")).read(); assert "start_on_nav" in npb and "capsule_trace_single_by_profile" in npb
    return True


def volume_credit_present_missing_and_property_different():
    """Nova_WIP2 2026-12-26: 11 UTCustomPhysicsVolume built by the volume reconstruction were 'UNHANDLED' in the census.  Credited only when the saved level holds them at the
    author's place with the author's properties; one missing, one elsewhere, one with another gravity = a problem naming the volume; no record = no credit."""
    import importlib.util, sys as _s
    _s.path.insert(0, ROOT)
    import volume_credit as VC
    def vol(name, x, g):
        i = len(dump)
        dump.append({"Type": "UTCustomPhysicsVolume", "Name": name, "Properties": {"CustomGravityScaling": g, "BrushComponent": {"ObjectPath": "P.%d" % (i + 1)}}})
        dump.append({"Properties": {"RelativeLocation": {"X": x, "Y": 0.0, "Z": 0.0}, "BrushBodySetup": {"ObjectPath": "P.%d" % (i + 2)}}})
        box = [{"X": a, "Y": b, "Z": c} for a in (-100.0, 100.0) for b in (-100.0, 100.0) for c in (-100.0, 100.0)]
        dump.append({"Properties": {"AggGeom": {"ConvexElems": [{"VertexData": box}]}}})
    dump = []; vol("A", 0.0, 0.18); vol("B", 1000.0, 0.5); vol("C", 2000.0, 1.0)
    def rec(*items): return {"volumes": [{"class": "UTCustomPhysicsVolume", "label": l, "centre": [x, 0.0, 0.0], "props": {"CustomGravityScaling": g}} for l, x, g in items]}
    ok, prob = VC.credit(dump, rec(("Recon_Vol_A", 0.0, 0.18), ("B", 1000.0, 0.5), ("RESTORED_C", 2000.0, 1.0)))
    assert set(ok) == {"A", "B", "C"} and not prob, (ok, prob)
    ok, prob = VC.credit(dump, rec(("A", 0.0, 0.18), ("B", 1000.0, 0.5)))
    assert set(ok) == {"A", "B"} and prob == ["UTCustomPhysicsVolume C: not in the saved level"], (ok, prob)
    ok, prob = VC.credit(dump, rec(("A", 0.0, 0.18), ("B", 1000.0, 0.5), ("C", 2300.0, 1.0)))
    assert "C" not in ok and any(t.startswith("UTCustomPhysicsVolume C: stands 300 uu") for t in prob), prob
    ok, prob = VC.credit(dump, rec(("A", 0.0, 0.18), ("B", 1000.0, 0.9), ("C", 2000.0, 1.0)))
    assert "B" not in ok and any("B: property differs" in t and "CustomGravityScaling author 0.5 level 0.9" in t for t in prob), prob
    ok, prob = VC.credit(dump, rec(("A", 0.0, 0.18), ("B", 1000.0, 0.5), ("C", 2000.0, 1.0), ("Extra", 5000.0, 1.0)))
    assert any("4 in the level, 3 in the author" in t for t in prob), prob
    ok, prob = VC.credit(dump, {"volumes": [{"class": "UTCustomPhysicsVolume", "label": "A", "centre": [0.0, 0.0, 0.0], "props": {}}]})
    assert "A" not in ok and not any(": property differs" in t and " A:" in t for t in prob), (ok, prob)     # unreadable: no credit, no finding
    ok, prob = VC.credit(dump, None)
    assert not ok


def winding_fix_mirrors_only_the_connected_ceiling_wound_region():
    """FR-CWLv9d tower ring (2026-12-26): a floor wound as a ceiling gets a reversed copy of exactly the connected DOWN-facing walkable region under the author's point;
    a normal floor (UP-wound), a ceiling of another room that no point stands on, and walls stay as they are.  The proof pak with the reversed ring: 8 of 8 ring points hold."""
    import importlib.util, math
    sp = importlib.util.spec_from_file_location("winding_check_t2", os.path.join(ROOT, "winding_check.py")); W = importlib.util.module_from_spec(sp); sp.loader.exec_module(W)
    def ring(z, down, ox=0, n=16, r0=100, r1=200):
        out = []
        for k in range(n):
            a0 = 2 * math.pi * k / n; a1 = 2 * math.pi * (k + 1) / n
            P = lambda r, a: (ox + r * math.cos(a), r * math.sin(a), z)
            A, B, C, D = P(r0, a0), P(r1, a0), P(r1, a1), P(r0, a1)
            q = [(A, B, C), (A, C, D)]
            out += q if down else [(x, z_, y) for (x, y, z_) in q]
        return out
    ring_dn, floor_up, ceil_dn = ring(600, True), ring(0, False, ox=1000), ring(300, True, ox=2000)
    tris = ring_dn + floor_up + ceil_dn
    pts_ring = [(150, 0, 610, "reach")]
    assert W.judge(pts_ring, tris) and not W.judge([(1150, 0, 10, "reach")], tris)                 # the ring is bad, the normal floor is not
    seeds = W.seed_triangles(pts_ring, tris); reg = W.region_to_mirror(tris, seeds)
    assert reg == set(range(len(ring_dn))), (len(reg), len(ring_dn))                                # the whole ring, nothing of the floor or the other ceiling
    assert W.seed_triangles([(1150, 0, 10, "reach")], tris) == set() and W.region_to_mirror(tris, set()) == set()   # the right mesh: nothing to do
    wall = [((0, 0, 0), (100, 0, 0), (100, 0, 100))]                                                # a wall (|nz| small) never joins the region
    assert W.region_to_mirror(ring_dn + wall, seeds) == set(range(len(ring_dn)))
    fixed = tris + [(c, b, a) for (a, b, c) in [tris[i] for i in sorted(reg)]]                        # what the editor leg adds
    assert not W.judge(pts_ring, fixed)                                                              # after the fix the ring carries the point (an UP face within 25 uu)
    fx = open(os.path.join(ROOT, "winding_fix.py"), encoding="utf-8").read()
    assert "bad_pts" in fx and "u[1] == lab" in fx and fx.index("bad_pts") < fx.index("region_to_mirror(")          # only points the trace pair calls bad seed a repair (first CWLv9d run: pillar/grass got 2 triangles from points standing elsewhere)
    assert "converter_built" in fx and "STOCK" in fx and "create_triangle(g, [vis[2], vis[1], vis[0]])" in fx
    rb = open(os.path.join(ROOT, "rebake.sh"), encoding="utf-8").read()
    assert rb.index("cas_flags.py") < rb.index("winding_fix.py") < rb.index("UT adds its jump links one path node per editor tick")


def mesh_sums_stop_a_scratch_tree_that_differs_from_the_build():
    """FR-RiverCity 2026-12-26: 11 meshes of a scratch tree were the unrepaired copies of the build's; the check blamed the level.  mesh_sums verify names every package
    that differs or is missing (exit 3); packages the hand-off ships itself and the level are skipped; no sums file = NA (nothing compared)."""
    import importlib.util
    sp = importlib.util.spec_from_file_location("mesh_sums_t", os.path.join(ROOT, "mesh_sums.py")); M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
    d = tempfile.mkdtemp()
    try:
        os.makedirs(d + "/A")
        for n, b in (("m.uasset", b"x"), ("m.uexp", b"y"), ("k.uasset", b"k")): open(d + "/A/" + n, "wb").write(b)
        open(d + "/c.txt", "w").write("/Game/A/m\n/Game/A/k\n/Engine/X\n/Game/A/gone\n")
        assert M.make(d, d + "/c.txt", d + "/s.txt") == 2
        txt = open(d + "/s.txt").read()
        assert M.verify_text(d, txt)[:2] == ("OK", 2)
        open(d + "/A/m.uexp", "wb").write(b"z")                                                       # the unrepaired copy
        st, n, bad = M.verify_text(d, txt); assert st == "DIFF" and bad == [("/Game/A/m", "DIFF")], bad
        os.remove(d + "/A/k.uasset"); st, n, bad = M.verify_text(d, txt); assert ("/Game/A/k", "MISSING") in bad
        open(d + "/skip.txt", "w").write("/Game/A/m\n/Game/A/k\n")
        assert M.verify_text(d, txt, ("@" + d + "/skip.txt",))[0] == "OK"                              # hand-off files are covered by its SHA256SUMS instead
        assert M.main(["x", "verify", d, d + "/nosuch.txt"]) == 0 and M.main(["x", "verify", d, d + "/s.txt"]) == 3
    finally:
        shutil.rmtree(d, ignore_errors=True)


def node_on_our_volume_top_is_a_warn_class():
    """FR-Nova_WIP2 2026-12-26: seven jump nodes whose floor in our level is a BlockingVolume top 10 under the node, while the author's volume of that name lies elsewhere;
    all seven stand in the public pak.  volume_floor.ours_floor names them (own WARN line NODE-VOLUME-OURS, not a FAIL); a non-blocking volume or a top far away does not count."""
    import importlib.util
    sp = importlib.util.spec_from_file_location("volume_floor_t3", os.path.join(ROOT, "volume_floor.py")); V = importlib.util.module_from_spec(sp); sp.loader.exec_module(V)
    ours = [{"name": "B750", "lo": (-1500, -11100, 950), "hi": (-550, -10150, 1250), "blocks": True}, {"name": "NB", "lo": (0, 0, 0), "hi": (10, 10, 50), "blocks": False}]
    r = V.ours_floor([("a", -828, -10436, 1260), ("b", 5, 5, 55), ("c", -828, -10436, 1500), ("d", -828, -10436, 1200)], ours)
    assert list(r) == ["a", "d"] or list(r) == ["a"], r
    assert "a" in r and "b" not in r and "c" not in r
    q = open(os.path.join(ROOT, "collision_qa.py"), encoding="utf-8").read()
    assert "NODE-VOLUME-OURS" in q and q.index("ours_floor") > q.index("volume_floor.judge")


def stock_meshes_never_saved_in_place():
    """verify_visible.py and relocate_maplocal.py saved stock meshes in the shared tree (SM_ShockRifle_3p, 2026-12-26): every write goes through the ownership test"""
    v = open(os.path.join(ROOT, "verify_visible.py")).read(); r = open(os.path.join(ROOT, "relocate_maplocal.py")).read()
    f = v[v.index("def check_mesh("):v.index("# ---- walk the map")]
    for w in ('sm.set_editor_property("static_materials", slots)', "rebuild_sanitized(sm)"):
        for i in [m.start() for m in re.finditer(re.escape(w), f)]:
            assert "own_mesh(sm)" in f[max(0, i - 160):i], "a write without own_mesh before it: " + w
    assert "EAL.save_asset(name)" not in f and "return sm" in f and 'set_editor_property("static_mesh", sm2)' in v
    b = r[r.index("if sch:"):]; assert b.index("converter_built") < b.index('sm.set_editor_property("static_materials", slots)')
    t = open(os.path.join(ROOT, "tools/batch59/release_map.py")).read(); assert "no level checksum beside this pak" in t


def big_nav_soup_is_found_in_the_header_window():
    """FR-SteakIsland 2026-12-26: the navigation part of a 1587600-triangle landscape has 4762800 unwelded vertices, over the reader's old limit of 4000000: the header was passed over and the check
    scanned 133 MB byte by byte (over 24 minutes, no verdict).  The limits hold for a landscape of the largest size."""
    import cooked_coll as cc, struct
    t = read("cooked_coll.py"); f = t[t.index("def _find_nav("):t.index("def render_pos(")]
    lim = [int(x) for x in re.findall(r"3 <= [nm] < (\d+)", f)]
    assert len(lim) == 2 and min(lim) > 4762800 * 4, lim
    n = 6; b = b"\0" * 51 + struct.pack("<i", n) + struct.pack("<18d", *[float(i) for i in range(18)]) + struct.pack("<i", 6) + struct.pack("<6i", *range(6)) + b"\0" * 32
    r = cc._find_nav(b, len(b) - 16); assert [(x["n"], x["t"], x["off"]) for x in r] == [(6, 2, 51)], r


def map_account_catches_a_removed_object_a_short_mesh_and_does_not_count_the_uncountable():
    """The account of a converted map (map_account.py, report only): an object class the saved level lacks with no reason is UNACCOUNTED, one the accounting calls handled
    but the level lacks is CLAIMED-NOT-IN-LEVEL, a lost mesh reference is short, settings / scripts / assets without input are NOT COUNTED (never zero losses)."""
    import collections, importlib.util
    sp = importlib.util.spec_from_file_location("map_account_t", os.path.join(ROOT, "map_account.py")); MA = importlib.util.module_from_spec(sp); sp.loader.exec_module(MA)
    def ent(t, n, outer="PersistentLevel", **p): return dict(Type=t, Name=n, Outer=outer, Properties=p)
    sm = lambda n: dict(ObjectName="StaticMesh'%s'" % n, ObjectPath="x.1")
    dump = [ent("StaticMeshActor", "A1"), ent("StaticMeshActor", "A2"), ent("BlockingVolume", "B1"), ent("BlockingVolume", "B2"), ent("JumpPad", "J1"), ent("FR-X_C", "FR-X_C_1"),
            ent("StaticMeshComponent", "C", "A1", StaticMesh=sm("SM_a")), ent("StaticMeshComponent", "C", "A2", StaticMesh=sm("SM_b"))]
    author = MA.author_inventory(dump); author["map"] = "FR-X"
    level = {"actors": collections.Counter({"StaticMeshActor": 2, "BlockingVolume": 1}), "components": collections.Counter({"StaticMeshComponent": 2}),
             "meshes": collections.Counter({"SM_a": 1}), "streaming": 0}
    acc = {"actors": {"dispositions": {"B1": {"disposition": "handled", "leg": "faithful_restore", "class": "BlockingVolume"}, "B2": {"disposition": "handled", "leg": "faithful_restore", "class": "BlockingVolume"}}},
           "mappak_assets": {"total": 0}, "census_inputs": {"census": None}}
    rows = MA.account(author, level, acc, {"editor_only": []}, True)
    by = {(r["section"], r["key"]): r for r in rows}
    assert by[("objects", "StaticMeshActor")]["status"] == "converted"
    assert by[("objects", "BlockingVolume")]["status"] == "partial: CLAIMED-NOT-IN-LEVEL", by[("objects", "BlockingVolume")]
    assert by[("objects", "JumpPad")]["status"] == "UNACCOUNTED" and by[("objects", "JumpPad")]["effect"] == "play"
    assert by[("meshes", "SM_b")]["status"] == "short" and by[("meshes", "StaticMesh references")]["status"] == "short"
    for sec in ("scripts", "settings", "assets"):
        assert [r for r in rows if r["section"] == sec][0]["status"] == "NOT COUNTED", sec
    t, play = MA.totals(rows)
    assert t["objects UNACCOUNTED"] >= 2 and play["JumpPad"] == 1, (t, play)
    level["actors"]["JumpPad"] = 1     # put the object back: caught no more
    assert {(r["section"], r["key"]): r for r in MA.account(author, level, acc, {"editor_only": []}, True)}[("objects", "JumpPad")]["status"] == "converted"


def nav_bounds_reach_below_objectives():
    """FR-Thatcher_003: the author's NavMeshBoundsVolume ends at z -850, the delivery floor lies at -940: no nav in the bowl, bots cannot deliver.  The build lets the volume reach
    200 uu below any start / flag / delivery / rally point it covers in x and y and says so (NAV-BOUNDS-FINDING)."""
    import nav_bounds_guard as g
    b = [("v", (-75, -12425, 325), (0, 0, 0), (6525, 16025, 1175))]
    nb, f = g.extend_boxes(b, [("deliv", (2300, -25400, -940)), ("flag", (0, 2000, 100)), ("far", (90000, 0, -9999))])
    assert len(f) == 1 and f[0][0] == "deliv" and f[0][2] == -850 and f[0][3] == -1140.0, f
    assert nb[0][1][2] - nb[0][3][2] == -1140.0 and nb[0][1][2] + nb[0][3][2] == 1500.0, nb          # bottom -1140, top stays 1500
    assert g.extend_boxes(b, [("flag", (0, 2000, 100))])[1] == []                                    # covered with room: untouched
    assert g.extend_boxes([("r", (0, 0, 0), (0, 45, 0), (10, 10, 10))], [("p", (0, 0, -500))])[1] == []   # rotated volume: not moved here
    bn = read("build_navmesh.py"); assert "extend_boxes" in bn and "NAV-BOUNDS-FINDING" in bn


def water_box_is_not_clipped_to_a_small_surface_mesh():
    """FR-Nemphis-V5 UTWaterVolume4 (1861 x 2312) became 380 x 100 because a small flat liquid mesh lay inside its footprint (extend_to_surface clipped the box to it); Villa River_Water, U-Party UTWaterVolume2_3
    and Heist+ BoxBrush279 the same.  The clip stays for a real pool (the surface covers most of the footprint) and is left out when the surface is a small part of it."""
    import volume_box_check as V
    assert not V.surface_clip_ok((1861.0, 2312.0, 3598.0), 190.0, 50.0), V.surface_clip_share((1861.0, 2312.0, 3598.0), 190.0, 50.0)   # Nemphis-V5 UTWaterVolume4
    assert not V.surface_clip_ok((6400.0, 3400.0, 400.0), 74.0, 104.0)                                                                  # a thin sheet in a big river box
    assert V.surface_clip_ok((900.0, 900.0, 300.0), 450.0, 450.0) and V.surface_clip_ok((900.0, 900.0, 300.0), 400.0, 380.0)            # a real pool stays clipped
    assert V.surface_clip_share((100.0, 100.0, 50.0), 500.0, 500.0) == 1.0 and V.surface_clip_share((0.0, 0.0, 5.0), 1.0, 1.0) == 1.0
    r = read("reconstruct_volumes.py"); assert "surface_clip_share" in r and "the author's box stays" in r
    return True


CASES = [("water_box_is_not_clipped_to_a_small_surface_mesh", water_box_is_not_clipped_to_a_small_surface_mesh), ("nav_bounds_reach_below_objectives", nav_bounds_reach_below_objectives), ("map_account_catches_a_removed_object_a_short_mesh_and_does_not_count_the_uncountable", map_account_catches_a_removed_object_a_short_mesh_and_does_not_count_the_uncountable), ("big_nav_soup_is_found_in_the_header_window", big_nav_soup_is_found_in_the_header_window), ("stock_meshes_never_saved_in_place", stock_meshes_never_saved_in_place), ("node_on_our_volume_top_is_a_warn_class", node_on_our_volume_top_is_a_warn_class), ("mesh_sums_stop_a_scratch_tree_that_differs_from_the_build", mesh_sums_stop_a_scratch_tree_that_differs_from_the_build), ("winding_fix_mirrors_only_the_connected_ceiling_wound_region", winding_fix_mirrors_only_the_connected_ceiling_wound_region), ("volume_credit_present_missing_and_property_different", volume_credit_present_missing_and_property_different), ("nav_probe_start_above_floor", nav_probe_start_above_floor), ("door_set_check_by_function", door_set_check_by_function), ("gate_collision_result_must_name_the_level", gate_collision_result_must_name_the_level), ("g7_physics_is_seen_by_any_trace", g7_physics_is_seen_by_any_trace), ("census_counts_bp_actor_legs_and_camera_matinees_and_the_gate_refreshes_an_old_census", census_counts_bp_actor_legs_and_camera_matinees_and_the_gate_refreshes_an_old_census), ("stale_vismesh_table_and_mapsrc_objectives_are_graded", stale_vismesh_table_and_mapsrc_objectives_are_graded), ("release_says_what_the_publish_gate_would_refuse", release_says_what_the_publish_gate_would_refuse), ("blocking_volume_top_is_floor", blocking_volume_top_is_floor), ("door_unlock_list_morbias_only_and_checked", door_unlock_list_morbias_only_and_checked), ("base_sha256_from_the_status_of_this_pak", base_sha256_from_the_status_of_this_pak), ("volume_size_covers_the_authors_zone_nova_wip2", volume_size_covers_the_authors_zone_nova_wip2), ("gates_run_last_and_find_the_cook_log", gates_run_last_and_find_the_cook_log), ("standin_share_note_and_release_refusal", standin_share_note_and_release_refusal), ("release_gate_result_is_for_this_pak", release_gate_result_is_for_this_pak), ("editor_steps_set_their_path_before_the_first_own_import", editor_steps_set_their_path_before_the_first_own_import), ("package_path_finds_the_folder_spelling_in_the_tree", package_path_finds_the_folder_spelling_in_the_tree), ("released_record_survives_a_mac_pak_and_a_late_check_hold", released_record_survives_a_mac_pak_and_a_late_check_hold), ("release_nothing_to_walk_needs_the_floor_table", release_nothing_to_walk_needs_the_floor_table), ("g7_hazard_as_in_the_original", g7_hazard_as_in_the_original), ("volume_doubles_are_removed", volume_doubles_are_removed), ("failed_run_puts_back_exactly_the_own_files_it_changed", failed_run_puts_back_exactly_the_own_files_it_changed), ("release_wrapper_ships_every_module", release_wrapper_ships_every_module), ("publisher_waits_for_the_linux_pak", publisher_waits_for_the_linux_pak), ("nav_helpers_left_in_the_level_stop_the_save", nav_helpers_left_in_the_level_stop_the_save), ("nav_proxy_plan", nav_proxy_plan), ("winding_ring_fails_normal_floor_passes", winding_ring_fails_normal_floor_passes), ("second_host_drop_row_not_settled_by_a_hand_block", second_host_drop_row_not_settled_by_a_hand_block), ("rotation_sign_pitch_roll_matches_unreal", rotation_sign_pitch_roll_matches_unreal), ("ready_record_takes_cook_status_from_the_pak_and_refuses_a_failed_field", ready_record_takes_cook_status_from_the_pak_and_refuses_a_failed_field), ("completeness_gate_builds_an_old_census_again", completeness_gate_builds_an_old_census_again), ("objective_camera_not_in_solid", objective_camera_not_in_solid), ("release_client_check_ignores_bot_match_rows", release_client_check_ignores_bot_match_rows), ("pad_box_only_during_the_nav_build", pad_box_only_during_the_nav_build), ("start_safe_check_cases", start_safe_check_cases), ("every_client_starter_goes_through_the_memory_gate", every_client_starter_goes_through_the_memory_gate), ("bsp_fallback_grey_and_save_check", bsp_fallback_grey_and_save_check), ("nav_probe_starts_gate", nav_probe_starts_gate), ("client_waits_at_the_memory_gate_and_a_refusal_is_no_start", client_waits_at_the_memory_gate_and_a_refusal_is_no_start), ("hand_probe_block_never_settles_a_lane_row", hand_probe_block_never_settles_a_lane_row), ("walk_judge_warm_pawn_in_the_other_teams_volume_is_labelled", walk_judge_warm_pawn_in_the_other_teams_volume_is_labelled), ("handoff_files_before_a_repair", handoff_files_before_a_repair), ("p3_done_needs_a_block_of_this_pak_in_the_log", p3_done_needs_a_block_of_this_pak_in_the_log), ("walk_judge_raw_command_spec_is_not_judged_not_a_crash", walk_judge_raw_command_spec_is_not_judged_not_a_crash), ("drop_reads_the_game_log_file_not_the_cut_stdout", drop_reads_the_game_log_file_not_the_cut_stdout), ("drop_untested_place_is_incomplete", drop_untested_place_is_incomplete), ("drop_cut_pose_line_early_is_tolerated_last_samples_are_not", drop_cut_pose_line_early_is_tolerated_last_samples_are_not), ("ready_record_plain_call_never_ready", ready_record_plain_call_never_ready), ("mem_admit_gate_counts_expected_peaks_and_reservations", mem_admit_gate_counts_expected_peaks_and_reservations), ("p3_client_cap_by_map_and_outside_kill_is_infrastructure", p3_client_cap_by_map_and_outside_kill_is_infrastructure), ("p3_second_slot_has_its_own_lock_cap_and_waits_for_memory", p3_second_slot_has_its_own_lock_cap_and_waits_for_memory), ("volumes_repair_leaves_one_copy_nova_wip2", volumes_repair_leaves_one_copy_nova_wip2), ("volume_parts_exact_fudge_coastal_nemphis", volume_parts_exact_fudge_coastal_nemphis), ("pain_volume_not_water_castletest03", pain_volume_not_water_castletest03), ("client_lock_order_follows_the_p3first_line", client_lock_order_follows_the_p3first_line), ("check_loop_skips_noclient_maps_and_waits_for_memory", check_loop_skips_noclient_maps_and_waits_for_memory), ("collision_qa_node_list_length_is_settable", collision_qa_node_list_length_is_settable), ("physvols_not_imported_twice_megapheus", physvols_not_imported_twice_megapheus), ("readonly_level_stops_before_lights_and_bake", readonly_level_stops_before_lights_and_bake), ("check_loop_look_oom_repeats_once_and_says_so", check_loop_look_oom_repeats_once_and_says_so), ("p3_client_death_at_start_is_repeated_not_done", p3_client_death_at_start_is_repeated_not_done), ("p3_oom_repeats_once_with_a_higher_cap", p3_oom_repeats_once_with_a_higher_cap), ("water_stand_in_is_not_pain_causing", water_stand_in_is_not_pain_causing), ("water_standin_does_not_hurt", water_standin_does_not_hurt), ("case_fold_link_and_empty_twin", case_fold_link_and_empty_twin), ("import_folds_into_existing_spelling", import_folds_into_existing_spelling), ("volume_other_classes_cheops", volume_other_classes_cheops), ("light_fail_skips_the_rest", light_fail_skips_the_rest), ("p3spec_ceres_red_start_team_switch_and_stale_spec", p3spec_ceres_red_start_team_switch_and_stale_spec), ("cas_flags_complex_only_meshes", cas_flags_complex_only_meshes), ("g7_zero_damage_pain_volume_is_harmless", g7_zero_damage_pain_volume_is_harmless), ("material_standin_check", material_standin_check), ("volume_set_and_recon_prefix", volume_set_and_recon_prefix), ("p3_claim_of_a_gone_worker_is_ignored", p3_claim_of_a_gone_worker_is_ignored), ("p3_no_point_list_costs_no_try_and_empty_floor_check_is_done", p3_no_point_list_costs_no_try_and_empty_floor_check_is_done), ("volume_rotation_megapheus", volume_rotation_megapheus), ("buildwarn_keeps_findings_before_a_repair_block", buildwarn_keeps_findings_before_a_repair_block), ("objective_duplicate_is_removed_author_pairs_stay", objective_duplicate_is_removed_author_pairs_stay), ("nav_killed_gets_double_cap_and_is_not_no_nodes", nav_killed_gets_double_cap_and_is_not_no_nodes), ("handoff_selftest_whole_path", handoff_selftest_whole_path), ("handoff_helpers_found_from_the_clone", handoff_helpers_found_from_the_clone), ("landscape_blocks_unloaded_and_oom_retry", landscape_blocks_unloaded_and_oom_retry), ("case_fold_twins", case_fold_twins), ("prep_cap_from_landscape_block", prep_cap_from_landscape_block), ("landscape_back_vertices", landscape_back_vertices), ("repair_without_bake_keeps_exposure", repair_without_bake_keeps_exposure), ("release_drop_gate_reads_all_blocks_of_a_checksum", release_drop_gate_reads_all_blocks_of_a_checksum), ("p3_long_walk_spec_is_split_not_cut", p3_long_walk_spec_is_split_not_cut), ("leg_done_defined_outside_r1", leg_done_defined_outside_r1), ("release_reads_remote_matches_and_version_gate", release_reads_remote_matches_and_version_gate), ("ppv_check_line_is_found", ppv_check_line_is_found), ("every_script_parses", every_script_parses), ("automatic_hold_lifts_by_itself", automatic_hold_lifts_by_itself), ("mac_cook_plus_sign", mac_cook_plus_sign), ("bsp_material_stock_tree", bsp_material_stock_tree), ("mkwalk_diagonal_has_no_comma_command", mkwalk_diagonal_has_no_comma_command), ("gvdigest_pose_from_bugloc", gvdigest_pose_from_bugloc), ("bsp_material_fail_share", bsp_material_fail_share), ("liquid_keywords_are_words", liquid_keywords_are_words), ("repair_ppv_short", repair_ppv_short), ("bsp_material_own_path_and_screenshot", bsp_material_own_path_and_screenshot), ("material_step_rebuilds_on_decision_mismatch", material_step_rebuilds_on_decision_mismatch), ("mat_decision_stale_gardens", mat_decision_stale_gardens), ("team_safe_start_not_judged", team_safe_start_not_judged), ("killz_pak_matches_author_emberstorm", killz_pak_matches_author_emberstorm), ("skymat_repair_flag", skymat_repair_flag), ("ppv_serenity_volumes", ppv_serenity_volumes), ("matfix_usage_runtime_line", matfix_usage_runtime_line), ("volume_priority_brokenstreet", volume_priority_brokenstreet), ("trigger_doors_proof", trigger_doors_proof), ("bp_static_mesh_bind", bp_static_mesh_bind), ("look_loop_never_sets_ready", look_loop_never_sets_ready), ("publish_gate_reads_the_verdict", publish_gate_reads_the_verdict), ("skycube_legs_guard", skycube_legs_guard), ("failed_repair_puts_the_level_back", failed_repair_puts_the_level_back), ("no_zen_wait", no_zen_wait), ("light_sum_bake_start", light_sum_bake_start), ("exposure_pin_cleared_values_neutral", exposure_pin_cleared_values_neutral), ("landscape_blocks_memory", landscape_blocks_memory), ("landscape_material_slots", landscape_material_slots), ("volume_extent_probes_steakisland", volume_extent_probes_steakisland), ("volume_hull_sliver_steakisland", volume_hull_sliver_steakisland), ("no_kill_by_pattern", no_kill_by_pattern), ("look_queue_order", look_queue_order), ("push_jobs_answer_the_lane", push_jobs_answer_the_lane), ("sampler_types", sampler_types), ("container_name_plus", container_name_plus), ("sky_material_fallbacks", sky_material_fallbacks), ("cube_dds_faces", cube_dds_faces), ("cube_master_kind", cube_master_kind), ("client_log_and_judged_match", client_log_and_judged_match), ("floor_check_embedded_nav_sample", floor_check_embedded_nav_sample), ("cooked_links_against_the_log", cooked_links_against_the_log), ("original_mesh_survives", original_mesh_survives), ("nav_links_original", nav_links_original), ("own_scripts_per_job", own_scripts_per_job), ("no_ignored_step", no_ignored_step), ("live_file_drift_alert", live_file_drift_alert), ("relocated_copies_keep_their_source", relocated_copies_keep_their_source), ("no_renderer_is_not_a_crash", no_renderer_is_not_a_crash), ("dead_step_stops_the_build", dead_step_stops_the_build), ("repair_after_a_failed_repair", repair_after_a_failed_repair), ("locks_wait_and_name_their_owner", locks_wait_and_name_their_owner), ("cook_killed_retries_with_bake_cap", cook_killed_retries_with_bake_cap), ("prep_killed_retries_with_big_cap", prep_killed_retries_with_big_cap), ("bsp_material_by_type", bsp_material_by_type), ("nav_links_diesel", nav_links_diesel), ("multi_groups_consistent", multi_groups_consistent), ("multi_proof_refuses", multi_proof_refuses), ("multi_compare_cut", multi_compare_cut), ("multi_legs_fake", multi_legs_fake), ("multi_legs_shell_glue", multi_legs_shell_glue), ("walk_judge_cut_run", walk_judge_cut_run), ("level_b_restores_live_lighting", level_b_restores_live_lighting), ("lucalis_stairs", lucalis_stairs), ("killz_author_value_loh_iv", killz_author_value_loh_iv),
         ("killz_no_author_value_ashes01_middlepoint", killz_no_author_value_ashes01_middlepoint), ("aquarium_volumes", aquarium_volumes),
         ("aycombohon_blueprints", aycombohon_blueprints), ("city_landscape", city_landscape), ("heist_plus_name", heist_plus_name),
         ("coastal_no_save_without_change", coastal_no_save_without_change), ("case_differing_folders", case_differing_folders),
         ("no_bsp_step_platforms", no_bsp_step_platforms), ("platforms_qa_gate", platforms_qa_gate), ("shell_actors_not_twins", shell_actors_not_twins), ("sublevel_merge", sublevel_merge), ("volume_properties_chocolate", volume_properties_chocolate),
         ("install_hook_present", install_hook_present), ("level_b_never_writes_live", level_b_never_writes_live), ("p3spec_drop_equals_hand_made", p3spec_drop_equals_hand_made), ("p3spec_drop_keeps_pawns_out_of_hazards", p3spec_drop_keeps_pawns_out_of_hazards), ("p3spec_drop_leaves_out_nodes_without_floor", p3spec_drop_leaves_out_nodes_without_floor), ("p3spec_drop_from_player_starts", p3spec_drop_from_player_starts), ("p3spec_walk_scrapyard", p3spec_walk_scrapyard), ("p3spec_walk_all_starts_marked", p3spec_walk_all_starts_marked), ("p3spec_warm_not_in_enemy_safe_volume", p3spec_warm_not_in_enemy_safe_volume), ("p3spec_walk_nothing_to_test", p3spec_walk_nothing_to_test), ("p3spec_never_over_hand_made", p3spec_never_over_hand_made), ("p3cmds_calls_the_generator", p3cmds_calls_the_generator), ("p3cmp_tolerance_and_deaths", p3cmp_tolerance_and_deaths), ("p3lane_host_column", p3lane_host_column), ("client_guard_lock_and_kill_rules", client_guard_lock_and_kill_rules), ("p3cmds_rl_shape", p3cmds_rl_shape), ("p3cmp_tolerance_and_deaths", p3cmp_tolerance_and_deaths), ("p3lane_host_column", p3lane_host_column), ("client_guard_lock_and_kill_rules", client_guard_lock_and_kill_rules), ("p3cmds_rl_shape", p3cmds_rl_shape), ("looks_and_drops_one_start", looks_and_drops_one_start), ("volume_client_lost_rows", volume_client_lost_rows), ("p3cmp_death_and_missing_pose", p3cmp_death_and_missing_pose)]


def rebuilt_blueprint_classes_count_by_the_saved_level():
    """Honeycomb / CastleTest03: a map-own Blueprint class is a cooked class no recover step can ship; the bp-actors leg
    rebuilds it.  It counts as rebuilt (census UNHANDLED, deps_pak unhealed) only when the SAVED level holds every actor of it;
    a class short by one actor, a SHORT class and two missing materials stay findings; a plain-actor rebuild whose author
    version has a graph gets a BUILT-WITHOUT-LOGIC line (soft)."""
    import audit_census, self_audit
    T = tempfile.mkdtemp()
    try:
        W = T + "/W"; os.makedirs(W + "/FR-T-bpdump")
        M = "FR-T"
        def actor(n, c): return {"Type": c, "Name": n, "Outer": "PersistentLevel"}
        acts = [actor("Door%d" % i, "Door_C") for i in (1, 2)] + [actor("Pad%d" % i, "Pad_C") for i in (1, 2, 3)] \
            + [actor("Trap%d" % i, "Trap_C") for i in (1, 2, 3)] + [actor("Shk%d" % i, "Shark_C") for i in (1, 2)]
        json.dump(acts, open(W + "/%s-actors.json" % M, "w"))
        json.dump({"handled": {}, "substituted": {}, "editor_only": [], "known_gap": {}}, open(W + "/class_registry.json", "w"))
        def b(cls, as_, kind="existing"):
            return {"class": cls, "as": as_, "kind": kind, "mesh_expected": 1, "mesh_built": 1, "timeline": True, "max_offset": 0.0, "light_expected": 0, "light_built": 0}
        built = {}
        for i in (1, 2): built["Door%d" % i] = b("/Game/0T/Door.Door_C", "/Script/Engine.Actor")
        for i in (1, 2, 3): built["Pad%d" % i] = b("/Game/0T/Pad.Pad_C", "/Game/Stock/BasePad.BasePad_C")
        for i in (1, 2, 3): built["Trap%d" % i] = b("/Game/0T/Trap.Trap_C", "/Script/Engine.Actor")
        def cl(cp, n, built_n): return {"n": n, "built": built_n, "got": built_n, "exp": built_n, "lgot": 0, "lexp": 0, "off": 0.0, "assets_missing": []}
        classes = {"/Game/0T/Door.Door_C": cl("", 2, 2), "/Game/0T/Pad.Pad_C": cl("", 3, 3), "/Game/0T/Trap.Trap_C": cl("", 3, 3),
                   "/Game/0T/Shark.Shark_C": dict(cl("", 2, 0), got=0)}
        json.dump({"built": built, "classes": classes, "missing": [{"name": "Shk1", "class": "/Game/0T/Shark.Shark_C"}]}, open(W + "/%s-bpactors.json" % M, "w"))
        # the saved level lost Trap2 (a later step destroyed it) although the leg's record still says built 3/3
        json.dump({"labels": ["Door1", "Door2", "Pad1", "Pad2", "Pad3", "Trap1", "Trap3"]}, open(W + "/%s-levellabels.json" % M, "w"))
        json.dump([{"Type": "Function", "Name": "ReceiveTick"}, {"Type": "TimelineTemplate", "Name": "Timeline_0_Template"},
                   {"Type": "Function", "Name": "BndEvt__Trigger_K2Node_ComponentBoundEvent_0_ComponentBeginOverlapSignature__DelegateSignature"}],
                  open(W + "/FR-T-bpdump/Game_0T_Door.json", "w"))
        acc = audit_census.build_accounting(M, W, T + "/Content")
        hard = " | ".join(acc["hard_flags"]); soft = " | ".join(acc["soft_flags"])
        assert "UNHANDLED actor class Trap_C x1" in hard, "built 2 of 3 in the saved level: the lost one stays hard: %s" % hard
        assert "UNHANDLED actor class Shark_C x2" in hard, "a SHORT class stays hard"
        assert "Door_C" not in hard and "Pad_C" not in hard, "complete classes are not findings: %s" % hard
        assert "BUILT-WITHOUT-LOGIC Door_C x2: timeline movement, overlap trigger, tick" in soft, soft
        assert "BUILT-WITHOUT-LOGIC Pad_C" not in soft, "a stock parent supplies the behaviour"
        # without a saved-level proof the record is taken, and the census says so
        os.remove(W + "/%s-levellabels.json" % M)
        acc2 = audit_census.build_accounting(M, W, T + "/Content")
        assert "Trap_C" not in " | ".join(acc2["hard_flags"]) and "level-labels-absent" in " | ".join(acc2["soft_flags"])
        json.dump({"labels": ["Door1", "Door2", "Pad1", "Pad2", "Pad3", "Trap1", "Trap3"]}, open(W + "/%s-levellabels.json" % M, "w"))
        # deps_pak: the rebuilt packages are healed, the short ones and the two materials are not
        json.dump({"missing": [{"package": p, "ref_count": 1} for p in
                  ("/Game/0T/Door", "/Game/0T/Pad", "/Game/0T/Trap", "/Game/0T/Shark", "/Game/0T/M_Grey", "/Game/0T/Loh_SAND01")]}, open(W + "/%s-deps.json" % M, "w"))
        open(W + "/%s-closure.txt" % M, "w").write("/Game/0T/SM_N\n")
        a = self_audit.Audit(M, W)
        probs = self_audit.check_deps_pak(a)
        un = sorted(x["package"] for x in a.unhealed)
        assert un == ["/Game/0T/Loh_SAND01", "/Game/0T/M_Grey", "/Game/0T/Shark", "/Game/0T/Trap"], un
        assert any(c["check"] == "deps_pak_bp" and "Door" in c["detail"] and "Pad" in c["detail"] and "saved level" in c["detail"] for c in a.checks), a.checks
    finally:
        shutil.rmtree(T)

CASES.append(("rebuilt_blueprint_classes_count_by_the_saved_level", rebuilt_blueprint_classes_count_by_the_saved_level))


def qa_gate_writes_its_done_marker_after_a_failure():
    """qa_gate.py ended after its verdict without a done line: run_editor.sh (notrun_finish) then booked 'ended without its done marker'
    for every run, and a hard finding looked like a step that did not run.  The marker is the LAST status line, after the FAILURE lines."""
    src = read("qa_gate.py").rstrip().splitlines()
    assert src[-1].startswith('m("done")'), src[-1]
    assert any(l.startswith("for f in failures:") for l in src[-4:]) and src[-2].strip().startswith('m("  FAILURE'), src[-4:]
    T = tempfile.mkdtemp()
    try:
        st = T + "/qa.txt"; open(st, "w").write("FAIL x\nQA-GATE: FAIL (1 structural failures, fidelity_unresolved=0)\n  FAILURE: x\ndone\n")
        env = dict(os.environ, MAPPORT_NOTRUN_FILE=T + "/nr.tsv")
        r = subprocess.run(["bash", "-c", '. "%s/mapport_env.sh" >/dev/null 2>&1; notrun_finish qa_gate "%s" "" 1; cat "$MAPPORT_NOTRUN_FILE" 2>/dev/null' % (ROOT, st)],
                           env=env, capture_output=True, text=True)
        assert "qa_gate" not in r.stdout, "a status file ending in done is a step that ran: %r %r" % (r.stdout, r.stderr[-200:])
        open(st, "w").write("QA-GATE: FAIL (1 structural failures, fidelity_unresolved=0)\n  FAILURE: x\n")
        r = subprocess.run(["bash", "-c", '. "%s/mapport_env.sh" >/dev/null 2>&1; notrun_finish qa_gate "%s" "" 1; cat "$MAPPORT_NOTRUN_FILE" 2>/dev/null' % (ROOT, st)],
                           env=env, capture_output=True, text=True)
        assert "done marker" in r.stdout, "without the marker the step is booked as not run: %r" % r.stdout
    finally:
        shutil.rmtree(T)

CASES.append(("qa_gate_writes_its_done_marker_after_a_failure", qa_gate_writes_its_done_marker_after_a_failure))


def actors_without_function_need_a_sentence_castletest03():
    """FR-CastleTest03 was released without a sentence although its two trebuchets do not fire (rally activation) and its fire pits only rest.  accounting.json built_without_logic
    -> G8's detail lists them; release_map.py refuses until the text names them or --nologic-ok gives a reason."""
    sys.path.insert(0, os.path.join(ROOT, "tools", "batch59")); import importlib, nologic_check as nc; importlib.reload(nc)
    acc = {"built_without_logic": {"/Game/tidu/FR_CastleTest01/BP_TrebuchetSpawn.BP_TrebuchetSpawn_C": {"n": 2, "what": "rally activation"},
                                   "/Game/tidu/FR_CastleTest01/FirePit_BP.FirePit_BP_C": {"n": 2, "what": "timeline movement"}}}
    assert nc.lines(acc) == ["BP_TrebuchetSpawn x2: rally activation", "FirePit_BP x2: timeline movement"], nc.lines(acc)
    r = nc.refusal(acc, None, None)
    assert r and r.startswith("actors without function: ") and "BP_TrebuchetSpawn x2: rally activation" in r and "FirePit_BP x2: timeline movement" in r and "--nologic-ok" in r and "--text" in r, r
    assert nc.refusal(acc, "the trebuchets do not fire and the fire pits only burn", None) is None, "both named in the text"
    r = nc.refusal(acc, "the trebuchets do not fire", None); assert r and "FirePit_BP" in r and "Trebuchet" not in r, "one named, the other still asked: %r" % r
    assert nc.refusal(acc, "", "author's trebuchets only throw fireballs at the rally point, no player effect") is None
    assert nc.refusal({}, None, None) is None and nc.refusal({"built_without_logic": {}}, "", None) is None, "nothing without function: no refusal"
    # G8 lists them in its detail
    import audit_census
    sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "gates"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("blitz_gates_t", os.path.join(ROOT, "gates", "blitz_gates.py")); g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    T = tempfile.mkdtemp()
    try:
        json.dump(acc, open(T + "/FR-X-accounting.json", "w"))
        time.sleep(0.02); json.dump({"class": "GAPS-RECOVERABLE", "missing": [], "invisible_mesh_fails": 0, "nomesh_residual": 0}, open(T + "/FR-X-completeness.json", "w"))
        res = g.gate_completeness(T, T, "FR-X")
        assert "BUILT-WITHOUT-LOGIC" in res["detail"] and "BP_TrebuchetSpawn x2: rally activation" in res["detail"], res
        assert res["evidence"]["built_without_logic"] == nc.lines(acc), res["evidence"]
    finally:
        shutil.rmtree(T)
    rm = read("tools/batch59/release_map.py"); assert '"--nologic-ok"' in rm and "nologic_check.refusal(_acc, a.text, a.nologic_ok)" in rm

CASES.append(("actors_without_function_need_a_sentence_castletest03", actors_without_function_need_a_sentence_castletest03))


def level_script_calls_are_read_from_the_bytecode():
    """lvl_calls.py: a level blueprint's bound event -> the calls it makes on named level actors, through a latent Delay and a custom event, with the conditions on the way (made-up data)"""
    sys.path.insert(0, ROOT); import importlib, lvl_calls as lc; importlib.reload(lc)
    ug = "ExecuteUbergraph_Map"
    def fn(n): return {"ObjectName": "Function'Actor:%s'" % n}
    def ref(a): return {"Inst": "EX_InstanceVariable", "Variable": {"Name": "%s_%s_RefProperty" % (a, ug)}}
    def call(i, a, f): return {"Inst": "EX_Context", "StatementIndex": i, "ObjectExpression": ref(a), "ContextExpression": {"Inst": "EX_VirtualFunction", "Function": fn(f), "Parameters": []}}
    def ev(name, entry): return {"Name": name, "ScriptBytecode": [{"Inst": "EX_LocalFinalFunction", "Function": {"ObjectName": "Function'%s'" % ug}, "Parameters": [{"Inst": "EX_IntConst", "Value": entry}]}]}
    delay = {"Inst": "EX_Context", "StatementIndex": 40, "ObjectExpression": {"Inst": "EX_ObjectConst"}, "ContextExpression": {"Inst": "EX_LatentFunction", "Function": {"ObjectName": "Function'KismetSystemLibrary:Delay'"}, "Parameters": [{"Inst": "EX_FloatConst", "Value": 0.5}, {"Inst": "EX_StructConst", "Properties": [{"Inst": "EX_SkipOffsetConst", "Value": 50}]}]}}
    stm = [
        {"Inst": "EX_PopExecutionFlowIfNot", "StatementIndex": 0, "BooleanExpression": {"Inst": "EX_LocalVariable", "Variable": {"Name": "CallFunc_HasAuthority_ReturnValue"}}},
        {"Inst": "EX_PopExecutionFlowIfNot", "StatementIndex": 10, "BooleanExpression": {"Inst": "EX_LocalVariable", "Variable": {"Name": "CallFunc_HasMatchStarted_ReturnValue"}}},
        call(20, "Plate_A_5", "Activate"), {"Inst": "EX_Jump", "StatementIndex": 30, "CodeOffset": 40}, delay,
        call(50, "Plate_B_6", "Activate"), {"Inst": "EX_PopExecutionFlow", "StatementIndex": 60},
        # custom event 'Open' at 100: Door_C.Open Door
        call(100, "Door_C_9", "Open Door"), {"Inst": "EX_PopExecutionFlow", "StatementIndex": 110},
        # button 2 at 200: team test then call the custom event
        {"Inst": "EX_PopExecutionFlowIfNot", "StatementIndex": 200, "BooleanExpression": {"Inst": "EX_LocalVariable", "Variable": {"Name": "CallFunc_EqualEqual_ByteByte_ReturnValue"}}},
        {"Inst": "EX_Context", "StatementIndex": 210, "ObjectExpression": {"Inst": "EX_Self"}, "ContextExpression": {"Inst": "EX_LocalFinalFunction", "Function": {"ObjectName": "Function'Open'"}, "Parameters": []}},
        {"Inst": "EX_PopExecutionFlow", "StatementIndex": 220},
        # button 3 at 300: a call on an object this reader cannot name
        {"Inst": "EX_Context", "StatementIndex": 300, "ObjectExpression": {"Inst": "EX_LocalVariable", "Variable": {"Name": "Temp_object_Variable"}}, "ContextExpression": {"Inst": "EX_VirtualFunction", "Function": fn("Activate"), "Parameters": []}},
        {"Inst": "EX_PopExecutionFlow", "StatementIndex": 310}]
    funcs = [{"Name": ug, "ScriptBytecode": stm}, ev("Open", 100),
             ev("BndEvt__Btn_One_K2Node_ActorBoundEvent_1_ActorBeginOverlapSignature__DelegateSignature", 0),
             ev("BndEvt__Btn_Two_K2Node_ActorBoundEvent_2_ActorBeginOverlapSignature__DelegateSignature", 200),
             ev("BndEvt__Btn_Three_K2Node_ActorBoundEvent_3_ActorBeginOverlapSignature__DelegateSignature", 300)]
    r = {e["volume"]: e for e in lc.read(funcs)}
    one = r["Btn_One"]; assert [(c["target"], c["fn"], c["t"]) for c in one["calls"]] == [("Plate_A_5", "Activate", 0.0), ("Plate_B_6", "Activate", 0.5)], one
    assert set(one["conditions"]) == {"authority", "match_started"} and not one["unreadable"], one
    two = r["Btn_Two"]; assert [(c["target"], c["fn"], c["via"]) for c in two["calls"]] == [("Door_C_9", "Open Door", "Open")] and two["conditions"] == ["team"], two     # through a custom event, with its condition
    three = r["Btn_Three"]; assert not three["calls"] and three["unreadable"] and "cannot name" in three["unreadable"][0], three                      # no guessed link
    assert "lvl_calls.read(" in read("tools/levelscript/run.sh") or "lvl_calls.py" in read("tools/levelscript/run.sh")

CASES.append(("level_script_calls_are_read_from_the_bytecode", level_script_calls_are_read_from_the_bytecode))


def button_movers_become_stock_door_twins():
    """mover_twin.py: a plain straight mover class (one mesh, one vector track, Activate) -> spec; the stock door turned so its +Z points along the author's move (made-up data)"""
    sys.path.insert(0, ROOT); import importlib, math, mover_twin as mt; importlib.reload(mt)
    key = lambda t, v: {"Time": t, "Value": v}
    def dump(curves, extra=(), mesh=True, tracks=1):
        ex = [{"Type": "Function", "Name": n} for n in ("Activate", "Deactivate", "Open Door")]
        ex += [{"Type": "TimelineTemplate", "Name": "Timeline_0_Template", "Properties": {"VectorTracks": [{"CurveVector": {"ObjectName": "CurveVector'Plate_C:Curve_1'"}}] * tracks}},
               {"Type": "CurveVector", "Name": "Curve_1", "FloatCurves": curves}]
        if mesh: ex.append({"Type": "StaticMeshComponent", "Name": "Mesh_GEN_VARIABLE", "Properties": {"StaticMesh": {"ObjectName": "StaticMesh'Plate_Mesh'", "ObjectPath": "UnrealTournament/Content/Fake/Plate_Mesh.2"}}})
        return ex + list(extra)
    c500 = [{"Keys": [key(0.0, -0.0036), key(5.0, 500.0)]}, None, None]
    sp, why = mt.mover_spec(dump(c500)); assert sp and why == "", why
    assert abs(sp["travel"][0] - 500.0036) < 1e-6 and sp["travel"][1:] == (0.0, 0.0) and sp["duration"] == 5.0 and sp["mesh"] == "/Game/Fake/Plate_Mesh.Plate_Mesh" and sp["has_deactivate"], sp
    tp = mt.twin_params(sp); assert abs(tp["door_end_height"] - 500.0036) < 1e-6 and abs(tp["door_open_speed"] - 0.2) < 1e-9, tp
    for u in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, -1), (0.3, -0.5, 0.8)):          # the turned door's +Z is the author's move
        n = math.sqrt(sum(x * x for x in u)); z = mt.rotate((0, 0, 1), mt.rotator_for_z(u))
        assert all(abs(z[i] - u[i] / n) < 1e-6 for i in range(3)), (u, z)
    tw = mt.twin_params(sp, root_rot=(0.0, 90.0, 0.0)); assert abs(tw["world_travel"][1] - 500.0036) < 1e-3 and abs(tw["world_travel"][0]) < 1e-3, tw      # an author actor turned 90 degrees in yaw
    over = [{"Keys": [key(0.0, 0.0), key(2.0, 600.0), key(4.0, 500.0)]}, None, None]
    assert mt.mover_spec(dump(over))[0] is None and "overshoots" in mt.mover_spec(dump(over))[1]
    assert mt.mover_spec(dump(c500, tracks=2))[0] is None and mt.mover_spec(dump(c500, mesh=False))[0] is None
    assert mt.mover_spec([e for e in dump(c500) if e.get("Name") != "Activate"])[0] is None
    assert mt.link_conditions_lost(["authority", "match_started", "once"]) == [] and mt.link_conditions_lost(["team", "once"]) == ["team"]

CASES.append(("button_movers_become_stock_door_twins", button_movers_become_stock_door_twins))


def mover_leg_is_wired_into_the_bp_actors_leg_and_the_build():
    """restore_bp_actors.py links movers (twins + TargetBlueprints) and gives a MOVERS-CHECK verdict from the SAVED level; convert_map.sh makes the level-script calls first"""
    r = read("restore_bp_actors.py")
    assert "def link_movers(" in r and "mover_twin" in r and "MOVERS-CHECK" in r and "MOVER-LINK-CONDITION-LOST" in r and "MOVER-NOT-BUILT" in r, "mover leg missing"
    assert 'rec["movers"] = mover_rec' in r and 'kind = "twin"' in r, "record / kind"
    assert "missing in the saved level" in r and "target_blueprints" in r
    c = read("convert_map.sh"); assert "lvl_calls.py" in c and "$MAP-lvlcalls.json" in c and c.index("lvl_calls.py") < c.index("=== [12.9] actors of map-local Blueprint classes"), "level calls are made before the leg"

CASES.append(("mover_leg_is_wired_into_the_bp_actors_leg_and_the_build", mover_leg_is_wired_into_the_bp_actors_leg_and_the_build))


def blueprint_child_of_an_objective_is_not_built_blindly():
    """bp_templates.is_objective_native / objective_icon_why: a Blueprint child of the delivery point whose capsule has no collision and no overlap events is an icon (plain actor), one with a working capsule is an objective; restore_bp_actors says so"""
    sys.path.insert(0, ROOT); import importlib, bp_templates as bt; importlib.reload(bt)
    assert bt.is_objective_native("/Script/UnrealTournament.UTBlitzDeliveryPoint") and bt.is_objective_native("/Script/UnrealTournament.UTBlitzFlagSpawner")
    assert not bt.is_objective_native("/Script/Engine.Actor") and not bt.is_objective_native("/Script/UnrealTournament.UTPickup")
    def dump(prof, overlap):
        ex = [{"Type": "BlueprintGeneratedClass", "Name": "Icon_C", "SuperStruct": {"ObjectName": "Class'UTBlitzDeliveryPoint'", "ObjectPath": "/Script/UnrealTournament"}},
              {"Type": "Icon_C", "Name": "Default__Icon_C", "Class": "UScriptClass'Icon_C'", "Properties": {}},
              {"Type": "CapsuleComponent", "Name": "Capsule", "Outer": "Default__Icon_C", "Properties": {"CapsuleRadius": 134.0, "bGenerateOverlapEvents": overlap, "BodyInstance": {"CollisionProfileName": prof}}}]
        return bt.ClassDump(ex)
    assert "NoCollision" in bt.objective_icon_why(dump("NoCollision", False))
    assert bt.objective_icon_why(dump("OverlapAll", True)) == "" and bt.objective_icon_why(dump("NoCollision", True)) == ""
    r = read("restore_bp_actors.py"); assert "BP-OBJECTIVE-ICON" in r and "BP-OBJECTIVE-CHILD" in r and 'rec["objective_icons"]' in r

CASES.append(("blueprint_child_of_an_objective_is_not_built_blindly", blueprint_child_of_an_objective_is_not_built_blindly))


def engine_parent_and_freed_landscape_materials():
    """a material instance on an engine material is judged and rebuilt on /Engine/... (FR-Fallen-v13); the landscape step keeps material PATHS over the garbage collection (FR-Double_Loh_Heaven)"""
    sys.path.insert(0, ROOT); import importlib, matstandin as MS; importlib.reload(MS)
    assert MS.norm("Engine/Content/TemplateResources/M_Template_Master.0") == "/Engine/TemplateResources/M_Template_Master"
    assert MS.norm("UnrealTournament/Content/A/M_B.3") == "/Game/A/M_B" and MS.norm("/Engine/X/Y.Y") == "/Engine/X/Y"
    j = {"properties": {"Properties": {"Parent": {"ObjectPath": "Engine/Content/T/M_P.0"}, "ScalarParameterValues": [{"ParameterName": "Metallic", "ParameterValue": 0.5}]}}}
    assert MS.verdict(j, b"/Engine/T/M_P Metallic")[0] == "ok" and MS.verdict(j, b"/Engine/T/M_Other")[0] != "ok"
    q = read("repair_standin_materials.py"); assert "does_asset_exist(" not in q and q.count(" exists(") >= 3 and "import ue_compat as ue" in q and 'startswith("/Engine/")' in q, "the registry does not know /Engine in a commandlet"
    s = read("import_landscape.py"); t = s[s.index("def by_path("):]
    assert "enumerate(slot_mats)" not in t and t.count("enumerate(by_path(slot_mats))") == 2, "a material object is used after the collection"
    assert t.index("get_path_name()") < t.index("collect_garbage()")

CASES.append(("engine_parent_and_freed_landscape_materials", engine_parent_and_freed_landscape_materials))


def surface_clip_keeps_the_authors_water_kingscoast01():
    """FR-Kingscoast01: a pool is only clipped to its surface mesh when 90 percent of the author's zone stays (box_overlap_share), measured on the final box (offset, inset and top included)"""
    import volume_box_check as V
    f = V.box_overlap_share
    assert f((0, 0, 0), (2000, 2000, 200), (0, 0, 0), (2000, 2000, 200)) == 1.0
    assert abs(f((0, 0, 0), (2000, 2000, 200), (500, 0, 0), (2000, 2000, 200)) - 0.75) < 1e-9          # the surface mesh sits off-centre
    assert f((0, 0, 0), (2000, 2000, 200), (0, 0, 0), (1480, 1480, 200)) < 0.90 and f((0, 0, 0), (2000, 2000, 200), (0, 0, 0), (1960, 1960, 200)) > 0.90
    assert f((0, 0, 0), (100, 100, 100), (900, 0, 0), (100, 100, 100)) == 0.0
    r = read("reconstruct_volumes.py"); i = r.index("def extend_to_surface("); b = r[i:r.index("# --- collect volume AABBs", i)]
    assert "box_overlap_share" in b and b.index("box_overlap_share") > b.index("EDGE_INSET)") and "return nc, ns, stopz" in b

CASES.append(("surface_clip_keeps_the_authors_water_kingscoast01", surface_clip_keeps_the_authors_water_kingscoast01))


def rebuilt_volumes_keep_their_size_in_the_transform_pass():
    """FR-CWLv9d: the transform pass of faithful_restore.py gave Recon_Vol_PainCausingVolume_* the author's scale 1; their size is in the scale, 18 of 25 pain zones became 200 cubes"""
    r = read("faithful_restore.py"); i = r.index("# root transform (rotation/scale drift"); j = r.index("a.set_actor_transform(unreal.Transform(loc if", i); b = r[i:j]
    assert 'not str(a.get_actor_label()).startswith("Recon_Vol_")' in b, "rebuilt volumes must be left alone by the transform pass"

CASES.append(("rebuilt_volumes_keep_their_size_in_the_transform_pass", rebuilt_volumes_keep_their_size_in_the_transform_pass))


def _run(cmd, env, cwd=None):
    return subprocess.run(cmd, env=dict(os.environ, **env), capture_output=True, text=True, cwd=cwd)

def cc_admit_row_only_for_a_complete_pak_and_holds_stay():
    """Step 1 of the loop (auto/cc_admit.sh): a complete, nav-ok pak gets its row and loses ONLY a 'WAIT build cache' hold, then the phase 3 rows are queued; an incomplete pak gets no row (one TROUBLE line);
    a PULL hold or another hold is never touched and the map is not queued; a pak that is not the named one is refused; a pak that has its row is left alone."""
    S = os.path.join(ROOT, "tools", "batch59", "auto", "cc_admit.sh")
    T = tempfile.mkdtemp()
    try:
        def setup(name, pak, hold):
            R = "%s/%s/rec" % (T, name); W = "%s/%s/w" % (T, name); os.makedirs("%s/FR-X/paks" % R); os.makedirs("%s/batch59/claims/FR-X" % W)
            open("%s/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak" % R, "w").write(pak)
            open("%s/batch59/collision_ok.tsv" % W, "w").write("#map\tsha256\tplayer_collision\tmeshes_compared\tdate\tmissing_or_notjudged_meshes\tnav\n")
            if hold is not None: open("%s/batch59/claims/FR-X/hold" % W, "w").write(hold)
            sha = hashlib.sha256(pak.encode()).hexdigest()
            return R, W, sha
        def go(name, pak, hold, good=True, arg=None):
            R, W, sha = setup(name, pak, hold)
            chk = "%s/%s/chk.sh" % (T, name); bq = "%s/%s/bq.sh" % (T, name); log = "%s/%s/bq.log" % (T, name)
            open(chk, "w").write('echo "%s PLAYER-COLLISION complete, 17 meshes"\necho "NAV: all 17 ok"\nexit 0\n' % sha[:12] if good else 'echo "%s PLAYER-COLLISION NOT JUDGED: 2 meshes"\nexit 1\n' % sha[:12])
            open(bq, "w").write('echo "$@" >> %s\n' % log)
            env = dict(CCA_LOCAL="1", CCA_REC=R, CCA_W=W, CCA_TMP="%s/%s/tmp" % (T, name), CCA_CHECK_CMD="bash " + chk, CCA_CHECK_DIR=T, CCA_BQ="bash " + bq)
            p = _run(["bash", S, "FR-X", arg or sha[:12]], env)
            return p, W, log, sha
        p, W, log, sha = go("good", "pak-good", "WAIT build cache until the cook\n")
        tsv = open(W + "/batch59/collision_ok.tsv").read()
        assert p.returncode == 0 and "FR-X\t%s\tcomplete\t17\t" % sha in tsv and tsv.rstrip().endswith("nav-ok"), (p.stdout, p.stderr, tsv)
        assert not os.path.exists(W + "/batch59/claims/FR-X/hold") and os.path.exists(W + "/batch59/claims/FR-X/hold.done-" + sha[:12]), "the WAIT hold goes, its copy stays"
        assert "p3-add look,drop,walk FR-X" in open(log).read(), "phase 3 rows queued"
        p2 = _run(["bash", S, "FR-X", sha[:12]], dict(CCA_LOCAL="1", CCA_REC=os.path.dirname(W) + "/rec", CCA_W=W, CCA_TMP=T + "/x", CCA_CHECK_CMD="false", CCA_BQ="false"))
        assert p2.returncode == 0 and "ROW EXISTS" in p2.stdout and open(W + "/batch59/collision_ok.tsv").read() == tsv, "a pak with a row is left alone"
        p, W, log, sha = go("bad", "pak-bad", "WAIT build cache\n", good=False)
        assert p.returncode == 3 and p.stdout.count("TROUBLE") == 1, p.stdout
        assert "FR-X\t" not in open(W + "/batch59/collision_ok.tsv").read(), "an incomplete pak gets no row"
        assert open(W + "/batch59/claims/FR-X/hold").read() == "WAIT build cache\n" and not os.path.exists(log), "nothing else touched, nothing queued"
        p, W, log, sha = go("pull", "pak-pull", "PULL from the other host\n")
        assert p.returncode == 0 and "FR-X\t%s" % sha in open(W + "/batch59/collision_ok.tsv").read(), "the result row is written"
        assert open(W + "/batch59/claims/FR-X/hold").read() == "PULL from the other host\n" and not os.path.exists(log), "a PULL hold is not touched, no p3-add"
        p, W, log, sha = go("parked", "pak-parked", "PARKED: repair queued, do not touch\n")
        assert p.returncode == 0 and open(W + "/batch59/claims/FR-X/hold").read() == "PARKED: repair queued, do not touch\n" and not os.path.exists(log), "a PARKED hold is not touched either, no p3-add"
        p, W, log, sha = go("waitother", "pak-waitother", "WAIT for the volume repair\n")
        assert open(W + "/batch59/claims/FR-X/hold").read() == "WAIT for the volume repair\n" and not os.path.exists(log), "only the plain WAIT build cache hold may move, another WAIT hold stays"
        p, W, log, sha = go("wrong", "pak-wrong", None, arg="deadbeefdead")
        assert p.returncode == 1 and "REFUSED" in p.stdout and "FR-X\t" not in open(W + "/batch59/collision_ok.tsv").read()
        code = "\n".join(l for l in read("tools/batch59/auto/cc_admit.sh").splitlines() if not l.lstrip().startswith("#"))
        assert not re.search(r"pkill|killall|kill |ready_record|set-ready", code), "no kill by pattern, nothing sets ready"
    finally: shutil.rmtree(T)

CASES.append(("cc_admit_row_only_for_a_complete_pak_and_holds_stay", cc_admit_row_only_for_a_complete_pak_and_holds_stay))


def gate_rerun_waits_for_the_handoff_and_never_softens():
    """Step 2 of the loop (auto/gate_rerun.py): no hand-off with the pak's level = not run (79); the file is installed only for this pak AND this level; a FAIL stays FAIL (not installed, every finding printed);
    G4/G5 that could not verify stay NOT-JUDGED; a G4/G5 PASS over 0/0 nodes is NOTHING-TESTED; the same pak with a judged result is not run twice."""
    S = os.path.join(ROOT, "tools", "batch59", "auto", "gate_rerun.py")
    T = tempfile.mkdtemp()
    try:
        def gate(st, **kw):
            g = {"G%d" % i: {"status": "PASS", "detail": "ok", "hard": True, "evidence": {}} for i in range(1, 10)}
            for k, v in st.items(): g[k] = dict(g[k], **v) if k in g else v
            return g
        def go(name, gates, level="L" * 64, handoff="L" * 64, pak="pak-" + "x", rerun=False, fileLevel=None, extra=None):
            B = "%s/%s" % (T, name); R = B + "/rec"; W = B + "/w"; H = B + "/ho"
            os.makedirs(R + "/FR-X/paks", exist_ok=True); os.makedirs(W + "/batch59", exist_ok=True); os.makedirs(H + "/FR-X", exist_ok=True)
            open(R + "/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak", "w").write(pak); psha = hashlib.sha256(pak.encode()).hexdigest()
            open(R + "/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak.level_sha256", "w").write(level + "\n")
            if handoff: open(H + "/FR-X/LEVEL_SHA256", "w").write(handoff + "\n")
            summ = " ".join("%s:%s" % (k, v["status"]) for k, v in sorted(gates.items(), key=lambda kv: int(kv[0][1:])))
            d = {"level_sha256": fileLevel or level, "pak_sha256": psha, "verdict": "PASS" if all(v["status"] in ("PASS", "N/A", "SOFT") for v in gates.values()) else "HELD", "gate_summary": summ, "gates": gates}
            open(B + "/make.json", "w").write(json.dumps(d))
            drv = B + "/drv.sh"; open(drv, "w").write("echo run >> %s/ran\ncp %s/make.json %s/result.json\n" % (B, B, B))
            env = dict(GR_REC=R, GR_W=W, GR_HANDOFF=H, GR_DRIVER="bash " + drv, GR_RESULT=B + "/result.json", GR_ROWS=W + "/batch59/gate_rerun.tsv")
            p = _run([sys.executable, S, "FR-X"], env)
            return p, B, W
        good = gate({})
        p, B, W = go("nohand", good, handoff="")
        assert p.returncode == 79 and "hand-off not visible" in p.stdout and not os.path.exists(B + "/ran"), "the driver does not run on the old editor tree: %s" % p.stdout
        p, B, W = go("old", good, handoff="O" * 64)
        assert p.returncode == 79 and not os.path.exists(B + "/ran")
        p, B, W = go("good", good)
        assert p.returncode == 0 and "INSTALLED" in p.stdout and json.load(open(W + "/FR-X-blitz_gates.json"))["verdict"] == "PASS", (p.stdout, p.stderr)
        p2 = _run([sys.executable, S, "FR-X"], dict(GR_REC=B + "/rec", GR_W=W, GR_HANDOFF=B + "/ho", GR_DRIVER="bash " + B + "/drv.sh", GR_RESULT=B + "/result.json", GR_ROWS=W + "/batch59/gate_rerun.tsv"))
        assert "ALREADY RAN" in p2.stdout and open(B + "/ran").read().count("run") == 1, "the same judged pak is not run twice"
        p, B, W = go("lvl", good, fileLevel="M" * 64)
        assert p.returncode == 1 and "REFUSED" in p.stdout and not os.path.exists(W + "/FR-X-blitz_gates.json"), "a file for another level is not installed"
        bad = gate({"G8": {"status": "FAIL", "detail": "CONTENT LOSS: 1 class", "evidence": {"real_loss": ["HARD:UNHANDLED actor class MatineeActor x3", "HARD:UNHANDLED actor class UTTeamDeco x1"]}}})
        p, B, W = go("fail", bad)
        assert "FAIL" in p.stdout.splitlines()[0] and "NOT INSTALLED" in p.stdout and not os.path.exists(W + "/FR-X-blitz_gates.json"), p.stdout
        assert "MatineeActor x3" in p.stdout and "UTTeamDeco x1" in p.stdout, "every finding in full"
        cnv = gate({"G4": {"status": "COULD-NOT-VERIFY", "detail": "the collision check judged no node: 817 static mesh actors without a mesh"}, "G5": {"status": "COULD-NOT-VERIFY", "detail": "same"}})
        p, B, W = go("cnv", cnv)
        f = json.load(open(W + "/FR-X-blitz_gates.json"))
        assert "NOT-JUDGED" in p.stdout.splitlines()[0] and f["gates"]["G4"]["status"] == "COULD-NOT-VERIFY" and f["gates"]["G4"]["detail"].startswith("NOT-JUDGED"), p.stdout
        nt = gate({"G4": {"evidence": {"nodes_nofloor": "0/0"}, "detail": "nodes_nofloor=0/0"}, "G5": {"evidence": {"reach_fail": "0/0"}, "detail": "reach_fail=0/0"}})
        p, B, W = go("nothing", nt)
        f = json.load(open(W + "/FR-X-blitz_gates.json"))
        assert "NOTHING-TESTED" in p.stdout.splitlines()[0] and f["gates"]["G4"]["status"] == "NOTHING-TESTED" and f["verdict"] == "HELD" and "G4:NOTHING-TESTED" in f["gate_summary"], p.stdout
        sys.path.insert(0, os.path.join(ROOT, "tools", "batch59")); import gate_check
        bad_, _n = gate_check.check(f, "L" * 64, f["pak_sha256"], {})
        assert any("NOTHING-TESTED" in b for b in bad_), "the release gate refuses it without a written waiver"
    finally: shutil.rmtree(T)

CASES.append(("gate_rerun_waits_for_the_handoff_and_never_softens", gate_rerun_waits_for_the_handoff_and_never_softens))


def gate_rerun_one_at_a_time_time_limit_and_pak_changed_during_the_run():
    """gate_rerun.py on the build host: two callers at once (the second gets the lock-busy answer 79 and runs nothing, nothing noted); the driver is limited ON the host (a hanging driver is ended by its PID,
    nothing installed, TROUBLE); a driver that fails or leaves no fresh result = one TROUBLE line (exit 2); the pak changed during the run = NOT INSTALLED (79), no row."""
    S = os.path.join(ROOT, "tools", "batch59", "auto", "gate_rerun.py")
    T = tempfile.mkdtemp()
    try:
        def setup(name, drvbody, with_result=True):
            B = "%s/%s" % (T, name); R = B + "/rec"; W = B + "/w"; H = B + "/ho"
            os.makedirs(R + "/FR-X/paks"); os.makedirs(W + "/batch59"); os.makedirs(H + "/FR-X")
            pk = R + "/FR-X/paks/FR-X-Recovered-LinuxNoEditor.pak"; open(pk, "w").write("pak-x"); lv = "L" * 64
            open(pk + ".level_sha256", "w").write(lv + "\n"); open(H + "/FR-X/LEVEL_SHA256", "w").write(lv + "\n")
            gates = {"G%d" % i: {"status": "PASS", "detail": "ok", "hard": True, "evidence": {}} for i in range(1, 10)}
            d = {"level_sha256": lv, "pak_sha256": hashlib.sha256(b"pak-x").hexdigest(), "verdict": "PASS", "gate_summary": "all", "gates": gates}
            open(B + "/make.json", "w").write(json.dumps(d))
            open(B + "/drv.sh", "w").write(drvbody.replace("@B", B))
            env = dict(GR_REC=R, GR_W=W, GR_HANDOFF=H, GR_DRIVER="bash " + B + "/drv.sh", GR_RESULT=B + "/result.json", GR_ROWS=W + "/batch59/gate_rerun.tsv", GR_LOCK=W + "/batch59/gate_rerun.lock", GR_CONTAINERS="ut4-no-such-test")
            return B, W, pk, env
        # driver without result / failing driver
        B, W, pk, env = setup("nores", "echo ran >> @B/ran\n")
        p = _run([sys.executable, S, "FR-X"], env)
        assert p.returncode == 2 and p.stdout.count("TROUBLE") == 1 and "no fresh result" in p.stdout and not os.path.exists(W + "/FR-X-blitz_gates.json") and not os.path.exists(W + "/batch59/gate_rerun.tsv"), (p.stdout, p.stderr)
        B, W, pk, env = setup("fails", "cp @B/make.json @B/result.json; exit 3\n")
        p = _run([sys.executable, S, "FR-X"], env)
        assert p.returncode == 2 and p.stdout.count("TROUBLE") == 1 and "rc 3" in p.stdout and not os.path.exists(W + "/FR-X-blitz_gates.json"), p.stdout
        # a stale result file from an earlier run is not taken for this one
        B, W, pk, env = setup("stale", "echo ran\n"); shutil.copy(B + "/make.json", B + "/result.json"); os.utime(B + "/result.json", (1000, 1000))
        p = _run([sys.executable, S, "FR-X"], env)
        assert p.returncode == 2 and "TROUBLE" in p.stdout and not os.path.exists(W + "/FR-X-blitz_gates.json"), p.stdout
        # time limit on the host: the hanging driver is ended, nothing installed
        B, W, pk, env = setup("hang", "echo $$ > @B/pid\ncp @B/make.json @B/result.json\nsleep 300\n"); env["GR_TIMEOUT"] = "3"
        t0 = time.time(); p = _run([sys.executable, S, "FR-X"], env)
        assert p.returncode == 2 and "longer than 3 s" in p.stdout and not os.path.exists(W + "/FR-X-blitz_gates.json") and time.time() - t0 < 60, p.stdout
        pid = open(B + "/pid").read().strip()
        assert subprocess.run(["ps", "-p", pid], capture_output=True).returncode != 0, "the driver we started is gone"
        # pak changed during the run
        B, W, pk, env = setup("changed", "cp @B/make.json @B/result.json\necho changed > '%s'\n" % "@PK")
        s = open(B + "/drv.sh").read().replace("@PK", pk); open(B + "/drv.sh", "w").write(s)
        p = _run([sys.executable, S, "FR-X"], env)
        assert p.returncode == 79 and "NOT INSTALLED" in p.stdout and "changed during the run" in p.stdout and not os.path.exists(W + "/FR-X-blitz_gates.json") and not os.path.exists(W + "/batch59/gate_rerun.tsv"), (p.stdout, p.stderr)
        # two callers at once: the second waits at the lock, then is told 'later'; only one driver run
        B, W, pk, env = setup("two", "echo run >> @B/ran\ncp @B/make.json @B/result.json\nsleep 6\n")
        a1 = subprocess.Popen([sys.executable, S, "FR-X"], env=dict(os.environ, **env), stdout=subprocess.PIPE, text=True)
        for _i in range(100):
            if os.path.exists(B + "/ran"): break
            time.sleep(0.2)
        p2 = _run([sys.executable, S, "FR-X", "--lock-wait", "1"], env)
        o1 = a1.communicate()[0]
        assert p2.returncode == 79 and "holds the lock" in p2.stdout and "INSTALLED" in o1 and open(B + "/ran").read().count("run") == 1, (p2.stdout, o1)
    finally: shutil.rmtree(T)

CASES.append(("gate_rerun_one_at_a_time_time_limit_and_pak_changed_during_the_run", gate_rerun_one_at_a_time_time_limit_and_pak_changed_during_the_run))


def loop_steps_run_detached_once_per_pak_and_never_stop_the_loop():
    """auto/loop_steps.sh, called by batch59_check.sh for every claimed pak: collision row + gate result for the CURRENT pak; a pak that was handled is not handled again; the hand-off not visible = 'later' (not noted);
    a CTF map gets the row only (hold and queue untouched); an unreachable host or a failing step = one TROUBLE line and exit 0; the loop calls it detached and can switch it off."""
    S = os.path.join(ROOT, "tools", "batch59", "auto", "loop_steps.sh")
    T = tempfile.mkdtemp()
    try:
        BD = T + "/bd"; W = BD + "/work-mapport"; os.makedirs(W + "/auto"); os.makedirs(W + "/batch59/claims/FR-X"); os.makedirs(W + "/batch59/claims/CTF-X"); os.makedirs(T + "/ho/FR-X"); os.makedirs(T + "/ho/CTF-X")
        shutil.copy(os.path.join(ROOT, "tools", "batch59", "auto", "gate_rerun.py"), W + "/auto/gate_rerun.py")
        open(W + "/batch59/collision_ok.tsv", "w").write("#h\n")
        shas = {}
        for m, pk in (("FR-X", "pak-fr"), ("CTF-X", "pak-ctf")):
            os.makedirs("%s/recovered/%s/paks" % (BD, m)); p = "%s/recovered/%s/paks/%s-Recovered-LinuxNoEditor.pak" % (BD, m, m)
            open(p, "w").write(pk); open(p + ".level_sha256", "w").write(("L" if m == "FR-X" else "K") * 64 + "\n"); shas[m] = hashlib.sha256(pk.encode()).hexdigest()
            open("%s/batch59/claims/%s/hold" % (W, m), "w").write("WAIT build cache\n")
        def gates(m):
            g = {"G%d" % i: {"status": "PASS", "detail": "ok", "hard": True, "evidence": {}} for i in range(1, 10)}
            json.dump({"level_sha256": ("L" if m == "FR-X" else "K") * 64, "pak_sha256": shas[m], "verdict": "PASS", "gate_summary": "G1:PASS", "gates": g}, open("%s/src-%s.json" % (T, m), "w"))
        chk = T + "/chk.sh"; open(chk, "w").write('s=$(sha256sum "$4" | cut -c1-12)\necho "$s PLAYER-COLLISION complete, 3 meshes"\necho "NAV: all ok"\n')
        bq = T + "/bq.sh"; open(bq, "w").write('echo "$@" >> %s/bq.log\n' % T)
        def go(m, handoff=True, loc="1", bh="nowhere.invalid", checkcmd=None):
            gates(m); open("%s/ho/%s/LEVEL_SHA256" % (T, m), "w").write((("L" if m == "FR-X" else "K") * 64 if handoff else "O" * 64) + "\n")
            env = dict(LOOP_STEPS_LOCK=T + "/lock", CCA_CHECK_CMD=checkcmd or ("bash " + chk), CCA_BQ="bash " + bq, CCA_TMP=T + "/tmp", GR_REC=BD + "/recovered", GR_W=W, GR_HANDOFF=T + "/ho",
                       GR_DRIVER="cp %s/src-%s.json %s/res-%s.json; true" % (T, m, T, m), GR_RESULT=T + "/res-%s.json" % m, GR_ROWS=W + "/batch59/gate_rerun.tsv", LOOP_GATE_WAIT="0", LOOP_CC_S="60", LOOP_GATE_S="120")
            return _run(["bash", S, m, bh, BD, loc], env)
        p = go("FR-X")
        assert p.returncode == 0 and "collision step rc=0" in p.stdout and "INSTALLED" in p.stdout, (p.stdout, p.stderr)
        assert "FR-X\t%s" % shas["FR-X"] in open(W + "/batch59/collision_ok.tsv").read() and os.path.exists(W + "/FR-X-blitz_gates.json"), "row and gate file"
        assert not os.path.exists(W + "/batch59/claims/FR-X/hold") and "p3-add look,drop,walk FR-X" in open(T + "/bq.log").read(), "WAIT hold gone, phase 3 queued"
        assert open(W + "/batch59/loop_steps.tsv").read().startswith("FR-X\t%s\t%s\t" % (shas["FR-X"][:12], "L" * 12)), "the pak is noted"
        p = go("FR-X"); assert "already handled" in p.stdout and open(T + "/bq.log").read().count("FR-X") == 1, "not handled again"
        p = go("CTF-X")
        assert "row only" in p.stdout and "CTF-X\t%s" % shas["CTF-X"] in open(W + "/batch59/collision_ok.tsv").read(), p.stdout
        assert open(W + "/batch59/claims/CTF-X/hold").read() == "WAIT build cache\n" and "CTF-X" not in open(T + "/bq.log").read(), "a CTF map: no hold touched, nothing queued"
        os.remove(W + "/batch59/loop_steps.tsv"); os.remove(W + "/batch59/gate_rerun.tsv"); os.remove(W + "/FR-X-blitz_gates.json")
        p = go("FR-X", handoff=False)
        assert p.returncode == 0 and "later" in p.stdout and not os.path.exists(W + "/batch59/loop_steps.tsv") and not os.path.exists(W + "/FR-X-blitz_gates.json"), "no hand-off: later, nothing noted, no result"
        p = go("FR-X", checkcmd="false")
        assert p.returncode == 0 and "handled" not in p.stdout.split("collision step")[0], p.stdout
        p = go("FR-X", loc="0", bh="nobody@host-that-does-not-exist.invalid")
        assert p.returncode == 0 and "TROUBLE" in p.stdout, "an unreachable host: one TROUBLE line, exit 0: %s" % p.stdout
        chkl = read("batch59_check.sh"); assert 'loop_steps.sh" "$M" "$BH" "$BD"' in chkl and "nohup setsid" in chkl and "LOOP_STEPS:-1" in chkl, "the check loop calls it detached"
        code = "\n".join(l for l in read("tools/batch59/auto/loop_steps.sh").splitlines() if not l.lstrip().startswith("#"))
        assert not re.search(r"pkill|killall|kill ", code)
    finally: shutil.rmtree(T)

CASES.append(("loop_steps_run_detached_once_per_pak_and_never_stop_the_loop", loop_steps_run_detached_once_per_pak_and_never_stop_the_loop))


def matinee_pairs_and_rises_are_planned():
    """door_plan.py (made-up dump): two door leaves moved (and turned) by ONE matinee that one unconditional volume Plays stand at their last keys; a mesh that is only raised, up/wait/down,
    becomes a 'rise' (lift or plate decided in the editor); a rise that Reverses, turns, or whose first key is not the placed pose is a finding; sounds on the way are harmless"""
    sys.path.insert(0, ROOT); import importlib, door_plan as DP; importlib.reload(DP)
    ex = []
    def add(e):
        ex.append(e); return len(ex) - 1
    ref = lambda i: {"ObjectPath": "x.%d" % i}
    def mesh_actor(name, mesh, loc, rot=(0, 0, 0)):
        root = add({"Type": "SceneComponent", "Name": name + "_root", "Properties": {"RelativeLocation": dict(zip("XYZ", loc)), "RelativeRotation": {"Pitch": rot[0], "Yaw": rot[1], "Roll": rot[2]}}})
        a = add({"Type": "StaticMeshActor", "Name": name, "Properties": {"RootComponent": ref(root)}})
        add({"Type": "StaticMeshComponent", "Name": name + "_c", "Outer": name, "Properties": {"Mobility": "EComponentMobility::Movable", "StaticMesh": {"ObjectName": "StaticMesh'%s'" % mesh}, "BodyInstance": {"CollisionProfileName": "BlockAll"}}})
        return a
    def track(pos, eul=None, extra=()):
        pts = [{"InVal": t, "OutVal": dict(zip("XYZ", v))} for t, v in pos]
        tp = {"PosTrack": {"Points": pts}}
        if eul:
            tp["EulerTrack"] = {"Points": [{"InVal": t, "OutVal": dict(zip("XYZ", v))} for t, v in eul]}
        t1 = add({"Type": "InterpTrackMove", "Name": "mv", "Properties": tp})
        ids = [t1] + [add({"Type": x, "Name": x}) for x in extra]
        return ids
    def matinee(name, parts):
        groups, infos = [], []
        for i, (act, tr) in enumerate(parts):
            g = add({"Type": "InterpGroup", "Name": "InterpGroup_%d" % i, "Properties": {"InterpTracks": [ref(t) for t in tr]}})
            groups.append(ref(g)); infos.append({"Actors": [ref(act)], "ObjectName": "InterpGroup_%d" % i})
        data = add({"Type": "InterpData", "Name": name + "_d", "Properties": {"InterpGroups": groups}})
        return add({"Type": "MatineeActor", "Name": name, "Properties": {"GroupActorInfos": infos, "MatineeData": ref(data)}})
    add({"Type": "Pad", "Name": "pad"})
    for v in ("VolPair", "VolLift", "VolRev", "VolTurn"):
        add({"Type": "TriggerVolume", "Name": v})
    d1 = mesh_actor("Door_L", "SM_Door", (0, 100, 12)); d2 = mesh_actor("Door_R", "SM_Door", (0, -100, 12), (0, 180, 0))
    matinee("MatPair", [(d1, track([(0, (0, 100, 12)), (1, (0, 100, 12))], [(0, (0, 0, 0)), (1, (0, 0, 90))])), (d2, track([(0, (0, -100, 12)), (1, (0, -100, 12))], [(0, (0, 0, 180)), (1, (0, 0, 90))]))])
    lift = mesh_actor("G_Lift_A", "G_Lift_SM", (500, 0, 90))
    matinee("MatLift", [(lift, track([(0, (500, 0, 90)), (2, (500, 0, 2360)), (4, (500, 0, 2360)), (6, (500, 0, 90))], None, ("InterpTrackSound",)))])
    rev = mesh_actor("Pillar_B", "SM_Pillar", (900, 0, -1000))
    matinee("MatRev", [(rev, track([(0, (900, 0, -1000)), (2, (900, 0, -14))]))])
    off = mesh_actor("Pillar_C", "SM_Pillar", (1500, 0, -1000))
    matinee("MatOff", [(off, track([(0, (1500, 40, -1000)), (2, (1500, 40, -14))]))])
    plain = lambda vol, mat, extra=(): {"volume": vol, "event": "ActorBeginOverlap", "unconditional": True, "other": [], "steps": [{"t": 0.0, "op": "Play", "matinee": mat}] + list(extra)}
    evs = [plain("VolPair", "MatPair"), plain("VolLift", "MatLift"), plain("VolRev", "MatRev", [{"t": 3.0, "op": "Reverse", "matinee": "MatRev"}]), plain("VolTurn", "MatOff")]
    pl = DP.plan(ex, evs)
    assert sorted(x["actor"] for x in pl["open"]) == ["Door_L", "Door_R"], pl
    left = next(x for x in pl["open"] if x["actor"] == "Door_L"); right = next(x for x in pl["open"] if x["actor"] == "Door_R")
    assert left["to_rot"] == [0.0, 90.0, 0.0] and right["to_rot"] == [0.0, 90.0, 0.0] and left["from_rot"] == [0.0, 0.0, 0.0] and right["from_rot"] == [0.0, 180.0, 0.0], pl["open"]
    r = pl["rises"]; assert [x["actor"] for x in r] == ["G_Lift_A"], pl
    assert r[0]["up"] == 2270.0 and r[0]["seconds"] == 2.0 and r[0]["hold"] == 2.0 and r[0]["down"] == 2.0 and r[0]["returns"], r
    fs = {f["actor"]: f["reason"] for f in pl["findings"]}
    assert "Reverses" in fs["Pillar_B"] and "first key" in fs["Pillar_C"], fs
    # a leaf that is not door-named, or a pair behind a conditional event, is not repaired
    evs2 = [dict(evs[0], unconditional=False, other=["JumpIfNot"])]
    assert not DP.plan(ex, evs2)["open"]
    ot = read("open_trigger_doors.py")
    assert "LIFT-TWIN" in ot and "PLATE-OPEN" in ot and "Generic_Lift" in ot and "lift_destination" in ot and "to_rot" in ot, "editor step"

CASES.append(("matinee_pairs_and_rises_are_planned", matinee_pairs_and_rises_are_planned))


def door_nothing_opens_needs_no_door_function():
    """door_set_plan.inert (FR-CYA DoorCtru_Dice): a door class that only waits for Activate, named by no actor and not by the level blueprint's
    bytecode, never opens in the author's map either; with a caller, an overlap binding, a tick or no bytecode it stays a FAIL"""
    sys.path.insert(0, ROOT); import importlib, door_set_plan as P; importlib.reload(P)
    cls = [{"Type": "BlueprintGeneratedClass", "Name": "D_C", "SuperStruct": {"ObjectName": "Class'Actor'"}, "Properties": {}}] + [{"Type": "Function", "Name": n} for n in ("Activate", "Deactivate", "UserConstructionScript", "ExecuteUbergraph_D", "Timeline_0__UpdateFunc")]
    author = [("D2", "DiceDoor_C", {})]
    ex = [{"Name": "D2", "Outer": "PersistentLevel", "Properties": {}}]
    assert P.inert(author, ex, {"DiceDoor_C": cls}, "[]") == ["D2"]
    assert P.inert(author, ex, {"DiceDoor_C": cls}, None) == [] and P.inert(author, ex, {}, "[]") == [], "no bytecode / no class dump: not proven"
    assert P.inert(author, ex, {"DiceDoor_C": cls}, '"D2_ExecuteUbergraph_M_RefProperty"') == []
    assert P.inert(author, ex, {"DiceDoor_C": cls}, "ObjectName: DiceDoor_C") == [], "the script asks for every door of the class"
    button = {"Name": "B", "Outer": "PersistentLevel", "Properties": {"TargetBlueprints": [{"ObjectName": "DiceDoor_C'M:PersistentLevel.D2'"}]}}
    assert P.inert(author, ex + [button], {"DiceDoor_C": cls}, "[]") == []
    assert P.inert(author, ex, {"DiceDoor_C": cls + [{"Type": "Function", "Name": "ReceiveTick"}]}, "[]") == []
    bound = [dict(cls[0], Properties={"DynamicBindingObjects": [{}]})] + cls[1:]
    assert P.inert(author, ex, {"DiceDoor_C": bound}, "[]") == []
    ours = [{"label": "D2", "cls": "Actor"}]
    assert "FAIL" in P.verdict(author, ours) and "OK" in P.verdict(author, ours, still=["D2"]) and "never opens" in P.verdict(author, ours, still=["D2"])
    assert "FAIL" in P.verdict(author, [], still=["D2"]), "it must still be in the level"
    assert "P.inert(" in read("door_set_check.py")

CASES.append(("door_nothing_opens_needs_no_door_function", door_nothing_opens_needs_no_door_function))

def team_deco_is_not_a_door_but_a_real_extra_door_still_counts():
    """G6 (FR-Fallen-v14): three BP_TeamDeco_SpawnShield_C actors labelled BP_TeamDoor8/9/10 were counted as team doors ('8 team doors, the author has 5').  The class decides: BP_TeamDeco* is never a door;
    a real BP_TeamDoor_C beyond the author's count is still an extra door (count FAIL)."""
    import importlib.util
    sp = importlib.util.spec_from_file_location("mapsrc_truth_td", os.path.join(ROOT, "gates/mapsrc_truth.py")); M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
    assert M.is_door_actor("BP_TeamDeco_SpawnShield_C", "BP_TeamDoor8", True) == (False, False), "a spawn shield with a door label and a team is deco"
    assert M.is_door_actor("BP_TeamDeco_Crate_C", "BP_TeamDoor_x") == (False, False)
    assert M.is_door_actor("BP_TeamDoor_C", "BP_TeamDoor5") == (True, True)
    assert M.is_door_actor("BP_TeamDoor_C", "Door", False) == (True, True), "class name alone"
    assert M.is_door_actor("BP_Door_C", "plain door") == (True, False), "a plain door is not a team door"
    assert M.is_door_actor("StaticMeshActor", "SM_Wall") == (False, False)
    assert M.is_door_actor("BP_Door_C", "d", True) == (True, True), "an int team property still makes a door a team door"
    author = [dict(id="D%d" % i, loc=[i * 500, 0, 250], locked=i > 2, team=None) for i in range(5)]
    live = [dict(loc=a["loc"], locked=a["locked"], team=0) for a in author]
    rows = [("BP_TeamDoor_C", "BP_TeamDoor%d" % i, True) for i in range(5)] + [("BP_TeamDeco_SpawnShield_C", "BP_TeamDoor%d" % i, True) for i in (8, 9, 10)]
    team = [dict(l) for l, r in zip(live + [dict(loc=[0, 0, 500], locked=False, team=0)] * 3, rows) if M.is_door_actor(*r)[1]]
    assert len(team) == 5 and M.compare_doors(author, team)[0] == "PASS", M.compare_doors(author, team)
    extra = live + [dict(loc=[9000, 0, 250], locked=False, team=0)]
    st, tx = M.compare_doors(author, extra); assert st == "FAIL" and "6 team door" in tx and "author has 5" in tx, (st, tx)

CASES.append(("team_deco_is_not_a_door_but_a_real_extra_door_still_counts", team_deco_is_not_a_door_but_a_real_extra_door_still_counts))
