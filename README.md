# ut4-map-converter

Tooling that reconstructs **uncooked UE 5.9 `.umap` levels from cooked UT4 (UE4.15)
community map paks**. UT4's original uncooked map assets were lost from Epic's CDN,
so the only surviving copies of ~1,300 community maps are the shipped, cooked `.pak`
files. This pipeline treats the cooked pak as an asset database and *extracts* every
baked artifact it can (geometry, transforms, authored collision hulls, textures
including baked Substance outputs, material-instance params, light/PostProcess values,
gameplay actors), reconstructing a UE5-native (targeting UE 5.9), editable, cookable, **walkable** map.

Note: the project is moving from UE 5.8 to UE 5.9. The maps and results described below were produced and validated against UE 5.8, the engine of the currently released clients; engine selection (5.8 or 5.9) is being added on the active development branch.

Validated end-to-end on **FR-Morbias** and hardened on **FR-Horus_WIP03** (the deep-fix
proof — see `bakes/FR-Horus_WIP03/`). Runs **natively on Linux** (host-d, 16 cores, no
Windows VM / no Wine); the final Mac cook + client verification is a separate Mac step.

> **Fidelity ceiling (measured, see "Ground-truth oracle"):** actors, transforms and
> per-instance properties are recovered to ~99 % of real source.  NOT in a cooked pak:
> BSP source *brushes* (only the built surfaces survive -> static-mesh shell), material
> *graphs* (only instance params + compiled shaders), Substance *params*, Blueprint
> *graphs* (component trees and defaults ARE there; map-local Blueprint classes are
> currently stood in by static meshes), and *lightmaps* - which are not recovered but
> **rebaked** (`rebake.sh`).

---

## Folders and the flat run folder

The scripts lie in folders by purpose.  They call each other by name from their own folder (`$HERE/x.py`, `import x`), so they RUN from a flat
folder with every file side by side, as on the build hosts (`work-mapport/`).  **Build it from a checkout and run from it, not from the checkout:**

    bash runtime.sh /path/to/run          # <dir> must be new or empty; refuses when two files would get the same name
    cd /path/to/run && python3 tools/batch59/regress/run_regress.py --level A     # the regression set runs from the flat folder

`runtime.sh` copies every file of the folders below to the top level of `<dir>`, and everything else (`tools/`, `gates/`, `dumper/`, `oracle/`, data files,
README) to the same relative place.  The result is byte-identical to the old loose layout.  A tree without git (`git archive`) works too: `bash runtime.sh <dir> <repo dir>`.
The installers (`tools/batch59/install_legs.sh`, `auto/fp_sync.sh`, `script_drift.py`, `req_sums.py`) take the flat names: `install_legs.sh <host> <commit> convert_map.sh`
finds the file in its folder at that commit and installs it flat, as before; a host with an older flat install keeps working.

| Folder | What |
|--------|------|
| `convert/` | The per-map pipeline: `convert_map.sh`, `import_*`, mapsrc, T3D export/import, editor launchers, rebake driver. |
| `restore/` | Restoring authored content: doors, lineups, Blueprint gadgets/static, sublevels, viewpoints, Blitz fixes. |
| `materials/` | Materials, textures, sky, lights, post-process, UV/lightmap and landscape colour. |
| `collision/` | BSP/BlockingVolume/convex collision, floors, windings, kill-Z, volume checks and builders. |
| `nav/` | Navmesh, links, reachability, routes, lifts, objectives. |
| `cook/` | Cook and pak: pak reading/listing/verification, dependency closure, cooked-package checks, the Mac cook scripts. |
| `batch/` | Batch runners and workers, hand-off and publish, scoring/status notes, result install. |
| `checks/` | Census, audit and verify scripts that judge a finished map. |
| `lib/` | Shared modules and shell libraries (`ue_compat`, `hull_*`, `xform_chain`, `mapport_env.sh`, `hostenv.sh`, ...). |
| `tests/` | The unit tests (`test_*`) with their data. |
| `probes/` | One-off probes, experiments and old map-specific scripts (Horus, Masterchief, ...). |
| `docs/` | `HANDOFF-5.9.md`, `VERIFY-5.9.md`. |
| `tools/`, `gates/`, `dumper/`, `oracle/`, `mapport-mac/`, `docker/`, `bakes/`, `testdata/` | Unchanged: they keep their place in the flat folder, too. |

Paths in the rest of this README name files as they lie in the flat folder (`convert_map.sh` is `convert/convert_map.sh` in git).

---

## Repository layout

| Path | What |
|------|------|
| `convert_map.sh` | The per-map driver. Runs every proven leg + the two QA gates, in order. Generic — nothing map-specific is required; per-map knobs are optional env vars. |
| `run_batch.sh` | Batch runner over many paks. |
| `faithful_restore.py` | Leg 12.8: generic cooked-export -> source actor/property restoration (T3D import + reflection). |
| `rebake.sh`, `rebake_prep.py` | Post-conversion rebake: source lights -> Lightmass -> cook -> per-platform pak. |
| `oracle/` | Ground-truth oracle: score a reconstruction against real uncooked source. |
| `mapport_env.sh`, `install_workdir.sh`, `docker/Dockerfile.editor` | Host configuration, work-dir sync, editor runtime image. |
| `run_editor.sh`, `run_editor_mainloop.sh` | Launch the UT5.8 editor headless in the cook Docker image. `run_editor.sh` = one-shot `-run=pythonscript` commandlet; `run_editor_mainloop.sh` = the **full ticking editor main loop** under `-nullrhi` (the only headless way to get UT's nav node graph and live physics for QA). |
| `*.py` (in the folders above) | The pipeline legs + probes/verifiers (see below). |
| `dumper/` | C# CUE4Parse-based dumper (`Program.cs`, `dumper.csproj`). Reads the cooked 4.15 pak and emits actor JSON, and does asset recovery (meshes→geometry JSON, textures→PNG, materials→params, landscape heightmaps→grids, arbitrary package export incl. `BodySetup`/`ConvexElems`). `patch_dumper*.py` apply source patches. |
| `mapport-mac/` | The **Mac cook + ship** half: `recook_mac.sh` (sync → iterative cook → recursive dependency-closure pak → deploy → re-sign), `mac_make_paklist.py` (recursive closure pak list, Mac variant), `unsandboxed.entitlements`. |
| `basepak-mac.list` | Manifest of every package already shipped in the base client pak — used by the deps/closure legs so the map pak ships only the packages the base pak lacks. |
| `bakes/FR-Horus_WIP03/` | The first stored reconstruction **output** (git-LFS). See its own note below. |

### External dependency (not vendored)
The dumper builds against **CUE4Parse** checked out at the Aug-2024 commit **`57e6351`**
(CUE4Parse `main` needs .NET 10; that commit still targets **.NET 8**). Build with
`dotnet 8` via `nix-shell`; disable the cmake native target; initialize `ZlibHelper`
with the nix `zlib-ng` `libz-ng.so`. Asset/texture recovery additionally needs
`DOTNET_ROLL_FORWARD=Major`, `ZLIBNG_PATH`, and the SkiaSharp linux native lib.

---

## The per-map pipeline (`convert_map.sh <MapName> [pak]`)

Cooked 4.15 pak → uncooked UE5.8 umap, in this order (the proven FR-Morbias order):

1. **dump** — CUE4Parse (`GAME_UE4_15`) reads the unencrypted Zlib pak (no AES) and dumps actor JSON.
   1.5 **landscape heightfield extraction** — dumper `landheights` decodes cooked heightmap Texture2Ds to 16-bit grids (`worldZ=(H-32768)/128*scaleZ+rootZ`). No-op if the map has no Landscape.
2. **deps** — offline dependency-completeness check of the dump vs `basepak-mac.list`.
   2.5 **recover missing source-pak assets** — `recover_list.py` + `import_recovered.py`: dumper `recover` rebuilds meshes/materials/textures at their *original* `/Game` paths (custom meshes the base pak never shipped). `import_textures.py` reimports textures.
3. **import actors + collision** — `import_map2.py` (spawns actors via `spawn_actor_from_class` + `set_static_mesh`; `spawn_actor_from_object` segfaults headless) + `bsp_collision.py`. Applies `OverrideMaterials`.
   3.5 **BlockingVolumes from BAKED convex hulls** — `rebuild_bv_from_hulls.py`: rebuild BV trisoup from the pak's baked `ConvexElems` (per-hull supporting-plane face extraction). Fixes the "phantom ramp" bug where plane-grouping concave brushes merged coplanar faces into convex sheets spanning empty space.
4. **gameplay** — `import_gameplay.py`: BP gameplay actors (weapons/health/ammo/powerups/jumppads/lifts/doors/flagbases), `UTLevelSummary` (Title/Author/Optimal + **ScreenshotReference** + Description), Team enums, `b`-prefix bools, class substitutions.
5-7. **blitz** — `fix_blitz.py` (team IDs on PlayerStarts + `DefaultGameMode=UTFlagRunGame`), `fix_blitz_bases.py` (flag spawner team 0 / delivery team 1 — without it Blitz is unplayable), `fix_blitz_doors.py` (rally-point → team-door `ControlledActors` link).
8. **BSP shell rebuild** — `rebuild_bsp_textured.py`: per-surface BSP materials, DOUBLE-SIDED (supersedes `bsp_override.py`).
9. **glass sheets** — `restore_sheets.py`: `EditorCube` glass windows + glass floors (the "starfield void floor" fix).
10. **lineups** — `restore_lineups.py`: `LineUpZone` intro cameras.
11. **out-of-world** — `fix_out_of_world.py`: dynamic `KillZ` (= lowest geo − 1000) + dynamic z-filter (`MIN_Z`) so sub-floor geometry isn't dropped and the map's lower half isn't below the kill plane.
    11.5 **force walkable collision** — `force_collision.py`: adds complex-as-simple **only** where a mesh lacks authored simple collision (stairs keep smooth ramp hulls).
    11.6 **client-side collision localize** — `collision_localize.py`: clones base-pak **0-prim** meshes used by plain `StaticMeshActor`s into `/Game/RecoveredMaps/CollFix/<Name>` with `CTF_UseComplexAsSimple` and repoints the map; clones always ship in the map pak. Honors 4.15 authored truth (dumper `dumppkg` reads original `BodySetup`) so genuinely collision-free deco stays pass-through.
    11.7 **landscape rebuild** — `import_landscape.py`: welded double-sided complex-as-simple terrain mesh + sand MI (terrain render + collision; the "sand fall-through" fix).
12. **lights** — `lights_fix.py`: movable lights + restored classic-unit intensities + fills (cooked paks strip default intensities → reconstructed lights spawn at ~0 = black scene). 4.15→5.8 lux ×3.2.
    12.5 **sky** — `restore_sky.py`: `SkyAtmosphere` + reconstructed sun DirectionalLight + captured SkyLight + height fog. No-op indoors.
13. **navmesh** — `build_navmesh.py` (bounds) then `nav_editor_build.py` under `run_editor_mainloop.sh` — a **ticking** editor build. A headless commandlet can't tick async nav; runtime tile-gen isn't enough. This builds the real `UUTPathNode` graph that the TAB minimap and bot AI read.
14. **closure** — `deps_closure.py` (BFS-recursive) + `mac_make_paklist.py`: the exact package set the Mac pak must ship (all closure packages not already in the base pak).
15. **QA gate** — `qa_gate.py`: hard structural PASS/FAIL; unresolved-deps count recorded as a fidelity metric.
    15.5 **collision QA** — `collision_qa.py` under the ticking editor (`MAPPORT_MAINLOOP=1`): client-model census (a base-pak 0-prim mesh on an SMA = FAIL), sphere-**sweep** vs complex-line probes per stair tread + a full-map grid, an **oracle** (every original-map `UTPathNode` position must have sweepable floor beneath it), and **hover** detection. This is the systemic fix for the collision whack-a-mole (see gotchas).
16. **export** — umap + `SM_*` dep assets + provenance + `SHA256SUMS` → `/path/to/data/recovered/<Map>/`.

### The Mac cook + ship half (`mapport-mac/recook_mac.sh`)
Runs on the Mac (the editor is the **project** target `UnrealTournamentEditor.app`, not the
Engine `UnrealEditor.app`, which is a dead stub): sync the recovered assets into the project
Content tree → iterative `-run=Cook -TargetPlatform=Mac -Map=/Game/RecoveredMaps/<M> -iterate`
(seconds; reuses the full Mac cook in `Saved/Cooked/Mac`) → recursive-closure pak
(`mac_make_paklist.py`, `os.walk` so the `CollFix/` subdir isn't dropped) →
`<M>-Recovered-MacNoEditor.pak` → deploy into the staged client `Paks/` → **re-sign
unsandboxed** with `com.itpick.UnrealTournament58`. `[5b]` guard: also deploys the
collision patch pak and **fails the build on any dashless pak name** (see naming rule).

---

## Ground-truth oracle (`oracle/`)

"More correct" is a number.  Six stock FR maps exist both as REAL uncooked source
and as a cooked pak, so a conversion of the cooked pak can be scored against the
source it came from, in the same object domain (the UE5.8 editor):

    # 1. census of the real source map and of the reconstruction (editor, ~5 min each)
    MAPPORT_ORACLE_MAP=/Game/RestrictedAssets/Maps/WIP/FR-Blackstone \
      MAPPORT_ORACLE_OUT=$W/oracle/FR-Blackstone.truth.json bash run_editor.sh $W/oracle/oracle_dump.py
    MAPPORT_ORACLE_MAP=/Game/RecoveredMaps/FR-Blackstone-stock \
      MAPPORT_ORACLE_OUT=$W/oracle/recon.json bash run_editor.sh $W/oracle/oracle_dump.py
    # 2. offline diff
    python3 oracle/oracle_diff.py truth.json recon.json --cooked $W/FR-Blackstone-stock-actors.json \
        [--explain <ActorClass>]

`oracle_dump.py` records every actor/component with its class, transform and every
reflected property that differs from the class default.  `oracle_diff.py` reports
**actor recall** (same class, same place; actors the cook stripped - BSP source
brushes - are listed separately because no converter can score on them),
**transform exactness**, **property fidelity** (truth-side non-default properties
reproduced, properties of missing actors counted as lost), **spurious** properties
(drift the pipeline introduced) and ranks the loss by class and `Class.property`.

FR-Blackstone (stock pak vs source), 531 recoverable actors / 9090 properties:

| state | actor recall | transform exact | property fidelity | spurious | score |
|---|---|---|---|---|---|
| main (6392635) | 74.2 % | 98.7 % | 77.5 % | 169 | 75.6 |
| fidelity-v4 convert (lights on unbaked stand-ins) | 99.8 % | 98.9 % | 94.6 % | 172 | 96.9 |
| fidelity-v4 + `rebake.sh` step 1 (source lights restored) | 99.8 % | 99.4 % | 98.6 % | 83 | 99.1 |

What the residual is: the cook-stripped brushes; values the cook itself normalised
away (source instances that were stale against their Blueprint, a light's actor
scale); CollFix mesh clones (deliberate, see collision gotchas).

### What closed the gap: `faithful_restore.py` (leg 12.8)

The per-class legs each copy a few properties of the classes they know.  A cooked
export is the actor's tagged-property delta against its class default - the same
thing an uncooked map stores - so this leg restores it generically:

- **dumper `ClassPath`**: every export carries its true class from the export table.
  Blueprint instances are no longer anonymous `UObject`s whose class was guessed
  from the object name (which spawned the wrong class or dropped renamed actors).
- **SPAWN via T3D**: each cooked level actor with no counterpart is written as T3D
  (UE's text source format) and imported by the editor's level factory
  (`MAP IMPORTADD`).  Brush volumes get a **real brush** rebuilt from the baked
  `BrushBodySetup` convex hulls - BlockingVolume, UTGameVolume,
  LightmassImportanceVolume, PostProcessVolume, trigger/audio volumes come back as
  volumes (the merged `COLLISION_BlockingVolumes` mesh is retired when all of them
  import).  Also emitters, cameras (re-attached to their parent actor), defense
  points, skeletal meshes and stock-BP actors (verified on the oracle map); any other
  placeable class whose class resolves in the tree goes through the same path.
- **PATCH via reflection**: every existing actor gets all dumped actor + component
  properties (structs through `import_text`, `BodyInstance` through the collision
  setters, in-level references through the cooked-name -> live-actor map).  Mesh and
  material bindings stay owned by the recover/CollFix/MatFix legs.
- **`LEGACY_DEFAULTS_415`**: class defaults that changed between 4.15 and 5.8 are
  written explicitly (a 4.15 package omits a value at its 4.15 default).
- `MAPPORT_FAITHFUL_LIGHTS=1` (set by `rebake.sh`): light-family actors are
  re-imported as archetype + cooked delta and the unbaked stand-ins removed.

Headless gotchas: `MAP IMPORTADD` leaves the world cleaned-up (components
unregistered) - save + reload before touching it; a `Begin Object Name=X` for a
component the class does not have aborts that actor's whole property import, so the
leg probes each class's component names first; the level factory stamps
`SpawnCollisionHandlingMethod=AlwaysSpawn` on every import.

---

## Rebake (`rebake.sh <Map> [platforms]`)

Lightmaps are not in a cooked pak in any reusable form; they are **rebuilt**:

1. source lights (`faithful_restore.py`, lights on) - static/stationary mobility,
   authored intensity/falloff/colour, skylight cubemap, fog, PPV, reflection
   captures, `LightmassImportanceVolume`, `WorldSettings.LightmassSettings`
2. `rebake_prep.py` - generated lightmap UVs + resolution on pipeline-built meshes
   (BSP shell, landscape, recovered meshes), importance-volume fallback
3. **CPU Lightmass** + reflection captures (`ResavePackages -buildlighting
   -buildreflectioncaptures -AllowCommandletRendering`; `UnrealLightmass` is built
   for Linux in the ue58 tree) -> `<Map>_BuiltData`
4. nav (kept from the convert unless `MAPPORT_REBAKE_NAV=1`)
5. dependency closure
6. **cook** per platform: `-noiostore`, memory-capped, into a private
   `-OutputDir` (never the shared `Saved/Cooked/<Platform>`)
7. **pak**: `<Map>-Recovered-<Platform>NoEditor.pak` = closure minus the base pak,
   plus `<Map>-Recovered-version.txt` for the client validator

Convert + rebake one map:

    bash $MAPPORT_WORK/convert_map.sh FR-Foo && bash $MAPPORT_WORK/rebake.sh FR-Foo Linux

Platforms: the Linux editor cooks `Linux` (and `LinuxServer`).  Mac is still cooked
on the Mac (`mapport-mac/recook_mac.sh`; it does not yet sync `<Map>_BuiltData`);
a Windows cook needs a Windows-target-capable editor build.

The lighting build needs a real RHI: the editor image is Ubuntu 24.04 (Mesa 25)
because UE5.8's Vulkan RHI rejects 22.04's Mesa; with a render node the container
joins its group, otherwise lavapipe via `-AllowCPUDevices`.

## mapsrc v1 - engine-independent source (`mapsrc.py`, `build_from_mapsrc.sh`)

The `.umap` this pipeline writes is a build product.  The canonical source is
**mapsrc** (spec: ut4-map-sources `docs/MAPSRC-v1.md`): `map.json` with every level
object addressed by a stable id + materials/landscape/provenance as text, and a
content-addressed bundle (geometry JSON, PNG textures, 16-bit heightmaps, built BSP).

    extract_batch.sh -j 4                      # pak -> extract/<Map>/   (no editor)
    mapsrc_batch.py extract mapsrc-out --catalog maps.json    # -> mapsrc + bundle, verified
    build_from_mapsrc.sh mapsrc-out/<Map> --engine <UE tree> --platform Linux

`mapsrc.py verify` proves the level round trip is lossless; `restore` regenerates the
exact dump the legs read, so a build from mapsrc needs no pak (three pak-only audit
sub-steps - authored-collision truth, bp-static class dump, census - are skipped
unless `--with-pak` is given).  Layering: mapsrc + restore are engine-free; the import
legs + rebake are the engine layer and the only code that calls the editor API.

## Engine selection (UE 5.8 / 5.9)

The engine is whatever tree `MAPPORT_UE` (or `build_from_mapsrc.sh --engine <tree>`)
points at; `mapport_env.sh` reads its version from `Engine/Build/Build.version` and
exports `MAPPORT_UE_VERSION` (override by setting it, e.g. `MAPPORT_UE_VERSION=5.9`).
Supported: **5.8** and **5.9**.

    build_from_mapsrc.sh mapsrc-out/FR-Foo --engine /mnt/nvme/ut4/ue59 --platform Linux

Layering: `mapsrc.py` (export/restore/verify), extraction and the T3D parser never
import the engine.  The import legs + rebake are the engine layer; the calls whose
home moves between releases (actor subsystem, map load/save, asset library,
static-mesh library, editor world) go through **`ue_compat.py`** (`import ue_compat
as ue`; `ue.VERSION`, `ue.at_least(5, 9)`), so a version difference is fixed in one
module.  Plain reflected-property access and math types are used directly.

5.8 vs 5.9, as found by diffing the two source trees (`tools/apiscan.sh <tree>`):

| | 5.8 | 5.9 |
|---|---|---|
| embedded Python | 3.11 | 3.13 (legs parse clean under 3.14 with warnings as errors) |
| editor API used by the legs (~75 declarations) | - | identical, no new deprecations |
| T3D `MAP IMPORTADD`, brush import, `AVolume::PostEditImport` | yes | yes |
| `ResavePackages -buildlighting`, `UnrealLightmass` program | yes | yes |
| cook `-OutputDir`, `[CookSettings] MemoryMaxUsedPhysical` | yes | yes |
| loose (non-IoStore) cook | project config `bUseIoStore=False`; `-noiostore` is not parsed by either | same |

Runtime verification of 5.9 is recorded in `VERIFY-5.9.md`.

## Host configuration (`mapport_env.sh`)

Every script sources `mapport_env.sh`; nothing else names a host path.  Export to
move hosts: `MAPPORT_UE` (engine+project), `MAPPORT_CONTENT` (uncooked content
tree), `MAPPORT_UEHOME`, `MAPPORT_DATA` (volume holding work/recovered/archive),
`MAPPORT_WORK`, `MAPPORT_RECOVERED`, `MAPPORT_PAKS`, `MAPPORT_EDITOR_IMAGE`
(`docker build -t ut4-mapport-editor -f docker/Dockerfile.editor docker`),
`MAPPORT_MEM`/`MAPPORT_CPUS` (container caps), `MAPPORT_MIN_AVAIL_MB` (wait for
this much free RAM before each editor launch).  Run `install_workdir.sh` after
every pull: the batch executes the legs from `$MAPPORT_WORK`, not the checkout.
Containers run with `--memory`, `--memory-swap` and `--oom-score-adj 1000`, so on
a host shared with VMs the editor is the OOM victim; a leg killed that way
(exit 143, no done marker) is retried once after memory recovers.  Containers have
**no network** (`MAPPORT_DOCKER_NET`): nothing needs one, and with a network a crashing
editor uploads its crash report to Epic.

### Shared derived data cache (`MAPPORT_DDC`)

Set `MAPPORT_DDC=/mnt/ut4-ddc` in `mapport_host.env` and every editor container reuses the LAN-shared
UE DDC (hosted on host-b, NFS-mounted on the other Linux build hosts), so textures, meshes, shaders and
lightmap-prep data are derived once for all hosts.  `mapport_env.sh` adds the bind mount and puts
`-DDC=<graph> -SharedDataCachePath=<dir>` on the editor command line (`MAPPORT_EDITOR_ARGS`; `rebake.sh` passes
`MAPPORT_DDC_ARGS`).  It is used only when the share is mounted (marker file `.ut4-ddc`); otherwise the local DDC
is used and nothing fails.  UE on Linux ignores the `UE-SharedDataCachePath` env var, hence the command line.
Keys include engine version and platform, so 5.8 and 5.9 entries coexist.  The local Zen cache stays the first tier.
Setup, outage behaviour and cleanup: see `ut4-hub/ut4-install` `docs/shared-ddc.md`.

---

## Known gotchas (hard-won)

- **CLIENT PAK NAMING RULE (all platforms).** `UUTGameEngine::CheckVersionOfPakFile`
  validates every `Content/Paks` pak not named `UnrealTournament-*`/`Engine-*` by chopping
  the basename at its **last dash** and comparing `<dashless>-version.txt` to the network
  version. A pak with **no dash** never reaches the "no version file → accept" branch and is
  **rejected** ("Could Not Load Custom Content"). Every shipped pak name MUST contain a dash;
  keep a trailing `_P.pak` for patch-override priority. That is why the collision patch is
  `UT4CollisionFixes-Mac_P.pak`, **not** `UT4CollisionFixes_P.pak`.
- **PAK ORDER LAW.** A map pak can never override a base-pak asset; only a `*_P.pak` patch pak
  can (order 103 beats base 4). Fixing a broken **base-pak** asset (e.g. the prim-less
  `SM_SecurityDoor` door panel, or 0-prim stair meshes) requires a `_P` pak, not the map pak.
- **Collision is SWEEP vs SIMPLE, and commandlet physics is DEAD.** Pawns move by capsule
  **sweep** against **simple** collision. Base-pak meshes cooked with a `BodySetup` but no
  `AggGeom`/trace flag (many Temple stairs, `SM_SecurityDoor`) have **zero** sweep collision →
  pawns pass through / fall into sealed space. Line traces hit **complex** render geo and give
  false PASSes. And a `-nullrhi` commandlet has no live physics (traces return nothing) — all
  collision QA MUST run under the **ticking editor** (`run_editor_mainloop.sh`,
  `MAPPORT_MAINLOOP=1`). Verify by **player-capsule walk-sim**, never bots (bots don't
  traverse like players). Never trust editor traces for client collision — stock pkgs in the
  base pak are excluded from the map pak, so editor-tree mutations never reach the client.
- **`-nullrhi` CRASHES at load** on some maps (Horus: `AUTBlitzDeliveryPoint::SpawnDefenseEffect`
  null PSC template). Use **`-RenderOffscreen`** for headless runs that must reach gameplay.
- **The cooker refuses ALL `/Game/Maps/**` packages** ("Unable to find package"). Relocate
  map-package assets (screenshots, stray meshes) into `/Game/RecoveredMaps/` — a registry-cache
  purge does not fix it.
- **BodySetup / KConvexElem resolve-by-index & script exposure.** `KConvexElem.VertexData` isn't
  script-exposed; import hulls via `import_text("(VertexData=((X=..),..))")`. Sweeps report the
  probe **center** — subtract the radius/half-height. Start sweeps just above the *seen* floor
  (starting above ceiling geo = instant initial-overlap garbage). Editor actor **names**
  renumber when legs respawn actors — map name→label fresh each run.
- **Texture-pool sizing / NaN bounds.** Sanitize non-finite vertices in every mesh-build leg
  (degenerate verts → NaN in derived Lumen card / distance-field data). Watch `LogStaticMesh`
  NaN / `LogMaterial` / `LogStreaming` startup lines as standing per-map verification.
- **Dead content symlink.** Bind-mount the real `Content` tree over the dead `/Volumes/UE58Mac`
  symlink inside the cook Docker image; enable `PythonScriptPlugin` in the uproject.
- **`UnrealPak` refuses to overwrite** an existing pak — `rm` it first.
- **Verify uncooked** via the engine AssetRegistry (`is_cooked=False`); the raw byte-parser
  mis-models the UE5.8 `-9` package summary.

---

## Bakes

Reconstruction **outputs** are stored under `bakes/<Map>/` via **git-LFS**
(`*.umap`, `*.uasset`, `*.pak`). The first is `bakes/FR-Horus_WIP03/`:
the uncooked UE5.8 umap + its BSP/collision/landscape/BlockingVols meshes + `CollFix/`
(base-pak 0-prim meshes re-cooked with collision) + the sand MI + `deps.json` /
`SHA256SUMS` / `PASS` / `unresolved-refs.txt` provenance, plus the global collision patch
pak `UT4CollisionFixes-Mac_P.pak` (fixes prim-less stock stair/door meshes for **all** FR
maps, not just this one). Future batch bakes follow the same `bakes/<Map>/` layout.

---

## Self-audit (completeness guarantee)

Every conversion ends with a per-map **SELF-AUDIT** so the tool - not a
playtester - proves nothing was silently lost:

- `[15.7]` `audit/dumper` **census mode**: enumerates every package inside the
  community pak (exports + imports) and BFS-walks every external reference
  through the archived **original 4.15 base pak** - the full reference graph
  the original map could draw from, both map-pak side and base side.
- `[15.8]` **`self_audit.py`** (`audit_census.py` + `class_registry.json`):
  classifies every original **actor** (UNHANDLED class = hard fail), every
  **map-pak asset** (recovered / tree / closure / known-gap / MISSING = hard)
  and every **base reference** (shipped-base / closure / substituted /
  MISSING-BASE = hard), then folds in the material-visibility, lighting,
  geometry (NaN / landscape / BSP), pre-game-camera, collision-gate and
  deps/pak-shadow detectors. Output: `<MAP>-selfaudit.{json,txt}`,
  `<MAP>-accounting.json`, and `<MAP>-heal-plan.json` (deterministic fixes
  for `apply_heal_plan.py`). Verdict `PASS | PASS-WITH-GAPS | FAIL`.

Standalone re-run on an already-converted map (offline, no editor):

    python3 self_audit.py <MapName> --workdir /path/to/data/work-mapport

The audit dumper is a **separate build** under `audit/dumper` (clone of
`dumper/` + census mode) so it never races the batch pipeline `dotnet run`
rebuild of the main dumper. `run_batch.sh` records the audit verdict per map;
`DONE_FIXED` additionally requires the whole conversion to exit 0.
