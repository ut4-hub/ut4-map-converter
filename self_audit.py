#!/usr/bin/env python3
"""Unified per-map SELF-AUDIT for the UT4 map-reconstruction pipeline.

One report + one verdict per map, so the TOOL - not the player - guarantees
completeness.  Every bug class the users found by playing is codified as an
automated detector; deterministic fixes become heal-plan entries the editor
legs execute, everything else is FLAGGED with detail.

Runs OFFLINE (no editor, cheap, re-runnable standalone on an already-converted
map).  Editor-derived evidence is consumed from the artifacts the legs already
write; when an artifact is missing the check reports DEFER (never a silent
pass).  Detectors:

  1. census       completeness accounting (audit_census.py): map-pak assets +
                  base refs + actors, nothing silently lost.  HARD-fails on
                  UNHANDLED classes / MISSING assets.
  2. materials    every mesh's material must resolve + render visible:
                  recovered meshes with EMPTY slot materials (the mossy-dark
                  M_Temple_Asset_Master fallback bug), unresolvable material
                  refs (WorldGridMaterial checkers), material-load errors in
                  leg logs.  Emits deterministic heal-plan entries.
  3. lighting     dump-vs-reconstructed light counts, zero-intensity rig,
                  skylight/directional/PPV presence (black / blown-out frame
                  proxies that need no renderer).
  4. geometry     NaN bounds in leg logs, landscape present iff the original
                  had one (the dropped-landscape bug), BSP/collision assets
                  present iff the original had brushes/BlockingVolumes.
  5. camera       pre-game camera restored from an authentic source, not
                  origin/in-wall (loading_cam= line from restore_lineups).
  6. collision    verdict of the collision_qa gate (oracle+hover+passthrough).
  7. deps_pak     dependency closure complete (deps report misses beyond
                  waivers), closure artifact present, no pak-shadowing
                  (foreign umaps in this map's pak listing).
  8. visual_diff  matching-angle render vs the author's embedded screenshot -
                  NOT-IMPLEMENTED (needs a renderer; recorded as DEFER).

Output:  <MAP>-selfaudit.json, <MAP>-selfaudit.txt (human), optional
         <MAP>-heal-plan.json (deterministic fixes for apply_heal_plan.py).
Verdict: SELF-AUDIT: PASS | PASS-WITH-GAPS (soft flags only) | FAIL (hard).
Exit:    0 on PASS/PASS-WITH-GAPS, 4 on FAIL, so convert_map.sh can gate.
         MAPPORT_AUDIT_STRICT=1 makes soft flags fail too.
"""
import json, os, re, sys, glob, collections

W = os.environ.get("MAPPORT_WORKDIR", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_census


class Audit:
    def __init__(self, map_name, workdir):
        self.map, self.w = map_name, workdir
        self.checks = []          # (name, status, detail)  status: PASS/HEAL/FLAG/FAIL/DEFER
        self.heal_plan = []
        self.unhealed = []        # every dependency still missing after recover/closure, with its reference count (written to the record)

    def add(self, name, status, detail=""):
        self.checks.append({"check": name, "status": status, "detail": detail})

    def p(self, *names):
        return os.path.join(self.w, "".join(names))

    def lines(self, *names):
        f = self.p(*names)
        if not os.path.exists(f):
            return None
        return open(f, encoding="utf-8", errors="replace").read().splitlines()


def check_census(a, content_dir):
    try:
        acc = audit_census.build_accounting(a.map, a.w, content_dir)
    except FileNotFoundError as ex:
        a.add("census", "DEFER", "missing input: %s" % ex)
        return None
    hard, soft = acc["hard_flags"], acc["soft_flags"]
    n_act = acc["actors"]["total"]
    summ = acc["actors"]["disposition_summary"]
    det = ("actors=%d %s | mappak=%d %s | base=%d %s"
           % (n_act, summ, acc["mappak_assets"]["total"],
              acc["mappak_assets"]["by_disposition"], acc["base_refs"]["total"],
              acc["base_refs"]["by_disposition"]))
    if hard:
        a.add("census", "FAIL", det + " | HARD: " + "; ".join(hard[:10]))
    elif soft:
        a.add("census", "FLAG", det + " | gaps: " + "; ".join(soft[:15]))
    else:
        a.add("census", "PASS", det)
    # deterministic heals: MISSING map-pak assets that the dumper can recover
    for pkg, d in acc["mappak_assets"]["detail"].items():
        if d["disposition"] == "MISSING-FROM-RECONSTRUCTION":
            a.heal_plan.append({"action": "recover-asset", "package": pkg,
                                "source": "map-pak", "kinds": d["kinds"]})
    for pkg, d in acc["base_refs"]["detail"].items():
        if d["disposition"] == "MISSING-BASE":
            a.heal_plan.append({"action": "recover-asset", "package": pkg,
                                "source": "base415"})
        elif d["disposition"] == "in-tree-not-shipped":
            a.heal_plan.append({"action": "add-to-closure", "package": pkg})
    return acc


def check_materials(a):
    """Offline visibility/material detector.

    (The in-editor invisible-mesh detector - zero-visible-triangle /
    broken-shader meshes, e.g. the Horus invisible wall+pillars - is owned by
    the concurrent invisible-mesh workstream; when its report
    <MAP>-visibility.json exists we fold its verdict in here.)"""
    flags, heals = [], 0
    # 1. recovered meshes whose slot materials came back EMPTY -> they will be
    #    painted with a generic default (the mossy-dark bug) - deterministic heal:
    #    rebind from the mesh package's import table / M_RecoveredPBR substitute.
    rdir = a.p("recovered-assets/", a.map)
    for mf in sorted(glob.glob(os.path.join(rdir, "meshes", "*.json"))):
        try:
            m = json.load(open(mf))
        except Exception:
            continue
        mats = [x for x in (m.get("materials") or []) if x]
        if not mats:
            flags.append("recovered mesh %s has NO slot materials -> default-material "
                         "(dark) rendering" % m.get("name", os.path.basename(mf)))
            a.heal_plan.append({"action": "rebind-mesh-materials",
                                "mesh": m.get("target"),
                                "hint": "import-table fallback / M_RecoveredPBR"})
            heals += 1
    # 2. material references that resolve nowhere (WorldGrid checkers at runtime)
    unresolved = a.lines(a.map + ".unresolved")
    n_unres = len([l for l in (unresolved or []) if l and not l.startswith("#")])
    # 3. material/texture errors in the import + recovered leg logs
    err = 0
    for leg in ("_import.log", "_recovered.log", "_matfix.log"):
        for l in (a.lines(a.map + leg) or []):
            if re.search(r"LogMaterial:.*(Error|Failed)|Failed to (find|load) material", l):
                err += 1
    # 4. in-editor invisible-mesh self-check (verify_visible.py): fold in its
    #    TSV report + "done fails=N fixed=M warns=K" status line when present
    vis_note = " | in-editor invisible-mesh scan (verify_visible) not run yet"
    vis_candidates = (glob.glob(a.p(a.map + "*visible*.tsv"))
                      + glob.glob(a.p(a.map + "*visible*.txt")))
    for vf in vis_candidates:
        body = open(vf, encoding="utf-8", errors="replace").read()
        md = re.search(r"done fails=(\d+) fixed=(\d+) warns=(\d+)", body)
        if md:
            nf, nx, nw = (int(g) for g in md.groups())
            vis_note = (" | verify_visible: fails=%d fixed=%d warns=%d" % (nf, nx, nw))
            if nf:
                flags.append("verify_visible reports %d UNREPAIRED invisible/"
                             "broken meshes" % nf)
            break
        rows = [l for l in body.splitlines() if l.startswith(("FAIL\t", "WARN\t"))]
        if rows:
            nfail = sum(1 for l in rows if l.startswith("FAIL\t"))
            vis_note = " | verify_visible TSV: FAIL=%d WARN=%d" % (
                nfail, len(rows) - nfail)
            if nfail:
                flags.append("verify_visible TSV reports %d invisible/broken "
                             "meshes" % nfail)
            break
    det = ("empty-slot recovered meshes=%d, unresolved-refs(fidelity)=%d, "
           "log material errors=%d%s" % (heals, n_unres, err, vis_note))
    if flags:
        a.add("materials", "HEAL" if heals and not err else "FLAG",
              det + " | " + "; ".join(flags[:8]))
    elif err:
        a.add("materials", "FLAG", det)
    else:
        a.add("materials", "PASS", det)


def check_lighting(a):
    st = a.lines(a.map + "_lights.txt")
    if st is None:
        a.add("lighting", "DEFER", "lights leg status absent")
        return
    txt = "\n".join(st)
    dump_lights = re.search(r"dump light-prop entries=(\d+)", txt)
    fixed = re.search(r"point lights fixed=(\d+)", txt)
    sky = "skylight configured" in txt
    dirf = "directional fill configured" in txt or "added movable DirectionalLight" in txt
    ppv = "PPV restored" in txt
    zero = re.findall(r"verify \S+ intensity=0\.0 ", txt)
    sky_leg = a.lines(a.map + "_sky.txt")
    sky_done = sky_leg is not None and any(l == "done" for l in sky_leg)
    probs = []
    if fixed and int(fixed.group(1)) == 0 and dump_lights and int(dump_lights.group(1)) > 0:
        probs.append("original had %s light entries but 0 reconstructed" % dump_lights.group(1))
    if zero:
        probs.append("%d lights verify at intensity=0 (black-scene rig)" % len(zero))
    if not sky:
        probs.append("no skylight")
    if not dirf:
        probs.append("no directional fill")
    det = ("dump_lights=%s fixed=%s skylight=%s dirfill=%s ppv=%s sky_leg=%s"
           % (dump_lights and dump_lights.group(1), fixed and fixed.group(1),
              sky, dirf, ppv, sky_done))
    a.add("lighting", "FLAG" if probs else "PASS",
          det + (" | " + "; ".join(probs) if probs else ""))


def check_geometry(a, acc):
    probs, hard = [], False
    # NaN bounds in any leg log (the standing LogStaticMesh NaN detector)
    nan = 0
    for lg in glob.glob(a.p(a.map + "_*.log")):
        for l in open(lg, encoding="utf-8", errors="replace"):
            if "not a number" in l.lower() or ("NaN" in l and "LogStaticMesh" in l):
                nan += 1
    if nan:
        probs.append("%d NaN-bounds log lines (degenerate tris; Lumen card/DF risk)" % nan)
    # landscape present iff original had one
    orig_land = bool(acc and acc["actors"]["by_class"].get("Landscape"))
    lh = a.p(a.map + "-landheights.json")
    land_status = a.lines(a.map + "_land.txt")
    land_done = land_status is not None and any(l == "done" for l in land_status)
    # artifact-level evidence beats status files (older sessions built the
    # landscape before leg [11.7] existed): the welded landscape mesh asset
    mb = a.map.replace("-", "_")
    content = os.environ.get("MAPPORT_CONTENT_DIR", os.path.expanduser(
        os.environ.get("MAPPORT_CONTENT", "~/workspace/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content")))
    land_asset = (os.path.exists(os.path.join(
        content, "RecoveredMaps", "SM_%s_Landscape.uasset" % mb))
        or os.path.exists(os.path.join(os.environ.get("MAPPORT_RECOVERED", (__import__("os").environ.get("MAPPORT_RECOVERED") or "/path/to/recovered")), a.map,
                                       "SM_%s_Landscape.uasset" % mb)))
    if orig_land and not (os.path.exists(lh) and os.path.getsize(lh) > 2):
        probs.append("original HAS a Landscape but no landheights extraction")
        hard = True
    elif orig_land and not (land_done or land_asset):
        probs.append("original HAS a Landscape but landscape leg not done and no "
                     "SM_%s_Landscape asset exists (the sand fall-through bug)" % mb)
        hard = True
    elif orig_land and land_asset and not land_done:
        probs.append("landscape asset exists but leg status is stale - re-run "
                     "leg [11.7] to reconfirm")
    # BSP + BlockingVolume collision artifacts present iff original had them
    mb = a.map.replace("-", "_")
    outdir = os.path.join(os.environ.get("MAPPORT_RECOVERED", (__import__("os").environ.get("MAPPORT_RECOVERED") or "/path/to/recovered")), a.map)
    # The audit runs BEFORE the export leg, so on a first conversion the export
    # dir is still empty: the content tree is the authoritative place to look.
    cdir = os.path.join(os.environ.get("MAPPORT_CONTENT_DIR", os.path.expanduser(os.environ.get(
        "MAPPORT_CONTENT", "~/workspace/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content"))),
        "RecoveredMaps")
    # real BlockingVolume actors restored by faithful_restore supersede the merged mesh
    real_bv = 0
    try:
        fr = json.load(open(a.p("%s-faithful.json" % a.map))).get("restored", {})
        real_bv = sum(1 for v in fr.values() if v.get("class") == "BlockingVolume")
    except Exception:
        pass
    if acc:
        if acc["actors"]["by_class"].get("ModelComponent") and not (
                glob.glob(os.path.join(outdir, "SM_%s_BSP_*.uasset" % mb))
                or glob.glob(os.path.join(cdir, "SM_%s_BSP_*.uasset" % mb))):
            probs.append("original has BSP but no SM_*_BSP_* meshes found")
            hard = True
        nbv = acc["actors"]["by_class"].get("BlockingVolume") or 0
        if nbv and not (real_bv >= nbv
                        or os.path.exists(os.path.join(outdir, "SM_%s_BlockingVols.uasset" % mb))
                        or os.path.exists(os.path.join(cdir, "SM_%s_BlockingVols.uasset" % mb))):
            probs.append("original has %d BlockingVolumes but only %d restored and no BlockingVols mesh" % (nbv, real_bv))
    det = "nan_lines=%d orig_landscape=%s land_leg_done=%s" % (nan, orig_land, land_done)
    a.add("geometry", ("FAIL" if hard else ("FLAG" if probs else "PASS")),
          det + (" | " + "; ".join(probs) if probs else ""))


def check_camera(a):
    st = a.lines(a.map + "_lineups.txt")
    if st is None:
        a.add("camera", "DEFER", "restore_lineups status absent (old-generation "
              "conversion - re-run leg [10]; pre-game camera may sit at origin "
              "inside a wall)")
        return
    txt = "\n".join(st)
    m = re.search(r"loading_cam=(\S+)", txt)
    src = m.group(1) if m else None
    if src and src != "NONE":
        a.add("camera", "PASS", "pre-game camera source=%s" % src)
        return
    spect = a.lines(a.map + "_spectcam.txt")
    if spect is not None and any(l == "done" for l in spect):
        a.add("camera", "HEAL", "no authentic source in dump; synthetic spectator "
              "camera placed (leg [10b])")
    elif src is None:
        # status predates the loading-cam rework of restore_lineups: the leg
        # never evaluated the pre-game pose at all on this conversion
        a.add("camera", "FLAG", "lineups status has no loading_cam= line "
              "(old-generation conversion) - re-run leg [10] restore_lineups; "
              "until then the pre-game camera may sit at origin inside a wall")
    else:
        a.add("camera", "FAIL", "loading_cam=NONE and no synthetic camera - "
              "pre-game view will be at world origin (the camera-in-wall bug)")


def check_collision(a):
    st = a.lines(a.map + "_cqa.txt")
    if st is None:
        a.add("collision", "DEFER", "collision_qa not run for this map "
              "(old-generation conversion; run leg [15.5] when the editor is free)")
        return
    txt = "\n".join(st)
    m = re.search(r"QA-COLLISION: (PASS|FAIL)(.*)", txt)
    if m:
        a.add("collision", "PASS" if m.group(1) == "PASS" else "FAIL",
              m.group(2).strip())
    else:
        a.add("collision", "FLAG", "collision_qa status present but no verdict line")
    qg = a.lines(a.map + "_qa.txt")
    if qg is not None:
        mg = re.search(r"QA-GATE: (PASS|FAIL)", "\n".join(qg))
        if mg and mg.group(1) == "FAIL":
            a.add("collision", "FAIL", "structural qa_gate FAILED")


def sky_unhealed(a, miss):
    """unhealed deps that a sky actor's material (the material's textureRefs in the map's mapsrc) needs, or that are such a material -> ['<dep> (<material>)']"""
    import bp_templates as bt
    ex = json.load(open(a.p(a.map + "-actors.json"), encoding="utf-8"))
    dumps = [d for d in (a.p(a.map + "-bpdump"), os.path.join(os.environ.get("MAPPORT_DATA", ""), "mapsrc-out", a.map, "bundle", "other")) if os.path.isdir(d)]
    cd = bt.ClassDumps(dumps)
    mats = bt.sky_material_packages(ex, cd)
    missing = {x["package"].lower(): x["package"] for x in miss}
    hits = []
    for mp in sorted(mats):
        if mp.lower() in missing:
            hits.append("%s (sky material)" % missing[mp.lower()])
        mj = None
        for root in (os.path.join(os.environ.get("MAPPORT_DATA", ""), "mapsrc-out", a.map, "mapsrc", "materials"), a.p(a.map + "-materials")):
            f = os.path.join(root, mp.rsplit("/", 1)[-1] + ".json")
            if os.path.exists(f):
                try: mj = json.load(open(f))
                except Exception: mj = None
                break
        for r in (mj or {}).get("textureRefs") or []:
            pk = str(r).split(".")[0]
            if pk.lower() in missing:
                hits.append("%s (texture of sky material %s)" % (missing[pk.lower()], mp.rsplit("/", 1)[-1]))
    return hits

def check_deps_pak(a):
    probs = []
    closure = a.lines(a.map + "-closure.txt")
    # packages the later legs already recovered/substituted/shipped: the leg-2
    # deps report predates them, so subtract before flagging
    healed = set(closure or [])
    for suffix in ("-recovered-created.txt", "-collfix-created.txt",
                   "-material-modified.txt"):
        healed |= set(a.lines(a.map + suffix) or [])
    # a map-own Blueprint class is a cooked class the editor cannot load: no recover/closure step can ship its package.  The
    # bp-actors leg rebuilds it from the class dump; it counts as healed when the SAVED level holds every actor of it
    # (audit_census.rebuilt_classes) and nothing of the class is short.  A short class stays unhealed.
    try:
        rebuilt, proof = audit_census.rebuilt_classes(a.map, a.w)
    except Exception:
        rebuilt, proof = set(), False
    bp_pkgs = {c.split(".", 1)[0] for c in rebuilt}
    healed |= bp_pkgs
    dp = a.p(a.map + "-deps.json")
    if os.path.exists(dp):
        try:
            rep = json.load(open(dp))
            healed_l = {h.lower() for h in healed}
            # relocation-aware: a map-local /Game/Maps/<Map>/<name> dep the
            # cooker refuses is HEALED when its relocated copy (same basename)
            # ships in the closure under RecoveredMaps/MatFix -> repointed +
            # cooked + rendered at the new path.  Without this the audit flags
            # every intentionally-relocated map-local asset as "unhealed".
            reloc_bn = {c.rsplit("/", 1)[-1].lower() for c in (closure or [])
                        if "/game/recoveredmaps/" in c.lower()}
            benign = lambda p: (p.lower().endswith("_layerinfo")
                                or "_sharedassets/" in p.lower())
            relocated = lambda p: (p.lower().startswith("/game/maps/")
                                   and p.rsplit("/", 1)[-1].lower() in reloc_bn)
            miss = [x for x in rep.get("missing", [])
                    if x["package"].lower() not in healed_l
                    and not benign(x["package"])
                    and not relocated(x["package"])]
            n_healed = len(rep.get("missing", [])) - len(miss)
            if miss:
                # named in the record whatever else: every unhealed dependency with the number of references to it
                a.unhealed = [{"package": x["package"], "refs": x.get("ref_count")} for x in miss]
                try:
                    hit = sky_unhealed(a, miss)
                except Exception as ex:
                    hit = []; a.add("deps_sky", "FLAG", "sky/material check could not run: %r" % ex)
                if hit:
                    # FAIL only when the sky gate holds maps (MAPPORT_SKY_GATE=hold); until then a flag in the record
                    a.add("deps_sky", "FAIL" if os.environ.get("MAPPORT_SKY_GATE", "warn") == "hold" else "FLAG",
                          "unhealed dependency of the SKY: %s (FR-8-Ball shipped a stand-in sky with the cube texture missing)" % "; ".join(hit[:4]))
                probs.append("%d missing deps STILL unhealed after recover/closure "
                             "(%s...)" % (len(miss),
                                          ", ".join(x["package"] for x in miss[:5])))
            n_bp = sum(1 for x in rep.get("missing", []) if x["package"] in bp_pkgs)
            if n_bp:
                a.add("deps_pak_bp", "HEAL", "%d Blueprint package(s) rebuilt by the bp-actors leg, %s: %s" % (
                    n_bp, "every actor present in the saved level" if proof else "on the leg's own record (no level proof)",
                    ", ".join(sorted(x["package"].rsplit("/", 1)[-1] for x in rep.get("missing", []) if x["package"] in bp_pkgs))[:300]))
            n_healed -= n_bp
            if n_healed > 0 and not miss:
                a.add("deps_pak_recovered", "HEAL",
                      "%d originally-missing deps recovered/shipped by later legs" % n_healed)
        except Exception as ex:
            probs.append("deps report unreadable: %r" % ex)
    else:
        probs.append("deps report absent")
    if closure is None:
        probs.append("closure artifact absent (Mac pak step cannot ship deps)")
    else:
        # pak-shadowing detector: this map's closure must not pull another
        # RecoveredMaps umap (the stale-shadow bug that ate fixes)
        foreign = [l for l in closure
                   if l.startswith("/Game/RecoveredMaps/") and l.count("/") == 3
                   and l.rsplit("/", 1)[1] not in (a.map,)
                   and not re.match(r"^(SM_|MI_|M_|T_|SS_|CollFix|MatFix)", l.rsplit("/", 1)[1])]
        foreign = [f for f in foreign if not f.rsplit("/", 1)[1].startswith(
            ("SM_", "MI_", "M_", "T_", "SS_"))]
        if foreign:
            probs.append("closure pulls foreign RecoveredMaps packages (pak-shadow "
                         "risk): %s" % foreign[:5])
    a.add("deps_pak", "FLAG" if probs else "PASS",
          "; ".join(probs) if probs else "closure=%d pkgs, deps clean" %
          (len(closure) if closure else 0))


def check_visual_diff(a):
    ss = None
    rdir = a.p("recovered-assets/", a.map)
    for f in glob.glob(os.path.join(rdir, "textures", "SS*.png")):
        ss = f
    a.add("visual_diff", "DEFER",
          ("author screenshot available (%s) - matching-angle render diff needs a "
           "renderer; run on the Mac/offscreen pass" % os.path.basename(ss)) if ss
          else "no author screenshot recovered; fidelity diff impossible offline")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("map")
    ap.add_argument("--workdir", default=W)
    ap.add_argument("--content-dir", default=None)
    args = ap.parse_args()

    a = Audit(args.map, args.workdir)
    acc = check_census(a, args.content_dir)
    check_materials(a)
    check_lighting(a)
    check_geometry(a, acc)
    check_camera(a)
    check_collision(a)
    check_deps_pak(a)
    check_visual_diff(a)

    strict = os.environ.get("MAPPORT_AUDIT_STRICT") == "1"
    n = collections.Counter(c["status"] for c in a.checks)
    fail = n["FAIL"] > 0 or (strict and (n["FLAG"] > 0 or n["DEFER"] > 0))
    verdict = ("FAIL" if fail else
               ("PASS" if n["FLAG"] == 0 and n["HEAL"] == 0 and n["DEFER"] == 0
                else "PASS-WITH-GAPS"))

    report = {"map": a.map, "verdict": verdict, "counts": dict(n),
              "checks": a.checks, "heal_plan_entries": len(a.heal_plan), "unhealed_deps": a.unhealed}
    jp = os.path.join(a.w, a.map + "-selfaudit.json")
    json.dump(report, open(jp, "w"), indent=1)
    if a.heal_plan:
        json.dump(a.heal_plan, open(os.path.join(a.w, a.map + "-heal-plan.json"), "w"),
                  indent=1)

    tp = os.path.join(a.w, a.map + "-selfaudit.txt")
    with open(tp, "w") as f:
        def out(s):
            print(s); f.write(s + "\n")
        out("SELF-AUDIT %s" % a.map)
        for c in a.checks:
            out("  [%-5s] %-11s %s" % (c["status"], c["check"], c["detail"][:400]))
        if a.heal_plan:
            out("  heal-plan: %d deterministic fixes -> %s-heal-plan.json "
                "(apply_heal_plan.py when editor free)" % (len(a.heal_plan), a.map))
        out("SELF-AUDIT: %s (%s)" % (verdict, dict(n)))
    return 4 if verdict == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
