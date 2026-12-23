# ut4-map-converter

Tooling that reconstructs **uncooked UE 5.9 `.umap` levels from cooked UT4 (UE4.15)
community map paks**. UT4's original uncooked map assets were lost from Epic's CDN,
so the only surviving copies of ~1,300 community maps are the shipped, cooked `.pak`
files. This pipeline treats the cooked pak as an asset database and *extracts* every
baked artifact it can (geometry, transforms, authored collision hulls, textures
including baked Substance outputs, material-instance params, light/PostProcess values,
gameplay actors), reconstructing a UE5-native (targeting UE 5.9), editable, cookable, **walkable** map.

Note: the project is moving from UE 5.8 to UE 5.9. The converter scripts accept an engine version (`MAPPORT_UE_VERSION`, 5.8 or 5.9); the maps and results described below were produced and validated against UE 5.8, the engine of the currently released clients.

Validated end-to-end on **FR-Morbias** and hardened on **FR-Horus_WIP03** (the deep-fix
proof — see `bakes/FR-Horus_WIP03/`). Runs **natively on Linux** (nixtop, 16 cores, no
Windows VM / no Wine); the final Mac cook + client verification is a separate Mac step.

> **Fidelity ceiling (honest):** compiled material *graphs* (vertex-color/blend logic),
> baked *lightmaps*, Substance procedural *params*, and custom *Blueprint logic* are
> fundamentally unrecoverable from a cooked pak. Everything else is extractable.
> Stock-heavy maps come out near-faithful; custom-material-graph / custom-BP-heavy maps
> come out as faithful approximations with stubs.

---

## Repository layout

| Path | What |
|------|------|
| `convert_map.sh` | The per-map driver. Runs every proven leg + the two QA gates, in order. Generic — nothing map-specific is required; per-map knobs are optional env vars. |
| `run_batch.sh` | Batch runner over many paks. |
| `run_editor.sh`, `run_editor_mainloop.sh` | Launch the UT5.8 editor headless in the cook Docker image. `run_editor.sh` = one-shot `-run=pythonscript` commandlet; `run_editor_mainloop.sh` = the **full ticking editor main loop** under `-nullrhi` (the only headless way to get UT's nav node graph and live physics for QA). |
| `*.py` | The pipeline legs + probes/verifiers (see below). |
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
16. **export** — umap + `SM_*` dep assets + provenance + `SHA256SUMS` → `/mnt/vms/recovered/<Map>/`.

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

    python3 self_audit.py <MapName> --workdir /mnt/vms/work-mapport

The audit dumper is a **separate build** under `audit/dumper` (clone of
`dumper/` + census mode) so it never races the batch pipeline `dotnet run`
rebuild of the main dumper. `run_batch.sh` records the audit verdict per map;
`DONE_FIXED` additionally requires the whole conversion to exit 0.
