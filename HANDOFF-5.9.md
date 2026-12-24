# UE 5.9 batch: operator hand-off

How to run what is running. History, numbers and root causes are in `VERIFY-5.9.md`.
Branch `fidelity-v4`. State as of 2026-12-24 ~07:10 local.

## Running now: do not disturb

| Where | What | Process |
|---|---|---|
| picknode-03 (`pick@192.168.69.3`) | 2 build workers | `bash ut4-map-converter/batch59_worker.sh 1\|2 ...` |
| picknode-02 (`pick@192.168.69.2`) | client-check loop | `bash batch59_check.sh ...` in `/mnt/nvme/ut4/mapport/batch59check` |
| this Mac | the coordinator's publish loop (not mine) | runs `publish_ready.sh` and `batch59_mac.sh` every 30 min |

- Do not `docker stop`/`rm` containers named `ut4-*-w1`, `ut4-*-w2` on node3: that kills a map mid-build.
- Do not edit files under node3 `$MAPPORT_CONTENT/RecoveredMaps/` or `Content/58/` by hand while a worker
  is on that map. `Content/58/` holds the SHIPPED authors' built data for CTF-EyeofRa58 and FR-Fort5.
- node2 is the release agent's host: only the check loop and `ut4view`/`ut4test` runs belong there.
- node3's engine tree `/mnt/nvme/ut4/ue59` is read-only for us; writes go to the overlay/scratch mounts in
  `MAPPORT_DOCKER_EXTRA` (`/mnt/nvme/ut4/mapport/ue59-scratch/`).
- nixtop: not used (no 5.9 editor tree there). node1: no editor work (RAM).

## Batch on node3

Base dir `/mnt/nvme/ut4/mapport` (`$MAPPORT_DATA`). Always `. ./mapport_host.env` first; it sets the engine
tree, content tree, 24 GB container cap, shared DDC, and the Linux base-pak list.

| Thing | Path |
|---|---|
| repo clone | `ut4-map-converter/` (pull here) |
| work dir (legs run from here) | `work-mapport/` — after a pull, install a changed leg by RENAME: `scp x work-mapport/x.new && mv work-mapport/x.new work-mapport/x`. Never `cp` over a `.sh` there while workers run: bash reads a running script from the file, and an in-place overwrite killed FR-8-Ball-v02's rebake mid-run |
| map sources | `mapsrc-out/<Map>/` (123 FR maps), `mapsrc-src/<Map>/` (real sources) |
| batch dir `$B` | `work-mapport/batch59/` |
| map list (order of work) | `$B/list.txt` |
| claims | `$B/claims/<Map>/` (exists = taken or done; `owner`, `buildwarn`, `fatal` inside) |
| build results | `$B/results.tsv` (map, worker, convert rc, lighting, cook, pak, MB, secs) |
| per-map build log | `$B/logs/<Map>.log`; leg logs `work-mapport/<Map>_*.log|txt`; bake status `work-mapport/<Map>_rebake.status` |
| check queue | `$B/checkq/<Map>` (empty file = waiting for the client check) |
| outputs | `recovered/<Map>/paks/`, `recovered/<Map>/viewpoints.json`, `recovered/<Map>/cooked/<Plat>/` (kept cook for repacks) |
| ready records | `work-mapport/ready/<Map>.json` |

**Start workers** (two fit: 12 cores, 61 GB):

    cd /mnt/nvme/ut4/mapport && . ./mapport_host.env && rm -f BATCH_STOP
    for w in 1 2; do (MAPPORT_RECORD_HOST=pick@192.168.69.3 nohup bash ut4-map-converter/batch59_worker.sh $w \
      $PWD/work-mapport/batch59/list.txt $PWD/mapsrc-out >> work-mapport/batch59/worker$w.out 2>&1 < /dev/null &); sleep 20; done

**Stop:** `touch /mnt/nvme/ut4/mapport/BATCH_STOP` (each worker finishes its current map, 30-60 min).
`restart_workers.sh` there does stop-wait-start in one go. When matching processes with `pgrep`/`pkill -f`
over ssh, use a bracket (`batch59_worke[r]`): a plain pattern matches your own ssh command and kills it.

**Requeue a map:** `rm -rf $B/claims/<Map>` and `echo <Map> >> $B/list.txt`. Workers read the list top to
bottom once; a line appended before they reach the end is picked up. A restarted worker starts from the top
and takes any unclaimed map.

**Worker ids / containers / bake lock.** `MAPPORT_WORKER_ID` suffixes every container name (`-w1`, `-w2`);
use `9` or `8` for manual runs so they never collide. Caps: `--memory 24g --memory-swap 24g`, `--network none`
except the bake leg (docker bridge, DNS off). Lightmass runs take turns through
`MAPPORT_BAKE_LOCK=$B/bake.lock` (flock); set the same variable in manual bakes. `rebake.sh` also names its
containers per map.

**Throughput:** 35-55 min per map per worker; convert ~25-45, bake 2-6, cook 2-3.

## Client check on node2

Dir `/mnt/nvme/ut4/mapport/batch59check/` (script copy, `ut4view.sh`, `view_report.py`, `analyze.py`).

    cd /mnt/nvme/ut4/mapport/batch59check && rm -f CHECK_STOP
    nohup bash batch59_check.sh pick@192.168.69.3 /mnt/nvme/ut4/mapport \
      /mnt/nvme/ut4/ue59/UnrealTournament/Saved/StagedBuilds/Linux /mnt/nvme/ut4/mapport/verify59/previews >> check.out 2>&1 &

- Stop: `touch CHECK_STOP`. Results: `results.tsv` (verdict, loaded, missing, unbuilt, dark max, dark mean,
  status). Per map: `<Map>/view/v1/<Map>/report.html`, `contact.png`, `index.json`, `stdout.log`.
- It runs maps by FULL path (`/Game/RecoveredMaps/<Map>`); short names need the client build that scans that path.
- To re-check a map: `touch` its file in node3 `$B/checkq/`.
- To accept a map that is dark as authored (reviewed; bypasses only the dark rule): write the reason into node3
  `$B/claims/<Map>/acceptdark`, then re-check. The record becomes ready with `accepted_dark` and the reason is
  published (`ready_record.py --accept-dark "<reason>"` is what the checker calls).
- Updating the script: copy the new one in and restart the loop (it reads the file once).
- Rule it applies: **ready** = loaded, 0 missing packages, 0 unbuilt light interactions, ut4view PASS, in-map shots only
  (overview and spectator cameras excluded): mean near-black share ≤ 10 %, at most one shot > 40 %, none > 60 % (`DARK_MAX_SHOT`, `DARK_MEAN`), no build-time finding. **pending** = loaded
  and complete but WARN, too dark, or a `PREP-CHECK FAIL`. **failed** = anything else.
- Manual one-off views: `verify59/viewone.sh <dir> <Map>` (env `STEMX=` for plain-stem paks, `RUNID=`), and
  `verify59/harness/clientview.sh` + `ut4test.sh` (`UT4TEST_MAPURL=/Game/RecoveredMaps/<Map>`) for a bot match.

## Records and publishing

`ready_record.py <Map> --mapsrc <dir> --host pick@192.168.69.3 [flags]` rewrites `ready/<Map>.json` from what
is on disk (paks in `recovered/<Map>/paks/`, statuses, mapsrc bundle).

| Status | Meaning | Flag |
|---|---|---|
| ready | publish it | (none) |
| pending | built, held for a check or a decision; shown as pending on the site | `--hold "<reason>"` |
| failed | a real failure | `--fail "<reason>"` |

Other flags: `--checked linux[,mac,win]` (platforms run in a client; unchecked ones publish as "not
client-tested"), `--origin mapsrc|upgrade-5.8|uncooked-source`, `--pak <path> --base-sha <sha>` (a pak cooked
elsewhere), `--suffix`. Rerunning it replaces hand-added notes in the record.

- **Pak stems:** reconstructions from cooked paks are `<Map>-Recovered-<Plat>NoEditor.pak`; maps built from the
  author's real source use the plain stem (`MAPPORT_PAK_PLAIN=1` in `rebake.sh` / `mac_cook_pak.sh`).
- **Base-list rule:** a pak is cut against the target client's base-pak file list and records its sha256
  (`base_sha256`; Mac/Windows paks carry a `<pak>.base_sha256` sidecar). `publish_ready.sh` refuses a pak whose
  hash differs from `basepak-<plat>.txt` on `client-<plat>-59-nightly`. When a base list changes: put the new
  list at `MAPPORT_BASEPAK_LIST`, then `MAPPORT_REBAKE_STEPS=pak bash rebake.sh <Map> Linux` (no recook, as long
  as the new list contains `MAPPORT_BASEPAK_FLOOR`), then rerun `ready_record.py`.
- **Hand-off for Windows/Mac:** `stage_handoff.sh <Map> /mnt/ut4-ddc/handoff` (the worker does this for every
  map that builds) writes `handoff/<Map>/{Content/,closure.txt,README.txt,SHA256SUMS,STAGED}` on the share. The
  Windows VM's poller cooks from it and writes `handoff/<Map>/win64/` + `DONE`; the coordinator publishes those
  only for maps whose record is not pending/failed. Record status is the gate, not the STAGED marker.
- **Mac:** `batch59_mac.sh pick@192.168.69.3 /mnt/nvme/ut4/mapport ~/mnt/ut4-ddc/handoff <basepak-mac.txt>`
  (run by the coordinator's loop). For each ready record without a Mac pak it cooks via `mac_cook_pak.sh`,
  copies pak + sidecar to node3 `recovered/<Map>/paks/` and reruns `ready_record.py`. It refuses to cook while
  another cook runs and retries next pass. Log `$MAC_SCRATCH/batch59_mac.tsv`. Never yet run end to end.
- **Publisher:** `publish_ready.sh [--dry-run] pick@192.168.69.3:/mnt/nvme/ut4/mapport/work-mapport/ready`
  (coordinator runs it; needs `UT4_INSTALL`, `MAPSRC_REPO`). Bundle refs must be
  `ghcr.io/ut4-hub/mapsrc:<tag>-v1`. I do not publish, merge or drain; the coordinator does.

## Lightmass calibration: done, no change (2026-12-24)

Result: the 5.9 bake matches the reference, so `rebake_prep.py` sets no Lightmass boost. Evidence (node2
`verify59/cal/`, rows from `calview.sh`, which runs ut4view with auto exposure and with `ShowFlag.EyeAdaptation 0`):

| DM-Deadfall, fixed exposure, mean luma per shot | |
|---|---|
| release pak | 24 89 25 16 25 13 42 29 17 |
| 5.9 rebake of a scratch copy, as is | 24 88 25 16 25 13 42 29 17 |
| same with `diffuse_boost=2` | 29 100 29 18 28 15 48 32 19 |

- The stock maps' built data in the content tree was rebaked on 5.8 (2026-07-21); 5.8 and 5.9 Lightmass agree.
  The untouched 4.15 originals carry no usable lighting on 5.9 (release DM-Underland: 2638 primitives with unbuilt
  interactions, DM-DeckTest: 70), so no Epic-lit reference can be rendered in this client.
- CTF-EyeofRa58's author data is a 5.8 bake with 273 unbuilt primitives in the client: not a bake reference.
- FR-Aquarium: exposure is fixed (EV100 0, +1) because its PPVs have no exposure overrides and the project sets
  `r.DefaultFeature.AutoExposure=False` (as 4.15 did). Sunlit floor 0.233 nit = 4.5 lux sun on albedo ~0.23:
  the direct bake is physically right. No defect found; the map is dark at that exposure.
- To repeat on another map: node3 `work-mapport/oracle/cal/` (`cal_setup.sh <Map> </Game/dir>` makes
  `CTRL-<Map>` with the stock built data detached, `cal_run.sh <Map> <tag> [name=value]` bakes it from its pristine
  copy with one changed WorldSettings Lightmass value, `cal_lights.py` lists a map's lights). A stock bake holds
  the batch bake lock: use small maps (Deadfall 2 min; CTF-Face > 60 min under load).
- `VisualizeHDR` (`CAL_FIXCMD="60:ShowFlag.VisualizeHDR 1" calview.sh ...`) prints exposure, and luminance at the
  screen centre, into the shot.

## Manual reruns of one batch map

node3 `work-mapport/oracle/cal/finish_map2.sh <Map> <rebake steps>` (copies of these helpers: `tools/batch59/`) reruns rebake steps for a map and then does what
the worker does (pending record, hand-off re-stage, buildwarn, check queue). Env: `FINISH_ID` (worker id, default 7),
`FINISH_NAV=1` (rebuild nav, as the worker does), `FINISH_NOQ=1` (no check queue), `FINISH_MAPSRC`/`FINISH_ORIGIN`/
`FINISH_HOLD` for found sources (`mapsrc-src/<Map>`, `uncooked-source`). `go_ppv.sh <Map>` clears the exposure pin on an
already built map and repacks (cook, pak; no bake lock needed). Run one such job per worker id at a time.

Findings of 2026-12-24 that changed defaults (all in `rebake_prep.py` unless noted):
- **Importance volume:** 20 of 124 maps have none in their source. The fitted fallback never reached Lightmass (T3D brush
  without bounds); it is now a spawned, scaled volume around the game actors, and `rebake.sh` prints
  `Scene radius .., Importance bounds radius ..` and `BAKE-CHECK FAIL` when Lightmass still reports none.
- **Sky dome:** a backdrop-sized unlit mesh enclosing the map no longer casts static shadows.
- **Exposure pin:** 30 of 124 maps have no source PostProcessVolume; the converter's `PPV_Restored` kept
  restore_sky's pin (bias -1.5, min 0.35, max 1.0) and showed them 1.5 stops dark. Prep clears it for such maps.
- **Zero normals:** vertices that only touch zero-area triangles do not count (`ue_compat.zero_normal_fraction`).
- **Relocation** (`relocate_maplocal.py`): the map-local folders are scanned into the asset registry first.
- **Checker:** dark rule on in-map shots only (mean > 0.10, or two shots > 0.40, or one > 0.60); void-only WARN counts
  as PASS; one retry for a client startup crash or shots taken before the first teleport; `acceptdark`.

## State at 2026-12-24 18:35Z (read this first)

Second operator shift. The table of queues in the next section still applies; changes since then:

- **Finished:** `go_reloc` (FR-8-Ball-v02: 15 missing -> 1), `go_mass` item FR-AlphainSpain (pending 0.52/0.14, unchanged by the mesh
  rebake). `go_mass` continues with FR-Blackstone-UC, FR-Ashes01, FR-BrokenStreet, FR-Aycombohon; `go_mass2` waits for it.
- **Mine, running:** `go_castle2.sh` (id 6): CTF-Castle `prep,bake,nav,closure,cook,pak` with the plain pak stem, log
  `$O/finish_CTF-Castle.log`, stop by killing its `finish_map3.sh` PID. Ad-hoc editor runs use worker id 4 and write to
  `work-mapport/takeover/` (probes `liv_probe.py`, `spawn_probe.py`, copies of `cal_lights.py`).
- **w8 list:** FR-andAction (running, converted before the screenshot fix), FR-Basilica-v2, then FR-8-Ball-v02 (appended for a
  re-convert). FR-andAction needs one more re-convert after this one: `rm -rf $B/claims/FR-andAction; echo FR-andAction >> $B/list_w8.txt`
  once w8 has finished it.
- **node2 helpers** (`verify59/`): `standone.sh <dir> <Map>` logs the pawn pose 8 times before ut4view turns gravity off (its
  verdict is not valid: the extra BugIt lines shift the analyzer's pairing; use it for the pose lines only);
  `viewx.sh <dir> <Map>` is viewone with `X="frame:cmd,..."` extra console commands and prints per-shot dark share.
  Do not wait with `pgrep -f "viewx.s[h]"` inside a `bash -c` whose text also names `viewx.sh`: it matches itself.

Proven this shift:
- **Collision cvar:** DM-Mik14b and DM-OrbitalDebris recooks: the pawn stands at a start under gravity (same pose in 4 samples
  over 10 s). The probe only runs with a bake step; these recooks had none.
- **Relocation:** FR-8-Ball-v02 15 -> 1 missing. The last one is the level summary screenshot: `import_gameplay.py` compared
  `/Game/Maps/` case-sensitively; fixed (eb99472). Proof pending on FR-Basilica-v2 (w8) and the FR-8-Ball-v02 re-convert.
- **"Importance bounds radius 0.0" is not a defect.** `FStaticLightingSystem::GetImportanceBounds` zeroes the reported radius
  when the volume's sphere is larger than the scene's (CTF-Castle 14177 > 10933, DM-Mik14b 10462 > 7348) or centred outside
  it. The volumes are intact after load (`liv_probe.py`). Prep now logs `LIV-BOUNDS radius=`, and rebake fails the bake check
  only when the volume is not larger than the scene (be421a2). `MAPPORT_LIV_REPLACE` is not needed. Proof: `go_castle2`.
- **FR-Blackstone `FINISH FAILED rc=0`:** `recovered/FR-Blackstone/viewpoints.json` was missing (only `build_from_mapsrc.sh`
  writes it). Generated with `viewpoints.py`; record refreshed.
- **Author-source pak stem:** CTF-Castle, DM-Mik14b, DM-OrbitalDebris, DM-EKPlayground were packed as `-Recovered-`. Repack with
  `MAPPORT_PAK_PLAIN=1 MAPPORT_REBAKE_STEPS=pak bash rebake.sh <Map> Linux` (rebake removes the other stem), view with
  `STEMX= viewone.sh`. Done: DM-OrbitalDebris; CTF-Castle through `go_castle2` (`finish_map3.sh` = `tools/batch59/finish_map2.sh`
  with `FINISH_PLAIN=1`). To do: DM-Mik14b, DM-EKPlayground.
- **Checker pattern on the found sources is the authors' own:** their brush polys name `/Engine/EngineMaterials/WorldGridMaterial`
  (or none); the cooked maps import only that; no material fallback lines in the client log.

Dark maps:
- **FR-CastleRush = client defect, hotfix in progress (coordinator).** A Stationary captured-scene SkyLight is black after level
  load in the 5.9 client. Same pak: dark 0.63/0.36 -> 0.00 in all shots after `r.SkylightRecapture` at frame 150 or 600; no
  effect at frame 10. Record: pending "awaiting client skylight-recapture hotfix". Re-check when the coordinator says the new
  client is on nightly (`touch $B/checkq/FR-CastleRush`). Do not bake cubemaps into maps.
- **Not that case** (recapture changes nothing): FR-AlphainSpain 0.52/0.14 (one dark spawn room; pending under the normal rule,
  no accept-dark, coordinator's decision), FR-Ashes01 0.55/0.17 (black sky: its sky is SM_SkyCloud_01 with the map's own
  material /Game/tidu/volcano/M_SkyCloud_02; look after its `go_mass` rebake), FR-Canyon_MMT 0.99 (cubemap skylight).
- **Author-UV restore:** FR-AlphainSpain restored 8 meshes (1 failed) and came out exactly as with the generated unwrap
  (0.52/0.14): no verdict yet. Next data: FR-Ashes01, FR-BrokenStreet from `go_mass`.

FR-BrokenStreet: the source has the 5 blue starts 60 uu above the BSP floor (floor Z=40 in the cooked model, starts Z=100;
92 on other maps), so the capsule is 32 uu in the floor and the 5.9 client refuses the spawn. `snap_gameplay_actors.py` now
lifts such starts (navmesh floor + 92; cab6e09) and has been run on the map (10 starts lifted, backup
`work-mapport/takeover/FR-BrokenStreet.umap.before-lift`); `go_mass` rebakes and re-checks it. Proof = no
`SpawnActor failed because of collision` in its next check.

## State at hand-off 2026-12-24 18:00Z (previous operator)

Ready: FR-Blackstone-UC, FR-Avast, FR-Aquarium, FR-Aycombohon, FR-AlphainSpain (ready record from before its mesh
rebake; it is being re-judged without accept-dark). Publishing is the coordinator's loop.

Running at hand-off (leave them running; all on node3 unless noted, base dir `/mnt/nvme/ut4/mapport`, `B=work-mapport/batch59`,
`O=work-mapport/oracle/cal`):

| Queue | What | See progress | Stop |
|---|---|---|---|
| batch workers 1, 2 | `batch59_worker.sh 1|2` over `$B/list.txt` | `tail $B/results.tsv`; per map `$B/logs/<Map>.log`; `ls $B/claims` | `touch BATCH_STOP` (each finishes its map) |
| worker 8 | `batch59_worker.sh 8` over `$B/list_w8.txt` (FR-andAction, FR-Basilica-v2 rebuilds) | same files; `$B/worker8.out` | same `BATCH_STOP` |
| `go_mass.sh` (worker id 9) | mesh rebakes, in order: FR-Canyon_MMT (done), FR-AlphainSpain (running), FR-Blackstone-UC, FR-Ashes01, FR-BrokenStreet, FR-Aycombohon | `$O/finish_<Map>.log` (ends `FINISH OK|FAILED`); `$O/go_mass.status` appears at the end | `kill $(pgrep -f "go_mas[s].sh")`; the map in progress finishes unless you also kill its `finish_map2.sh` PID |
| `go_mass2.sh` (id 9) | waits for `go_mass.sh`, then FR-CanyonWIP4 mesh rebake | `$O/finish_FR-CanyonWIP4.log` | `kill $(pgrep -f "go_mass[2].sh")` |
| `go_reloc.sh` (id 5) | FR-8-Ball-v02 from the lights step (relocation proof) | `$O/finish_FR-8-Ball-v02.log`; `work-mapport/FR-8-Ball-v02_reloc2.txt` should show `repointed: ... override=N` with N > 0; then the check result | kill its `finish_map2.sh` PID |
| check loop (node2) | `batch59_check.sh` in `/mnt/nvme/ut4/mapport/batch59check` | `tail results.tsv`, `check.out` | `touch CHECK_STOP` |

Finished manual queues: `go_liv`, `go_liv2` (found sources, importance volume), `go_bsp` (collision recooks of DM-Mik14b,
DM-OrbitalDebris; real-source FR-Blackstone ended `FINISH FAILED rc=0`, not looked at), `go_castle` (CTF-Castle with
`MAPPORT_LIV_REPLACE=1`: STILL `Importance bounds radius 0.0` and `BAKE-CHECK FAIL`; the
replacement did run (prep: "replaced by a spawned box center=[960, -20, 80] half=[13000, 4000, 4000]"), so on this
real-BSP map even a spawned volume reaches Lightmass without bounds, unlike on the reconstructed maps (FR-Avast);
cause open, check DM-Mik14b's second pass for the same; Castle's BSP probe is OK).  Each `finish_map2.sh` run takes the
shared bake lock only for Lightmass; a stopped run leaves the map's record as it was before (pending "built; awaiting the
client check" is written only on success).  Killing by pattern over ssh: use bracket patterns as above, or PIDs.
Found sources (CTF-Castle, DM-Mik14b, DM-EKPlayground, DM-OrbitalDebris) are NOT in the check loop: view them by hand
(`verify59/viewone.sh`) and write their records with `--origin uncooked-source --mapsrc mapsrc-src/<Map>`.

Not proven yet:
- **Author-UV restore** (`mesh_uv_restore.py`): runs and restores (Canyon_MMT 27 of 28 meshes, prep kept 29 authored
  channels, wrapping warnings 40 -> 0), but no map has yet gone from dark to lit WITH it; FR-Aquarium's proof used the
  generated unwrap. Watch the next mesh rebakes (AlphainSpain, Ashes01, BrokenStreet). If a map comes out worse than
  with the generated unwrap, remove `work-mapport/mesh_uv_restore.py` (rebake.sh skips the leg when the file is absent).
- **Relocation**: three fixes in (disk listing, registry scan, rerun after the faithful restore); FR-8-Ball-v02 still
  had 15 missing before the third. Its `go_reloc` run is the proof.
- **Collision cvar + probe**: installed, first real-BSP maps through it are the `go_bsp` recooks; none client-checked.
- **Known-gap allowlist** in the checker: no map has been through it yet (FR-CanyonWIP4 will be).

Pending with an unknown cause:
- **FR-Canyon_MMT** 0.99 / 0.59 after the mesh repair (unchanged look: dusk canyon, black cave rooms). Source: sun 3.0,
  one sky light, PPV with fixed exposure min=max=1.2. One mesh (S_Keyhole_Deco_Sign_NoCross) still has zero normals
  from that run (fixed in prep since). Not investigated further.
- **FR-CastleRush** 0.63 / 0.36: no own-path meshes, no source PPV (pin cleared), no source importance volume (fitted).
  Not looked at.

## Open items

- **BSP collision engine fix (for 5.9.1).** Every BSP body setup that `UModelComponent::InvalidateCollisionData()`
  touches (a lighting build rebuilds BSP) gets the same `BodySetupGuid`, and `UModelComponent` has no mesh id, so a
  level's BSP components share one physics DDC key; at 16384+ BSP vertices they all load the first component's
  collision (players fall through: DM-DeckTest, DM-Mik14b, DM-OrbitalDebris, real-source FR-Blackstone). Workaround
  in place: `mapport_env.sh` adds `-ini:Engine:[ConsoleVariables]:p.BodySetupSkipDDCThreshold=2000000000` to every
  editor/bake/cook leg, and `bsp_collision_probe.py` runs after each bake (`BSP-PROBE OK|FAIL|NA ...`; FAIL writes
  `BAKE-CHECK FAIL` -> pending). The patch is `tools/batch59/bsp-bodysetup-guid.patch` (-p1 against the 5.9 tree,
  only `ModelComponent.cpp`, dry-run applies, NOT compiled, NOT tested). Test plan after an editor rebuild: bake
  DM-DeckTest against the shared DDC WITHOUT the cvar, run the probe, expect `OK starts=13/13 grid=576/576 dup=0`.
  Maps already carrying the shared GUID keep it until their BSP is rebuilt, so keep the cvar until they are rebaked.
  Purging the shared DDC does not help.
- **Other constant mesh ids (not checked).** `USkeletalMesh` returns a constant mesh id; whether any other collision
  provider shares a physics DDC key the same way was not looked at.
- **Own-path meshes, importer.** `import_recovered.build_mesh` still writes one UV channel and no lightmap settings;
  `mesh_uv_restore.py` (rebake prep step) repairs the assets afterwards from the bundle's mesh JSON, and prep rebuilds
  their normals. Moving that into the importer would save the second pass.
- **FR-BrokenStreet**: pending, players cannot spawn at the team starts (client log: `SpawnActor failed because of
  collision at the spawn location` for UTTeamPlayerStart8; the starts are at the dumped positions, so something
  solid fills the spawn rooms). Symptom in a check: the first shots stay on the spectator camera ("camera ended N uu
  from the requested pose") even on the longer-warm-up retry. Only this map so far; `grep -c "SpawnActor failed
  because of collision" <Map>/view/v1/<Map>/stdout.log` on node2 finds others.
- **FR-Ashes01**: pending. Sky renders black (its preview shows an orange dusk sky) and it is still too dark after
  the exposure pin was cleared (0.55 / 0.17). Not investigated.
- **Published before the exposure-pin fix:** FR-Avast (repacked 12-24); any other no-PPV map built before commit
  "bake prep: a map whose source has no PostProcessVolume..." needs `go_ppv.sh`.
- **Dark maps.** Not a Lightmass fault (above). The dark-share rule now counts only in-map viewpoints. Pending on
  it: FR-Aquarium, FR-Ashes01, FR-AlphainSpain, FR-Aycombohon (0.42 in one spawn room); the coordinator decides
  whether such maps publish, wait for a human look, or get exposure help.
- **Relocation fix.** `relocate_maplocal.py` reads a map-local folder from disk; FR-8-Ball-v02's rebuild relocates
  30 assets (was 0). FR-8-Ball-v02, FR-andAction and FR-Basilica-v2 (its relocation leg ran 40 s before the fix was
  installed) are rebuilt by a third worker (`batch59_worker.sh 8` on `$B/list_w8.txt`). 36 FR maps reference a
  `/Game/Maps/<folder>`.
- **FR-Avast**: client crash, not a converter fault. `AUTRecastNavMesh::UTFindNearestPoly` (UTRecastNavMesh.cpp
  ~1738, water-volume branch) queries `SharedNavQuery` without `init()`; a pickup off the navmesh inside a water
  volume crashes the client at BeginPlay. Held as pending; re-check (`touch $B/checkq/FR-Avast`) when the client
  hotfix lands.
- **Zero-normal check path untested.** No map has produced `PREP-CHECK FAIL`, so worker -> `buildwarn` ->
  checker -> pending has never fired.
- **No build-time check for black lightmaps** (not readable from script); the dark-share rule is the only guard.
- **Two workers share one content tree.** They can write the same `CollFix/` / `MatFix/` clone at once. A map
  that fails oddly should be rebuilt alone.
- **Found sources** (CTF-Castle, DM-OrbitalDebris, DM-Mik14b, DM-EKPlayground): built, lit, pending; no
  reference images. DM-Mik14b's shadow-side walls bake black on real BSP (probably the same ambient problem).
- **Real-source FR-Blackstone** (mapsrc -> T3D): a brush is rebuilt solid that should not be. Converter test map.
- **Shell lightmap resolution** is low on big shells (~62 units/texel at 1024); shadows are soft.
- **FR-Blackstone-stock** is a converter test (the stock map ships from the release); its record stays failed.
- **Mac paks** of the three published maps were never run in a Mac client.
- **Bake leg is not network-isolated** (bridge network); a loopback-only Swarm transport would fix that.
- `tools/render_uncooked.sh` (editor `-game` screenshots) and `stage_handoff.sh`/`batch59_mac.sh` end-to-end:
  written, not exercised (`stage_handoff.sh` has run for seven maps).
