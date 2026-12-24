# UE 5.9 verification

State of the 5.9 engine option, checked on picknode-03 (editor tree `/mnt/nvme/ut4/ue59`, read-only; writes go
to overlay/scratch mounts) with client checks on picknode-02 (5.9 Linux Development client, Intel GPU).
Numbers are from runs on 2026-12-23/24. Items marked **not proven** have not been run or did not pass.

## Selecting the engine

`MAPPORT_UE` points at the engine tree; `MAPPORT_UE_VERSION` is read from `Engine/Build/Build.version`.
Legs go through `ue_compat.py` (actor/asset/level APIs, class-path resolution). Host settings used:

    MAPPORT_UE=/mnt/nvme/ut4/ue59
    MAPPORT_EDITOR_ARGS="-EnablePlugins=PythonScriptPlugin,EditorScriptingUtilities,GPULightmass"
    MAPPORT_DDC=/mnt/ut4-ddc
    MAPPORT_BASEPAK_LIST=<list made by tools/basepak_list.sh from the target client's base pak>

Smoke: `engine 5.9 python 3.13 actors_api=EditorActorSubsystem`.

## 1. Conversion fidelity (oracle, FR-Blackstone stock pak vs its real source)

| run | engine | recall | transforms | props | score |
|---|---|---|---|---|---|
| convert | 5.8 | 99.81 | 98.87 | 94.57 | 96.91 |
| convert + source lights | 5.8 | | | | 99.07 |
| convert | 5.9 | 99.81 | 98.87 | 94.98 | 97.11 |
| convert + source lights | 5.9 | | | | 99.13 |
| real source via mapsrc -> T3D | 5.8 | 99.91 | 100 | 99.87 | 99.89 |
| real source via mapsrc -> T3D | 5.9 | 99.91 | 100 | | 99.85 |

Truth for 5.9 rows is dumped by the 5.9 editor (`truth59`). QA gate on the 5.9 convert: PASS.
Self-audit: one FAIL, collision (`grid_passthrough 16`, `reach_fail 1/512`), same class of failure as 5.8;
5.9 adds a FLAG `nan_lines=1`.

## 2. Other sources on 5.9

| map | origin | result |
|---|---|---|
| DM-GD57_Korbin | found uncooked source (mapsrc -> T3D) | 208 actors, 95 brushes; Lightmass OK 327 s; cook 118 s; pak 19 MB; client PASS 5/5 shots, lit |
| FR-Blackstone | stock uncooked source | 1138 actors, 608 brushes; Lightmass OK; cook 96 s; pak 69 MB; client loads, BSP lit, some static meshes black |
| FR-Ceres / FR-ChocolateFactory | cooked community pak | **not proven** (not run on 5.9) |

## 3. Lighting, cook, pak

    rebake.sh <Map> Linux        # steps: lights,prep,bake,nav,closure,cook,pak

* Lightmass (CPU, Medium) through `ResavePackages -buildlighting`: FR-Blackstone-stock 137 s (Lightmass
  itself 76 s, 304 mappings), BuiltData 49 MB.
* 5.9-specific switches: bake container on the docker bridge with `--dns 127.0.0.1` (Swarm needs a
  multicast-capable interface; every other leg stays `--network none`), and `-filemapcachesize=0`
  (without it BuiltData is not saved: "MoveFile was unable ... Error Code 2").
* Cook: cold 7679 s; with the shared DDC 90-101 s. Mac cook of the same content from a scratch project: 80 s.
* The 5.9 Linux editor has no Windows/Mac target platforms: Windows cooks on the Windows VM, Mac on the Mac
  (`mac_cook_pak.sh`), both from the hand-off folder the Linux build stages.

## 4. Client check (ut4view on the 5.9 Linux client)

The first real client runs found defects no editor-side check had caught:

| # | symptom in the client | cause | fix |
|---|---|---|---|
| 1 | pak unmounted: "is version 55116800, but needs to be version 59000000" | version file hard-coded to the 5.8 network version | `rebake.sh` reads the engine tree's compatible changelist |
| 2 | 19 "dependent package ... was not available", walls without materials | pak step subtracted the 5.8 base-pak list; the 5.9 base pak ships less | `tools/basepak_list.sh` from the target client's pak; ready records carry the list's sha256 |
| 3 | 3 (Blackstone) / 6 (Korbin) packages still missing | asset-registry closure walk misses some dependencies (e.g. `/Engine/EngineSky` colour curves of `BP_Sky_Sphere`) | `closure_from_cooked.py`: fixpoint over cooked package headers |

**The reconstructed BSP shell rendered black in the client; root cause found and fixed (run `lit9`: PASS 10/10,
shell lit, 0 unbuilt interactions, 0 missing packages).**

Root cause: a static mesh built with `build_from_static_mesh_descriptions` has **zero-length vertex normals**
on this engine (measured on the built render data: 10659 of 10659 triangles on the largest shell mesh; a
4-quad test mesh shows the same). The script API has no way to set a normal on the description, and no
rebuild of the same asset recomputes them. Such a mesh rasterises, but Lightmass shades it with N.L = 0.
Fix: bake prep copies the mesh's LOD into a fresh asset (`set_lod_from_static_mesh`), whose build recomputes
normals, and repoints the level's components (`ue.clone_with_normals`, `ue.zero_normal_fraction`).

Other real defects found on the way (each needed, none sufficient alone):

| fix | evidence it took effect |
|---|---|
| shell faces emitted one-sided, facing from the node plane (was: both windings) | 6630/6630 nodes agree with their plane; tris 31398 -> 15699; collision QA unchanged |
| `ue.static_mesh_lib()` returned a library that is a silent no-op in a commandlet | a directly constructed subsystem returns real values (uv channels, vertex counts) |
| converter-built meshes had no lightmap UV channel; the engine generator cannot work on them | `lightmap_unwrap.py` authors channel 1; Lightmass mapped texels 3.40 M -> 6.75 M |
| shell meshes had zero material slots (component override only) | slots 0 -> 1 on all 12 bucket meshes |

Ruled out by experiment: the sky light's scene capture (switching it to its specified cubemap changed prop
tint but not the shell), and "the bake blackens every static mesh" (FR-Fort5's meshes are lit after a rebake).

Reports (picknode-02): `/mnt/nvme/ut4/mapport/verify59/view/<run>/FR-Blackstone-stock/report.html`,
`/mnt/nvme/ut4/mapport/verify59/korbin/view/k1/DM-GD57_Korbin/report.html`.

Real-source FR-Blackstone in the client: BSP lit and textured, 10/10 shots, but several static meshes are black
and 3 packages were missing (pak predates `closure_from_cooked.py`). DM-GD57_Korbin: PASS, lit, 6 packages missing
(same reason).

## 5. Differences 5.8 -> 5.9 that needed code

* Python 3.13; Cascade classes moved to `/Script/CascadeRuntime.*` (`ue.resolve_class_path`).
* PythonScriptPlugin must be enabled on the command line.
* Lightmass/Swarm and BuiltData save switches (section 3).
* Pak version stamp and base-pak list are per engine/client build (section 4).

## 6. Still open

* The bake leg is not network-isolated (bridge network). A loopback-only Swarm transport would restore that.
* Final base-pak lists per OS do not exist yet; paks built now are for testing against the current Linux client.
* Mac paks are built by `mac_cook_pak.sh` (three maps published) but have not been run in a Mac client; Windows cooks go through `stage_handoff.sh`.
* `ut4test.sh` passes on DM-GD57_Korbin and CTF-EyeofRa58 (FR-Fort5: WARN for a base-content material); not yet run on a pak reconstructed from a cooked map.
* The client lists maps only under its scan paths; recovered maps (`/Game/RecoveredMaps/`) need the client build that adds that path. All checks here used the full package path.
* Real-source FR-Blackstone via mapsrc -> T3D: a brush is rebuilt solid that should not be (huge bright surface, structures black inside).
