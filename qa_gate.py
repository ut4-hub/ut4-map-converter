"""Per-map QA GATE for the UT4 map-reconstruction batch (UE5.8 UT editor, headless).

Reworked 2026-08-05 for the 124-map batch (coordinator decisions):
  * NAV: pass on UTRecastNavMesh actor present + umap meaningfully above the
    ~0.5MB nav-less baseline (default floor 1.0MB, not the old 1.5MB Morbias
    size). The nav_editor_build leg already confirmed the async build settled.
  * DEPS / custom content: a RECORDED FIDELITY METRIC, never a pass/fail. A map
    is NOT failed for unresolved custom / StarterContent / source-pak-only refs.

STRUCTURAL hard-fail checks ("is this a real, playable reconstruction?"):
  1. package loads and is_cooked == False (uncooked, cookable)
  2. >= 1 PlayerStart / UTTeamPlayerStart
  3. >= 1 StaticMeshActor labelled COLLISION_ (world shell); a map without any BSP (BSP-NONE in <Map>_bsptex.txt) needs >= 1 StaticMeshActor instead
  4. >= 1 light component AND all light components mobility == MOVABLE
  5. UTRecastNavMesh actor present AND umap >= MAPPORT_NAV_MIN_BYTES
  6. Blitz/FR maps only: UTBlitzFlagSpawner team 0 AND UTBlitzDeliveryPoint team 1

REPORTED-ONLY metrics (logged, never gate):
  - fidelity score = count of unresolved external refs (0 = clean stock map,
    N = approximation); full list written to MAPPORT_FIDELITY_OUT
  - anti-black-scene signals: strong point light, directional fill, skylight,
    unbound exposure PPV

env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_DEPSREPORT, MAPPORT_NAV_MIN_BYTES
     (default 1000000), MAPPORT_UMAP_FILE, MAPPORT_FIDELITY_OUT
"""
import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/qa_gate_status.txt")
DEPS = os.environ.get("MAPPORT_DEPSREPORT", "")
NAV_MIN = int(os.environ.get("MAPPORT_NAV_MIN_BYTES", "1000000"))
UMAP_FILE = os.environ.get("MAPPORT_UMAP_FILE", "")
FIDELITY_OUT = os.environ.get("MAPPORT_FIDELITY_OUT", "")
MAP_NAME = PKG.rsplit("/", 1)[1]
IS_BLITZ = MAP_NAME.startswith("FR-") or "Blitz" in MAP_NAME or "FlagRun" in MAP_NAME
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("QAGATE: " + str(s))

failures = []
def check(name, ok, detail="", hard=True):
    tag = "ok  " if ok else ("FAIL" if hard else "warn")
    m("%s %s %s" % (tag, name, detail))
    if hard and not ok:
        failures.append("%s %s" % (name, detail))

world = ue.load_map(PKG)
check("load", world is not None, PKG)
actors = ue.actors().get_all_level_actors()

# 1. uncooked (structural)
cooked = None
try:
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    ar.scan_paths_synchronous([PKG.rsplit("/", 1)[0]], force_rescan=True)
    ad = ar.get_asset_by_object_path("%s.%s" % (PKG, PKG.rsplit("/", 1)[1]))
    v = ad.is_cooked
    cooked = v() if callable(v) else v
except Exception as ex:
    m("is_cooked probe error %r" % ex)
check("is_cooked_false", cooked is False, "is_cooked=%s" % cooked)

# 2. player starts (structural)
starts = [a for a in actors if "PlayerStart" in a.get_class().get_name()]
check("playerstarts", len(starts) >= 1, "count=%d" % len(starts))

# 3. collision actors (structural)
coll = [a for a in actors if a.get_class().get_name() == "StaticMeshActor"
        and a.get_actor_label().startswith("COLLISION_")]
# a map without any BSP (FR-Platforms, FR-Serenity_UT4: empty level model, 0 ModelComponents) has no COLLISION_BSP shell by design
import qa_rules
NO_BSP = qa_rules.read_no_bsp(os.path.dirname(SF), MAP_NAME)
n_sm = sum(1 for a in actors if a.get_class().get_name() == "StaticMeshActor")
check("collision_actors", qa_rules.collision_actors_ok([a.get_actor_label() for a in coll], n_sm, NO_BSP),
      "labels=%s%s" % ([a.get_actor_label() for a in coll], " no_bsp=%s static_mesh_actors=%d" % (NO_BSP, n_sm) if NO_BSP else ""))

# 4. lights present + all movable (structural)
light_comps = []
for a in actors:
    if a.get_class().get_name().endswith("_C"):
        continue
    light_comps += list(a.get_components_by_class(unreal.LightComponentBase))
not_movable = [c.get_name() for c in light_comps
               if c.get_editor_property("mobility") != unreal.ComponentMobility.MOVABLE]
check("lights_present", len(light_comps) >= 1, "components=%d" % len(light_comps))
check("lights_all_movable", not not_movable, "non_movable=%s" % not_movable[:5])

# anti-black-scene signals (REPORTED-ONLY, not gating per decision)
strong = [c for c in light_comps if isinstance(c, unreal.PointLightComponent)
          and c.get_editor_property("intensity") >= 1000.0]
check("light_intensity_sane", len(strong) >= 1,
      "point_lights_with_intensity>=1000: %d" % len(strong), hard=False)
check("directional_fill", any(a.get_class().get_name() == "DirectionalLight" for a in actors), hard=False)
check("skylight", any(a.get_class().get_name() == "SkyLight" for a in actors), hard=False)
ppv = [a for a in actors if a.get_class().get_name() == "PostProcessVolume"
       and a.get_editor_property("unbound")]
check("exposure_ppv_unbound", len(ppv) >= 1, hard=False)

# 5. navmesh: actor present (structural) + umap above nav-less baseline (structural)
nav = [a for a in actors if "RecastNavMesh" in a.get_class().get_name()]
check("navdata_actor", len(nav) >= 1, "classes=%s" % [a.get_class().get_name() for a in nav])
if UMAP_FILE and os.path.exists(UMAP_FILE):
    sz = os.path.getsize(UMAP_FILE)
    # The size is only a PROXY for "nav data was built".  When the nav build leg itself
    # finished (it writes nav_complete after saving with a nav data actor), a small map
    # under the byte threshold is not a failure (FR-andAction: 946 kB with nav built).
    _nav_done = False
    try:
        _ns = os.path.join(os.environ.get("MAPPORT_WORK", ""), "%s_navstatus.txt" % os.environ.get("MAPPORT_OUTPKG", "").rsplit("/", 1)[-1])
        _nav_done = open(_ns).read().strip() == "nav_complete"
    except Exception:
        pass
    check("navmesh_built_size", sz >= NAV_MIN,
          "umap=%d bytes (min %d, ~0.5MB nav-less baseline)%s" % (sz, NAV_MIN, "; nav build leg reported complete" if _nav_done else ""),
          hard=not _nav_done)
else:
    check("navmesh_built_size", False, "MAPPORT_UMAP_FILE missing (%r)" % UMAP_FILE)

# 6. Blitz flag bases (structural, FR/Blitz maps only)
if IS_BLITZ:
    def team_of(a):
        try:
            return a.get_editor_property("team_num")
        except Exception:
            return None
    spawners = [a for a in actors if "BlitzFlagSpawner" in a.get_class().get_name()]
    deliveries = [a for a in actors if "BlitzDeliveryPoint" in a.get_class().get_name()]
    sp_teams = [team_of(a) for a in spawners]
    dp_teams = [team_of(a) for a in deliveries]
    check("blitz_flag_spawner_t0", any(t == 0 for t in sp_teams),
          "spawners=%d teams=%s" % (len(spawners), sp_teams))
    check("blitz_delivery_t1", any(t == 1 for t in dp_teams),
          "delivery=%d teams=%s" % (len(deliveries), dp_teams))

# --- FIDELITY METRIC (reported, never gates) ---
unresolved = []
if DEPS and os.path.exists(DEPS):
    try:
        rep = json.load(open(DEPS))
        unresolved = [x["package"] for x in rep.get("missing", [])]
    except Exception as ex:
        m("deps report parse error %r" % ex)
else:
    m("deps report absent (%r) - fidelity unknown" % DEPS)
m("FIDELITY-UNRESOLVED: %d" % len(unresolved))
for p in unresolved:
    m("  unresolved: %s" % p)
if FIDELITY_OUT:
    try:
        with open(FIDELITY_OUT, "w") as f:
            f.write("# %s: %d unresolved external refs (custom source-pak-only / "
                    "StarterContent / closure-recoverable). Fidelity metric, NOT a "
                    "gate failure. 0 = clean stock map.\n" % (MAP_NAME, len(unresolved)))
            for p in unresolved:
                f.write(p + "\n")
    except Exception as ex:
        m("fidelity-out write error %r" % ex)

# --- RECON MANIFEST (self_audit census input; NEVER affects the gate) ---
# While the world is loaded anyway, snapshot the reconstructed inventory:
# every actor (label/class), every StaticMeshComponent's resolved mesh +
# per-slot materials, light intensities, and the pre-game camera pose.  The
# offline SELF-AUDIT reconciles this against the ORIGINAL dump so per-actor
# completeness needs no extra editor pass.  Fully guarded: any error here is
# logged and swallowed - the gate verdict must be unchanged.
try:
    manifest = {"map": MAP_NAME, "actors": []}
    for a in actors:
        rec = {"label": a.get_actor_label(), "cls": a.get_class().get_name()}
        try:
            comps = []
            for c in a.get_components_by_class(unreal.StaticMeshComponent):
                sm = c.get_editor_property("static_mesh")
                mats = []
                if sm:
                    for i in range(c.get_num_materials()):
                        mi = c.get_material(i)
                        mats.append(mi.get_path_name() if mi else None)
                comps.append({"mesh": sm.get_path_name() if sm else None,
                              "materials": mats,
                              "visible": c.get_editor_property("visible")})
            if comps:
                rec["smc"] = comps
            lights = []
            for c in a.get_components_by_class(unreal.LightComponentBase):
                inten = None
                try:
                    inten = float(c.get_editor_property("intensity"))
                except Exception:
                    pass
                lights.append({"cls": c.get_class().get_name(), "intensity": inten})
            if lights:
                rec["lights"] = lights
        except Exception as cex:
            rec["comp_error"] = repr(cex)
        manifest["actors"].append(rec)
    try:
        ws = world.get_world_settings() if hasattr(world, "get_world_settings") else None
        if ws:
            lc = ws.get_editor_property("loading_camera_location")
            manifest["loading_camera"] = [lc.x, lc.y, lc.z]
    except Exception:
        pass
    mp = os.path.join(os.environ.get("MAPPORT_WORKDIR", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport")),
                      "%s-recon-manifest.json" % MAP_NAME)
    with open(mp, "w") as f:
        json.dump(manifest, f)
    m("recon-manifest: %d actors -> %s" % (len(manifest["actors"]), mp))
except Exception as ex:
    m("recon-manifest error (non-gating) %r" % ex)

m("QA-GATE: %s (%d structural failures, fidelity_unresolved=%d)"
  % ("PASS" if not failures else "FAIL", len(failures), len(unresolved)))
for f in failures:
    m("  FAILURE: " + f)
m("done")      # the done marker run_editor.sh looks for (notrun_finish): a gate that FAILED still ran to its end, whatever its verdict
