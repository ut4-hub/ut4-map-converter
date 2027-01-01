# UE 5.9 batch: operator hand-off

How to run what is running. History, numbers and root causes are in `VERIFY-5.9.md`.
Branch `fidelity-v4`. State as of 2026-12-24 ~07:10 local.

**Neutral ids.** This file names hosts, users and paths neutrally: host-a = the batch host (queue, build workers), host-b = the client-check / phase 3 host,
host-c = the headless test / extraction host, host-d = the rootless worker host, host-e = the lent laptop; `user` is the login, `/path/to/...` a local path.
The real ids, ssh targets and paths are in `tools/batch59/local/hosts.local.env` (git-ignored; template `hosts.local.env.example`). Never write real
hosts, users, addresses or home directories in git: `tools/batch59/regress/private_scan.py` refuses them (level A and the pre-push hook). The full
original of this file is kept outside the repository by the coordinator.

## First rule for everybody, people and agents

No pkill, no killall, no kill by name or pattern, on no machine. Only `kill <PID>` of a process you started yourself, after looking at its
command line with `ps`; a container of your own by its exact name. On 2026-12-26 a stray pattern kill ended about 20 processes of the
owner on his own machine. The tests refuse such calls in our scripts (`no_kill_by_pattern`).

## Running now: do not disturb

| Where | What | Process |
|---|---|---|
| host-a (`user@host-a`) | 2 build workers | `bash ut4-map-converter/batch59_worker.sh 1\|2 ...` |
| host-b (`user@host-b`) | client-check loop | `bash batch59_check.sh ...` in `/mnt/nvme/ut4/mapport/batch59check` |
| host-b | 3 build workers (ids 22, 23, 24; `n2`, `n2b`, `n2c` in results) | `bash ut4-map-converter/batch59_worker_remote.sh <id> ...` in `/mnt/nvme/ut4/mapport-w` |
| this Mac | the coordinator's publish loop (not mine) | runs `publish_ready.sh` and `batch59_mac.sh` every 30 min |

- Do not `docker stop`/`rm` containers named `ut4-*-w1`, `ut4-*-w2` on host-a: that kills a map mid-build.
- Do not edit files under host-a `$MAPPORT_CONTENT/RecoveredMaps/` or `Content/58/` by hand while a worker
  is on that map. `Content/58/` holds the SHIPPED authors' built data for CTF-EyeofRa58 and FR-Fort5.
- host-b is the release agent's host: only the check loop and `ut4view`/`ut4test` runs belong there.
- host-a's engine tree `/mnt/nvme/ut4/ue59` is read-only for us; writes go to the overlay/scratch mounts in
  `MAPPORT_DOCKER_EXTRA` (`/mnt/nvme/ut4/mapport/ue59-scratch/`).
- host-d: not used (no 5.9 editor tree there). host-c: no editor work (RAM).

## Batch on host-a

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
    for w in 1 2; do (MAPPORT_RECORD_HOST=user@host-a nohup bash ut4-map-converter/batch59_worker.sh $w \
      $PWD/work-mapport/batch59/list.txt $PWD/mapsrc-out >> work-mapport/batch59/worker$w.out 2>&1 < /dev/null &); sleep 20; done

**Stop:** `touch /mnt/nvme/ut4/mapport/BATCH_STOP` (each worker finishes its current map, 30-60 min).
`restart_workers.sh` there does stop-wait-start in one go. Never stop a process by name or pattern
(see the rule at the top); `pgrep` is for looking only, with a bracket (`batch59_worke[r]`), or it finds your own ssh command.

**Requeue a map:** `rm -rf $B/claims/<Map>` and `echo <Map> >> $B/list.txt`. Workers read the list top to
bottom once; a line appended before they reach the end is picked up. A restarted worker starts from the top
and takes any unclaimed map.

**Worker ids / containers / bake lock.** `MAPPORT_WORKER_ID` suffixes every container name (`-w1`, `-w2`);
use `9` or `8` for manual runs so they never collide. Caps: `--memory 24g --memory-swap 24g`, `--network none`
except the bake leg (docker bridge, DNS off). Lightmass runs take turns through
`MAPPORT_BAKE_LOCK=$B/bake.lock` (flock); set the same variable in manual bakes. `rebake.sh` also names its
containers per map.

**Throughput:** 35-55 min per map per worker; convert ~25-45, bake 2-6, cook 2-3.

## Client check on host-b

Dir `/mnt/nvme/ut4/mapport/batch59check/` (script copy, `ut4view.sh`, `view_report.py`, `analyze.py`).

    cd /mnt/nvme/ut4/mapport/batch59check && rm -f CHECK_STOP
    nohup bash batch59_check.sh user@host-a /mnt/nvme/ut4/mapport \
      /mnt/nvme/ut4/ue59/UnrealTournament/Saved/StagedBuilds/Linux /mnt/nvme/ut4/mapport/verify59/previews >> check.out 2>&1 &

- Stop: `touch CHECK_STOP`. Results: `results.tsv` (verdict, loaded, missing, unbuilt, dark max, dark mean,
  status). Per map: `<Map>/view/v1/<Map>/report.html`, `contact.png`, `index.json`, `stdout.log`.
- It runs maps by FULL path (`/Game/RecoveredMaps/<Map>`); short names need the client build that scans that path.
- To re-check a map: `touch` its file in host-a `$B/checkq/`.
- To accept a map that is dark as authored (reviewed; bypasses only the dark rule): write the reason into host-a
  `$B/claims/<Map>/acceptdark`, then re-check. The record becomes ready with `accepted_dark` and the reason is
  published (`ready_record.py --accept-dark "<reason>"` is what the checker calls).
- Updating the script: copy the new one in and restart the loop (it reads the file once).
- Rule it applies: **ready** = loaded, 0 missing packages, 0 unbuilt light interactions, ut4view PASS, in-map shots only
  (overview and spectator cameras excluded): mean near-black share ≤ 10 %, at most one shot > 40 %, none > 60 % (`DARK_MAX_SHOT`, `DARK_MEAN`), no build-time finding. **pending** = loaded
  and complete but WARN, too dark, or a `PREP-CHECK FAIL`. **failed** = anything else.
- Manual one-off views: `verify59/viewone.sh <dir> <Map>` (env `STEMX=` for plain-stem paks, `RUNID=`), and
  `verify59/harness/clientview.sh` + `ut4test.sh` (`UT4TEST_MAPURL=/Game/RecoveredMaps/<Map>`) for a bot match.

## Worker on host-b

One extra build worker of the same batch. Base dir `/mnt/nvme/ut4/mapport-w` (NOT `/mnt/nvme/ut4/mapport`, which is the
check loop's): repo clone, `work-mapport/` (from `install_workdir.sh`; the rename rule applies here too), its own
`mapport_host.env`, its own content tree `Content/` (a copy of host-a's), `mapsrc-out/`, `recovered/`, `uehome/`,
`ue59-scratch/`. Claims, `results.tsv`, logs, check queue and records stay on host-a: `batch59_worker_remote.sh` claims by
`ssh host-a mkdir $B/claims/<Map>`, refreshes `mapsrc-out/<Map>` from host-a, builds locally, then copies
`recovered/<Map>/`, the build log, the leg logs/statuses (`<Map>_*.txt|log`, `_rebake.status`) to the usual host-a paths,
appends the results line (worker column `n2`), runs `ready_record.py` ON host-a, stages the hand-off locally into the same
share (`/mnt/ut4-ddc` on host-b is a bind mount of the exported directory) and creates `$B/checkq/<Map>`.

    cd /mnt/nvme/ut4/mapport-w && . ./mapport_host.env && rm -f BATCH_STOP
    nohup nice -n 10 bash ut4-map-converter/batch59_worker_remote.sh 22 user@host-a /mnt/nvme/ut4/mapport n2 \
      >> work-mapport/batch59/worker22.out 2>&1 < /dev/null &

- **Three workers run there (since 2026-12-24 22:03Z):** 22 (`n2`, 20g), 23 (`n2b`, 16g), 24 (`n2c`, 16g). Start 23/24 like 22
  with `export MAPPORT_MEM=16g` after sourcing `mapport_host.env`, their id and label, and `worker<id>.out`. They share the
  scratch mounts, `uehome`, the content tree and the bake lock, as host-a's workers do. Measured peaks per container: convert
  legs 5 to 7 GiB, bake up to 9.7 GiB (FR-City); `setup-logs/mem.log` is a 15 s sampler (`setup-logs/memsample.sh`).
- **Stop:** `touch /mnt/nvme/ut4/mapport-w/BATCH_STOP` on host-b (every host-b worker finishes its map), or `BATCH_STOP.<id>`
  (e.g. `BATCH_STOP.23`) for one worker. host-a's `BATCH_STOP` stops it too, so
  after `restart_workers.sh` on host-a start it again by hand. It reads host-a's `list.txt` once at start.
- **Logs:** host-b `work-mapport/batch59/worker22.out`, `work-mapport/batch59/logs/<Map>.log`, leg logs
  `work-mapport/<Map>_*`; copies of all of them are on host-a after the map. `owner` in the claim says `n2 ... built on host-b`.
- **Caps:** `--memory 20g --memory-swap 20g --cpus 8 --cpu-shares 256` (shares: under contention it yields to the check loop), worker id 22 (containers `ut4-*-w22`), own bake lock
  (`work-mapport/batch59/bake.lock` on host-b). Lower `MAPPORT_CPUS` in `mapport_host.env` if the check loop slows down.
- **Engine tree:** `/mnt/nvme/ut4/ue59` on host-b is shared and must not be written. `MAPPORT_UE` is a READ-ONLY bind mount
  of it (`mapport-w/ue59-ro`), with the same five scratch mounts as host-a on top (three overlays) plus two more overlays:
  `UnrealTournament/DerivedDataCache` (the editor writes virtual-texture chunks to `DerivedDataCache/VT/`; host-a has no
  scratch mount for that dir, so there they land in the engine tree) and `Engine/Plugins/Messaging/UdpMessaging`.
  None of the six mounts (bind + five overlays) survives a reboot. `mapport-w/mapport_mounts.sh` (repo:
  `tools/batch59/check_host_mapport_mounts.sh`) recreates what is missing with `sudo -n mount` (works unattended for pick on
  host-b), checks that the bind is read-only, that the Lightmass files below are visible and that the DDC share is
  mounted; `--check` only looks. The worker runs it at start and before every claim; while it fails the worker claims
  nothing and writes no record (`PREFLIGHT FAILED ...` in `worker<id>.out` every 120 s).
- **Lightmass files host-b's tree lacks** (it was copied from host-a before UnrealLightmass was built there): in
  `Engine/Binaries/Linux` `libembree4.so*`, `libtbb*.so*`, `AgentInterface.dll` (without them: `UnrealLightmass: error
  while loading shared libraries: libembree4.so.4`, LIGHTING FAILED in seconds), and
  `Engine/Plugins/Messaging/UdpMessaging/Binaries/Linux/` (`libUnrealLightmass-UdpMessaging.so`, `.modules`,
  `.uclasses`; without them Lightmass starts but never reaches the editor: `Plugin 'UdpMessaging' failed to load`, then
  `Timed out waiting for the recipient` every minute). Copies from host-a's tree are in the overlays' upper dirs
  `ue59-scratch/BinUpper/` and `ue59-scratch/UdpUpper/` and must stay there. Nothing else differs between the two trees'
  `Binaries` dirs for the editor legs (compared by name and size, 2026-12-24).
- **A map built on host-b can only be re-baked on host-b**: its editor assets (`Content/RecoveredMaps/<Map>*`) and leg inputs
  (`work-mapport/<Map>-*`) are there, host-a has only the outputs (`owner` in the claim names the host). `finish_map2.sh`
  on host-a does not work for these maps. To move a map's editor state to host-a instead: rsync host-b
  `Content/RecoveredMaps/` entries of its `work-mapport/<Map>-closure.txt` (the list `stage_handoff.sh` copies) plus
  `work-mapport/<Map>[-_]*` to the same paths on host-a, while no host-a job is on that map.
- **Rerun slot on host-b** (one job at a time, like host-a's `takeover/rerunq.sh`): append ONE shell command per line to
  `/mnt/nvme/ut4/mapport-w/work-mapport/rerun.queue`; it runs in the base dir. Log `work-mapport/rerunq.log`
  (`START` / `END rc=`), pid `work-mapport/rerunq.pid`, stop `touch work-mapport/RERUNQ_STOP` (the running job finishes).
  It runs the mount preflight before each job and leaves the job queued while that fails. Start:
  `cd /mnt/nvme/ut4/mapport-w && rm -f work-mapport/RERUNQ_STOP && (nohup nice -n 10 bash rerunq.sh >/dev/null 2>&1 </dev/null &)`
  (`rerunq.sh` = repo `tools/batch59/check_host_rerunq.sh`). Jobs:
  - `bash ut4-map-converter/tools/batch59/finish_map_remote.sh <Map> prep,bake,closure,cook,pak` = `finish_map2.sh` for
    a host-b-built map: `rebake.sh` locally (worker id 25, 16g no swap, 8 cpus, the workers' bake lock), then outputs,
    status and leg logs to host-a, pending record there, hand-off re-staged, `buildwarn`, check queue. Same `FINISH_*`
    variables (`FINISH_MAPSRC` is a path ON host-a). Log `work-mapport/rerun/finish_<Map>.log`, copied to host-a
    `$B/logs/finish_<Map>.log`. It never pushes host-b's `viewpoints.json` (host-a's copy is the edited one) and refuses a
    map that has no `Content/RecoveredMaps/<Map>.umap` on host-b.
  - `bash work-mapport/rerun/mat_upgrade.sh <Map>` / `mat_upgrade2.sh <Map>`: host-a's scripts with host-b's base dir,
    id 25 and 16g (regenerate them from host-a `takeover/mat_upgrade.sh` / repo `tools/batch59/mat_upgrade2.sh` when
    those change: only the `cd` line differs). Output `work-mapport/takeover/mat/<Map>/recovered.txt`; follow with the
    finish job.
- **Never built on host-b:** names in `/mnt/nvme/ut4/mapport-w/batch59_skip.txt` (maps that a host-a queue owns although
  they have no claim, e.g. worker 8's re-converts).
- Requeue of a host-b map works as on host-a (`rm -rf $B/claims/<Map>`, append to `list.txt`); whichever host takes it
  converts it again from mapsrc.

## Records and publishing

`ready_record.py <Map> --mapsrc <dir> --host user@host-a [flags]` rewrites `ready/<Map>.json` from what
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
- **Mac:** `batch59_mac.sh user@host-a /mnt/nvme/ut4/mapport ~/mnt/ut4-ddc/handoff <basepak-mac.txt>`
  (run by the coordinator's loop). For each ready record without a Mac pak it cooks via `mac_cook_pak.sh`,
  copies pak + sidecar to host-a `recovered/<Map>/paks/` and reruns `ready_record.py`. It refuses to cook while
  another cook runs and retries next pass. Log `$MAC_SCRATCH/batch59_mac.tsv`. Never yet run end to end.
- **Publisher:** `publish_ready.sh [--dry-run] user@host-a:/mnt/nvme/ut4/mapport/work-mapport/ready`
  (coordinator runs it; needs `UT4_INSTALL`, `MAPSRC_REPO`). Bundle refs must be
  `ghcr.io/ut4-hub/mapsrc:<tag>-v1`. I do not publish, merge or drain; the coordinator does.

## Lightmass calibration: done, no change (2026-12-24)

Result: the 5.9 bake matches the reference, so `rebake_prep.py` sets no Lightmass boost. Evidence (host-b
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
- To repeat on another map: host-a `work-mapport/oracle/cal/` (`cal_setup.sh <Map> </Game/dir>` makes
  `CTRL-<Map>` with the stock built data detached, `cal_run.sh <Map> <tag> [name=value]` bakes it from its pristine
  copy with one changed WorldSettings Lightmass value, `cal_lights.py` lists a map's lights). A stock bake holds
  the batch bake lock: use small maps (Deadfall 2 min; CTF-Face > 60 min under load).
- `VisualizeHDR` (`CAL_FIXCMD="60:ShowFlag.VisualizeHDR 1" calview.sh ...`) prints exposure, and luminance at the
  screen centre, into the shot.

## Manual reruns of one batch map

host-a `work-mapport/oracle/cal/finish_map2.sh <Map> <rebake steps>` (copies of these helpers: `tools/batch59/`) reruns rebake steps for a map and then does what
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

## Tree guard: a pre-existing file of the content tree changed (2026-12-25)

`tools/batch59/tree_guard.py` (python3, no editor) compares a host's content tree with a manifest of expected sha256
and runs in a loop on both build hosts every 30 min. It exists because a leg rewrote 89 stock meshes in place and
nothing noticed.

| | host-a | host-b |
|---|---|---|
| dir `$G` | `/mnt/nvme/ut4/mapport/work-mapport/takeover/tree_guard/` | `/mnt/nvme/ut4/mapport-w/work-mapport/tree_guard/` |
| tree | `$MAPPORT_CONTENT` | `/mnt/nvme/ut4/mapport-w/Content` |
| loop pid (restarted 01:55Z, 180 s) | 248946 (`$G/tree_guard.pid`) | 1145294 |

Files in `$G`: `tree_guard.py` (install by rename), `manifest.tsv` (path, size, mtime ns, sha256; 24737 files, 35.7 GB,
built 2026-12-25 01:41Z to 01:43Z right after the restore), `manifest.tsv.new` (files that are not guarded),
`manifest.tsv.pristine`, `manifest.tsv.known`, `tree_guard.log`, `tree_guard.pid`, `tree_guard.ALERT` (exists only while
there are alerts; the current alert lines),
`pristine_paths.txt` (the snapshot's file list), `snapshot_diff_n3.txt` / `snapshot_diff_n2.txt`.

- **What it reports.** `ALERT CHANGED <path> size a->b mtime .. sha256 x->y` and `ALERT VANISHED <path>` for a file of
  the manifest, repeated every pass until someone accepts or restores it; the pass line is `PASS ...` or `ALERT ...
  changed=N vanished=M`. `NEW <path>` (once per file, never an alert) for a file the manifest does not have: map-own
  recovered assets at their original paths. `RecoveredMaps/` is not looked at. Guarded = every file that is in host-a's
  snapshot `stock-content/` (`build --only-list pristine_paths.txt`); what was in the tree but not in the snapshot when
  the manifest was built (host-a 172 files, host-b 603) is in `manifest.tsv.new` and not tracked.
- **Cost.** A pass compares size and mtime (under a second) and hashes only files where one of them changed; a file that
  was only touched gets its manifest time updated silently. The loop runs at nice 10 / idle I/O class.
- **Run by hand:** `python3 $G/tree_guard.py check <tree> $G/manifest.tsv` (exit 1 = alerts; `--log F` appends instead of
  printing). **Stop the loop:** `touch $G/TREE_GUARD_STOP` (ends within 5 s; remove the file before starting again).
  **Start:** `rm -f $G/TREE_GUARD_STOP; (nohup python3 $G/tree_guard.py loop <tree> $G/manifest.tsv --dir $G --every 1800
  >/dev/null 2>&1 </dev/null &)`. It does not survive a reboot.
- **After a reviewed change or a restore:** `python3 $G/tree_guard.py accept <tree> $G/manifest.tsv <relative path>...`
  takes the file's current state as expected. **Rebuild the manifest** (3 min host-a, 1 min host-b): `build <tree>
  $G/manifest.tsv --only-list $G/pristine_paths.txt --force`. **Against the snapshot** (host-a): `snapshot <tree>
  $G/manifest.tsv /mnt/nvme/ut4/mapport/stock-content` (same inode = same; else hashes the snapshot file).
- **Not alerts (since 01:55Z):** `RESTORED <path>` = a changed file now has the snapshot's hash
  (`manifest.tsv.pristine`, path + sha256 of host-a's `stock-content/` for every guarded file); `KNOWN <label> <path>` = a
  changed file is on `manifest.tsv.known` (the category d lists below) or its package is named in a file matching the
  loop's `--known-glob` (`<work-mapport>/*-collision-modified.txt`, label `force_collision`). Both are logged once and the
  manifest takes the new state. Caveat: ANY edit of a file on those lists is reported as KNOWN. The loops run with
  `--every 180 --known-glob '<work-mapport>/*-collision-modified.txt'` (host-a pid 248946, host-b pid 1145294 at 01:55Z);
  go back to 1800 when the trees have been quiet for some hours.
- **What the tree looked like and what was put back (2026-12-25 01:35Z to 01:54Z).** Compared with the snapshot,
  pre-existing files differed: host-a 282, host-b 324. Classified per host (`classify_n3.tsv` / `classify_n2.tsv` in
  `$G`: category, path, tree mtime, legs whose logs name it, maps):
  | | host-a | host-b |
  |---|---|---|
  | position-only UV damage (the audit's lists), restored 01:35Z | 48 | 41 |
  | a: stock package changed by our legs since 12-24 15:00Z, restored 01:53Z | 37 | 71 |
  | b: not a stock package (map-own folders, converter-built meshes rebuilt by re-converts), left | 187 | 156 |
  | c: changed before 12-24 (DM-Underland / DM-DeckTest map + built data, 07-19), left | 4 | 4 |
  | d: stock package named in a `force_collision` list, left until the CollFix rework is in | 6 | 52 |
  All 197 restored files equal the snapshot (sha256 before / snapshot / after: host-a
  `work-mapport/takeover/usage/restore_hashes.tsv`; damaged originals in `damaged-backup/host-a` 85 files, host-b 112;
  the guard logged them as `restored=37` / `restored=71`, then PASS). "Stock package" = on
  `work-mapport/tree_stock_packages.txt` (both hosts; 23252 packages: snapshot files of the original extraction, mtime
  before 2026-07-20, or carrying an import source file; `$G/stocklist.py <snapshot> <out>`).
  Category d still holds some UV-type edits (host-b `SM_LightStand_01` + 8 named by prep logs, host-a
  `SM_Sheet_500_tesselated`). When the force_collision rework is installed on both hosts: restore d the same way
  (`usage/restore_survey.sh`, `restore_replace.sh`; host-b `restore/replace_remote.sh`), empty `manifest.tsv.known`.
- **Who wrote tree originals in place** (found through the guard's first alert, `SM_LightStand_01` on host-b at 01:41Z):
  - `mesh_uv_restore.py`: also "clean" matches (UV0 equal), not only the position-only ones. Disabled 01:46Z, back since
    02:01Z with `ue.converter_built()`: `uv-restore SKIPPED tree asset <path> ...`, `skipped_tree=N` in the `MESH-UV` line.
  - `rebake_prep.py`: its test for "ours" outside `/Game/RecoveredMaps` was zero normals, which a tree original has once
    the UV leg rebuilt it; it then unwrapped it in place and saved an `_N` clone beside it. Now also
    `ue.converter_built()`: `prep SKIPPED tree asset <path> (zero normals; ...)`, `skipped_tree=N` in the
    `recovered meshes:` line; such a mesh stays in `PREP-CHECK` as a zero-normal mesh.
  - `force_collision.py` (convert leg 11.5): sets complex-as-simple on the mesh ASSET of every StaticMeshActor without
    simple collision and saves it at its tree path (`<Map>-collision-modified.txt`). Still live (another agent is moving
    it to CollFix copies; `work-mapport/FCOLL_INPLACE` on host-a keeps the old behaviour until its proof passes).
  - `ue_compat.converter_built(pkg, asset=None)` (commit d1416c0) is the one test: under `/Game/RecoveredMaps/`, or not a
    stock package and no import source file. The stock list is needed because six stock meshes have no import data
    (SM_LiftBasic, SM_TeamDeco_BoostPad, SM_TeamDeco_WeaponShield_Cylinder, crown, SM_Blood_mesh_03,
    SM_SecurityScanner_Base). `matfix_usage.py` and `mesh_normals_inplace.py` still carry their own `owned()`.
    Follow-up, not built: map-local copy + repoint for a tree mesh that needs authored channels or normals.
  - Proof (host-a rerun slot, scratch status files `takeover/verify/`, FR-Aquarium, 02:00Z): `MESH-UV restored=0
    already_ok=41 ... skipped_tree=5`, prep `own_path_meshes=34 kept_authored=47 zero_normal_meshes_fixed=39`,
    `PREP-CHECK OK`, guard PASS changed=0. Not shown yet: a fresh restore onto a converter-built mesh under the new test.
- **OPEN, for the coordinator: one stock package path, different content in several map paks.** Almost none of the
  edited tree meshes are in the client's base-pak list (host-a 2 of 282, host-b 18 of 324), so each map pak ships its own
  copy of the edited mesh at the STOCK path. A map's lightmaps match the mesh in its own pak, but with several map paks
  mounted the client takes one pak's version of that path for every map. Maps that ship such packages (built before the
  restore; count = modified stock-path packages in the pak): host-a FR-CanyonWIP4 37, FR-Coastal 11, FR-Aquarium 10,
  FR-Ceres 9, FR-ChurchAttackA3 9, FR-AlphainSpain 8, FR-ChocolateFactory 8, FR-Canyon_MMT 8, FR-Aycombohon 3,
  FR-BrokenStreet 3, FR-Chill_V2 3, FR-8-Ball-v02 2, FR-Blackstone-UC 2, FR-CastleTest03 2, FR-Ashes01 1,
  FR-CelticCavesV14 1, FR-CaveAssault 1; host-b FR-City 40, FR-Emberstorm 16, FR-Diesel 11, FR-CWLv9d 6, FR-Crescendo 5,
  FR-DormantCoast 5 and 1 each in FR-CYA, FR-Chopse, FR-Decimatus-Beta005W, FR-Diofra, FR-Downtown-v01,
  FR-EternalCave-V5. (`python3 $G/q5.py <work-mapport> $MAPPORT_BASEPAK_LIST $G/ready_status.txt <diff list> <restore
  list>` prints the table; the counts include map-own packages that were in the tree before the snapshot.) The only
  base-pak packages among them are two weapon meshes with the collision flag (`S_Sniper_Rifle`,
  `SM_LinkBeam_Translucent`): the client serves its own copy, no lightmap is involved. Each of these maps needs one
  rebuild from the restored tree (rebake or re-convert; `closure,cook,pak` at least) so that its pak carries the stock
  bytes again.

- **Tree repair: state at 02:42Z and what the merged rebuild queue still owes.** Restored and verified equal to the
  snapshot: host-a 85 files, host-b 112 (table above). Rebuilt since the ownership-tested legs went live (02:01Z), i.e.
  baked and packed from the restored tree:
  | map | host | Lightmass UV warnings (wrapping+overlapping) before -> after | MESH-UV now | check | dark max/mean before -> after | record before -> after |
  |---|---|---|---|---|---|---|
  | FR-Aquarium | host-a | 0+166 -> 0+62 (old leg, 01:51Z) -> 0+60 | `restored=0 already_ok=41 skipped_tree=5` | PASS 02:28Z | 0.16/0.03 -> same | ready -> ready |
  | FR-City | host-b | 3+127 -> 3+71 (old leg, 01:50Z, + `mat_upgrade2`) -> 3+39 | `restored=0 already_ok=24 skipped_tree=29` | PASS 02:21Z | 0.20/0.18 -> 0.20/0.16 | ready (accept-dark) -> same |
  | FR-CelticCavesV14 | host-a | 0+2 -> 0+0 | `restored=0 already_ok=3 skipped_tree=1` | rebake still running at 02:42Z: re-check not in yet | 0.28/0.11 -> ? | ready (accept-dark) -> ? |
  | FR-CWLv9d | host-b | 2+17 -> ? | running at 02:42Z (`mat_upgrade2`: INSTANCE 1) | not in yet | 0.07/0.03 -> ? | ready -> ? |
  No hand-written note was involved (none of these maps has `claims/<Map>/note`); accept-dark came back through the
  claim file. FR-City's background buildings went from flat red/green/blue to textured night buildings with lit windows
  (`mat_upgrade2.sh` first run on host-b: TYPED 21, INSTANCE 4, INSTANCE-ON-STANDIN 14, INSTANCE-FALLBACK 0).
  Pre-rebuild paks / statuses of these four: host-a `takeover/usage/rebake-backup{,2}/<Map>/`, host-b
  `work-mapport/restore/rebake-backup{,2}/<Map>/`.
  **Still baked and packed against tree meshes that are stock again** (count = restored stock packages in the map's
  closure; all of them ship in the map pak at the stock path, so the pak holds the edited mesh until the rebuild):
  host-a-built FR-CanyonWIP4 37, FR-Coastal 11, FR-Ceres 9, FR-ChocolateFactory 8, FR-AlphainSpain 7, FR-ChurchAttackA3 6,
  FR-BrokenStreet 3, FR-Chill_V2 3, FR-8-Ball-v02 2, FR-Blackstone-UC 2, FR-Blackstone-stock 2, FR-Blackstone 2 (not in
  its pak), FR-Aycombohon 1, FR-Canyon_MMT 1 (also the authored-index defect), FR-CastleTest03 1, FR-CaveAssault 1;
  host-b-built FR-Emberstorm 13, FR-Diesel 10, FR-Crescendo 5, FR-DormantCoast 5, FR-CYA 1, FR-Chopse 1,
  FR-Decimatus-Beta005W 1, FR-Diofra 1, FR-Downtown-v01 1. (`q5.py` with the four restore lists; maps built after 01:54Z
  were converted from the restored tree.) Their queue lines: `rerun.queue.deferred-treerepair` (coordinator's reorder)
  and `rerun.queue.held-restore` (host-a Coastal, CanyonWIP4; host-b Downtown-v01, District-v5, Decimatus-Beta005W) next
  to each queue file. Expect on each: `skipped_tree=N` in the `MESH-UV` line, fewer `UV-WARNINGS overlapping=`, and the
  stock mesh lit through its own lightmap channel.
  Guard since the restore: host-a PASS every pass, only `RESTORED` lines; host-b PASS, two `KNOWN force_collision`
  (`SM_LightStand_01`, `SM_Liandri_Railing_Cap01` by FR-FFwip7's convert 01:51Z). The 37 `ALERT CHANGED` lines at
  01:54:51Z in host-a's log are the restore itself, seen by one pass before the snapshot hashes were given to the guard.

## Coordinator 4th shift (15:10Z-15:35Z 2026-12-25, worktree `ut4-mc-wt/coord2`; stopped for a session restart)

**Applied.**
- host-d (user decision 1): `rootless_host.env` RL_MEM 12g -> 16g, RL_MAX_BUNDLE_MB emptied (no size limit; backup
  `state/rootless_host.env.bak-1529`), `rootless_worker_setup.sh` re-run (PREFLIGHT OK), worker 77 restarted 15:29:13Z with
  `MAPPORT_LIST_REMOTE=.../batch59/mass/1a_fr_remaining.txt` (pgid 2801678; guard/peaks/inspect samplers still alive).
  Peaks of the next maps NOT read yet: `rootless_peaks.sh <base> --summary <Map>`.
- Why host-d had been idle since 12:26Z: host-b's NFS server restarted 12:26Z (journal: nfs-server started 06:26 local),
  which dropped the two RUNTIME exports to host-d (ue59, mapport-w/Content); the preflight failed closed 91 times.
  Re-added 15:27Z with the same `sudo exportfs -o ro,...` commands as in the host-d bullet. They vanish again at any
  nfs-server restart; cause of the restart not investigated.
- host-e (user decision 2): NOT started; nothing created there.

**STALL found (not fixed): MeltDown-family bakes hang in LIGHTING.** host-a w1 FR-MeltDown2025a (bake since ~11:55Z),
host-b w23 FR-MeltDown_wip2 (since ~12:40Z): `UnrealLightmass` idle at 0 % after `FStaticLightingSystem started` (no
"Number of texture mappings" line = scene never arrived), editor main thread and its `HttpConnectionPool` thread at
100 % each. Both hold their host's bake lock, so host-b w22 (FR-MeltDownpdv2019mai24) and w24 (FR-MeltNite) and host-a's
D-Day-v3 stair-fix proof (slot 1, waiting on `flock` since 12:47Z) are blocked. No bake timeout exists in `rebake.sh`.
Next: decide (by PID / exact container name) whether to stop those two bake containers and hold the MeltDown maps, then
root-cause the export hang class-wide (same family also lost BSP triangles to the stair rule and has the
merged-bv-mesh/no-volume-rebuild state; check whether 9b0f43d changes it). Also: host-a `ut4-mapport-w2` = FR-Downtown-v02
in `rebuild_bv_from_hulls.py` for 14.7 h (log silent since 00:43Z), main thread 100 %: slow or hung, unverified.

**Running at 15:30Z.** host-a: worker 1 (MeltDown2025a, stalled), FR-Downtown-v02 w2 build (BV leg), rerunq slot 1
(D-Day proof, blocked; queue behind: CelticCavesV14 re-convert, stair report, floor guard validation, CastleRush snap
write-mode, floor sweep), rerunq2 slot 2 IDLE (objective pass ended 13:10Z rc=0, results not read), check loop n3,
pak_guard, stager, tree_guard. host-b: workers 22/23/24 (see stall), rerun slot IDLE since 14:04Z (qaflush + floor guard
jobs done, results not read), check loop. host-d: worker 77.
**Blitz at 15:25Z (123 FR):** ready 28, pending 42, held 7, failed 6 (Flux_UT4, Heist+, Kingscoast01, LavaGiant, Mars,
Schwanstein), in build 5, unbuilt 35.
**Next:** resolve the bake stall; read host-a objective pass + host-b qaflush/floor-guard results; host-e set-up per the
user's rules; then the inherited open lines of the brief (D-Day proof -> install 9b0f43d, CelticCaves, City/Double_Loh,
BrokenStreet, Face2 CTF decision).

## Coordinator 5th shift (from 15:58Z 2026-12-25, worktree `ut4-mc-wt/coord5`; state 16:30Z)

**The 4th shift's stall diagnosis was wrong; causes and fixes (all installed on host-b, host-a AND host-d):**
| class | symptom | cause | fix / guard | proof |
|---|---|---|---|---|
| light with attenuation radius 0 (FR-MeltDown family, FR-Meltup) | bake never ends; `Assertion failed: IntFitsIn ... In = -2147483519` after `EmitDirectPhotons`; editor spins, Lightmass 0 % | `FPointLight::Power()` = I / 0 * 0 = NaN for an inverse-squared light of radius 0 (TeamDeco lights the mapper switched off) -> NaN light CDF -> `FLinearColor::ToRGBE` asserts; the crashed UnrealLightmass never exits, the editor waits for ever | ae0222e: `rebake_prep.py` sets bAffectsWorld=False on lights with radius <= 0 or a non-finite value (`LIGHT-CHECK OK/FAIL`); `lights_fix.py` no longer lights them with the default radius | FR-MeltDown_wip2 baked in 254 s, 1190/1190 mappings, REBAKE OK |
| endless bake holds the bake lock | hours of idle host | no limit in rebake.sh | `bake_watchdog.sh` (started by rebake.sh d91a106): stops exactly that container on crash lines (+180 s), Lightmass < 30 s CPU in 1200 s, or 6 h; `BAKE-CHECK FAIL bake stopped by the watchdog` | 5 simulated cases on host-b |
| O(n^4) hull faces in the BlockingVolume leg | FR-Downtown-v02 15 h in `rebuild_bv_from_hulls.py` | own copy of the triple test; hull of 1238 vertices | ae0222e: uses `hull_geom.py` (0.6 s); `BVHULL-CHECK FAIL` when a hull gives no faces | offline on the dump; leg passed in the re-convert |
| BSP floors dropped by the stair rule | holes near stairs | see floor3 | 9b0f43d INSTALLED 16:15Z | FR-D-Day-v3: client run f3-dd1 stands at armor/n1/n2, nav 18/18, check PASS, `route=yes`; the test pawn dies at the red starts because they lie in the author's team-safe volumes (TeamIndex 0) and it is a defender: correct |
| QA reads before mesh bodies exist | 58 false floorless nodes (FR-DormantCoast) | no flush | 181504e INSTALLED 16:23Z | DormantCoast 58 -> 0, control FR-Fallen-v13 keeps its 5 |

- **rebake.sh live = d91a106 on all three hosts** = 4ae640f + watchdog + LIGHT-CHECK + MAPPORT_COOK_GPU, made on top of the
  LIVE version and merged, because the tip carries unproven hunks (dec4a23 collision step, floor check). Install later
  live-only fixes the same way: commit on the live parent, merge, install that commit.
- **install_legs.sh knows `host-d`** (the pushed branch goes there as a git bundle, `state/legs-git`). INSTALL_ACK takes commas.
- **PAKSTEM:** stage_handoff.sh 8772f3a in the work dir and the clone of host-b/host-a (almost every caller runs the CLONE's
  copy); 74 folders backfilled from the real Linux pak names.
- **host-d's lost exports:** unattended-upgrades replaced libc6 at 06:25:54 local, needrestart restarted nfs-server. Now
  persistent on host-b: `/etc/exports.d/ut4-host-d.exports` (ro, host-d, ue59 + mapport-w/Content). The preflight
  names a missing export and writes one line per failure streak to host-a `batch59/host_alerts.tsv` (RL_ALERT_* in
  `rootless_host.env`): read that file at every status.
- **host-e:** does not answer ssh or ping; nothing created there; the main session asks the user.
- **Pull:** FR-Ashes01 (published; hold + record pending): 133 BSP triangles gone round the stairs, client pawn falls from
  z 1500 to 510 (run f5-ash1). Re-convert first in host-a slot 2; then drop at the same points (`verify59-n3/floor3/tools/gv3.sh`).
- **CTF-Face2-UT99_metal-4: not publishable yet.** Bright enough, scores, but 3 of 4 matches on its pak crash the client
  (`!bPostEvaluatingAnimation`, SkeletalMeshComponent.cpp:3195, on DefaultCharacter's mesh; also once on
  FR-Foundry-WIP6): client bug, stack unsymbolized (no UnrealTournament.sym with the checker's client).
  = ut4-hub/UnrealTournament#9, given to another worker by the main session. The gate counts it as `NOTJUDGED client-bug issue9`
  (`client_bug` in `batch59_notjudged.sh`), never as a map failure. KEEP: host-a `/mnt/nvme/ut4/ue59/UnrealTournament/Binaries/
  Linux/UnrealTournament.debug` (symbols of the checker's client; do not rebuild over it), the crash logs in host-a
  `verify59-n3/coord5-keep-crash/` and host-b `verify59/coord5/keep-crash/`.
- **Maps without BSP** (FR-MoonPatrol, FR-Kingscoast01, FR-Flux_UT4 failed "bsp-textured leg"): c90a678 lets an empty level model
  with 0 ModelComponents through (`BSP-NONE`); with ModelComponents it still fails. Installed on 3 hosts; re-converts queued on host-a.
- **"+" in a map name (FR-Heist+, the only one):** ResavePackages and Cook split `-MAP=` at "+". The bake loaded and OVERWROTE the
  stock map `RestrictedAssets/Maps/WIP/FR-Heist` + BuiltData in host-a's content (restored from host-b's copy, md5 equal; overwritten
  files in `takeover/coord5/stock-heist-overwritten/`). 94fdfa9 (3 hosts): bake `-PACKAGE=`, cook `-PackageListFile=`, a bake that
  resaved another package = `BAKE-CHECK FAIL`, any other special character in a name is refused (use an alias). 148 other bake logs
  clean. Real-build proof: FR-Heist+ queued host-a slot 2. NOT checked: "+" in the GitHub asset name / the game's download URL.
- **Mass lists:** 11 names in 2_ctf/3_dm have no mapsrc-out folder and would be skipped silently (CTF-Bloxeh, CTF-HillVille,
  CTF-NovemberCE-Xaer0, "CTF-Utulek-WindowsNoEditor (1)", DM-Deep-03g, DM-Devolve-Elite, DM-FUUnreal, DM-Grendelkeep,
  DM-Intercept-Elite, DM-Mythic, DM-Spiritmonger8): host-c has them as `<Map>__utccN`, mostly two versions. The public names are the
  main session's decision (asked 17:25Z); fix the lists after it.
- **host-d had old legs** (no killz_rule/landscape_xform/blitz_objectives/qa_findings; old auto_killz, import_landscape, fix_blitz_bases,
  patch_nofloor, buildwarn_lines, stage_handoff, reconvert_map): brought to host-a's exact versions 17:20Z. After EVERY install compare
  the md5 of all legs on the three hosts. Rebuild its maps: Ruination-Beta002, Sprint, Theatre (published; objectives, starts, pickups
  above KillZ, no pull), Station, Meltup (hold: flag bases), NecrisLohBeta (building across the change), Schwanstein (cook rc=135).
- **Blueprint-actor leg INSTALLED 17:15Z on 3 hosts** (5eed03b: xform_chain, bp_templates, restore_bp_actors, audit_census, convert_map
  step 12.9). Proof: Chill_V2 11 bridges 1210/1210 meshes, pawns stand on 6 (run bpp-3); Aycombohon 60/60 actors, pawn stands at the
  delivery point (bpp-4); CWLv9d 45/45 meshes (editor only). Not yet run inside a full build: read the first `<Map>_bpactors.txt`.
  Rebuild: Aycombohon, Chill_V2, ChocolateFactory, CYA, Chopse, City, Cliffhanger, CWLv9d, Diofra; attach fix: DormantCoast.
  Chill_V2's client needs more than 12 GB (killed at map load; 26 GB was enough for the samples, killed at the end).
- **finish_map2 / finish_map_remote (5eed03b):** a build stopped in its bake has no viewpoints.json; the finish then said FAILED rc=0 and
  handed nothing over. They generate it now. MeltDown_wip2 and pdv handed over by hand 17:18Z.
- **"attackers never leave their start"** (Megapheus-v01, HornWood04, Fallen-v14, City; FaceClassic-v04 at times): the attackers stand at
  their own locked BP_TeamDoor, which opens on the flag pickup; the flag is inside their room. Likely the bot code: weapon first
  (`UTAsymCTFSquadAI::CheckSquadObjectives`), and `UTReachSpec_Team` ignores `bIsLocked`. Observed: positions, door states, goals.
  Inferred: the code path, and that a human is not stuck (no team-0 pawn probe yet).
- **Orders of the main session, 17:25Z:** (1) FR-Heist+ (hold): one in-game download through the hub/redirect path with "+" in the name
  before it goes ready; GitHub asset names are fine. (2) Names: CTF-Utulek, DM-MorpheusPhoenix_UT4_vI; the 10 pairs: same map in two
  revisions = only the newer, plain name, older stays source; different maps = both, the other as `<Map>-utcc<id>`; in-game name = published
  name; table to main BEFORE the first is published (worker: branch agent/mapnames). Replace the 11 list lines with the final names then,
  and start the stager (stopped since 05:50Z) before the CTF phase. (3) Stock FR-Heist: nothing built from the overwritten files
  (06:04Z-16:33Z). (4) Megapheus: attacker-pawn test; fail = hold + tell main; team doors vs stock nav (branch agent/doornav).
  (5) host-d: `state/nxchain2.sh` (log `batch59/nxchain.out`) rebuilds Ruination-Beta002, Sprint, Theatre, Meltup after the current map and
  restarts worker 77. (6) MeltDownpdv: release its hold when its check PASSES (17:24Z: WARN, overview camera only). (7) Aycombohon = first
  full build with the Blueprint step; no wide rebuild before it.
- host-b: no extra builds or matches (load; the Face2 worker needs its GPU). Do not rebuild over host-a's UnrealTournament.debug.
- **Stair-rule losses, exact** (`floor3/sr`, host-b `floor3/srx`, triangles): CastleTest03 377, Gardens03 590, Gardens01 544, HornWood05 226,
  Ashes01 133, Aquarium 24, Grim 8, Lucalis 6. Client drops: Grim solid at all four spots (one 100 uu lower on the rock mesh).
  Never teleport the probe pawn into a closed team door or an enemy team-safe volume: it dies there, which says nothing about the floor.
- **FR-CelticCavesV14** rebuilt: check PASS, KillZ rule=source, pawn stands at the delivery point (run f5-cc1); bot match on host-a
  (`verify59-n3/c5match/match.sh`), then release the hold and ask main to restore it.
- **Objective passes read** (`navobjpass/navpass.tsv` host-b, `objpass/navpass.tsv` host-a; the .out files are empty by
  design): 50 REPAIRED, 13 SKIP-OK, NAVFAIL FR-CWLv9d (0/18, open) and FR-D-Day-v3 (old build, fixed since). host-b's
  floor-guard job did nothing: its `job_floor.sh` ignores FLOOR_PY (host-a's copy knows it); put the script there as
  `floor_check.py` in its own FLOOR_DIR instead.
- **MeltDown holds stay** until a finished bake AND a Linux check PASS per map.

### 5th shift, 17:35Z-17:50Z

- **Names of the duplicate utcc maps** (approved by the main session): `map_aliases.json` is the one table (public name ->
  source name, utcc id, superseded ids). The sources are ALREADY published under the source names in `ut4-mapsrc-*`; no
  record for a public name is written on host-c. `ready_record.py` writes `public_name`, `source_name`, `utcc_id`,
  `superseded_sources` and `level_author` (the author written in the map; `author` can be the site's uploader, e.g.
  CTF-HillVille: BUAS Y2 D&P / MaksimY). `publish_ready.sh` does not publish the source or bundle of an aliased map. A renamed
  source without its table entry becomes pending with `ALIAS:`.
- The 14 renamed copies (`rename_mapsrc.py`) are staged on host-a. **CTF-Utulek is first in `mass/2_ctf.txt`; the other 13 wait
  in `mass/renamed_waiting.txt` and are in NO list.** Put them back into `2_ctf.txt`/`3_dm.txt` once Utulek's first build has
  the right package name and in-game name, passes its bot match and runs installed beside another map.
- **FR-Lucalis pulled/held**: stair rule loss; both upper landings of the Hall's curved stairs (nodes 867, 439, z 760) have no
  floor, pawns fall to z -1030. Bot match and checker had passed it. Re-convert queued after Aycombohon; drop again at
  (-717,986) (698,996) (-717,1250) (698,1250) (-717,780) (698,780), z 861.
- **One test client at a time per host**: the gates let several waiters start in the same second (four on host-a; the
  CelticCavesV14 match died in the Intel driver: no verdict, repeated). `batch59_score_check.sh` and `ut4view.sh` now hold
  `/tmp/ut4-client.lock`; SCORE_GATE=0 / UT4VIEW_GATE=0 skip it.
- **Stager**: it never stopped (idle because 6 CTF maps are staged ahead; the note above is wrong). Names without a record are
  reported and no longer take the count places (f383b7f).

- **"The export changed after the record was written" (CTF-Bridge_A, DM-170385-V1, U1-01-VortexRikers)**: nothing had changed.
  Two material files differed only in upper/lower case (Red.json / RED.json), which is one file on a Mac. Sweep of all 1,107 +
  291 exports: only these three. `mapsrc.py export` now writes the later one as `<name>__2.json` (assets.json "file" names it);
  the three were renamed in place, verified LOSSLESS, records rewritten (backup `utcc-stage/case-fix-backup` on host-c).
- **OPEN, dumper**: two materials with the same short name in different folders are dumped to ONE file (`materials/M_Glass.json`
  for /Game/RestrictedAssets/... and /Game/StarterContent/...): 119 of 1,110 extracts. If their content differs, one is lost;
  the LOSSLESS audit compares objects, not these files. Meshes and textures not looked at.
- The renamed copies on host-c are in `mapport/mapsrc-renamed/`, NOT in `mapsrc-out` (the record writer scans that folder).
- **STAIR GATE** (`ready_record.py`, 0d2457b): a pak from the old stair rule (`<Map>_bsptex.txt` has boxes and no `drop=False`, or
  is newer than the pak) is never ready, not even with --from-checker/--release, without a line in `batch59/stair_ok.tsv`:
  map, sha256 of the tested linux pak (or `*` = 0 triangles lost), evidence. A new convert passes by itself.
- **Stair-rule losses in PUBLISHED maps, by lost floor AREA** (million sq uu; judge by area, not triangles; drops on the published
  Linux paks, `verify59-n3/floor3/digest_c5d-*.txt`). Holes, held and pulled: MiddlePoint 23.1 (pawn falls 850 uu through the 6.4M
  floor, survives; the mirror floor was not hit clear of the stair mesh), CastleTest03 6.7 (10 of 14 drops fatal), Blackstone-UC 1.5
  (3 of 4 floors are holes, fatal), CanyonWIP4 0.52 (4 of 6, falls 900 uu, survives), Lucalis 0.41. Holds: Grim 0.20, Aquarium 0.06
  (both in stair_ok.tsv). Open: Crescendo 0.06, Ceres 0.02. Zero loss: Ruination-Beta002, Megapheus-v01, CWLv9d, Invictus.
  Not published: Gardens01-03 24+, HornWood04/05 17-19, LavaGiant (2,969 triangles, area not measured). A drop point INSIDE the
  stair mesh leaves the pawn hanging in MOVE_Falling at the height it was placed: no verdict, move the point.
- **Aquarium door**: 4 pawns TELEPORTED into the doorway of team door 4 died at once; not explained. Bots stand on the strip in 3
  matches of the same pak (z -212) and it had captures. A walk by AddMovementInput did not move the pawn there; cause not known.
- **Attackers who never leave (Megapheus class): CLOSED as game behaviour, cause inferred.** Human test on Megapheus-v01 passes
  (stk-att3: pawn takes the flag, the doors unlock, it walks out). Bots carry only the Enforcer (rating 0.4 < 0.5 = "needs a
  weapon"), get inventory before the flag, and path through the locked door, whose lock `UUTReachSpec_Team::CostFor` ignores. These
  maps' attacker rooms hold no usable weapon; stock FR-Fort's does. The test that would prove it (raising the rating) did not take
  effect. Open: Megapheus team-1 bots "Lost" all match; three HornWood04 defenders at y -24046.
- **Client memory runaway in bot matches: a CLIENT problem, on both hosts.** Flat at 2-4 GB, then 5-13 MB per frame until the end or
  the container limit: host-a Celtic, D-Day, Megapheus, FaceClassic; host-b Morbias killed at 12 GB, Fort5 6.5 GB, one Face2 run 4.6 GB.
  Killed for memory = NOTJUDGED, retried. Since ae0b021 every match writes `mem_peak_mb` / `mem_end_mb` (container anon + shmem) into
  its verdict and `match_mem.tsv`, and keeps the CSV profile in `memprofiles/` above 5 GB. Another worker has the cause (host-c).
- **VOLUME GATE + client check (2a8bb80).** Published paks from before the volume step have DEAD volumes (no body): on FR-Aquarium an
  enemy pawn walks 1,000 uu into the red team-safe room unharmed (f5-aqw5). `ready_record.py`: a map from an extract is never ready
  without `<Map>_rebuildvols.txt` OK/INFO older than the pak, or a line in `batch59/volumes_ok.tsv` (22 published paks seeded, by
  sha256). `volume_client.py` reads `getall BrushComponent BrushBodySetup` from the client log: `VOLUME-CLIENT OK|FAIL ... dead/all
  per class`; `batch59_check.sh` makes FAIL a build finding. Orders: no blanket hold; hold at once only where a dead volume lets a
  player fall out, get stuck for good or bypass the objective / locked start (a worker judges that, files `verify59-n3/volrisk/`);
  everything else is rebuilt once, merged with the other repairs, Blitz first.
- **FR-CelticCavesV14 released**: delivery point, flag pickup and leaving the room tested with a pawn; 540 s match on host-b complete, no
  capture; attacking bots stay near their start. A second match with `set BP_TeamDoor_C bIsLocked False` every 600 frames gave the same
  result, but nothing in the log shows that the command took effect: the locked start door as the cause is NOT proven. **FR-D-Day-v3**: match on host-b OK, 1 capture; drops at n528, n529, ammo (3300,-50) open.
- **FR-Aquarium door deaths (f5-aqw6):** `UTDmgType_FallingCrush` 999, the damage type used by the stock `BP_TeamDoor` `Box_Crush`. Team 0
  pawns (the room's own team) died 4 of 4 when teleported into door 4; a team 0 pawn walking out through it kept 100 health. Walking in
  stopped at the door (y 2607), unharmed. Never teleport a pawn into a door.
- **FR-Ashes01 rebuilt (4c607efca181):** pawns stand at all 4 lost pieces (c5e-ash2, from floor + 110), volumes 73, dead 0.
- **Volume check live in both loops** after one real FAIL (published Aquarium, 37/37 dead) and one real PASS (Ashes01, 72 volumes, 0
  dead), files `verify59-n3/voltest/`. Exemptions in `volumes_ok.tsv` are by sha256, so they end with the rebuild.
- **FR-D-Day-v3 released (7bbd70fc8dff, c5f-dd):** pawn stands in storage, at n528, n529 and beside the ammo pickup. The pickup
  `MinigunAmmoPickup_119` (3300,-50) is 74 uu inside solid BSP in the original, so floor_check's FALL there is the author's, no hole.
  c5e-dd is void (pawn in the wall; pawn replaced during the run).
- **FR-Coastal: dead rails, no hold.** Pawns walk off the deck through 3 dead blocking volumes and land alive on the normal ground.
  "Dead volume, lands on normal ground" is its own class: rebuild only.
- **FR-Aquarium hold lifted** by the main session (door deaths = test artifact). FR-Ashes01 released.
- **Drop heights:** the pawn's CENTRE goes to the given z. A point at the floor's own z puts it halfway through the floor and it falls:
  no verdict (Ashes01 c5e-ash at z 1500). Use floor + 110 or more.

- **KILL HEIGHT class (19:20Z).** Old `auto_killz.py` runs set KillZ too high: they ignored the author's value, or (no value in the
  source) did not see BSP floors. Players standing or crouching on normal floors die. Sweep from data of the published maps, shipped /
  author, author path nodes below: Diofra -520/-1000 68, Forever-Beta003 130/-500 49, Invictus -545/-750 47, Loh-IV -504/-1500 37,
  citadel -45/-1000 30 (crouched), CastleRush -420/none 1 (all pulled); Sprint 100/-750 2 and Basilica-v2 -110/-1000 1 (crouched, stay
  up); Ashes01 355/none: the z 176..220 slope is reachable from data, held again and pulled. Coastal, Fortress-V5: low nodes are in the
  author's own kill/pain/water volumes. OPEN: City, CanyonWIP4, CTF-Castle, CTF-EyeofRa58, FR-Blackstone, Fort5, DM-EKPlayground,
  DM-GD57_Korbin, DM-Mik14b, DM-OrbitalDebris have no recorded value; read from the levels on disk (host-b `takeover/killzread/out.txt`).
  Fix d7379a2: author's KillZ wins; else 120 below the lowest of actors, author path nodes, BSP floors (within 3000 uu) and liquid
  volumes. Guard `KILLZ-CHECK OK|FAIL` in the leg (author path node below KillZ + crouch height, outside the author's kill volumes).
  Gate in `ready_record.py`: no ready without it, or a line in `batch59/killz_ok.tsv` (by sha256).
- **FAST REPAIR: `RECONVERT_MODE=repair`** (`reconvert_map.sh`): on the host with the published LIT level: backup, kill height leg,
  then volumes, nav, closure, cook, pak, hand-off, check queue; no convert, no bake. FAILS if the lighting data changes:
  `builtdata_same.py` compares behind the package header (the editor re-saves `_BuiltData` with every level save: ~40 KB header
  rewritten, payload identical). About 14 min for FR-Loh-IV. Only for maps whose faults are kill height and dead volumes. Check first
  that the level on the host equals the hand-off (`CollFix/SM_Sheet_500_N` differs only in guids: harmless).
  Queues: host-b `takeover/repair/list.txt`, host-a `rerun2.queue`. "WAIT (not a pull...)" holds stay until the client check AND the drop.
  Drops: `verify59-n3/floor3/tools/dropq.sh` (list `dropq.list`, results `dropq.log`; 3 lowest author nodes, standing and crouched).
- **Dead volumes that kill:** FR-Crescendo (BlockingVolume20 at (-328,1335), author node 180 uu away) and FR-Chopse (BlockingVolume26,
  x 800..2500 y -26550..-26250, deck over the attackers' start, node 178 uu from the pawn's start): walked through and died; held and
  pulled. Repeat the same walks after the repair. No case: Coastal, Ceres (normal ground), Diesel, Downtown-v01; CWLv9d data only.
- FR-CastleRush released: KillZ -720, pawns stand and crouch at its lowest nodes (kz-crush). FR-Nexus_WIP1: node without floor is a lift.

### 5th shift, 17:50Z-21:20Z 2026-12-25 (read this before the older sections)

**Tools of this stretch** (all in `tools/batch59/`)
- `burndown.sh`: state of all 124 Blitz maps; writes `batch59/burndown.tsv`; a row without a next step is printed.
- `release_map.sh <Map> [--looked ".."] [--drop-ok ".."] [--walk-ok ".."] [--met ".."] [--do]`: the only way a hold comes off.
  It wants, for the pak on disk now: a client check, a drop run, the repeat of the walks when `verify59-n3/volrisk/specs/<Map>.json`
  exists, and the condition in `claims/<Map>/require` if there is one. FR-Crescendo was released by hand-knowledge at 21:05Z without
  its walks and held again two minutes later, before the publisher took it: that is why the last two are in the tool.
- `dropq.sh` (host-a, `floor3/tools`): drops at the lowest author nodes after every client check, then the walks. `walk_judge.py` reads
  them. Two things that look like deaths and are not: -875 health within 4 frames = the other team's `bIsTeamSafeVolume` (FR-Pits
  low2, FR-HighRoad-UC start 10); a sample without a pawn while the same pawn id is there later = a lost log line.
- `install_legs.sh <host> --status`: every leg and clone-run file behind the branch. `leg_drift.py`: the same at the start of every
  convert and rebake, as DRIFT in `host_alerts.tsv` (reasons in `drift_ok.tsv`).
- `merge_case_twins.sh`, `cook_missing.py`: next point.

**Class: folders that differ only in case (closed).** The content trees had `Maps`+`maps` (all hosts) and `Textures`+`textures`
(host-b). The cook then calls packages missing that are on disk: FR-Morbias_Gothic 14, FR-LavaGiant 1. `-filemapcachesize=0` did
not help (LavaGiant still 1). Merged, with the lower-case name as a symlink: 0 of 244 on both. Live on host-b, host-a, host-d since
21:13Z; old folders in `<content parent>/.case-twins/`. Guard: `COOK-MISSING-CHECK` in every rebake holds the map.

**Class: author material with a mask as base colour (fixed; 40-odd Blitz maps, looks only).** `import_recovered.py` took the first texture
that was not named like a mask. FR-Gardens M_Shell_Rock2 became black with white specks. `matcolor.py`: another colour texture, else
the stock material the author had copied (same textures and parameters), else a flat mid-tone, never black. Editor run on
FR-Gardens02: both materials hang on the stock parents. NOT seen in a client yet. A fast repair does not redo materials: maps that
only get a repair keep the old look until a later pass (`mat_upgrade2.sh`, then a bake). Open: landscape materials (FR-Canyon_MMT).

**Class: heavy level objects.** `mapsrc.py` puts an object over 400 KB in `bundle/level/bsp.json.gz`, not in `map.json`. Comparing or reading
`map.json` alone shows a landscape as lost (FR-Mars, false alarm). Compare all three buckets (`tools/utcc/check_actors.py`).

**Kill height (closed)**: rule and guard in `auto_killz.py`, gate in `ready_record.py`. **Dead volumes (closed)**: bodies are built by
`rebuild_volumes.py`, the client check counts them (`VOLUME-CLIENT`). FR-Aquarium, Coastal, Crescendo, Chopse and nine more were
rebuilt or are queued. `VOLUME-PROPS-CHECK` (author damage, interval, team flags; FR-ChocolateFactory UTPainVolume_2) is new and on
host-d only so far.

**Verdicts not to repeat.** FR-MiddlePoint: the nodes without a floor have none in the source; its deaths are the author's fans. FR-Theatre:
very bright by the author's hand (31 lights with IndirectLightingIntensity 50-800). FR-CastleTest03 n5077: the fire pit hurts. The old
floor sweep reports falls at starts that hold a pawn in the client (FR-HighRoad-UC): a sweep line is a hint, a drop is the proof.
FR-Morbias' bot match runs out of memory and is not repeated; FR-Mesa's memory cause is the client's, not the map's.

**Names.** `DRIFT`, `COOK-MISSING-CHECK`, `MATERIAL-COLOR-CHECK` (report only), `FLOORNODE-NOSOURCE-CHECK`, `VOLUME-PROPS-CHECK` reach
`buildwarn` through the one pattern in `buildwarn_lines.sh`, except where marked report only.

**host-d** has a repair slot of its own: `state/rerunq.sh 1`, queue `work-mapport/takeover/rerun1.queue`, stop file `RERUNQ1_STOP`;
repairs there need `HANDOFF_DIR=/path/to/data/ut4-edworker/handoff`.

## State at 2026-12-24 19:40Z (read this first)

**Latest (19:40Z), newest first; the 19:10Z notes below still hold unless contradicted here.**
- **Floor / collision gaps, third agent (worktree `ut4-mc-wt/floor3`, branch `agent/floor3`; opened 11:58Z 2026-12-25; IN PROGRESS - rewritten after each task).**
  FLOOR3-BEGIN
  **Host dirs.** host-a `work-mapport/takeover/floor3/` (`stage/` = unproven leg + wrappers, `job_reconv.sh` = floor2's
  re-convert job with ONE leg replaced, `fc/` = floor_check copy + results, `src/` = offline tools, `stairsize.tsv`,
  `reconv.log`), host-a client runs `verify59-n3/floor3/` (`tools/gv3.sh`, `digest_f3-*.txt`); host-b
  `work-mapport/takeover/floor3/` (`stairsize.tsv`). Nothing installed.
  **Task 1, client drops on the published paks (12:00-12:06Z, host-a, no overlap).**
  *FR-CelticCavesV14: PULL* (run f3-cel1, pak md5 3c5c3b1327bd): client `UTWorldSettings.KillZ = 1442.169556`; pawn put at
  the delivery point (5760,-21814) at z 1470 is Falling at z 1451 four frames later and gone 26 frames later
  (`NO-UTCharacter`, respawned at a start); at z 1345 gone at the first sample; the grid sample nav2065 (5900,-23180)
  dies too; at the flag spawner (5212,-1190) it stands, hp 100, z 5390. Source KillZ 600 (dump `UTWorldSettings.KillZ`),
  two source UTPainVolumes of 5000/s at z 46..2046 / -1154..846 are below/elsewhere. The map cannot be won as built.
  *FR-CastleRush: KEEP, defect noted* (f3-cr1, pak 4fa8ffdea8d5): client KillZ -420. The 5 flagged nav samples are NOT in
  lava: the source's two pain volumes (20/s, z -600..-400) lie at y -8990..-7490, the samples at y -2600..5175, and the
  pawn's volume is DefaultPhysicsVolume throughout. 3 of 5 (nav545, nav731, nav892) stand alive, hp 100, pawn z -420 /
  -415 / -405 (floor about -530..-515: capsule centre 0-15 uu over the kill plane); 2 of 5 (nav641, nav517) die.
  Source KillZ = default: nobody dies there in 4.15. 5 of 3882 reachable samples, no start / objective / pickup.
  *FR-Garden (pending): do not publish this build.* Evidence floor2 f2-ga2 (8 pond nodes die in DefaultPhysicsVolume,
  KillZ -70) + source (host-b dump): KillZ default, `PainCausingVolume_1` at z -1162..-998 (1000 uu under the nodes),
  `KillZVolume_1` at -4770..-4570: the nodes are authored ground, the death is the converted KillZ.
  All three = class "KillZ above authored content": one KillZ leg run with cbc2d7a (installed) + bake fixes each.
  **Task 2, FR-D-Day-v3's hole: CAUSE = `rebuild_bsp_textured.py` STAIR-DECONFLICT** (leg 8). It drops every floor-like
  BSP poly (|nz| > 0.35) whose CENTROID lies in the bounding box (z up to top + 170) of any static mesh whose asset NAME
  contains stairs/stair/ramp/step. D-Day: `STAIR-DECONFLICT slices=23` = 23 x `SM_WR_StraightRampCap_500` (wall-run caps,
  scaled up to 48x), one (`SM_WR_Straight_752`, loc (-2600,3250,900), scale (-6.75,1.5,2.4)) over "Storage". Offline on
  the dump (`src/bspat.py`): the ONLY up-facing level-model polys under the three death points are node 1936 (8 verts,
  z 1000, centroid (-1934,3061)) under ArmorBase3 and (-1485,2709), and node 1934 (4 verts, z 1000, centroid
  (-2331,2781)) under (-2160,2709); the point where the pawn stands (-1200,3700) is node 1932 (centroid (-1096,3493)).
  Dump level model 10324 triangles, leg built 10305: 19 dropped, no non-finite vertex, nothing below MIN_Z. So the floor
  is in the dump and was neither rendered nor collided (the leg builds both from the same polys). The source collides
  on every node, both sides (all 445 ModelComponent BodySetups: CTF_UseComplexAsSimple, bDoubleSidedGeometry true).
  INFERRED until the re-convert shows it: that these 19 are the two floor nodes + 11 more triangles.
  **Fix 9b0f43d** (origin, NOT installed): the drop is off by default (`MAPPORT_STAIR_DECONFLICT=1` opts in); in both
  modes the leg reports the matched polys (`STAIR-DECONFLICT kept|DROPPED n floor-like polys ... largest: ...`).
  **Proof queued** host-a slot 1 (12:07Z; the floor sweep was paused with its STOP file and re-queued behind):
  `FINISH_ID=3 bash work-mapport/takeover/floor3/job_reconv.sh FR-D-Day-v3 "<3 points>"` = full re-convert with only that
  leg from `floor3/stage/`, `FINISH_NOQ=1`, hold untouched, backups `floor3/backup/FR-D-Day-v3/`; result lines in
  `floor3/reconv.log` (expect `_bsptex.txt` total tris 10324, QA nodes_nofloor 0, floor_check armor/n1/n2 OK). Then
  the client drop (f3-dd1) at the three points and the nav probe.
  **Class size (offline, `tools/batch59/bsp_tri_loss.py <workdir>` 6707a76, `floor3/stairsize.tsv` per host, builds as
  of 12:05Z; CORRECTED 12:30Z: host counts were swapped):** builds that lost BSP triangles to the rule: host-a 15 of 36
  measured (FR-Gardens02 590, CastleTest03 377, HornWood04 223, Ashes01 133, MeltDown2025a 52, Heist+ 30, Aquarium 24,
  D-Day-v3 19, Blackstone-UC 18, Blackstone-stock 18, CanyonWIP4 17, Chill_V2 16, BrokenStreet 6, Ceres 2, Aycombohon 1),
  host-b 15 of 46 (FR-LavaGiant 2969 of 16483, Gardens03 590, Gardens01 544, HornWood05 226, Kargo-V2 172, Lifted01 84,
  Fallen-v14 69, Horus_WIP03 61, Fallen-v13 53, MeltDown_wip2 42, MeltDownpdv2019mai24 42, EternalCave-V5 38, Grim 8,
  Lucalis 6, Crescendo 5; FR-Mall -2 = the leg emits both windings for 2 degenerate faces, no loss). A count, not a
  verdict. Rows read for the maps named in the brief: FR-CWLv9d lost 0 (level model 12 triangles), FR-CYA 0 (slices 0),
  FR-Diesel 0 (slices 0), FR-Garden 0 (all host-b), FR-Canyon_MMT 0 (host-a): their floorless nodes / hole patches are
  NOT this class (cause not traced).
  **Where the dropped polys are (operator's task b):** not derivable offline (the rule needs each stair-named mesh's
  bounds; the built mesh assets are compressed). Read-only editor leg `tools/batch59/stair_report.py` (same slices and
  poly test as the leg, changes nothing; lines `POLY`, `CLUSTER`, `STAIR-REPORT`) queued host-a slot 1 behind the
  operator's FR-CelticCavesV14 re-convert, through `floor/job_floor.sh` (FLOOR_DIR=`floor3/sr`, tag `_sr`): CastleTest03,
  Ashes01, Aquarium, Blackstone-UC, Gardens02, HornWood04, MeltDown2025a, Heist+, Chill_V2, BrokenStreet. Check of the
  tool: `matched_tris` must equal the lost count above. Then client drops at the largest clusters.
  **D-Day red start platform (the 10 starts at y 18000, z 856): cause = class "missing volume bodies", not BSP.** Source:
  the starts stand in two landing craft; the craft mesh `LCVP2628DoorOpen` does not block pawns (profile
  IgnoreOnlyPawn), the deck is `BlockingVolume6` / `BlockingVolume12` (baked convex, top z 735.6, x -1329..-74 /
  3615..4870, y 15850..19902). Built map: `faithful_restore.py` removed the merged blocking-volume mesh
  (`_faithful.txt`: `blocking volumes cooked(with hulls)=30 live=30`, `removed={'merged-bv-mesh': 1}`) and the map never
  ran the volume-body step (`rebake.sh` [1b] `rebuild_volumes.py`: no `FR-D-Day-v3_rebuildvols.txt`; its last rebakes
  had no lights step). Client f3-dd0 (old pak 3a3426162bf0): pawn put at start15, start20, on the deck (-700,19000)
  and at the flag base (-687,17601) falls to z 560 = the BSP ground at 450, alive; floor_check: all 10 starts drop 298
  onto `COLLISION_BSP_1`. The starts hang 300 uu over the ground: no nav polygon within reach (NAV-CHECK on_nav 8/20).
  The running re-convert bakes with lights, so the volume step runs: expect pawn z about 848 at start15.
  Class size (`tools/batch59/bv_state.sh <workdir> <content>`, `floor3/bvstate.txt` per host): merged mesh removed AND
  no volume rebuild after it: host-a FR-D-Day-v3 only (of 75 built), host-b FR-MeltDown_wip2 and
  FR-MeltDownpdv2019mai24 (of 46; no record yet, still in their first build).
  **Task 3 (QA flush 181504e):** host-b queue end holds floor2's `job_qaflush.sh FR-DormantCoast` and this agent's
  control `job_qaflush.sh FR-Fallen-v13` (QA said 5/413 there and the client pawn lands 240-450 lower at all 5: the
  flush must leave those 5); result lines `takeover/floor2/qa/qaflush.log`. Waiting for host-b's nav+objective pass.
  **Task 4 (floor guard), code written, NOT committed to fidelity-v4 (branch `agent/floor3`), validation queued.**
  (1) FR-Crescendo explained from its sweep rows: all 6 flagged pickups carry `starts inside COLLISION_BSP_0/7
  (ignored)`: the capsule touches the merged BSP shell (one actor per material for the whole map) and the guard then
  ignored that ACTOR all the way down, floor included. Fix: a surface-only body (triangle soup, prims=0,
  complex-as-simple; Landscape) is never ignored: thin capsule, then a simple line from the capsule top.
  (2) Pickup rule from the SOURCE: a pickup / pad / teleporter over nothing fails when the source path graph uses it
  (POI of a source `UTPathNode`, or named by a reach spec); others are reported. Offline on the dumps: D-Day
  `ArmorBase3_178` is a POI (fails: right), FR-Coastal's `BP_RallyPoint_Cable3/4` and FR-ChurchAttackA3's
  `BaseJumpPad5_3111` are not in the graph (reported), supply chests never are.
  (3) FALL with ground under the kill plane says so (`ground at z F under KillZ`, tail `under_killz=n`): the jump pads
  of FR-citadel / FR-Grim flagged "nothing above KillZ" have no surface between the pad and KillZ even by line trace.
  Validation runs (read-only, copy `floor3/fc/floor_check_g.py`, tag `_g`, lines in `floor3/fc/floorcheck.log`):
  host-a slot 1 after the stair report: D-Day-v3, CanyonWIP4, Double_Loh_Heaven, Aquarium, ChurchAttackA3, Aycombohon,
  Coastal, BrokenStreet, CastleRush, CelticCavesV14; host-b queue end: Crescendo, City, Fallen-v13, Garden, citadel,
  Grim, Fortress-V5.
  **host-a slot 1 queue at 12:30Z:** [running] D-Day proof; operator's CelticCavesV14 re-convert; stair report; guard
  validation; floor sweep resume. **Open:** D-Day proof results + client drops (points: armor -1700 3750 1205, n1
  -1485 2709 1130, n2 -2160 2709 1130, start15 -668 18017 880, deck -700 19000 900); CelticCaves re-probe after its
  re-convert (delivery 5760 -21814 1470; expect KillZ 600); tasks 5-7.
  FLOOR3-END
- **Floor / ground gaps, successor of the floor agent (worktree `ut4-mc-wt/floor2`, branch `agent/floor2`; opened 06:20Z 2026-12-25; IN PROGRESS - this block is rewritten after each result).**
  FLOOR2-BEGIN
  **Host dirs.** host-a `work-mapport/takeover/floor2/` (`stage/` = the unproven landscape leg + wrappers, `fc2/` = floor_check copy
  + its results `floorcheck.log`, `rb/` = rebake.sh proof, `snap/` = snap-leg check, `t2/` = Task-2 helper copies + impact
  lists, `src/` = offline tools, `backup/<Map>/` = what a re-convert replaced, `reconv.log` = one line per proof step);
  host-a client runs `/mnt/nvme/ut4/mapport/verify59-n3/floor2/` (`tools/gv3.sh <run> <Map> <pak> "label:x y z"...` = the
  gamevol tester's pawn-drop probe with a gate on other `ut4view-`/`ut4ct-` containers, `GV_MEM=24g` for a big map;
  `digest_<run>.txt`, `overlap_<run>.log`). Nothing of this agent is installed in a live dir.
  **Commits on origin (none installed):**
  2fea33b landscape leg (`import_landscape.py`, `landscape_xform.py`, `test_landscape_xform.py` + `.json`,
  `tools/batch59/landscape_scan.py`); 020f740 dumper fallback constant (source only, dumper not rebuilt); b013e27
  `xform_chain.py` (Landscape default scale in attach chains; no built map affected); d97f89b build QA as holding findings
  (`qa_findings.py`, `buildwarn_lines.sh`, `patch_nofloor.py` report-only, `test_qa_findings.py`, `testdata/qa/`); 591051d +
  b88ca97 `batch59_check.sh` acceptances `claims/<Map>/acceptfloornodes` and `acceptfloor`; fe2a607 snap leg; 847062f
  rebake.sh prints the QA findings into its status; 3557646 `floor_check.py` (pickups informational, thin probe for nav
  samples by a wall).
  **Task 2 install set (rider-free: the three live files equal origin before d97f89b):**
  `tools/batch59/install_legs.sh <host> d97f89b qa_findings.py buildwarn_lines.sh patch_nofloor.py` on host-a and host-b.
  Effect: every buildwarn written afterwards (worker post-build, `finish_map2.sh`, `reconvert_map.sh`, remote lib) carries
  `FLOORNODE-CHECK FAIL n of N ...` when the map's last collision QA has floorless author nodes and `HOLEPATCH-CHECK FAIL k
  ...` when its convert placed hole patches; new converts place none. **Maps this holds at their next build** (read-only run
  of the helper over both hosts' statuses, 06:45Z: `takeover/floor2/t2/impact_status.tsv`): 32 maps, 12 with a ready record
  (FR-Aquarium, Ashes01, Blackstone-UC, CastleTest03, Cheops, ChocolateFactory, Chopse, Crescendo, D-Day-v3, Diesel,
  Emberstorm, FFwip7: 1-23 patches each; Aquarium and D-Day-v3 also 1 floorless node). The acceptance needs the checker
  (`batch59_check.sh` b88ca97; that file carries other agents' uninstalled commits: read install_legs' RIDES ALONG list).
  Hole patches: a rebake from lights keeps them (the restore removes lights/fog/PPV only), a re-convert drops them;
  `MAPPORT_HOLEPATCH=remove` on `patch_nofloor.py` destroys them in place (written, not run in an editor, not wired into
  rebake.sh: removing an actor needs a bake).
  **rebake.sh riders (live = 4ae640f):** origin's rebake.sh also carries dec4a23's collision copy step, which runs
  `force_collision.py` with `MAPPORT_FCOLL_COPY_ONLY=1` whenever `collfix.py` is in the work dir. The LIVE
  `force_collision.py` does not know that variable (grep count 0 on host-a): installed without `force_collision.py` from
  dec4a23 or later, every rebake's prep step would run the FULL collision leg. Install set for the floor guard therefore:
  `ue_compat.py floor_check.py force_collision.py rebake.sh` (+ `qa_findings.py` first), in that order.
  **Client verdicts (host-a GPU, published paks, `verify59-n3/floor2/digest_f2-*.txt`; pawn centre = node z + 130: a
  reach-spec point lies 10 uu above its floor, the first runs at +20 put the capsule into the ground and are void).**
  FR-Aquarium `UTPathNode_212.JumpEnd` (19912,1307,-116): pawn lands alive, hp 100, 720 uu lower on the ground the spec's
  JumpStart stands on (run f2-aq2); no death, NOT a hole a pawn can walk into (the spec needs jump Z 3054). The map does
  carry 4 invisible hole patches; one hangs at z 192, 300 uu above that node (pawn stands on it in mid-air, run f2-aq1).
  FR-D-Day-v3: REAL HOLE in a play area. Pawn dies at the node (-1485,2709) and (-2160,2709) (f2-dd5), with KillZ lowered
  to the source's -1000 it still falls to death (f2-dd6: nothing under it); at the armor pickup `ArmorBase3`
  (-1700,3750,1075) in the author's "Storage" area and 50 uu beside it the pawn dies, 500 uu south and east of it the
  pawn stands on a floor at z 970-1000 (f2-dd7, pak 3a3426162bf0 after the nav-last pass). floor_check agrees
  (`PICKUP:RESTORED_ArmorBase3_178` FALL, `RESTORED_MinigunAmmoPickup_119` FALL). Cause not traced (no source actor
  origin within 700 uu: BSP or a large mesh; KillZ 430 vs source -1000 is the separate cbc2d7a class).
  FR-Garden (11 nodes, f2-ga2): 8 around the pond (16-17k,-16..-17k, z -90..10) die: converted KillZ is -70 (auto_killz,
  lowest walkable ref 50 - 120), the source has no KillZ, a KillZVolume at z -4670 and a PainCausingVolume at -1080 =
  class "KillZ above authored content" (cbc2d7a; FR-Garden is not in that agent's list); 3 land alive 380 uu lower.
  FR-Fallen-v13 (5 nodes, f2-fa2): all land alive on the landscape 240-450 uu lower.
  FR-DormantCoast (58/278, f2-dc2 with `GV_MEM=24g`; the 12g cap kills this map's client, rc 137): pawn stands on the
  landscape at 6 of 6 points away from nodes and patches (z = landscape + 113) and swims in the pond volume; the
  landscape (1,016,064 triangles in one mesh) collides in the client. The collision QA saw almost none of it (`GRID
  cells=243176 line_hits=6267`; FR-Diofra's 730,296-triangle landscape answered 84,425 of 91,664): its 58 floorless
  nodes and 40 hole patches come from the QA, not from the map. Inferred, not shown: `collision_qa.py` probes after 120
  ticks without waiting for asset compilation (no `world_ready_for_traces`), and the big mesh has no body yet. Not fixed
  (one line + one QA run on DormantCoast would show it). The 46 Landscape-attached actors are unrelated.
  **Node oracle (collision QA `nodes_nofloor`):** its points are reach-spec JumpStart / JumpEnd (cooked path nodes have
  no location), 10 uu above the floor, swept 150 above to 300 below. Observed with the client: 9 of 21 tested points land
  alive 240-720 uu lower (Aquarium 1, Garden 3, Fallen-v13 5), 10 die (D-Day 2 = hole, Garden 8 = KillZ), the DormantCoast
  ones are a QA artefact. So `FLOORNODE-CHECK FAIL` means "look", not "hole": acceptance file after a client drop.
  **Task 3, rebake.sh with the floor guard:** one real run from `takeover/floor2/rb/` (origin's rebake.sh, steps
  closure,cook,pak, FR-Aycombohon, 08:34-08:43Z, 522 s, rc 0, umap and live pak unchanged, pak to `rb/out/`): status has
  `NAV-CHECK OK on_nav=21/22` and `FLOOR-CHECK FAIL fall=10 deep=0 high=1 [obj:1 pickup:10]`, `buildwarn_lines.sh` turns it
  into the buildwarn line (`rb/rb.log`). floor_check changes since 0d4fa7b (all on origin, editor-run on host-a
  `fc2/floorcheck.log` tags _t3.._t5): pickup rule (3557646, 8267df3), nav sample by / in a wall (3557646, 996a175:
  FR-8-Ball-v02 nav FALL 81 -> 3 -> 0), status line cut at 300 (b14041f). TIE stays non-failing (one TIE in the sweep: FR-Grim, a powerup base where `Recon_Vol_KillZVolume_1` ties with `Recon_Vol_UTPainVolume3`; none at a start).
  FR-BrokenStreet after its rebake from lights still FAILs (5 red starts in `Recon_Vol_KillZVolume_1`; the 7 UTGameVolumes
  are not found by an overlap at their centre; its `VOLUME-BODIES INFO ... samples=0 before=0 after_rebuildvolumes=0`):
  whether that is true in the client is the collision agent's re-probe.
  **Sweep (read `floorcheck.log` only where `umap` = `published_umap`: host-a's content copies of host-b-built maps are old
  builds).** `python3 takeover/floor2/sweep_cat.py takeover/floor takeover/floor/ready.list` per host. Classes among
  ready maps: fallback objective at (0,9500,1628)/(0,-8400,640) (FR-8-Ball-v02, Basilica-v2, Blackstone-UC, Cheops,
  D-Day-v3, District-CUP, District-v5, FaceClassic-v04: the objective leg's known defect), KillZ above content
  (FR-CelticCavesV14: delivery point z 1340 under KillZ 1442; FR-CastleRush: 4 nav samples with their floor under KillZ
  -420), nav sample by a wall (false, fixed in 996a175: FR-8-Ball-v02, CastleTest03, Chopse, Crescendo, Downtown-v01,
  CastleRush 1), stray PlayerStart at the origin (CTF-EyeofRa58, deep 2279: `acceptfloor` candidate).
  **Snap leg (fe2a607 + d7dc827), check mode, nothing moved or saved (umap md5 equal):** host-a `snap/snapcheck.log`,
  host-b the same path. Objectives are found by class (`UTGameObjective`, exposed to python; rally points are objectives
  too). CTF-Face2-UT99_metal-4: blue base (lifted 520 -> 536 by the old leg) traced floor 520, nav 536: not moved; red
  base Z 520, floor 520. FR-Honeycomb: 10 objectives, 2 would have been raised by the old leg (delivery point 512 -> 812,
  rally point -276 -> -18): not moved; 2 of 18 starts answered by trace, 16 by nav, no lift. FR-citadel: 10 of 10 starts
  by trace, old leg would have raised the fallback delivery point 512 -> 2172. FR-HighRoad-UC / FR-FFwip7 (host-a copies
  of host-b builds): the 4 starts the convert lifted 23-54 uu have no traced floor within 300 uu and stay.
  **Mistakes of this agent, with state:** (1) 08:08Z host-b: the first FR-City / FR-Double_Loh_Heaven re-converts failed
  after 5 s (staged convert_map.sh could not source mapport_env.sh next to it). The reconvert script had already removed
  `<Map>_rebake.status` on host-b and appended two failed lines to host-a `batch59/results.tsv` (r25, rc 1); statuses put
  back from `reconvert-backup/<Map>/20261225T0808*/`, paks and umaps were never replaced (md5 equal). (2) The first
  client drops used node z + 20 (see above). (3) 12g cap on FR-DormantCoast's client (rc 137), rerun with 24g.
  **Landscape proofs (2fea33b from `takeover/floor2/stage/`, full re-convert, everything else live; `reconv.log` per host).**
  The operator installed d97f89b at 09:15Z, so both converts already ran the report-only patch leg (`placed 0 patches`).
  *FR-City* (host-b slot, id 25, 08:50-10:07Z, 4633 s, `RECONVERT OK`, pak c184760a1f64, FINISH_NOQ=1, still held):
  `LANDSCAPE Landscape_0 comps=12 scale=(128,128,256) [class default]`, mesh world (-15183,-15632,-2138)..(9009,16624,2184)
  (was x ..189), `LANDSCAPE-CHECK OK`. QA first run: nodes 20/263, all JumpStart/JumpEnd at z 3590-3980 (roof level; the
  street nodes are gone from the list), reach_fail 4 -> 0. floor_check: the tester's 9 points all OK (before: a b c f h i
  FALL, d e on a hole patch), `ShockAmmoPickup5` no longer FALL, left: fallback `UTRedFlagBase(0,9500,1628) high420`.
  Client f2-city2: pawn stands, Walking, hp 100 at all 9 points (z 106-179), in `UTGameVolume15`.
  *FR-CanyonWIP4* (host-a slot 1, id 3, 09:01-10:12Z, 4286 s, `RECONVERT OK`, pak 80c92178f8cc, record pending, not queued
  for the check: `touch batch59/checkq/FR-CanyonWIP4` when wanted): `Landscape_1 ... rot roll -2.8125`, mesh z -1870..690
  (was flat-rooted), QA nodes 75/304 (+40 patched) -> 1/304, reach_fail 9 -> 0, 0 patches. Client f2-cany1: pawn stands at
  the 8 previously floorless nodes tried AND at the one the QA still names (`UTPathNode_392.JumpStart` (1854,-2844,-840):
  pawn rests at -740 under the landscape surface, in a cave) = false positive, `acceptfloornodes` candidate. floor_check:
  fallback objectives + one nav sample whose floor is under KillZ -1220.
  *FR-Double_Loh_Heaven* (host-a slot 1, id 3, 10:21-11:48Z, 5204 s, `RECONVERT OK`, pak 8df0ba6d0f67, FINISH_NOQ=1, still
  held; built on host-a because host-b's slot got a 37-map nav pass: the record's host is host-a now, the claim's owner
  line still names host-b): two meshes / actors (`COLLISION_Landscape` = Landscape2 at (-9670,-36130)..(33730,7270),
  `COLLISION_Landscape_2` = Landscape_0 unchanged), `LANDSCAPE-CHECK OK actors=2 comps=66`; `QA-COLLISION: PASS`, nodes
  276/713 (+40 patched) -> 0/713, reach_fail 6 -> 0, GRID line_hits 55784 -> 116084; `FLOOR-CHECK OK points=4168`
  (before: 16 pickups over nothing); buildwarn empty. Client f2-dloh1: pawn stands, hp 100, at 8 of 8 nodes that were
  floorless (n178 over the moved landscape, 7 over Landscape_0, whose heights the second actor's had overwritten).
  Not built yet with the fix: FR-Kingscoast01, FR-MoonPatrol (held), FR-Mars (NOT held, no claim: actor `Terrain`, scale
  40,40,80), FR-U-Party (no variant: can be released). Install: `import_landscape.py` needs `landscape_xform.py` first
  (`install_legs.sh <host> 2fea33b landscape_xform.py import_landscape.py`; `xform_chain.py` is live already).
  A client start now and then dies with SIGSEGV at frame 0 before the map loads (f2-dd2, f2-city1): rerun.
  **Pickup rule of floor_check (263b723: reported, not failing):** client drops at the flagged pickups of five ready maps
  (f2-cresa, f2-citaa, f2-grima, f2-forta, f2-coasa): FR-Crescendo pawn STANDS at 3 of 4 (floor_check: nothing under them
  = a floor the commandlet does not see: not traced); jump pads launch the pawn (citadel, Grim, Fortress-V5); FR-citadel
  `PowerupBase_9` (-3375,2000) and `WeaponBase_29` (-5295,-29726) and FR-Coastal's two `BP_RallyPoint_Cable` points: pawn
  falls and dies (not reviewed further). So a D-Day-type hole is only `pickup_over_nothing=n` in the status.
  **Open / queued when this agent stopped (11:57Z):** host-a slot 1 runs the rest of the floor sweep (`takeover/floor/
  floorcheck.log`, tag _sw; stop = `touch takeover/floor/STOP`); host-b queue end: `takeover/floor2/job_qaflush.sh
  FR-DormantCoast` (read-only QA with 181504e's flush; result line `takeover/floor2/qa/qaflush.log`: expect GRID line_hits
  far above 6267 and nodes_nofloor far below 58). Not done: D-Day's missing floor piece traced to its leg; FR-Crescendo's
  unseen floor; node-oracle calibration; `MAPPORT_HOLEPATCH=remove` never run in an editor; snap leg run in write mode;
  FR-Kingscoast01 / MoonPatrol / Mars builds with the fix; acceptances (`acceptfloornodes` for FR-CanyonWIP4 n392,
  FR-Aquarium, FR-Fallen-v13/-v14 after a look; `acceptfloor` for CTF-EyeofRa58's stray start).
  FLOOR2-END
- **FR-Chopse client memory growth (worktree `chopsemem`; opened 06:15Z 2026-12-25; IN PROGRESS - updated after each finding).**
  CHOPSEMEM-BEGIN
  **VERDICT so far (07:30Z): NOT a FR-Chopse defect, not bot-related, not a converter matter - no reason from this to pull
  Chopse.** The same growth kills the client on STOCK FR-Fort (no pak, spectator, no bots, alone on the GPU) and in a plain
  session without `-benchmark/-fps/-csv*` flags and without console commands. It is a client-on-this-driver effect (host-a:
  Intel UHD 630, Mesa 25.2.8 ANV, `-RenderOffscreen`, container cap 12 GB): about 2-3 minutes of wall time after start the
  process gains 4-9 GB in 20-50 s. A windowed client on a player's machine is NOT covered by anything run here.
  Harness: host-a `/mnt/nvme/ut4/mapport/verify59-n3/chopsemem/` (`mem2.sh` = the score-gate client line + cap 12g / no swap /
  cpu-shares 256 / `--network none`, gate on other `ut4view-`/`ut4ct-` containers before the start, cgroup `memory.current` +
  `memory.stat` every 5 s in `runs/<run>/mem.log`, a frame marker every 150 frames; `NORMAL=1` = plain session stopped by name
  after SECS+25 s wall, `NOMARK=1` = no console commands; `dig2.py` = one row; `pace.py` = wall fps per 5 game s; `procw2.py`
  = read-only /proc watcher: anon regions by size, busiest threads, per-thread minor faults -> `runs/<run>/procw2.log`). Paks
  (md5): PUBLISHED 960e7a8efbb0 (sha256 aa51bf03... = the ready record), PROOF d84bb7c095b9 (nav-last).
  **Table (OBSERVED; MB = cgroup memory.current at game s 10/60/120/180/235 - for the two `normal` rows wall s; "ovl" = 5 s
  samples with another client on the GPU):**
  | run (start Z) | map / pak | setup | 10 | 60 | 120 | 180 | 235 | peak | wall s | ovl | killed |
  |---|---|---|---|---|---|---|---|---|---|---|---|
  | P-d 06:21 | Chopse proof | 6 bots, spectator, harness | 2454 | 2682 | 4034 | 10786 | 11822 | 11854 | 244 | 0 | no (433 MB under the cap) |
  | P-a 06:25 | Chopse proof | human pawn, no bots, 3 teleports | 2382 | 2697 | 3366 | 3471 | 3479 | 3480 | 415 | 71 | no |
  | U-cap 06:33 | Chopse published | human pawn, no bots, capture at game s 50 | 2068 | 2610 | 2744 | 2821 | 6775 | 6829 | 225 | 0 | no |
  | P-d-llm 06:42 | Chopse proof | 6 bots + `-LLM` + 2 memreports | 2147 | 2489 | 2715 | 3107 | 3394 | 3434 | 603 | 107 | no |
  | P-d-mr 07:01 | Chopse proof | 6 bots + 2 memreports | 1920 | 2624 | 2896 | 3194 | 5889 | 6194 | 515 | 84 | no |
  | Fort-heavy 07:09 | STOCK FR-Fort | spectator, no bots, harness | 3071 | 3617 | - | - | - | 12287 | 203 | 0 | YES at game s 90 |
  | Fort-heavy-wait 07:13 | STOCK FR-Fort | same (repeat) | 4229 | 7324 | - | - | - | 12287 | 267 | 33 | YES at game s 90 |
  | Fort-wait 07:17 | STOCK FR-Fort | same + `r.Vulkan.WaitForIdleOnSubmit 1` (frame 20) | 3313 | 4471 | - | - | - | 12287 | 149 | 0 | YES at game s 75 |
  | Fort-normal 07:20 | STOCK FR-Fort | PLAIN session, spectator, no bots | 1561 | 3286 | 3444 | - | - | 12244 | 170 | 0 | YES at wall 170 s |
  | U-b-normal 07:23 | Chopse published | PLAIN session, spectator, no bots | 1210 | 2108 | 2351 | 4974 | 10359 | 12287 | 251 | 2 | YES at wall 251 s |
  | U-b 07:27 | Chopse published | spectator, no bots, harness | 1895 | 2178 | 2274 | 2341 | 2431 | 2432 | 529 | 102 | no (PSOPrec threads still busy at the end) |
  | Fort-noprecache 07:36 | STOCK FR-Fort | PLAIN session + `-dpcvars=r.PSOPrecaching=0` | 1133 | 2555 | 2564 | 2599 | 2619 | 2624 | 267 | 2 | no (stopped by me at 267 s) |
  | P-d-noprecache 07:51 | Chopse proof | 6 bots, harness + `-dpcvars=r.PSOPrecaching=0` | 2944 | 6264 | 9784 | 9883 | 9555 | 9974 | 199 | 0 | no; grows from the first seconds, plateau ~9.9 GB |
  | U-d2 07:54 | Chopse published | 6 bots, spectator, harness | 2044 | 2733 | 4470 | 6010 | 6018 | 6450 | 380 | 47 | no; +3.3 GB at game s 100-170, then flat |
  (U-d 06:25, published 6 bots: client crashed at startup, rc 139 after 12 s; the repeat U-d2 ran. Fort-heavy / Fort-heavy-wait:
  their frame-1/2 console commands were never executed - first executed frame is 20 - so both are plain stock harness runs.)
  **What grows (OBSERVED).** Not the log (stdout 330 KB per match). Not UObjects (`obj list` at game s 50 / 200 in P-d: 70,458
  -> 70,626 objects, 41.1 MB). Not UE's heap and not UE-tracked GPU memory: P-d-mr `memreport -full` before / during a burst
  (07:03:36Z / 07:09:36Z): process physical 1910 -> 3929 MB, FMallocBinned2 "Total allocated from OS" 656 -> 700 MB, RHI
  Vulkan allocations 526 -> 814 MB; at exit the RHI reports 0.9-1.1 GB device memory in every run (container at 3.4 or 11.8
  GB). The growth is glibc-malloc memory: 64 MB anon regions (malloc arenas) 61 x 759 MB -> 97 x 3409 MB in 45 s (U-b-normal
  `procw2.log`), plus shmem (+1.5-2 GB) - i.e. memory allocated by non-UE code in the process: the Vulkan driver.
  **When (OBSERVED).** For the whole first part of every run the eight `PSOPrec-Pool` threads (UE PSO precaching: pipelines
  compiled through the driver) are the busiest threads and memory is flat; the burst starts within ~10 s of those threads
  going idle (U-b-normal: busy until 07:25:32Z, idle at 07:25:41Z, +1.1 GB by 07:25:51Z), and the threads that then fault the
  new memory in are the task-graph `Foreground Worker` threads (60-97 k minor faults per 4 s each), then Background workers.
  Runs slowed by other clients reach that point later or not at all within the match (P-d-llm, P-d-mr) - that, not bots and
  not the map, is why some runs stayed flat. REFUTED: "frames pile up behind a slow GPU" (`r.Vulkan.WaitForIdleOnSubmit 1` =
  vkDeviceWaitIdle after every submit: Fort-wait still killed); "harness/CSV profiler" (plain sessions killed); "bots" (no
  bots in 5 of the killed/growing runs); "PSO precaching itself is the leak" (precaching OFF: the static stock spectator
  session stays flat at 2.6 GB, but the 6-bot Chopse match then grows from the first seconds to 9.9 GB - the same Foreground
  Worker threads fault the memory in while pipelines are created at draw time: 300+ creation hitches instead of 150).
  **Reading (INFERRED from the above; no stack traces possible here - no sudo for perf, no gdb in the image, client has no
  symbols):** the memory is taken inside the Vulkan driver while pipelines are created on the task-graph Foreground Worker
  threads (run-time pipeline creation; with precaching on, that phase starts when the precache pool has finished, which is
  why the burst comes 2-3 wall minutes in, later when the host is busy). It stops at a plateau when the creations are done
  (6.0 / 6.8 / 9.9 GB seen) unless the 12 GB cap is hit first (stock FR-Fort: 4 of 4). Map content only decides how many
  pipelines are needed (bots, weapons, effects on screen), so every map is exposed; FR-Chopse was just the first one seen.
  **State 08:23Z (superseded by the 09:01Z state below): chains and watchers stopped by PID; no hold, pull, record or map touched.**
  NOT RUN (the gate never opened in 27 min - other clients held host-a's GPU back to back): (1) the FR-andAction 6-bot
  control in this harness (scoring2's numbers stand: alone and slow 1.8 -> 2.9 GB, overlapped killed at 8.7 GB); (2) 1-2 bots;
  (3) `NORMAL=1 DOCKER_ENV="-e MALLOC_ARENA_MAX=1" bash mem3.sh Fort-arena1 FR-Fort - 240
  "?Game=FlagRun?BotFill=0?ForceNoBots=1?SpectatorOnly=1" ""` (plain stock session, died 4 of 4 without the variable: flat
  = the driver's transient compile memory is only being retained in per-thread malloc arenas; still growing = it is held).
  FOR THE CLIENT OWNER, not the converter: a real windowed client on Intel/Mesa has to be watched for the same 2-3 minute
  jump (resident memory of the game process) before this is called harness-only; the bot-match gate and the check clients on
  an integrated GPU need headroom or a cap-aware verdict (they already report `killed`), since any map can reach 12 GB.
  **Malloc environment tests (coordinator's request; 08:25-09:00Z; OBSERVED). RESULT: no glibc malloc setting keeps the plain
  stock session flat on host-a; and host-b does not reproduce the kill at all.** All rows: PLAIN stock FR-Fort session (no
  benchmark/profiler flags, no console commands), spectator and no bots unless said, MB at wall s 10/60/120/180/240:
  | run (start Z) | host | setting | 10 | 60 | 120 | 180 | 240 | peak | wall s | ovl | killed at the cap |
  |---|---|---|---|---|---|---|---|---|---|---|---|
  | Fort-normal-n2 08:25 | host-b | none (baseline) | 2811 | 3557 | 3600 | 3786 | 3773 | 4075 | 326 | 22 | NO (stopped by me); PSOPrec threads idle from ~150 s, no burst |
  | Fort-arena1 08:42 | host-a | `MALLOC_ARENA_MAX=1` | 1103 | - | - | - | - | 1103 | 10 | 0 | no result: startup SIGSEGV rc 139 (same stack as U-d 06:25, which had no env) |
  | Fort-trim 08:42 | host-a | `MALLOC_TRIM_THRESHOLD_=134217728` | 1494 | 3282 | 3427 | - | - | 12287 | 159 | 0 | YES 159 s |
  | Fort-bots-np-arena1 08:45 | host-a | 6 bots + `r.PSOPrecaching=0` + `MALLOC_ARENA_MAX=1` | 1591 | 4284 | 10462 | 12108 | 12287 | 12288 | 240 | 47 | YES 240 s |
  | Fort-arena1b 08:50 | host-a | `MALLOC_ARENA_MAX=1` | 1705 | 3484 | 3708 | 4618 | 4531 | 11922 | 277 | 0 | YES 277 s (burst at ~270 s: 4.5 -> 11.9 GB in 30 s) |
  | Fort-arena1-trim 08:54 | host-a | both | 1335 | 2149 | 2627 | 2925 | 3008 | 4902 | 331 | 48 | not within 331 s (stopped by me; slowed by overlap, 3.0 -> 4.9 GB in the last 30 s) - NOT a pass |
  With one arena the burst only comes later (single malloc lock) and the memory sits in ONE anon region (7.7 GB of 7.8 GB
  anon at the last sample of Fort-arena1b): it is held by the driver side, not scattered free space in per-thread arenas, so
  arena/trim settings cannot return it. The variable reached the game process in every run (`runs/<run>/environ.txt`, read
  from `/proc/<pid>/environ`); passed as `docker run -e` (`mem3.sh`, `DOCKER_ENV`). The published launcher `ut4-play` sets no
  environment; the Linux game is exec'd at its line 291 (`cd "$(dirname "$GAME")" && exec "$GAME" ...`). Frame times: a plain
  session logs none; not measured. NOT RUN: `MALLOC_ARENA_MAX=2`, the Chopse-proof bots run (pointless after the rows above).
  **host-b vs host-a (one baseline against 4 kills of 4):** same image, same client build, same Mesa 25.2.8; host-b Iris Xe
  (RPL-P, i7-1360P), host-a UHD 630 (CML GT2). The growth looks specific to host-a's GPU generation/driver path. host-b files:
  `/mnt/nvme/ut4/mapport/verify59/chopsemem/` (the "do not use host-b's GPU" rule was lifted for this by the coordinator's
  message at ~08:24Z). The only setting that kept a host-a session flat is `r.PSOPrecaching=0` on a static stock spectator
  view (2.6 GB, 267 s); with 6 bots it does not (9.9 GB plateau on Chopse, cap on FR-Fort).
  **State 09:01Z: nothing of mine runs on host-a or host-b.**
  CHOPSEMEM-END
- **FR-BrokenStreet: the attackers die in a KillZVolume, the floor is fine (06:20Z 12-25, agent `coll`; client-proven,
  pak 5b6bf67c, host-b `verify59/gamevol` runs `coll-bs1`, `coll-bs2`, `coll-bs3`: `digest_<run>.txt`).**
  The three floor actors (Floor25, Floor26, Floor30) use `/Engine/MapTemplates/SM_Template_Map_Floor`, the 5.9 engine
  mesh, which has one convex prim (so leg 11.5 rightly "kept authored simple"); the pak ships that engine package. A pawn
  dropped on Floor25/26 (z 20) walks. At a red start or on Floor30 (z -514) it is dead 4 frames after the teleport; with
  the single console change `set KillZVolume Priority -2000000` it stands there (z -403, MOVE_Walking, hp 100). The
  killer is the author's `KillZVolume_1`, a slab z -468..-268 over the whole map (centre (15400,12015,-368), brush
  56680 x 31145 x 200, scale 1.5 x 2.75); a standing pawn's centre in the red room is inside it. The author's
  `UTGameVolume11` "Attacker Base" (team 0, team-safe, z -619..1368) contains the five red starts, both volumes have
  Priority 0. In this build the pawn's volume there is DefaultPhysicsVolume and `lastGameVol=None` even with the kill
  volume out of play, and `KillZVolume Priority -5` (game volumes 0) still kills: the game volume does not register a
  pawn there. **Open (coordinator queued a rebake from lights for the volume bodies; then repeat `coll-bs1`'s points):**
  if the pawn still dies with `lastGameVol` set, it is the equal-priority tie: rule proposed = Priority +1 on a
  UTGameVolume that overlaps a KillZVolume and contains a PlayerStart (volume leg; not written).
  **For the floor-guard agent (worktree `floor`): what each query said on this map.**
  `<Map>_fcoll.txt` ray check (plain commandlet, leg 11.5, complex line trace 120 above to 250 below each start): first
  convert "MISS" x5 at the red starts, where the floor exists and collides in the client. Probe today (plain commandlet,
  `line_trace_single`, 120 above to 2000 below, complex and simple): red starts HIT Floor30 at z -514 in both modes;
  the six blue starts at (-7168..-4960, 21713, 137) NO HIT in either mode, where the client's blue team stands and plays
  (their ground is not a static mesh actor; the commandlet does not see it). FR-ChurchAttackA3: 4 "MISS" starts stand in
  the client (floor 260 uu below the authored height). So a commandlet trace is wrong in both directions and a fixed
  250 uu window is wrong too. What I had in mind: run under the ticking editor (`run_editor_mainloop.sh`, as
  `collision_qa.py` does; its sweeps work there), on the FINAL map (after landscape 11.7 and the volume bodies), for
  every PlayerStart and objective: capsule sweep from the start down to KillZ; FAIL when nothing is hit above KillZ; and
  separately FAIL when the start or the landing point lies inside a KillZVolume / pain volume and no team game volume
  (UTGameVolume with a body) of at least that priority contains it: that second test is the one that would have caught
  this map, the first would not. The editor still is not the client (cooked collision), so a client drop is the proof.
  Scripts (read-only editor probes, write only their status file): repo `tools/batch59/ground_probe.py` (env
  `MAPPORT_PROBE_POINTS="x,y,z;..."`, `MAPPORT_PROBE_STARTS=1`: multi-hit trace complex / simple per point, actor, mesh,
  prims, flag, profile, and every static mesh whose bounds cover the point), host-a
  `work-mapport/takeover/fcoll/floor_probe.py` + `floor_probe.txt` (the BrokenStreet run), host-b
  `mapport-w/work-mapport/fcoll/ground_FR-City.txt` (FR-City's dying points; queued, see below). Client side:
  `gamevol/tools/gv.sh <run> <Map> <pak> "label:x y z"...` with `PRE="set KillZVolume Priority -2000000"`.
  **Sweep of all `_fcoll.txt` for MISS lines (starts only; treat as hints, see above):** host-a FR-AlphainSpain 5/14,
  FR-Ashes01 1/21, FR-BrokenStreet 5/11, FR-Canyon_MMT 6/14, FR-ChurchAttackA3 4/8 (false), FR-Cliffhanger 3/10,
  FR-DormantCoast 1/11; host-b FR-Gardens01 1/21 (+ the same Cliffhanger / DormantCoast logs).
- **Collision copies at rebake time (dec4a23, pushed, NOT installed; proof running on FR-ChurchAttackA3, host-a slot 2).**
  A map converted before 0f5cd87 references stock mesh paths and relies on the tree file carrying the flag; rebake.sh
  runs no collision leg, so once a tree file is restored a rebake cooks the mesh without collision (confirmed:
  FR-ChurchAttackA3's 3 flagged meshes are in its closure and pak at their stock paths). `force_collision.py` with
  `MAPPORT_FCOLL_COPY_ONLY=1` does only copy + repoint for StaticMeshActors on a stock mesh that has neither simple
  collision nor the flag (no profile, no liquid change, no in-place edit; list extended; map saved only when
  repointed); rebake.sh calls it at the top of the prep step (`MAPPORT_FCOLL_REBAKE=0` = off; a failure does not stop
  the rebake; status line `FORCE-COLLISION copies= reused= ... mode=copy-only`, statuses `<Map>_fcollfix.txt`). While
  the tree file is still edited the step finds nothing; after the restore it moves the map onto copies. Order:
  install, then restore. First result on FR-ChurchAttackA3 (its 3 tree files restored 04:58Z, staged leg from
  `takeover/fcoll/stage/`): `copies=3 reused=0 not_fixed=0 repointed_components=15`. Verdict (QA before/after, tree
  hashes, client) pending: `takeover/fcoll/job_migrate_FR-ChurchAttackA3.out`, `FR-ChurchAttackA3_cqa_after.txt`;
  backup `takeover/fcoll/backup/FR-ChurchAttackA3/`. At risk until installed + rebaked (stock meshes that ship in
  the pak): host-a FR-ChurchAttackA3 (+ verify FR-District-CUP, FR-Foundry-WIP6, FR-Gardens02); host-b FR-City 19,
  FR-Emberstorm 10, FR-CWLv9d 8, FR-Crescendo 5, FR-Diesel 4, FR-DormantCoast 2, FR-Downtown-v01 1, FR-EternalCave-V5 1,
  FR-Fortress-V5 1, FR-Fallen-v13 1, FR-Fallen-v14 1. Do not restore the remaining category (d) files before that.
- **Gap classes (floor/collision): symptom, converter cause, fix, guard** (standing rule, user via coordinator 05:40Z
  2026-12-25: a gap or floor/collision bug found in ONE map is traced to its CONVERTER cause and fixed there for every map;
  one row per class here; owner of the table = the floor agent, since 06:20Z 12-25 its successor: worktree `ut4-mc-wt/floor2`, host dirs `takeover/floor2/`, client runs host-a `verify59-n3/floor2/`).
  | class | symptom | converter cause | fix | guard |
  |---|---|---|---|---|
  | missing volume bodies | pawn walks/falls through blocking volumes, kill/pain volumes without effect | the 5.9 T3D import (EditorObject.cpp) skips volume brush bodies | 5282295 + rebake.sh volume step after every lights step (ed6848e), installed | `VOLUME-BODIES FAIL` + client drop test (`bv2/drop.sh`) |
  | first-actor drop | the first actor of the T3D is lost | 6c5279f, installed | 6c5279f | `ACTOR-CHECK FAIL` |
  | dead nav | bots stand "Lost", no captures | nav build was not the last save of the map | 652655c + 4ae640f (NOT installed) | `NAV-CHECK FAIL` + bot-match gate (`batch59_score_check.sh`) |
  | arena nav box | the graph step runs into its 3600 s limit, or the graph has 3 to 15 times the author's nodes | the level carries `NavMeshBounds_Arena` (box over every static mesh) although the source has its own NavMeshBoundsVolumes; a repair kept the first build's box (FR-Decimatus-Beta005W: 240 Tuu3, 6754 nodes against 451; 31 levels were built with that box) | NEW BRANCH `nav-bounds-guard` (NOT installed): `nav_bounds_guard.py`, guard in `nav_editor_build.py` before the wait, refresh in `rebake.sh` nav_build | `NAV-BOUNDS-CHECK FAIL` before the wait (the bounds are refreshed with build_navmesh.py, graph built once more) + `NAV-NODES-CHECK WARN` when the count is outside 0.5 .. 2.0 x the author's (`test_nav_bounds_guard.py`) |
  | KillZ above authored content | pawn dies on authored ground | converted KillZ derived from the lowest start, not from the source | cbc2d7a (NOT installed) | `FLOOR-CHECK` (FALL "point below KillZ") |
  | missing Blueprint floors (FR-Aycombohon doors) | pit where a Blueprint actor was the floor | Blueprint actors with mesh components are not built | `restore_bp_actors.py` (NOT installed, other agent) | `FLOOR-CHECK` at the objectives/pickups; ROUTE-CHECK (sketch in KNOWN GAP 05:10Z) |
  | kill volume over a start (FR-BrokenStreet) | 5 red starts die 4 frames after spawn; the floor is there (editor sweep: Floor30 z -514, 1 convex; client stands once the volume is out of play) | = missing volume bodies: author's `KillZVolume_1` slab (z -468..-268, whole map) was rebuilt with a body, the "Attacker Base" UTGameVolume that takes the pawn in 4.15 has none | rebake from lights (volume step), queued by agent `coll`; if a tie remains: Priority +1 on a game volume that holds a start (not written) | `FLOOR-CHECK` FALL "kill volume" / TIE; `VOLUME-BODIES` |
  | landscape root transform lost (FR-City street, FR-CanyonWIP4, FR-Double_Loh_Heaven, FR-Kingscoast01, FR-MoonPatrol, FR-Mars) | ground missing or misplaced over part of the map (City: void east of x=189, pawn falls to KillZ; QA `nodes_nofloor` 18/263, 75/304, 276/713) | the landscape leg placed every component under ONE root taken from the dumper's `landheights` json (rootLoc/rootScale, no rotation): (a) root without RelativeScale3D = class default 128,128,256 (ALandscapeProxy ctor), dumped as 100,100,100: City ends at x 189 instead of 9009; (b) root rotation dropped: CanyonWIP4 roll -2.8125, MoonPatrol yaw -135, Double_Loh `Landscape2` yaw -180; (c) several Landscape actors under the first root: Double_Loh 33+33, Kingscoast01 64+64 (FR-Diofra has two actors with the same root: unaffected); (d) the dumper reads the root only of an actor whose NAME starts with Landscape: FR-Mars' is `Terrain`, scale 40,40,80, built at 100 | 2fea33b `import_landscape.py` + `landscape_xform.py` (each component under its own actor's root from the level dump `<Map>-actors.json`; one mesh + `COLLISION_Landscape[_n]` per actor; unit test `test_landscape_xform.py`; all-sources scan `tools/batch59/landscape_scan.py <mapsrc-out>`: 7 of 30 landscape maps have a variant, FR-U-Party and FR-DormantCoast do not), dumper constant 020f740 (source only). NOT installed; needs a RE-CONVERT of each map. Proven by re-convert + QA + floor_check + client drops: FR-City (variant a), FR-CanyonWIP4 (b), FR-Double_Loh_Heaven (c): floor2 block | `LANDSCAPE-CHECK OK/FAIL` in `<Map>_land.txt` (FAIL reaches buildwarn through `qa_findings.py`); `FLOORNODE-CHECK`; `FLOOR-CHECK` |
  | invisible hole patches | pawn stands only on `HolePatch_N` cubes (500 x 500 x 30, hidden, BlockAll) over missing ground (City d/e); 32 built maps carry 1-40 of them, 12 of those have a ready record (list: host-a `takeover/floor2/t2/impact_status.tsv`) | `patch_nofloor.py` (leg 15.6) patched the first 40 no-floor nodes of the collision QA, silently, at the nav-projected height (FR-Aquarium: patch 308 uu ABOVE its node) | d97f89b: the leg is report-only by default (`MAPPORT_HOLEPATCH=1` = old behaviour, `=remove` destroys the actors); existing patches stay through a rebake from lights (the restore removes only lights/fog/PPV) and go with a re-convert. NOT installed | `FLOORNODE-CHECK FAIL n of N author path nodes have no pawn floor: names` and `HOLEPATCH-CHECK FAIL k ...` (`qa_findings.py` from `<Map>_cqa.txt` / `_patchnf.txt`, added to every buildwarn by `buildwarn_lines.sh`); acceptance `claims/<Map>/acceptfloornodes` (first line = reason; `batch59_check.sh` 591051d) |
  | collision QA blind to a big mesh (FR-DormantCoast) | QA `nodes_nofloor` 58/278, 40 hole patches, `GRID line_hits=6267` of 243176, where the client pawn stands on the landscape (6 of 6 points) | INFERRED: `collision_qa.py` probes 120 ticks after the load without flushing asset compilation; the 1,016,064-triangle landscape mesh has no body yet | NOT WRITTEN: `ue.world_ready_for_traces()` at the top of `run_probes()`, then the QA once on FR-DormantCoast | `GRID line_hits` far below the landscape's cell count; `acceptfloornodes` until fixed |
  | node oracle counts points in the air | `FLOORNODE-CHECK FAIL` 1-20 on maps where the pawn lands alive 240-720 uu lower (Aquarium 1, Garden 3, Fallen-v13 5; City's 20 roof-level points and CanyonWIP4's cave node untested / false) | the oracle's points are reach-spec JumpStart/JumpEnd (cooked path nodes have no location), swept only 300 uu down; a cave under the landscape starts the sweep above the roof | NOT WRITTEN (calibration): the finding holds for a look; accept per map after a client drop | `claims/<Map>/acceptfloornodes` |
  | BSP floor dropped by the stair deconflict (FR-D-Day-v3; 31 builds lost 1-2969 BSP triangles: FLOOR3 block) | pawn dies at the armor pickup in "Storage" and along y 2709; stands 500 uu away; the floor is neither drawn nor solid | `rebuild_bsp_textured.py` STAIR-DECONFLICT drops floor-like BSP polys whose centroid is in the box of a mesh NAMED stairs/stair/ramp/step (D-Day: 23 `SM_WR_StraightRampCap_500` wall caps); the source collides on every level-model node | 9b0f43d: drop off by default, matches reported (NOT installed; D-Day re-convert queued) | leg line `STAIR-DECONFLICT kept n`; offline `tools/batch59/bsp_tri_loss.py`; `FLOORNODE-CHECK` | `FLOOR-CHECK FAIL ... PICKUP:RESTORED_ArmorBase3` (pickup rule 8267df3) |
  | KillZ above authored content, new members | FR-Garden: 8 pond nodes die (KillZ -70, source has none); FR-CelticCavesV14: delivery point z 1340 under KillZ 1442; FR-CastleRush, FR-CanyonWIP4: nav floor under KillZ | `auto_killz.py` (row above) | cbc2d7a (other agent, NOT installed) | `FLOOR-CHECK` "point below KillZ" / "nothing above KillZ" |
  | blind commandlet traces | legs decide on traces that return nothing | a `-run=pythonscript` commandlet never ticks: level meshes have no physics body until asset compilation is flushed (FR-BrokenStreet 0 of 400 actors answer, 396 after `AutomationLibrary.finish_loading_before_screenshot()`; a second load does not help) | `ue_compat.world_ready_for_traces(world, log)` 0aacbb8 (NOT installed); legs still to call it: `bsp_collision_probe.py` (false BAKE-CHECK FAIL possible), `snap_gameplay_actors.py` (trace path dead, navmesh fallback only), `rebuild_volumes.py` ("before=" count), `tools/batch59/ground_probe.py` (its FR-City run: no hit at 9 of 9 points); `force_collision.py` traces after save + reload (unverified); ticking legs are fine (`collision_qa.py`, `volume_contain.py`, blitz gates) | the "collision scene: a of n ... after the compile flush" line; `FLOOR-CHECK NA` when under half answer |
  **`FLOOR-CHECK` = `floor_check.py`** (read-only pythonscript commandlet on the final saved map, about 40-110 s; origin 0d4fa7b, rebake.sh
  hunk 65e6406, leg 11.5 wording b72c64c: NOT installed; install needs `ue_compat.py floor_check.py rebake.sh force_collision.py`
  together). Query: UTCharacter's capsule (40 x 108) swept down on SIMPLE collision, profile Pawn, from every PlayerStart,
  objective, pickup base and from grid samples of the saved nav mesh that a walking path from a start reaches, to KillZ;
  physics volume by body overlap, highest Priority. FALL = nothing above KillZ or a kill volume (KillZVolume, pain >= 100/s);
  DEEP = drop > 1337 uu (MaxSafeFallSpeed 2400, gravity 2154: first fall damage; terminal velocity 4000 never kills a 100 hp
  pawn, so "survivable" alone would pass everything that lands); HIGH = objective > 300 uu above its ground (Aycombohon's
  delivery point: 521 over the pit, pawn lands alive = client); HOLE (nav surface without pawn floor), TIE (kill volume tied
  with a harmless one) are reported only. Validation against the client (published umaps): FR-City 9 of 9 tester points
  (a,b,c,f,h,i FALL; d,e on HolePatch_35; g on the landscape), FR-ChurchAttackA3 starts OK (floor 260 below), FR-Ashes01 OK,
  FR-andAction OK, FR-Aycombohon delivery point lands 541 lower (client -310) -> HIGH with 0d4fa7b (not yet re-run),
  FR-BrokenStreet floor present under all starts (client agrees) - its kill-volume FALL is NOT yet observed (the volume code
  was added after the run; re-run queued behind the map's rebake, so the pre-rebake verdict needs the backup umap).
  Open on the guard: pickup bases over nothing fail the map (BrokenStreet ArmorBase4, Aycombohon 4, City ShockAmmoPickup5,
  Church jump pad 1820 up): unreviewed, `MAPPORT_FLOOR_PICKUP_FAIL=0` makes them info; the 24 "fallback" flag bases fail as
  DEEP/FALL (true defect, maps held). Author path nodes: `nav.json.gz` nodes have poly refs and no positions; only reach
  specs carry points (`JumpStart`, what `collision_qa.py` names in NODE-FAIL lines) - not used by floor_check yet.
  **Queued, read-only, at the END of both rerun queues:** host-a slot 1 `job_floor.sh` (BrokenStreet, Aycombohon, ChurchAttackA3,
  tag `_v2`) then `job_sweep.sh`; host-b `job_sweep.sh` (ready maps first, marker line `SWEEP READY-DONE`). Results: one line per
  map in `work-mapport/takeover/floor/floorcheck.log` on each host, points in `<Map>_floorcheck_sw.tsv`; stop = `touch
  takeover/floor/STOP`. Nobody has read the sweep yet. Client tools of this agent: host-b `verify59/floor/` (run `floor-bs1`).
  **Not done:** FLOORNODE-CHECK from the QA's `nodes_nofloor`, HOLEPATCH-CHECK, the landscape fix and its proofs, the
  one-line `world_ready_for_traces` calls per leg, client drop on FR-Double_Loh_Heaven (file evidence says half its ground is missing).
- **Collision leg 11.5 no longer edits tree meshes (04:55Z 12-25, commit 0f5cd87; installed on host-a and host-b with
  `install_legs.sh`: `collfix.py`, `force_collision.py`, `collision_localize.py`, in that order).**
  `force_collision.py` gave every StaticMeshActor mesh without simple collision the flag complex-as-simple ON THE MESH
  ASSET and saved it at its own path: a stock mesh of the shared tree was rewritten in place (10 packages host-a, 72 host-b;
  the tree-guard's category (d)). Now: a mesh the converter built (`ue_compat.converter_built`) keeps the in-place flag; an
  original of the tree is not written. The map gets or reuses `/Game/RecoveredMaps/CollFix/<Name>`, the flag goes on the
  copy, and the map's StaticMeshActor components are repointed (a construction-script component would be reported
  `NOT FIXED <actor> <mesh>` and counted; the leg only handles plain StaticMeshActors, so none so far).
  **One copy for both collision legs:** `collfix.py` (`copy_for`) is the only code that makes a CollFix copy;
  `collision_localize.py` (11.6) calls it too and skips a component that is already on a copy (`already_on_copy=N`), so no
  mesh is copied twice. A copy carries its source in the metadata tag `CollFixSrc`. Name: `CollFix/<leaf>` when free or
  already the copy of that source (tag; an untagged older copy counts when LOD0 triangles and bounds extent equal the
  source's), else `CollFix/<leaf>_<8 hex of sha1(source path)>` (two stock meshes with one leaf name). An existing copy
  that has the flag is NOT saved again (the old localize leg re-saved every clone for every map).
  Status (`<Map>_fcoll.txt`): `FCOLL-COPY <stock> -> <copy> (made|reused)`, `FORCE-COLLISION copies=N reused=M
  inplace_converter_built=K not_fixed=U repointed_components=R mode=copy`; `<Map>_cloc.txt`: `clones=.. already_on_copy=..
  (copies made=.. reused=.. name_clash=..)`. `<Map>-collision-modified.txt` now lists what was written or is used (the
  copies and converter-built meshes edited in place); `<Map>-collfix-created.txt` lists every CollFix package the map's
  StaticMeshActors use after 11.6. The hand-off carries the copies (they are `/Game/RecoveredMaps` closure packages; an
  in-place edit of a `/Game/RestrictedAssets` mesh never reached the Windows / Mac cooks).
  **Emergency switch (dirties the tree again):** `MAPPORT_FCOLL_INPLACE=1`, or a file `work-mapport/FCOLL_INPLACE` while
  the variable is unset. `MAPPORT_FCOLL_INPLACE=0` forces copy mode even with the file.
  **Behaviour that changed with it:** a stock mesh that is in the client's base pak and had no collision used to be solid
  only in the editor (the tree edit could not ship) unless 11.6 cloned it; 11.6 keeps "authentic no-collision" meshes
  (4.15 truth) pass-through. 11.5 now copies before 11.6 looks, so such a mesh is solid in the client too, as it already
  was on every platform whose base list lacks it (FR-Coastal: `Sand/Meshes/Debris01`, `Debris_Wall01`, `Doorway2` were
  solid on Linux, "authentic no-collision" for the Mac list). If authenticity should win, move the truth test into 11.5.
  **Proof, FR-Coastal (host-a, full re-convert through slot 2, `tools/batch59/reconvert_map.sh`, 5373 s):** before the run
  `Outside/Meshes/Gate/SM_Castle_Gate_Whole_Window` restored from the snapshot (the other four category (d) files of this
  map already equalled it). `FORCE-COLLISION copies=4 reused=1 inplace_converter_built=0 not_fixed=0
  repointed_components=12`, floor rays 20/20; 11.6 `clones=3 already_on_copy=5 copies made=0 reused=3 name_clash=0`.
  Collision QA identical to the in-place build (`QA-COLLISION: PASS`, grid 83160 cells / 7434 hits / 0 pass-through / 4
  hover, nodes 0/149, reach 0/316; census "authentic-nocoll allowed" 9 -> 6 because three of them are now on copies).
  Client: PASS, 0 missing, 0 unbuilt, dark 0.01/0.00, ready, 0 `SpawnActor failed because of collision` (same as before).
  Pak response file and re-staged hand-off hold all 8 CollFix copies; the five stock files are byte-identical to the
  snapshot after the build (sha256). Record: ready before and after; notes went from none to the checker's automatic
  "known client gap: editor plugin material; checked with client ..."; the Mac pak is `.stale` until the Mac loop recooks.
  Backup of the previous build: host-a `work-mapport/takeover/fcoll/backup/FR-Coastal/` (paks, record, claim files, umap,
  built data, leg statuses, cooked hashes, hand-off closure; the edited tree file under `tree-edited/`), contact sheet
  host-b `batch59check/fcoll-backup/FR-Coastal/`.
  **Not done (tree-repair agent):** the other maps' category (d) files are still edited in both trees; restore them from
  the snapshot now that the leg is installed. A map built earlier keeps its old pak (stock path with the flag) until it
  is re-converted; only a re-convert moves it onto copies.
  **Found on the way:** (1) older shared CollFix copies have been rewritten in place by later legs (normals / UV; they
  are 12 to 15 KB beside 77 to 97 KB stock files, and `SM_Sheet_500_N` exists with 10 different contents in 10 paks):
  shared copies are "converter-built" for those legs. (2) During the proof FR-D-Day-v3's rebuild ran with the first
  version of the copy test (vertex counts) and made 6 copies under hashed names (`SM_Shell_Crater_542f9cd6`, ...): harmless
  duplicates, that map only. (3) The two base-pak weapon meshes the old leg edited on host-b are author decoration in
  FR-Downtown-v01 only: one StaticMeshActor `S_Sniper_Rifle_5` (a rifle prop) and three `Sphere33/38/41` actors that use
  `SM_LinkBeam_Translucent` scaled (1.59, 0.8, 0.8) with NoCollision in the source. 11.6 had already cloned both to
  CollFix, so the client had solid copies; unchanged now. Note that 11.5 sets BlockAll on every StaticMeshActor component,
  so the author's NoCollision on those three spheres is overridden (old behaviour, not touched).
- **Pak path conflicts (`tools/batch59/pak_path_conflicts.py`, pure Python, read-only).** With several map paks mounted
  the client takes a package path from one pak for every map; this lists every package that two or more map paks carry
  with different content, per platform. TSV: platform, package, paks, distinct, kind (`stock` | `shared-copy` =
  under `RecoveredMaps/`, i.e. CollFix / MatFix), groups (`<hash12>: MapA,MapB | <hash12>: MapC`); stdout: paths in
  conflict, maps involved, worst maps; exit 1 when there are conflicts.
  host-a, all built maps' Linux closures (2 min, hashes the kept cooked files; with `--work` a map's own
  `<Map>-rebake-Linux.rsp` limits the tree to what its pak holds, else `--base-list` drops what the base pak ships):
  `cd /mnt/nvme/ut4/mapport && python3 ut4-map-converter/tools/batch59/pak_path_conflicts.py --recovered recovered
  --platform Linux --work work-mapport --base-list work-mapport/basepak-linux.txt --out conflicts_linux.tsv`
  **Result 2026-12-25 05:00Z, 59 Linux paks: 477 packages are in two or more paks, 42 in conflict (35 stock, 7 shared
  copies), 39 maps involved.** Worst: FR-CanyonWIP4 12 (10 stock), FR-City 10 (8), FR-Chill_V2 8 (4), FR-FudgeFactory 7
  (5), FR-Diesel 6 (5); FR-Emberstorm 4 (3), FR-Coastal 2 (1), FR-Aquarium 2 (2). (At 02:00Z, 51 paks: 25 = 16 + 9.) This
  is far below the audit's estimate (FR-City about 40, FR-CanyonWIP4 37): the scan counts a path only when two PAKS
  differ, not when a pak's stock package differs from the pristine tree. Lists: host-a
  `work-mapport/takeover/fcoll/conflicts_linux.tsv`, `conflicts_linux_before.tsv`.
  **Against published paks, per OS (publish host; nothing was run there):** save each pak's listing once,
  `UnrealPak <pak> -List > lists/<Plat>/<pak name>.txt` (Plat = Linux, Mac, Windows; the listing has a sha1 per entry),
  then `python3 pak_path_conflicts.py --pak-lists lists --out conflicts.tsv`. The map name is the pak name without
  `[-Recovered]-<Plat>NoEditor`. Any other listing works as `--rows file.tsv` (platform, pak, path, hash). The sha1 is
  of the stored entry, so compare only paks made by the same UnrealPak and compression settings.
- **host-d editor-worker test: DONE 07:23Z 2026-12-25, PASSED; worker NOT started (coordinator's go needed).** Agent worktree
  `ut4-mc-wt/host-d`; scripts `tools/batch59/rootless/` (README there: design, set-up, permanent-worker commands).
  One map, FR-CastleRush, built on host-d as a comparison (no claim/record/results/hand-off/check queue written on host-a).
  **Result.** Convert 41 min (host-a reference 42), warm rebake 5.4 min (bake 104 s, cook 96 s; host-a 129-143 s / 144-229 s);
  client check of the host-d pak on host-b = the reference pak's numbers (loaded, 0 missing, 0 unbuilt, dark 0.00/0.00, per-shot
  luma equal). Health: max 83 C in the health log (85 C on the guard's hottest sensor), PSI full max 0.53 %, min memavail
  9.4 GB, no log gap > 23 s, guard never tripped. Peak container memory under the 12 GB cap: convert 7.1 GiB, warm bake 7.5,
  cook 9.4 to 10.1, cold shader compile in the bake/cook 11.4 (13 workers; now capped at 5, cold peak with the cap untested).
  **Three things learned the hard way.** (1) The 5.9 bake needs the host render node: with Mesa llvmpipe it crashes
  (SIGSEGV at the first Vulkan compute pipeline); user allowed `/dev/dri` for the BAKE container only (relayed by the
  coordinator); on the AMD GPU the editor runs Vulkan bindless + SM6, host-b/host-a's Intel GPUs SM5, so the first bake compiled
  ~28 min of shaders that no other host has (now in host-d's local Zen cache, `uehome/`). (2) A cold DDC is unworkable (first
  cook not finished after 47 min): the shared DDC is mounted READ-ONLY over NFS (host-b's existing export, client-side `ro`);
  puts fail with a warning, new data stays local. (3) Content over NFS works (names-only view 9 MB, only `RecoveredMaps/`
  local; this map wrote 9 files / 22 MB there) but each editor leg starts 20 to 50 s slower than with the local copy.
  **State left on host-d** `/path/to/data/ut4-edworker/` (49 GB: `Content/` 39 GB local copy, `ue59-scratch/` 6 GB, `uehome/` 3.3 GB,
  `state/` logs + `state/test-FR-CastleRush/` the test's pak and leg logs): ready as ONE worker, id 77, 12g/12g, 8 cpus,
  cpu-shares 256, 5 shader workers, bake-only render node; legs = host-a's live set of 07:23Z (`in/legs.sha256`) with ONE local
  difference, `rebake.sh` + the default-off `MAPPORT_COOK_GPU` knob (repo commit of this entry); clone = host-a's ec57d88 +
  the default-off `MAPPORT_HANDOFF_PUSH` hook in `batch59_remote_lib.sh`. Docker: image `ut4-mapport-editor:mesa24` (493 MB,
  loaded by us), volumes `ut4nx-ue59`, `ut4nx-content`, `ut4nx-ddc` (read-only NFS definitions); no container, no process of
  ours running (guard, sampler stopped). Before: 27 images / 19 volumes; now 28 / 22.
  **Changed on host-b:** two runtime-only read-only exports to host-d (`/mnt/nvme/ut4/ue59`,
  `/mnt/nvme/ut4/mapport-w/Content`; added 04:27:51Z with `sudo exportfs -o ro,async,no_subtree_check,all_squash,anonuid=1000,
  anongid=1000 host-d:<path>`; no file in `/etc/exports*`, no package; they vanish at a host-b reboot, and the worker's
  preflight then fails closed). Remove: `sudo exportfs -u host-d:<path>` for both. Dir host-b
  `/mnt/nvme/ut4/mapport/verify59/host-d-test/` (check script, `ref/` and `nx/` runs). Nothing changed on host-a.
  **To start the worker (not done):** prerequisite: host-d has NO ssh key on host-a (`Permission denied (publickey)`; host-b
  works), `batch59_worker_remote.sh` needs it. Then on host-d: `cd /path/to/data/ut4-edworker && (setsid nohup bash
  rootless/rootless_guard.sh $PWD >> state/guard.out 2>&1 < /dev/null &) && . ./mapport_host.env && rm -f BATCH_STOP && export
  MAPPORT_HANDOFF=$PWD/handoff MAPPORT_HANDOFF_PUSH=user@host-b:/mnt/nvme/ut4/ddc-shared/handoff && (setsid nohup bash -c
  'echo $$ > state/build.pgid; exec nice -n 10 bash ut4-map-converter/batch59_worker_remote.sh 77 user@host-a
  /mnt/nvme/ut4/mapport nx' >> work-mapport/batch59/worker77.out 2>&1 < /dev/null &)`. Stop: `touch
  /path/to/data/ut4-edworker/BATCH_STOP`. Guard trip = `GUARD_TRIPPED` in the base dir, worker group ended, claim left on host-a
  (release by hand). UNTESTED: the remote worker loop itself on host-d, the hand-off push hook, the cook knob (3 lines).
  **Clean up everything:** `ssh host-d 'bash /path/to/data/ut4-edworker/rootless/rootless_worker_teardown.sh /path/to/data/ut4-edworker
  --purge'`, the two `exportfs -u` on host-b, `rm -rf` of `verify59/host-d-test`.
- **host-d worker RUNNING since 07:31Z 2026-12-25 (agent worktree `ut4-mc-wt/nxworker`; state 10:26Z).** ONE worker, id 77,
  label `nx`, base `/path/to/data/ut4-edworker`, list host-a `work-mapport/batch59/mass/1a_fr_host-d.txt` (made 07:29Z: the 26
  unclaimed FR maps of `batch59/list.txt` at or below the median bundle size 53.9 MiB, smallest first; the held three have
  claim dirs and are not in it), 12g/12g, 8 cpus, cpu-shares 256, 5 shader workers, render node in the bake container only.
  Knobs (in `rootless_host.env`, written into `mapport_host.env` by the set-up): `RL_COOK_MAXMB=3500` -> `MAPPORT_COOK_MAXMB`,
  `RL_MAX_BUNDLE_MB=23` -> `MAPPORT_MAX_BUNDLE_MB` (new, default off, 12eae00: `batch59_worker_remote.sh` does not claim a map
  whose mapsrc bundle on the batch host is larger than n MiB, or has none; log line `skip <Map>: bundle TOOBIG ..`; the map
  stays in the queue for other hosts). PIDs under `state/`: `build.pgid` (worker, its own process group), `guard.pid`,
  `peaks.pid` (sampler `rootless_peaks.sh`, `state/peaks.tsv`), `inspect.pid` (`state/inspect_loop.sh` -> `state/inspect.tsv`,
  one `docker inspect` line per container). Log `work-mapport/batch59/worker77.out`.
  **Found before the start:** host-d's clone (host-a's ec57d88) had a `batch59_worker_remote.sh` WITHOUT `MAPPORT_LIST_REMOTE`
  (dea3ef5 is later): the predecessor's start command would have worked `batch59/list.txt` in list order. Replaced from
  pushed commits by `git show <commit>:<file>` (logged in `in/clone.state`): `batch59_worker_remote.sh` 12eae00,
  `batch59_remote_lib.sh` f8302ed, `stage_handoff.sh` 12eae00 (= 8772f3a, writes `PAKSTEM`; host-b/host-a's live copies do not
  have it yet), `rootless/` 12eae00 + `rootless_peaks.sh` 6ae1870. Everything else in the clone = host-a's ec57d88. Legs:
  all 248 files of host-a's live set at 07:26Z hash-equal to host-d's except `rebake.sh`, which differs by exactly the
  `MAPPORT_COOK_GPU` hunk (host-a 4ae640f, no install since 05:51Z); nothing re-synced.
  **Hand-off push fix f8302ed:** the untested `MAPPORT_HANDOFF_PUSH` hook copied with `rsync -a`: folders arrived on host-b's
  share as group `users`, 755 (the share's own are group `pick`, 2775/664, and other users add `win64/` there). Now `-rltp
  --chmod=D2775,F664`, no group. FR-Station and FR-Theatre were pushed by the old form and corrected by hand (`chgrp -R pick`
  on host-b + a re-push with the new flags; SHA256SUMS verified); the worker was stopped by stop file after map 2 and
  restarted 09:25:12Z so that it runs the fixed function (FR-Sprint arrived correct).
  **First three maps** (all: build OK, results line, record pending, hand-off on host-b with PAKSTEM + STAGED and
  SHA256SUMS OK, check queue entry taken by host-b's loop; no guard trip, no OOM kill, no KILLED-LOWMEM retry). Memory =
  container "work" GiB (cgroup current minus inactive page cache, what `docker stats` shows) / anon GiB, 5 s samples.
  The kernel's `memory.peak` is useless here: it counts page cache and reads 12.0 GiB in EVERY cook (reclaimable).

  | map | bundle MiB | s convert / bake / cook / other / total | convert | bake | cook | max C | min memavail | check |
  |---|---|---|---|---|---|---|---|---|
  | FR-Station | 1.0 | 2115 / 412 / 103 / 597 / 3227 | n/a (1) | n/a (1) | n/a, ~9.7 inferred (1) | 84 | 10.95 GB (bake) | PASS loaded, missing 0, unbuilt 0, dark 0.00; record PENDING: audit HARD "unhandled actor class MatineeActor x1" |
  | FR-Theatre | 9.5 | 2515 / 228 / 120 / 700 / 3563 | 7.7 / 5.8 | 9.9 / 8.2 | 8.8 / 7.2 | 86 | 11.42 GB (bake) | PASS loaded, missing 0, unbuilt 0, dark 0.00; record READY |
  | FR-Sprint | 12.1 | 2444 / 259 / 104 / 743 / 3550 | 7.8 / 6.0 | 10.9 / 9.2 | 9.7 / 8.0 | 86 | 10.30 GB (bake) | PASS loaded, missing 0, unbuilt 0, dark 0.00 (host-a loop); record READY |

  (1) the sampler had only the with-cache columns during map 1 (with cache: convert 8.0, bake 10.6, cook 12.0 GiB); its
  cook figure is inferred from host memavail against FR-Theatre's cook. Whole run: hottest sensor 87 C (guard), 85 C in
  the health log; PSI full max 0.32 %; host swap used 506 -> 522 MB; GPU memory (vram+gtt, system RAM OUTSIDE the container
  cap) 367 MiB idle, 1.9 to 2.1 GiB during a bake; health log never silent. `docker inspect` of all 132 containers:
  12 GiB memory = memory-swap, cpu-shares 256, 8 cpus; 129 `--network none` without devices; the 3 bake containers on the
  bridge with dns 127.0.0.1 and `/dev/dri`; the cook has `MemoryMaxUsedPhysical=3500`; every editor leg has the
  BodySetupSkipDDCThreshold argument (the one container without it is UnrealPak).
  **What the numbers say.** (a) The BAKE, not the cook, is the tightest leg here (10.9 GiB work on a 12 MiB map, plus
  ~1.7 GiB of GPU memory on the host). (b) In the 1 to 22 MiB range neither peak follows the bundle size (cook 8.8 to
  9.7 here, 9.4 to 10.1 on the 22 MiB test map with the default 4500); the cook loads the same 4.5 GB of base content
  every time. (c) `MAPPORT_COOK_MAXMB=3500`: cooks OK in 103 to 120 s (test map 95 s at 4500), so no crawl; no same-map
  A/B was run, so its effect on the peak is NOT measured (the peaks are 0.4 to 0.6 GiB below the test map's, another map).
  **Threshold:** left at 23 MiB (the test map's ratio: 22.0 MiB * 10.5 / 10.1). Eligible under it after the three:
  FR-Ruination-Beta002 (claimed 10:24:37Z), Schwanstein, Megapheus-v01, Morphine-Beta006, Pits; then the worker prints
  skips for the rest and ends. Raise in steps (23 -> 35 -> 54) and read `rootless_peaks.sh <base> --summary <Map>` after
  the first map of each step: stop raising when a bake or cook "work" peak passes 10.5 GiB.
  **Stop:** `ssh host-d 'touch /path/to/data/ut4-edworker/BATCH_STOP'` (finishes its map, then `worker 77 (nx) finished`).
  Immediately: `kill -TERM -- -$(cat state/build.pgid)` then `docker stop` each name printed by `docker ps --format
  '{{.Names}}' | grep -- '-w77$'` (exact names only), then release the claim (below). Samplers: `touch PEAKS_STOP
  INSPECT_STOP`; guard: `touch GUARD_STOP` (the preflight then refuses claims).
  **Restart / change a knob** (env is read at start; the worker must be down): edit `rootless_host.env`, `bash
  rootless/rootless_worker_setup.sh $PWD`, then in `bash` (the login shell there is zsh) from the base dir: guard running
  (`kill -0 $(cat state/guard.pid)`, else start it as in the predecessor's bullet), `. ./mapport_host.env && rm -f
  BATCH_STOP && export MAPPORT_HANDOFF=$PWD/handoff MAPPORT_HANDOFF_PUSH=user@host-b:/mnt/nvme/ut4/ddc-shared/handoff
  MAPPORT_LIST_REMOTE=/mnt/nvme/ut4/mapport/work-mapport/batch59/mass/1a_fr_host-d.txt && (setsid nohup bash -c 'echo $$ >
  state/build.pgid; exec nice -n 10 bash ut4-map-converter/batch59_worker_remote.sh 77 user@host-a
  /mnt/nvme/ut4/mapport nx' >> work-mapport/batch59/worker77.out 2>&1 < /dev/null &)`. WITHOUT `MAPPORT_LIST_REMOTE` it
  takes `batch59/list.txt`.
  **Release a claim by hand after a guard trip or a crash** (`<base>/GUARD_TRIPPED` holds the reason and the health-log
  tail; the claim stays on host-a with owner `nx ...`). 1. Nothing of ours may still run: `kill -0 $(cat state/build.pgid)`
  fails, `docker ps --format '{{.Names}}' | grep -- '-w77$'` prints nothing (else `docker stop <that name>`). 2. Which map:
  `tail work-mapport/batch59/worker77.out`, `ls -t work-mapport | head -1`; on host-a `grep '^nx ' work-mapport/batch59/
  claims/*/owner`. 3. On host-a make sure the map was NOT finished: no line `<Map><TAB>nx` in `batch59/results.tsv`, no
  `work-mapport/ready/<Map>.json`, no `batch59/checkq/<Map>`; the claim dir holds only `owner` (never touch a dir with
  `hold`). If there IS a results line the map is done or failed with a record: do not release, it is the checker's or the
  operator's. If the worker stopped with `FATAL: could not copy <Map>` the build is complete locally: do not release,
  finish the hand-over (`tools/batch59/finish_map_remote.sh`). 4. Delete the half-built map on host-d (a map built here
  can only be rebaked here, so leave FINISHED maps alone), in bash from the base dir, `M=<Map>`: `rm -rf mapsrc-out/$M
  recovered/$M handoff/$M work-mapport/cooked-rebake/* && rm -f work-mapport/$M[-_.]* work-mapport/batch59/logs/$M.*
  Content/RecoveredMaps/$M[_.]* && ls Content/RecoveredMaps | grep -i "$(echo ${M#FR-} | tr - _)"` and remove what that
  last command still lists for this map only (`SM_FR_<Name>_*`, `MI_FR_<Name>_*`; a map whose name is a prefix of
  another's, e.g. FR-Morbias / FR-Morbias_Gothic: delete by exact stem, not by glob). 5. On host-a: `rm -rf
  /mnt/nvme/ut4/mapport/work-mapport/batch59/claims/<Map>` and, if step 3 found leg files pushed, nothing else (a later
  build overwrites `recovered/<Map>/`). The map is back in the queue for every worker whose list copy still has it
  ahead; host-d's own worker reads its list once at start, so restart it to retry there. 6. Read `GUARD_TRIPPED`, fix or
  lower the threshold, `mv GUARD_TRIPPED state/`, start the guard, restart the worker.
  **Not done / open:** the cook knob A/B; a cold shader compile under the 5-worker cap was not seen as such (bakes 228 to
  412 s); host-b's two runtime exports still vanish at a host-b reboot (the preflight then fails closed: the worker logs
  `PREFLIGHT FAILED` every 120 s and claims nothing); `1a_fr_host-d.txt` is a snapshot of 07:29Z (maps claimed by others
  since are skipped by the claim itself, e.g. FR-LostTree_Test went to w1 at 09:10Z).
- **UTCC engine-free extraction (worktrees `utcc`, then `utccpub`; state 05:25Z 2026-12-25; NOTHING PUBLISHED, publishing is the
  coordinator's loop; a successor takes over from this entry).** UTCC-STATE-BEGIN
  **Finding: the stage had already run** on host-c on 2026-12-23 (012d277..745ee38): 1,123 paks in
  `/mnt/nvme/ut4/utcc/paks/<utcc id>/` (manifest `/mnt/nvme/ut4/utcc/manifest.tsv`, 1,119 rows `ok`), 1,087 extracted and
  exported, but only 258 recorded LOSSLESS. The other 829 were NOT mismatches: `mapsrc.py verify` unpacked every bundle
  into `/tmp/_mapsrc_verify_<pid>` and never removed it; host-c's `/tmp` is a 16 GB tmpfs with a user quota; 3,543 dead
  dirs (12.1 GB of RAM) filled it, every later verify died with `Disk quota exceeded` and `mapsrc_batch.py` reported that
  as MISMATCH; the worker re-exported the same 829 maps every pass until stopped. **Fix fdc444a:** verify extracts only
  `level/` into a scratch dir next to the bundle (or `$MAPPORT_TMP`) and removes it; no verdict = `VERIFY-ERROR`;
  `--skip-done` re-verifies a complete export instead of re-exporting. The dead `/tmp` dirs were removed (host-c went from
  9 to 18 GB available). Re-verify 04:28Z: **all 838 LOSSLESS**; 10 OOM maps retried one at a time (12g, then 15g): 9 OK.
  **Now: 1,097 of 1,123 paks extracted + exported + LOSSLESS.** Without a result (`utcc-stage/failures.tsv`):
  OOM 1 (CTF-Hex-V6-3: 9,826 exports, `Out of memory.` even at 15g, so a parser allocation, not map size); not a map 2
  (DM-Goop!.pak is a UT3 package renamed .pak; Movements_Elite is a mutator); manifest md5-mismatch 4 (never dumped);
  same pak name with different content 10 pairs (second member never dumped, list in failures.tsv); no download 49 and
  downloader error 1 map (manifest rows without a pak).
  **Host / dirs:** host-c `user@host-c`, `$MAPPORT_DATA=/mnt/nvme/ut4/mapport` (`. ./mapport_host.env`), clone
  `ut4-map-converter/` detached at the commit in `utcc-stage/COMMIT`, `extract/<Map>/` (160 GB), `mapsrc-out/<Map>/
  {mapsrc/,bundle/,<Map>.mapsrc-bundle.tar.gz}` (208 GB; `bundle/` duplicates the tarball), 229 GB free. Stage dir
  `utcc-stage/`: logs, pid files, `done_elsewhere.txt` (137 names on host-b/host-a/ut4-map-sources; 0 overlap), `ready/`,
  `index.tsv`, `failures.tsv`, `redump_maps.txt`, `dumper-build/`, `fr-redump/`. **host-d and the extra extraction host
  were never used or touched** (no queue to shard; nothing to clean up on either). host-c `WORKER_STOP` stays and
  `utcc_worker.sh` is NOT running on purpose: the queue is empty and the loop re-dumps the two not-a-map paks every pass.
  **Status (one command):** `bash /mnt/nvme/ut4/mapport/ut4-map-converter/tools/utcc/utcc_status.sh` (writes nothing);
  `... utcc_status.sh records` also writes records for newly verified maps (idempotent, ~1 min).
  **Records (mapsrc-only):** `utcc-stage/ready/<Map>.json` by `tools/utcc/utcc_records.py` through `ready_record.py`:
  `status` ready, `paks` {}, `origin` `utcc-extract`, `record_type` `mapsrc-only`, `engine` null, `mapsrc`, `bundle`
  {path, sha256, size, ref `ghcr.io/ut4-hub/mapsrc:<lowercased map>-v1` (same naming as the FR set)}, `utcc_url`,
  `utcc_ids`, `author`, `gametype`, `source_pak`, `roundtrip_lossless`, `mapsrc_assets_sha256` (changes with any change
  of the export; a static-switch-only re-dump leaves the bundle sha256 as it was), `dump_version` 1|2. Written only when
  LOSSLESS and the tarball hashes to `bundle.json`. Held as `pending`: a mapsrc text file over 95 MB (GitHub limit:
  CTF-SANCTUM map.json 226 MB, CTF-High-UT99_metal-4 ~290 MB, CTF-Terra-v1 103 MB), a pak name shared with another UTCC
  entry of different content, an unclean name (`CTF-Utulek-WindowsNoEditor (1)`). `publish_ready.sh --dry-run` against
  the dir (private `STAGE`/`STATE`, stub `gh`): one `DRY bundle` + `DRY mapsrc` per ready record, no pak lines, status
  `converted`. At 04:30Z: 417 ready + 9 pending; the 671 re-dump maps get theirs as they finish. **The coordinator has
  NOT switched its loop on for this dir yet** (see open items).
  **Dumper (0a8a66e), both improvements done:** cube textures -> `cubemaps/<Name>.raw` (first mip as cooked, six faces
  consecutive, engine pixel format, mostly PF_FloatRGBA half floats) + `.png` (8-bit preview, faces stacked) + `.json`,
  manifest kinds `texturecube-raw|-meta|texturecube` with an empty `path` (old readers skip them; `external.json`
  unchanged); material instances -> `"staticParameters": {switches:[{name,value,overridden,guid}], componentMasks}`
  appended to `materials/<Name>.json` only when the instance has a set. Every other output is byte-identical (an
  unaffected map re-dumps to the same bundle sha256). Consuming these in the converter is NOT part of this work.
  **Build:** host-c `utcc-stage/dumper-build/` = CUE4Parse @57e6351 copied from host-b (with its `Build-Natives
  Condition="false"` csproj edit) + `dumper/`; `docker run --rm -e HOME=/b/home -v $B:/b -v
  $B/CUE4Parse:/path/to/data/work-mapport/CUE4Parse -w /b/dumper mcr.microsoft.com/dotnet/sdk:8.0 sh -c "dotnet publish -c
  Release -o /b/publish; chown -R <uid>:<gid> /b"` (as container root: the SDK's first-run mutex fails for a bare uid;
  NuGet restore from nuget.org was approved for this build only). New build `utcc-stage/dumper-build/publish/
  umapdump.dll` sha256 ab8d0af9...; the old build in `work-mapport/dumper/publish` is untouched.
  **Re-dump (RUNNING on host-c since 04:38Z):** `tools/utcc/utcc_redump.sh -j 3 -b 12` (3 dumpers x 4g, no swap, nice 10;
  a map that fails at 4g is retried alone at 12g then 15g), in place, for the 671 maps of `utcc-stage/redump_maps.txt`
  (168 with a TextureCube package, 625 with static-permutation instances). PID `utcc-stage/redump.pid`, log
  `utcc-stage/redump.log`, stop `touch utcc-stage/REDUMP_STOP`, restart = same command (resumable). A map is finished
  when `extract/<Map>/REDUMP_V2` exists (written only after the new export is LOSSLESS at the running commit); until
  then it has no record, so nothing is published twice. `REDUMP_FAILED` marks a map to look at (delete it to retry).
  The re-export also fixes the gametype of maps whose manifest lists several (6825c32: one gametype from the name
  prefix, else the first listed; before, the dir was the joined string, e.g. `ELITDMDM`). **The 426 maps that are not
  re-dumped still carry the joined gametype in `map.json` where the manifest listed several: re-export those
  (`mapsrc_batch.py extract mapsrc-out --only <names> ...`, no `--skip-done`) and rewrite their records before draining.**
  **Already-built FR maps (no records, separate dir):** `tools/utcc/fr_redump.sh` writes
  `utcc-stage/fr-redump/{extract,mapsrc-out}` and `fr_redump.tsv` (map, lossless, new and build-host bundle sha256,
  cubemaps added, instances with static parameters) from the paks in host-c `/mnt/nvme/ut4/archive/ut4-archive/
  blitz-maps/paks` (md5 checked against host-b's first dump). FR-Canyon_MMT and FR-Flux_UT4 done, LOSSLESS: sky cubemaps
  present (`MorbiasRenderTargetCube_Tex`, `OceanicRenderTargetCube_Tex2`: 256x256 x6 PF_FloatRGBA, raw 3,145,728 bytes,
  non-blank; PNG 256x1536). The other 88 start by themselves when the UTCC re-dump exits (PID `fr-redump/pid`, stop
  `touch utcc-stage/fr-redump/STOP`). **Adopting one on a build host:** in `mapsrc-out/<Map>/` the changed files are
  `mapsrc/materials/<instance>.json` (one added key), `mapsrc/assets.json`, `mapsrc/provenance.json`, and, when a
  cubemap was added, `mapsrc/bundle.json` + the tarball + `bundle/cubemaps/`; `map.json`, `external.json`, `index.json`,
  `landscape.json` and `bundle/level/` are unchanged, so copying the whole `<Map>/` dir over is safe for a build that
  reads only those.
  Affected FR maps, cubemap (23): FR-8-Ball-v02 FR-AlphainSpain FR-Aquarium FR-Canyon_MMT FR-CaveAssault FR-City FR-
  Flux_UT4 FR-HornWood04 FR-HornWood05 FR-LostMemories FR-Mars FR-Meltup FR-MoonPatrol FR-Nova_CUP FR-Nova_WIP2 FR-
  Oudegracht FR-Platforms FR-Scrapyard FR-Serenity_UT4 FR-Thatcher_003 FR-TheObservatory FR-U-Party FR-Villa.
  Static-permutation instances only (67): FR-Aycombohon FR-Basilica-v2 FR-Blackstone-UC FR-Blackstone-stock FR-
  BrokenStreet FR-CWLv9d FR-CYA FR-CanyonWIP4 FR-CelticCavesV14 FR-Ceres FR-Chill_V2 FR-ChocolateFactory FR-
  ChurchAttackA3 FR-Cliffhanger FR-Crescendo FR-Diesel FR-District-CUP FR-District-v5 FR-DormantCoast FR-Downtown-v01
  FR-Downtown-v02 FR-Emberstorm FR-FFwip7 FR-Forever-Beta003 FR-Fortress-V5 FR-Foundry-WIP6 FR-FudgeFactory FR-
  Gardens01 FR-Gardens02 FR-Gardens03 FR-HighRoad-UC FR-Hill FR-Honeycomb FR-Horus_WIP03 FR-Invictus-Beta009W FR-
  Kargo-V2 FR-Kingscoast01 FR-Library FR-Lifted01 FR-Loh-IV FR-LostTree_Test FR-Lucalis FR-MeltDown2025a FR-
  MeltDown_wip2 FR-MeltDownpdv2019mai24 FR-MeltNite FR-MiddlePoint FR-Morbias_Gothic FR-Morphine-Beta006 FR-
  NecrisLohBeta FR-Nemphis-V5 FR-Nexus_WIP1 FR-Ozone FR-Pits FR-Poundhouse01 FR-Process FR-Quarry FR-RAILROADS FR-
  RicSim_Bathroom-v01 FR-RiverCity FR-Rooftops FR-Ruination-Beta002 FR-Spacecadet_01 FR-Sprint FR-SteakIsland FR-
  Theatre FR-citadel.
  **PUBLISH PREP (successor, worktree `utccpub`, state 05:25Z 2026-12-25; NOTHING PUBLISHED; this paragraph overrides
  the "Records" paragraph above where they differ).** Commits 4f2fe74 (+ c0dd767: 4f2fe74 reverted 8 unrelated files by
  mistake for ~2 minutes, c0dd767 restored them byte-identically: never install from 4f2fe74), a635816, a991687 and later.
  *Tools on host-c run from a SECOND clone* `utcc-stage/pub-tools/` (commit in `utcc-stage/PUB_COMMIT`), because the
  re-dump (and the FR re-dump that follows it) runs from `ut4-map-converter/` at 6825c32 and must not have its checkout
  changed; update it with `git -C utcc-stage/pub-tools fetch origin fidelity-v4 && git ... checkout --detach <sha>` only
  when `utcc-stage/after_redump.pid` is not running. Status / records: `bash utcc-stage/pub-tools/tools/utcc/
  utcc_status.sh [records]` (the old clone's copy writes records WITHOUT the fields the publisher needs; the loop below
  repairs them).
  *Gametype:* `gametypes.py` is the one table (used by mapsrc_batch.py): AS/AS2 Assault, BT BunnyTrack, BR BombingRun,
  CL Clutch (`/Game/ClutchV2/UT4Clutch_GM`), KO KnockOut (`/Game/Laambo/Maps/KnockOut/BP_KOv8GameMode`; the manifest
  lists KO-* as DM, the prefix wins), ELI Elimination, DUEL Duel, TDM TeamDeathmatch, DOM Domination, SD/TSD Showdown,
  iCTF CTF; several listed = name prefix when known, else first listed; one listed = that one; unknown token (U1, SB) or
  nothing = Misc. `tools/utcc/utcc_regametype.py <data> [--apply]` re-exports (no re-dump) every map whose map.json
  differs from the table, record removed first, LOSSLESS checked: 217 re-exported at 05:07Z (195 of the 426 maps outside
  the re-dump set, the other 231 already had the right value; 22 re-dumped AS maps), 28 more at 05:16Z (BT/CL maps the
  re-dump had exported with the raw token), 0 failures. The re-dump keeps producing raw tokens (ELI, ...) until it ends:
  `tools/utcc/utcc_after_redump.sh` (RUNNING on host-c from pub-tools since 05:18Z, pid `utcc-stage/after_redump.pid`,
  log `after_redump.log`, stop `touch utcc-stage/AFTER_REDUMP_STOP`) runs pairs + regametype + records every 15 min
  while `redump.pid` lives and once more after it exits, then exits. The publisher refuses a gametype outside the table.
  *Names:* same-name pairs and unclean pak names are `<Map>__utcc<id>` for BOTH members (`tools/utcc/utcc_pairs.py`,
  `MAPPORT_EXTRACT_AS` in extract_batch.sh; map.json `name`, dirs, bundle file and tag `<lower>__utcc<id>-v1` all carry
  it; the level package keeps the pak's name). Done 05:13Z: 10 second members dumped (new dumper, 4g, one at a time)
  + exported LOSSLESS; first members renamed + re-exported: CTF-Bloxeh 1139, DM-Devolve-Elite 1854, DM-FUUnreal 1477,
  DM-Grendelkeep 1856, DM-Mythic 1578, and `CTF-Utulek-WindowsNoEditor (1)` -> `CTF-Utulek__utcc1108`. Five first
  members wait for their own re-dump (CTF-HillVille 1067, CTF-NovemberCE-Xaer0 1237, DM-Deep-03g 1964,
  DM-Intercept-Elite 1279, DM-Spiritmonger8 998): the loop renames them when `REDUMP_V2` appears (a stub
  `extract/<old>/{REDUMP_V2,RENAMED}` stays so the re-dump does not dump the old name again). The mass lists on host-a
  (`mass/2_ctf.txt`, `3_dm.txt`) still name the plain names: they have no record any more, so they are never staged;
  add the suffixed names there to build them. The re-dump's `v2=` progress counter includes the 10 new dirs.
  *Records* (`utcc_records.py`): new fields `mapsrc_text_sha256` (+ `mapsrc_text_stat`, every mapsrc file but
  provenance.json; assets.json does not cover map.json), `mapsrc_bytes`, `large_text_files`, `pak_map_name`; a record
  is rewritten when gametype / text / hold state changes; a record file with no live record is removed; no hold for
  large text any more (CTF-SANCTUM, CTF-High-UT99_metal-4, CTF-Terra-v1 are `ready`); holds left: an unresolved pair,
  an unclean name, a duplicate bundle tag (none now). 05:18Z: 544 ready, 0 pending, 562 awaiting re-dump.
  *Publishing layout:* table `tools/utcc/utcc_repos.json` (coordinator's decision, packed-size limit). **Routing is by
  the record's GAMETYPE (= the top folder) since 06:45Z**: CTF -> `ut4-hub/ut4-mapsrc-ctf`; Deathmatch,
  TeamDeathmatch, Duel, Elimination, Showdown -> `ut4-hub/ut4-mapsrc-dm`; everything else -> `ut4-hub/ut4-mapsrc-misc`.
  (The first table routed by name prefix; the coordinator's live bulk run at dc52d80 published 541 maps with it, 14 of
  them into a repo that is not their gametype's. `tools/utcc/utcc_migrate_repos.py` moves them - destination commit +
  push first, then removal from the source, index.json and state retargeted, no force-push; dry by default; dry run
  06:42Z: dm->ctf 1, dm->misc 4, misc->ctf 1, misc->dm 8. **Its `--live` has NOT been run**: this agent may not push
  to those repos. Run: `UTCC_REPOS_DIR=~/ut4-publish/utcc MAPSRC_REPO=~/ut4-publish/utcc/ut4-map-sources-utcc python3
  tools/utcc/utcc_migrate_repos.py --state ~/ut4-publish/utcc/state.json --live`, then `--verify --moved-list <file it
  names>`.) Before the fix: path `<Gametype>/<Map>/mapsrc/`; a rule may also carry `gametype` or `letters` ("N-Z"),
  so a further split is a table edit. Measured working-tree text on host-c 05:20Z (1,095 exports): ctf 264 maps 2.23 GB
  (0.71 GB of it in 4 map.json over 50 MB), dm 715 maps 3.40 GB, misc 116 maps 0.55 GB; packed size NOT measured here
  (predecessor's 30-map sample: ~10%). Bundles stay tags of `ghcr.io/ut4-hub/mapsrc`. ut4-map-sources gets
  `<Gametype>/<Map>/index.json` only (provenance, utcc url/ids, author, bundle ref/sha256/size/digest, source repo +
  path + url, text sha, gz list).
  *gz rule:* done at publish staging only (host-c's export and the bundles stay plain, so build hosts are unaffected):
  files over `gz_over_mb` (50) become `<file>.gz`, deterministic (no name, mtime 0; `mapsrc.py gz`), and `mapsrc.py`
  restore/verify read `<file>.gz` wherever `<file>` is missing. The bytes depend on the zlib build, so the publisher
  compares a .gz with the repo by CONTENT and index.json records the plain sha256. Verified on the Mac: staged
  CTF-SANCTUM (map.json 226 -> 42 MB) `verify` = LOSSLESS (19,735 objects), decompressed sha256 = host-c's map.json;
  CTF-High-UT99_metal-4 292 -> 72 MB, CTF-Terra-v1 103 -> 8 MB (a file still over `max_file_mb` 95 is refused).
  *Publisher:* `publish_utcc.sh [--live] [--only A,B] [--no-fetch] [--batch N] <user@host:/.../utcc-stage/ready>`:
  DRY BY DEFAULT; only `record_type == "mapsrc-only"` records, `publish_ready.sh` is unchanged (do NOT point
  publish_ready.sh at `utcc-stage/ready`: it would push the 6 GB of text into ut4-map-sources). Env: `UTCC_REPOS_DIR`
  (parent of the three clones; or `UTCC_REPO_CTF|DM|MISC`), `MAPSRC_REPO` (ut4-map-sources clone, branch mapsrc-59),
  `STATE` (default `~/.ut4-publish-utcc.json`), `STAGE`; no credentials in script or table. In dry mode `git`
  (except read-only queries), `oras`, `gh` are shell functions that refuse; `tools/utcc/test_utcc.py` (9 tests) runs
  the dry mode against local fixtures with logging stubs on PATH (no call, nothing written outside STAGE, no state
  file). Six dry runs against host-c at 05:19Z passed (3 gametypes, CTF-SANCTUM gz, DM-Mythic pair, re-dumped
  CTF-Azcanize-LE102-UT99-V2 replacing its first bundle c3e3d7fa...). **The `--live` branch has never been executed**
  (not allowed here): first live run should be `--only <one small map>`.
  *Staged copies on host-a:* `tools/utcc/utcc_staged_check.sh [--remove]` lists staged mapsrc that differ from host-c
  (re-exported after staging); `--remove` deletes only UNCLAIMED stale ones. 05:22Z: 5 stale unclaimed removed
  (CTF-TestingGround-02, DM-AaronTestMap, DM-GymTest, DM-Jewel-a07, DM-Molten-01), 0 stale left. Run it again after
  the re-dump ends (a re-dumped map with a raw token can be staged up to 15 min before the loop re-exports it).
  **Left:** CTF-Hex-V6-3 dumper OOM at 15g (9,826 exports; parser allocation); 32 exports with author "—" (manifest
  placeholder; the level summary's Author would be the fallback in mapsrc_batch.py - not done, needs a re-export);
  `failures.tsv`: 49 no-download + 1 downloader error (DM-MorpheusPhönix_UT4, non-UTF-8 name), 4 md5-mismatch
  (CTF-CWL, CTF-DuelingKeeps, DM-Bairro, DM-LDK), 2 not a map (DM-Goop!, Movements_Elite); CTF-High-UT99_metal-4's
  map.json.gz is 72 MB (GitHub warns over 50 MB, accepts under 100); FS-* maps are filed as CTF (manifest) though
  their game mode is `FS_Gamemode`; U1-01-VortexRikers is Misc.
  UTCC-STATE-END
- **Blueprint actors of map-local classes / actors attached to the Landscape (worktree `bpactors`; state 05:45Z
  2026-12-25; NOTHING INSTALLED; a successor takes installs and the rebuild list from this entry).**
  **Commits (origin/fidelity-v4):** de9aa47 `xform_chain.py` + `tools/batch59/attach_offline.py`; f196e82
  `faithful_restore.py` attach fix; ededc51 `restore_bp_actors.py` + `bp_templates.py` + `tools/batch59/bp_actor_census.py`;
  3e9ce9c `mapsrc.py restore` lays class dumps; 64140a8 `audit_census.py` hook; d2d8cda `convert_map.sh` 12.9 + `rebake.sh`.
  **Defect A: Blueprint actors never created.** Cause: a level actor whose class is one of the map's own Blueprints (a
  cooked BlueprintGeneratedClass in the map pak) cannot be loaded by the editor; `faithful_restore.py` logs it under
  `unresolved classes` and no leg builds it. The old stand-in leg (`reconstruct_bp_static.py`, convert step 4.6) is gated
  on `$PAK` because it makes its class dumps from the SOURCE PAK (`dumppkg`); a mapsrc build has no pak, so it never ran.
  The same dumps are in every mapsrc bundle (`mapsrc-out/<Map>/bundle/other/*.json`, one per class package: SCS node
  templates, CDO subobjects, inheritable-component overrides): the batch's inputs ARE enough. Offline, every source
  mesh component of every affected actor resolves and is written (dry run of the T3D writer, 15 maps, 0 errors).
  Census (`bp_actor_census.py <work dir> <mapsrc-out>`: actors / with meshes / mesh components): host-b FR-CYA 55/44/80,
  FR-Chopse 28/28/34, FR-Cliffhanger 21/21/31, FR-City 18/15/63 (21 of the 63 are construction-script spline meshes),
  FR-Diofra 2/1/2, FR-CWLv9d 1/1/45, FR-Crescendo 1/0/0, FR-EternalCave-V5 2/0/0; host-a FR-Aycombohon 60/53/73,
  FR-Chill_V2 20/20/1401, FR-ChocolateFactory 6/5/7, FR-CastleTest03 5/0/0, FR-Aquarium 4/0/0, FR-Ceres 1/0/0,
  FR-Foundry-WIP6 1/0/0. Per-class lists with parent and timeline flag: column 8 of host-b `/tmp/bpa/census_n2.tsv`, host-a
  `/tmp/bpa/census_n3.tsv` (re-run the tool; /tmp is not durable).
  **Client BEFORE (host-b `verify59/bpactors/`: `bp.sh <run> <Map> <pak> <viewpoints.json> "label:x y z"...` = `gv.sh` with
  own viewpoints and a wait for a free GPU; `digest_<run>.txt`, shots `view/<run>/<Map>/shots/`):** FR-Cliffhanger (pak md5
  3a724b54, run `cliff-before`): pawn put on 4 map-local jump pads stands there 5.5 s, MOVE_Walking (pad2_8851 z 5210 =
  pad + 110; pad_3086, padspot_1002, pad3_10996 the same); the 4 shots show bare floor; the stock lift Generic_Lift_530
  carries the pawn z 5277 -> 6040 (lifts are in the built map although the gameplay leg logs `SPAWN-FAIL Generic_Lift`).
  FR-Chill_V2 (pak md5 ead0b9a1, run `chill-before`): pawn placed on the deck of BP_SiegeBridge10 (floor mesh at z 1551)
  falls 1781 -> 723 and dies (new character at a start); shots show an open chasm: geometry AND gameplay missing.
  **What the leg does per class** (first that applies; status `<Map>_bpactors.txt` lines `BP-ACTOR ok|SHORT <class> xN
  built= as= kind= meshes=got/expected max_offset= timeline=`, last line `BP-ACTORS OK|FAIL`; record `<Map>-bpactors.json`):
  `twin` = stock Blueprint the class is a variant of: derives from the same native ancestor / stock parent AND its name
  is the head of the map-local name (>= 8 chars), or, under a gameplay native class, its name without Base/BP_ is
  contained in it. Seen: JumpPad1color_C / JumpPad1color_spot_C -> BaseJumpPad_C; BP_TeamDeco_SpawnShield_green/_yellow_C
  -> BP_TeamDeco_SpawnShield_C; BP_Generic_Button_3xvolume_C -> BP_Generic_Button_C. Expected by the same rule, NOT yet
  run: BP_TeamDoor_Ctru* -> BP_TeamDoor, Generic_Lift_1200 -> Generic_Lift, Health_Small_* / Health_Medium_honey ->
  Health_Small / Health_Medium, BP_Generic_Button_* -> BP_Generic_Button. The map-local class defaults and instance values
  are written on top; components the twin lacks are added as instance components. `ancestor` = the stock Blueprint parent
  (BP_TeamDeco_Weapon_Shield-custom_C, BP_TeamDeco_Panel_B_C -> BP_TeamDeco_C; BP_Cable_C -> BP_SplineMesh_C, whose
  construction script made its 21 spline meshes). `native` = the native parent when spawnable (UTJumpPad, UTLift,
  UTPickupHealth, UTHat, UTTeamPathBlocker ...; not yet exercised). `actor` = plain Actor with the source components
  at source transform and source collision / visibility (Actuator_C, WallClock_C, Broken_button_C, character_spline_C;
  graph logic lost, rests at the authored pose; `timeline=True` marks classes somebody must look at: a door or ramp
  that never moves). A logic-only class (no mesh / particle / text / decal / audio component) is not built at all.
  Never added: light components (the lights legs build those), timelines, movement / arrow / billboard / radial-force
  components, anything the construction script creates. Known losses: per-instance colours fed through the map-local
  class's own variables (JumpPadColor), dynamic material instances; `/Game/Maps/**` meshes are repointed only by the
  relocation pass that runs after the leg in `rebake.sh`.
  **Editor proof (host-b slot, scratch copies `Content/RecoveredMaps/_bpa/<Map>.umap`; `takeover/bpactors/job1.sh`,
  `out/`, `timing.txt`):** FR-Cliffhanger `BP-ACTORS OK classes=7 actors=21 built=21`, meshes 31/31, max offset 0.0;
  fresh-editor dump (`out/_bpa/FR-Cliffhanger-built.json`) 367 -> 388 actors, pads are `BaseJumpPad_C` at the source
  location with JumpPadMesh scale 2.4 and the cone. FR-City 18/18 built, but WallClock_C's 3 meshes were at the world
  origin (root is an ArrowComponent, which the first version did not add): fixed (the root and every attach ancestor of
  an added component are always added; an offset > 5 uu now makes the class SHORT) - **re-run is `job2.sh`: done, see below.** `job2.sh` also cooks and paks the two scratch maps (private cooked dir,
  closure from `deps_closure.py`) to `takeover/bpactors/paks/<Map>BPA-Recovered-LinuxNoEditor.pak`, map URL
  `/Game/RecoveredMaps/_bpa/<Map>`. Note `imported: ... (save=False)`: the save right after MAP IMPORTADD returns False
  but the actors are in the fresh-editor dump; the leg now saves again after the reload and stops if that fails.
  **Client AFTER (05:41Z-05:43Z, run `cliff-after`, scratch pak md5 44a5e7b9, map URL `/Game/RecoveredMaps/_bpa/FR-Cliffhanger`,
  `bp_scratch.sh` = `bp.sh` with that URL): all four map-local pads launch the pawn.** z after the teleport (pad top + 110
  = rest height): pad2_8851 5210 -> 5623 (JumpTarget +500, lands at x +100 and is launched again), pad_3086 -> 6308
  (+1210), padspot_1002 -> 6928 (+1850), pad3_10996 7810 -> 8590 (+880); MOVE_Falling, then landing away from the pad.
  Shots 0-3 show the pad mesh, cone rings and glow; the custom weapon shield is in shot 7. Controls unchanged (stock pad,
  lift 5277 -> 6040). Differences to note: the pads show the stock multi-colour pad material, not the author's single
  colour (JumpPadColor is a variable of the lost class); the scratch pak logs 4 "dependent package not available" lines
  the published pak does not (/Engine/EngineSky C_Sky_* curves of BP_Sky_Sphere, MeshModelingToolsetExp material) - my
  scratch pak list, not looked into. Second editor run (`job2.sh`, 03:46Z-04:00Z): FR-Cliffhanger 21/21, 31/31 meshes;
  FR-City 18/18, WallClock_C offset now 0.0; both scratch paks in `takeover/bpactors/paks/` (FR-City's not client-tested).
  Bridges: no after-proof exists (FR-Chill_V2's map belongs to the `bv` work; the offline writer covers its 1,401
  meshes; FR-CWLv9d's bridge Blueprint, 45 meshes, is the stand-in to prove on).
  **Hold / audit:** `audit_census.py` counts an actor as `substituted` only when the leg saw it in the map with all its
  meshes at the source place; everything else stays `UNHANDLED actor class` = the checker's HARD hold (d958045).
  FR-Cliffhanger offline with the scratch record: HARD 8 -> 1. Still HARD after the leg, by design (logic-only or lost
  logic): AddHealthZone_C (FR-Ceres), BP_TrebuchetSpawn_C / FirePit_BP_C / MapScaler_C (FR-CastleTest03), HeatMap* /
  ScreenshotController_BO_C (FR-Aquarium), CameraClient_C (FR-Crescendo), conveyor_C / explosionRF_* / activationC*
  without meshes (FR-CYA, FR-Aycombohon, FR-Diofra), DigitalClock_C / Mistic_C / ShowLeaderName_C (FR-City: text and
  particles are built, but without meshes the census does not count them), MatineeActor. ShootThroughableShield_C
  (FR-ChocolateFactory) is built as a plain actor with the source collision: verify in the client that shots pass.
  **Defect B: actors attached to an actor that is not built. PROVEN.** Cause: the faithful leg's re-attach skipped a
  child whose parent actor is not in the map (`Landscape` is in its NEVER list), leaving the parent-relative transform
  as world transform. Offline (`attach_offline.py <actors.json> [built.json]`): FR-DormantCoast 46 Landscape children +
  2 grandchildren, up to 12,925 uu off (DoorArch10 at (149, 332, 0), source world (-10252, 8004, 93)); the composition
  matches 310 actors the editor attached itself on four maps to 0 uu. Fixed leg on the scratch copy (03:38Z-03:41Z):
  `placed_by_source_world(parent not built)=46`, `ACTOR-CHECK OK`; fresh-editor dump: `attached=281 at_source=281
  at_relative=0 elsewhere=0` (before 233 / 46 / 2). Also affected: FR-Aycombohon 3 actors (parent is a map-local
  Blueprint actor). No client run was made for this defect.
  **To install (successor; one install per host, both hosts):** `faithful_restore.py` needs `xform_chain.py` NEXT TO IT
  (import at module level: without it the leg fails like the hull_geom incident) - install `xform_chain.py` first;
  `restore_bp_actors.py` needs `bp_templates.py` + `xform_chain.py`; then `audit_census.py`, `convert_map.sh`, `rebake.sh`
  (the last two only syntax-checked), `mapsrc.py` if the hosts run it from the work dir. Rebuild a map with rebake step
  `lights` (it runs the faithful leg, then `restore_bp_actors.py` when the faithful status has `unresolved classes`).
  **Maps needing the rebuild:** Blueprint actors: host-b-built FR-CYA, FR-Chopse, FR-City, FR-Cliffhanger, FR-CWLv9d,
  FR-Diofra; host-a-built FR-Aycombohon, FR-Chill_V2, FR-ChocolateFactory (coordinator's order: Aycombohon, Chopse, City
  first). Attach fix: FR-DormantCoast (host-b), FR-Aycombohon (host-a). No visible gain, class stays HARD: FR-Crescendo,
  FR-EternalCave-V5, FR-CastleTest03, FR-Aquarium, FR-Ceres, FR-Foundry-WIP6.
  **Clean up when done:** host-b `Content/RecoveredMaps/_bpa/` (scratch umaps + BuiltData copies), `takeover/bpactors/cooked/`.
- **Author-UV restore wrote overlapping lightmap channels; fixed, two guards (03:46Z 2026-12-25, commit cd3eb9f).**
  Symptom: FR-CWLv9d's tree-repair rebake (02:37Z) went from Lightmass UV warnings 2+17 to 2+142 (`CWLwoodpillar_..._N`
  129, `CWLbridge2_N` 9; one warning per COMPONENT, the mesh is used 128 times) and the client check passed it as ready
  (dark max 0.07 -> 0.15).
  **Cause (observed, read-only probe `takeover/uvguard/uv_probe.py`, host-b `takeover/uvguard/probe1.txt`):** the `_N`
  clone is innocent: original and clone agree in channel count, lightmap index and every measure. The ORIGINAL already
  carried a wrong channel 2: woodpillar 310 triangles, bridge2 557 with other lightmap UVs than the author's, plus 129 /
  200 corners at (0,0); 60 % / 70 % of the channel's texels covered twice (author's channel: 0.2 %). `mesh_uv_restore.py`
  wrote it, two defects: (1) corner-by-corner matching by position + UV0 takes the FIRST source vertex with that key, and
  at a seam of the lightmap unwrap two source vertices share position and UV0 (woodpillar 128, bridge2 192 vertices):
  those corners got the other side's UV and counted as matched; (2) keys were rounded decimals of the JSON's doubles on
  one side and of the asset's float32 on the other (129 / 200 "unmatched" corners, reproduced exactly offline), which the
  leg left at (0,0). Why it showed only now: both meshes have authored index 2, an older prep had moved them to its own
  generated unwrap (index 1), so the leg restored them again in this run (`restored=2`). CWLDoor_Blue (268 wrong
  triangles, no unmatched corner) warned in both bakes: defect 1 alone trips the warning. CWLbridge had only defect 2 (24
  corners at 0,0) and did NOT warn in Lightmass although the same raster measure reads 49 %: not explained; such a mesh
  still has 20 triangles stretched to the atlas origin.
  **Fix:** `uv_match.py` (pure Python, `python3 test_uv_match.py [mesh.json ...]`) matches TRIANGLES on float32 keys;
  duplicates are handed out in source order. The leg also CHECKS a mesh that already has the channels and the author's
  index against the source and restores it again where it differs (`repaired=N` in the `MESH-UV` line), so every map's
  next rebake (prep step) repairs what the old rule wrote. Expect `restored=N repaired=N` once per map, then 0.
  **Guard 1 (same leg):** nothing is written unless EVERY triangle is matched (`MAPPORT_UV_MAX_UNMATCHED`, share of
  triangles, default 0; before: counted after the description had been modified, limit 2 %). `uv-restore SKIPPED <mesh>:
  n of m triangles not matched ...`, `skipped_unmatched=N` / `skipped_uv0_differs=N`; the mesh keeps what it has. 0 and
  not 1 % because CWLv9d's 0.2-0.3 % would pass 1 % and one unmatched corner stretches a triangle across the unwrap.
  **Guard 2:** `uvwarn_check.py` (`python3 test_uvwarn_check.py [lightmass.log]`) + `rebake.sh`: `<Map>_uvwarn.tsv` =
  per-mesh counts of the latest bake, `<Map>_uvwarn.tsv.prev` = the reference (last bake that did not regress; seeded from
  the old `_lightmass.log` at a map's first bake with the check; it does not move while a regression stands; accept one
  with `cp <Map>_uvwarn.tsv <Map>_uvwarn.tsv.prev`). A mesh gaining more than 3 warnings (`X` and `X_N` are one mesh), or a
  total up by more than 10 % and more than 3, prints `BAKE-CHECK FAIL UV-REGRESSION total a -> b: <mesh> +n, ...`, which
  the existing `PREP-CHECK FAIL|BAKE-CHECK FAIL` greps copy to `claims/<Map>/buildwarn` (map held as pending). Known
  limit: those greps take the LAST fail line only (`tail -1`), so a later BSP-probe failure hides this one.
  **Proof (host-b rerun slot, private copies in `takeover/uvguard/`, FR-CWLv9d 03:06-03:36Z):** `MESH-UV restored=10
  already_ok=24 repaired=10` (the ten CWL meshes, unmatched=0 each), `UV-WARNINGS wrapping=2 overlapping=4`, `UV-REGRESSION
  none: total 6 -> 6`; per mesh woodpillar_N 129 -> 0, bridge2_N 9 -> 0, CWLDoor_Blue_N 4 -> 4 (now the author's own
  channel, components bake at an overridden 32 px), SM_MERGED_RedSideBox 2 -> 2. After-probe `probe2.txt`: 0 differing
  triangles, 0 corners at (0,0), on original and clone of all four. Second run of the leg: `restored=0 already_ok=34`.
  Client check 03:41Z PASS, dark 0.06/0.03, pak md5 927c4e4c. Backups: pre-regression pak + status host-b
  `restore/rebake-backup/FR-CWLv9d/`, regressed pak + logs `takeover/uvguard/backup/FR-CWLv9d/`.
  **Installed (install_legs, cd3eb9f, both hosts, 03:45Z):** `uv_match.py`, `uvwarn_check.py`, `mesh_uv_restore.py`.
  **NOT installed: `rebake.sh`** (guard 2 is inert until it is): the file at cd3eb9f also contains the blocking-volume
  agent's ca10dc5 hunk (lights-step status line + explicit step `volumes`), which that entry marks "NOT installed, not yet
  run". Whoever clears that: `tools/batch59/install_legs.sh <host-a|host-b> <commit> rebake.sh` (destination is right: the
  live copy is `work-mapport/rebake.sh` on both hosts, identical to a4b21fc's).
  **Scope elsewhere (SIMULATION, upper bound; host-a `takeover/uvguard/survey.txt`, `survey.py`):** under the old rule
  1412 of 2447 bundle meshes with an authored lightmap channel come out different from the author's (91 of 99 bundles;
  1036 with seam corners, 376 with rounding misses only). It counts meshes the leg never wrote (tree originals,
  UV0-differs skips), so the real number is what `repaired=` reports at each map's next rebake.
  FR-CWLv9d's record: pending since 03:41Z for ANOTHER guard's finding (`audit HARD: unhandled actor class
  CWLFR_bridge30_Blueprint_C x1; UTTeamDeco x1`), not for lightmaps.
- **Flag Run scoring (worktree `scoring`; opened 03:55Z 2026-12-25; IN PROGRESS - this bullet is updated after each finding).**
  Defect: bots never capture on converted FR maps (tester: FR-andAction, FR-Chopse, FR-BrokenStreet 0 captures; stock FR-Fort 3).
  **Finding 1 (objectives, from files, 03:50Z; OBSERVED).** `fix_blitz_bases.py` (convert leg 6) first destroys the
  UTBlitzFlagSpawner_C / UTBlitzDeliveryPoint_C that `import_gameplay.py` restored at the source transform ("removed stale blitz
  actor"), then looks the transform up in `<Map>-actors.json` by actor NAME (`_dump_transform("BlitzFlagSpawner")`). Where the
  author's actor is of class UTBlitzFlagSpawner_C but NAMED `UTRedFlagBase_N` / `UTBlueFlagBase_N` (class is only in
  `ClassPath`), the lookup misses and the leg places the objective at the hard-coded FR-Morbias coordinates
  (0,9500,1500) / (0,-8400,512) ("audit fallback"). `faithful_restore.py` (later leg) matches cooked actors to live ones by
  class + position <= 1.5 uu; the misplaced one does not match, so it imports the real one from T3D as well -> TWO spawners
  and/or TWO delivery points in the built map (FR-andAction `_faithful.txt`: `t3d actors=8 by_class={... 'UTBlitzDeliveryPoint_C':
  1, 'UTBlitzFlagSpawner_C': 1 ...}`; `_snap.txt`: `floor-snap UTBlitzFlagSpawner_C (UTRedFlagBase) Z 1500 -> 2952`).
  **Table (status files + mapsrc `map.json`, both hosts; every source has exactly 1 spawner + 1 delivery point except FR-CYA,
  whose author placed 2 delivery points; no source has a UTRedFlagBase/UTBlueFlagBase/UTCTFFlagBase CLASS):**
  fallback on BOTH (22; built 2 spawners + 2 delivery points): 8-Ball-v02, AlphainSpain, Basilica-v2, Blackstone-UC,
  Blackstone-stock, CanyonWIP4, Canyon_MMT, Cheops, Cheops-v01, Crescendo, D-Day-v3 (latest class census shows 1+1: verify),
  Diesel, District-CUP, District-v5, Downtown-v01, EternalCave-V5, FaceClassic-v04, Fallen-v13, Fallen-v14, Flux_UT4 (no pak
  yet), Foundry-WIP6 (no pak yet), andAction. Fallback on the SPAWNER only (2; built 2 spawners + 1 delivery): Avast, City.
  No fallback, 1+1 built, at the source transform (26 on host-a + Fortress-V5, FudgeFactory on host-b): Aquarium, Ashes01,
  Aycombohon, BrokenStreet, CWLv9d, CYA (2 delivery = as authored), CastleRush, CastleTest03, CaveAssault, CelticCavesV14,
  Ceres, Chill_V2, ChocolateFactory, Chopse, ChurchAttackA3, Cliffhanger, Coastal, Decimatus-Beta005W, Diofra, DormantCoast,
  Double_Loh_Heaven, Emberstorm, FFwip7, Farage, Forever-Beta003, citadel. So FR-Chopse and FR-BrokenStreet do NOT have the
  fallback/duplicate (the tester's note was wrong for those two); their causes are separate (below, open).
  **Finding 2 (04:00Z; OBSERVED in the client; this CORRECTS the working assumption): the duplicate objectives are NOT why
  bots do not capture on FR-andAction.** Game source (`UTFlagRunGameState::CacheGameObjective`, `UTFlagRunGame::
  GameObjectiveInitialized`, `UTAsymCTFSquadAI::Initialize`): the game state keeps ONE `DeliveryPoint` and ONE `FlagSpawner`
  (the last objective of each class that initialises); squads take `Objective = GS->DeliveryPoint`, `Flag =
  GS->FlagSpawner->GetCarriedObject()`. A capture is the delivery point's own capsule overlap (`UTCTFFlagBase::OnOverlapBegin`:
  carrier's flag team != base team, base's own flag home/none, no ECC_Pawn line-trace hit between pawn and capsule), so EITHER
  delivery point would score. Client run `verify59/scoring/fr/aa-ev1` (03:46Z, no overlap): `UTFlagRunGameState.DeliveryPoint =
  UTBlueFlagBase_0` (class UTBlitzDeliveryPoint_C, the T3D-imported REAL one at (0,-1750,300)), `.FlagSpawner = UTRedFlagBase_0`
  (real, (-7,7513,250)); all 4 `UTAsymCTFSquadAI.Objective = UTBlueFlagBase_0`, `.Flag` = the real spawner's flag; team 0 / 1.
  The misplaced pair (`UTBlitzFlagSpawner_C_1`, `UTBlitzDeliveryPoint_C_1`) is ignored by the game on this map (its flag sits
  Home for ever). The client's "two sets" are both Blitz classes: the T3D import keeps the author's NAMES (UTRedFlagBase_N).
  Which pair wins on another map depends on actor order: not checked per map, so the duplicate is still a defect to remove.
  Run `aa-car1` (03:50Z, 270 s, no overlap; carrier tracked every 10 s): the carrier bot's `GoalString` is
  "Lost, wander randomly..." (7 of 14 carrier samples) or an enemy goal (Hunt / Charge / RangedAttack); it only leaves the flag
  base when chasing an enemy (closest 1014 uu from the delivery point, then killed). I.e. the bot has NO ROUTE to the
  objective. Next: same sampling on stock FR-Fort, then why pathing to the delivery point fails (path nodes / nav / doors).
  **Finding 3 (04:30Z; OBSERVED): on FR-andAction NO bot can path anywhere - it is a navigation-data failure, not an
  objective or door failure.** Runs under host-b `verify59/scoring/fr/` (tools `verify59/scoring/tools/`: `frx.sh` = the
  tester's fr2.sh + XPRE/XEACH/PERIOD/XARGS hooks, `carrier.py`, `goals.py`, `navgraph.py`, `navreach.py`), none overlapped:
  (a) `goals.py` on `aa-car1` vs stock `fort-car1`: all 6 andAction bots, BOTH teams, sit in "Lost, wander randomly..."
  (48 of ~150 goal samples) and otherwise only enemy-driven goals (Hunt, Ranged Attack, Hunt down enemy flag carrier); there
  is not ONE path-driven goal (no "Head to enemy base with flag", "Attack enemy base", "Get inventory ...", "Go to defense
  point"), which make up most of FR-Fort's goals (Fort: 3 captures in 130 s in the same run).
  (b) the saved UT path graph is sound: `navgraph.py`/`navreach.py` on `getall UTPathNode Paths/POIs/Polys` (`aa-nav1`,
  `fort-nav1`): andAction 101 nodes / 631 links, spawner node -> delivery node REACHABLE (walk + UTReachSpec_Team through the
  red team doors, link size r92 h108), same structure as Fort (672 nodes; also only reachable through team-door links).
  `UTReachSpec_Team.Arbiter` is set on all 21 team links (`aa-nav3`); door state (`aa-door1/2`: bIsLocked True -> False on
  flag pickup, bWillOpenOnFlagPickup True, MyTeam Red/Blue) behaves exactly as Fort's doors (`fort-door2`).
  (c) at run time andAction's path nodes hold NO pickup as a point of interest (POI classes: rally point 1, spawner 1,
  delivery 1, team doors 4; the map has 18 pickups), Fort's hold all of its pickups. Pickups register themselves at BeginPlay
  (`AUTRecastNavMesh::AddToNavigation`: nearest nav poly -> `PolyToNode`); the bases/doors/rally were stored by the editor
  build. So every run-time "which node am I on" lookup fails on andAction, which is also what FindBestPath needs first.
  RecastNavMesh settings are identical on both maps (`aa-nav4`/`fort-nav4`: Static, TileSizeUU 1000, agent 46x138, ...).
  **Hypothesis under test (ONE change): the nav mesh the path nodes refer to is not the one in the pak.** In the convert the
  ticking-editor nav build (`nav_editor_build.py`, `_naved.txt` 14:45Z) is followed by 9 more editor legs that load and SAVE
  the map (snap 14:46, qa, cqa, liqmat2, blitzgates, faithful_lights, reloc2, rebakeprep, the lighting bake 15:01, bspprobe),
  and rebake.sh keeps the convert's nav ("already built by the convert (nav_complete) -- kept"). Experiment queued at the
  front of host-a slot 2 (04:27Z, waits for the FR-Coastal reconvert): `takeover/scoring/job_navlast.sh FR-andAction` =
  backups (`takeover/scoring/backup/FR-andAction/`: pak, ready record, rebake status, nav status, .umap, BuiltData) then
  `FINISH_NAV=1 FINISH_NOQ=1 finish_map2.sh FR-andAction nav,closure,cook,pak` (nav build as the LAST editor step, nothing
  else changed; the duplicate objectives stay in). Then the same bot match: PASS = path-driven goals + captures > 0.
  **Objective-leg fix (written, unit-tested, NOT committed/installed until the nav cause is settled):** `blitz_objectives.py`
  (lookup by class from `ClassPath`/`Type`; match live actors to the source within 1.5 uu) + `fix_blitz_bases.py` (keep
  restored actors at the source transform, spawn missing ones there, remove objective actors at no source position, no
  fallback coordinates; `OBJECTIVE-CHECK OK spawner=1 delivery=1 from=source` / `OBJECTIVE-CHECK FAIL <why>` and no `done`).
  **Finding 4 = CAUSE SHOWN on FR-andAction (04:40Z; OBSERVED): the pak's navigation data is unusable because the nav
  build is not the last thing that saves the map.** One change (host-a slot 2, 04:27-04:32Z, `takeover/scoring/jobs.log`):
  `FINISH_NAV=1 finish_map2.sh FR-andAction nav,closure,cook,pak` - nav build re-run as the last editor step, nothing else
  (the duplicate objectives are still in). Pak 3f17563a0b86 -> 2d0c8b266dd8. Bot match `verify59/scoring/fr/aa-navlast1`
  (270 game s, 6 bots; 24 overlap lines from other clients, which cannot produce captures): **3 captures, rounds 1 -> 4,
  score 3-0, 3-3, 6-3**; goals: 101 of 156 samples path-driven ("Head to enemy base with flag", "Get inventory ...",
  "Go to defense point", "Attack enemy base"), "Lost, wander randomly..." 7 (before: 48 Lost, 0 path-driven, 0 captures in
  3 matches). All 14 pickups are now path-node POIs (before: none).
  Mechanism (partly inferred): the `.umap` grew 828,215 -> 1,076,845 bytes from the nav build alone (+248,630 = ~1 KB for
  each of the 249 nav tiles), while the path nodes' poly references are nearly the same before and after (679 of 701
  identical). So the OLD map still carried UT's path nodes (UObjects) but NOT the Recast tile data they point into: at run
  time no position resolves to a nav poly, so no pickup registers and no FindBestPath starts. Which later save drops the
  tiles: `job_savetest.sh` (one unchanged load+save in the commandlet editor, size before/after, map restored) is queued.
  Order in the build: convert = nav build (step 13) then snap, qa, cqa, liqmat2, blitzgates, faithful_lights, reloc2; then
  rebake.sh = prep, bake (all commandlet saves) and its nav step SKIPS when the convert said `nav_complete`
  ("already built by the convert -- kept"). Every map built that way is expected to have the defect (FR, CTF and DM alike);
  the tester's FR-Chopse "teams never meet, kills 0" fits. A built map needs NO re-convert and NO lighting bake for this:
  `FINISH_NAV=1 FINISH_ID=<slot id> bash work-mapport/oracle/cal/finish_map2.sh <Map> nav,closure,cook,pak` (FR-andAction:
  4 min 40 s; nav 7 s, cook 172 s), with the usual backups first (form: `takeover/scoring/job_navlast.sh`).
  FR-andAction state now: pak 2d0c8b266dd8 in `recovered/`, ready record rewritten by finish_map2 with hold text
  "scoring experiment build (nav rebuilt last); not for publish", `claims/FR-andAction/hold` untouched, no check-queue
  entry; backups of the previous pak/record/status/umap/BuiltData in `takeover/scoring/backup/FR-andAction/`.
  **Finding 5 (04:50Z; OBSERVED): not every map is affected; a read-only probe tells which.** `job_savetest.sh`: one
  unchanged load+save of FR-andAction in the commandlet editor shrinks the .umap by 13 KB only (1,076,845 -> 1,063,727; map
  restored) - a plain save does NOT drop the tiles, so a SPECIFIC later leg does (not identified). `nav_probe.py`
  (read-only commandlet, ~1 min/map: every PlayerStart and Flag Run objective projected onto the saved map's nav mesh):
  FR-andAction OLD map file (from the backup, swapped in and back) `NAV-CHECK FAIL on_nav=0/15`; nav-last file `OK 15/15`;
  FR-BrokenStreet `OK 13/13` (client agrees: its blue bots path, 26 of 66 goals path-driven, pickups are POIs);
  FR-Ashes01 `OK 22/23`. FR-Chopse in the client (`ch-car1`): Lost 136 of 138 goal samples, 0 path-driven, no pickup POI,
  teams stay at their bases = the same nav defect. Census of every built map with a pak, both hosts, is running in my
  slots: `work-mapport/takeover/scoring/navprobe.log` (host-a slot 2; host-b behind the worker job in its slot).
  **Fix 1 (committed 652655c + 4ae640f, NOT installed; the rebuild-prep agent installs rebake.sh as one piece):**
  `rebake.sh` - the nav build ALWAYS runs when the run saved the map (lights/volumes/prep/bake), whatever the step list or
  MAPPORT_REBAKE_NAV say; before closure/cook `nav_probe.py` runs and its line goes into the rebake status
  (`NAV-CHECK OK on_nav=a/b` / `NAV-CHECK FAIL (navigation tiles missing from the saved map: bots cannot path) ...`, caught
  by the `-CHECK FAIL` hold pattern); a FAIL in a run that built no nav triggers one nav build and a second probe.
  Install set: `nav_probe.py rebake.sh`. Proof queued on host-b: `takeover/scoring/job_rebake_proof.sh FR-Chopse
  closure,cook,pak` (my rebake.sh copy, step list WITHOUT nav, NAV=0; expect FAIL -> build -> OK, then captures).
  Repair of an already built map (no re-convert, no bake): host-a `FINISH_NAV=1 FINISH_ID=<3|4> bash
  work-mapport/oracle/cal/finish_map2.sh <Map> nav,closure,cook,pak`; host-b `FINISH_NAV=1 bash
  ut4-map-converter/tools/batch59/finish_map_remote.sh <Map> nav,closure,cook,pak` (backups first).
  **FR-BrokenStreet cause (OBSERVED, `bs-car1` 04:40Z, no overlap): no floor collision under the 5 red starts.** Red pawns
  appear at z -410 (start lifted to -413), are sampled falling at -435 / -482 in WaitForLanding, and are replaced by new pawns
  every sample (KillZ -550, `getall UTWorldSettings KillZ`); blue plays normally; the flag is never picked up. The floor
  there is 3 actors of the engine mesh `/Engine/MapTemplates/SM_Template_Map_Floor` (Floor30 at (2193,-571,-514), scale
  2.25x1.5x1.75), which the converter RECOVERED to `/Game/MapTemplates/SM_Template_Map_Floor` (`_recovered.txt`: "mesh OK
  ... verts=90 tris=96") - without collision: the build's own `FR-BrokenStreet_fcoll.txt` has "MISS UTTeamPlayerStart
  (1289|1400|2675|2703|3056, -1110, -430) -> NO FLOOR within 250 below" and "RAYCAST floor coverage: hits=6 misses=5 of 11",
  and nothing holds a map on those lines. KillZ (-550 = lowest start - 120) is NOT the cause: the floor top is at -505, a
  standing pawn's centre at -410. The earlier start lift changed nothing here (floor "(nav)" -505 came from the nav mesh,
  which exists; the collision does not). Fix belongs to the collision legs: a recovered mesh without collision under a
  PlayerStart must get one (and "NO FLOOR under a PlayerStart" should be a `-CHECK FAIL`). Not done by me.
  **RESULTS AFTER THE HAND-OVER TEXT BELOW (06:00Z; these supersede its "still to run" parts).**
  (1) host-a nav-probe census DONE 05:47Z (`takeover/scoring/navprobe.log`, 62 maps with a pak). **FAIL (30, need the
  nav-last repair):** CTF-EyeofRa58, FR-8-Ball-v02, Avast, Basilica-v2, Blackstone-stock, CWLv9d, CastleRush, CastleTest03,
  CaveAssault, CelticCavesV14, Ceres, Cheops, ChocolateFactory, ChurchAttackA3, City, Coastal, D-Day-v3,
  Decimatus-Beta005W, Diofra, District-CUP, Double_Loh_Heaven, EternalCave-V5, FFwip7, FaceClassic-v04, Fort5,
  Fortress-V5, Foundry-WIP6, Garden, Gardens01, Gardens02. **OK (32):** CTF-Castle, DM-EKPlayground, DM-GD57_Korbin,
  DM-Mik14b, DM-OrbitalDebris, FR-AlphainSpain, Aquarium, Ashes01, Aycombohon, Blackstone, Blackstone-UC, BrokenStreet,
  CYA, CanyonWIP4, Canyon_MMT, Cheops-v01, Chill_V2, Chopse, Cliffhanger, Crescendo, Diesel, District-v5, DormantCoast,
  Downtown-v01, Fallen-v13, Fallen-v14, Farage, Forever-Beta003, FudgeFactory, Gardens03, andAction (after its repair),
  citadel. OK with many starts off the mesh (look at these): Gardens03 11/22, District-v5 7/13, Cliffhanger 7/12.
  **EASY TO MISREAD:** the probe judges the .umap in THAT host's content tree. For a map built on host-b, host-a's copy is
  not the file its pak was cooked from: FR-Chopse probes OK on host-a but its published pak (960e7a8efbb0, built on host-b)
  is dead (host-b's file: on_nav=0/20). Trust a host's line only for maps built on that host (`claims/<Map>/owner`); the
  host-b census started 05:46Z (`/mnt/nvme/ut4/mapport-w/work-mapport/takeover/scoring/navprobe.log`).
  (2) **rebake.sh proof on FR-Chopse (host-b, my copy, steps `closure,cook,pak`, NAV=0, 05:36-05:46Z): PASS.** Rebake
  status: `NAV-CHECK FAIL ... on_nav=0/20` -> `NAV: ticking-editor nav build (the saved map has no usable nav tiles)` ->
  `NAV OK` -> `NAV-CHECK OK on_nav=20/20` -> `PAK Linux OK ... md5=d84bb7c095b9`; .umap 7,702,260 -> 8,096,097 bytes.
  Gate on the new pak (no overlap): `SCORE-CHECK OK captures=1 team_score=3 kills=13 ... goals=138 lost=0 path_goals=80
  carrier_route=9 rounds=1,2` (old pak: FAIL, 0 of 138 path-driven, Lost 136, kills 0). The new pak is ONLY in host-b's
  `recovered/FR-Chopse/paks/` (nothing pushed to host-a, no record written; previous files in
  `takeover/scoring/backup/FR-Chopse/`): the published Chopse is still the dead one until a normal finish run.
  (3) Gate standalone test: PASS on six runs - stock FR-Fort OK captures=1, stock CTF-TitanPass OK captures=3 kills=33,
  stock DM-Outpost23 OK kills=64 (49/138 goals path-driven), FR-andAction nav-last pak OK captures=1 (85/138),
  FR-andAction old pak FAIL no route (0/138, Lost 49), FR-Chopse old pak FAIL no route (0/138, Lost 136).
  (4) Objective-leg proof job `job_objfix.sh FR-andAction` STARTED 05:47Z in host-a slot 2 (leg, then nav,closure,cook,pak):
  read `takeover/scoring/jobs.log` lines `OBJFIX` / `OBJFIX END`; do NOT queue it a second time (it replaces
  FR-andAction's pak and record again; backups in `takeover/scoring/backup2/FR-andAction/`). If it has no `OBJFIX END`
  line with rc=0, the map was restored only in the "leg did not finish" case - otherwise check the pak md5 against
  2d0c8b266dd8 (the nav-last proof pak) before using FR-andAction as a reference.
  (5) Objective-leg editor run on FR-andAction FINISHED 05:53Z rc=0 (`takeover/scoring/jobs.log`, `FR-andAction_blitzbases.txt`
  there): `kept spawner UTRedFlagBase_4 at the source transform (-7.1,7513.6,250.0) team=0`, `kept delivery UTBlueFlagBase_5
  ... (0.0,-1750.0,300.0) team=1`, `removed UTBlitzFlagSpawner_C UTRedFlagBase at (0.0,9500.0,2954.5): not a source
  position`, `removed UTBlitzDeliveryPoint_C UTBlueFlagBase at (0.0,-8400.0,2954.5)`, `OBJECTIVE-CHECK OK spawner=1
  delivery=1 from=source`; then nav,closure,cook,pak -> pak c58695005f50 (now FR-andAction's pak on host-a). STILL MISSING
  for the proof: the bot match on that pak (`batch59_score_check.sh FR-andAction <pak> <client>` -> expect SCORE-CHECK OK)
  and a client check that only one flag exists. Not run by me.
  **HAND-OVER STATE (05:05Z 2026-12-25; the scoring agent is at its context limit - a successor continues from here).**
  Commits on origin/fidelity-v4: 12ba6d8 objective leg (`fix_blitz_bases.py`, `blitz_objectives.py`,
  `test_blitz_objectives.py`), 652655c + 4ae640f `rebake.sh` nav-after-last-save + `nav_probe.py`, 17d9a32 + the commit
  with this bullet `batch59_score_check.sh` + `score_digest.py`. NOTHING of it is installed in a live dir.
  *Census (which maps have dead nav):* `work-mapport/takeover/scoring/navprobe.log` on each host, one line per map
  `<utc> <Map> <secs>s umap=<md5 before>-><md5 after> NAV-CHECK OK|FAIL|NA on_nav=a/b ...` (md5 equal = map untouched),
  last line `CENSUS DONE`. FAIL = needs the nav-last repair; OK = nav usable (a player start off the mesh is listed after
  "off:"); NA = probe could not run. host-a: running in slot 2 since 04:50Z (job `job_navcensus.sh`, ~1 min/map; first
  FAILs: CTF-EyeofRa58, FR-8-Ball-v02, FR-Avast, FR-Basilica-v2; OK so far: CTF-Castle, DM-*, FR-AlphainSpain,
  FR-Aquarium, FR-Ashes01, FR-Aycombohon, ...). host-b: queued in `work-mapport/rerun.queue` behind the worker job that
  holds the slot (NAVPROBE_ID=25); not started at 05:02Z. Re-run for one map: `bash
  work-mapport/takeover/scoring/job_navprobe.sh <Map>` inside a slot.
  *Repair of a FAIL map (no re-convert, no bake; ~5 min for a small map):* host-a `M=<Map>; FINISH_ID=<3|4> FINISH_NAV=1
  bash work-mapport/oracle/cal/finish_map2.sh $M nav,closure,cook,pak`; host-b `FINISH_NAV=1 bash
  ut4-map-converter/tools/batch59/finish_map_remote.sh <Map> nav,closure,cook,pak`; backups first (pak, ready record,
  rebake status, .umap, BuiltData: see `takeover/scoring/job_navlast.sh`). With the new rebake.sh installed, FINISH_NAV
  and the `nav` step are no longer needed (any step list ending in closure/cook probes and repairs).
  *rebake.sh proof still to run:* host-b queue line `bash work-mapport/takeover/scoring/job_rebake_proof.sh FR-Chopse
  closure,cook,pak` (my rebake.sh copy + `mapport_env.sh` in `takeover/scoring/`, NAV=0, step list without nav). PASS =
  `takeover/scoring/jobs.log` END line rc=0 with, from the rebake status, `NAV-CHECK FAIL ... on_nav=0/N`, then
  `NAV: ticking-editor nav build (the saved map has no usable nav tiles)`, `NAV OK`, `NAV-CHECK OK on_nav=N/N`, a larger
  .umap, a new pak md5; then `bash verify59/scoring/gate/batch59_score_check.sh FR-Chopse
  /mnt/nvme/ut4/mapport-w/recovered/FR-Chopse/paks/FR-Chopse-Recovered-LinuxNoEditor.pak /mnt/nvme/ut4/checker-client/Linux
  verify59/scoring/score` -> `SCORE-CHECK OK` (before: `FAIL bots have no route (path-driven goals 0 of 138, Lost 136)`).
  The job pushes nothing to host-a and writes no record; previous files in `takeover/scoring/backup/FR-Chopse/`.
  The "run saved the map -> nav build" branch (prep/bake in the step list) is NOT proven by me: the rebuild-prep agent's
  whole-file proof on FR-Ashes01 covers it (expect `NAV: ticking-editor nav build (this run saved the map)` and
  `NAV-CHECK OK`).
  *Gate `batch59_score_check.sh <Map> <pak|-> <client dir> [out dir]`* (host-b copy under test:
  `verify59/scoring/gate/`; runs: `verify59/scoring/score/<run>/` with stdout.log, run.txt, verdict.txt). Type from the
  name (FR-* Flag Run, CTF-* CTF, else DM; SCORE_TYPE/SCORE_GAME override); 240 game s, 6 bots, fixed 30 fps, samples every
  10 game s; wall time 2.5 min alone, 5-6 min when other clients run. Verdict (`score_digest.py`): FR/CTF `SCORE-CHECK OK`
  when >= 1 capture; otherwise `FAIL bots have no route` when path-driven GoalStrings are < 5 % of the samples (the dead-nav
  signature), `FAIL flag never picked up`, `OK route=yes` when the carrier bot had a "Head to enemy base with flag"/rally
  goal without a capture in the time, else `FAIL ... carrier was never routed`. DM: `FAIL bots have no route` as above,
  else OK when total kills >= 3. Tested: recorded runs (FR-andAction dead nav -> FAIL no route; nav-last -> OK captures=3;
  FR-Fort -> OK captures=2; FR-Chopse -> FAIL no route; FR-BrokenStreet -> FAIL flag never picked up) and one live
  standalone run (FR-Fort stock: OK captures=1, kills=18, 78 of 138 goals path-driven, 29 overlap lines). Stock FR-Fort
  gives 1-3 captures in 240 s, so ">= 1 capture" alone would be thin; the route=yes branch is what keeps a held defence
  from failing. NOT calibrated: CTF and DM (chain `verify59/scoring/tools/chain_e.sh` is running CTF-TitanPass and
  DM-Outpost23 stock controls + FR-andAction new/old pak + FR-Chopse; results in `verify59/scoring/fr/chain_e.out`): the
  path-goal list in score_digest.py (PATH_GOALS) was taken from Flag Run strings; check the CTF/DM GoalStrings of the stock
  runs before trusting the 5 % rule there, and whether the stock map names load at all. Not wired into the checker.
  *Objective leg (12ba6d8):* unit-tested (`python3 test_blitz_objectives.py`), compiles, NOT run in the editor. Proof job
  queued on host-a slot 2 behind the census: `takeover/scoring/job_objfix.sh FR-andAction` (leg alone from
  `takeover/scoring/`, then nav,closure,cook,pak; backups `takeover/scoring/backup2/FR-andAction/`; result lines `OBJFIX`
  in `takeover/scoring/jobs.log`: expect `kept spawner ...`, `kept delivery ...`, `removed UTBlitzFlagSpawner_C ... not a
  source position`, `removed UTBlitzDeliveryPoint_C ...`, `OBJECTIVE-CHECK OK spawner=1 delivery=1 from=source`). Then a
  bot match on the new pak must still score. The OBJECTIVE-CHECK line is only in `<Map>_blitzbases.txt`: rebake.sh does not
  repeat it yet (a 2-line hunk next to the NAV block, or run the leg with MAPPORT_OBJECTIVES_DRYRUN=1 as a rebake check).
  `gates/blitz_gates_editor.py` G1/G2 still look the dump up by NAME (reports SOFT "no ground-truth transform") and check
  only the first actor of each class: should use `blitz_objectives.objectives()` and count.
  *Not done:* which leg after the nav build drops the tiles (a plain commandlet save does not); host-b census; rebake.sh
  proof on Chopse; objective-leg editor proof and its rebake line; CTF/DM gate calibration; gate into the checker; the
  FR-BrokenStreet floor (collision legs: recovered `/Game/MapTemplates/SM_Template_Map_Floor` has no collision; make
  "NO FLOOR under a PlayerStart" a `-CHECK FAIL`); re-test of BrokenStreet/Chopse after their fixes; FR-Chopse's 28
  unhandled BP actors were not looked at (its bots never left the bases for the nav reason alone).
  Client-side tools: host-b `verify59/scoring/tools/` (frx.sh, carrier.py, goals.py, navgraph.py, navreach.py,
  score_digest.py), runs `verify59/scoring/fr/`. Host-side: `work-mapport/takeover/scoring/` on both hosts.
  **SUCCESSOR STATE (worktree `scoring2`, branch `agent/scoring2`; updated 06:20Z 2026-12-25; supersedes "HAND-OVER STATE" above where they differ).**
  Host dirs: host-a `work-mapport/takeover/scoring2/` (jobs, lists, navpass/), `/mnt/nvme/ut4/mapport/verify59-n3/scoring/`
  (client work on host-a's GPU: `gate/`, `paks/`, `score/<run>/`, `drycheck/`); host-b `work-mapport/takeover/scoring2/`.
  *rebake.sh nav change: PROVEN and INSTALLED (operator, 05:51:33Z, `nav_probe.py rebake.sh` @ 4ae640f, both hosts; that
  rebake.sh has no dec4a23).* FR-Chopse proof (host-b, step list `closure,cook,pak`, NAV=0): `NAV-CHECK FAIL ... on_nav=0/20`,
  `NAV: ticking-editor nav build (the saved map has no usable nav tiles)`, `NAV OK`, `NAV-CHECK OK on_nav=20/20`, .umap
  7,702,260 -> 8,096,097, pak 960e7a8efbb0 -> d84bb7c095b9, rc=0. Gate on host-a's GPU (05:51Z, overlaps 0):
  `SCORE-CHECK OK captures=1 ... path_goals=80 of 128, lost=1` (before: FAIL no route, 0 of 138, Lost 136).
  **OPEN FINDING (not chased): the bot-match client can hit the 12 GB container cap near the end of the 240 s.** Kernel
  memcg OOM kills on host-a: FR-Chopse at game second ~220 (05:54:59Z, anon-rss 9.2 GB, wall 220 s, no other client);
  FR-andAction at game second ~230 (06:21:04Z, anon-rss 8.7 GB, wall 340 s, 49 overlap lines with the real check of the
  same map). The same FR-andAction pak alone at 05:55-06:02Z (wall 418 s, host load 37) finished rc=0 with 1.8 -> 2.9 GB
  (docker stats every 20 s). So it is NOT map-specific; the two killed runs were the FAST ones (wall close to game time).
  Untested guess: something queued per frame (the CSV profiler behind `-csvCaptureFrames`, which carries the samples)
  is not drained when frames come fast. Not measured on host-b (uncapped there). The gate reports a killed client distinctly
  (below): an OK seen before the kill stands, a FAIL becomes NA (retried once by the checker, then held as "not judged").
  Third kill, with a 3-4 s `docker stats` trace (stock CTF-TitanPass, host-a `verify59-n3/scoring/score/mem_titan.log`):
  flat at 4.5-4.8 GB for 3 min, then 4.76 -> 8.1 -> 8.6 -> 10.1 -> 11.8 GB in 15 s (06:41:55-06:42:11Z) and killed at game
  second 50. `docker events`: the other client on the GPU (the check loop's ut4view-v1-FR-8-Ball-v02) had ended at
  06:41:45Z, ten seconds before the runaway; the andAction kill also came right as the overlapping check ended; the Chopse
  kill had no other client at all. Runs that stayed slow to the end (andAction alone under load 37, the old Face II pak
  with 75 overlap lines: flat 4.0 GB, rc=0) were not killed. So the runaway starts when the client gets the GPU to itself
  = renders fast; it is sudden, not an accumulation, so a shorter match does not avoid it. Untested guess: offscreen frames
  (`-RenderOffscreen`, 1280x720) or another per-frame queue produced faster than drained when the fixed-step benchmark
  runs unthrottled. Next test (one run each, 4 s trace, GPU otherwise idle): a frame cap (`t.MaxFPS 30` as the first
  csvExecCmd), then without `-RenderOffscreen`. Until then the gate must NOT run in a capped check loop (cbb11d8 not to be
  installed): an OK seen before the kill stands, but a FAIL becomes "not judged" and would hold maps wrongly.
  CTF calibration (score_digest PATH_GOALS + "Attack objective", "Return to base with enemy flag", "Find friendly flag
  carrier"): stock CTF-TitanPass (host-b run of 04:57Z) 87 of 138 path-driven, 3 captures; a dead-nav CTF map (Face II old
  pak, below) 0 of 138, "Lost" 89 - the 5 % rule separates them as in Flag Run.
  *Census (nav_probe.py; a host's line counts ONLY for maps built on that host - the probe reads that host's .umap; builder =
  host-a `batch59/claims/<Map>/owner`, "built on host-b" or a `wN` label = host-a):*
  host-a-built, FAIL (19): 8-Ball-v02, Avast, Basilica-v2, CastleRush, CastleTest03, CelticCavesV14, Ceres, Cheops,
  ChocolateFactory, ChurchAttackA3, Coastal, D-Day-v3, District-CUP, FaceClassic-v04 (ready); CTF-EyeofRa58, FR-Fort5 (ready,
  plain-stem found-source maps: NOT in the pass, see checker below); CaveAssault, Foundry-WIP6, Gardens02 (pending); plus
  FR-Blackstone-stock (record `failed`, no pak: left out). host-a-built, OK (17): andAction (repaired), Ashes01, BrokenStreet,
  AlphainSpain, Aquarium, Aycombohon, Blackstone, Blackstone-UC, CanyonWIP4, Canyon_MMT, Chill_V2, CTF-Castle, DM-EKPlayground,
  DM-GD57_Korbin, DM-Mik14b, DM-OrbitalDebris (+ FR-Chopse's stale host-a copy reads OK: ignore). Not probed on host-a:
  Downtown-v02, Flux_UT4, Heist+ (no pak / failed builds).
  host-b-built (census 05:46-06:14Z): **29 of 29 FAIL** - Face2 (CTF), CWLv9d, CYA, Cheops-v01, City, Cliffhanger, Crescendo,
  Decimatus-Beta005W, Diesel, Diofra, District-v5, DormantCoast, Double_Loh_Heaven, Downtown-v01, Emberstorm, EternalCave-V5,
  FFwip7, Fallen-v13, Fallen-v14, Farage, Forever-Beta003, Fortress-V5, FudgeFactory, Garden, Gardens01, Gardens03, Grim,
  H21-Alpha0007W, citadel; OK only FR-Chopse (the proof build in host-b's tree; its pak was never pushed, the published one is
  dead). Not probed: FR-HighRoad-UC (no pak yet). host-a's lines for host-b-built maps disagree in 12 cases (e.g. Cheops-v01,
  CYA, Diesel OK there): they judge stale copies.
  *Nav-last pass (`tools/batch59/job_navlast_pass.sh`, 9b4d913 + the fd-9 fix; one rerun-slot job per host):* list file
  `<Map> [census md5]`; per map backup (pak, record, rebake/nav status, .umap, BuiltData -> `takeover/scoring2/navpass/backup/`),
  `FINISH_NAV=1 finish_map2.sh | finish_map_remote.sh <Map> nav,closure,cook,pak` (origin/mapsrc/plain stem from the map's
  record), result line in `takeover/scoring2/navpass/navpass.tsv` (REPAIRED | NAVFAIL | FAILED rc=N | SKIP-OK | SKIP why); a
  map whose .umap changed since the census is probed first; `done/<Map>` makes two slots share one list; stop file
  `navpass/NAVPASS_STOP`; `NAVPASS_DRY=1` lists. Each repaired map goes pending + check queue (normal path), holds untouched.
  host-a: `navlast_host-a.list` (17 maps) queued by the operator in `takeover/rerun2.queue` 06:0xZ; host-b: `navlast_host-b.list`
  (29 maps, Chopse without md5 = unconditional) handed to the operator 06:16Z. Estimate 5-6 min/map (cook median 143 s on
  host-b, 104-382 s on host-a): host-a ~1.7 h in one slot, host-b ~2.5-3 h.
  *Objective leg (12ba6d8 + 81b95c1; NOT installed):* first editor run = the predecessor's `job_objfix.sh FR-andAction`
  (05:48-05:53Z, host-a): kept UTRedFlagBase_4 / UTBlueFlagBase_5 at the source transform, removed the pair at (0,9500,2954) /
  (0,-8400,2954), `OBJECTIVE-CHECK OK spawner=1 delivery=1 from=source`, pak c58695005f50. Client (host-a GPU, overlaps 0):
  `SCORE-CHECK OK captures=2 kills=35 path_goals=95 of 138`; world census 1 UTBlitzFlagSpawner_C (UTRedFlagBase_0) + 1
  UTBlitzDeliveryPoint_C (UTBlueFlagBase_0) + 1 UTRedBlitzFlag_C, game state `FlagSpawner`/`DeliveryPoint` = those two.
  **Who lifts the real actors' Z: `snap_gameplay_actors.py` (convert step 13.5)** - a base "below" the nav-mesh floor at its
  XY is raised to floor + 2 ("floor-snap ... was buried below floor", +9..+28 uu on 20+ maps: the nav surface sits above the
  real floor). Consequence found on FR-Aquarium (a "no fallback" map) and FR-City: faithful_restore no longer finds the
  lifted actor within 1.5 uu and imports the author's actor AGAIN -> two delivery points at the same XY (exact Z + lifted Z).
  So duplicates are not only the 24 fallback maps: every map with a floor-snap line for an objective is a candidate.
  81b95c1: a live objective within 1.5 uu XY and 64 uu Z of a source one is the source's (kept, never replaced; the exact one
  wins, a second one at the same place is removed); `MAPPORT_OBJECTIVES_CHECK=1` = read-only verdict; rebake.sh repeats it
  before closure/cook (`OBJECTIVE-CHECK OK|FAIL`, only for dumps with Blitz objectives and only with a leg that knows the
  mode; `MAPPORT_OBJECTIVE_CHECK=0` off). A source with 2 delivery points (FR-CYA) stays as authored and says so in the OK
  line - the coordinator's "exactly one" would need a decision which one to drop. Read-only proof (host-a slot 1,
  `takeover/scoring2/objcheck.log`, .umap md5 unchanged in all): andAction OK 1+1; Aquarium FAIL (second delivery point,
  above); 8-Ball-v02 FAIL (real pair kept with "Z +12.0 (floor snap)", fallback pair would go); Avast: see the log.
  NOT proven: a WRITING run of 81b95c1 (the andAction rebuild used 12ba6d8), the rebake.sh hunk in a real rebake.
  Install set when proven: `blitz_objectives.py fix_blitz_bases.py` @ 81b95c1 (module first); `rebake.sh` @ 81b95c1 only
  adds the read-only check line and carries dec4a23 - leave it out until both are proven. The leg runs in the convert only.
  Repair of built maps = the pass job with `NAVPASS_OBJFIX=1` (leg before the nav build; `NAVPASS_LEG_DIR` for an
  uninstalled copy; list line `<Map> obj` = objective repair only, finish skipped when the leg changed nothing; a leg
  without `done` restores the .umap from the backup; verdict in TSV column 11). Host copy with that switch: host-a
  `takeover/scoring2/job_objpass.sh` (the queued nav-last instance keeps the older file). ACTING proof of 81b95c1 queued at
  the end of host-a slot 1 (06:17Z, behind the floor job and floor sweep): `aquarium.list` -> `takeover/scoring2/objpass/
  navpass.tsv`; expect `kept ... UTBlitzDeliveryPoint_81`, `removed UTBlitzDeliveryPoint_C UTBlueFlagBase at (...,-2355.6)`,
  `OBJECTIVE-CHECK OK spawner=1 delivery=1 from=source`, REPAIRED; then gate the new FR-Aquarium pak. Objective-only list
  for host-a's nav-OK maps: `takeover/scoring2/objfix_host-a.list` (9 maps); host-b has none (all 29 are in its nav-last list:
  run that with NAVPASS_OBJFIX=1 once the leg is installed, or follow with `obj` lines).
  Not done: the snap leg's false "buried" (should trace real collision, or skip a base that already stands on collision);
  `gates/blitz_gates_editor.py` G1/G2 by name; on a CTF map the blitz gates print G1/G2/G3 FAIL (no Blitz actors: noise).
  *Gate (`batch59_score_check.sh` + `score_digest.py`, 7912a91 + later):* `SCORE_DOCKER_ARGS` (caps), `SCORE_GATE_WAIT_S`
  (bounded wait for a free GPU), a client killed mid-match (rc 137) -> `SCORE-CHECK NA client killed ...` (exit 4) unless the
  digest was already OK (`killed=yes`), "did not run" is NA too; diagnostic fields `spawners= deliveries= bases= flags=
  gs_spawner= gs_delivery= last_game_s=`. Use absolute paths for the pak and out dir (docker volumes).
  *Checker (`batch59_check.sh`; NOT installed):* (1) pak name, origin and mapsrc dir from the map's record (found-source maps
  pack as `<Map>-LinuxNoEditor.pak`, origin upgrade-5.8 / mapsrc-src). Dry check of FR-Fort5 (host-a
  `verify59-n3/scoring/drycheck/`, harness `drycheck.sh <Map> <script dir>`: scratch build dir, record call echoed): fetched,
  loaded, PASS, missing 0, dark 0.03/0.01, **unbuilt=1091 -> the loop would write `failed`**. The found-source maps' ready
  records were NOT made by the loop (no results row on either host; record has `lighting_note` "author lighting; 45 lights /
  1091 primitives unbuilt on 5.9"): they need a reviewed acceptance of author lighting before they may go through the loop.
  (1b) `claims/<Map>/acceptunbuilt` (reason; operator wrote it for FR-Fort5, CTF-EyeofRa58, CTF-Castle and the four DM-*
  found-source maps, 06:1xZ): unbuilt lighting does not fail the map, the ready note carries the reason + the measured count
  (880ffb3). Nav-last list for the found-source maps: host-a `takeover/scoring2/navlast_host-a_plain.list` (CTF-EyeofRa58,
  FR-Fort5; CTF-Castle and the DM maps probe OK) - only AFTER the checker with (1)+(1b) is installed on both loops; they
  have no `<Map>-actors.json` and have never been through finish_map2 by this agent (unproven path).
  (2) bot match after a passed check (cbb11d8; dry run on host-a 06:13-06:21Z: FR-andAction check PASS, then
  `SCORE-CHECK OK captures=2 ... gs_spawner=UTRedFlagBase_0 gs_delivery=UTBlueFlagBase_0 ... killed=yes`, record call
  `--hold` only because of the operator's hold file): `batch59_score_decide.sh` (score_wanted / score_retry / score_decide;
  `bash test_score_decide.sh`, 25 cases), `SCORECHECK=1|0|all`, FAIL or no verdict holds unless `claims/<Map>/acceptscore`,
  one retry on NA or FAIL-under-overlap, note "bot match OK (...)" in the ready note, results column 13, output in
  `<Map>/score/` + `score.line`; `IDLE_PREF=1`: a loop whose host runs another UT client container waits 20-40 s before it
  claims. `tools/batch59/test_check_claims.sh` counts the label in column 12 now (CLAIM TEST OK with the new script).
  Install set: `batch59_check.sh batch59_score_check.sh batch59_score_decide.sh score_digest.py` into each loop's dir.
  *Face II (CTF-Face2-UT99_metal-4):* source and built map both hold exactly 1 `UTRedFlagBase_C` + 1 `UTBlueFlagBase_C` (stock
  CTF bases, spawned by import_gameplay as RESTORED_UTRedFlagBase_2 / RESTORED_UTBlueFlagBase_2; snap lifted blue 520 -> 536);
  `fix_blitz_bases.py` did not run (correct). 7 `Generic_Lift` failed in import_gameplay (`Accessed None ... property Mesh`)
  but Generic_Lift3..7 are in the built .umap (restored by a later leg; client behaviour not looked at). Nav probe on host-b:
  FAIL on_nav=0/38. BEFORE (old pak ceaedb705cc8, host-a GPU 06:47-06:53Z, 75 overlap lines, rc=0): `SCORE-CHECK FAIL bots
  have no route (path-driven goals 0 of 138, Lost 89)`, captures 0, kills 6, bases=2, flags_seen=2; GoalStrings include
  "Wait for lift to stop moving" (7), so the lifts exist and move in the client. Nav-last queued at the END of host-b `rerun.queue` 05:59Z (`takeover/scoring2/face2.list` through the
  pass job; result in `takeover/scoring2/navpass/navpass.tsv`). **DONE 07:35:55Z:** REPAIRED in 295 s, `NAV-CHECK OK
  on_nav=38/38`, .umap 2,006,360 -> 2,134,383, pak ceaedb705cc8 -> b30fa35aff28, pushed, re-checked by host-b's loop (PASS,
  0/0, dark 0.30/0.17; pending only for the HARD skybox finding). **AFTER (host-a GPU 07:40-07:46Z, rc=0): `SCORE-CHECK OK
  captures=2 team_score=2 kills=24 path_goals=87 of 138 lost=7 bases=2`** (stock CTF-TitanPass: 3 captures, 33 kills, 87
  of 138). Reported to the operator, who writes the `accepthard` claim + note and queues the re-check. Left over: 7 "Lost"
  samples after the repair (stock 0), blitz gates noise on CTF, whether all 7 lifts are in the map.
  Memory trace of that run: flat 2.6 GB until 07:46:03Z, then +0.15 GB/s to 7.6 GB at the end (07:46:40Z), no other client
  on the GPU: the growth began near game second ~225, as in the Chopse (killed at 220) and andAction (230) runs.
  **scoring2 STOPPED at its context limit 07:50Z 2026-12-25 - what a successor picks up, in order:**
  (a) *Acting proof of the objective leg 81b95c1* - job is QUEUED (host-a `takeover/rerun.queue`, behind the floor sweep; do not
  queue it again): result line for FR-Aquarium in host-a `takeover/scoring2/objpass/navpass.tsv` (col 3 REPAIRED, col 11
  `OBJECTIVE-CHECK OK spawner=1 delivery=1 from=source`), leg status `takeover/scoring2/objpass/FR-Aquarium_blitzbases.txt`
  (expect `kept delivery UTBlitzDeliveryPoint_81 ...`, `removed UTBlitzDeliveryPoint_C UTBlueFlagBase at (18748.7,-19173.9,
  -2355.6)`), backups `takeover/scoring2/objpass/backup/FR-Aquarium/`. Then gate the new pak on host-a's GPU:
  `S=/mnt/nvme/ut4/mapport/verify59-n3/scoring; SCORE_GATE_WAIT_S=240 SCORE_DOCKER_ARGS="--memory 12g --memory-swap 12g
  --cpu-shares 256" bash $S/gate/batch59_score_check.sh FR-Aquarium /mnt/nvme/ut4/mapport/recovered/FR-Aquarium/paks/
  FR-Aquarium-Recovered-LinuxNoEditor.pak /mnt/nvme/ut4/checker-client-n3/Linux $S/score` -> want `SCORE-CHECK OK`,
  `spawners=1 deliveries=1`. PASS = tell the operator: install `blitz_objectives.py fix_blitz_bases.py` @ 81b95c1, then the
  repair lists (`objfix_host-a.list`; nav-last lists with NAVPASS_OBJFIX=1). A FAILED row restores the map by itself.
  (b) *Lifts (coordinator item 2), cause FOUND, fix written, unproven:* Face II's source has 7 `Generic_Lift_C` (Mover2_Lift
  ..Mover7_Lift, Mover8); the built map has 7 too (labels Generic_Lift, Generic_Lift2..7, names Generic_Lift_C_0..6) - NOT
  from a later leg: `spawn_actor_from_class` raises because the lift's construction script (`GetStops`) reads the unset
  property `Mesh`, but the actor is already created; import_gameplay logged SPAWN-FAIL, counted it skipped and never applied
  the label or the author's instance properties (Lift Destination, Lift Time, Lift Mesh, sounds, scale). So the lifts stand
  at the source position with the Blueprint's DEFAULT travel. Commit "import_gameplay: ... adopted" (on fidelity-v4):
  the orphan is adopted, configured, construction script re-run (`SPAWN-ADOPT`, `ADOPT-CHECK FAIL` if it still raises).
  Compiles only. Proof needed: a re-convert of Face II (or FR-Cliffhanger, 3 lifts) -> `SPAWN-ADOPT` x7, props listed,
  lift travel in the client = the author's (compare `Lift Destination` of the dump with `getall Generic_Lift_C` in a client).
  (c) *Coordinator item 1, NOT started:* blitz gates N/A on non-FR maps + class lookup (`gates/blitz_gates_editor.py` should
  use `blitz_objectives.objectives()`); CTF gates (exactly one red + one blue flag base, each on the nav mesh - reuse
  `nav_probe.py`'s projection); rebake `OBJECTIVE-CHECK N/A (not Flag Run)` and the CTF form `OBJECTIVE-CHECK OK red=1
  blue=1 on_nav=2/2` (today the rebake hunk simply does not run on a dump without Blitz objectives).
  (d) *Coordinator item 4, NOT started:* where the bots are when "Lost" on Face II (7 of 138 samples after the repair): the
  gate samples `UTBot Pawn` + GoalString but no positions - add `getall UTCharacter` location sampling (the predecessor's
  `verify59/scoring/tools/carrier.py` on host-b reads positions) and project the spots with nav_probe.
  (e) *Gate memory runaway* (numbers above): test `t.MaxFPS 30` / no `-RenderOffscreen` on an idle GPU before cbb11d8 is
  installed. (f) host-a nav-last pass was at 6 of 17 (all REPAIRED) at 07:41Z; host-b's 29-map line: ask the operator.
  (g) Checker 880ffb3 (stem + acceptunbuilt) is ready for install; then `navlast_host-a_plain.list`.
  **scoring3 STATE (worktree `scoring3`, branch `agent/scoring3`; opened 07:50Z 2026-12-25; this block is rewritten as results come in).**
  SCORING3-BEGIN
  Host dirs: host-a `work-mapport/takeover/scoring3/` (jobs, uninstalled leg copies, `gp/` gate outputs), host-a
  `/mnt/nvme/ut4/mapport/verify59-n3/scoring3/` (client work: `gate/` = gate copy + `g.sh` (one gate run + 5 s memory trace) +
  `gq2.sh` (serial client queue: lines of `gq.txt`, log `gq.log`, stop `touch GQ_STOP`) + `liftride.sh`; `score/` runs,
  `out_<tag>.txt` verdicts, `mem_<tag>.log`, `ride_<tag>.txt`); host-b `work-mapport/takeover/scoring3/`.
  *OBSERVED 07:52Z: host-b's 29-map nav-last pass was never queued* (`navlast_host-b.list` is not in host-b `rerun.queue`, 0 lines
  in `rerunq.log`; only Face II's one-map job ran). host-b's `takeover/scoring2/job_navlast_pass.sh` is the OLD file (no
  NAVPASS_OBJFIX); the current one is `takeover/scoring3/job_navlast_pass.sh` on both hosts (= repo).
  *Queued by me (do not queue again):* host-b `rerun.queue` end (07:57Z / 08:00Z): `job_bp_repair.sh CTF-Face2-UT99_metal-4
  FR-Cliffhanger` (lift probe -> repair -> probe -> nav,closure,cook,pak; log `takeover/scoring3/bp_repair.log`) and
  `job_objgates_proof.sh CTF-Face2-UT99_metal-4 FR-CYA` (read-only; `takeover/scoring3/objgates.log`); host-a `rerun2.queue` end
  (08:00Z): `job_objgates_proof.sh FR-andAction FR-8-Ball-v02 DM-Mik14b` (read-only).
  *Objective leg 81b95c1, ACTING run on FR-Aquarium (host-a slot 1, 08:12:36Z start; `takeover/scoring2/objpass/`), OBSERVED:*
  `FR-Aquarium_blitzbases.txt`: `kept spawner UTRedFlagBase at the source transform (19567.3,3681.1,-212.9) team=0`, `kept
  delivery UTBlitzDeliveryPoint_81 at the source transform (18748.7,-19173.9,-2367.4) team=1`, `removed UTBlitzDeliveryPoint_C
  UTBlueFlagBase at (18748.7,-19173.9,-2355.6): not a source position`, `save_map ok=True`, `OBJECTIVE-CHECK OK spawner=1
  delivery=1 from=source`, `done`; finish: `NAV OK`, `NAV-CHECK OK on_nav=12/12`, cook running at 08:23Z. Verdict of the proof
  = TSV row + the gate on the new pak (queued at the front of my client queue when the row appears): see below when written.
  *Lifts, "before" in the client (Face II pak b30fa35aff28, run `score/ride-f2before-1225T081222`, 08:15-08:20Z, 57 overlap
  lines, rc=0), OBSERVED:* all 7 `Generic_Lift_C_0..6` carry `MoveLoopSound = A_Elevator_Metal_Loop03_Cue` and `CloseStopSound
  = A_Door_Metal02_CloseStop_Cue` = the Blueprint's defaults; the source has `DoorsMod_General_mlift1loop_Cue` /
  `..._mlift1end_Cue` (6 of 7 lifts; Mover6_Lift sets no loop sound). So the author's instance properties are NOT on the
  lifts (the SPAWN-FAIL `continue` skips the whole property pass). Destination / time / mesh have names with spaces, which
  `getall` cannot address: INFERRED to be defaults too until the editor probe (`bp_props_probe.py`, queued on host-b) says so.
  The human-pawn ride of that run measured NOTHING (no character capsule in any of 180 samples: `ChangeTeam 0` + `ke *
  StartMatch` gave a pawn-less player on CTF with `BotFill=0?ForceNoBots=1`); replaced by `gate/liftwatch.sh` (6-bot match,
  every pawn position every 15 frames, lowest/highest pawn z at each lift against base z + the author's Lift Destination).
  *Face II "Lost" samples (coordinator item), positions OBSERVED* (gate run `score/score-CTF-Face2-UT99_metal-4-1225T075703`,
  nav-last pak, 6 Lost of 84 goal samples before the client crashed at game s 146): (1900,-136,-1010), (-10702,-89,-942),
  (2391,-457,-1010), (3289,-227,-1010); earlier run: (2640,2,-789). All five lie INSIDE the author's nav bounds volume
  (`_navbounds.txt`: centre (-4600,100,3000), half (11000,5000,7500)), all at the foot of the two towers around the central
  lifts (Mover7_Lift at (2880,17.5,-1605), Mover6_Lift/Mover8 at (-11500,20,-1605)). So it is not a nav-bounds matter.
  INFERRED (to be settled by the nav projection of these points, same host-b job, and by liftwatch): a bot stands on a lift
  platform that stopped at the Blueprint's default travel, mid-shaft, where there is no nav poly.
  *Client crash, OBSERVED twice in two Face II gate runs with 2-3 clients on the GPU (07:55:56Z game s 30, 08:07:38Z game s
  146):* `Assertion failed: !bPostEvaluatingAnimation [SkeletalMeshComponent.cpp:3195]`, rc 139. Not seen in the
  predecessor's 12 gate runs. Cause not looked for. The gate now reports it as `SCORE-CHECK NA client crashed (rc=139) at
  game second N` (or keeps an OK that was already seen, `killed=yes (...)`), never as a map FAIL (e500485).
  *My mistake, 08:12Z:* I copied a new `batch59_score_check.sh` over the one a waiting gate run was executing (bash reads a
  script as it goes): that run died with a shell syntax error (no client had started; FR-8-Ball-v02 re-queued). Scripts in
  `verify59-n3/scoring3/gate/` are replaced by copy-to-temp + `mv` only.
  **RESULTS 08:10-08:30Z (these supersede the "INFERRED" parts above).**
  *Objective leg proof, build side DONE (OBSERVED):* `objpass/navpass.tsv` 08:26:25Z `FR-Aquarium REPAIRED 828 s umap
  8e4dcbf8bef2 -> 7cb6c8fce7c9 pak 4583057716a5 -> 9c9b82245941 NAV-CHECK OK on_nav=12/12 FINISH OK OBJECTIVE-CHECK OK
  spawner=1 delivery=1 from=source`. Client gate on 9c9b82245941: queued first in my client queue (result: `score/out_aquarium.txt`).
  FR-CYA (two AUTHORED delivery points), read-only on host-b (`takeover/scoring3/objgates.log`, .umap md5 unchanged): leg
  check mode `OBJECTIVE-CHECK OK spawner=1 delivery=2 from=source (as authored: ...)`, gates G1 PASS, G2 PASS (2 = source's 2), G3 PASS.
  *Gates N/A + CTF form, proof on Face II (host-b, read-only, md5 unchanged):* `gates: G1:N/A G2:N/A G3:N/A ... C1:PASS C2:PASS |
  OBJECTIVE-CHECK OK red=1 blue=1 on_nav=2/2`. FR + DM proof (FR-andAction, FR-8-Ball-v02 = duplicate pair, DM-Mik14b) is queued
  at the end of host-a `rerun2.queue` -> `takeover/scoring3/objgates.log`. Not installed.
  *Lifts: the predecessor's "Blueprint default travel" is REFUTED (OBSERVED, editor probe `bp_props_probe.py`, host-b,
  `takeover/scoring3/*_bpprobe_before.txt`, and client).* Face II: 7 of 7 source lifts matched at the source position;
  `Lift Destination` SAME x7, `Lift Mesh` SAME x6 (the 7th has none), `Lift Time` / `Wait at top time` SAME x2; DIFF only
  the sounds: 32 of 49 values (author's map-local `DoorsMod_General_mlift1end_Cue` / `..loop_Cue` and explicitly cleared
  start sounds vs the Blueprint's default cues). FR-Cliffhanger: `BPPROPS-CHECK OK source=5 matched=5 props=16 diff=0`;
  client ride on the published pak (`score/ride_cliffbefore.txt`, human pawn, 08:20-08:25Z): rise 810 at Generic_Lift_530
  (authored 810: 5230 -> 6040, the pull-check tester's number), 711 at Generic_Lift4_1514 (authored 711), 4640 at
  Generic_Lift5_1850 (authored 5800 x actor scale 0.8). Who sets them: `faithful_restore.py`'s patch pass ("patched
  actors=183 props set=142" on Face II) - it matches the unlabelled lift by class + position and writes the dump's
  properties; import_gameplay's SPAWN-FAIL `continue` does skip them. So the lifts work by a later leg, as the coordinator
  suspected, but they DO have the author's travel.
  import_gameplay fix, editor run in repair mode on Face II (08:11Z, `MAPPORT_GAMEPLAY_ONLY=Generic_Lift`): `SPAWN-ADOPT` x7,
  `spawned Mover2_Lift (Generic_Lift) props=['Lift Destination', 'Lift Mesh']`, 0 failed, `done`; this editor's Python has NO
  `Actor.rerun_construction_scripts` (each property set re-runs the script). The probe after it still had the 32 sound
  DIFFs, so the job restored the .umap (md5 58be47afb756 before = after: Face II is untouched, no pak change).
  LEFT (small, audio only): the map-local SoundCues `DoorsMod_General_mlift1*` are not in host-b's content tree (recover leg
  does not bring them) and a `null` in the dump (author cleared a default sound) is not applied by either leg.
  NOT proven: the fresh-spawn branch of the adoption (2ce8701: orphan found right after the exception) - only a convert runs it.
  *Face II "Lost" positions are ON the nav mesh (OBSERVED, `takeover/scoring3/CTF-Face2-UT99_metal-4_navpoints.txt`):* all 5
  points `on_nav=yes in_bounds=yes` (poly 90-139 uu below the pawn centre = the floor it stands on; one 189 above), all 51
  pickups on the mesh (dz -27..-40), one bounds volume. So neither nav bounds nor off-mesh spots: the bots stand on the mesh
  at the foot of the central tower lifts and have no ROUTE from there. Open candidate (not tested): the lift links of the
  path network at Mover6_Lift / Mover8 (two lift actors 2 uu apart in the source, travel 400 and 952) and Mover7_Lift.
  *host-b queue was EMPTY at 08:20Z* (the reconverts ended early); FR-Cliffhanger's saved map still probes `NAV-CHECK FAIL
  on_nav=0/14` there (08:14Z): the 29-map pass has not run.
  **Checker / gate changes asked for by the coordinator through agent messages 08:3xZ (committed, NOT installed):**
  (1) 61cb1ea `batch59_check.sh` + `batch59_notjudged.sh` + `tools/batch59/check/ut4view.sh`: a client killed by the memory
  cap (`[ut4view] client rc=N oom=true` = docker's OOMKilled, read before the container is removed; `--rm` dropped) or
  crashed before the map loaded (rc 139/134/137 after the in-check retry) is NOT JUDGED: no record, queue entry stays, results
  status `NOTJUDGED client-oom|client-crash`, count in `batch59/checknotjudged/<Map>` on the build host; the 3rd in a row ->
  pending "client killed for memory during the check, 3 times in a row (not a map verdict)". `UT4VIEW_ENV="NAME=value ..."`
  hook for the client container. Tests: `bash test_notjudged.sh` (19), `IDLE_PREF=0 bash tools/batch59/test_check_claims.sh
  <scratch> <script>` (cases T-Oom, T-Crash; IDLE_PREF=0 is needed on a host with live client containers) = CLAIM TEST OK.
  (2) 3cadc87 + later: gate lines `SCORE-CHECK NOTJUDGED client-oom|client-crash rc=N|client-wall at game second X of S; ...`
  (exit 4; an OK seen before stands), also `... before the match` for a startup crash. (3) 1762a18 `SCORECHECK=defer`: the
  loop on a GPU that cannot run the bot match (host-a UHD 630) leaves a passed map pending "check passed on <label> ...;
  awaiting the bot match" and queues it in `batch59/scoreq`; loops with `SCORECHECK=1` take scoreq entries when checkq is
  empty, check again and run the bot match (test: loop A defers, loop B's record is the ready one; 3 of 6 went through scoreq).
  Intended start settings: host-b `SCORECHECK=1`, host-a `SCORECHECK=defer`.
  **My client runs moved to host-b's GPU 08:37Z** (coordinator: the memory bursts are specific to host-a's UHD 630): dir
  host-b `/mnt/nvme/ut4/mapport/verify59/scoring3/` (same layout: `gate/gq2.sh` queue `gq.txt`, log `gq.log`, `score/out_<tag>.txt`,
  `score/mem_<tag>.log`; "recovered" = the pak is fetched from host-a's `recovered/`). host-a's queue of mine is stopped (GQ_STOP)
  after the FR-Aquarium gate. First host-b run: stock FR-Fort alone, `SCORE-CHECK OK captures=2`, wall 165 s, container memory
  1.7 -> 5.2 GB rising smoothly (no burst). Stock CTF-TitanPass: client crashed 5 s after start (rc 139, `Assertion failed:
  (Index >= 0) & (Index < ArrayNum) [Array.h:1311]`), re-queued.
  **TASK 1 VERDICT 09:08Z: objective leg 81b95c1 = PASS (acting proof on FR-Aquarium).** Install set: `blitz_objectives.py
  fix_blitz_bases.py` @ 81b95c1, module first (the proven host copies have the md5 of that commit: ffd90dc86b90 /
  3d41a8c44f5b; HEAD's blitz_objectives.py is a superset with the CTF helpers, unproven in a convert: not this install).
  Client evidence, host-b GPU, pak 9c9b82245941 (`verify59/scoring3/score/out_*.txt`): world census in 4 of 4 runs
  `spawners=1 deliveries=1 flags_max=1 gs_spawner=UTBlitzFlagSpawner_C_1 gs_delivery=UTBlitzDeliveryPoint_0` (the kept
  exact-position point); run aq-new3 (alone, 240 s) `SCORE-CHECK OK captures=1 team_score=3 kills=18 path_goals=76/138 lost=0`;
  aquarium2 (alone) `OK route=yes` 0 captures, kills 16; aquarium (17 overlap lines) `FAIL flag never picked up`, kills 0, the
  three attackers standing at (18792,4015,-213) by their start for the whole match with goal "Get inventory WeaponBase_C_2"
  (NOT understood; one run); host-a run killed for memory at game s 110 (route=yes). Baseline OLD pak 4583057716a5 (two
  delivery points, game state used the snap-LIFTED `UTBlitzDeliveryPoint_C_1`): `OK captures=1 kills=13`. So a capture
  happens at the kept point too; capture rate old vs new is not separated by these runs (further repeats: `aq-old2`,
  `aq-new4`, `aq-old3` in `gq.log`). `SCORE_SECS=600` crashes the client at startup (rc 139 after 14 log lines, twice:
  the csvExecCmds string gets too long): keep 240.
  *Repair lists (generator `tools/batch59/objfix_list.sh`; pass job = `takeover/scoring3/job_navlast_pass.sh`, the repo file):*
  host-a `takeover/scoring3/objfix_host-a_A.list` (23 `obj` lines, ready first: every host-a-built FR map whose nav is fine or
  already repaired, incl. FR-HornWood04 built after the census; without andAction and Aquarium) - queue line (slot 1):
  `NAVPASS_OBJFIX=1 FINISH_ID=3 bash /mnt/nvme/ut4/mapport/work-mapport/takeover/scoring3/job_navlast_pass.sh
  /mnt/nvme/ut4/mapport/work-mapport/takeover/scoring3/objfix_host-a_A.list /mnt/nvme/ut4/mapport/work-mapport/takeover/scoring3/objpass
  > /mnt/nvme/ut4/mapport/work-mapport/takeover/scoring3/job_objpass_A.out 2>&1`; the 4 maps the running nav pass had not
  finished at 09:08Z (`objfix_host-a_notyet.txt`: CaveAssault, D-Day-v3, Foundry-WIP6, Gardens02): after its PASS-END row
  regenerate (`OBJFIX_SKIP="FR-andAction FR-Aquarium" bash takeover/scoring3/objfix_list.sh takeover/scoring2/navlast_host-a.list
  takeover/scoring2/navpass/navpass.tsv > takeover/scoring3/objfix_host-a_B.list`) and queue it with the SAME out dir (maps
  already taken are skipped through `objpass/done/`). host-b `takeover/scoring3/navobj_host-b.list` (37 maps: the 29 of the
  never-run nav-last list in the combined form + 8 maps built since as `obj`; dry run OK) - queue line:
  `NAVPASS_OBJFIX=1 NAVPASS_REMOTE=1 FINISH_ID=25 bash work-mapport/takeover/scoring3/job_navlast_pass.sh
  /mnt/nvme/ut4/mapport-w/work-mapport/takeover/scoring3/navobj_host-b.list /mnt/nvme/ut4/mapport-w/work-mapport/takeover/scoring3/navobjpass
  > work-mapport/takeover/scoring3/job_navobjpass.out 2>&1`. Both need the leg installed first (or NAVPASS_LEG_DIR=<dir with
  the two files>). FR-CYA keeps its two authored delivery points (proven read-only). Until the install every NEW FR convert
  still gets the old leg (fallback pair / snap duplicate): regenerate the lists after the install to catch those.
  *Nav-last pass host-a at 08:57Z (11 of 17):* REPAIRED 9 (8-Ball-v02, Avast, Basilica-v2, CastleRush, CastleTest03,
  CelticCavesV14 [18/27 starts on the mesh], Ceres, Cheops, ChocolateFactory, Coastal = 10 with Coastal), SKIP-OK 1
  (ChurchAttackA3: rebuilt since the census, 7/11), NAVFAIL 1: **FR-D-Day-v3** `on_nav=8/20` after a nav build that
  reported OK (12 player starts around (-668,18017,856) have no poly; its nav bounds are the DERIVED arena box, half extent
  100,200 uu = no author volume; cause not established - the probe's text "tiles missing" is wrong for this case: the mesh
  exists and is partial). FAILED 0.
  *Gate on the first three repaired published host-a maps (host-b GPU, alone, 240 s):* FR-8-Ball-v02 `OK route=yes` captures 0,
  kills 10, path goals 121/138, `spawners=2 deliveries=2 flags_max=2` (duplicate pair still in: obj repair pending), game
  state on the real pair; FR-Basilica-v2 `OK route=yes` captures 0, kills 5, 124/138, same duplicate; **FR-Avast `FAIL flag
  picked up but its carrier was never routed to the enemy base`** (held 8/23 samples, carrier goals "Wander to inventory
  WeaponBase_C_2" x5, path goals 97/138, lost 1, `spawners=2 deliveries=1`, gs_delivery=UTBlitzDeliveryPoint_C_1): the
  carrier has no route to the delivery point = next root cause on that map. None of the three captured in 240 s.
  **STATE AT STOP 09:35Z 2026-12-25 (scoring3 at its context limit; a successor continues from here).**
  *Nav-last pass host-a DONE 09:25Z (17 maps):* REPAIRED 15, SKIP-OK 1 (ChurchAttackA3), NAVFAIL 1 (D-Day-v3, above), FAILED 0.
  The plain-stem list (CTF-EyeofRa58, FR-Fort5) started 09:25:28Z in slot 2 (`takeover/scoring2/navpass_plain.out`, rows in
  the same navpass.tsv); my read-only gates proof (FR-andAction, FR-8-Ball-v02, DM-Mik14b -> `takeover/scoring3/objgates.log`)
  is behind it. host-a obj list for ONE job now: `takeover/scoring3/objfix_host-a_all.list` (28 lines; D-Day-v3 in the combined
  form) - use it instead of the `_A` list, same queue line and out dir.
  *Aquarium repeats (host-b, 240 s):* new pak captures 1,1 (aq-new3, aq-new4), route=yes (aquarium2), FAIL no pickup
  (aquarium, overlapped); old pak captures 1 (aquarium-old), route=yes (aq-old2), FAIL no pickup with kills 0 (aq-old3,
  alone). The "attackers stand at their start, kills 0, no pickup" match happens with BOTH paks (1 of 4 / 1 of 3): a trait
  of the map or of the match start, not of the leg; not understood (candidate: something at the attackers' exit at
  (18792,4015,-213) that sometimes does not open).
  *Gate memory on host-b's GPU (Iris Xe), 14 consecutive completed runs 08:37-09:26Z, container cap 12 GB
  (`verify59/scoring3/score/mem_<tag>.log`, 5 s samples):* peak 3.1-5.8 GB, no kill, no burst (memory rises smoothly over
  the match: stock FR-Fort 2.8 -> 5.2, stock CTF-TitanPass 1.4 -> 5.8, stock DM-Outpost23 2.9 -> 4.9; converted maps 3.1-4.8);
  4 of them overlapped by another client (12-18 samples). Controls: FR-Fort `OK captures=2`, CTF-TitanPass `OK captures=2
  kills=25`, DM-Outpost23 `OK kills=57`. FR-CastleRush (nav-repaired): `FAIL flag picked up but its carrier was never
  routed`, lost 4, path goals 66/138. Client startup crashes on host-b: 1 real (TitanPass first try, `Array.h:1311` assertion)
  + 4 caused by an over-long `-csvExecCmds` string (SCORE_SECS=600 twice; liftwatch with a sample every 15 frames twice:
  rc 139 after 14 log lines) - keep the gate at 240 s and any extra sampling sparse.
  *Gate install set (NOT installed; all at origin/fidelity-v4 HEAD of this block's commit):* `batch59_check.sh
  batch59_notjudged.sh batch59_score_check.sh batch59_score_decide.sh score_digest.py` into each loop's dir +
  `tools/batch59/check/ut4view.sh`; start settings host-b `SCORECHECK=1`, host-a `SCORECHECK=defer` (in `start_check.sh`).
  Rides along in batch59_check.sh vs live 880ffb3: 591051d (acceptfloornodes), b88ca97 (acceptfloor). The checker-only
  install (not-judged rule without the gate) = `batch59_check.sh batch59_notjudged.sh tools/batch59/check/ut4view.sh` with
  `SCORECHECK=0`. Not proven in a LIVE loop: the gate block itself ran only in the predecessor's dry check; the not-judged
  and defer paths only in the stub test.
  *Face II lifts in the client (host-b, `score/watch_f2before3.txt`, bot match, sparse samples):* not a clean measurement
  (the XY filter also catches pawns far above the lift); only Mover5_Lift shows a pawn at z 634 by a lift whose authored top
  is 432. The editor probe is the evidence for Face II, the human-pawn ride for FR-Cliffhanger.
  *Client helper scripts are in the repo:* `tools/batch59/client/` (g.sh, gq2.sh, liftwatch.sh, liftride.sh; host-b paths).
  *NOT done:* Face II / EyeofRa58 lift-link cause of the "Lost" samples (EyeofRa58 waits for its nav repair in the plain
  list); FR-Avast / FR-CastleRush "carrier never routed" (next root causes; `lost_at=` and carrier goals are in their
  verdict lines / stdout.log); D-Day-v3 partial mesh; map-local lift SoundCues + cleared sounds; the fresh-spawn branch of
  the lift adoption; CTF check and gates in a real rebake / convert (objective_check.py, rebake.sh hunk, blitz gates:
  proven only through `job_objgates_proof.sh`); gates on host-b's repaired maps (its pass has not run); `nav_probe.py`'s
  FAIL text for a partial mesh.
  SCORING3-END
  SCORING4-BEGIN
  Agent `scoring4` (worktree `ut4-mc-wt/scoring4`, opened 09:36Z 2026-12-25). Host dirs: host-b
  `work-mapport/takeover/scoring4/` (`t1/` = test copies of the checker files, `real/` = the scratch loop pass),
  host-b `/mnt/nvme/ut4/mapport/verify59/scoring4/` (my client runs: `gx.sh <queue file>` serial diagnostic gate queue,
  `gx.log`, `out_<tag>.txt`, `score/`).
  **TASK 1: gate in the checker, REPORT-ONLY (8b49b03 + 21db681; NOT installed).** `SCORECHECK_HOLD=0` (the default) =
  report-only, `SCORECHECK_HOLD=1` = holding (scoring3's behaviour). Report-only: the verdict is a NOTE
  `bot match: OK captures=N | OK route=yes | OK kills=N (DM) | FAIL <reason> | NOTJUDGED <why>` + `(kills=N path=P/G
  [overlaps=N][; accepted: <acceptscore reason>])`, never a hold; it is also results.tsv column 14 (column 13 keeps the raw
  gate line) and `batch59/botmatch/<Map>` on the build host (`<utc> <loop> <pak sha256> <note text>`, latest only). The
  status file shows it through the record's `reason` (a ready record's reason = its notes; `publish_ready.sh` copies
  `reason` into status-59.json): no publisher change needed.
  *Loop with `SCORECHECK=1` (host-b), map from checkq:* check, then the bot match inline, note in the ready record (as
  before, minus the hold). *Loop with `SCORECHECK=defer` (host-a):* the map goes READY on its check verdict with the note
  `bot match: queued (runs on another check host)` and gets a `batch59/scoreq` entry - unless `batch59/botmatch/<Map>`
  already holds a result for this very pak (sha256 equal): then that text is the note and nothing is queued. *Loop with
  `SCORECHECK=1` taking a scoreq entry in report-only mode:* NO second check and no record call of its own - it fetches
  the pak, plays the match and runs `score_note.py` on the build host (fed over stdin, in the converter's env):
  botmatch file + the note of the READY record through `ready_record.py`'s own `--note` path (plain call with the
  record's own mapsrc / origin / host / checked platforms; the other note parts kept, an older `bot match...` part
  replaced). The record is left byte-identical when it is not `ready` (pending / failed keep their reason), when its
  Linux pak is another build than the one played, or when `claims/<Map>/hold` exists (a plain call would turn a ready
  record pending: not this path's decision); after the call status, pak hashes, client_checked and the dark acceptance
  are compared with before and the old record is put back if anything but the note changed. Results line of such a
  pass: status column `botmatch`. Log: `<loop dir>/botnote.log`.
  *Stuck match rule (coordinator's exception):* `score_digest.py` now reports `still=N/M` (bots that lived >= half the
  samples, min 6, and never got 400 uu from where they were first seen) and the verdicts `FAIL attackers never leave
  their start` (FR/CTF: kills 0, no pickup, still >= 2) / `FAIL nobody moves` (DM: kills 0, all still). Calibration on
  the 17 recorded matches in host-b `verify59/scoring3/score/`: only the two FR-Aquarium standing matches trigger
  (still 2/6 and 3/6); healthy matches 0-1 still, one capturing match 3/6 with kills 4 (not triggered). The loop re-runs
  such a match once (`score_again`: also one re-run for no verdict / FAIL under overlap as before; never more than 3
  runs); when it REPEATS the verdict is `FAIL attackers never leave their start (repeated)` and one line goes to
  **`work-mapport/batch59/score_alerts.tsv` on host-a** (utc, map, loop, pak sha256[12], verdict, run dir).
  *Tests:* `bash test_score_decide.sh` 67 of 67 (canned gate lines: short verdicts, report-only vs holding, the re-run
  sequences), `python3 test_score_digest.py` 9 of 9, `bash test_score_note.sh` 23 of 23 (REAL ready_record.py in a
  scratch work dir: note reaches a ready record, dark acceptance / host / origin / client_checked kept, second result
  replaces the first, pending / failed / rebuilt / held records byte-identical, a later plain Mac-pak call keeps the
  note), `IDLE_PREF=0 bash tools/batch59/test_check_claims.sh <scratch> <script>` = CLAIM TEST OK in report-only (stub
  gate with 6 canned maps: 4 went ready on the deferring loop and got their result from the other loop, alert file = the
  one repeated-stuck map) and with `TEST_HOLD=1` (old deferral). All run on host-b too.
  *Real pass (host-b GPU, scratch copy of the loop against a scratch build-host tree with the real pak, real client, real
  gate, real ready_record.py on a COPY of the record; `takeover/scoring4/real/realpass.out`, 09:48-10:00Z), FR-Cheops-v01
  (repaired by host-b's combined pass 09:43Z, pak sha 8add8d829f95):* (1) `SCORECHECK=defer`: PASS -> record call
  `--from-checker ... --note 'bot match: queued (...); <standing note>; checked with client ... on scratch-n2'`, status
  ready, scoreq entry; (2) `SCORECHECK=1` on the scoreq entry: gate `OK route=yes` (kills 6, path 118/138, 44 overlap
  lines: host-b's own loop ran next to it), results `botmatch` / column 14 `OK route=yes`, record call = plain `--note`
  with the queued part replaced, status still ready, scoreq empty; (3) `SCORECHECK=1` from checkq: check + match
  `OK captures=1` (kills 13, 94/138, alone), record call `--from-checker --note 'bot match: OK captures=1 (...)...'`.
  **INSTALL SET (operator installs; nothing is live):** commit 0950986 (origin/fidelity-v4; = 21db681 + the flag-late
  rule of task 2 + SCORE_STEP). Into EACH loop dir (host-b
  `/mnt/nvme/ut4/mapport/batch59check/`, host-a `/mnt/nvme/ut4/mapport/batch59check-n3/`, `INSTALL_DEST=<dir>
  tools/batch59/install_legs.sh <node> 0950986 ...`): `batch59_check.sh batch59_score_decide.sh batch59_score_check.sh
  score_digest.py score_note.py` (`batch59_notjudged.sh` and `ut4view.sh` are unchanged since the live 61cb1ea: live md5
  on both hosts = that commit's). Nothing goes into a converter work dir (score_note.py is fed to the build host over
  stdin). Rides along vs live 61cb1ea, same on both loops: `batch59_check.sh` = 1762a18 (SCORECHECK=defer + scoreq) +
  21db681 + 0950986; the four other files are new in the loop dirs (score gate as of 0950986). Start settings (in each
  `start_check.sh`, before the `exec`): host-b `export SCORECHECK=1 SCORECHECK_HOLD=0 SCORE_DOCKER_ARGS="--memory 12g
  --memory-swap 12g"` (host-b's start script sets no UT4VIEW_DOCKER_ARGS, so the bot-match container would run uncapped;
  measured peak 3.1-5.8 GB); host-a `export SCORECHECK=defer SCORECHECK_HOLD=0`. Restart each loop at idle (children of
  the loop pid = only `sleep`; kill that exact pid; `bash start_check.sh`). host-b's loop (pid 1597920, started 06:35Z)
  still runs the pre-61cb1ea script. Effects to expect: host-b plays a 4-8 min match after every FR/CTF/DM map that passes
  (its check throughput drops accordingly; host-a keeps checking at full rate and only queues); maps already ready get NO
  bot match until they are checked again (to cover them: `: > batch59/scoreq/<Map>` on host-a for each ready FR/CTF/DM
  map - host-b drains scoreq whenever checkq is empty; not done by me). Switch to holding = `SCORECHECK_HOLD=1` on both
  loops + restart; NOT to be done before the "carrier never routed" cause is fixed (and the coordinator is told).
  *Seen on the way:* standing notes are stale on repaired maps (FR-Cheops-v01's `claims/<Map>/note` still says "extra
  objective actors from a converter fallback ...; bots cannot path until nav-last" after its nav + objective repair): the
  note files of repaired maps need removing by whoever owns them.
  **TASK 2: "carrier never routed" (FR-Avast, FR-CastleRush) - MECHANISM OBSERVED 10:00-10:12Z: the squads have no flag.**
  Not a nav-connectivity matter and not the duplicate objective pair. *Observed (host-b GPU, alone, 240 s, extra one-time
  `getall` commands through SCORE_XCMDS; `verify59/scoring4/out_cr1|aq1|av1.txt`, logs under `score/`):* FR-CastleRush
  (pak 4fa8ffdea8d5, nav-repaired): 4 squads of class UTAsymCTFSquadAI, `Objective` = the delivery point in all 4,
  **`Flag = None` in all 4** at game second 50 and 150; the bots never get a squad goal (no "Get inventory", "Go to
  defense point", "Attack enemy base", "Find flag", "Head to enemy base with flag" in 138 goal samples - only the
  non-squad ones: "Wander to inventory" 46, "Hunt" 33, "Get super pickup" 7 ...); the first sample (game s 10) has NO
  flag object, from game s 20 on `UTRedBlitzFlag_C` exists and is Home. FR-Avast AFTER its objective repair (pak
  41f6ed5d68e9, `spawners=1 deliveries=1`): the same - `Flag = None` x4, no flag object in the first sample, `FAIL ...
  carrier was never routed`, 0 squad goals. Control FR-Aquarium (pak 9c9b82245941): `Flag = UTRedBlitzFlag_C_...` in all
  4 squads, flag in the first sample, `OK captures=1`.
  *Why (game source, `UTAsymCTFSquadAI.cpp:14-40`, `UTGameObjective.cpp:38-47`, `UTFlagRunGame.cpp:2251-2255`):* a squad
  takes its flag ONCE, in `Initialize()` (`Flag = GS->FlagSpawner->GetCarriedObject()`), called when the squad is made
  and by `ReinitSquads()` at every round start; `CheckSquadObjectives()` falls back to the base squad logic while `Flag
  == NULL`. The spawner creates its flag in `InitializeObjective()` - at once, or by a timer after `InitialSpawnDelay`
  seconds when that property is > 0. **The source spawners of exactly these two maps carry the AUTHOR's
  `InitialSpawnDelay` (CastleRush 13.0, Avast 20.0)**; the gate's match starts < 10 s after the map loads (standalone,
  spectator + bots: `ReadyToStartMatch` is fulfilled at once), i.e. BEFORE the flag exists, so round 1 runs with
  flag-less squads. Scan of all 82 source dumps (38 host-a + 44 host-b, `<Map>-actors.json`): a spawner delay is set on
  FR-Avast 20, FR-CastleRush 13, FR-Fortress-V5 20, FR-Hydrodam 15, FR-Mall 20 (+ FR-City's delivery point 2.0, no
  effect); no map that captured or routed in any gate run has one. PREDICTION: Fortress-V5, Hydrodam and Mall show the
  same verdict in a 240 s gate.
  *Whose defect:* INFERRED, not a converter defect - the property is the author's and is converted faithfully (the flag
  appears 10-20 s after load in the client, as authored); the stock game has the same squad code, and in real play a
  match starts later than 20 s after the map load (players ready up; a hub waits for players). It is an artefact of the
  gate's instant start + a stock AI weakness. So no converter leg changes; the GATE must not judge round 1 of such a map.
  *PROOF of the mechanism (one variable: match length; `out_cr2.txt`, 10:11-10:17Z):* FR-CastleRush, same pak, 540 game
  seconds (samples every 20 s, new `SCORE_STEP=600`): built spawner `InitialSpawnDelay = 13.000000` (client `getall`);
  round 1 `Flag = None` x4 and no squad goal; from round 2 on `Flag = UTBlueBlitzFlag_C...` / `UTRedBlitzFlag_C...` in
  all 4 squads, squad goals appear ("Go to defense point", "Attack enemy base (via squad alternate route)", "Go to rally
  point BP_RallyPoint_C_4", "Head to enemy base with flag"), **`SCORE-CHECK OK captures=1`**, team_score 5, kills 44,
  rounds 1,2,3, carrier_route 8, 19 overlap lines, rc 0 under the 12 GB cap. So the delivery point IS reachable on the
  nav-repaired map; nothing is wrong with its nav connectivity, rally points (5 built, used) or defense points (5
  auto-generated).
  *FIX = in the gate, not in a converter leg (0950986, NOT installed):* `score_digest.py` - Flag Run, no flag object in
  the first sample, only round 1 seen and no routed carrier = `SCORE-CHECK NOTJUDGED flag-late: no flag until game second
  N (flag spawner InitialSpawnDelay), squads have no flag in round 1` (exit 4, info `flag_from_s=N`);
  `batch59_score_decide.sh` `score_env` + the loop's `score_run` - after such a line the match is repeated ONCE over two
  rounds (`SCORE_SECS=540 SCORE_STEP=600`: the command string stays as short as 240 / 300) and judged on that; a second
  flag-late line is final (`bot match: NOTJUDGED flag-late ...`). Recalibrated on 21 recorded matches: fires on
  FR-CastleRush x2 and on the repaired FR-Avast, on nothing else; the pre-repair FR-Avast run keeps `FAIL carrier never
  routed` (its fallback second spawner had a flag in the first sample - that pak is gone). Cost: ~6 min more for the 5
  maps with a spawner delay. *Recommended to the PORT (game code, not mine to change):* `AUTAsymCTFSquadAI::
  CheckSquadObjectives` should take the flag from `GS->FlagSpawner` when its `Flag` is still NULL (one line); then a
  match started before the delay ran out also plays round 1.
  *FR-8-Ball-v02 / FR-Basilica-v2 ("routed, 0 captures"):* FR-8-Ball-v02 after its objective repair (pak 9ccae245f569,
  `out_8b2.txt`): `OK route=yes`, captures 0, kills 6, `spawners=1 deliveries=1` (duplicate gone), path goals 122/138 -
  79 of 138 goal samples are "Get inventory", the carrier is routed in 4. Same verdict as before the repair: the
  duplicate pair was not what kept it from capturing. 540 s (`out_8b3.txt`): still `OK route=yes`, captures 0 over rounds
  1,2 (team_score 1 = a defence win), kills 14, path goals 138/162, carrier routed in 4 of 27 samples. FR-Basilica-v2
  after its repair (pak of 10:14Z, `out_bas2.txt`): `OK route=yes`, captures 0, kills 5, 126/138, `spawners=1
  deliveries=1`. So on both the bots path and the carrier is sent to the base, but does not arrive within 4-9 min; WHY
  is not established (not nav-dead, not the duplicate; candidates not tested: the carrier dies on the way / route
  length). Verdict stays `OK route=yes`.
  *FR-Avast, two rounds (`out_av2.txt`, repaired pak 41f6ed5d68e9, 540 s, 10:24-10:30Z):* **`OK captures=1`**,
  team_score 4, kills 12, rounds 1,2,3, carrier_route 5, path goals 129/162, 27 overlap lines. Both maps of this task
  capture once the squads have their flag.
  **TASK 3: FR-D-Day-v3 partial nav - evidence only, no fix (read-only, existing files on host-a; 10:10Z).** (1) The
  nav build's own MapCheck lines (`work-mapport/FR-D-Day-v3_naved.log`): "Navigation relevant Actor couldn't be linked
  to the navmesh" for ArmorBase_C_1, MinigunAmmoPickup_C_1, WeaponBase_C_11, UTBlitzFlagSpawner_C_1, UTRedFlagBase_0,
  BP_Teleporter_New_C_0/1, BP_TeamDoor_C_1/2 - the armor + minigun-ammo pickups are the two `floor2` found falling
  (ArmorBase3, MinigunAmmoPickup_119): the nav gaps and floor2's hole are the SAME places. (2) The source is a BSP map:
  `FR-D-Day-v3-actors.json` has 445 ModelComponents / 2 Models; within 1500 uu of the off-mesh starts (-668,18017,856)
  the dump has 1 StaticMeshActor, 6 BlockingVolumes, 5 player starts - the floor there is BSP. The converted map has no
  BSP (`_bspprobe.txt`: `bsp_components=0`); BSP collision is carried by 8 generated `COLLISION_BSP_0..7` mesh actors
  (`_qa.txt`). INFERRED (not tested): the BSP floor of the attackers' start area and of "Storage" is missing from those
  collision meshes (or from the geometry), so Recast has nothing to build on - not a bounds / tile-limit / agent-step
  matter (`UNavigationSystemV1::Build` 11.25 s, no "bounds are too large" or tile-limit line in the log). (3) The
  HANDOFF's "no author volume" is WRONG for the source: the dump has 1 NavMeshBoundsVolume; the built map got a DERIVED
  box (`_navbounds.txt`: half extent 100,200 x 100,200 x 17,511 uu, i.e. some far actor is in the arena box) - the
  author's volume was not used (why: not looked at). For `floor2`: the hole cause to look for is the BSP -> collision
  mesh step at the Storage floor AND at the red start platform (y ~ 18,000, z 856); the test of the inference = a floor
  trace / `nav_probe.py` with `MAPPORT_NAVPROBE_POINTS` at the 12 starts (prints `near=`), or a client drop there.
  **TASK 6: gates N/A + CTF and the rebake-time objective check.** Proof job DONE 09:42-09:46Z (host-a,
  `takeover/scoring3/objgates.log`, read-only, .umap md5 unchanged in all three): FR-andAction `G1:PASS G2:PASS G3:PASS
  G4:PASS G5:PASS G6:SOFT G7:PASS G8-10:CNV | OBJECTIVE-CHECK OK spawner=1 delivery=1 from=source`; FR-8-Ball-v02
  (measured BEFORE its repair) `G1:FAIL G2:FAIL ... | OBJECTIVE-CHECK FAIL map has 2 objective actor(s) at no source
  position` (correct); DM-Mik14b `G1-3:N/A G6:N/A G7:N/A | OBJECTIVE-CHECK N/A (not Flag Run)`. With scoring3's Face II /
  FR-CYA runs the gate suite and both check forms are proven as PROBES. *rebake.sh:* the live file (4ae640f, md5
  efe23e928dad on host-a) has NO objective check at all - the Flag Run hunk came with 81b95c1, of which only the two
  leg files were installed. Install route WITHOUT the unproven hunks of fidelity-v4 (FLOOR-CHECK 65e6406, QA findings
  847062f, collision step dec4a23, b14041f): side branch **`origin agent/scoring4-rebake-objcheck`, commit 2038862** =
  4ae640f's rebake.sh + only the two objective hunks (81b95c1's and dcc09ec's; 28 lines added, `bash -n` ok). It runs
  the Flag Run check with the LIVE leg (the hunk falls back to the name prefix when blitz_objectives.py has no `type`
  CLI); the CTF branch needs `objective_check.py` + `blitz_objectives.py` @ d21370d beside it. NOT run in a real rebake
  (only the probe job called the same checks): one rebake of an FR and a CTF map with `rebake.sh` from an own dir is
  the missing proof - until then it WAITS. Lift import fix fresh-convert branch: not touched.
  **TASK 4: lifts / CTF.** *CTF-EyeofRa58 after its nav repair (pak 9cbf6ee271a4, CTF mode, `out_eye1.txt`, 10:20Z):*
  `SCORE-CHECK OK captures=4`, team_score 4, kills 21, bases=2, lost 0, path goals 84/138, 18 overlap lines.
  *Face II "Lost" at the central tower lifts = AS AUTHORED, no converter defect (OBSERVED).* Client census in a CTF match
  (`out_f2l.txt`, one-time `getall UTReachSpec_Lift Lift` / `getall UTLift EncroachComponent` at game s 50): all 7
  `Generic_Lift_C_0..6` have their EncroachComponent (`Mesh`); the cooked path network holds 12 lift reach specs, 3 for
  each of `Generic_Lift_C_0..3` = Mover2..5_Lift (the four side lifts, travel 532) and **none for `Generic_Lift_C_4/5/6`
  = Mover6_Lift (-11500,20,-1605), Mover7_Lift (2880,17.5,-1605), Mover8 (-11501.8,18.7,-1600)** - the central tower
  lifts at whose foot the Lost bots stand (name mapping: `takeover/scoring3/CTF-Face2-UT99_metal-4_bpprobe_before.txt`).
  The AUTHOR's own graph (`level/nav.json.gz` in the mapsrc bundle on host-b) says the same: it names Mover2_Lift 12x,
  Mover3_Lift 18x, Mover4_Lift 12x, Mover5_Lift 12x and Mover6_Lift / Mover7_Lift / Mover8 0x; the source has no
  UTLiftExit actor. So the engine's automatic lift-path builder (`AUTLift::AddSpecialPaths`: exits found by traces around
  the lift at each stop) never linked the tower lifts, in the author's editor as in ours; a nav rebuild regenerates the
  four it can. Control, stock DM-Outpost23: 19 lift reach specs over 5 lifts. Nothing to fix in a converter leg; the
  method (the two `getall` lines through SCORE_XCMDS) works for any map with lifts.
  *Face II client crash, 3rd time:* this run died at game second 90, ALONE on the GPU (overlaps=0), rc 139, `Assertion
  failed: !bPostEvaluatingAnimation [SkeletalMeshComponent.cpp:3195]` - the same assertion as scoring3's two Face II
  crashes, so it is not an overlap effect; seen on no other map in ~45 gate runs. The gate kept the capture seen before
  it (`OK captures=1 ... killed=yes`). Cause not looked for (client / port side; map-specific trigger).
  *Flag-late rule in the real loop body (scratch pass, host-b GPU, `takeover/scoring4/real2/realpass.out`, 10:45-10:55Z,
  FR-CastleRush from scoreq, files of 0950986):* run 1 (240 s) `SCORE-CHECK NOTJUDGED flag-late: no flag until game
  second 20 ...`, run 2 started by the loop with 540 s / step 600: `SCORE-CHECK OK captures=1` (team_score 4, kills 42,
  rounds 1,2,3, 39 overlap lines) -> results `botmatch`, column 14 `OK captures=1`, botmatch file, note call `... bot
  match: OK captures=1 (kills=42 path=70/162 overlaps=39); checked with client ...` with the three reviewed note parts
  of that record kept. In this SCRATCH tree the record was then put back byte-identical by score_note.py's guard: the
  real record lists a Mac pak that is not in the scratch tree, so the rebuilt record would have lost it - the guard
  doing its job, not a defect (on the build host the pak is there; `test_score_note.sh` cases 9/10 cover both, 29 of 29).
  **TASK 5, numbers at 10:55:50Z (both passes still running; nothing failed so far).** host-b combined nav+objective pass
  (`takeover/scoring3/navobjpass/navpass.tsv`): 8 of 37 through = 8 of its 16 published maps - REPAIRED 8 (Cheops-v01,
  Chopse, Crescendo, Diesel, District-v5, Diofra, Downtown-v01, Emberstorm), NAVFAIL 0, FAILED 0, SKIP 0; every row
  `NAV-CHECK OK` with all starts/objectives on the mesh (12/12 .. 20/20), `FINISH OK`, `OBJECTIVE-CHECK OK spawner=1
  delivery=1 from=source`; 8.6-25.8 min per map (two instances since ~10:05Z). host-a objective pass
  (`takeover/scoring3/objpass/navpass.tsv`): 10 of 28 - REPAIRED 6 (8-Ball-v02, Avast, Basilica-v2, Blackstone-UC,
  Cheops, ChurchAttackA3), SKIP-OK 4 (Ashes01, CastleRush, CelticCavesV14, Coastal: already one source pair), NAVFAIL 0,
  FAILED 0; all `OBJECTIVE-CHECK OK spawner=1 delivery=1 from=source`. To look at: FR-ChurchAttackA3 `NAV-CHECK OK
  on_nav=6/10` (4 starts off the mesh, e.g. UTTeamPlayerStart5/6 at (25558,1220|1070,2379); it was 7/11 before) - passes
  the 0.5 threshold, cause not looked at. Plain-stem pair: CTF-EyeofRa58 REPAIRED (26/27; gate `OK captures=4`), FR-Fort5
  REPAIRED 09:40Z (13/13; not gated). Gate verdicts on repaired maps so far: Cheops-v01 `OK captures=1` / `OK route=yes`,
  8-Ball-v02 `OK route=yes`, Basilica-v2 `OK route=yes`, Avast `OK captures=1` (two rounds), CastleRush `OK captures=1`
  (two rounds), EyeofRa58 `OK captures=4`.
  **NOT DONE / OPEN (successor):** the passes' final tables (host-b 29 maps left, host-a 18) and the cause of any failure;
  gates on Fortress-V5 / Hydrodam / Mall (prediction: flag-late, then OK over two rounds) and on host-b's repaired maps;
  why 8-Ball-v02 / Basilica-v2 never capture; FR-ChurchAttackA3's 4 off-mesh starts; D-Day-v3 (with `floor2`: BSP floor
  -> collision; why the author's NavMeshBoundsVolume is not used); the real-rebake proof of the objective-check side
  branch; the Face II `!bPostEvaluatingAnimation` client crash; stale `claims/<Map>/note` files on repaired maps; the
  lift import fix's fresh-convert branch; map-local lift SoundCues. Nothing of mine is running on either host; nothing
  was installed, no queue line was added (all my runs were client runs on host-b's GPU from `verify59/scoring4/` and
  `takeover/scoring4/`, one at a time).
  SCORING4-END
- **auto_killz raised KillZ into liquid volumes (03:10Z 2026-12-25; fix committed cbc2d7a, NOT installed; goes in with the merged
  rebuild).** Worktree `killz`. **Old rule** (`auto_killz.py`, convert leg 11.95, since 5c1326f): KillZ = lowest live actor
  whose class name contains PlayerStart/Pickup/Weapon/Ammo/Health/Armor/Powerup/FlagBase/FlagSpawner, minus 120
  (`MAPPORT_KILLZ_MARGIN`), overwriting the `fix_out_of_world.py` value (lowest geometry - 1000). Reason it exists: a pawn
  that drops through a collision seam must reach the kill plane and respawn instead of wedging under the map. It read
  neither the source's KillZ nor any volume. **New rule** (`killz_rule.py`, pure Python, `python3 test_killz_rule.py`):
  (1) the source's own KillZ when the dump's WorldSettings export carries a `KillZ` property (the dump holds only
  non-default properties; engine default is -1048575, `WorldSettings.cpp:116`, UTWorldSettings does not change it; observed:
  45 of 59 dumps carry one, lowest -20000, none carries the default); (2) otherwise floor - margin as before, lowered to
  (lowest bottom of UTWaterVolume / UTPainVolume / PainCausingVolume / PhysicsVolume, from the dump hulls with rotation and
  from the live volumes) - margin (`MAPPORT_KILLZ_LIQUID_MARGIN`, default = the margin). KillZVolume and UTGameVolume do not
  move it. `MAPPORT_KILLZ_DRYRUN=1` = report, no save; `MAPPORT_KILLZ_IGNORE_SOURCE=1` = skip (1).
  **Sizing (offline, `tools/batch59/killz_size.py`, files read 03:05Z; rows = maps with `_killz.txt` AND dump on that host):**
  recorded KillZ above the bottom of at least one liquid/pain volume: **host-a 10 of 27**: FR-AlphainSpain (KillZ 50, bottom
  -730, new -250 = source), FR-Avast (30, -300, new -420), FR-CanyonWIP4 (-1220, -2000, new -2120), FR-Canyon_MMT (-183,
  -1186, new -5000 = source), FR-CastleRush (-420, -600, new -720), FR-CelticCavesV14 (1442, -1154, new 600 = source),
  FR-Ceres (-2820, -4900, new -5020), FR-ChocolateFactory (-625, -877, new -10000 = source), FR-Coastal (-545, -2500, new
  -2620), FR-D-Day-v3 (430, -2634, new -1000 = source); **host-b 6 of 22**: FR-CWLv9d (-552, -8490, new -8050 = source),
  FR-Decimatus-Beta005W (-1570, -3750, new -10000 = source), FR-DormantCoast (-8, -2377, new -2497), FR-EternalCave-V5
  (-1810, -17450, new -20000 = source), FR-Forever-Beta003 (130, -300, new -500 = source), FR-citadel (-45, -270, new -1000 =
  source). In FR-AlphainSpain, FR-CelticCavesV14 (2 volumes), FR-D-Day-v3 and FR-CWLv9d the SOURCE KillZ is itself above a
  volume bottom: kept, as in the source (the leg prints a NOTE). **Side effect of "source wins":** 27 further maps (host-a
  12, host-b 15) have a source KillZ and no affected volume; their KillZ moves DOWN to the source value (e.g. FR-FaceClassic-v04
  -72 -> -8000, FR-Cliffhanger 4040 -> -201, FR-andAction 178 -> -1000): faithful, but the fall-through net is as deep as the
  author's. In no map is the source KillZ above the old computed one. Unchanged: FR-Aquarium, Ashes01, BrokenStreet,
  ChurchAttackA3, Farage. Not sized: maps without `_killz.txt` (mapsrc builds CTF-*/DM-*, maps not yet converted).
  **To apply:** `install_legs.sh <host> <commit> killz_rule.py auto_killz.py` (module first), then the leg must RUN on each
  built map (a rebake does not run it; a re-convert does, or the leg alone + closure/cook/pak). **Proof:** offline test on
  the recorded inputs (FR-Ceres -2820 -> -5020, FR-CastleRush -420 -> -720, FR-Aquarium / FR-BrokenStreet unchanged,
  FR-Canyon_MMT -> source -5000, FR-DormantCoast -8 -> -2497); editor dry run of FR-Ceres queued at the end of host-a
  `takeover/rerun2.queue` (`takeover/killz/job_killz_dry.sh`, no save): result in `takeover/killz/FR-Ceres_killz_dry.txt`
  and `timing.txt` (expect `KillZ: -2820.0 -> -5020.0`, `rule=liquid:UTWaterVolume:UTWaterVolume13`, `DRYRUN`).
- **Converter scope added to the merged rebuild's material work (coordinator, 04:40Z 2026-12-25; NOT started, no owner
  yet): consume the new dumper data.** Dumper 0a8a66e writes (a) sky/reflection cube pixels: bundle `cubemaps/<Name>.raw`
  (first mip as cooked, e.g. PF_FloatRGBA half floats, 6 faces) + `.png` preview + `.json`; (b) `staticParameters`
  {switches:[{name,value,overridden,guid}], componentMasks} on a material instance's `materials/*.json`. To write: import a
  TextureCube from the raw faces (map-local, under /Game/RecoveredMaps) and bind it where the source material/SkyLight
  referenced it (FR-Canyon_MMT and FR-Flux_UT4 skies are the known cases: 23 of 124 FR maps have a cubemap); set static
  switch values when rebuilding an instance on its real parent (`import_recovered.py`, the MAPPORT_MAT_REALPARENT path; 89
  FR maps have instances with a static permutation) - under -nullrhi a static-switch change needs the instance's
  static-parameter update API, check it does not need a shader compile to save. The re-dumped FR mapsrc will be on host-c
  `utcc-stage/fr-redump/` (separate dir + TSV; a build host adopts a map by replacing its mapsrc bundle files - see the
  "UTCC engine-free extraction" bullet). Prove on Canyon_MMT (sky visible in the client) and one instance with a switch.
- **Second check loop (host-a GPU) (05:35Z 2026-12-25; e97ef17 + 49a38f6 + 3c78c95, installed, RUNNING).**
  *Measured (host-a Intel UHD 630 CML GT2, same image `ut4-mapport-editor:mesa24`, Mesa 25.2.8 ANV, same published client
  `exe:56d6281c89f9/manifest:7c89db55dbc5`; by hand, no queue, no record; 05:20-05:24Z, bake lock free, 3 editor
  containers running, 1-min load 5.1 before):* FR-Coastal PASS 10/10, missing 0, unbuilt 0, dark 0.01/0.00, client wall 96 s
  (host-b Iris Xe: 68 s); FR-Aquarium PASS 10/10, 0/0, dark 0.16/0.03, 107 s (host-b 84 s). Per-shot metrics from both hosts'
  `index.json`, all 20 shots: `mean_luma` and `dark_frac` identical, `std_luma` within 0.1, grey / top-2-level share
  within 0.002, same (empty) problem lists: no rendering offset, the thresholds need no change. Peak memory of the client container 3.6 / 4.1 GB; 1-min load
  rose to 15.8 / 19.9 during the runs (other legs were starting at the same time; not separated). No driver error, no
  device loss; `/dev/dri` works for `pick` through the container's `--group-add render/video` as on host-b. NOT measured:
  a check while Lightmass bakes (no bake came up; the loop therefore pauses on the bake lock, see below). Client install
  on host-a: 8.7 GB, 11 min 53 s (the installer also wrote `~/.local/share/applications/ut4-play-59.desktop`).
  *Claims (`batch59_check.sh`):* before a queue entry is processed the loop claims it ON the build host: one remote
  command under `flock` on `batch59/checkclaims/.lock` walks `checkq` oldest first and `mkdir`s `checkclaims/<Map>` (file
  `owner` = `<label> <pid> <start epoch> <queue entry mtime>`); a claimed entry is skipped. The claim goes with the queue
  entry (record written) or alone (record write failed: retried, as before). Takeover only when the claim is older than
  `CLAIM_STALE_S` (3600 s, more than two tries of the 900 s wall) or when it belongs to this label's dead predecessor (same
  label, pid not among this host's check loops); each takeover is a line in `checkclaims/takeover.log`. New behaviour: a
  map queued again WHILE it is being checked stays queued (the entry is removed only when its mtime is still the claimed
  one) - before, that request was lost. `CHECK_LABEL` (default hostname) is results column 12 and ends the ready note
  ("checked with client ... on host-a"); hold/fail notes already name the report host. `BH_LOCAL=1`: the loop runs
  on the build host itself (host-a cannot ssh to itself: no key), `bh()` then runs the same commands locally; the record
  is written by the same `ready_record.py ... --host user@host-a` call, so holds, `--from-checker` and every accept
  file work as on host-b. `CHECK_PAUSE_LOCK=<file>`: no new map while a flock is held on it (read from `/proc/locks`).
  An OLD loop (no claims) next to a new one would double-check: host-b was moved to the new script first (05:33Z, idle).
  Test: `tools/batch59/test_check_claims.sh <scratch> <script>` (stub client; 35 maps, two loops: one record each, the
  requeued one two, young foreign claim untouched until stale, dead predecessor taken over at once, no claim left) - OK
  with both loops on host-a and with loop B on host-b over ssh (`TEST_B_EXTERNAL=1`).
  *Installed / running:* host-b `batch59check/batch59_check.sh` @ e97ef17 (install.log), loop restarted 05:33:13Z with
  `start_check.sh`. host-a NEW dir `/mnt/nvme/ut4/mapport/batch59check-n3/`: `batch59_check.sh`, `ut4view.sh`,
  `view_report.py`, `analyze.py` @ fad9e26 through `INSTALL_DEST=/mnt/nvme/ut4/mapport/batch59check-n3
  tools/batch59/install_legs.sh host-a <commit> batch59_check.sh tools/batch59/check/...` (the harness was NOT in git: the
  three files are now byte copies of host-b's under `tools/batch59/check/`; `ut4view.sh` gained `UT4VIEW_DOCKER_ARGS`,
  host-b still runs its old copy, which is equivalent without the variable), `previews/` (copy of host-b's 77 files),
  client `/mnt/nvme/ut4/checker-client-n3` (hourly sync by the loop, hash in column 10), `start_check.sh` (unversioned,
  like host-b's: `BH_LOCAL=1`, `UT4VIEW_DOCKER_ARGS="--memory 12g --memory-swap 12g --cpu-shares 256"`,
  `CHECK_PAUSE_LOCK=.../batch59/bake.lock`, `nice -n 10`). Loop started 05:33:56Z, pid in `loop.pid`. Results:
  `batch59check-n3/results.tsv`, reports `batch59check-n3/<Map>/view/v1/<Map>/report.html` on host-a.
  *Stop:* `touch /mnt/nvme/ut4/mapport/batch59check-n3/CHECK_STOP` (ends after the current map; remove the file before
  the next start); start only with `bash start_check.sh` from that dir (`setsid nohup ... &`). A loop killed mid-check
  leaves its claim: the same loop clears it at its next start, the other one after 60 min.
  *First real check (host-a loop):* CTF-Face2-UT99_metal-4, queued 05:36Z, fetched 05:37:05Z, record 05:38:53Z (client 89 s,
  report ~18 s): harness WARN only from the black overview (void rule -> PASS), missing 0, unbuilt 0, dark 0.30/0.17 ->
  `pending` "needs a look ... audit HARD: unhandled actor class Rotating_Skybox_Face2_C x1", written to
  `work-mapport/ready/<Map>.json` by the usual call; queue entry and claim gone; host-b did not touch it. Not compared
  with a host-b run of the same map (no client on host-b for this work).
  *Second:* FR-Gardens03, claimed 05:41:36Z, record 05:43:55Z (client 100 s, load 14): WARN, 0/0, dark 0.97/0.42 ->
  `pending`; host-b's FR-Gardens01 and FR-Gardens02 (sibling versions, 05:16Z/05:18Z) gave WARN 0.97/0.42 too, and the
  per-shot figures of Gardens03 here vs Gardens02 there agree within 0.7 luma / 0.003 dark share.
  *Open:* the check QUEUE was empty when this went live and host-b ran 44 checks in 5.2 h (back-to-back capacity ~25/h): what
  waits for host-b's GPU are the testers' own client runs (`verify59/pullcheck`, pairs, score checks), not this queue. Those
  can use host-a's GPU the same way (`ut4view.sh` with `UT4VIEW_DOCKER_ARGS`, client `/mnt/nvme/ut4/checker-client-n3/Linux`,
  one client at a time - the loop does not know about them); nobody has moved them yet.
- **OPERATOR STATE 09:20Z 2026-12-25 (newest).** Since 06:25Z:
  *Installed (both hosts unless said):* checker 880ffb3 then 61cb1ea on BOTH loops (pak stem/origin from the record;
  `acceptunbuilt`; a client killed for memory or crashing before load = NOTJUDGED + retry, pending only after 3 in a row;
  host-b's loop needs a restart at idle to load 61cb1ea); `reconvert_map.sh` c3ebb48 (host-neutral, own backups);
  `qa_findings.py patch_nofloor.py buildwarn_lines.sh` d97f89b (FLOORNODE-CHECK / HOLEPATCH-CHECK hold; no more invisible
  hole patches). NOT installed: objective leg 81b95c1 (Aquarium acting proof ran; gate verdict pending with `scoring3`),
  snap leg fe2a607+d7dc827, floor_check, gate in the checker cbb11d8 (bot match must run on host-b's GPU only), landscape
  fix (proofs running), collision rebake step dec4a23 (+ its force_collision.py - never install origin's rebake.sh without it).
  *Holds:* AlphainSpain, City, BrokenStreet, Aycombohon, Double_Loh_Heaven, D-Day-v3 (hole at the Storage armor pickup,
  cause untraced). Held out of the BUILD queue (claims with "held" owner): Kingscoast01, MoonPatrol, U-Party, Mars
  (landscape root transform fix pending).
  *Time-limited acceptances `claims/<Map>/acceptfloornodes`* (old hole patches; delete when the map's rebuild lands):
  Aquarium, Ashes01, Blackstone-UC, CastleTest03, Cheops, ChocolateFactory, Chopse, Crescendo, Diesel, Emberstorm, FFwip7.
  Rule: only for published maps with 0 floorless nodes or client-shown non-holes; any other published map with floorless
  nodes > 0 gets a client drop first; every NEW build stays strict. `acceptunbuilt` for the 7 found-source maps;
  `accepthard` + note for CTF-Face2-UT99_metal-4 (first CTF map: bots capture after nav-last).
  *Nav-last passes:* host-a 13+/17 (FR-D-Day-v3 NAVFAIL: cause open), then the plain-stem list (EyeofRa58, Fort5); host-b's
  29-map pass was NOT queued until 09:01Z (operator error) - now first in its rerun slot AND a second instance takes worker
  24's slot when that worker exits (`takeover/navpass_w24.sh`, pid file beside it; it restarts worker 24 afterwards).
  *Client memory growth:* closed as a map finding. On host-a's UHD 630 the client grows to the 12 GB cap in 2-5 min on any
  map incl. stock, plain sessions incl.; host-b's Iris Xe does not reproduce it; no malloc env setting helps. Long client runs
  (bot matches) go on host-b's GPU; host-a's loop does short checks.
  *host-d:* ONE worker running since 07:31Z (agent `nxworker`; id 77 label nx; list `mass/1a_fr_host-d.txt`; first map
  FR-Station OK). The extra build host waits for the coordinator's go after 3-5 stable host-d maps (and for its GPU decision).
  *Agents alive:* `scoring3` (objective-leg verdict + repair lists, host-aware gate, pre-CTF items, nav-pass results),
  `floor2` (landscape proofs City/CanyonWIP4/Double_Loh, D-Day hole cause, DormantCoast, floor_check into rebake),
  `coll` (ChurchAttackA3 rebake-step verdict; BrokenStreet re-probe after its rebake), `nxworker`.
- **OPERATOR STATE 06:25Z 2026-12-25 (newest; read before the 05:05Z one).**
  *Installed on both hosts since 05:05Z (all via install_legs.sh, ride-alongs acknowledged):* `xform_chain.py` +
  `faithful_restore.py` f64adea (attach fix, fast hulls) then f7d1a71 (PainCausingVolume / PhysicsVolume / UTKillZVolume
  built); `nav_probe.py` + `rebake.sh` 4ae640f (nav always after the last map save; NAV-CHECK; proven on FR-Chopse) -
  that rebake.sh deliberately lacks dec4a23 (collision rebake step, proof FR-ChurchAttackA3 running), 65e6406 (FLOOR-CHECK)
  and the OBJECTIVE-CHECK hunk; checker fb1b7a2 then e97ef17 (standing note `claims/<Map>/note`; two loops share the queue by
  claim: host-b `batch59check/`, host-a `batch59check-n3/` on its UHD 630 with client `/mnt/nvme/ut4/checker-client-n3`);
  `pak_guard.py` loop on host-a (`batch59/pak_guard.pid`: a ready record whose pak changed goes pending + check queue);
  `utcc_stage.sh` + stager loop (`batch59/mass/stager.pid`). The 7 heavy maps were released; Kingscoast01, MoonPatrol,
  U-Party are HELD out of the queue again (landscape fix pending: claim owner "held").
  *Holds now (`claims/<Map>/hold`):* AlphainSpain (5 starts flagged, untested), City (landscape built too small: street
  void), BrokenStreet (bodiless game volume under an author kill slab; rebake from lights queued host-a slot 1, re-probe by
  agent `coll`), Aycombohon (delivery-point floor = unbuilt door Blueprints), Double_Loh_Heaven (second Landscape actor
  built under the first one's root). The other 14 of the "16" are released with standing notes; FR-andAction is the first
  map verified end to end (nav, one objective pair, one flag, 2 captures) - its fresh check was queued 06:15Z.
  *Running / queued:* nav-last pass host-a (`takeover/scoring2/job_navlast_pass.sh`, 17 maps, slot 2) and host-b (29 maps);
  FR-Aquarium proof of the objective leg 81b95c1 (host-a slot 1) -> then install `blitz_objectives.py fix_blitz_bases.py`
  @81b95c1 and switch the passes to `NAVPASS_OBJFIX=1` (every built FR map gets the leg once); Face II nav-last on host-b
  then CTF gate (then operator writes `accepthard` for `Rotating_Skybox_Face2_C` + note "skybox static (rotating sky
  Blueprint)"); host-neutral re-convert proof FR-District-v5 on host-b (agent `reconvert`); floor sweeps at the end of both
  queues (`takeover/floor/floorcheck.log`); UTCC re-dump on host-c (publishing is LIVE on the coordinator's side with
  `publish_utcc.sh`, pinned dc52d80).
  *Agents alive:* `scoring2` (nav lists, Face II, gate into checker, stem-aware checker + `acceptunbuilt` for the 7
  found-source maps - files written, objective leg), `floor2` (landscape root transform fix: per-actor transforms from
  map.json, default scale 128/128/256; FLOORNODE-CHECK / HOLEPATCH-CHECK; floor_check into rebake; DormantCoast cause; snap
  leg), `coll` (near its limit: ChurchAttackA3 rebake-step verdict, BrokenStreet re-probe, City ground probe), `reconvert`,
  `host-d` (bake re-run with the GPU allowed by the user; then the extra build host: image 493 MB, content must be read
  over NFS, start only on the coordinator's go after host-d passes), `chopsemem` (FR-Chopse client memory grows ~40 MB per
  game second in a bot match: player question first), check2 done.
  *Not installed, waiting for a proof:* dec4a23, 81b95c1 objective leg, restore_bp_actors (bridges/doors unproven; jump pads
  proven), KillZ rule cbc2d7a (dry run), floor_check 0d4fa7b + 65e6406, PAKSTEM stage_handoff 8772f3a (install with the
  worker restart), stem-aware checker, gate in the checker, host-neutral reconvert, snap-leg fix.
  *Do NOT restore the remaining collision-flag tree files* until dec4a23 is installed (see the 05:05Z bullet).
  *Workers still need one restart each* (hold path of ed6848e): host-a worker 1, host-b 22/23/24 - at a map boundary.
- **OPERATOR STATE 05:05Z 2026-12-25 (read this before the older bullets; it supersedes "TOP PRIORITY (03:50Z)" where they differ).**
  *Dead bots, root cause (scoring agent, bullet "Flag Run scoring"):* the cooked map has no usable nav tiles when the nav build
  is not the last save of the map. FR-andAction: `FINISH_NAV=1 finish_map2.sh <Map> nav,closure,cook,pak` -> 3 captures (0
  before). The misplaced objective pair (24 "fallback" maps, cause in `fix_blitz_bases.py`) is a separate defect; on andAction
  the game uses the real pair. rebake.sh fix on origin, NOT installed: 652655c + 4ae640f + `nav_probe.py` (nav always after
  the last map save; `NAV-CHECK OK|FAIL`). Its proof = FR-Chopse on host-b (queued). Then the OPERATOR installs
  `nav_probe.py rebake.sh` on both hosts (INSTALL_ACK needed), then a nav-last pass over the maps the probe census marks FAIL
  (host-a census: `takeover/scoring/navprobe.log`), each verified by the bot-match gate (`batch59_score_check.sh`, written,
  not in the checker). Not every map is dead (BrokenStreet's nav is fine).
  *Held / pulled (hold files `batch59/claims/<Map>/hold`; old records in `takeover/hold16/`):* the 16 fallback maps; FR-BrokenStreet
  (red starts have no floor: its floor actors use the 5.9 ENGINE's `/Engine/MapTemplates/SM_Template_Map_Floor`, probe queued by
  the collision agent); FR-Aycombohon (delivery-point floor = missing door Blueprints; pit); FR-Chill_V2 (bridges). A hold beats
  every ready write (`ready_record.py`); only `--from-checker` or `--release` turns pending/failed into ready.
  *Awaiting a client result (single GPU on host-b is the bottleneck):* FR-ChurchAttackA3 (4 starts "NO FLOOR" in `_fcoll.txt`;
  runs `pullck-church1`, `pullck-frchurch1` in host-b `verify59/pullcheck/`, reading rules in that tester's final report:
  rest = `Walk` near z 2379 with the same character id; PULL = Fall / NO-UTCharacter / one team never leaves x 25558);
  FR-Ashes01 `pullck-ashes1`; FR-City `pullck-city2`; the pair check of the 16 (`verify59/pairs/`); CTF-Face2-UT99_metal-4
  (first CTF map: building on host-b rerun slot id 25 since 04:44Z via `MAPPORT_LIST_REMOTE`; then nav-last + a CTF bot match).
  *Proven and installed on both hosts:* first-actor fix; volume bodies (rebake.sh ed6848e runs them after every lights step);
  nav bounds from the author's volume; relocation save + override guard (report-only); ownership-tested legs; author-UV
  whole-triangle matching + UV-REGRESSION check; stale-BuiltData refusal; hold path for every `<NAME>-CHECK FAIL` line
  (`buildwarn_lines.sh`; host-a worker 1 and host-b workers 22-24 still need a restart to use it); force_collision COPY mode
  (0f5cd87; in-place marker removed). *Proven/committed, NOT installed:* hull default f64adea (waits for f196e82's proof: same
  file); KillZ rule cbc2d7a (FR-Ceres dry run); `stage_handoff.sh` PAKSTEM 8772f3a; force_collision as a rebake step dec4a23
  (proof FR-ChurchAttackA3 queued host-a slot 2); bp actors (`restore_bp_actors.py`, after-test pending); PainCausingVolume
  classes (WIP e0541a1 on origin/agent/rebuildprep; FR-Cheops proof); objective-leg fix (scoring worktree, WIP).
  *Do NOT restore the remaining force_collision-edited stock files yet:* in-place-built maps cook them from the tree; a rebake
  after a restore loses their collision until dec4a23 is installed (lists in the collision agent's HANDOFF entry 45836b6).
  *Tree guard alerts now:* map-own meshes rewritten by the fixed UV leg (host-a `tidu/volcano/*_split`, host-b
  `CWLmodStoneArch`, a ChocolateFactory mesh) + the 3 files the collision agent restored for its proof: not stock damage.
  *UTCC:* 1,097 exports LOSSLESS on host-c; re-dump of 671 running there; records `utcc-stage/ready/`; publishing layout
  (repos `ut4-mapsrc-ctf|dm|misc`, gz > 50 MB, `__utcc<id>` names, sibling publish script) with agent `utccpub`; the
  coordinator switches its loop on only when that agent reports records rewritten + six dry runs. Stager on host-a
  (`batch59/mass/stager.pid`) pulls staged maps from host-c (key restricted to host-a).
  *Hosts:* host-d editor test with agent `host-d`; the extra build host only after that passes AND after asking the coordinator
  again: the user's stored note allows that machine for extraction only, under ~/Downloads - confirm the editor-work
  permission before touching it. Second check loop on another GPU (host-a UHD 630 first) is wanted before the mass pass.
  *install_legs.sh:* resolves the commit locally, lists commits that ride along, refuses >1 without `INSTALL_ACK=<hashes>`.
  Test the script itself only with `INSTALL_DEST=<scratch dir>` (a test against the live dir installed a stale rebake.sh for
  14 s at 04:54Z; corrected, nothing ran).
- **KNOWN GAP (05:10Z 2026-12-25): converted maps carry no level blueprint.** Checked on FR-Chopse's cooked map; the dumps hold the
  level blueprint's generated class (names, bound-event names) but no function bytecode. So every scripted door, gate, button,
  lift, timed hazard sits in its initial state on every map (Chopse: spawn-room gate buttons; Diofra: a button-raised jump pad;
  City: generator hazard), and Matinee-driven movers are static (see the Matinee bullet). Script recovery is LOW priority, with
  the Matinee work (needs a dumper change to export UFunction script). WANTED NOW (coordinator): an automatic check that holds
  a map when a missing scripted or Blueprint element blocks the route or the objective, like FR-Aycombohon's delivery doors
  (the floor under the delivery point). Inputs that exist: the author's UT path-node graph in the bundle
  (`bundle/level/nav.json.gz`), the list of source actors not built (`audit_hard.py`, `<Map>-faithful.json`, ACTOR-CHECK), each
  one's world transform and mesh bounds/collision from map.json. Sketch: (1) for every not-built actor with collision-bearing
  mesh components, find path nodes / objectives / starts whose floor trace would have hit it (node within its XY bounds and
  just above its top) -> "floor lost"; (2) remove those nodes from the graph and test start -> flag -> delivery reachability
  per team; (3) print `ROUTE-CHECK FAIL <what>` (caught by the hold pattern) or OK. The pull-check tester's method and
  per-map evidence: host-b `verify59/pullcheck/` (its final report: Aycombohon PULL; Chopse, ChocolateFactory, Diofra, Ceres,
  CastleTest03 KEEP; City UNSURE). No owner yet: give it to the Blueprint-actor successor (same data).
  *Pair check of the 16 held maps (host-b `verify59/pairs/`):* the game uses the REAL objective pair on all 16; a human capture
  on FR-andAction works (`ChangeTeam 0` before `StartMatch`; standalone login hard-codes the defending team). Restoring them
  is the coordinator's call; AlphainSpain (5 starts "NO FLOOR", untested) and City (possible floor gap) have other findings.
- **Mass-pass order (user, 04:50Z 2026-12-25): 1 Blitz/Flag Run, 2 CTF, 3 DM, 4 everything else; all hosts.** It takes
  effect only when the remaining proofs have landed (scoring/objectives, bp-static, CollFix copies, rebake.sh with the UV
  guard); until then proof work keeps its order. Queue = ordered lists on host-a `work-mapport/batch59/mass/` (claims stay
  host-a `batch59/claims/<Map>/`, atomic mkdir, as now; every host's workers take the same list in order):
  `1a_fr_remaining.txt` (the FR batch maps not yet claimed, 60 at 04:50Z; the running workers already work this list via
  `batch59/list.txt`), 1b = the merged rebuild of built FR maps (rerun-slot jobs, not worker claims: published/broken first -
  held-16 objectives, missing sun, dropped overrides, lost BlockingVolume, then the rest), `2_ctf.txt` (275), `3_dm.txt`
  (715), `4_other.txt` (107: BT 39, AS 23, BR 16, CL 10, KO 6, DOM 4, ...), each small-bundle-first
  (`tools/batch59/mass_queue.py` over host-c `/mnt/nvme/ut4/mapport/mapsrc-out`; full TSV `mass/queue_utcc.tsv`). There are
  NO further FR maps in the UTCC set (its 1,097 exports are CTF/DM/other; the 124 FR were the earlier batch).
  Not done yet for types 2-4: the UTCC mapsrc + bundles live on host-c only; a worker needs `<root>/<Map>/mapsrc` + bundle on
  its batch host (copy per map at claim time, or an NFS/rsync step in the worker) - to be written when the pass starts.
  Host limits: host-b 3 workers; host-a 2 workers + rerun slots while proofs remain; host-d 1 capped worker after its test
  passes; the extra build host 2-3 workers under the user's rules after host-d passes and its image size is reported.
  Projection per type (days) is owed to the coordinator once all hosts run, from measured per-host rates.
- **More hosts (04:20Z 2026-12-25).** (a) host-d editor-worker test with ONE map: agent worktree `ut4-mc-wt/host-d`, its own
  HANDOFF bullet "host-d editor-worker test"; rootless (no host sudo), 5.9 tree read-only over a Docker NFS volume from
  host-b/host-a, one container at 12 GB / no swap / low cpu-shares, health guard on `~/ut4-health/health-YYYYMMDD.log` (abort
  on memavail < 2 GB, PSI full > a few %, CPU > 95 C); comparison build only (writes no record/claim/hand-off). Never touch,
  inspect or mention non-UT workloads there. (b) PLANNED, start ONLY after (a) passes and the operator says go: "an extra
  build host" lent by the user (address NOT in git; ask the coordinator). User's rules: everything under ONE folder in the
  lender's Downloads dir (`ut4-build/`), nothing anywhere else, no packages/services/timers/system changes; engine + content
  read-only over NFS from host-a/host-b; one map per worker at a time, results (outputs, record inputs, hand-off) shipped to
  host-a immediately and local scratch deleted; a hard folder cap set from the measured per-map need (number to be reported to
  the coordinator before start); 2-3 workers, each <= 16 GB no swap, low priority; editor image loaded once and `docker rmi`
  at the end with before/after `docker images`, `du`, `df`; mount preflight + install-script discipline as on host-b;
  clean-up commands written down at start. Reusable scripts for both: `tools/batch59/rootless/` (setup, teardown, per-map
  wrapper), being written by the host-d agent. Earlier, for the engine-free stage, the same lent machine was offered and NOT
  used (the stage had already run on host-c).
- **TOP PRIORITY (03:50Z 2026-12-25): Flag Run scoring fails on converted maps.** Bot matches in the published client
  (`?Game=FlagRun?BotFill=6?SpectatorOnly=1`, tools host-b `verify59/gamevol/tools/fr.sh`, `fr2.sh`, runs under `gamevol/fr/`):
  stock FR-Fort 3 captures in 6 min; FR-andAction 0 (2 runs), FR-Chopse 0, FR-BrokenStreet 0 (attackers recycled at spawn).
  Cause 1, read in `fix_blitz_bases.py`: objective transforms are looked up in the dump by actor NAME ("BlitzFlagSpawner" /
  "BlitzDeliveryPoint"); in 24 built maps the author's actors have those classes but are named `UTRedFlagBase_N` /
  `UTBlueFlagBase_N`, so the leg destroys the restored ones as "stale" and places new ones at hard-coded FR-Morbias
  coordinates (0,9500,1500)/(0,-8400,512) ("audit fallback" in `<Map>_blitzbases.txt`). Maps: 8-Ball-v02, AlphainSpain, Avast
  (red only), Basilica-v2, Blackstone-UC, Blackstone-stock, CanyonWIP4, Canyon_MMT, Cheops, Cheops-v01, City (red only),
  Crescendo, D-Day-v3, Diesel, District-CUP, District-v5, Downtown-v01, EternalCave-V5, FaceClassic-v04, Fallen-v13,
  Fallen-v14, Flux_UT4, Foundry-WIP6, andAction (16 of them ready/published; pulling is the coordinator's decision, pending a
  human-scoring probe on andAction). Census script: `obj_census.py` in the operator scratchpad. Chopse and BrokenStreet have
  source-derived positions and still fail: other causes (BrokenStreet hypothesis: KillZ -550 = lowest start -430 - 120 kills
  attackers before they land; untested). Scoring agent: worktree `ut4-mc-wt/scoring`, its own HANDOFF bullet "Flag Run scoring".
  **The merged rebuild waits for this** beyond its first proof map (FR-Ashes01, by the `rebuildprep` agent, which also adds
  the stale-BuiltData refusal to rebake.sh and wires T3D-IMPORT / ACTOR-CHECK / VOLUME-BODIES FAIL into `buildwarn`).
  Proven and installed so far: first-actor fix (6c5279f), volume bodies (5282295), nav bounds (e6dd59b), relocation save +
  override guard (host-a; host-b install pending), ownership-tested legs. Proven, not installed: none. Unproven: force_collision
  copies (FR-Coastal run in host-a slot 2), bp-static / Blueprint actors (`bpactors`), PainCausingVolume classes, KillZ rule
  (cbc2d7a; FR-Ceres dry run first in host-a slot 2 after Coastal), UV guards + CWLv9d cause (`uvguard`), pull check of 7
  published maps with missing gameplay Blueprints (tester, host-b `verify59/pullcheck/`).
- **Audit HARD findings hold a map (03:10Z 2026-12-25, d958045).** `batch59_check.sh` reads `recovered/<Map>/<Map>-selfaudit.json`
  through `work-mapport/audit_hard.py` (host-a) and adds every HARD finding ("unhandled actor class X xN" = source actors no
  leg builds) as a build finding -> pending. Acceptance per map and finding: `claims/<Map>/accepthard`, lines
  `<Class>: <reason>` (prefix match on the class). Written so far (coordinator-approved / reviewed from source): Aquarium (dev
  tools), Crescendo (CameraClient), EternalCave-V5 (ambient sound BP), AlphainSpain (TextRender + empty Actor), citadel and
  CastleTest03 (Matinees drive cameras only), Canyon_MMT (Matinees swing deco signs). NOT acceptable (gameplay): CanyonWIP4's
  Matinees (one loops a mine cart, one moves a floor hatch + BoxBrush36_1), City's Matinee (Ball, Pain_ball, Pain_laser,
  actuator groups), jump pads, team doors, rally activation, shields, health zone, bridges, trebuchet spawn. Ready maps this
  holds at their next check (not force-flipped; they stay published): Aycombohon 60, Chopse 28, City 19, CastleTest03 5,
  ChocolateFactory 6, Diofra 2, Ceres 1. The bp-actor agent (worktree `bpactors`) is fixing the cause.
  Not wired yet: the audit's `collision` FAIL (23 maps) and the static gate suite's HELD (33 of 47: G4 17, G5 16, G8 21, G7 9,
  G1/G2 on Aycombohon and CYA) - to be calibrated against the client (~3 maps per gate) after the Flag Run scoring test.
  The check loop was restarted for this (start it only with `batch59check/start_check.sh`); the checker installs with
  `INSTALL_DEST=/mnt/nvme/ut4/mapport/batch59check tools/batch59/install_legs.sh host-b <commit> batch59_check.sh`.
- **auto_killz (cbc2d7a, NOT installed; goes in with the merged rebuild after the FR-Ceres dry run queued in host-a slot 2).**
  Source KillZ wins when authored (coordinator: keep, also where the author's KillZ is above a liquid bottom); otherwise below
  the lowest liquid/pain volume bottom. 16 built maps affected (list in the killz bullet); a rebake does not run this leg:
  re-convert, or the leg + closure/cook/pak. Install order: `killz_rule.py auto_killz.py`. Size CTF/DM maps when they come.
- **Matinee movers (sized 03:25Z 2026-12-25; APPROVED but LOW priority: start only after volume bodies, first actor, bp-static,
  force_collision copies and KillZ are proven).** 132 sources: 13 maps have a MatineeActor (30); 7 camera-only; 23 on 9 maps
  drive actors. Loop + play-on-load (7): CanyonWIP4 `MatineeActor3` (mine cart), Canyon_MMT x2 (signs), Flux_UT4
  `MatineeActor6_4`, Serenity_UT4, SteakIsland x2. Triggered (16): CanyonWIP4 hatch + BlockingVolume, City (6 meshes, 2
  PainCausingVolumes), Flux_UT4 x4, Morbias_Gothic x3, MoonPatrol, U-Party x6 (one moves a BlockingVolume). All 23 have a Move
  track; 18 are Move-only on one StaticMeshActor. Route: a LevelSequence authored by the Python API (transform keys from the
  InterpTrackMove data in map.json, Visibility next; LevelSequenceActor autoplay/loop from `bPlayOnLevelLoad`/`bLooping`).
  Order: the 7 loop-on-load ones; then check each triggered mover's actors sit at key 0, and give collision/hazard movers left
  at rest (CanyonWIP4 hatch, City hazard, U-Party) a record note "mover is static". Triggered ones cannot be made faithful
  from the dump as it is: `level_objects` carries the level blueprint's generated class (variable names, the
  `..._K2Node_ActorBoundEvent_N_...` event names that say WHICH actor's event exists, `MatineeActor_N_ExecuteUbergraph` refs)
  but no function objects and no bytecode, so what an event does is not recorded; that would need a dumper change
  (export UFunction Script) - open item. Sizing script: operator scratchpad `matinee_size.py` (re-run for UTCC when its
  extraction starts; not sampled now).
- **PROCESS RULE (02:38Z 2026-12-25, coordinator): one worktree per agent, one install path.** Nobody edits the shared Mac
  checkout `ut4-map-converter/` any more (two failed builds came from one agent's uncommitted hunk going out in another's commit).
  Each agent: `git fetch origin; git worktree add /path/to/worktrees/<name> -b agent/<name> origin/fidelity-v4`,
  commits with explicit paths after reading `git diff --cached`, `git pull --rebase origin fidelity-v4`,
  `git push origin HEAD:fidelity-v4`. A leg reaches a live work dir ONLY through
  `tools/batch59/install_legs.sh <host-a|host-b> <commit> <file>...` (commit must be on origin; compile + import checks on the
  host; rename; one line per file in `<work dir>/install.log`). Unproven code runs from the agent's own `takeover/<dir>/`, not
  under a live name. **Push rule (user, 04:25Z 12-25): every agent pushes at least hourly and before it stops; nothing stays
  only in a worktree.** Coherent work goes to `fidelity-v4` (the main line: every agent/* branch head was an ancestor of
  origin/fidelity-v4 at 04:25Z, so no separate merges are pending); unfinished work goes to the agent's own remote branch as
  "WIP:" (`git push origin HEAD:refs/heads/agent/<name>`). Unproven code may be on the branch; it must not be installed.
  `fidelity-v4` stays the working branch; `main` is kept current by a PR merge of fidelity-v4 -> main at each milestone and
  at least daily (coordinator did the first, PR #3, 2026-12-25; a merge commit, never a force-push).
  Worktrees: `operator`, `bv`, `coll`, `override`, `treerestore`.
  **Queue order (coordinator):** proofs of the new fixes go before routine rebakes; a map is rebuilt ONCE with all fixes
  (first-actor, volume bodies, saved relocations, ownership-tested legs). The tree-repair rebakes that had not started were
  moved unchanged to `rerun.queue.deferred-treerepair` (host-a `takeover/`: Ceres, AlphainSpain, CaveAssault, Canyon_MMT; host-b
  work dir: Diesel, Diofra, Emberstorm, DormantCoast, CYA, Cliffhanger). Rebuild order once fixes are proven: gameplay-volume
  breakage if confirmed -> missing sun (D-Day-v3, Crescendo, Emberstorm, Decimatus-Beta005W) -> bodiless blocking volumes ->
  dropped overrides -> tree-repair / material rebakes. Published maps stay up meanwhile.
  FR-D-Day-v3's first rebuild (02:18Z) is NOT a proof (faithful leg failed on a missing module); run 2 is queued in host-a slot 2.
- **Blocking volumes, nav bounds, T3D import (02:40Z 2026-12-25; IN PROGRESS, proof not finished; a successor can finish from
  this entry).** Task: maps with hundreds of blocking volumes take hours and end `nav_incomplete` (FR-Chill_V2, FR-CanyonWIP4).
  **Corrected premise.** The 1.79 M-triangle merged mesh `SM_FR_Chill_V2_BlockingVols` is NOT in the final map and is not what
  nav chokes on: `faithful_restore.py` (convert step 12.8) spawns the 913 real BlockingVolume actors from the dump and deletes
  the mesh actor `COLLISION_BlockingVolumes` (`removed={'merged-bv-mesh': 1}` in `<Map>_faithful.txt`) before nav and Lightmass.
  **Hull statistics (FR-Chill_V2 dump):** 913 volumes, 1,129 hulls, 11,308 vertices; 670 hulls have 8 vertices (306 plain
  boxes); two round hulls have 559 and 564 vertices (BlockingVolume_17, _25). Per-volume collision is in the dump
  (`BodyInstance.CollisionResponses.ResponseArray`): 852 default, 54 BlockAll, 6 IgnoreOnlyPawn, 1 CharacterMesh; the merged
  mesh ignored it (those 7 blocked pawns in it).
  **Where the time went.** `hull_faces()` in `rebuild_bv_from_hulls.py` and in `faithful_restore.py` tested every point triple
  against every point: O(n^4) in pure Python. The two round hulls = 100 of the bvh leg's 130 min and nearly all of its 68,556
  (overlapping) faces; the same code = 23 of the faithful leg's 26 min. Cost follows hull VERTEX count, not volume count:
  FR-SteakIsland (21 volumes, one 789-vertex hull, list position 117, not held) would take ~8 h; next FR-Thatcher_003,
  FR-City, FR-Flux_UT4, FR-Canyon_MMT (minutes). The "1,865 s snap leg" was the nav timeout + a 1 min snap leg.
  **`hull_geom.py` (committed 3b2e8d4; live on both hosts next to `faithful_restore.py`):** exact integer incremental hull +
  coplanar merge, old code kept as `hull_faces_brute` (fallback / oracle); `python3 test_hull_geom.py [corpus.json.gz]`. On 2,880
  hulls of 34 dumps every new face is an old face (the old code only adds overlapping slivers). In the editor on FR-Chill_V2
  the bvh leg took 95 s (was 7,805 s): 7,075 faces, 41,032 triangles (was 68,556 / 1,792,242).
  **Switches, both OFF by default (commit ba0fdde, `faithful_restore.py` md5 0800269608ed on host-a AND host-b):**
  `MAPPORT_HULL_FACES=fast` (new extraction; default = old brute force), `MAPPORT_FAITHFUL_KEEP_BVMESH=1` (the merged mesh
  actor stays; default 0 = removed as before). Nothing else of this work is live under a live name.
  **Nav finding.** In both maps the Recast build COMPLETES (Chill 464 s, Canyon 178 s; healthy maps 4-14 s), then the editor
  never reaches tick 30 before the 1800 s timeout: UT builds its path nodes in the first tick after an in-editor build
  (`AUTRecastNavMesh::Tick -> BuildNodeNetwork + BuildSpecialLinks(MAX)`). The nav volume `NavMeshBounds_Arena`
  (`build_navmesh.py`) was the union of all StaticMeshActors: ~300,000 uu around a 25,000 uu play area (backdrop rocks with
  collision). With the AUTHOR's NavMeshBoundsVolume from the dump (cooked brush hull -> box; 123 of 124 sources have one, only
  FR-Meltup has none) FR-CanyonWIP4: Recast 3.9 s, whole nav leg 129 s, `done - quitting` (host-a
  `takeover/bv/FR-CanyonWIP4_naved.txt`, `_navbounds.txt`). FR-Chill_V2 nav not yet rerun (in `job_chill2.sh`).
  FR-CanyonWIP4's far objects (Lightmass scene radius 2.3 M) are the author's sky backdrop: `BP_Planet_264` at ~1.9 M uu,
  `S_EV_FogSheet_012_10` scale 2000, clouds, planet ring, mountains: visual role, nothing deleted.
  **DEFECT 1: T3D-imported volumes have no collision body in the cooked client.** Evidence (host-b `verify59/bv/`):
  `bvdrop.sh <run> <Map> <pak> "x y z" ...` teleports the pawn 250 uu above a volume's top face and logs z: FR-Chill_V2
  (published pak md5 ead0b9a1) falls through 3 of 3 volumes (e.g. top 4600: z 4845 -> 541), FR-Ceres falls through (top 7100
  -> rests 2210); FR-Ashes01 rests at top + 110 on 3 of 3 (its merged mesh survived only because one volume was missing:
  `live=58 < cooked=59`). Client console `getall BrushComponent BrushBodySetup` on FR-Ceres: 92 of 99 `= None` (the 7 with a
  body are volumes other legs spawn from their class). Cause (engine source): nothing on the `MAP IMPORTADD` path calls
  `UBrushComponent::BuildSimpleBrushCollision`. So every T3D-imported volume (BlockingVolume, UTGameVolume, PostProcessVolume,
  AudioVolume ...) is bodiless, and where the mesh actor was removed nothing blocks. Mesh removed (`grep -l merged-bv-mesh
  *_faithful.txt`): host-a-built FR-8-Ball-v02, AlphainSpain, Aquarium, Avast, Basilica-v2, Blackstone-UC, Blackstone-stock,
  CanyonWIP4, Canyon_MMT, CastleTest03, CaveAssault, Ceres, Cheops, Chill_V2, ChocolateFactory, ChurchAttackA3, Coastal,
  D-Day-v3, District-CUP, andAction; host-b-built FR-CWLv9d, CYA, Cheops-v01, Chopse, City, Crescendo, Decimatus-Beta005W,
  Diesel, Diofra, District-v5, DormantCoast, Double_Loh_Heaven, Downtown-v01, Emberstorm, FFwip7, Fallen-v13, Fallen-v14,
  citadel (+ anything built since). Mesh kept: FR-Ashes01, Aycombohon, BrokenStreet, CastleRush, CelticCavesV14, Cliffhanger,
  EternalCave-V5, FaceClassic-v04.
  **Proposed fix (UNTESTED):** editor console command `REBUILDVOLUMES` (`HandleRebuildVolumesCommand`: BuildSimpleBrushCollision
  on every AVolume) (a) inside `faithful_restore.py` before its final save, (b) as leg `rebuild_volumes.py` for built maps; keep
  the merged mesh too (`KEEP_BVMESH=1`) until real volumes are proven to block alone; `rebuild_bv_from_hulls.py` leaves out
  volumes whose recorded response lets pawns through and re-spawns the mesh actor when it is missing.
  **DEFECT 2: the first actor of every faithful T3D import is dropped.** The T3D starts `Begin Map` without a name;
  `ULevelFactory::FactoryCreateText` takes the first `Name=` in the text (the first ACTOR's), renames the map package to it
  and skips that many characters, cutting into the first `Begin Actor` line. Seen live: FR-Chill_V2 respawn of 913 volumes
  came back `live=912`, missing the first one (BlockingVolDefBridge1). Census (`takeover/bv` / scratch `firstlost.py`: first
  actor of `<Map>-faithful-lights.t3d` absent from `<Map>-faithful.json`): host-a 17 of 26, host-b 13 of 19. Dropped actor per
  map: DirectionalLight in FR-CaveAssault (DirectionalLight_0), FR-D-Day-v3 (DirectionalLight2_0), FR-Crescendo
  (DirectionalLight_0), FR-Decimatus-Beta005W (DirectionalLight_1), FR-Emberstorm (DirectionalLight2_9); BlockingVolume in
  FR-Ashes01 (BlockingVolume10_7), FR-CelticCavesV14 (BlockingVolume10_3); BoxReflectionCapture in FR-8-Ball-v02, Cheops,
  Cheops-v01, Chill_V2, District-CUP, District-v5, Downtown-v01, FaceClassic-v04, Fallen-v13, Fallen-v14, andAction, citadel;
  AmbientSound in FR-Aquarium, City, EternalCave-V5; BP_TeamDeco_LightDetail in FR-Aycombohon, Ceres, Cliffhanger;
  BP_FloorLight_BT in FR-CanyonWIP4, Canyon_MMT, Diofra; LightningAmmoPickup2_428 in FR-ChocolateFactory; Actor2_5 in
  FR-AlphainSpain. **Proposed one-line fix (UNTESTED):** `"Begin Map Name=MapportFaithfulT3D\n   Begin Level\n"` in
  `faithful_restore.py`; a later faithful run (rebake step `lights`) then re-spawns the missing actor.
  **Queued in host-a's rerun slot (behind other agents' rebakes); logs in `work-mapport/takeover/bv/`, one line per step in
  `timing.txt`:**
  `job_chill2.sh` (FR-Chill_V2, private copies of the legs in `takeover/bv/`): `faithful2` (named T3D map: expect `blocking
  volumes cooked(with hulls)=913 live=913` in `FR-Chill_V2_faithful2.txt` = defect 2 fix proven; and `volume collision bodies
  rebuilt`), `rebuildvols` (`BSBC=<n>` = volumes rebuilt, from the log), `bvh2` (expect `left out: 7 volumes ...` and `actor
  COLLISION_BlockingVolumes was missing: spawned`), `navbounds` (`NAV-BOUNDS source volumes=5`), `naved` (`quit=1` = nav
  complete; `FR-Chill_V2_naved.txt` has `t=` seconds and `path_nodes=` to compare with the source's 471), `cqa` (before:
  `QA-COLLISION: FAIL ... stairs_fail=3 ... reach_fail=4/548`: must not get worse), `probe`. A `CHECK FAILED` line names a
  failed expectation; the job continues.
  `job_canyon2.sh` (FR-CanyonWIP4): `rebuild_volumes.py`, then `finish_map2.sh FR-CanyonWIP4 nav,closure,cook,pak`
  (`FINISH_NAV=1`), mesh actor NOT put back: the client drop test on the new pak (`bvdrop.sh`, volume tops from the dump) and
  `getall BrushComponent BrushBodySetup` tell whether real volumes block on their own (= defect 1 fix proven).
  **Staged, not installed, not committed:** this Mac
  `/path/to/scratchpad/final/`
  (`faithful_restore.py` = HEAD + named T3D map + REBUILDVOLUMES; `rebuild_bv_from_hulls.py`; `build_navmesh.py`
  (`MAPPORT_NAV_BOUNDS=auto|arena`: source volumes, else fit to game actors, else arena); `nav_editor_build.py` (`t=` and
  path-node lines); `rebuild_volumes.py`; `rebake.sh` (nav bounds before the nav build; one-time repair with `prep` or step
  `volumes`: rebuild_volumes + mesh put back, markers `<Map>_rebuildvols.txt` / `<Map>_bvheal.txt`)), `scratchpad/mine/
  bv_respawn.py` (deletes restored BlockingVolumes so faithful re-imports them); the same legs as run on host-a are in
  `work-mapport/takeover/bv/`. The scratchpad can vanish: host-a `takeover/bv/*.py` are the durable copies of the legs
  (old-HEAD based: re-apply onto the current files; `rebake.sh` is only in the scratchpad: its two additions are described here).
  **Backups:** host-a `work-mapport/takeover/bv/backup/FR-Chill_V2/` and `.../FR-CanyonWIP4/` (umap, built data, pak, record,
  rebake status, nav status; Chill also the old 1.8 M mesh asset and `-faithful.json`). FR-Chill_V2's map currently has 912
  BlockingVolumes with the new 133-face brushes and no mesh actor; FR-CanyonWIP4's has the source nav bounds and a built nav
  (umap saved, pak not yet rebuilt).
  **Remaining steps, in order:** (1) read `timing.txt` after both jobs; (2) host-b: `bash verify59/bv/bvdrop.sh <run>
  FR-CanyonWIP4 <new pak> "x y z"...` + the `getall` check; (3) when each piece is proven, TELL THE COORDINATOR BEFORE
  installing under live names (other queued rebakes and host-b workers pick them up); install by rename with `python3 -m
  py_compile` first, module before importer, both hosts consistently; flip the two defaults; (4) queue `FINISH_ID=3
  FINISH_NAV=1 bash work-mapport/oracle/cal/finish_map2.sh FR-Chill_V2 prep,bake,nav,closure,cook,pak`; record leg seconds
  (bvh 7,805 -> 95), nav result, Lightmass seconds (before 3,103), collision QA, pak size (before 281 M), check verdict, drop
  test on the new pak (must rest at top + 110; IgnoreOnlyPawn volume BlockingVolume646 at 875 1175 top 2370 must NOT hold);
  (5) commit the staged files + tools (`bvdrop.sh`, `firstlost.py`, `bv_respawn.py`), write the final entry; (6) do not
  release the seven held maps, do not touch FR-Fallen-v13/-v14; report. Open decisions (coordinator): hold or keep published
  maps with bodiless volumes; order of the repair across built maps; re-run list for defect 2 (rebake with `lights`).
  **Incidents:** FR-Farage failed 02:09Z (`No module named hull_geom`: an uncommitted hunk of this work in the shared checkout
  went into commit 4701605 and was installed without the module; module installed 02:21Z, map requeued); FR-D-Day-v3's
  faithful leg 02:18Z hit the same (its owner must rerun it); host-a's `faithful_restore.py` was the older version for ~1 min
  around 02:21Z and syntax-broken on both hosts 02:32:11-19Z (no leg log shows it).
  **SUCCESSOR STATE (worktree `ut4-mc-wt/bv`, branch `agent/bv`; updated 03:27Z 12-25; supersedes "Proposed fix" and
  "Remaining steps" above).** Unproven legs and jobs: host-a `work-mapport/takeover/bv2/` (`timing.txt` = one line per step,
  backups `bv2/backup/<Map>/`); client tests: host-b `/mnt/nvme/ut4/mapport/verify59/bv2/` (`drop.sh <run> <Map> <pak> [vp]`
  = drop test behind a lock + idle gate, `results.txt`, `out_<run>.detail`; `gvrun.sh` = the gameplay-volume probe of
  `verify59/gamevol/tools/gv.sh` behind the same gate). The old queue lines `job_chill2.sh` / `job_canyon2.sh` were replaced
  (saved in `bv2/rerun.queue.replaced`): do not run them, and never `job_chill.sh`.
  *Defect 2 (first actor): PROVEN, installed.* Cause (EditorFactories.cpp ~839, `ULevelFactory::FactoryCreateText`): after
  an unnamed `Begin Map` the factory reads the first `Name=` (the first actor's), renames the map package to it and skips
  `5 + len(name)` characters, which cuts the first `Begin Actor` line exactly when that name has >= 18 characters (every
  kept first actor in the census has <= 17: LightSource, DirectionalLight2, AmbientSound2_8). Fix = `Begin Map
  Name=MapportFaithfulT3D` (commit 6c5279f). Proof: FR-CaveAssault lights run twice (`bv2/job_cave.sh`): sun
  DirectionalLight_0 back, record 293 -> 294 actors, `ACTOR-CHECK OK source=295 true_class=294 by_rule=1 missing=0`; check
  verdict before WARN dark max/mean 0.53/0.27, after WARN 0.46/0.23 (02:58Z and 03:08Z, pak rebuilt both times; still
  pending, the remaining dark share is not the sun). FR-Chill_V2: `blocking volumes cooked(with hulls)=913 live=913`.
  New status lines of the leg: `T3D-IMPORT OK|FAIL written=N missing=K save=..[: names]` (every actor written into the T3D
  is in the map as its class) and `ACTOR-CHECK OK|INFO|FAIL source=N true_class=N stand_in=N by_rule=N missing=K
  lost_in_import=K[: names]` (FAIL = the import lost an actor; INFO = actors the leg could not write, e.g. FR-Chill_V2's 20
  blueprint actors of unresolved classes). `rebake.sh` prints both into the rebake status (commit ca10dc5, NOT installed).
  Not wired into the `PREP-CHECK FAIL|BAKE-CHECK FAIL` grep of the workers / finish scripts yet.
  `imported: ... (save=False)` on an ALREADY BAKED map is not this fix and not a lost save (full log
  `bv2/FR-Chill_V2_faithful3_full.log`): the .umap is written, then `<Map>_BuiltData` refuses to save ("does not have any of
  the provided object flags ... would cause data loss", RF_Standalone gone after the import's package rename); the old
  BuiltData stays on disk until the next bake. Seen on every faithful run over a baked map (Chill 02:10Z with the unnamed
  T3D too). Open: nobody has checked whether a lights rerun WITHOUT a following bake ships stale built data.
  *Maps that lost an actor (census `tools/batch59/t3d_lost_census.py <work dir>`; each needs a rebake from step `lights`
  with the installed leg, then a bake):* host-a-built: FR-8-Ball-v02 (BoxReflectionCapture_2), FR-AlphainSpain (Actor2_5,
  Actor_1: class Actor, shortfall 2, check separately), FR-Aquarium (AmbientSound A_Water_Shallow02_16), FR-Ashes01
  (BlockingVolume10_7), FR-Aycombohon (BP_TeamDeco_LightDetail10), FR-CanyonWIP4 (BP_FloorLight_BT_02_2026), FR-Canyon_MMT
  (BP_FloorLight_BT_4), FR-CelticCavesV14 (BlockingVolume10_3), FR-Ceres (BP_TeamDeco_LightDetail23_1088), FR-Cheops
  (BoxReflectionCapture_0), FR-ChocolateFactory (LightningAmmoPickup2_428), FR-D-Day-v3 (sun DirectionalLight2_0),
  FR-District-CUP (BoxReflectionCapture_2), FR-FaceClassic-v04 (BoxReflectionCapture_2), FR-andAction
  (BoxReflectionCapture2); done: FR-CaveAssault, FR-Chill_V2 (its BoxReflectionCapture3 too, bake queued). host-b-built:
  FR-Cheops-v01 (BoxReflectionCapture_0), FR-City (AmbientSound A_Elevator_Stone_Loop02_Cue_2), FR-Cliffhanger
  (BP_TeamDeco_LightDetail_310), FR-Crescendo (sun DirectionalLight_0), FR-Decimatus-Beta005W (sun DirectionalLight_1),
  FR-Diofra (BP_FloorLight_BT_10), FR-District-v5 (BoxReflectionCapture_2), FR-Downtown-v01 (BoxReflectionCapture_2),
  FR-Emberstorm (sun DirectionalLight2_9), FR-EternalCave-V5 (AmbientSound0_AmbientSound), FR-Fallen-v13 / -v14
  (BoxReflectionCapture2_5), FR-citadel (BoxReflectionCapture3). No loss (first name <= 17 chars): host-a Avast,
  Basilica-v2, Blackstone-UC, Blackstone-stock, BrokenStreet, CastleRush, CastleTest03, ChurchAttackA3, Coastal; host-b
  CWLv9d, CYA, Chopse, Diesel, DormantCoast, Double_Loh_Heaven, FFwip7, Forever-Beta003. Maps built after 03:26Z use the fix.
  *Defect 1 (bodiless volumes): PROVEN for BlockingVolume, legs installed, not yet applied to the built maps.* Cause
  (EditorObject.cpp ~903): the T3D object import prepares brushes but excludes volumes (`IsChildOf<ABrush>() &&
  !IsChildOf<AVolume>()` before `csgPrepMovingBrush`), so no imported volume of ANY class gets a body. `rebuild_volumes.py`
  (+ `bv_tops.py`, commit 4b80288) runs `REBUILDVOLUMES` and MEASURES: overlap probe under sampled flat top faces of the
  dump's pawn-blocking BlockingVolumes, before / after / after save + reload: `VOLUME-BODIES OK|FAIL mode=.. samples=N
  before=a after_rebuildvolumes=b after_reload=c`. FR-Chill_V2 03:20Z: before=0 of 60, after REBUILDVOLUMES 60 of 60, after
  reload 60 of 60 (the command alone is enough; `MAP REBUILD` is only the leg's fallback and was not needed; my reading of
  the source that the brush models have no BSP nodes was wrong). FR-CanyonWIP4 (both commands ran at 02:55Z because of a
  probe bug, then nav,closure,cook,pak; NO merged mesh): client drop test old pak de588842 `BV-DROP FAIL held=0 fell=4`,
  rebuilt pak 5c1367de `BV-DROP OK held=4 fell=0` (rest at top + 110), nav `nav_complete` (was nav_incomplete); queued for
  the normal check 03:23Z. `REBUILDVOLUMES` covers every AVolume class (UTGameVolume, pain, water, kill, audio,
  post-process); the gameplay-volume agent found UTGameVolume / TriggerVolume bodiless the same way: probe of a UTGameVolume
  on the Canyon paks = `verify59/gamevol/digest_bv-canyon-old.txt` / `-new.txt` (`lastGameVol` must be set on the new pak).
  How a built map gets repaired: `rebake.sh` step `volumes` (explicit only, commit ca10dc5, NOT installed, not yet run in
  place), or directly `MAPPORT_STATUS=.. run_editor.sh work-mapport/rebuild_volumes.py` then `closure,cook,pak`. New
  conversions: `faithful_restore.py` has the same command behind `MAPPORT_FAITHFUL_REBUILDVOLUMES=1` (commit d16a167, gated
  OFF: one run of the leg with it + a probe is still owed, then flip the default in its own commit). The merged mesh
  (`MAPPORT_FAITHFUL_KEEP_BVMESH`, `rebuild_bv_from_hulls.py` respawn) is not needed and was not touched; the
  predecessor's staged `rebuild_bv_from_hulls.py` changes (pawn_passes, respawn) are NOT committed.
  *Client check:* `batch59_bvdrop.sh` + the hunk in `batch59_check.sh` (commit 5282295; NOT installed: the check loop's dir
  host-b `/mnt/nvme/ut4/mapport/batch59check/` is outside `install_legs.sh`; it needs `batch59_check.sh`,
  `batch59_bvdrop.sh`, `bv_tops.py` there and a loop restart). One line `BV-DROP OK|FAIL|UNKNOWN samples=n held=a fell=b
  unknown=c`; FAIL becomes a build finding (record pending) unless `claims/<Map>/acceptbvdrop`. Validated by hand: FR-Ceres
  published pak FAIL (2 of 4 fell; the other 2 rest on geometry at the same height), FR-Ashes01 OK 4 of 4, Canyon as above.
  Limit: a volume top that coincides with a floor mesh passes either way. It does not sample a game volume yet.
  *Installed (install.log, both hosts, 03:26Z, commit 5282295):* `bv_tops.py`, `rebuild_volumes.py`, `faithful_restore.py`.
  *Running / queued (host-a slot 1):* `bv2/job_chill4.sh` (FR-Chill_V2: nav bounds from the 5 source volumes, nav build,
  collision QA, then prep,bake,closure,cook,pak; record pending with a hold note, NOT in the check queue). When it ends:
  read `timing.txt` (navbounds / naved quit=1 / cqa vs before `stairs_fail=3 reach_fail=4/548` / finish), run on host-b
  `bash drop.sh chill_new FR-Chill_V2 <new pak> <viewpoints>` (samples `FR-Chill_V2-bvtops.json`; expect held 4 of 4;
  the IgnoreOnlyPawn volume BlockingVolume646 at 875 1175 top 2370 must NOT hold), then `: > batch59/checkq/FR-Chill_V2` on
  host-a. If it fails: restore from `takeover/bv/backup/FR-Chill_V2/`.
  *03:40Z additions.* UTGameVolume proof on the Canyon paks (gv.sh at BoxBrush281, 2695 17475 954): old pak
  `capsulePhysVol=DefaultPhysicsVolume lastGameVol=None`, rebuilt pak `capsulePhysVol=BoxBrush281_0 lastGameVol=BoxBrush281_0`
  (`verify59/gamevol/digest_bv-canyon-old.txt` / `-new.txt`). FR-CanyonWIP4 check 03:25Z: PASS, 0 missing, 0 unbuilt (the
  body rebuild did not invalidate lighting), pending only for the audit HARD MatineeActor finding. FR-Chill_V2: `NAV-BOUNDS
  source volumes=5` (player starts inside 18/20), nav build `quit=1` in 178 s (was nav_incomplete after 1800 s), collision
  QA unchanged (`stairs_fail=3 reach_fail=4/548`), bake running since 03:30Z. Nav legs committed (e6dd59b) and INSTALLED on
  both hosts 03:29Z (`build_navmesh.py`, `nav_editor_build.py`; default `MAPPORT_NAV_BOUNDS=auto`).
  Stale built data question: no job script in the repo or in host-a `takeover/` / `oracle/cal/` runs step `lights` without
  `bake` (only `oracle/cal/go_reloc.sh` names `lights`, with the full step list; `bv2/job_cave.sh` and the Chill jobs run a
  bake after their faithful run). The risk exists only for a hand-typed `lights,...,cook,pak` without `bake`.
  *04:50Z FR-Chill_V2 FINAL (job `bv2/job_chill4.sh`, 3,467 s):* Lightmass 2,873 s (before 3,103), pak 282 M md5
  ef7f5e67 (before 281 M ead0b9a1), nav_complete (178 s build; before nav_incomplete), collision QA unchanged. Client drop
  test `BV-DROP OK samples=4 held=4 fell=0` (BlockingVolume8_1 top 4600 rests at 4710; published pak fell to 541). Check
  04:49Z: PASS, 0 missing, 0 unbuilt, dark 0.02/0.00; record pending ONLY for the audit HARD finding (20 blueprint actors of
  unresolved classes: BP_SiegeBridge_C x11, BP_Bell_C ...: the same 20 `ACTOR-CHECK INFO missing=20` names). Fast hull
  default switched on in its own commit f64adea (`MAPPORT_HULL_FACES=brute` = old code), NOT installed: tell the
  coordinator first. Still owed on Chill: the IgnoreOnlyPawn sample (BlockingVolume646 at 875 1175 top 2370 must NOT hold):
  host-b `verify59/bv2/drop_ign.sh` was started 04:27Z behind the client gate; result line `chill_ignoreonlypawn` in
  `verify59/bv2/results.txt` (expect `fell=1`; `held=1` would mean a body with the wrong response or a floor under it).
  **Coordinator's order 03:45Z, FIRST for the next agent (A-C below come before (a)-(e); not started by me except the
  survey):** A. rule "every rebuild ends with a real bake after any level change": make `rebake.sh` refuse (FAIL line,
  non-zero) a step list with a level-changing step (`lights`, `volumes`, `prep`, relocation, matfix) and no `bake` before
  cook/pak unless an override env is set. Survey done 03:47Z from the status files (`=== [n/7]` headers of every
  `<Map>_rebake.status` ending `REBAKE OK`): 0 of 53 on host-a and 0 of 21 on host-b have a lights/prep header without
  `[3/7] LIGHTING` in their last successful run. NOT covered by that survey: legs run outside `rebake.sh` before a
  `nav/closure,cook,pak` finish: my FR-CanyonWIP4 proof (rebuild_volumes, then `nav,closure,cook,pak`, no bake; its check
  says unbuilt=0), `mat_upgrade*.sh` + finish jobs, `go_ppv.sh` (cook,pak after a PPV edit): read those scripts.
  B. `rebake.sh` = ca10dc5 + A, with the volume-body step running whenever the faithful restore ran (i.e. inside `lights`)
  and never for a plain `prep,...` list; hold path: `T3D-IMPORT FAIL|ACTOR-CHECK FAIL|VOLUME-BODIES FAIL` into
  `claims/<Map>/buildwarn` through ONE shared pattern in the 5 places (batch59_worker.sh, batch59_remote_lib.sh,
  tools/batch59/finish_map2.sh, finish_map_remote.sh, reconvert_map.sh; host-a's live finish script is
  `oracle/cal/finish_map3.sh`), ALL matching lines, not `tail -1`; say which loops need a restart. C. announce commit +
  tests to the coordinator, wait for "go", then give two exact one-line queue commands per host (rebake from `lights`;
  re-convert) with the pak/record backup as in `rerun.queue.deferred-treerepair`. Do not queue maps yourself.
  **Then (coordinator's earlier list, NOT started by me):** (a) PainCausingVolume, plain PhysicsVolume, UTKillZVolume
  are created by no leg (`PHYS` skip set in `faithful_restore.py`, absent from `reconstruct_volumes.py`'s class list): add
  them where the working classes are made, own commit, proof on FR-Cheops (2 PainCausingVolumes, dps 5; boxes + probe in
  host-b `verify59/gamevol/`); source counts Aycombohon 22, CWLv9d 25, Decimatus-Beta005W 5, Cheops 2, Cheops-v01 2, Chopse
  2, City 2, Canyon_MMT 1. (b) client check: one UTGameVolume sample when the map has any (`getall UTCharacter
  LastGameVolume` after a BugItGo into the box, as gv.sh does) next to the drop samples in `batch59_bvdrop.sh`. (c) hold
  path: the checker holds a map on anything in `claims/<Map>/buildwarn`, which the workers / finish scripts fill from
  `PREP-CHECK FAIL|BAKE-CHECK FAIL` lines of the rebake status: extend that grep (the 5 places: `grep -rn "PREP-CHECK
  FAIL" tools/batch59 *.sh`) to `T3D-IMPORT FAIL|ACTOR-CHECK FAIL|VOLUME-BODIES FAIL`; the lights step's two lines are
  already printed into the status by ca10dc5 (`rebake.sh`, not installed), the convert path (`convert_map.sh` step 12.8,
  status `<Map>_faithful.txt`) prints nothing into a status the grep reads. (d) `rebake.sh` ca10dc5 is NOT installed: its
  additions are one `say` line after the lights step and the step `volumes`, which runs ONLY when `volumes` is named in
  `MAPPORT_REBAKE_STEPS` (never with `prep`, never by default); tell the coordinator before installing, after one run in
  place. (e) checker files for host-b `batch59check/` (see Client check above). Installs: message the coordinator BEFORE
  each one (commit + proof line). Do not apply the fixes to other built maps: the coordinator defines one merged rebuild.
  *Still open after that:* (1) done (e6dd59b); (2) flip `MAPPORT_HULL_FACES` to fast in its own
  commit once Chill passes (its faithful run with `fast` took 388 s, bvh leg not needed any more); (3) prove + flip
  `MAPPORT_FAITHFUL_REBUILDVOLUMES`; (4) coordinator: order of the `volumes` repair over the built maps (every map with a
  T3D-imported volume, i.e. all faithful maps, not only the "mesh removed" list) and of the `lights` reruns above;
  (5) asked by the gameplay-volume agent, not started: PainCausingVolume / plain PhysicsVolume / UTKillZVolume are created
  by no leg (FR-Cheops: 2 PainCausingVolumes in the source, none in the client).
- **Override guard / existence-check set: installed on host-b, host-a all-maps run still queued (04:00Z, hand-over).**
  host-b `work-mapport/` got, through `install_legs.sh host-b 74a898a ...` at 03:58Z (lines in host-b `install.log`, who
  `override-agent`): apply_heal_plan, bsp_collision, door_panel_collfix, fix_liquid_material, fix_out_of_world,
  import_baked_collision, import_gameplay, import_landscape, import_map, import_map2, import_recovered, import_textures,
  matfix_apply, rebuild_bsp_textured, reconstruct_bp_gadgets, reconstruct_bp_static, verify_visible, relocate_maplocal
  (each was the pre-change copy, hash-checked first; ue_compat, faithful_restore, matfix_usage, mesh_normals_inplace,
  rebake_prep were already at the branch head). `override_check.py` f8cc644 is in both hosts' work dirs.
  NOT installed on host-b: `collision_localize.py` (branch head has another agent's newer changes; host-b runs the pre-change
  copy with one bare `does_asset_exist`) and `rebuild_bv_from_hulls.py` (c1c22c8). New host-b builds now bind overrides on
  `/Game/maps` materials and save relocated copies; maps host-b built before 03:58Z need the guard.
  **Still queued, mine: host-a `takeover/rerun2.queue`:** `takeover/realparent/override_all.sh ... <31 host-a-built maps>`
  (report-only, worker id 4, 6 maps per editor session, uses `takeover/realparent/override_check.py` = f8cc644). Output:
  `takeover/realparent/ovr_all.out` (ends with `OVERRIDE-ALL done: N maps`), table
  `takeover/realparent/ovr_all/override_check.tsv`, per-map detail `ovr_all/<Map>.txt`, editor logs `ovr_all/session*.log`.
  TSV columns as written by 9b49e3e (check the header comment of the installed file, f8cc644 may have added columns): map,
  slots, ok, dropped, dropped under /Game/[Mm]aps, dropped other, replaced by our legs, which legs, unknown, unrecovered,
  no_actor, no_slot, top names. **Reading it:** `dropped under /Game/[Mm]aps > 0` = overrides lost at import or by the
  unsaved relocated copies -> the map goes on the RE-CONVERT list (rule in the next entry); `dropped other > 0` or
  `unknown > 0` = not explained yet, look at the `  dropped N x <path> [other] (e.g. <actor>)` lines in `<Map>.txt`;
  `no_actor` large = the matching did not find the component (f8cc644 reworked that; compare with host-b's older table).
  **FR-Ceres class (open):** the first run showed 5 drops on stock in-tree materials (G_Invisible x4,
  M_Shell_PaintedMetal_LongCrate x1). Take `ovr_all/FR-Ceres.txt` from this run: if those lines are gone, they were stacked
  copies of one mesh at one spot (fixed in f9d8134 / f8cc644) and the class is closed; if they remain, grep the named
  example actors in `work-mapport/FR-Ceres_*.txt` (vismesh, liquid, matfixusage, reloc) for the leg that touched the slot;
  an override now at `/Game/RecoveredMaps/MatFix/FR-Ceres/<same name>` is matfix_usage and already counts as ok. Until that
  is answered the guard stays report-only.
  **To do after that (not started):** wire the guard as a build finding: run `override_check.py` after the import and after
  the rebake, write its `OVERRIDE-CHECK ...` line into `<Map>_rebake.status`, set `MAPPORT_OVERRIDE_CHECK_FAIL=1`, and extend
  the `PREP-CHECK FAIL|BAKE-CHECK FAIL` grep with `OVERRIDE-CHECK FAIL` in `batch59_worker.sh`, `batch59_remote_lib.sh`,
  `tools/batch59/finish_map2.sh` (+ host-a's `oracle/cal/finish_map2.sh`) and `finish_map_remote.sh`; then run the guard
  over the maps host-b built before 03:58Z and host-a built before 01:52Z that are not in a table yet.
- **Re-convert on either host: ONE `tools/batch59/reconvert_map.sh` (worktree `ut4-mc-wt/reconvert`, branch
  `agent/reconvert`; 08:15Z 12-25). NOT installed** (host-a's live `work-mapport/reconvert_map.sh` is still ed6848e; host-b
  has none). Commits 715c8bc (stale status), a407a19 (host-neutral + test), c3ebb48 (backups).
  *What it does.* Base dir = `$MAPPORT_DATA`, else the cwd when it holds `mapport_host.env`, else `/mnt/nvme/ut4/mapport`.
  Base dir = the batch host's dir (`FINISH_BD`) -> the host-a flow as before. Any other base dir -> remote flow through
  `batch59_remote_lib.sh` (the worker's functions; `build_from_mapsrc.sh`, `stage_handoff.sh` and the lib come from the
  host's clone): mount preflight; mapsrc `rcopy -a --delete` and `viewpoints.json` from host-a; build under `nice`, id 25,
  16g (`FINISH_ID`, `FINISH_MEM`); `remote_push` (host-a's `viewpoints.json` is left alone when the previous one is kept)
  + build log; results line `r<id>` on host-a; `remote_pending` (record by `ready_record.py` ON host-a, hand-off staged on
  the build host, buildwarn through `buildwarn_lines.sh`, check queue); owner line rewritten only when it does not name
  this host and dir. No hold file is read, written or removed: a held map stays pending because the record goes through
  `ready_record.py`. Both hosts, new: (1) before the build it copies the Linux pak, rebake status, `.umap`,
  `_BuiltData` and the record (remote: fetched from host-a) to `work-mapport/reconvert-backup/<Map>/<UTC stamp>/` and stops
  if a copy fails (the queue lines no longer need their own `cp`); (2) it removes the old rebake status before the
  build. (2) is a FIX: with the ed6848e script a convert that fails before `rebake.sh` starts is judged by the previous
  status and pak -> `RECONVERT OK`, pending record, check queue (shown in the sandbox with a failing build stub; not seen
  on a real map). NOT changed on host-a: a re-convert there of a host-b-built map leaves the owner line naming host-b.
  *host-a unchanged, evidence:* `tools/batch59/test_reconvert_map.sh <older script>` (run on host-a in /tmp; build and
  hand-off are stubs that log arguments, cwd and every `MAPPORT_*` variable; `ready_record.py`, `buildwarn_lines.sh`,
  `mapport_env.sh`, the remote lib are the real files; `ssh` runs locally, the batch host is a second dir). Against
  715c8bc (= ed6848e + the status fix): good build and failed build both `SAME` (stub trace + all 18 / 12 resulting files;
  backup dir and its log line excluded). Against ed6848e itself: the good build differs only in "status absent before
  the build"; the failed build differs as the fix intends (exit 1, no record / queue / hand-off). 39 assertions hold
  (remote flow: good build with a hold file and a foreign owner line, failed build, batch host unreachable after the build
  = exit 4 and nothing recorded).
  *Proof on host-b: FR-District-v5* (host-b-built, not held, smallest of the three by build time), rerun slot id 25,
  06:15:38-07:00:16Z, from `work-mapport/takeover/reconvert/` (script md5 8bfa82c9 = c3ebb48), env `MAPPORT_REBAKE_NAV=1`
  (no FCOLL variable; `FCOLL_INPLACE` marker absent on both hosts; rebake.sh 4ae640f = nav-always-last was installed on
  both hosts at 05:51Z, before the run). Observed: `CONVERT OK`; `FORCE-COLLISION copies=0 reused=0 ... mode=copy`;
  `T3D-IMPORT OK written=101 missing=0`; `ACTOR-CHECK OK source=640 true_class=638 by_rule=2 missing=0`; `VOLUME-BODIES OK
  volumes=18 samples=3 after_reload=3`; `LIGHTING OK secs=221`; `UV-REGRESSION none`; `[4/7] NAV: ticking-editor nav build
  (this run saved the map)`, `NAV OK`, `NAV-CHECK OK on_nav=13/15` (off the mesh: UTRedFlagBase(0,9500,1500) and
  UTBlueFlagBase(0,-8400,512)); `COOK Linux OK`, `PAK Linux OK`; `RECONVERT OK secs=2677`. On host-a: pak md5 33a22f92
  identical to host-b's, results line `r25 0 OK OK OK 54 2670`, buildwarn empty, owner line unchanged (already host-b),
  `hold.released-0518Z` and `note` untouched, old Mac pak set aside as `.stale` by `ready_record.py`, hand-off re-staged
  07:00Z (79 files 93M; the old `win64/` dir went with the re-stage), host-a `viewpoints.json` untouched (mtime 12-25
  00:15Z). Check: taken from the queue, `PASS 1 0 0 0.00 0.00 ready` at 07:03:03Z; the record is `ready` with the
  standing note (the pending state between 07:00 and 07:03 was not read by me). Override guard (`override_check.py`,
  separate read-only leg, 08:08Z; my first job passed a relative script path and produced nothing): `OVERRIDE-CHECK OK
  dropped=0 unknown=0 ok=183 replaced_by=fix_liquid_material:glass:46 match=name:229`.
  Before -> after: dropped overrides 38 -> 0 (ok 145 -> 183); UV warnings 0/0 -> 0/0; dark max/mean 0.00/0.00 ->
  0.00/0.00; pak 44,055,782 -> 57,038,992 bytes (entries 126 -> 238); build 2248 -> 2670 s; `.umap` 12,682,755 ->
  7,388,792 bytes (cause not examined). Convert log WARNs: "volume containment produced no done marker", "census dumper
  returned nonzero" (not compared with the previous build's log, which the run overwrote). Backup: host-b
  `work-mapport/reconvert-backup/FR-District-v5/20261225T061539Z/`. The map still lacks the uninstalled fixes
  (objective leg, Blueprint actors, KillZ) and is rebuilt again in the merged rebuild.
  *Install (operator):* `INSTALL_ACK=<the three hashes the script lists> tools/batch59/install_legs.sh host-a c3ebb48
  tools/batch59/reconvert_map.sh` and `tools/batch59/install_legs.sh host-b c3ebb48 tools/batch59/reconvert_map.sh` (both
  land as `work-mapport/reconvert_map.sh`; host-b's clone already has the lib at HEAD).
  *Queue lines (slot cwd = the host's mapport dir):* host-a `MAPPORT_REBAKE_NAV=1 FINISH_ID=3 bash
  work-mapport/reconvert_map.sh <Map>` (id 4 in slot 2); host-b `MAPPORT_REBAKE_NAV=1 FINISH_ID=25 bash
  work-mapport/reconvert_map.sh <Map>`.
- **Rebuild prep: bake guard, volume step, hold path (worktree `ut4-mc-wt/rebuildprep`, branch `agent/rebuildprep`; 03:55Z
  12-25; successor of the blocking-volume entry above, items A-C of the coordinator's order).** Commits 5ea6e37 (A),
  1bb3d67 (B), ed6848e (hold path); `rebake.sh` now also carries cd3eb9f (UV-regression check) and d2d8cda (bp actors in
  the lights step, active only once `restore_bp_actors.py` is in the work dir).
  *A, no stale built data:* `rebake.sh` refuses, before anything runs, a step list with `lights` / `volumes` / `prep`
  and `cook` or `pak` but no `bake`: `BAKE-CHECK FAIL stale built data: steps <list> change the level without a bake`,
  `REBAKE INCOMPLETE rc=14`, exit 14 (the status is truncated first, so a worker that only reads the status sees no
  LIGHTING/COOK/PAK OK). Across runs: `<work>/<Map>_needsbake` is written when one of those steps starts and removed at
  `LIGHTING OK`; a later `cook`/`pak` without `bake` is refused while it exists. `MAPPORT_ALLOW_NOBAKE=1` overrides both.
  `nav` is NOT counted as level-changing (it runs after the bake by design and adds no lights or actors). NOT covered:
  editor legs run outside `rebake.sh` before a `nav,closure,cook,pak` / `cook,pak` finish (host-a `oracle/cal/go_ppv.sh`,
  `go_bsp.sh`, `go_ashes.sh`, `go8.sh`, `takeover/bv*/job_canyon*.sh`). Audit 03:45Z (status file = last run, it is
  truncated at every start): host-a 57 files, 52 end `REBAKE OK`, 0 with a level step and cook/pak without `LIGHTING OK`;
  host-b 23 files, 22 OK, 0 stale. Not OK at that time: Chill_V2 / Coastal / Foundry-WIP6 / Fortress-V5 (running), and
  CTF-EyeofRa58 / FR-Fort5 (hand-written statuses "author built data kept", steps 5-7 only). Step lists named in job
  scripts and queues on both hosts: only `prep,bake[,nav],closure,cook,pak`, `lights,prep,bake,nav,closure,cook,pak`,
  `bake,cook,pak`, `nav,closure,cook,pak`, `closure,cook,pak`, `cook,pak`: none changes the level without a bake.
  *B, volume step:* `faithful_restore.py` does NOT rebuild bodies by default (`MAPPORT_FAITHFUL_REBUILDVOLUMES` gate still
  off), so `rebake.sh` runs `rebuild_volumes.py` after every lights step (and for the explicit step `volumes`); a plain
  `prep,...` list gets no extra leg. `VOLUME-BODIES OK|INFO|FAIL` goes into the status; FAIL (also "the leg did not
  finish") is a finding, not an rc (the old rc 9 made finish scripts drop the record while the pak was already rebuilt).
  A fresh build runs the default steps (`lights,...`), so it gets the volume step too. T3D-IMPORT / ACTOR-CHECK are one
  status line each.
  *Hold path:* `buildwarn_lines.sh <status>...` (lives in the WORK DIR, called as `$MAPPORT_WORK/buildwarn_lines.sh`) is
  the one pattern: regex `[A-Z0-9-]+-CHECK FAIL|T3D-IMPORT FAIL|VOLUME-BODIES FAIL` (unanchored, `grep -aE`), all
  matching lines of the last run (what follows the previous `REBAKE OK|INCOMPLETE` line if a file holds several),
  leading blanks stripped, duplicates dropped, joined with `; `, cut at 600 (`BUILDWARN_MAX`). A leg that wants to hold a
  map prints `<NAME>-CHECK FAIL ...` into the rebake status. Callers: `batch59_worker.sh`, `batch59_remote_lib.sh`
  (`finish_map_remote.sh` and `batch59_worker_remote.sh` go through it), `finish_map2.sh`, `reconvert_map.sh`; a helper
  that cannot run writes `BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run` (holds the map). `rebake.sh` without the
  lights step repeats the convert's `<Map>_faithful.txt` T3D-IMPORT / ACTOR-CHECK lines in its status when that file is
  newer than `<Map>_faithful_lights.txt` (a fresh convert whose rebake skips `lights`). NOT changed: `batch59_check.sh`
  cuts buildwarn at 300 characters (line 74); private copies with the old grep: host-a
  `takeover/realparent/job_rebuild*.sh`, `takeover/fcoll/reconvert_map.sh`, `oracle/cal/finish_map3.sh` / `finish_map.sh`.
  Unit test: 57 + 23 real status files give no finding (same as the old grep); a real status with 4 synthetic FAIL
  lines appended gives all 4 joined; a file with an earlier run's FAIL before a `REBAKE OK` line does not report it.
  *Proof + install (04:43Z).* FR-Ashes01, host-a slot 1 04:27-04:43Z, `takeover/rebuildprep/job_ashes.sh` (rebake.sh
  ed6848e from that dir, live legs; backup `takeover/rebuildprep/backup/FR-Ashes01/`; `timing.txt`): guard for real
  (`lights,closure,cook,pak` -> rc 14 in 0 s, umap untouched); `NAV-BOUNDS source volumes=1` (half 10250 x 10000 x 1600,
  arena box was 40566 x 39755 x 10973); `T3D-IMPORT OK written=27 missing=0 save=False`; `ACTOR-CHECK INFO source=506
  true_class=492 by_rule=3 missing=11 lost_in_import=0` (11 Emitters with missing assets; BlockingVolume live 58 -> 59);
  `VOLUME-BODIES OK volumes=137 samples=29 before=0 after_rebuildvolumes=29 after_reload=29`; `MESH-UV restored=2
  already_ok=5 failed=0 repaired=2`; `LIGHTING OK secs=229`; `UV-REGRESSION none: total 0 -> 0`; `NAV OK` (forced, last
  save of the umap; tile count not measured); pak 2b06cadb, `FINISH OK`, buildwarn empty; the normal check then set the
  record `ready` again. Client by hand: published pak `BV-DROP FAIL held=4 gamevol=none(UTGameVolume11_3)`, new pak
  `BV-DROP OK held=4 fell=0 gamevol=set(UTGameVolume11_3)`.
  INSTALLED at ed6848e (who `agent-rebuildprep`): host-a work dir `buildwarn_lines.sh`, `rebake.sh`, `reconvert_map.sh`
  (new place: `bash work-mapport/reconvert_map.sh <Map>`); host-a `work-mapport/oracle/cal/finish_map2.sh`; host-a clone
  `batch59_worker.sh`; host-b work dir `buildwarn_lines.sh`, `rebake.sh`; host-b clone `batch59_remote_lib.sh`. The clones
  now have modified tracked files (a `git pull` there needs `git checkout -- <file>` first). Workers running since
  before 04:43Z (host-a worker 1, host-b workers 22-24) keep the old buildwarn grep until restarted; they do call the new
  `rebake.sh`. `finish_map3.sh` was not replaced (use `finish_map2.sh`, it has FINISH_PLAIN). host-b work-dir
  `batch59_worker_remote.sh` (5ab3ae40) matches no commit; untouched (the workers run the clone's copy).
  *Queue lines (slot cwd = the host's mapport dir).* host-a rebake from lights (proven as a whole on Ashes01):
  `M=<Map>; . ./mapport_host.env; . ut4-map-converter/mapport_env.sh; BK=work-mapport/takeover/rebuildprep/rebake-backup/$M; mkdir -p $BK; cp -p recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak work-mapport/ready/$M.json work-mapport/${M}_rebake.status $MAPPORT_CONTENT/RecoveredMaps/$M.umap $MAPPORT_CONTENT/RecoveredMaps/${M}_BuiltData.uasset $BK/; MAPPORT_WORKER_ID=3 MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_JSON=$MAPPORT_WORK/$M-actors.json MAPPORT_STATUS=$MAPPORT_WORK/${M}_navbounds.txt bash work-mapport/run_editor.sh work-mapport/build_navmesh.py work-mapport/${M}_navbounds.log > /dev/null; FINISH_ID=3 FINISH_NAV=1 bash work-mapport/oracle/cal/finish_map2.sh $M lights,prep,bake,nav,closure,cook,pak`
  (id 4 in slot 2). host-a re-convert (not run by me):
  `M=<Map>; BK=work-mapport/takeover/rebuildprep/reconvert-backup/$M; . ./mapport_host.env; mkdir -p $BK; cp -p recovered/$M/paks/$M-Recovered-LinuxNoEditor.pak work-mapport/ready/$M.json work-mapport/${M}_rebake.status $BK/; MAPPORT_FCOLL_INPLACE=0 MAPPORT_REBAKE_NAV=1 FINISH_ID=3 bash work-mapport/reconvert_map.sh $M`
  host-b rebake from lights (not run on host-b): the host-a line with `export MAPPORT_MEM=16g` before `mapport_env.sh`,
  `BK=work-mapport/restore/rebake-backup/$M`, no ready json in the `cp` (the record is on host-a), `MAPPORT_WORKER_ID=25`,
  and `FINISH_NAV=1 bash ut4-map-converter/tools/batch59/finish_map_remote.sh $M lights,prep,bake,nav,closure,cook,pak`.
  host-b re-convert: none exists. A rebake from lights does NOT bring back lost material overrides (re-convert).
  host-b still lacks the force_collision copy mode (`collfix.py`, `force_collision.py` / `collision_localize.py` 0f5cd87).
  *Uncreated volume classes (commit on fidelity-v4, NOT installed):* `faithful_restore.py` no longer skips
  PainCausingVolume / PhysicsVolume / UTKillZVolume (`MAPPORT_FAITHFUL_PHYSVOLS=none` = old skip): they come in through
  the T3D import with their dumped properties and get a body from the volume step, so a rebake from `lights` adds them
  to a built map. FR-Cheops proof (`takeover/rebuildprep/job_cheops.sh`, the installed d16a167 leg + this hunk, private
  pak, map restored: md5 before = after): 2 PainCausingVolumes in the T3D, `ACTOR-CHECK OK source=313 missing=0`,
  `VOLUME-BODIES OK 13 of 13`; client `verify59/gamevol/digest_rp-cheops1.txt`: health 100 -> 97 94 91 85 82 in
  PainCausingVolume2 and 76 73 70 64 60 in PainCausingVolume3, capsule PhysicsVolume = the volume (published pak: 100
  throughout, DefaultPhysicsVolume). Plain PhysicsVolume and UTKillZVolume: no map run.
  *Client check (3ba7315, NOT installed):* `bv_tops.py` adds `"gamevol"` (centroid of the largest UTGameVolume hull),
  `batch59_bvdrop.sh` teleports the pawn there after the drops and reads capsule PhysicsVolume / LastGameVolume 3 times:
  `gamevol=set|none|unknown(<name>)` in the BV-DROP line, `none` = FAIL (names compared without the trailing `_<n>`, the
  import renames). By hand (host-b `verify59/rebuildprep/results.txt`): Canyon old pak none, rebuilt pak set; Ashes01
  as above. Wiring: the committed `batch59_check.sh` hunk needs no new call (it runs the script whenever bvtops.json has a
  `"name"`, which a gamevol-only map has too; finding text now "volumes without a collision body: ..."); install =
  `INSTALL_DEST=/mnt/nvme/ut4/mapport/batch59check install_legs.sh host-b <commit> bv_tops.py batch59_bvdrop.sh
  batch59_check.sh` + a check-loop restart; `bv_tops.py` in the work dirs can stay (the new key is ignored there).
  *Open:* the coordinator asked for a `NAV-CHECK` refusal in `rebake.sh` and for me to install the scoring agent's
  `nav_probe.py rebake.sh` (652655c + 4ae640f): neither done (outside the operator's brief for this line).
- **Lost material overrides: re-convert, not rebake (03:10Z).** Proof map FR-D-Day-v3, rebuilt in full with the new legs
  (host-a slot 2, 02:57Z): import-time relocation `repointed override=26` and `relocated=5 created=4 not_saved=0` (the old
  build: `override=0`, because `import_map2.apply_overrides` skipped every override whose material `does_asset_exist`
  called absent, without a line), guard `OVERRIDE-CHECK OK dropped=0 unknown=0 ok=314 replaced_by=fix_liquid_material:glass:3`
  (before: dropped=26), both `bk*_Emissive_Blue_Inst5` cooked as `/Game/RecoveredMaps/MatFix/...`, client PASS 0 missing,
  0 unbuilt, dark 0.00/0.00, 0 default-material lines, UV 2/6 unchanged; the fortress towers have their lights. (That run's
  convert-phase faithful restore failed on a missing `hull_geom` module, an install accident; the rebake's restore ran. The
  map is re-converted again anyway for its missing sun, the T3D first-actor finding.)
  **Rule:** the rebake's relocation (after `lights`) only sees the actors faithful_restore re-creates (12 of 26 on D-Day).
  A map that lost overrides on `/Game/[Mm]aps` materials at import needs a RE-CONVERT with the new legs.
  **Re-convert list (guard numbers; the coordinator schedules, nothing is queued):** host-a: FR-8-Ball-v02 (19 of 58,
  ready), FR-District-CUP (2 + 2 shown as glass, ready), FR-CanyonWIP4 and FR-Downtown-v02 (from the static audit; guard
  numbers come with the host-a all-maps run, `takeover/realparent/ovr_all/override_check.tsv`); host-b: FR-District-v5 (38 of
  229, ready), FR-Downtown-v01 (1, ready), FR-Decimatus-Beta005W (1, pending). host-b still runs the OLD legs until the
  install below, so every map it builds meanwhile can lose such overrides: run the guard on them.
  **host-b install (to do, through `tools/batch59/install_legs.sh host-b <commit> ...`):** at 03:10Z host-b's work dir has
  the branch-head ue_compat, faithful_restore, matfix_usage, mesh_normals_inplace, rebake_prep (already with
  `ue.asset_exists`), and the PRE-change copies of the other 19: apply_heal_plan, bsp_collision, collision_localize,
  door_panel_collfix, fix_liquid_material, fix_out_of_world, import_baked_collision, import_gameplay, import_landscape,
  import_map, import_map2, import_recovered, import_textures, matfix_apply, rebuild_bsp_textured, reconstruct_bp_gadgets,
  reconstruct_bp_static, verify_visible, relocate_maplocal. For all but collision_localize the branch head equals my commit
  (74a898a); collision_localize has newer changes by another agent on top (ask before installing that one).
  `rebuild_bv_from_hulls.py` got its one line in c1c22c8 (not installed anywhere; the blocking-volume owner installs it).
- **Existence checks, relocation save gap, override guard (02:10Z; work in progress, state for whoever continues).**
  **Rule: never call `does_asset_exist` in a leg; use `ue.asset_exists(path)`** (`ue_compat.py`). Probe on both hosts
  (`takeover/realparent/probe3.txt`; host-b `work-mapport/realparent/probe3.txt`): for an on-disk asset under `/Game/maps/...`
  (the tree has `Content/Maps` AND `Content/maps`) `does_asset_exist` is False, and stays False after
  `scan_paths_synchronous(force)` of those folders; it turns True only once the asset is loaded. `asset_exists` = registry,
  then (once per session) `ue.scan_map_folders()` (the case-colliding top folders + the map-local folders from
  `MAPPORT_JSON` / `MAPPORT_OUTPKG`), a registry lookup by package, then the file on disk (every folder spelling) plus a load.
  42 calls replaced in 24 files (commits 6abf3bc, 4701605, 74a898a). **One line still to commit by the blocking-volume
  agent:** `rebuild_bv_from_hulls.py` line ~175 `if ue.assets.does_asset_exist(FULL):` -> `if ue.asset_exists(FULL):` (it is
  in the shared working tree mixed with that agent's edits). One-off scripts (probe*, save_*, test_*, horus_meshfix,
  *masterchief*, fix_summary_shot2, revert_and_fix_doors) were left alone.
  **Relocation save gap (fixed, 74a898a):** `duplicate_asset` does not write the file (probe: `file_on_disk=False` until
  `save_asset`), and `relocate_maplocal.matfix_copy` saved a copy only when it repointed something inside it. The map was
  saved pointing at packages that were never on disk and lost those overrides at its next load, silently ("0 missing").
  Now every copy is saved and checked on disk: `FAIL not saved <pkg>`, summary `relocated=N created=N not_saved=N`.
  **`WARN-MAT-NOTSHIPPED` (verify_visible) is NOT a defect line:** it means "the material on this component is not in the pak
  listing yet" (2562 such lines on 30 maps, almost all for recovered materials that do ship). Do not read it as a lost override.
  **Override guard `override_check.py` (read-only leg, report-only so far):** compares the dump's `OverrideMaterials` per
  StaticMeshActor with the final map; classes ok / `replaced_by=<leg>:N` (fix_liquid_material:glass, :liquid,
  verify_visible:rebuilt, :tan) / dropped (with `maps=` sub-count; stock glass on a non-glass material counts as dropped)
  / unknown / unrecovered / no_actor / no_slot. Line: `OVERRIDE-CHECK OK|INFO|FAIL dropped=N (K materials, maps=M)
  unknown=U ok=.. replaced_by=.. unrecovered=.. no_actor=.. no_slot=.. : names`. One map: `MAPPORT_OUTPKG` + `MAPPORT_JSON`;
  many: `MAPPORT_OVERRIDE_MAPS=A,B MAPPORT_OVERRIDE_OUT=<dir>` (runner `takeover/realparent/override_all.sh <base> <id>
  <out dir> <script> <maps...>`, 6 maps per editor session). `MAPPORT_OVERRIDE_CHECK_FAIL=1` makes dropped+unknown a FAIL.
  NOT wired into the build yet: to do = run it after import and after rebake, print its line into `<Map>_rebake.status`,
  and extend the `PREP-CHECK FAIL|BAKE-CHECK FAIL` grep to `OVERRIDE-CHECK FAIL` in `batch59_worker.sh`,
  `batch59_remote_lib.sh`, `tools/batch59/finish_map2.sh` (and host-a's `oracle/cal/finish_map2.sh` copy),
  `finish_map_remote.sh`. Keep it INFO until (a) the `no_actor` class is classified (another agent owns the MATCHING code in
  that file: FR-Cliffhanger 47 of 72, FR-DormantCoast 202 of 1178) and (b) FR-Ceres' 5 drops on stock in-tree materials
  (G_Invisible x4, M_Shell_PaintedMetal_LongCrate x1) are explained; the stacked-copies rule (any same-mesh component at the
  spot carrying the material = ok) was added for that and its rerun is part of the host-a all-maps run.
  **Results so far (report-only).** host-b, all 17 maps (TSV host-b `work-mapport/realparent/ovr_all/override_check.tsv`):
  FR-District-v5 dropped 38 of 229 (posters under /Game/maps, most now stock glass), FR-Downtown-v01 1, FR-Decimatus-Beta005W 1,
  the other 14 dropped 0, unknown 0 everywhere. host-a first pass (older rule set): FR-D-Day-v3 26 of 317 (the fortress
  lights `bk*_Emissive_Blue_Inst5`), FR-8-Ball-v02 19 of 58 (pool balls, skybox), FR-District-CUP 2 (+2 posters as glass),
  FR-Ceres 5 (the unexplained class).
  **Installed:** host-a `work-mapport/`: ue_compat + 23 legs incl. the relocation fix since 01:52Z (previous copies in
  `takeover/realparent/legs_before/`: restore from there if a leg fails on `ue.asset_exists`). host-b: only the additive
  ue_compat cbd2678; the legs + relocation fix go there after FR-D-Day-v3 passes (py_compile the host copies).
  **Running / queued (mine):** host-a slot 2 (`takeover/rerun2.queue`, worker id 4): `takeover/realparent/job_rebuild.sh
  FR-D-Day-v3` = the worker's full build + post steps + override check, output `takeover/realparent/rebuild_FR-D-Day-v3.out`,
  started 01:56Z (its relocation already logged `repointed override=26`, `not_saved=0`); then `override_all.sh` over the 31
  host-a-built maps -> `takeover/realparent/ovr_all/`. Backups of D-Day before the rebuild:
  `takeover/realparent/backup/FR-D-Day-v3/before_rebuild/`. Expected proof: PASS, 0 missing, `OVERRIDE-CHECK` dropped 0 for
  the three /Game/maps materials, the emissive instances in the pak. No other map is queued: the coordinator merges the
  rebuild lists. Open question the D-Day result answers: on the first build the rebake's relocation repointed only 12 of 25
  emissive overrides (the actors faithful_restore re-creates), so a rebake from `lights` probably does not rebind what was
  lost at import, and affected maps need a re-convert.
  **Dumper improvement (open list, not now):** emit static switch / component mask values for MaterialInstanceConstants
  (0 of 1394 instances carry them, 388 have a static permutation).
- **Recovered material instances sit on their REAL parent (01:10Z, `import_recovered.py`, on by default; installed on
  host-a and host-b at c3ea2d0).** A map-own MaterialInstanceConstant that is missing from the tree was rebuilt as a generic
  stand-in even when its parent is a stock material in the tree (FR-City: background buildings = instances of the stock
  `Building_01_Mat`, rebuilt as M_RecoveredPBR with the mask texture as colour). Now `make_instance` creates the instance on
  the recorded parent (`Properties.Parent.ObjectPath`; `UnrealTournament/Content/X.0` and `/Game/X` forms) and applies
  `ScalarParameterValues`, `VectorParameterValues`, `TextureParameterValues` by name (only names the parent exposes; a
  texture recorded as null or not in the tree leaves the parent's default), flagged `BasePropertyOverrides` (blend mode,
  two sided, clip value, shading model, dithered LOD) and the physical material. A parent that is itself in the manifest is
  built first (recursion with a guard). Parent = one of OUR stand-ins (a recovered full Material): the instance is still
  parented onto that rebuilt asset (coordinator's rule: keep the chain), name-matched parameters only, its own colour
  texture by role into `BaseColor` (`typed_texture`) and normal into `Normal` when the stand-in has them, the rest counted
  as `unmapped=N`; exception: a stand-in parent without `BaseColor` (sandstone substitute) under an instance that has its
  own colour texture falls back to the independent stand-in. Parent not in the tree or no parent: as before.
  Every instance made here carries the metadata tag `MapportRealParent` (= parent path); `is_our_substitute` accepts a
  stand-in parent OR that tag, so `MAPPORT_MAT_UPGRADE=1` replaces old stand-ins and reruns idempotently, and a genuine
  stock asset (no tag, real parent) still logs `mat exists (kept)`. Switches: `MAPPORT_MAT_REALPARENT=0` (whole path off),
  `MAPPORT_MAT_CHAIN_STANDIN=0` (instances of our stand-ins stay independent stand-ins).
  Status lines (`<Map>_recovered.txt`): `real-parent instances=True (static switch setter in this editor: True)`,
  `mat INSTANCE <target> parent=<path> scalars=a/A vectors=b/B textures=c/C overrides=N static_set=N static_skipped=N
  [static_values_not_in_dump=1] [fonts_skipped=N]`, `mat INSTANCE-ON-STANDIN ... unmapped=N by_role: BaseColor=<tex>`,
  `mat INSTANCE-FALLBACK <target> parent=<path> <reason> -> stand-in` (followed by the usual `mat PBR/SUBSTITUTE` line).
  **Counts (census of 124 mapsrc, target not a genuine stock file):** 250 instances reach a stock material (52 maps), 386
  sit on a recovered full Material (stand-in chain), 2 unresolved, 21 without a parent. The earlier "977 with a stock parent"
  included 735 that ARE genuine stock assets in the tree (kept, never rebuilt).
  **Static parameters:** the editor has `MaterialEditingLibrary.set_material_instance_static_switch_parameter_value` and
  the leg uses it, but NO dump carries `StaticParameters` (0 of 1394; 388 say `bHasStaticPermutationResource`): static
  switch and component-mask values are not in the cooked property list the dumper reads, so those instances take the
  parent's defaults (logged `static_values_not_in_dump=1`). Component masks have no Python setter (`static_skipped`). Font
  parameters (7 in the census) are skipped. Fixing this needs the dumper to emit the static parameter set.
  **Proof.** FR-ChurchAttackA3 (host-a; the only already-built host-a map with such instances: 7 on stock
  `M_Tut_Environment_Master`, were sandstone substitutes): `INSTANCE 7, kept 9`, second upgrade run rebuilds the same 7 (tag
  works) and keeps the same 9 stock assets; check unchanged (WARN as before, 0 missing, 0 unbuilt, dark 0.03/0.01,
  UV wrapping=0 overlapping=24, same single stock M_City_Statue_Master line) but NO visible change: the built map does not
  reference those 7 (they are not in its cook closure). FR-D-Day-v3 (host-a, built by worker 2 with stand-ins, then upgraded):
  3 instances rebuilt (`bk-ballistic-metal` on stock `MI_Liandri_Floor_Tiling_02_Blue` scalars=13/14, three textures
  recorded null; two `bk*_Emissive_Blue_Inst5` on stock `M_Emissive_Blue` scalars=1/2 vectors=1/1); check before
  PASS 0/0 dark 0.00/0.00, 0 default-material lines, UV wrapping=2 overlapping=6; after: identical numbers, `MATFIX-USAGE
  copied=0`, record ready again with the same automatic note. Visible: the red start room (shots `00-start_red`,
  `03-UTBlitzFlagSpawner`): walls, steps and floor went from beige sandstone to the Liandri metal tiling the author used.
  Backups: host-a `work-mapport/takeover/realparent/backup/<Map>/` (pak, record, umap, built data, old stand-in uassets).
  **Found on the way (open, not mine):** the content tree has both `Content/Maps` and `Content/maps`; for an asset under
  `/Game/maps/...` `does_asset_exist` is False until the asset is loaded (probe: `takeover/realparent/probe2.txt`). The
  material leg now checks the file and loads (`in_tree`), but the conversion still logs such materials as `unresolved` and
  drops the actors' overrides (`WARN-MAT-NOTSHIPPED`, FR-D-Day-v3: the fortress lights with `bk-M_Emissive_Blue_Inst5`, 69
  references in the source, are not bound in the built map, so the rebuilt emissive instances are not in its pak). Every map
  with assets under lowercase `/Game/maps/` is affected; fix belongs in the map-import leg's existence check.
  **Apply to a built map (host-a rerun slot, one line):** `bash work-mapport/takeover/mat_upgrade2.sh <Map> >
  work-mapport/takeover/mat/<Map>.out 2>&1; grep -q "INSTANCE [1-9]" work-mapport/takeover/mat/<Map>.out && FINISH_ID=3
  FINISH_NAV=0 bash work-mapport/oracle/cal/finish_map2.sh <Map> prep,bake,closure,cook,pak` (`mat_upgrade2.sh` = repo
  `tools/batch59/mat_upgrade2.sh`: mat_upgrade.sh plus every MaterialInstanceConstant entry; save pak and record first).
  host-b-built maps: the same two jobs through host-b's rerun slot (`work-mapport/rerun/mat_upgrade2.sh`, then
  `finish_map_remote.sh`). A map whose first `_recovered.txt` already shows `mat INSTANCE` lines needs nothing.
  **Re-run list, built before the default (real + on-stand-in instances):** host-a: FR-District-CUP 2+0 (DONE 01:34Z: two
  `M_Hologram_2D_BT` instances, PASS 0/0, dark 0.00/0.00, 0 default-material lines, UV 0/0 as before; a hologram sign appears
  in `04-lineup_Intermission`), FR-Downtown-v02 4+0 (worker 2 was on it at the switch: check its `_recovered.txt`);
  FR-ChurchAttackA3 and FR-D-Day-v3 are done. host-b (NOT done, needs host-b's slot): FR-City 4+14 (the visual reference:
  Building_Gemini_03 etc.), FR-CWLv9d 1+0, FR-CYA 1+0, FR-Cliffhanger 1+0, FR-Crescendo 1+0, FR-Diofra 1+0,
  FR-District-v5 2+0, FR-DormantCoast 2+5, FR-Downtown-v01 4+0, and whatever host-b claimed before 01:10Z
  (FR-Emberstorm 10+0, FR-EternalCave-V5 0+2). All other maps built so far have none.
  **Not proven in a live map:** the `INSTANCE-ON-STANDIN` branch (no host-a-built map has one; first cases: FR-City,
  FR-DormantCoast on host-b, FR-Flux_UT4 7+20, FR-Lucalis 30+130): look at the first such map's sheet, and use
  `MAPPORT_MAT_CHAIN_STANDIN=0` if a chained instance looks worse than the old independent stand-in.
  Per map, all 124 sources (real+on-stand-in; unlisted = 0): FR-CWLv9d 1+0, FR-CYA 1+0, FR-ChurchAttackA3 7+0, FR-City 4+14, FR-Cliffhanger 1+0, FR-Crescendo 1+0, FR-D-Day-v3 3+0, FR-Diofra 1+0, FR-District-CUP 2+0, FR-District-v5 2+0, FR-DormantCoast 2+5, FR-Downtown-v01 4+0, FR-Downtown-v02 4+0, FR-Emberstorm 10+0, FR-EternalCave-V5 0+2, FR-Fallen-v13 4+0, FR-Fallen-v14 4+0, FR-Flux_UT4 7+20, FR-Fortress-V5 14+3, FR-Foundry-WIP6 3+0, FR-Garden 2+3, FR-Gardens01 3+4, FR-Gardens02 3+4, FR-Gardens03 3+4, FR-H21-Alpha0007W 2+0, FR-Hill 3+0, FR-HornWood04 5+25, FR-HornWood05 5+25, FR-Invictus-Beta009W 1+0, FR-Kingscoast01 11+10, FR-Lifted01 10+15, FR-LostMemories 8+2, FR-Lucalis 30+130, FR-Mall 2+0, FR-Mars 0+3, FR-MeltDown2025a 15+2, FR-MeltDownpdv2019mai24 23+0, FR-MoonPatrol 0+21, FR-Morbias_Gothic 6+5, FR-Nemphis-V5 4+15, FR-NightCity 4+0, FR-Nova_CUP 3+2, FR-Nova_WIP2 3+4, FR-Oudegracht 2+0, FR-Ozone 5+1, FR-Pits 1+0, FR-Platforms 2+0, FR-Poundhouse01 1+13, FR-Quarry 1+1, FR-RicSim_Bathroom-v01 1+0, FR-Scrapyard 0+11, FR-Serenity_UT4 8+26, FR-Spacecadet_01 1+4, FR-SteakIsland 2+0, FR-TheObservatory 1+5, FR-U-Party 0+7, FR-Villa 4+0.
- **Stock materials without the usage flag (21:50Z): `matfix_usage.py`, in the prep step of `rebake.sh`** (after
  `rebake_prep.py`; `MAPPORT_MATFIX_USAGE=0` turns it off; a failure of the leg does not stop the rebake). For every
  StaticMeshComponent that is lightmapped (mobility Static or lightmap type ForceSurface) or instanced, a used material
  whose BASE material is not under `/Game/RecoveredMaps/` and lacks `bUsedWithStaticLighting` (instanced:
  `bUsedWithInstancedStaticMeshes`) is duplicated to `/Game/RecoveredMaps/MatFix/<Map>/<name>` with the flag set (a
  MaterialInstance chain on top is duplicated and reparented copy to copy) and set as an OVERRIDE on that component; the
  stock mesh and material are not edited. Copies carry their source in the metadata tag `MatFixUsageSrc` and are reused.
  Status lines in `<Map>_rebake.status`: `MATFIX-USAGE-MAT <material> lacks <flags>: N component slots -> <copy>` and
  `MATFIX-USAGE copied=N repointed=M already=A bsp_unfixed=B`; a second run prints `copied=0 repointed=0 already=M`.
  Proof, DM-GD57_Korbin: 8 Static actors of `SM_Rock_Chunk_rk_6` with `M_Rock_Chunk_RK`; first run `copied=1 repointed=8`,
  rerun inside the rebake `already=8`; the copy is in the closure, the kept cook and the pak (76 entries, was 74) and in the
  re-staged hand-off; client `usage1`: 0 default-material lines (was 1), PASS, 0 missing, 0 unbuilt, rock texture on the
  rocks; record ready again (Linux; its Mac pak is `.stale` until the Mac loop recooks). Previous pak, record, umap and
  built data: host-a `work-mapport/takeover/usage_backup/DM-GD57_Korbin/`.
  **Apply to an already built map:** queue `finish_map2.sh <Map> prep,bake,closure,cook,pak` in the rerun slot (plain-stem
  maps: `FINISH_PLAIN=1 ... finish_map3.sh`); look only: `MAPPORT_MATFIX_USAGE_DRY=1 MAPPORT_OUTPKG=/Game/RecoveredMaps/<Map>
  MAPPORT_STATUS=<abs txt> bash work-mapport/run_editor.sh $MAPPORT_WORK/matfix_usage.py <abs log>` (writes nothing).
  **Limits:** BSP surfaces take the same fallback (`ModelRender.cpp`: static lighting + no flag = default material), and
  the leg can read a ModelComponent's materials but Python has no setter for them: such materials are only reported
  (`MATFIX-USAGE-BSP ...`, counted in `bsp_unfixed`); none seen so far. A fix would have to rewrite the brush polygons'
  material and rebuild the BSP. The engine default materials (`/Engine/EngineMaterials/WorldGridMaterial`, `Default*`) are
  skipped; FR-ChurchAttackA3 was built by a worker minutes before that rule and carries a harmless flagged copy of
  WorldGridMaterial (9 copies, 190 slots repointed there, including one instance chain). Components made by a
  Blueprint construction script lose an override when the script reruns (see the next entry).
- **Ownership rule for in-place mesh edits (02:40Z, commit 429073b; installed on host-a and host-b).** Our legs no longer take
  "not in the base pak list" for "the map's own mesh". `matfix_usage.py` repoints a mesh SLOT only on a mesh this map's
  convert created (`<Map>-recovered-created.txt`, `<Map>-collfix-created.txt`, its `SM_<Map>_*` BSP / landscape meshes,
  the `_N` clone of one) that has no import source file; on every other mesh the flagged material copy is a component
  override (lives in the map, reaches the Windows / Mac cooks through the closure), and a construction-script component
  on such a mesh is reported (`NOT FIXED ...`, `unfixed=N`): a mesh copy cannot be put into a Blueprint from Python, and
  the tree mesh is not edited. `mesh_normals_inplace.py` replaces only converter-built meshes: under
  `/Game/RecoveredMaps/`, or without an import source file (measured: every original of the editor tree checked has an
  FBX path in its import data, every converter-built mesh of any date has none); an original is skipped and reported.
  The three host-b meshes edited in place before this (`SM_FlamingTorch`, `SM_VentGenerator`, `linkprimary`) are plain
  StaticMeshActor users: after the restore they get overrides. 
  Since 0373432 both legs take the test from `ue_compat.converter_built` (stock package list + import source; d1416c0)
  instead of their own; `matfix_usage.py` still also requires the mesh to be in THIS map's created lists.
  **Proven on FR-Crescendo (host-b rerun slot, 02:42Z-03:04Z)** after the tree restore: `MATFIX-USAGE copied=0
  repointed=12 mesh_slots=0 already=0` (4 torch actors x 3 slots as component overrides; before: `mesh_slots=3` on the
  tree mesh); the pak (221 entries) carries `MatFix/FR-Crescendo/M_TorchFlame_01`, `M_TorchFlame_01_Inst`,
  `M_TorchSkin_01`; host-b's `Content/RestrictedAssets/Meshes/SM_FlamingTorch.uasset` has sha1 ed3ae6271635 before and
  after, the snapshot's; client re-check PASS, 0 "missing usage flag" lines, 0 unbuilt, record ready (the one
  default-material line left is the allowlisted M_City_Statue_Master). Same rebake, author-UV leg with the tree guard:
  `MESH-UV restored=0 already_ok=3 skipped_tree=5`, `UV-WARNINGS overlapping=6` (was 40). FR-Decimatus-Beta005W and
  FR-Downtown-v01 were not rebaked (held for a re-convert). Backup of FR-Crescendo's previous pak and record: host-a
  `work-mapport/takeover/usage_backup/own-FR-Crescendo/`.
  State of this line of work at 03:10Z: nothing queued, nothing running, nothing uncommitted. Not done: the
  `MATFIX-USAGE-BSP` case (BSP surfaces, report only); a construction-script component on a mesh that is not the
  map's own (`NOT FIXED`, none seen since the rule); SM_LightStand_01 of FR-City read back with 4 channels / index 3
  against an authored 5 / 4 after a restore (not explained, see the audit entry).
- **RESTORE JOB for the next agent (GO from the coordinator, 02:10Z): 89 tree meshes back from the snapshot, then rebakes.**
  **restore verified 2026-12-25T01:37Z, 48 files host-a, 41 files host-b** (89 of 89; rebakes follow, see the table below
  this entry's list when they are done). Every tree file now has the snapshot's sha256; no file was missing or already
  equal. The three slot-edited host-b meshes (sha256 of the tree file now = snapshot; sha1-12 = column 4):
  `RestrictedAssets/Meshes/SM_FlamingTorch` 909ffc91e0f69b6088f3078fda84a7073a1b317cd467928b07a0ced816eaeb0d,
  `RestrictedAssets/Environments/ShellResources/Meshes/Misc/SM_VentGenerator`
  743bec3bb753bd95b0a9c0b11e55c46e1a6801422bb728354eac09a5c9278eb2,
  `RestrictedAssets/Weapons/LinkGun/Assets/linkprimary` 9e998eed8a739bb6b3b6082fd0045a7510c73192f5a588296f03b8109d3e0eb5.
  Evidence: host-a `work-mapport/takeover/usage/restore_hashes.tsv` (host, path, sha256 damaged / snapshot / tree after,
  snapshot and damaged mtimes; snapshot mtimes are 2026-07-19 to 2026-08-08, damaged ones 2026-12-24 18:16Z to
  2026-12-25 01:17Z), `survey_n{3,2}_{pre,post}.tsv`, replace logs `restore_n3.log` (host-a) and host-b
  `work-mapport/restore/restore_n2.log`. Editor probe after the restore (`uv_audit.py` through both rerun slots,
  `usage/uv_audit_restored.txt`, host-b `work-mapport/restore/uv_audit_restored.txt`): all 48 host-a meshes and 40 host-b
  meshes went from the authored channel count (written by the leg) back to fewer source channels than authored
  (`CHANNELS` / `INDEX>=channels`, the normal look of an untouched original); host-b's values equal host-a's untouched
  copies. `linkprimary` is not a bundle mesh of the probe: hash only.
  **Undo:** the damaged files are kept, same relative paths, in host-a
  `work-mapport/takeover/usage/damaged-backup/host-a/` (48) and host-b
  `/mnt/nvme/ut4/mapport-w/work-mapport/damaged-backup/host-b/` (41); put one back with `cp` to `<file>.restore-tmp`
  beside the target and `mv`. Scripts used: `usage/restore_survey.sh`, `restore_replace.sh` (host-b:
  `work-mapport/restore/replace_remote.sh`, scp from host-a's snapshot to `<name>.uasset.restore-tmp`, hash check, `mv`).
  What was needed:
  - **Snapshot (the good state):** host-a `/mnt/nvme/ut4/mapport/stock-content/<path under Content>.uasset`, taken
    2026-12-24 08:50 local, before the author-UV leg existed; hard-linked to host-a's tree, so a tree file with link count 2
    is untouched. host-b has no snapshot: copy from host-a.
  - **Lists** (repo `tools/batch59/audit/restore_n3.tsv` = 48 files of host-a's tree
    `/mnt/nvme/ut4/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content`, `restore_n2.tsv` = 41 files of
    host-b's tree `/mnt/nvme/ut4/mapport-w/Content`; copies on host-a `work-mapport/takeover/usage/`). Tab-separated columns:
    1 package (`/Game/X/Y` = `Content/X/Y.uasset`), 2 the map(s) whose UV-leg log wrote it by position, 3 sha1 (first 12
    hex) of the damaged tree file at audit time, 4 sha1 (12 hex) of the snapshot file, 5 whether a `<name>_N` clone asset
    exists beside it (leave clones alone: prep re-makes or drops them). The last row of `restore_n2.tsv` is
    `RestrictedAssets/Weapons/LinkGun/Assets/linkprimary` (FR-Downtown-v01), edited by `matfix_usage.py`, not by the UV
    leg. The two other slot-edited meshes, `RestrictedAssets/Meshes/SM_FlamingTorch` (FR-Crescendo) and
    `RestrictedAssets/Environments/ShellResources/Meshes/Misc/SM_VentGenerator` (FR-Decimatus-Beta005W), are already in
    that list as UV-leg damage. (`dmg_n3.tsv` / `dmg_n2.tsv` there are the raw first versions: `dmg_n3` has 9
    FR-Emberstorm rows that do not apply to host-a and `dmg_n2` has no snapshot hash; use the `restore_*` files.)
  - **Replace by rename** on the owning host, while no job is on a map that uses the file: back the damaged file up,
    `cp <snapshot> <tree file>.new && mv <tree file>.new <tree file>`; after it, sha1 of the tree file = column 4.
  - **Rebake afterwards** (`prep,bake,closure,cook,pak`): host-a (`finish_map2.sh`, queue `takeover/rerun.queue`)
    FR-Aquarium, FR-CanyonWIP4, FR-CaveAssault, FR-CelticCavesV14, FR-Ceres, FR-Coastal; host-b (`finish_map_remote.sh`,
    queue `/mnt/nvme/ut4/mapport-w/work-mapport/rerun.queue`) FR-City, FR-Crescendo, FR-CWLv9d, FR-Decimatus-Beta005W,
    FR-Diesel, FR-Diofra, FR-DormantCoast, FR-Emberstorm, FR-Downtown-v01. Also for the authored-index defect (no asset
    to restore, the rebake does it): host-a FR-Canyon_MMT, FR-AlphainSpain. FR-Crescendo, FR-Decimatus-Beta005W and
    FR-Downtown-v01 need commit 429073b of `matfix_usage.py`, which is installed on host-b; write "restore verified" with the three file hashes into this entry when
    those three originals are back, the owner of that commit waits for it. Other maps built since that merely USE one of
    the 89 meshes are not listed: grep `work-mapport/*-closure.txt` on each host for the package paths.
    Expect after a rebake: `MESH-UV ... skipped_uv0_differs=N` (the leg now refuses these meshes) and far fewer
    `UV-WARNINGS overlapping=`; records go pending and are re-checked, hand-written notes are lost as usual.
  - **Audit probes** (repo `tools/batch59/audit/`):
    `uv_posonly.py <work-mapport dir>` (plain python3, no editor): per map, meshes the last UV-leg run restored, how many
    by position (> 2 % of corners), Lightmass UV warnings in total / on those meshes / on cleanly restored ones.
    `uv_damage.py <dir with *_meshuv.txt> <mapsrc roots, colon list> <Content dir> <snapshot dir or ->` (plain python3):
    made the lists.
    `uv_audit.py` (editor, read-only, loads no map; through the rerun queue): env `MAPPORT_AUDIT_MAPS=a,b,c`,
    `MAPPORT_AUDIT_ROOTS=<mapsrc-out>[:<mapsrc-src>]`, `MAPPORT_STATUS=<abs txt>`; host-a
    `MAPPORT_WORKER_ID=3 ... bash work-mapport/run_editor.sh <abs uv_audit.py> <abs log>` after the two env files,
    host-b the same in `/mnt/nvme/ut4/mapport-w` with `export MAPPORT_MEM=16g` and `MAPPORT_WORKER_ID=25` (a host-b-built
    map must be probed on host-b: host-a's tree does not hold its assets). Output: one `MESH <map> <package>
    authored(ch idx res) asset(ch idx res) [clone(ch idx res)] ok|FLAGS ...` line per bundle mesh with 2 or more UV
    channels (ch = UV channels, idx = lightmap coordinate index, res = lightmap resolution; `clone` = the `_N` asset the
    level's static components use) and one `MAP <map> meshes= ... <FLAG>=n[names]` line. Flags: `INDEX a!=authored b`
    (the authored-index defect), `INDEX0` (lightmap on UV0: fine when authored is 0 too), `RES`, and `CHANNELS` /
    `INDEX>=channels`, which are FALSE ALARMS on source assets with an engine-generated lightmap (the count is of source
    channels) and so also the normal look of a restored original.
- **Author-UV leg audit (01:50Z, commits 8e22684, aba2409): findings behind the restore job above.**
  *Idempotence (done).* `mesh_uv_restore.py` was the leg that re-zeroed FR-ChurchAttackA3's meshes at every rebake:
  measured across that one leg, Elevator / SplineCylForLights / Box_Brush345_StaticMesh / LampStand went from lightmap
  index 1 to 0 and the first three from 0 % to 100 % zero normals. The source names index 0 for them, prep then
  unwraps and sets 1, and the leg did not recognise that state (17 meshes went round each time). It now counts such a
  mesh as done. Two consecutive full rebakes: run 1 `MESH-UV restored=0 already_ok=31`, `ZN-INPLACE meshes=3
  replaced=3` (repairing what the measurement run had undone), `PREP-CHECK OK`; run 2 `restored=0`, `lightmap UVs
  generated=0 kept_authored=31`, no ZN-INPLACE leg at all, `PREP-CHECK OK`. Re-check 01:23Z PASS, record ready.
  *Index 0 is not a bake defect:* it is the state between the two legs; prep sets 1 before Lightmass. Final assets
  with index 0 exist only where the author's index is 0 and prep never touched the mesh (FR-Aycombohon 15, FR-CYA 6,
  FR-Ceres 2, FR-BrokenStreet 1).
  *Defect 1, large: lightmap channels written by position only.* The leg matches corners to the source by position + UV0.
  Where the tree's asset has another UV0 than the version the map shipped, only the position matched and seam corners got
  arbitrary UVs: an overlapping lightmap. 79 meshes on 13 maps were written that way and carry 914 of the 1999 Lightmass
  UV warnings of the 32 maps checked (FR-DormantCoast 515 of 544, FR-CanyonWIP4 115 of 172, FR-Aquarium 90 of 166,
  FR-City 65, FR-Ceres 37, FR-Coastal 31, FR-Diesel 28, FR-Crescendo 25). Fixed for new work: the leg counts first and
  leaves such a mesh untouched (`uv-restore SKIPPED <mesh>: n of m corners match the source by position only`,
  `skipped_uv0_differs=N` in the `MESH-UV` line). NOT repaired: the assets already written stay as they are ("already
  ok" for the leg). They are shared by every later map on that host. Lists with the maps that wrote them: host-a
  `work-mapport/takeover/usage/dmg_n3.tsv` (48 assets in host-a's tree; ignore its FR-Emberstorm rows, that map is
  host-b's) and `dmg_n2.tsv` (40 in host-b's tree). All 88 exist, in their state from before the leg, in host-a
  `/mnt/nvme/ut4/mapport/stock-content/` (snapshot of 2026-12-24 08:50 local, hard-linked; host-b has no snapshot, its
  tree was copied from host-a after the leg was live). Proposed repair, not started (it changes shared tree files under
  running workers: coordinator to say when): copy each listed `.uasset` from the snapshot over the tree file by rename
  on the host that owns it, then rebake the maps that use them: host-a FR-Aquarium, FR-CanyonWIP4, FR-CaveAssault,
  FR-CelticCavesV14, FR-Ceres, FR-Coastal; host-b FR-City, FR-Crescendo, FR-CWLv9d, FR-Decimatus-Beta005W, FR-Diesel,
  FR-Diofra, FR-DormantCoast, FR-Emberstorm. Other maps built since that use one of these meshes without having written
  it are not listed: grep their `-closure.txt` for the asset paths.
  *Defect 2, small: authored lightmap index 2 or more.* Prep's "authored channel kept" test also required the
  generate-lightmap build flag to be off, which it never is on converter-built meshes; such a mesh fell through to the
  unwrap, which writes channel 1 (an authored texture channel) and moves the index to 1. 12 meshes: FR-Aquarium 2
  (SM_ParkFence02_1/_3), FR-Ceres 2, FR-CWLv9d 2, FR-DormantCoast 2, FR-City 2, FR-Canyon_MMT 1 (Cactus_c),
  FR-AlphainSpain 1. Lighting on them is valid (a generated unwrap); the authored lightmap and UV1 are lost until the
  next rebake: prep now keeps any index of 1 or more inside the channel count, and the UV leg restores the channels again
  because the index differs from the source. Neither fix has been run on an affected map yet.
  *Not a defect:* none of the bundle mesh targets is in the client base pak. But "not in the base pak list" is NOT
  "the map's own": the list lacks many meshes of the editor tree (SM_Rock_Chunk_rk_6, SM_Fence_01_Post). `matfix_usage.py`
  (since 1c80fb5) and `mesh_normals_inplace.py` (fb23422) use that test to decide that a mesh asset may be edited. On
  host-b `matfix_usage.py` has repointed material slots of three editor-tree meshes IN PLACE (see the restore job below);
  the Linux paks of those maps are fine, the Windows / Mac hand-off does not stage `/Game/RestrictedAssets` packages, so
  the fix does not reach those cooks. Replaced by the ownership rule (commit 429073b, entry above).
  Probes (read-only, kept on host-a `work-mapport/takeover/usage/`): `uv_audit.py` (final asset and clone against the
  bundle JSON; env `MAPPORT_AUDIT_MAPS`, `MAPPORT_AUDIT_ROOTS`; its `CHANNELS` / `INDEX>=channels` flags are false alarms
  on source assets with an engine-generated lightmap: the count is of source channels), `zn_census.py`, `zn_state.py`.
- **Zero-normal meshes a component repoint cannot reach (00:40Z, commits fb23422, 91a5341): `mesh_normals_inplace.py`.**
  `PREP-CHECK FAIL zero_normal_meshes=N` stayed on FR-ChurchAttackA3 (3) and FR-Canyon_MMT (1) although prep had rebuilt
  each mesh as `<name>_N`. Census (every user of a zero-normal mesh): ChurchAttackA3 `/Game/SplineCylForLights` 152 Static
  SplineMeshComponents made by `BP_SplineMesh_C`'s construction script, `/Game/Elevator` and `/Game/Box_Brush345_StaticMesh`
  one `Generic_Lift_C` each (component `Mesh`, Movable, plus a hidden `Top Preview`); Canyon_MMT
  `/Game/madandy/Meshes/MA_lift_stairs_Mesh` on 2 `Generic_Lift_C`. The Blueprint rebuilds these components with the
  original mesh on every load, so prep's repoint to `_N` is lost. All four meshes are the map's own. No rebuild of an
  existing asset gives it normals (measured on scratch copies: build settings, rebuild from its own description,
  `set_lod_from_static_mesh` into it: all stay 100 % zero, also after save and reload); only a fresh asset does.
  Fix: prep writes `ZN-LEFT <package>` per mesh still in use; `rebake.sh` then runs `mesh_normals_inplace.py` BEFORE any
  map is loaded: for a map-own mesh (under `/Game/RecoveredMaps/` or not in `MAPPORT_BASEPAK_LIST`) with a good clone and
  no simple collision, the original asset is deleted and a duplicate of the clone saved at the original path (the
  original's material slots and lightmap index / resolution are put back; UV channels come with the clone). It then loads
  the map, repeats prep's check, and ITS `PREP-CHECK` line is the one in `<Map>_rebake.status` (`ZN-INPLACE <mesh>:
  replaced ..., zero normals 100% -> 0%`, `ZN-INPLACE meshes=N replaced=M`). Stock meshes are never changed (`ZN-INPLACE
  skipped ...`, check stays FAIL). `MAPPORT_ZN_INPLACE=0` turns it off. The `_N` clones stay on disk.
  Proof: FR-Canyon_MMT `PREP-CHECK OK zero_normal_meshes=0` (prep alone on the rerun: the replaced mesh survived save and
  reload); FR-ChurchAttackA3 `ZN-INPLACE meshes=3 replaced=3`, `PREP-CHECK OK`. Both records lost the build finding:
  Canyon_MMT pending for darkness only, ChurchAttackA3 pending for the dim-shot WARN only (0 unbuilt, 0 missing).
  On ChurchAttackA3 the three meshes come back with zero normals at every rebake (a leg before the check rebuilds them
  from their description, as it does for the meshes prep re-clones every time) and are replaced again: same end state,
  about one extra minute.
  **Usage flag for spline meshes:** once the spline meshes really drew the map-local M_BeretGold, the client logged
  `.../MatFix/FR-ChurchAttackA3/M_BeretGold missing usage flag SplineMeshes`. `matfix_usage.py` now also requires
  `bUsedWithSplineMeshes` for SplineMeshComponents and adds a missing flag to an existing copy (`copy <path>: usage
  SplineMeshes added`, `reflagged=N` in the status line). Re-check 00:38Z: 0 "missing usage flag" lines.
  Shared meshes: a map-own mesh used by two converted maps is replaced once, at its own path, for both; the other map's
  baked lighting on that mesh is from the old asset until its next rebake. Backups of both maps before this work: host-a
  `work-mapport/takeover/usage_backup/zn-<Map>/` (record, paks, umap, built data, the mesh assets).
- **`matfix_usage.py` follow-up (22:30Z, commit 1c80fb5): mesh slots of map-owned meshes.** FR-ChurchAttackA3 still logged
  the stock M_BeretGold after its first build. Dry-run census: 152 Static SplineMeshComponents (`NODE_AddSplineMeshComponent-0`
  on `BP_SplineMesh_C` actors, mesh `/Game/SplineCylForLights`, material from the mesh slot). The construction script rebuilds
  them on every load, so the override set in prep was gone in the cook. Rule now: when the mesh is the map's own (under
  `/Game/RecoveredMaps/`, or a `/Game` mesh that is not in `MAPPORT_BASEPAK_LIST`) and the material comes from its slot, the
  SLOT is repointed on the mesh asset (`mesh slot <mesh>[i] -> <copy>`, counted as `mesh_slots=`); stock meshes still get
  component overrides. Status line is now `MATFIX-USAGE copied=N repointed=M mesh_slots=S already=A bsp_unfixed=B [unfixed=U]`.
  Proof: rebake `copied=0 repointed=0 mesh_slots=1 already=189`; client re-check 22:26Z: 0 "missing usage flag" lines
  (was 1), 0 unbuilt; what remains is the allowlisted M_City_Statue_Master compile failure and the dim-shot WARN.
  Still open: a construction-script component on a STOCK mesh cannot be fixed (`NOT FIXED ...`, `unfixed=N`; not seen yet).
  "Own mesh" is judged against the Linux base list: a mesh the Mac or Windows base ships but Linux does not would keep its
  stock slot there. A mesh shared by two converted maps ends up pointing at the first map's copy (the second map's closure
  then ships that copy too). The dry run also prints `CENSUS n x actor class | component class | mobility | ... ` for every
  user of a flagless stock material, lit or not. Default-material rule (c838fd8): DM-EKPlayground, built 21:50Z with it,
  shows `copied=1` (M_Metal only); whether that map uses WorldGridMaterial on a mesh at all was not checked.
- **Ready (13):** CTF-EyeofRa58, DM-GD57_Korbin, FR-Fort5, CTF-Castle (rebuilt from CTF-181353-Version2.umap: probe 8/8 starts,
  2/2 flag bases, client PASS), FR-Aquarium, FR-Avast, FR-Aycombohon, FR-Blackstone-UC, FR-CastleTest03, FR-Ashes01 (note: sky
  stand-in), FR-CelticCavesV14 (accept-dark, reviewed), FR-BrokenStreet (note + `acceptwarn`), FR-Basilica-v2 (0 missing:
  screenshot fix proven).
- **host-a rule now: 2 build workers + ONE rerun slot.** Every manual job goes through `work-mapport/takeover/rerunq.sh` (running):
  append one shell command per line to `takeover/rerun.queue`; log `takeover/rerunq.log`; stop with `touch takeover/RERUNQ_STOP`.
  Draining from before: `go_mass2` (FR-CanyonWIP4), `go_orbital` (DM-OrbitalDebris rebuild, cooking). Worker 8 ends after
  FR-8-Ball-v02 and FR-andAction.
- **Queued in the rerun slot:** `fix_usage_matfix.py` (usage flags on /Game/RecoveredMaps/MatFix materials), then
  `mat_upgrade.sh <Map>` + `finish_map2.sh <Map> prep,bake,closure,cook,pak` for FR-Aquarium, FR-Canyon_MMT, FR-Aycombohon,
  FR-BrokenStreet, FR-Blackstone-UC, FR-CastleRush, FR-CastleTest03. Each lands in the check queue; expect the default-material
  count to drop to 0 (FR-CastleTest03 / FR-CastleRush keep M_City_Statue_Master, a compile failure, cause open).
- **host-b worker:** a sub-agent is setting one up (own base dir `/mnt/nvme/ut4/mapport-w`, own content-tree copy, claims /
  results / records / check queue on host-a over ssh, `batch59_worker_remote.sh`, 20 GB no swap, 8 cpus, nice). At 19:35Z it
  was still copying the content tree and had not started a map. It adds its own section to this file when done; if there is
  none, check host-b for a half-finished `/mnt/nvme/ut4/mapport-w` and running rsync before starting over.
- **Default-material fallback (new defect class).** Client log "Material X missing usage flag StaticLighting! Default Material
  will be used in game": the surface draws as the grey grid. `M_RecoveredPBR` (parent of every opaque stand-in) had no usage
  flag; fixed on it and on the typed masters (`import_recovered.master_usage`), a recook fixes all instances. FR-Ashes01's
  "speckled" sky was this grid; with the flag its sky is the map's own cloud texture (0 fallbacks). Counts before the fix:
  Aquarium 8, Canyon_MMT 13, Blackstone-UC 3, and 1 each on Ashes01, Aycombohon, BrokenStreet, CanyonWIP4, CastleTest03,
  CastleRush, Korbin, Fort5. Not fixed: stock materials an author used on lightmapped meshes (Korbin: M_Rock_Chunk_RK; would
  need a flagged copy in the map pak; coordinator to decide) and "Failed to compile Material for platform SF_VULKAN_SM5"
  (M_City_Statue_Master in two map paks; MiddleTerrain in the client base pak).
- **Checker changes (loop restarted 19:33Z, results kept):** a default-material line makes a map pending with the material
  names (allowlist `MATERIAL_FALLBACK_OK`: stock sunglasses, materials inside the client's base pak);
  `claims/<Map>/acceptwarn` accepts a WARN made only of camera-pose warnings (FR-BrokenStreet). The loop only fetches
  `-Recovered-` paks: plain-stem maps (found sources) are still checked by hand with `STEMX= viewone.sh`.
- **Hand-written notes are lost on a re-check** (the checker rewrites the record). After the queued rebakes re-check
  FR-Ashes01 or FR-BrokenStreet, re-add: Ashes01 `--note "known issue: sky is a stand-in (...)"` (text in
  `claims/FR-Ashes01/note`); BrokenStreet's comes back by itself through `acceptwarn`.
- **Stale Mac/Windows paks (012ebe7):** `ready_record.py` renames a non-Linux pak older than the current Linux pak to
  `<pak>.stale` and leaves it out of the record, so `batch59_mac.sh` cooks again; Windows recooks because every rebuild
  re-stages the hand-off (new STAGED time). Applied to FR-Ashes01; the queued rebakes get it through their record writes.
- **5.9.1 list: M_City_Statue_Master** (in the paks of FR-CastleTest03, FR-CastleRush): stock material
  `/Game/RestrictedAssets/Epic/Infiltrator/Env/Infil1_City_Decos/Material/M_City_Statue_Master`, fails to compile at cook for
  SF_VULKAN_SM5 and SM6: "(Node TextureSample) Texture Sample> Missing input texture" and "(Function
  ML_Infil1_City_Statue_Bronze) (Node MakeMaterialAttributes) Error on property BaseColor". Every package the material and
  that function name is on disk in the editor content tree (the function's textures:
  `.../Env/Infrastructure/Metals/Texture/T_Infil1_City_Statue_Bronze` and `T_Infil1_Metal_Copper_Shiny_N`; the master's:
  `T_Female_Statue_Naked_AO`, `T_Female_Statue_Naked_N`, `T_Infil1_City_Deco_Planter_Top_M`, engine functions
  WorldAlignedTexture, CheapContrast, MatLayerBlend_*), so it is not a missing file: a TextureSample gets no texture on 5.9,
  most likely through a texture-object function input (WorldAlignedTexture). The checker allowlists it and adds a note to the
  record (coordinator's decision: cosmetic).
- **5.9.1 list: other stock materials that fail to compile on 5.9** (rule approved by the coordinator: a stock material
  under RestrictedAssets, not a map folder, that logs "Failed to compile Material ... Default Material will be used" is a
  NOTE on the record, not a finding; the checker does this by itself (`STOCK_NOCOMPILE` in `batch59_check.sh`); keep this
  list current): `Epic/Infiltrator/Env/Underground/Infrastructure/Materials/M_Underground_Monitor_Status_Screen`
  (FR-CanyonWIP4), `Environments/Tuba/Materials/M_TubaWater` (seen in FR-CanyonWIP4's client log),
  `Environments/Outside/Materials/Ground/MiddleTerrain` (in the client's own base pak, seen on FR-Fort5).
- **20:35Z:** ready 17 (added FR-Ceres, FR-Cheops, FR-8-Ball-v02 with 0 missing; DM-OrbitalDebris rebuilt in level order and
  ready again). Typed stand-ins validated: FR-Ashes01 (sky), FR-Aquarium (glass/water; fallbacks 8 -> 0, dark share
  unchanged), FR-Canyon_MMT (fallbacks 13 -> 0; still pending: dark 0.98/0.57 for its missing sky cubemap, and its rebake's
  prep reports a zero-normal mesh MA_lift_stairs_Mesh, PREP-CHECK FAIL, new, not looked at). Coordinator: stand-ins are
  proven, apply everywhere. Remaining in the rerun queue: Aycombohon (running), BrokenStreet, Blackstone-UC, CastleRush,
  CastleTest03, Korbin probe. FR-CanyonWIP4 re-queued for its check (should be ready with the stock-material note).
- **Stock materials on BSP surfaces without the usage flag (`bsp_unfixed` in the `MATFIX-USAGE` status line): deferred
  design from the coordinator, implement at the first real case (count > 0).** Python cannot set ModelComponent materials,
  but for uncooked-source maps we write the T3D before the BSP is imported: make the flagged map-local copy first, then
  rewrite the `Texture=` material path of those brush polygons in `<Map>-source.t3d` (dump_to_t3d.py output) to the copy,
  import, rebuild BSP. Cooked-pak maps have no ModelComponents (their BSP is a mesh shell), so the component rule covers
  them. Watch each new `MATFIX-USAGE` line: there must be no `WorldGridMaterial` copy any more (path check c838fd8; the
  one made on FR-ChurchAttackA3 predates it), and check FR-ChurchAttackA3's client result (9 copies, 190 repoints, 156 of
  them M_BeretGold on bell meshes) when worker 2 finishes it.
- **01:55Z (12-25) host-a runs ONE batch worker (worker 1) and TWO rerun slots** (coordinator: host-a's CPU goes to proofs
  while fixes are in flight; host-b keeps three workers). Worker 2's loop was ended by PID (613490) mid-map; its build of
  FR-Downtown-v02 continues and `takeover/post_build.sh FR-Downtown-v02 w2 <build pid> <t0>` (waiter, output
  `takeover/post_build_FR-Downtown-v02.out`) does the worker's post-build steps when it ends. Slot 1: `takeover/rerun.queue`
  / `rerunq.sh`, jobs use worker id 3 (tree repair's prep + UV-leg verification on FR-Aquarium, blocking volumes). Slot 2:
  `takeover/rerun2.queue` / `rerunq2.sh` (pid in `takeover/rerunq2.pid`, log `rerunq2.log`, stop `touch
  takeover/RERUNQ2_STOP`), jobs use worker id 4 (force_collision CollFix proof first, then the relocation-save probe and
  FR-D-Day-v3). Proof priority: force_collision, prep/UV on Aquarium, relocation save, blocking volumes. When the proofs
  are drained, go back to two workers: start worker 2 with the command in "Batch on host-a" (it takes the next unclaimed map).
- **force_collision.py edits tree originals in place** (sets complex-as-simple on stock meshes without simple collision:
  10 tree packages on host-a, 72 on host-b). It stays LIVE (walk-through geometry would be worse). A dedicated agent is
  changing it to set the flag on a `/Game/RecoveredMaps/CollFix/` copy with repointing, proof = one full re-convert of a
  small ready host-a map; then the tree-repair agent restores those tree files ("category (d)") and re-baselines the guard.
  The same agent writes `tools/batch59/pak_path_conflicts.py` (package paths present in several map paks with different
  content: FR-City 40, CanyonWIP4 37, Emberstorm 16, Coastal 11, Aquarium 10 at the audit). No ready map was found with
  lightmaps baked against an edited mesh that the client serves unedited (edited stock meshes ship inside the map paks;
  only 2 / 18 of the edited packages are in the base-pak list, both hosts, and those are weapon meshes).
- **01:46Z (12-25) THE AUTHOR-UV LEG IS DISABLED ON BOTH HOSTS** (`work-mapport/mesh_uv_restore.py` renamed to
  `mesh_uv_restore.py.disabled-tree-writes`; rebake.sh skips the leg when the file is absent). Reason: it writes lightmap
  channels into SHARED editor-tree meshes in place, also after fix aba2409 (when UV0 matches). The tree guard caught it on
  host-b (SM_LightStand_01, FR-City's rebake). After the 89 restored files, host-a still has about 45 and host-b about 113
  stock-dir meshes that differ from the snapshot `/mnt/nvme/ut4/mapport/stock-content/`. Re-enable ONLY with the ownership
  test (write converter-built meshes only: no import source file / created by this map's convert; skip and count tree
  originals), installed under the original name by rename. Standing rule from the coordinator: a change our legs need on
  a tree asset becomes a map-local copy under /Game/RecoveredMaps/<fix dir>/<Map>/ with repointing, never an in-place
  edit; the trees stay pristine. The tree-repair agent owns: the stop-gap, the same review of bake prep and of the
  collision leg behind `<Map>-collision-modified.txt`, restoring the remaining leg-modified stock files, the guard (to run
  every few minutes until the trees stay clean), re-queueing the HELD rebakes (removed from both rerun queues, saved next
  to them), and the open question whether ready maps carry lightmaps baked against edited stock meshes that the client's
  base pak serves unedited.
- **02:05Z RELOCATION SAVE GAP CONFIRMED; ready maps have silently dropped material overrides.** Probe on both hosts:
  `duplicate_asset` does not write the file until `save_asset`; `does_asset_exist` is False for on-disk `/Game/maps/...`
  assets even after a forced registry scan (so the import leg also skips such overrides silently). "0 missing packages"
  cannot see this. Fixes: `relocate_maplocal.py` saves + verifies every copy, counts `not_saved` (74a898a);
  `ue.asset_exists()` replaces bare existence checks in 22 legs (4701605); installed on host-a 01:52Z (old copies in
  `takeover/realparent/legs_before/` for rollback), NOT yet on host-b. Proof running: FR-D-Day-v3 full rebuild in host-a
  slot 2 (`takeover/realparent/job_rebuild.sh`), expecting `not_saved=0`, the 26 drops gone, PASS, 0 missing.
  `override_check.py` (report-only, commits ca09b29/03bfb0c; source OverrideMaterials vs final map by mesh + position)
  found drops on 6 of 6 maps: FR-8-Ball-v02 19 of 58 slots (pool balls, skybox), FR-D-Day-v3 26, FR-District-CUP 2+2,
  FR-District-v5 2 + ~39 posters showing stock glass, FR-Downtown-v01 4, FR-Ceres 5 on stock materials (G_Invisible x4, a
  crate: different cause, unexplained; the guard stays INFO until an allowlist "replaced by our leg X" explains it).
  Coordinator: affected maps STAY published and go to the FRONT of one merged rebuild queue (FR-8-Ball-v02 first); run the
  guard over every built map on both hosts and send the per-map counts; after D-Day passes install on host-b and make the
  guard a build finding for new builds. A re-convert supersedes the tree-repair rebake and the material upgrade of the
  same map: ONE rebuild per map (merge the lists: tree-repair held queues `rerun.queue.held-restore` on both hosts, the
  material-upgrade list in the real-parent entry, the guard's table). The owning agent has a very long context; if it
  is gone, its state is in the commits above and in host-a `work-mapport/takeover/realparent/`.
- **Relocation save gap (earlier note, superseded by the entry above):** `relocate_maplocal.matfix_copy` seems to save a copy only when it
  repointed something inside it; other copies are reported as relocated but are not on disk, and the map silently drops
  those overrides (FR-D-Day-v3's fortress lights). `WARN-MAT-NOTSHIPPED` is NOT evidence of anything (it only means "not
  in the pak listing yet" at that leg). The material-instance agent owns: probe, save fix, per-host audit (reported vs on
  disk vs referenced), a permanent dropped-override guard (report-only first), and the `ue.asset_exists()` helper
  replacing bare `does_asset_exist` in 24 legs (done locally, pushed only after the probe).
- **Blocking volumes:** dedicated agent, proof on FR-Chill_V2; seven maps with >= 200 volumes are held by pre-claims
  (`claims/<Map>/owner` says "held"); FR-Fallen-v13/-v14 were already building on host-b. Incomplete nav now holds a map
  in the checker (`claims/<Map>/acceptnav` to accept); FR-Chill_V2 and FR-CanyonWIP4 are pending for it.
- **01:50Z (12-25): ready 42, pending 7 (Canyon_MMT, CaveAssault, Cliffhanger, CYA, Decimatus-Beta005W, DormantCoast,
  Blackstone test), failed 1 (Blackstone-stock test).** Agents at work (all report to the operator; if they are gone,
  their HANDOFF entries below/above say where each stood):
  - **Tree repair** (fresh agent): the author-UV leg damaged 88 shared tree meshes (48 host-a, 40 host-b); it backs them
    up, restores them from host-a's snapshot `/mnt/nvme/ut4/mapport/stock-content/` by rename, re-probes, writes "restore
    verified" here, rebakes 15 maps on their build hosts' rerun slots (ready first), and installs a tree-hash guard.
  - **Ownership fix** (audit agent): its legs must copy a tree asset to `/Game/RecoveredMaps/MatFix/<Map>/` and repoint
    instead of editing the tree in place; three host-b tree meshes were slot-edited in place (SM_FlamingTorch,
    SM_VentGenerator, linkprimary) and are restored with the 88.
  - **Real-parent material instances** (third agent): reported proven on FR-D-Day-v3, default on, installed on both hosts;
    final report pending. Then: material upgrade + rebake of built maps (after the tree repair's rebakes, to avoid double work).
- **FR-Chill_V2 (ready; 5 h 16 min build): the blocking-volume leg is the cost.** `rebuild_bv_from_hulls.py` took 7805 s
  and produced a collision mesh of 1,792,242 triangles from 913 volumes / 1129 hulls / 68556 faces (FR-Ceres: 84 volumes,
  13,718 triangles); about 100 min passed before its first status line (reading the hulls). Lightmass 3102 s, snap 1865 s,
  nav 1800 s = timeout (NAV INCOMPLETE on this map), faithful 1568 s all carry that mesh. To do: profile the hull-reading
  phase; question whether many-sided hull faces need fan triangulation into one giant mesh (coordinator: consider merging
  hulls or skipping volumes that duplicate BSP/mesh collision; measure first). One map so far.
- **acceptwarn `dimshots:`** line accepts "mostly black" on named viewpoints only (FR-ChurchAttackA3: start_blue; ready).
- **22:40Z, next in order (coordinator):** (1) the real-parent instance test finishes on FR-ChurchAttackA3 (sub-agent,
  rerun slot); (2) then trace the ZERO-NORMAL meshes: FR-ChurchAttackA3 `PREP-CHECK FAIL zero_normal_meshes=3` (since its
  first build; holds the map, a lighting-class finding; the dim blue-start WARN is accepted) and FR-Canyon_MMT's
  `MA_lift_stairs_Mesh`. Theory to test first: the components are rebuilt per load by a map-own blueprint construction
  script (as the 152 spline meshes on FR-ChurchAttackA3 were: `matfix_usage.py` now repoints the MESH SLOT for map-own
  meshes, commit 1c80fb5), so prep's component repoint to the `_N` rebuilt mesh does not persist. If so, fix at the asset
  level (replace the mesh asset's data / the blueprint's default mesh), not per component. Evidence first: a dry census of
  which components use the zero-normal meshes, their class and creation method. (3) FR-Cliffhanger pending WARN 0.64/0.12
  (host-b-built, not looked at). (4) After the real-parent path is proven: default on, install on host-b, material upgrade +
  rebake for built maps (host-b-built ones on host-b).
- **22:20Z:** ready 28 (added FR-citadel, DM-EKPlayground with 0 fallbacks after the M_Metal copy, FR-City accept-dark:
  night map, matches its preview). host-b runs workers 22, 23, 24. Pending: FR-ChurchAttackA3 (one M_BeretGold fallback
  left despite 156 repoints, with the matfix sub-agent; its dim blue-start WARN is accepted by the coordinator: add
  `claims/FR-ChurchAttackA3/acceptwarn` with a reviewed reason once the material is fixed, but note acceptwarn only covers
  pose and checkerboard problems, so that "mostly black (mean luma 15.5, 3% near-black)" shot needs either a hand-written
  ready record or a small checker extension), FR-Canyon_MMT, FR-CaveAssault, FR-Blackstone (test).
- **Process rule (coordinator): no `pkill -f` or any pattern kill on these hosts.** Stop only a PID you started and
  recorded, or an exact container name; workers end through their stop files.
- **Recovered material INSTANCES lose their real parent (in progress, sub-agent).** `import_recovered.make_material` turns
  every recovered material into a generic stand-in, also a MaterialInstanceConstant whose stock parent is in the tree and
  whose parameters are in the mapsrc JSON. 977 of 1394 recovered instances have their parent in the tree (396 sit on a
  recovered parent, 21 record none). Visible case: FR-City's background buildings (Building_Gemini_03, instance of stock
  Building_01_Mat) render their colour-mask texture as flat red/green/blue. Fix being built: real parent + recorded
  scalar/vector/texture parameters + property overrides, switch `MAPPORT_MAT_REALPARENT` (default off until proven on a
  host-a-built map, then on, then installed on host-b). FR-City and the other host-b-built maps need the upgrade run on host-b.
- **21:50Z:** ready 25 (added FR-andAction 0 missing, FR-ChocolateFactory, FR-Chopse; material rebakes of Blackstone-UC,
  CastleRush, CastleTest03, AlphainSpain re-checked ready). host-b runs workers 22 and 23 (22 to 26 min per map; third
  worker allowed by the coordinator once FR-City passes; the host-b sub-agent decides). Worker 8 is finished: host-a = workers
  1 and 2 + the rerun slot. host-a is slower because it is CPU-bound (6 physical cores; a no-op editor leg is 45 s on both
  hosts unloaded, 95 s on host-a under three workers; DDC and I/O measured fine).
- **Orphaned containers:** `run_editor_mainloop.sh` now removes a timed-out container under its per-worker name.
  `tools/batch59/sweep_stale_containers.sh [--rm] [hours]` lists/removes `ut4-(mapport|rebake|takeover|t3dexp)*` containers
  older than N hours whose `docker run` client is gone or re-parented to init; `takeover/sweep_loop.sh` runs it hourly with
  3 h (log `takeover/sweep.log`, stop `touch takeover/SWEEP_STOP`). Removed so far: ut4-rebake-loop-w9 (with the
  coordinator's permission).
- **FR-Chill_V2 (worker 1, claimed 19:46Z):** not hung, very slow in the blocking-volume rebuild leg
  (`rebuild_bv_from_hulls.py`: 913 volumes, 1129 hulls, 68556 faces; other maps 6 to 84 volumes). The leg took 100 min to
  its first status line (log shows it waiting for static meshes), then the polygon loop. If it is still there after 22:15Z,
  measure where the time goes before changing anything (coordinator's ideas: merge hulls, skip volumes that duplicate
  BSP/mesh collision).
- **21:00Z:** ready 22: added FR-CastleRush and DM-Mik14b (skylight hotfix confirmed: CastleRush 0.63/0.36 -> 0.00, Mik14b
  0.45/0.17 -> 0.26/0.07, no manual recapture), FR-AlphainSpain (accept-dark, reviewed; its typed-material rebake is queued
  last in the rerun slot, after which the note may add "stand-ins"), FR-CanyonWIP4, FR-Cheops, FR-Cheops-v01 (host-b's first
  map, 23 min). The hotfix build is exe 56d6281c89f9 (contains RecaptureSky; staged on host-b at 18:39Z, so checks before
  that time ran without it). FR-CaveAssault 0.53/0.27 and FR-Canyon_MMT 0.98/0.57 are unchanged by the hotfix: pending.
  `acceptwarn` now also covers "looks like engine checkerboard" (author graybox; FR-CastleRush).
- **host-b worker is live** (see its own section "Worker on host-b"). Coordinator follow-ups given to the sub-agent: mounts
  re-created idempotently at worker start and before each claim (reboot safety), and a second worker (id 23) after three
  maps if the check loop's pace holds. Low priority, not done: scratch mounts on HOST-A for the two paths its editor writes
  into the engine tree (`UnrealTournament/DerivedDataCache/VT` and a `.pyc` under `Engine/Binaries/ThirdParty/Python3`).
- **DM-EKPlayground:** pending ONLY for the stock Liandri M_Metal usage-flag fallback (map-local copy rule, see the Korbin
  entry). Lighting is decided: the source has 3 light actors (sun 3.14, sky light 0.1, one static point light 39764 /
  radius 1719 at (0,350,450)), all in the baked map with the same values; the two start shots (0.56 / 0.79 near-black) are
  outside that light's radius, and two added viewpoints at the light (`pointlight_1/2`, kind `interior_light`, in
  `recovered/DM-EKPlayground/viewpoints.json`) render lit (0.12, mean luma 35). Dark as authored; `acceptdark` is in its
  claim. After the M_Metal fix: `STEMX= viewone.sh ek DM-EKPlayground`, expect 0 "Default Material" lines, then
  `ready_record.py DM-EKPlayground --mapsrc $PWD/mapsrc-src/DM-EKPlayground --origin uncooked-source --host user@host-a
  --checked linux --accept-dark "<text of claims/DM-EKPlayground/acceptdark>"`. `viewpoints.py` now MERGES: an existing
  viewpoint whose kind it does not generate (player_start, objective, intro_camera, map_camera, overview are generated;
  e.g. "interior_light", "manual" are kept) survives a regeneration, placed before the overview. Limit: a map built on
  host-b has its viewpoints.json generated there and copied over host-a's, so hand-add viewpoints on the host that builds it.
- **The check loop judges with the PUBLISHED client (20:45Z).** Installed with the live installer into
  `/mnt/nvme/ut4/checker-client` on host-b (`curl -fsSL https://ut4-hub.github.io/ut4-install/install.sh | bash -s -- --line 5.9
  --nightly --no-maps --dir /mnt/nvme/ut4/checker-client`; the staged client root is its `Linux/` subfolder). Start the loop
  with `batch59check/start_check.sh` (NOT the old command line): it sets `CLIENT_SYNC_CMD` to that installer line, and the
  loop reruns it between checks when the last sync is older than `CLIENT_SYNC_S` (3600 s), logging to `client_sync.log` and
  build changes to `client_sync.history`. Every results.tsv line has a 10th column and every record note names the client
  (`exe:<12 hex>/manifest:<12 hex>`, sha256 of the executable and of `.installed-manifest.tsv`). At install the nightly exe
  hash (56d6281c89f9) equalled the one in host-b's StagedBuilds, so earlier verdicts were made with the same executable.
  The installer printed "client-linux-59-nightly has no signed release index - continuing WITHOUT signature verification".
  `verify59/viewone.sh`, `viewx.sh`, `standone.sh` use the same client (`UT4_CLIENT=` overrides; originals saved as
  `*.staged-client`). When the coordinator says the skylight hotfix is on nightly: `touch $B/checkq/FR-CastleRush`, and view
  DM-Mik14b by hand (`STEMX= viewone.sh mik DM-Mik14b`), after confirming in `client_sync.history` that the build changed.
- **FR-Canyon_MMT zero-normal mesh (open, evidence only):** prep logs `normals MA_lift_stairs_Mesh: all vertex normals were
  zero -> rebuilt as MA_lift_stairs_Mesh_N` and then `PREP-CHECK FAIL zero_normal_meshes=1 MA_lift_stairs_Mesh(100%)`: the
  rebuilt copy exists but some component still points at the original. By its name it sits on a lift (Generic_Lift blueprint
  component or mesh property), i.e. a component the repoint does not reach or cannot persist; compare commit 3fbd7a3 (a mesh
  first seen on a movable component). Find the component with a read-only probe before changing prep.
- **host-b worker at 20:35Z:** first map FR-Cheops-v01 failed its bake twice for pieces missing in host-b's engine tree
  (libembree4.so.4, then the Lightmass UdpMessaging plugin module), both supplied through the sub-agent's overlay; third
  attempt claimed 20:30Z. It was told to diff host-b's tree against host-a's for everything bake, cook and client check touch
  and overlay the whole difference. The failed attempts left lines in results.tsv (worker `n2`) but no record file.
- **5.9.1 list: stock materials without usage flags** used by authors on lightmapped meshes (flag them at the release cook);
  until then the map-local copy rule below.
- **Stock material without the StaticLighting usage flag (DM-GD57_Korbin: M_Rock_Chunk_RK):** coordinator's rule = map-local
  flagged copy under `/Game/RecoveredMaps/MatFix/<Map>/`, repointed as a component override. A sub-agent is building it in
  bake prep with Korbin as the proof (through the rerun queue; Korbin's pak and record are saved first). If no entry about it
  follows below, it did not finish: check `takeover/rerunq.log` and Korbin's record state.
- **Brush order:** DM-EKPlayground 0 rays differ (no rebuild). Real-source FR-Blackstone: the stock map file was resaved by a
  5.x editor (package legacy version -9), so its order cannot be read from the file; re-export it through the fixed export
  leg (`export_uncooked.sh FR-Blackstone /Game/RestrictedAssets/Maps/WIP/FR-Blackstone`), then rebuild. Test map, low priority.
- **After `go_orbital`:** host-b `cd verify59 && STEMX= RUNID=v4 bash viewone.sh orbital DM-OrbitalDebris`, then on host-a
  `ready_record.py DM-OrbitalDebris --mapsrc $PWD/mapsrc-src/DM-OrbitalDebris --origin uncooked-source --host user@host-a
  --checked linux --accept-dark "space map, dark as authored; no reference image; reviewed sheet (...)" --note "no reference
  image; reviewed sheet; author proto materials"` if it loads with 0 missing / 0 unbuilt and the pawn stands (`standone.sh`).
- **Open, not started:** FR-Canyon_MMT / FR-Flux_UT4 sky cubemap pixels; FR-CaveAssault darkness; second sky map and a
  glow-heavy map for the stand-in validation (Aquarium = glass/water, Canyon_MMT = emissive master are queued);
  remove `/Game/RecoveredMaps/_Order/` scratch maps from host-a's content tree; skylight hotfix re-checks (FR-CastleRush,
  DM-Mik14b) when the coordinator says the client is on nightly.

## State at 2026-12-24 19:10Z

Second operator shift. The queue table in the next section still applies (batch workers 1, 2, 8; `go_mass`; check loop).

**Running / queued (host-a unless noted)**
- `go_mass`: FR-BrokenStreet (bake), then FR-Aycombohon; `go_mass2` (FR-CanyonWIP4) waits for it.
- **Mine:** `go_castle3.sh` (id 6): CTF-Castle rebuild from the new source, `$O/src_CTF-Castle.log` then `$O/finish_CTF-Castle.log`
  (stop: kill its `build_from_mapsrc.sh` / `finish_map3.sh` PID). `takeover/order_check.sh` loop (id 4): DM-OrbitalDebris, then
  DM-EKPlayground, output `work-mapport/takeover/order_check.out`.
- **w8 list:** FR-Basilica-v2 (running, first build with the screenshot fix), FR-8-Ball-v02, FR-andAction (both re-converts for
  the same fix).
- Ad-hoc editor runs use worker id 4 (3 for the Castle export) and write to `work-mapport/takeover/`: `liv_probe.py`,
  `spawn_probe.py` (ticking editor), `ppv_probe.py`, `bsp_sig.py` + `sig_cmp.py`, `order_check.sh`, a `cal_lights.py` copy that
  also prints the sky light's cubemap. Only `MAPPORT_*` variables reach the editor container.
- **host-b helpers** (`verify59/`): `standone.sh <dir> <Map>` logs the pawn pose 8 times before ut4view turns gravity off (its
  verdict is not valid: the extra BugIt lines shift the analyzer's pairing; use the pose lines only); `viewx.sh <dir> <Map>` is
  viewone with `X="frame:cmd,..."` and prints per-shot dark share. Do not wait with `pgrep -f "viewx.s[h]"` inside a `bash -c`
  whose text also names `viewx.sh`: it matches itself. Someone else runs `ut4view-new-*` containers there (client hotfix tests).
- A stale container `ut4-rebake-loop-w2` (FR-CanyonWIP4's nav leg, hung in editor exit since 16:27Z) is still up; worker 2's
  next rebake nav leg removes it. `run_editor_mainloop.sh` removes a timed-out container under the name without the worker suffix.

**Decisions from the coordinator this shift**
- Skylight: client hotfix (post-load recapture), no cubemap baking in the converter. Re-check FR-CastleRush and DM-Mik14b when
  the coordinator says the new client is on nightly.
- FR-AlphainSpain: pending under the normal rule, no accept-dark. Author-UV restore stays in.
- CTF-Castle: use the most complete version without DESTROY brushes (done, below). Start lift on FR-BrokenStreet is fine.
- CSG order fix: go; changed mapsrc text is published by the coordinator's loop.

**Proven this shift**
- **Collision cvar:** DM-Mik14b and DM-OrbitalDebris: the pawn stands at a start under gravity (same pose in 4 samples over 10 s).
- **Relocation:** FR-8-Ball-v02 15 -> 1 missing; the last one is the level summary screenshot (`import_gameplay.py` compared
  `/Game/Maps/` case-sensitively, eb99472). FR-Basilica-v2's rebuild logs `screenshot restored: /Game/RecoveredMaps/SS_...`;
  the client check is the final proof.
- **"Importance bounds radius 0.0" is not a defect.** `FStaticLightingSystem::GetImportanceBounds` zeroes the reported radius
  when the volume's sphere is larger than the scene's or centred outside it. Prep logs `LIV-BOUNDS radius=`, rebake fails the
  bake check only when the volume is not larger than the scene (be421a2; CTF-Castle rerun clean). `MAPPORT_LIV_REPLACE` is not needed.
- **FR-Blackstone `FINISH FAILED rc=0`:** `viewpoints.json` was missing (only `build_from_mapsrc.sh` writes it); generated.
- **Author-source pak stem:** the four found sources were packed as `-Recovered-`; now plain (`MAPPORT_PAK_PLAIN=1
  MAPPORT_REBAKE_STEPS=pak bash rebake.sh <Map> Linux`; view with `STEMX= viewone.sh`). `finish_map3.sh` on host-a =
  `tools/batch59/finish_map2.sh` with `FINISH_PLAIN=1`.
- **Checker pattern on the found sources is the authors' own** (brush polys name WorldGridMaterial; no fallback in the logs).
- **FR-Ashes01 is lit** after the mesh rebake: 0.55/0.17 -> 0.03/0.01 (author-UV restore 6 meshes + prep fixes). Held as
  pending for its sky (below).
- **FR-BrokenStreet:** the source has the 5 blue starts 60 uu above the BSP floor (92 elsewhere), the 5.9 client refuses the
  spawn. `snap_gameplay_actors.py` lifts a start whose capsule is more than 12 uu in the floor (22 when the floor comes from the
  navmesh; cab6e09), run on the map (backup `takeover/FR-BrokenStreet.umap.before-lift`). Proof = no `SpawnActor failed because
  of collision` in its next check (`go_mass`).

**CSG order of found sources (c01e81a).** The 5.9 T3D exporter walks the level's inner objects, not `Level->Actors`, so brushes
reached mapsrc grouped by class and name; a BSP rebuilt from that differs wherever a subtract brush overlaps another brush.
- Fixed: `editor_export_t3d.py` writes `<t3d>.order.json`, `t3d_to_dump.py` restores the block order, `mapsrc.py restore` keeps
  map.json's actor order over the export-order hint (no change for the 132 existing mapsrc), `tools/umap_actor_order.py <umap>
  --apply <mapsrc dir>` reorders an existing mapsrc from the original file (originals: Mac `~/workspace/ut4-map-sources`, copies
  in host-a `work-mapport/takeover/*.umap`; backups `takeover/order/<Map>.map.json.before`).
- `takeover/order_check.sh <Map>` builds the BSP in the old and the new order in `/Game/RecoveredMaps/_Order/` and compares
  both with the current map by 24576 rays. Results: DM-GD57_Korbin 0 rays differ, DM-Mik14b 4 rays by <= 2 uu: no rebuild
  needed, mapsrc text only. Reordered without a check (they ship the authors' built data): CTF-EyeofRa58, FR-Fort5.
  DM-OrbitalDebris: 19 rays differ (hit/miss): rebuild queued (`go_orbital.sh`, id 6, after `go_castle3`), then
  `STEMX= viewone.sh orbital DM-OrbitalDebris` and the record (ready with accept-dark + note as before if it passes).
  Pending: DM-EKPlayground (running), real-source FR-Blackstone (its original is the stock map in the content
  tree; not done; this may be its "brush rebuilt solid").
- A map whose comparison differs is rebuilt (`build_from_mapsrc.sh mapsrc-src/<Map>`, plain stem) and re-checked.
  DM-OrbitalDebris's record is pending until its result; if equal, set it ready again (command in its record history:
  `--accept-dark ... --note "no reference image; reviewed sheet; author proto materials"`).
- Delete `/Game/RecoveredMaps/_Order/` from the content tree when the checks are done.

**CTF-Castle.** `CTF-Castle.umap` in the found folder slices itself: subtract brushes DESTROYBRUSH / DESTROYBRUSH2 remove
everything but Z 450..550 (heatmap working copy). New source: `CTF-181353-Version2.umap` (same 363 actors in the same order,
no DESTROY brushes, plus doors/banners/4 brushes); reasons in `mapsrc-src/CTF-Castle/mapsrc/provenance.json`
(`source_selection`). Old mapsrc: `takeover/CTF-Castle.mapsrc-src.before`. Exported with `export_found.sh CTF-Castle
takeover/castle-src CTF-181353-Version2.umap -- --gametype CTF --author ... --utcc <repo url>` (needs `sudo -n mount`, works),
then `mapsrc.py pack`. After `go_castle3`: `STEMX= viewone.sh castle CTF-Castle` on host-b, compare with
`docs/previews/CTF-Castle.jpg`, write the record. The BSP probe now fails on any flag base, or more than 25% of the starts,
without ground within 256 uu.

**Dark maps**
- **FR-CastleRush = client defect** (hotfix in progress): a Stationary captured-scene SkyLight is black after level load. Same
  pak: dark 0.63/0.36 -> 0.00 after `r.SkylightRecapture` at frame 150 or 600; no effect at frame 10. 45 of 124 FR maps have a
  captured-scene sky light. DM-Mik14b improves the same way (0.45/0.17 -> 0.26/0.07). Records: pending "awaiting client
  skylight-recapture hotfix".
- **Not that case** (recapture changes nothing): FR-AlphainSpain 0.52/0.14 (one dark spawn room), FR-Canyon_MMT, CTF-Castle.
- **FR-Canyon_MMT:** the author's sky cubemap `/Game/madandy/Textures/MorbiasRenderTargetCube_Tex` is in the bundle only as
  metadata (`bundle/other/*.json`: TextureCube, PF_FloatRGBA 256x1536, inline bulk, pixels not extracted), so `lights_fix` falls
  back and the baked sky light is captured-scene without a cubemap. Same on FR-Flux_UT4 (2 of 124). To do: carry the pixels
  through extraction (needs the original pak) and import them (raw RGBA16F faces -> DDS cube -> TextureCube). Its two
  PostProcessVolumes are bound volumes as authored and cover the play area; not the cause.
- **FR-Ashes01 sky:** dark cloud layer on black instead of the preview's orange dusk. The map's own sky material
  `/Game/tidu/volcano/M_SkyCloud_02` is a full Material that ships as an empty stub; AtmosphericFog has no equivalent in the
  build. Pending for the coordinator's decision.
- **FR-CaveAssault** (w1): pending 0.53/0.27, darker than its preview; cause open. Its ambient light is a post-process
  AmbientCubemap (unbound PPV, T_Liandri_Dusk_HDR at 0.9), restored by `lights_fix` and cooked in. The 5.9 client DOES render
  that pass (`ShowFlag.AmbientCubemap 0` darkens it further: 0.36 -> 0.99 in the lineup shot), so that is not the cause and no
  sky-light substitute is needed (coordinator: only if the pass were dead). 45 of 124 maps have such a PPV. Not checked yet:
  the level's Lightmass settings in the built map (source: 10 bounces, quality 2), the 25 static point lights at 100000.

**Typed material stand-ins (new, being validated).** A map's own full Material has no graph in the cooked source; the build
made every one an opaque PBR instance. `import_recovered.py` now picks a master by the dumped BlendMode / ShadingModel
(`/Game/RecoveredMaps/M_RecoveredMasked|Translucent|Additive|Unlit|UnlitTranslucent`, TwoSided as instance override;
opaque lit materials are unchanged; `MAPPORT_MAT_TYPED=0` turns it off). It is INSTALLED in the work dir, so new converts use
it. Limits: texture roles are name-based (the mapsrc keeps the Material's properties and texture list, not its expression
objects), preferring the map's own textures over stock noise/mask helpers; a lit translucent rock/fade material becomes a
half-transparent surface (FR-Ashes01 M_Volcano_Rock_fade: check the sheet).
- Census: 109 of 124 maps have own base Materials (2073), 80 maps have translucent/additive/unlit ones (479), about 15 have
  one on a sky dome or backdrop (8-Ball-v02, AlphainSpain, Aquarium, Ashes01, CaveAssault, DormantCoast, EternalCave-V5,
  HornWood04/05, Lifted01, MoonPatrol, Nova_CUP, RiverCity, Spacecadet_01, TheObservatory).
- Built maps: `takeover/mat_upgrade.sh <Map>` (id 3) rebuilds only our stand-ins (`MAPPORT_MAT_UPGRADE=1` over the map's full
  material list), then `finish_map2.sh <Map> prep,bake,closure,cook,pak`. First run: FR-Ashes01 (`go_mat1.sh`; pak before:
  `takeover/FR-Ashes01-before-typed.pak`). To validate per the coordinator: Ashes01 (sky), one glass/water map, one glow-heavy
  map (dark share, UV warnings, sheet against preview; opaque surfaces must not change), a second sky map before/after; then
  queue every built map, ready ones too. After a re-check the checker drops hand-written notes: rewrite FR-Ashes01's
  known-issue note (or remove it if the sky is right).
- Rule from the coordinator: lighting, geometry, collision and packages pass + a documented cosmetic recovery gap = ready with
  `--note`; a geometry, collision, lighting or spawn defect holds the map.

## State at hand-off 2026-12-24 18:00Z (previous operator)

Ready: FR-Blackstone-UC, FR-Avast, FR-Aquarium, FR-Aycombohon, FR-AlphainSpain (ready record from before its mesh
rebake; it is being re-judged without accept-dark). Publishing is the coordinator's loop.

Running at hand-off (leave them running; all on host-a unless noted, base dir `/mnt/nvme/ut4/mapport`, `B=work-mapport/batch59`,
`O=work-mapport/oracle/cal`):

| Queue | What | See progress | Stop |
|---|---|---|---|
| batch workers 1, 2 | `batch59_worker.sh 1|2` over `$B/list.txt` | `tail $B/results.tsv`; per map `$B/logs/<Map>.log`; `ls $B/claims` | `touch BATCH_STOP` (each finishes its map) |
| worker 8 | `batch59_worker.sh 8` over `$B/list_w8.txt` (FR-andAction, FR-Basilica-v2 rebuilds) | same files; `$B/worker8.out` | same `BATCH_STOP` |
| `go_mass.sh` (worker id 9) | mesh rebakes, in order: FR-Canyon_MMT (done), FR-AlphainSpain (running), FR-Blackstone-UC, FR-Ashes01, FR-BrokenStreet, FR-Aycombohon | `$O/finish_<Map>.log` (ends `FINISH OK|FAILED`); `$O/go_mass.status` appears at the end | `kill $(pgrep -f "go_mas[s].sh")`; the map in progress finishes unless you also kill its `finish_map2.sh` PID |
| `go_mass2.sh` (id 9) | waits for `go_mass.sh`, then FR-CanyonWIP4 mesh rebake | `$O/finish_FR-CanyonWIP4.log` | `kill $(pgrep -f "go_mass[2].sh")` |
| `go_reloc.sh` (id 5) | FR-8-Ball-v02 from the lights step (relocation proof) | `$O/finish_FR-8-Ball-v02.log`; `work-mapport/FR-8-Ball-v02_reloc2.txt` should show `repointed: ... override=N` with N > 0; then the check result | kill its `finish_map2.sh` PID |
| check loop (host-b) | `batch59_check.sh` in `/mnt/nvme/ut4/mapport/batch59check` | `tail results.tsv`, `check.out` | `touch CHECK_STOP` |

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

- **Moving pot of FR-Foundry-WIP6 (for 5.9.1; known gap, map releases with it).** The source has one logic-only actor
  `BP_Foundry_PotPath_1940` at (200,-7000,-900) (sphere overlap + 12-point spline from (0,0,0) to (-6800,-7750,2250)). When
  a carrier overlaps the sphere it spawns `BP_Foundry_Pot_C` (parts `SM_Pot`, `SM_Pot_Arm`, `PourMesh`, `SM_WR_Straight_500`)
  and moves it along the spline. The converter skips the actor as pure logic, so the pot never exists in the pak. Decision:
  no static stand-in (a pot standing at the spline start would be collision where the original has something moving);
  the map ships with the note below once drop and look are clean; the bot test passed without the pot. Real fix: a
  handler that rebuilds the spawn-and-move logic (spline follow of the spawned class), or an engine-side Blueprint path.
  Catalog / ready-record note (`ready_record.py --note`): `known gap: the moving pot of the Foundry path is missing`.
  Not checked: whether the pot's wall-run strip carries collision that the original had.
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
  because of collision" <Map>/view/v1/<Map>/stdout.log` on host-b finds others.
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

## Fault classes: where each one is guarded, and the regression set (agent/classes, 2026-12-25)

Written by the "classes" agent. Evidence is from reads of the three hosts (nothing written there) and from offline tests on the Mac.
The rule it serves: whatever a map teaches is fixed in the converter, class-wide, with a build guard. Nothing below was proved by a client run unless it says so.

### What the branch changed, per class (all merged or pending merge; tests are in the repo)

| class | change | guard line that now reaches a hold | test |
|---|---|---|---|
| kill height / bvhull not visible | `qa_findings.py` reports `KILLZ-CHECK FAIL`, `BVHULL-CHECK FAIL` | buildwarn. Sweep: 102 `_killz.txt` and 108 `_bvh.txt` on host-a, 0 FAIL (no `_bvh.txt` carries a check line at all) | `test_qa_findings.py` |
| buildwarn truncation | cut per finding (300), never across findings; `batch59_check.sh` reads it uncut, applies the accept filters, then cuts for the note | unchanged | `test_qa_findings.py` |
| names (`+`, spaces, brackets) | one rule `map_name_ok.sh` before the claim in both workers, `reconvert_map.sh`, `utcc_stage.sh`; refused names go to `batch59/badname.tsv` | `NAME-CHECK FAIL` (stderr, no claim) | `test_map_name_ok.sh` |
| floor nodes: hazard / no source floor | `source_floor.py`: landscape footprints, plane height at the node, every level Model, real mesh bounds (unknown = floor), exact rotated hazard box. hazard is silent, nosource is `FLOORNODE-NOSOURCE-CHECK FAIL ... needs a look` (accepted with `acceptfloornodes`). `patch_nofloor.py` still reads these nodes (default report-only). | buildwarn | `test_source_floor.py`; read-only sweep of all FR maps with listed nodes, see below |
| lift columns | `lift_cols.py`: parent classes, "Lift Destination", the author's `UTReachSpec_Lift` records; used by `collision_qa.py` and `patch_nofloor.py` | none new (fewer false no-floor nodes) | `test_lift_cols.py` |
| volume properties (FR-ChocolateFactory `UTPainVolume_2`) | `volume_props.py` + `rebuild_volumes.py` compare and set the author's pain, entry pain, interval, damage type, water, priority, terminal velocity, fluid friction, team and spawn-protection flags. FAIL on a still different value, an unreadable DamagePerSec/bEntryPain/TeamIndex/bIsTeamSafeVolume, a dump volume with author properties and no counterpart, or no dump | `VOLUME-PROPS-CHECK FAIL` printed by `rebake.sh` | `test_volume_props.py` |
| clone-run files not installed | `install_legs.sh` installs `ready_record.py`, `batch59_worker*.sh`, `build_from_mapsrc.sh`, `mapsrc.py`, `stage_handoff.sh`, `map_aliases.json`, `map_name_ok.sh` into the host's clone under the same commit rule; `--status` lists every leg that differs from the tip and every called script that is missing | n/a | `tools/batch59/test_install_legs.sh` |
| `patch_stairreach.py` call to a file on no host | removed from `convert_map.sh` [15.6b]; a stair or reach failure stays in `_cqa.txt` and holds through the collision gate | n/a | `test_convert_calls.sh` |

Root cause of the ChocolateFactory pain volume (from code and status files, not from a client run): `reconstruct_volumes.py` built it as a brush-fallback `UTPainVolume` (the native box class was unavailable) and copies `DamagePerSec` only (25 if absent); for that build the volume step never ran (no `_rebuildvols.txt`), so it had no body and none of entry pain, interval or damage type.

### New rows (from the coordinator, same day)

| class | root cause | fix | guard | proof | state |
|---|---|---|---|---|---|
| folders that differ only in case (Content/Textures beside Content/textures) | the engine's path cache ignores case: the cook left out files that exist (FR-LavaGiant 1, FR-Morbias_Gothic 14) | `-filemapcachesize=0` in the cook (`rebake.sh`, 95c45fd) | `COOK-MISSING-CHECK` (`cook_missing.py`) printed by `rebake.sh` | both rebuilds pending | regress case `case_differing_folders` (the check on a log with an existing and a missing package); the cook flag itself only in level B |
| a map without BSP polygons (FR-MoonPatrol, FR-Platforms, FR-Kingscoast01, FR-Flux_UT4) | `fix_out_of_world.py` treated "no Model with vertices" as an error | 0915820: NO-BSP branch; a dump without any Model is still an error | the leg's own status line `NO-BSP` | FR-Platforms rebuild pending | regress case `no_bsp_step_platforms` (fixture: 11 empty Models, 0 ModelComponents) |
| record loses its bundle and `client_checked` on a hand release | `ready_record.py --release/--hold` rewrote the record | 9f05f00 keeps both for an unchanged pak | n/a | n/a | not in the regress set (needs a record) |

Closed, not a converter fault: bots at locked team doors (game behaviour). Not mine: the dumper's name clash (`dumper/Program.cs` keys files by short name; the source worker on host-c builds the fixed dumper).

### Read-only sweep of source_floor over the FR maps that list no-floor nodes (host-a, host-b, host-d; only the first 40 nodes per map are listed)

Offline there are no editor mesh bounds, so every mesh counts as "unknown bounds" and the numbers are upper bounds on "floor". Maps where a node is classed nosource: FR-MiddlePoint 3 of 40 (155 before), FR-Morbias_Gothic 1 of 40, FR-Pits 10 of 15. No node was in a hazard box. Every other listed map: all listed nodes stay failures (Double_Loh_Heaven 40 of 276, Nemphis-V5 40 of 148, DormantCoast 40 of 58, LavaGiant 40 of 88, City 20, Garden 11, Nova_WIP2 11, Fallen-v13 5, Fallen-v14 4, Ozone 4, and the rest 1 to 2). FR-MiddlePoint was 39 of 40 nosource in a first version that trusted mesh origins; that was wrong (it ignored mesh size and transforms) and is corrected. With the editor's real actor bounds the counts will move; only a level B run shows how.

### Blitz gates G1-G10 (read-only count of `<Map>-blitz_gates.json`: host-a 41 maps, host-b 58, host-d 7; nothing reads them yet)

| gate | fails (n3 / n2 / nt) | proposal |
|---|---|---|
| G1 flag placement | 1 / 2 / 0 (Aycombohon 1426 uu off; CYA 6812; Face2 actor missing) | may hold: a mislocated or missing flag is a real fault |
| G2 delivery point | 1 / 2 / 0 (same maps) | may hold |
| G3 team/objective | 0 / 1 / 0 (Face2: missing actors) | may hold |
| G4 no-fall-through | 13 / 22 / 1 | do not hold: it repeats `nodes_nofloor` / `grid_passthrough` of the collision QA, which the checker already holds on |
| G5 reachability | 7 / 16 / 1 | do not hold separately: repeats `reach_fail`; the collision gate holds it |
| G6 doors | all SOFT | stays report-only |
| G7 hazards-correct | 10 / 13 / 3 ("hazardous volume overlaps walkable floor > 30%", and "trace sanity failed" on some) | do not hold yet: the overlap heuristic has not been reviewed against what is a real pain-on-set-dressing case; the trace-sanity failures are a gate that could not run |
| G8 completeness | 19 / 23 / 1 (CONTENT LOSS n packages, invisible/degenerate meshes) | may hold after the accounting of "unaccounted" packages is reviewed: it is the closest to a real loss |
| G9 cook integrity | COULD-NOT-VERIFY everywhere (verdict PASS-PENDING-COOK) | hold only when it can run, after the cook |
| G10 bot flag carry | COULD-NOT-VERIFY everywhere (no headless server binary; gate is non-hard) | report-only |

### UV first-bake guard (read-only count of `UV-WARNINGS` over all `_rebake.status`: host-a 44 maps, host-b 20, host-d 5)

Wrapping: median 0, 90th percentile 2-3, max 99 (FR-Chill_V2, a rebake) and 18 (FR-Nemphis-V5, first bake). Overlapping: median 4 (host-a) / 29 (host-b), 90th percentile 121-206, max 279 (FR-MeltDownpdv2019mai24, first bake). Maps above a limit (host-a / host-b): wrapping above 10: 2 / 0; wrapping above 50: 1 / 0; overlapping above 100: 5 / 2; above 250: 1 / 1. 53 of 69 maps with counts are first bakes (no reference to compare with); 64 of 69 report "UV-REGRESSION none: first bake". Proposal, not built: on a first bake hold when wrapping is above 10 or overlapping above 250. That would hold FR-Nemphis-V5 (wrapping 18) and FR-MeltDownpdv2019mai24 (overlapping 279); FR-Chill_V2 (wrapping 99) is a rebake and is judged by the existing reference compare. Whether overlap that size is visible in a lightmap was not checked.

### Regression set

`python3 tools/batch59/regress/run_regress.py` (level A, offline, about 6 seconds on the Mac): 16 existing test scripts and 13 cases cut from real dumps (fixtures in `tools/batch59/regress/fixtures`). Cases: Lucalis stairs (the `ready_record.py` stair gate), Loh-IV author kill height, Ashes01 and MiddlePoint without one, Aquarium volumes (blocking-volume samples from a cut of the real dump), Aycombohon Blueprint lifts, City landscape, Heist+ name, Coastal no save without change (source pattern), folders that differ in case, no-BSP step with FR-Platforms, volume properties, install hook, level B guard. `install_legs.sh` refuses a commit unless level A passed for it (stamp in `~/.cache/ut4-regress`, else it runs the set on `git archive` of that commit); `REGRESS_OVERRIDE="<reason>"` installs anyway and is logged in `override.log` and in `install.log`.
Not in the set: `test_kconvex*.py` and `test_smbuild.py` (need `unreal`); `test_score_note.sh`, `tools/batch59/test_check_claims.sh`, `tools/batch59/test_reconvert_map.sh` fail on the Mac, I did not look into why.
Level B (`tools/batch59/regress/level_b.sh <work dir> <Map> [volumes|nosave|nobsp|collision]`): editor legs on a scratch copy `/Game/RecoveredMaps/_Regress/<Map>_rg`, writes nothing live. Written, **not run**. The coordinator starts it; the editor legs `collision_qa.py`, `patch_nofloor.py` and `rebuild_volumes.py` changed here have only been run against a fake `unreal` or as pure functions.

### Live state of the hosts at tip c81ba83 (hash compare of every `*.py`/`*.sh` in each work dir; clone-run files in each clone)

The earlier findings 1 to 3 (floor/objective check, `ue_compat`, snap) are installed. Files still different from tip: host-a and host-b: batch59_check.sh, buildwarn_lines.sh, bv_tops.py, collision_qa.py, convert_map.sh, extract_batch.sh, mapsrc_batch.py, mapsrc_compare.py, patch_nofloor.py, publish_ready.sh, qa_findings.py, rebake.sh, rebuild_volumes.py, viewpoints.py. host-d: batch59_check.sh, bv_tops.py, extract_batch.sh, mapsrc_batch.py, mapsrc_compare.py, publish_ready.sh, viewpoints.py. Clones: `build_from_mapsrc.sh`, `stage_handoff.sh`, `ready_record.py` equal tip on host-a and host-b (host-d `ready_record.py` differs, `map_aliases.json` absent); `mapsrc.py`, `batch59_worker.sh`, `batch59_worker_remote.sh` differ from tip on all three. "Differs from tip" includes files newer than the tip as well as older.

### Not verified

- Every client-run proof in the evidence table below is taken from this HANDOFF; I re-ran none.
- The editor behaviour of lift columns, source_floor classification with real mesh bounds, and `VOLUME-PROPS-CHECK` (property names `entry_pain`, `damage_per_sec`, class setting through `load_class`).
- The cook flag and the no-BSP step in a real run; the three Mac-red test scripts; whether overlapping UVs of 100+ are visible.
- The root cause of the ChocolateFactory pain volume by a client run.

### Evidence table as read on 2026-12-25 morning (tip a514f2c; the "live state" cells are from that time)

Verdict key: CLOSED, OPEN (reason), or UNKNOWN. "Carrying" counts come from the host-a census.

| class | root cause | fix in a normal build (call site) | guard and whether FAIL blocks | proof | carrying | live state (content) |
|---|---|---|---|---|---|---|
| **1 Stair rule, lost floors** | `rebuild_bsp_textured` dropped floor-like BSP polys inside boxes of meshes named stair, ramp or step | 9b0f43d: drop off by default (`rebuild_bsp_textured.py:167`). Leg 8 at `convert_map.sh:282` | `ready_record.py:151,169` `stair_gate` reads `<Map>_bsptex.txt` `STAIR-DECONFLICT slices=N drop=False` (written `:182`). Blocks (pending), also vs `--from-checker`. Exemption `stair_ok.tsv` (15 lines). Only recognises old-rule paks. No line fails when a new build loses BSP polys (`bsp_tri_loss.py` is offline, not called) | D-Day-v3 `f3-dd1`, Ashes01 `c5e-ash2` (HANDOFF client drops; not re-run by me) | 38 records have old-rule builds: 3 ready via `stair_ok` (Aquarium, Grim sha-bound, Megapheus `*`), 31 pending, 4 failed | `rebuild_bsp_textured` =tip n3/n2/nt (n3 installed 16:16Z). Gate: host-a clone only (see finding 5). **CLOSED**; guard only covers old paks |
| **2 Landscape root scale/parent, second Landscape actor** | One root from the dumper json for all components: class-default scale 128,128,256 lost, rotation dropped, several Landscape actors put under the first root, an actor named `Terrain` | 2fea33b `import_landscape.py` + `landscape_xform.py` (reads the level dump); b013e27 `xform_chain`. `convert_map.sh:354`, only when the dump has components | `LANDSCAPE-CHECK OK/FAIL/INFO` (`import_landscape.py:84-88`) goes to `_land.txt`, then `qa_findings.py:82`, then buildwarn. Blocks via pending. FAIL does not stop the leg | `FR-City_land.txt` on host-a: `OK actors=1 comps=12 transform=per actor` (03:15Z). Double_Loh (actors=2, comps=66) is HANDOFF only; host-a's `_land.txt` for that map is the old 12-24 one | 14 records built before the check: AlphainSpain, Canyon_MMT, Decimatus, Diofra, DormantCoast, Double_Loh_Heaven, Fallen-v13/v14, Horus_WIP03, Invictus, LostMemories, Mars(failed), Loh-IV(ready), NecrisLohBeta(ready). Which have a variant: not verified (`landscape_scan.py` not run) | =tip n3/n2/nt (installed 11:57Z). **CLOSED** for new builds; the 14 need a re-convert |
| **3 Kill height** (author value ignored; no author value) | Old `auto_killz` ignored the source `KillZ`, or did not see BSP floors and author path nodes (players died on normal floor) | d7379a2: source wins, else 120 below the lowest of actors, author path nodes, BSP floors, liquid. `killz_rule.py`, `auto_killz.py`; `convert_map.sh:447` | `KILLZ-CHECK OK/FAIL` (`killz_rule.py` `check`, `auto_killz.py:85`) in `_killz.txt`. **Not in buildwarn.** Blocks only through `ready_record.py:192,209` `killz_gate` (pending, also vs `--from-checker`), and only when origin == mapsrc. Exemption `killz_ok.tsv` (40 lines, by sha). The convert only prints WARN at `:448` | Loh-IV: `OK/source`, author -1500, 0 of 1337 nodes below (repair). Ashes01, MiddlePoint `OK/floor`. 9 records have an OK line | 93 records have a `_killz.txt` with no check line. **37 of 39 ready records are ready only through `killz_ok.tsv`** ("swept by data"). Author-value-unknown maps from HANDOFF (City, CanyonWIP4, ...): not read | `killz_rule`, `auto_killz`, `reconvert_map` =tip n3/n2/nt (installed 19:37Z) (host-d log shows another hash, content =tip). **CLOSED**. A found-source origin skips gate and leg |
| **4 Dead volumes** | T3D import creates volumes without a body | 5282295 `rebuild_volumes.py` + ed6848e: `rebake.sh:145-151` (runs after any faithful restore, `:120`; default steps include `lights`) | (a) `VOLUME-BODIES FAIL` into rebake status, then buildwarn, blocks. (b) `ready_record.py:175` `volume_gate`: needs `_rebuildvols.txt` OK/INFO newer than pak; blocks (origin mapsrc); `volumes_ok.tsv` 22 lines. (c) `VOLUME-CLIENT FAIL` (`batch59_check.sh:282-289`), blocks, live in both loops. (d) BV-DROP: not live. Probe measures only BlockingVolume tops, and only body existence | host-a `verify59-n3/voltest`: real FAIL on published Aquarium (37/37 dead), PASS on Ashes01 (72, 0 dead) | 50 records have no volume step, 3 have FAIL (City, LostMemories, Morbias_Gothic), 61 OK/INFO. 19 ready records are ready only via `volumes_ok.tsv` | `rebuild_volumes`, `rebake` (94fdfa9 has 1b) =tip/live n3/n2/nt, `volume_client` =tip in both checker dirs. **CLOSED** (BV-DROP dead code) |
| **5 Blueprint actors** | Map-local BP classes cannot be loaded by `faithful_restore`, so actors vanish; built ones came out incomplete: a stock-parented class lost its own mesh / light / effect, a skeletal mesh and a point or spot light were never built, the lights leg spawned a Blueprint's spot light at its RELATIVE location (near the world origin) | 5eed03b `restore_bp_actors`, `xform_chain`, `bp_templates`, `audit_census`. `convert_map.sh:495` (12.9); `rebake.sh:124-127`. Class-wide fixes (agent/classes 2026-12-25 evening): `bp_templates.actor_t3d` adds `PointLightComponent` / `SpotLightComponent` of a Blueprint at the source attach chain (Movable, unitless, no shadows; a stock twin's own light is only moved), flags `stock_inherited` components (override of a stock parent's component: its relative transform is in no dump, so the verifier no longer compares it: the "max_offset=200" of BP_RallyPointPH was this, not a wrong place), names every dropped asset (`ASSET-MISSING`); `lights_fix.py` no longer spawns a stand-alone SpotLight for a component of a Blueprint-owned actor; `bp_ignore.py` = named list of classes that do nothing in a match (Screenshots_C, ScreenshotController_C, ScreenshotController_BO_C, MapScaler_C = authoring; MontageTrigger_C = cosmetic), not counted as short, filed by `audit_census` as editor-only / low known gap | `BP-ACTOR-CHECK FAIL n class(es) short: <class xN, ...>` (last line of `_bpactors.txt`; matches `BUILDWARN_RE`, so it reaches buildwarn where the status is collected) plus `BP-ACTOR SHORT ... meshes=g/e lights=g/e assets_missing=<comp.Property>`. Before: `BP-ACTOR` lines were info; `self_audit` HARD "UNHANDLED actor class" then `audit_hard.py` (`batch59_check.sh:244`) gave pending; per-finding accept in `claims/accepthard` | Poundhouse01 (host-b): RallyPointPH x8 pad mesh set, fire effect `P_PH_rallyfire` missing (no particle importer), WindyLightBP x12 lamp mesh missing (skeletal mesh, no geometry in the bundle: the dumper writes `meshes/*.json` for static meshes only), their 12 spot lights now built; Oudegracht shark classes: gameplay, graph not in the dump (see below) | Maps whose lights leg put Blueprint-owned spot lights at the wrong place (88 lights): Aycombohon 2, CanyonWIP4 1, Canyon_MMT 1, Chill_V2 12, Cliffhanger 2, Diofra 20, LavaGiant 4, Mall 27, MeltNite 1, Nova_WIP2 3, Poundhouse01 14, U-Party 1: need a re-convert (or a delete of the `RESTORED_<actor>` spots). 5 classes with a SkeletalMeshComponent are placed in 5 maps (Cliffhanger character_spline, FudgeFactory TheSmor, Lifted01 RallyPointLifted x7 + RobotArm02, Poundhouse01 WindyLightBP x12) | `bp_templates`, `restore_bp_actors`, `lights_fix`, `audit_census`, `bp_ignore` (new) = tip once installed; not run in the editor by the author (pure-python part tested, level A `test_bp_classes.py`). **OPEN**: skeletal mesh geometry (dumper), particle systems, the Oudegracht shark |
| **6 Objectives at fallback places** | Fallback or second pair at other coordinates (24 maps). Live `snap` leg raises bases 9-28 uu (false "buried") | Flag Run: `fix_blitz_bases.py` (source by class, no fallback; 81b95c1, 9a79af0), `convert_map.sh:264`, FR/Blitz names only. CTF/DM: no such leg | FR: no `done` means FATAL exit 6 (`:265`), record failed (blocks). The rebake re-check (`rebake.sh:348-361`) is only in tip; live has none. CTF `objective_check.py` absent. G1-G3 report-only | Aquarium, andAction (HANDOFF). Census `objchk` is `-` on all 114 | The "16 maps with objectives at fallback" list: not verified | `fix_blitz_bases`, `blitz_objectives` =tip. `snap_gameplay_actors` cab6e09 (n3/n2/nt). `rebake` 94fdfa9. `objective_check.py`, `gametypes.py` absent. **OPEN**: FR has a hard stop but `snap` can undo it; CTF has no guard |
| **7 Lift stops read as missing floor** | Oracle points (`JumpStart`/`JumpEnd`) on a parked lift's top read "no floor" | Partial, old: `collision_qa.py:55-86,467` and `patch_nofloor.py:45` skip lift columns, but only for classes matching `Generic_?Lift\|UTLiftAuto\|UTLift\|Elevator` with the lift-destination properties. No commit for map-local BP lifts | `FLOORNODE-CHECK FAIL` blocks via buildwarn; per-map `claims/acceptfloornodes` | FR-Nexus_WIP1 "node without floor is a lift", ready by acceptance (HANDOFF). Lift class not checked by me | Not countable (mixed into row 8's 14) | `collision_qa`, `patch_nofloor` =tip. **OPEN**: class fix missing, per-map acceptance only |
| **8 Author path nodes without floor** | Lost floors (stairs, landscape, BP actors, bodies) and blind traces | `patch_nofloor` report-only by default (d97f89b, `convert_map.sh:560`); `qa_findings.py` | `FLOORNODE-CHECK FAIL n of N` and `HOLEPATCH-CHECK FAIL` into buildwarn, blocks; `acceptfloornodes` override. QA is soft in workers (`MAPPORT_COLLISION_SOFT=1`). **Flush no-op (finding 2)**; `FLOOR-CHECK` not live | FR-City, CanyonWIP4, Double_Loh floor proofs (HANDOFF, agent runs) | 14 pending: CYA, Canyon_MMT, City, DormantCoast, Fallen-v13/v14, Garden, Hill, Horus_WIP03, MeltDown_wip2, MeltDownpdv, MeltNite, Nova_WIP2, Ruination-Beta002 | Legs =tip. `ue_compat` d1416c0 (no flush). **OPEN**: flush not live, floor guard not installed |
| **9 Hull collision / `force_collision` copies** | `force_collision` rewrote 89 stock meshes in place; the client reads stock from the base pak so tree edits never arrive | 0f5cd87 copy mode (`force_collision.py`, `collfix.py`; `convert_map.sh:309`, `:340`). ae0222e `hull_geom` in `rebuild_bv_from_hulls` (`:207`). Rebake collision-copy step (dec4a23) is tip only | `tree_guard.py` loop writes an ALERT file only (not in buildwarn). **`BVHULL-CHECK FAIL` (`rebuild_bv_from_hulls.py:126`) goes to `_bvh.txt`; `convert_map.sh:208` needs only "done": reaches nothing.** `collision_qa` CLIENT-PASSTHROUGH is hard but workers set soft | Not shown | Not countable | `force_collision`, `collfix`, `collision_localize` 0f5cd87 (live for new builds). `rebuild_bv_from_hulls`, `hull_geom` =tip. **OPEN**: guard is report-only |
| **10 Zero-radius lights** | `Power()` is NaN at radius 0, so Lightmass crashes and the editor waits for ever | ae0222e: `rebake_prep.py:84`, `lights_fix.py:145`; `rebake.sh:174-176` (prep is a default step); d91a106 `bake_watchdog.sh` | `LIGHT-CHECK FAIL` into rebake status, then buildwarn, blocks. Watchdog gives `BAKE-CHECK FAIL bake stopped by the watchdog` (`rebake.sh:241`), blocks | FR-MeltDown_wip2 baked in 254 s (HANDOFF). Census: 26 records `LIGHT-CHECK OK` | MeltDown2025a (failed), MeltDown_wip2, MeltDownpdv, MeltNite, Meltup (held until bake and check pass). 84 older records have no line | `rebake_prep`, `lights_fix`, `bake_watchdog` =tip; `rebake` 94fdfa9 includes both. **CLOSED** |
| **11 "+" and unsafe names** | `ResavePackages` and `Cook` split `-MAP=` at "+"; FR-Heist+ overwrote stock FR-Heist | 94fdfa9 (`rebake.sh`): `-PACKAGE=` / `-PackageListFile=` for "+" (`:230`, `:384`); names outside `[A-Za-z0-9_.+-]` exit 2 (`:17-20`) | Name: FATAL, record failed (blocks). Resaved another package: `BAKE-CHECK FAIL` (`:240`), blocks. The name check runs only in `rebake.sh`, after the 25-45 min convert | Heist+ proof: queued, **not run** (record failed convert_rc=11 at leg 11) | FR-Heist+. Names with `__utccN` aliases are safe | `rebake` 94fdfa9 on n3/n2/nt. **OPEN**: no early refusal, no real-build proof, game download path untested (HANDOFF order 1) |
| **12 Crash on maps without BSP** | The BSP leg FATALed on an empty level model | c90a678 (`rebuild_bsp_textured.py:94` `BSP-NONE`); `convert_map.sh:282` | None needed. `BSP-PROBE NA` passes silently (`rebake.sh:289`) | Not proven on the three failed maps. `FR-Platforms_bsptex.txt` has `BSP-NONE ... done` but was written 14:38Z, before the 16:27Z install | MoonPatrol, Kingscoast01, Flux_UT4: failed, last status FATAL (09:47Z, 08:02Z, 20:57Z the day before), re-convert queued, not built | =tip n3/n2/nt. Fix live, **proof missing** |
| **13 Lightmap UVs** | Author UV channels lost; wrapping and overlapping UVs | cd3eb9f / f983157: `mesh_uv_restore.py` (`rebake.sh:168-173`), `uv_match.py`; `PREP-CHECK` for zero normals | `BAKE-CHECK FAIL UV-REGRESSION` only against a previous bake. A first bake writes the reference and prints "none: first bake" (`rebake.sh:264`). `UV-WARNINGS` is info. `PREP-CHECK FAIL` blocks | Not shown | Not countable | `mesh_uv_restore`, `uv_match`, `uvwarn_check` =tip. **OPEN**: no absolute guard on a new map's first bake |
| **14 Dark or unbuilt lighting** | Bake or scene problems; authored darkness | Calibration, importance volume, exposure pin (rebake prep); no code fix | Checker: unbuilt must be 0 or failed (`acceptunbuilt`), dark rule gives pending (`acceptdark`). `LIGHTING FAILED` gives a failed record. Blocks | DM-Deadfall calibration (HANDOFF) | 28 pending "too dark" (Library, Oudegracht, Cheops, Diesel, ...), 5 default material (Decimatus, Lifted01, LostMemories, Oudegracht, Ozone) | Checker =tip in both dirs. **CLOSED** (guard blocks) |
| **15 Levels saved without need** | A leg saved an unchanged level, so the repair "level equals hand-off" check broke (FR-Coastal) | 9a79af0 (`fix_blitz_bases.py`: save only when `CHANGED`) | Normal build: none. Repair only: `cmp` vs hand-off (c9ee5f8), `builtdata_same.py` (2757b25). `needsbake` covers only lights/volumes/prep | Coastal 20:50Z RECONVERT OK | Unconditional savers still: `auto_killz` (intended), `force_collision` non-copy path (`:295`), `build_navmesh`, `faithful_restore`, `nav_editor_build` | `fix_blitz_bases` =tip. Fix live, no normal-build guard |
| **16 Bots at locked team doors** | Bots path through the locked door; `UUTReachSpec_Team::CostFor` ignores the lock; rooms hold no usable weapon (inferred) | None; HANDOFF closes it as game behaviour | Bot-match verdict is report-only (finding 7) | Human test Megapheus `stk-att3` (HANDOFF) | Megapheus-v01, HornWood04, Fallen-v14, City, FaceClassic-v04 sometimes | n/a. **OPEN**: no converter fix; whether CTF/DM have team doors not checked |
| **17 Pickups inside walls** | D-Day `MinigunAmmoPickup_119` is 74 uu inside BSP in the original: the author's | No converter commit | `floor_check` pickup rule is report-only (263b723) and not installed | HANDOFF only | Unknown | `floor_check.py` absent n3/n2/nt. **OPEN**: no guard |
| **18 Invisible HolePatch colliders** | `patch_nofloor` silently put 500x500 cubes over missing ground, even 308 uu above the node | d97f89b: report-only; `MAPPORT_HOLEPATCH=1` old, `=remove` deletes. `convert_map.sh:560` | `HOLEPATCH-CHECK FAIL k` via `qa_findings`, blocks; `acceptfloornodes`. A rebake keeps old patches; only a re-convert removes them | Not shown | 18 pending: AlphainSpain, CYA, Canyon_MMT, Cheops, Diesel, DormantCoast, Emberstorm, Fallen-v13/v14, Foundry-WIP6, Garden, Gardens01-03, Hill, HornWood04, Horus_WIP03, Kargo-V2 | `patch_nofloor`, `qa_findings`, `buildwarn_lines` =tip (installed 09:15Z). **CLOSED** for new builds; 18 need a re-convert |
| **19 Pain/water volumes that do no damage** (ChocolateFactory `UTPainVolume_2`) | Not proven. Evidence on host-a: `FR-ChocolateFactory_volrec.txt` shows the three pain volumes were built by `reconstruct_volumes.py` as "brush-fallback UTPainVolume", and no volume step ran (`_rebuildvols.txt` absent). The dump has `DamagePerSec 75, bEntryPain True` for `_2`. `reconstruct_volumes.py:302` copies only `DamagePerSec` | The dead-volume fix (row 4) would give it a body; the properties (`bEntryPain`, `DamageType`) are not checked | **No guard measures damage.** `VOLUME-CLIENT` and `VOLUME-BODIES` test body existence only | No client run on a rebuilt ChocolateFactory | ChocolateFactory (pending). Others not checked | n/a. **OPEN** |
| **20 Death fans (`BP_DeathFan`), author hazards read as faults** | Not found in any HANDOFF line or code. `FR-MiddlePoint_gameplay.txt` spawns two `BP_DeathFan_Toggleable` (stock class). `FR-MiddlePoint_cqa.txt` lists `GRID-OFFENDER BP_DeathFan_Toggleable_C_1 cells=41211` | None | `GRID-FAIL` lines are not in `qa_findings` (no hold). Whether other guards misread the fan: not checked | None | MiddlePoint (and any map with it) | n/a. **UNKNOWN** |
| **21 Same-short-name materials in the dumper** | `dumper/Program.cs` wrote `materials/<mat.Name>.json` (meshes and textures the same) and the manifest `file` was identical for two paths: the later one won | dd5cb31 in the dumper: `<Name>__<8 hex of sha1(package)>` for every further one, the manifest `file` says which | `dumper_names_check.py` (see "5th shift, 21:20Z") | HANDOFF: 119 of 1,110 extracts had a clash; sweep of 124 FR and 1,107 UTCC maps | Extracts on host-c (not touched): re-extract the clashing maps with the fixed dumper | dumper dd5cb31. **CLOSED**; maps extracted before it still carry the lost files until re-extracted |
| **22 Case-only file names** | `Red.json` and `RED.json` are one file on Mac/Windows | 1a47c37 (`mapsrc.py` export, `case_free`) | None beyond the export's own verify | Sweep of 1,107 + 291 exports: 3 maps (CTF-Bridge_A, DM-170385-V1, U1-01-VortexRikers), renamed on host-c (HANDOFF) | Those 3, fixed | Clones c01e81a (lack 1a47c37); export runs on host-c, **not checked**. Fix exists, unverified live |
| **23 First-actor drop** | T3D import lost the first actor (6c5279f) | In `faithful_restore` | `ACTOR-CHECK FAIL` and `T3D-IMPORT FAIL` into rebake status, then buildwarn, blocks | HANDOFF | 1 pending with `ACTOR-CHECK FAIL` | `faithful_restore` =tip. **CLOSED** |
| **24 Dead nav** | Nav build was not the last save | 652655c / 4ae640f in live `rebake.sh` | `NAV-CHECK FAIL` into buildwarn, blocks | Face II `NAV-CHECK OK 38/38` (HANDOFF) | 3 pending: CWLv9d, LostMemories, Pits | `nav_probe` c0dd767 (lacks the diagnostics-only 2d7e8e7); `rebake` includes 4ae640f. **CLOSED** |
| **25 Landscape without material slots** | A mesh built from a mesh description has a section but no material slot until `static_materials` is set; `set_material()` on it does nothing, the terrain draws as the grey-blue default checkerboard (published FR-Invictus-Beta009W; FR-MoonPatrol before the repair) | `import_landscape.py` binds real slots; `REPAIR_ONLY=slots` (`import_landscape.py` `MAPPORT_LAND_SLOTS_ONLY=1`, then closure, cook, pak) for built maps | `SLOT-CHECK FAIL` (floor_check.py; `COLLISION_Landscape*` on the grid material) into buildwarn via qa_findings, blocks | FR-Scrapyard (pak +1,189 bytes: only the missing `MI_` material instance added) and FR-MoonPatrol (pak +5.6 MB: `ML_..._Base` and the normal map were only missing because no slot referenced them; pictures: gravel instead of the checkerboard); `BUILTDATA SAME` both | published Invictus, Scrapyard, Diofra, Loh-IV, Morphine-Beta006 built before the fix; unpublished list in the queue notes | regress `landscape_material_slots` |
| **26 Trigger doors that never open** | A door that a Matinee moves out of a doorway on a trigger volume is cooked as mesh + MatineeActor + TriggerVolume + a level blueprint that links them; the blueprint is not restored, so the door stays closed for good (FR-Flux_UT4: 4 doorways) | `tools/levelscript` (CUE4Parse ReadScriptData) -> `level_funcs.json` -> `lvl_triggers.py` (what each overlap event does and whether anything restricts who / when: only Play / Reverse / Delay / sound counts as unconditional) -> `door_plan.py` (single StaticMeshActor, collision, Movable, door-named, one move track, no second event or matinee on it, trigger volume class) -> `open_trigger_doors.py` places the door at its open end key; `convert_map.sh` step 12.10 when `<Map>-lvlevents.json` exists; `REPAIR_ONLY=doors` for built maps | `DOORS-CHECK FAIL` (door not at its source pose, not Movable, or the capsule sweep through the doorway still hits something) into buildwarn via qa_findings; `DOORS-FINDING` lines name every trigger-moved part left alone (lifts, hatches, hazards, toggling or conditional doors); release note: "n doors stand open instead of moving" with positions | Flux_UT4 editor leg: 4 doors moved, saved, level light untouched (Movable); regress `trigger_doors_proof`. NOT proven by a walk or a picture: the doors' `_N` meshes were not in any content tree reachable on 2026-12-26 | read over all 570 sources: 65 matinees in 32 maps; 17 started by a level-blueprint event in 6 maps (Flux_UT4 4 doors; Morbias_Gothic 1 toggling door + 1 hatch/plug; BollWerK 2 lifts + 2 decoration; HolyOak 2 bells (damage); CanyonWIP4 1 floor hatch; U-Party 2 lifts/plates + 1 door-named decoration); 48 not event-started (24 camera/cinematic, 22 loops/autoplay, 2 started by Blueprint buttons the reader cannot follow) | regress `trigger_doors_proof` Toggle pairs (an opener from the placed pose plus a closer back to it, each started by its own unconditional Play-only overlap; FR-Morbias_Gothic WoodenDoor_Mesh5) are parked open too, the closer is a note. |
| **27 Blueprint StaticMeshActors without a mesh** | `BP_Rotate_Mesh_C` (stock Blueprint, native parent StaticMeshActor) carries its mesh only on the instance; the mesh legs skip it, so the actor is placed without a mesh (FR-Flux_UT4 14 fans, published FR-FaceClassic-v04 6 distant rocks (IgnoreOnlyPawn, cosmetic), FR-Canyon_MMT 3) | `bp_mesh_bind.py` called at the end of faithful_restore phase 2; `fix_bp_static_meshes.py` + `REPAIR_ONLY=doors` for built maps | `FAIL-COMP-NOMESH` of verify_visible now reaches buildwarn as `COMP-MESH-CHECK FAIL n ...` (qa_findings.py; cleared by a newer `BPMESH-CHECK OK`), blocks | Flux_UT4 editor leg: 14 of 14 bound with material overrides, saved | published FR-FaceClassic-v04 affected (cosmetic); unpublished Flux_UT4, Canyon_MMT, FudgeFactory (17 plain StaticMeshActors, different cause) | regress `bp_static_mesh_bind` |
| **28 Post-process volumes lost or overwritten** | The old `lights_fix.py` kept only the first unbound volume, deleted the rest and spawned one unbound `PPV_Restored`; `restore_sky.py` then wrote our own exposure over it. Bounded volumes, priority, blend and most overridden settings (IndirectLightingIntensity, colour grade, AO, AutoExposure) were dropped on that path. The rebake path re-imports the source volumes through the T3D, but nothing checked them (Serenity built level: MotionBlurAmount 0.5 instead of 0, AutoExposureMethod and FilmGrainIntensity of PostProcessVolume_4 missing) | `restore_ppv.py` leg in `rebake.sh` [1b/7] (check, respawn from the dump on FAIL, reload, check again); `restore_sky.py` pins exposure only on `PPV_Restored`; `lights_fix.py` gives the synthetic volume priority -1000 | `PPV-CHECK OK/FAIL` (count, bounds, priority, blend, enabled, every overridden setting against the source with 4.15 defaults) and `PPV-SETTINGS-NO-COUNTERPART` (settings with no 5.9 name) into buildwarn; FAIL is a buildwarn line, it does not block | `test_ppv_fidelity.py` (25 checks) and regress case `ppv_serenity_volumes`: old behaviour FAIL, restored OK | sweep: `tools/batch59/ppv_sweep.py` (322 of 570 sources lose something on the old path) | Serenity darkness is NOT caused by the volumes (client luma test: author exposure and indirect values change the red start only from 0.1 to 0.4 of 255). The editor leg ran in check mode on a scratch copy of Serenity; the respawn mode has not run in an editor. **OPEN until a rebuilt map shows PPV-CHECK OK** |
| **29 Light values of stock Blueprint actors lost** (FR-Serenity_UT4: 22 BP_WallTorch with the author's Intensity 3000-15000 and AttenuationRadius 800-3500 were built with the class default 5500 / 375, so no torch reached the rooms) | `import_gameplay.py` spawns a stock Blueprint with its actor-level properties only ("component refs skipped"); the per-instance values of the Blueprint's own light component are separate dump exports and were never applied. Not in the T3D either | `bp_light_values.py` (written from the dump: only keys NOT in the component's UCSModifiedProperties, i.e. what the author set, never what the construction script writes, e.g. a team colour), called by `import_gameplay.py` on spawn and by the leg `restore_bp_light_values.py` (rebake [1b/7], after the volumes leg): write, `rerun_construction_scripts`, and if the script put a value back, carry the lamp by a stand-alone `BPVAL_<actor>_<component>` light and make the component dark (that fallback never triggered in the Serenity proof) | `BP-LIGHT-VALUES-CHECK OK/FAIL actors= lights= differ=` into buildwarn (FAIL does not block); mode check never saves | `test_bp_light_values.py` (11 checks, old behaviour = class defaults is reported different, applied = equal, script-owned colour and radius untouched) and the editor proof on a scratch copy of FR-Serenity_UT4: before differ=101, after save and a reload in a NEW editor process differ=0 for every Blueprint lamp, second run changes nothing | sources: 77 of 896 maps, 1209 lamps (scan2.json); public: FR-Pits 28, FR-Fort5 9, FR-Aycombohon 6, FR-Scrapyard 4; FR-LostTree_Test and FR-Schwanstein have none | needs a RE-BAKE of every carrying map (the light is baked). Values in the cooked level and the picture are NOT yet verified. **OPEN until the Serenity rebuild picture** |
| **30 Lights of map-local Blueprint actors that were already in the map** (FR-Poundhouse01: 12 WindyLightBP lamp spots, 8 rally pad DynamicLights, 2 lighthouse_beam spots: `BP-ACTOR SHORT ... lights=0/N`) | `restore_bp_actors.py` builds only actors that are not in the map; an earlier leg had placed these as a plain Actor, a stock twin and a StaticMeshActor, so the Blueprint's own light components (and the T3D that would add them) were never created | `bp_light_create.py`: every source light component without a live light within 5 uu (or a `BPLIGHT_<actor>_<component>` actor) is created as the stand-alone Movable unitless no-shadow light at the SOURCE world transform with class template + instance values (the same actor `repair_bp_lights.py` places, which now calls the same function: no doubling); counted as the actor's light in the check. Skeletal meshes, their anim classes and particle systems that no leg imports (no geometry in the bundle) are a NAMED gap (`BP-ACTOR-GAP <class> xN <component>.<Property> <asset>`, record `gaps`), no longer a SHORT class; a missing static mesh still fails | `LIGHT-CREATED <actor>.<component> ...`, `lights created: N`, `BP-ACTOR-GAP ...`, `BP-ACTOR-CHECK OK ... (known gaps, named in BP-ACTOR-GAP: n)` | `test_bp_light_create.py` (18 checks on the real Poundhouse dump cut: position, template values, present-by-position / by label, no second light, wiring); level A 100 of 100. NOT run in the editor yet | node-3 work dir, FR maps with a `_bpactors.txt` (65): only Poundhouse01 has source lights missing (22), none public; 11 other maps are SHORT for other reasons (7 of them named gaps only after this change in part). The rally pad light is created at the class template Intensity 0 (the graph raises it: GlowIntensity 100), so the pad glow and the fire particle are still missing: a known gap | needs a full rebuild of FR-Poundhouse01 and the editor proof. **OPEN until the proof**
| **31 Any author light differing in the finished level** | Catch-all for classes 29 and the old lights step: a light of the source with another intensity, radius, colour or Movable (= unbaked) in the level | `light_values_check.py` (check only, never saves; matches by name, else by position within 5 uu, prints the level's sha256 prefix) | `LIGHT-VALUES-CHECK OK/FAIL lights= matched= differ= dynamic= missing= power_src= power_built=` (power = sum of Intensity x Radius^2) into buildwarn, rebake [1b/7] after the Blueprint lamp leg | `test_bp_light_values.py` wiring checks; editor run on the DELIVERED levels of FR-Serenity_UT4 (28 of 28), FR-LostTree_Test (13 of 13), FR-Schwanstein (12 of 12), FR-Villa (12 of 12), FR-Rooftops (11 of 11): all OK. It has not yet been shown to FAIL on a bad level | | the sweep over all delivered levels is not done. **OPEN** |


### Collision copy step (FCOLL copy-only): who needs it, and the proof plan (agent/classes, 2026-12-25 evening)

Evidence: `<Map>-collision-modified.txt` (the meshes the old in-place mode flagged: stock meshes without simple collision), placements from each `<Map>-actors.json` (world transform through the attach chain), reach = a path node whose floor (z - 10) is within 40 uu of the mesh origin height and within 300 uu in xy. A proxy: nodes are author path nodes, not every walkable spot.
In-place maps with stock meshes and no copy (15, not 17: City now has 7 copies, Fallen-v14's list is empty; ChurchAttackA3 is already migrated, 3 copies): host-b CWLv9d 15 meshes, CYA 1, Crescendo 6, Decimatus-Beta005W 1, Diesel 3, DormantCoast 2, Downtown-v01 4, Emberstorm 10, EternalCave-V5 8, FFwip7 1, Fallen-v13 1, Fortress-V5 3; host-a District-CUP 1, Foundry-WIP6 2, Gardens02 1.
Placements at a node's floor: CWLv9d 64 (moss, grass, castle trim, boards), Crescendo 26 (Debris01 10, Debris_Wall01 2, arch 2, ivy 12), DormantCoast 10 (SmallStoneBox2 7, Tallwoodenbox 3), EternalCave-V5 6 (plants, floor tiles), ChurchAttackA3 4 (candles; its barrels are not at a node floor), FFwip7 4 (railing caps), Diesel 1 (tank), Foundry-WIP6 1 (railing); none: CYA, Decimatus, District-CUP, Downtown-v01, Emberstorm, Fallen-v13, Fortress-V5, Gardens02. A player notices: the boxes (DormantCoast), the Crescendo debris, the Diesel tank, railings; not grass, ivy, moss, candles, torches.
The step changes nothing while the tree file still carries the in-place flag (every current pak was cooked that way and has collision). It matters only once the tree file is restored and the map is rebaked: then the stock mesh ships without simple collision. So the old pak with no collision does not exist yet: the proof needs a control build after the restore with `MAPPORT_FCOLL_REBAKE=0` and a second with the copies.
Proof map: FR-DormantCoast (host-b; 2 meshes used by no other map; 10 solid boxes at path-node floors; pending). Specs `tools/batch59/regress/fcoll/FR-DormantCoast-box1.json` / `-box2.json` (volrisk format, one box each because vr.sh limits the command list to 14000 characters: 12.5 k each), judge `tools/batch59/regress/fcoll/fcoll_walk_judge.py <spec> <digest without step> <digest with step>`, level A test `test_fcoll_walk_judge.py`. Not run on a client.

## 5th shift, 21:20Z-21:55Z: triage of the finished maps, landscape colours, short names, level B

- **District-v5 and Loh-IV (published) are fine.** Every start, both bases and the armour floors hold a pawn; the single "death" on each was a lost log line /
  a respawn and did not repeat (Loh-IV armour: 3 of 3 further drops hold). `walk_judge.py` now knows: a pawn whose movement component is still listed is alive;
  `BASE` = the other team's protected volume (health -875 at once); a walk that ends more than 300 uu lower `FELL` (dead volume at an edge).
  Drop points at objectives must be 140 uu above the actor: 40 uu above put FR-Aycombohon's pawn INTO the author's floor (z=40) and it fell through.
- **Landscape without the author's material:** `import_landscape.py` + `matcolor_landscape.py` (merge 723d064). Editor proof on scratch copies: FR-Canyon_MMT
  (layered -> `MA_Ground_Cracks`), FR-AlphainSpain (plain `Blank_concrete`); same triangles and bounds, flag set, every slot set. No client picture yet.
- **Short-name clash (new fault class, the dumper):** two packages of the same short name went to one file, the later one won. Fixed in the dumper (dd5cb31:
  `<Name>__<8 hex of sha1(package)>` for every further one, manifest `file` says which); guard `dumper_names_check.py`; sweep of 124 FR and 1,107 UTCC maps.
  FR maps where a placed object was wrong: U-Party (sphere mesh, Red), Serenity_UT4 (3), Horus_WIP03 (floor mesh, 23 placements), Avast (Crane_Tut, 165),
  Flux_UT4 (43), Mars (M_Basic_Wall, 163), Lifted01 (2 via placed meshes), Loh-IV (one decal). No effect: Aquarium, Quarry, Chopse, DormantCoast, CYA,
  Canyon_MMT, Platforms, MeltDownpdv, Chill_V2. New sources are live on host-a and host-b, the old ones in `mapsrc-old-20261225/`. FR-Mall is not re-dumped
  (its actor dump needs more than the 4 GB a dumper may use). UTCC: 111 maps with a loss are being re-dumped, CTF first.
- **level_b.sh changed live files (my fault):** saving the scratch level also re-saved `<Map>_BuiltData` of the live map: FR-Ruination-Beta002, FR-Canyon_MMT,
  FR-AlphainSpain, 21:22Z-21:39Z. No pak was built from them; all three restored, byte-identical to the hand-off. The repair guard found it. The script now keeps
  both live files aside and puts them back after every case and on exit; level A has a test with an editor that does exactly this.
- **host-d:** the health guard tripped at 21:09Z (memory pressure 5.78 % > 5 % with two builds) and ended; builds went on without it until 21:47Z. It is running
  again, limits unchanged, ONE build lane. FR-Meltup lost its `qa_gate.py` leg to the trip (stopped twice): its collision QA has to be repeated before release.
- Class legs (source_floor, lift_cols, volume_props, buildwarn, qa_findings, collision_qa, patch_nofloor, rebuild_volumes, rebake.sh, convert_map.sh) are
  installed on all three hosts at 723d064 / 35d6673, `batch59_check.sh` in both checker dirs.

### Blueprint actors that come out incomplete: evidence per class and sweep (agent/classes, 2026-12-25 evening)

Dumps read: `mapsrc-out/<Map>/bundle/other/*.json` (class dumps carry components, variables, function NAMES; no graph bytecode anywhere, checked for ScriptBytecode/BytecodeSize in all FR-Oudegracht and FR-Poundhouse01 dumps).
- **BP_RallyPointPH_C x8 (Poundhouse01)**: child of the stock BP_RallyPoint. Own components: SM_RallyPad (override record in the InheritableComponentHandler: mesh PH_RallyPoint, scale 0.8, no location), P_PH_rallyfire (particle system, relative z -259), DynamicLight (PointLight, intensity 0, driven by the graph), Decal. The T3D already wrote PH_RallyPoint onto the stock pad. `meshes=0/8, max_offset=200` was the verifier: the pad's stock relative location (about -200) is in no dump, so "source world" was the capsule origin and the live pad looked 200 uu off, which by rule counts the mesh as not built. Fixed: `stock_inherited` components are not compared. Still missing: the fire effect (`P_PH_rallyfire`, no particle importer: named `ASSET-MISSING`). GRID-HOVER at three pads: the pad's collision comes from the stock class; not touched here (no editor).
- **WindyLightBP_C x12 (Poundhouse01)**: plain Actor, root + SkeletalMeshComponent `bouncingstreetlight_skel` (animated, scale 1.5, offset 625) + SpotLightComponent (intensity 60, cone 35.8, radius 4520, offset 633/0/-121 from the root). Skeletal asset: not in the tree (`/Game/tidu/FR-Poundhouse/skeletalmesh` does not exist on host-b) and `bundle/other/...bouncingstreetlight_skel.json` has only Skeleton / LODInfo / PhysicsAsset references, no vertices (static meshes are `bundle/meshes/*.json`; the dumper does not write skeletal ones): no skeletal or static stand-in can be made from the data; needs the dumper to export SkeletalMesh geometry (CUE4Parse can). The 12 lamps stay without a pole until then. The light was the worse loss: lights_fix spawned `RESTORED_WindyLightBP*` spot lights from the component's relative location (633, 0, -121 for all twelve) instead of the lamps' places; `restore_bp_actors` now adds each spot at the source world position (e.g. lamp 5 at -1415 -6416 2604). Lights-off in the import: those spots were the only light of the lamps.
- **MontageTrigger_C x1 (Poundhouse01; Lifted01 has one too)**: box 40000x60000x2000 overlapping Pawn; graph names: cast to UTCharacter, GetAnimInstance, Montage_Play, SpawnSoundAttached. No damage, no state. Cosmetic: ignore list.
- **BP_SharkArea_C x6 + BP_Shark_C x6 (Oudegracht)**: SharkArea = SphereComponent radius 3000, Pawn overlap, begin/end overlap events, variables FoundCharacters, FoundASwimmer, Swimmer, Shark, WaterLevel -705, `CheckForFood`, calls IsSwimming. Shark = StaticMesh SHARK (scale 130) + Audio (JH_SharkApproach, falloff 3500), a ComponentHit event on the mesh that casts to UTCharacter, functions Roam / SetTarget / RemoveTarget / GetRandomLocation, variables RoamInterval 6, FollowSpeed 0.3, FollowFactor 0.5. SharkDMG_C is a UTDmgType_Crushed with "{Player2Name} was eaten by a shark" / "Thank you for supporting the local ecosystem!". So: the area tells its shark to follow a swimmer; the shark bites (kills) a character it hits. That is gameplay, not decoration: swimming is dangerous in the original. Built today: the 6 sharks as static meshes at their start places (6/6), the 6 areas not at all (logic only). Damage amount and whether a bite kills are in the graph bytecode, which no dump has: a pain volume "with the author's values" cannot be built from the data. Not on the ignore list; stays `BP-ACTOR-CHECK FAIL` for FR-Oudegracht until somebody decides (a faithful rebuild needs the bytecode from the pak, or a human reading the class in the editor).
- **Screenshots_C (NightCity), ScreenshotController_C (Garden, Pits), ScreenshotController_BO_C (Aquarium), MapScaler_C (CastleTest03)**: ignore list with the evidence in `bp_ignore.py`. The screenshot cyclers have a bool `Enabled` that the class default leaves false and no placed actor sets; MapScaler is an editor-time tool (no BeginPlay, LastScale 0.75). Inferred from names and defaults, not from bytecode.

Sweep, 124 FR maps (`mapsrc-out/*/bundle/other` class dumps against `mapsrc/map.json` placements; script and output in the report, `tools/batch59/bp_class_sweep.py <mapsrc-out dir>`, JSON on stdout): 57 maps place map-local Blueprint classes. Classes with a SkeletalMeshComponent that are placed: 5 (Cliffhanger character_spline x1, FudgeFactory TheSmor x1, Lifted01 BP_RallyPointLifted x7 and BP_RobotArm02 x1, Poundhouse01 WindyLightBP x12). Placed classes with Point/Spot light components: 28 classes in 16 maps. Maps whose class dump set carries a damage type: only Oudegracht (SharkDMG_C). Classes with a graph and a player cast and an overlap/hit event: 46 (map, class) pairs (button, door, boost pad, shield, barrel, mine, steam vent, shark ...); graph names with damage / kill / dmg words: Lifted01 ExplodingBarrel x22, U-Party BP_ExBarrel x4 + ExBarrel x2, FFwip7 BP_SteamVent x2, Platforms BP_SteamVent x3, Library BP_Lantern x34 (mostly name hits; not read class by class).

## 5th shift, 21:55Z-22:45Z 2026-12-25: Pick's order of work, where build time goes, boxes over lifts

- **Order for the remaining Blitz maps (Pick, 22:26Z).** Pass 1: a current conversion and a Linux cook for every map: maps without a pak first,
  then full rebuilds, then repairs; a failure is noted, the lane goes on, no second retry. Pass 2: headless tests by fixed rules
  (`batch59/headless.tsv` on host-a). Pass 3: client look, drops, reviews, only after pass 2. Then Windows and Mac cooks and the ready
  record. `/tmp/ord.py <queue> <first maps>` (host-b, host-a, host-d) puts a queue into this order.
- **Build time** (76 full builds, median 4011 s): light bake 312, cook 160, the rest 3430 = about 40 editor starts. One start on host-a: 47-69 s
  until Python runs, 19-33 s for the first map load, 1 s for later loads in the same process. So no cook without a bake (saves 8 %, costs a
  second cook), but several legs per start (`MAPPORT_MULTI_LEGS`, in work, off by default).
- **HolePatch boxes over lifts.** The boxes of the old leg 15.6 also sit at the top of lift shafts: Aquarium (2 lifts), Invictus (2), Farage
  (3), Crescendo, Chopse, AlphainSpain, by position. A blocked lift does not kill its rider (UTLift.cpp); not ridden in a client. The
  repair mode now removes the boxes (`MAPPORT_HOLEPATCH=remove`) and repeats the floor QA; `qa_findings.py` counts the new QA alone. First
  run: FR-Crescendo.
- **Black rocks proven in the client** on FR-Gardens01 (22:28Z): the colours are back with `mat_upgrade2.sh` and a cook, no bake.
- **Collision copies, control run** on FR-DormantCoast's present pak (host-b `verify59/coord5-dc/run1`): 3 stone boxes hold a pawn (feet at mesh
  origin + 173), 2 of 3 tall wooden boxes do not (feet at origin + 2 = the ground). Repeat with the rebuilt pak, then decide.
- **A client on host-a costs almost 5 CPUs** (no real GPU), DormantCoast ran out of 20 GB there twice: host-a's check loop is stopped
  (`batch59check-n3/CHECK_STOP`). `walk_judge.py`: a run that ended early is INCONCLUSIVE, not deaths.
- **host-d guard** restarts itself (`rootless/rootless_guard_keep.sh`) and writes to host-a `host_alerts.tsv`; a map caught by a trip goes back to
  the front (`rootless_rerunq.sh`). **volume_props:** a DamageType class that exists only in the author's pak is named (NOCLASS), no failure.
- **Triage of the 21 finished maps:** closed with data: Aycombohon, CastleRush, District-v5, Loh-IV (one wrong decal), Ozone, Pits. Open: the
  client runs of `/tmp/triq2.sh` on host-a (paused).

### Sky actors, lit-level repair steps, Oudegracht sharks (agent/classes, 2026-12-25 night)
- **Sky (CTF-Face2-UT99_metal-4, black sky):** the sky is one Blueprint actor `Rotating_Skybox_86` (23 meshes + RotatingMovement). Built before
  restore_bp_actors existed. Fix for the class: a Blueprint sky actor (`bp_templates.is_sky_plan`: sky/skybox/nebula/starfield/starsphere/star/space/galaxy
  in actor, class, component, mesh or material name, or a mesh scale >= 20000) gets every component Movable (no lightmap, no bake bounds at 650000 uu) and its
  RotatingMovementComponent with the author's RotationRate. The timeline (no bytecode) stays out. Guard `SKY-ACTOR-CHECK OK|FAIL <actor: n of m components>`
  (restore_bp_actors; non-Blueprint sky actors too; a stock Blueprint with no dump: presence only). Level A: `test_bp_sky.py`.
  Repair of a built map: `REPAIR_BPACTORS=1` (reconvert_map.sh repair mode) / rebake step `bpactors`. Editor proof (host-b scratch, level_b.sh case
  `bpactors`): 24 of 24 components, 23/23 meshes Movable at max_offset 0.0, second run no-op, live umap + _BuiltData unchanged. Not seen in a client.
- **Repair steps (all off by default, not in LVL, no bake):** rebake `bpactors` (restore_bp_actors LIT=1: new actors' meshes Movable, _BuiltData identical
  by builtdata_same.py; proofs Cliffhanger 21 actors, Face2) and `bplights` (repair_bp_lights.py: delete wrong `RESTORED_` SpotLight actors of Blueprint
  owners, add Movable unitless lights at the source world position). `RESTORED_` is the prefix of EVERY placing leg: only SpotLight actors are deleted.
  Poundhouse01: 0 of 22 -> 22 of 22 lights at the source position (off 0.0), 2nd run no-op. The delete path was not exercised on live data (Poundhouse,
  Mall had no wrong spots left): level A and code review only. Of the six maps waiting for a 70-minute rebuild, Cliffhanger is proved; run `bpactors` for
  CYA, ChocolateFactory, FudgeFactory, Honeycomb, LostMemories the same way (not run).
- **Sweep** `tools/batch59/sky_actor_sweep.py`: 141 sky actors in 95 maps; Blueprint-based: CTF-Face2 Rotating_Skybox_C, FR-MoonPatrol Galaxy_C (rotating),
  FR-Nova_CUP/Nova_WIP2 SkyboxBP_C, CTF-HillVille skysphere_C, DM-Deep-03g BP_Deep_Sky_Sphere_C; 135 stock/native (BP_Sky_Sphere x58, SM_SkyCloud, SM_SkySphere...).
- **Oudegracht sharks (bytecode read with CUE4Parse ReadScriptData=true, own build on host-c, 4 GB cap, output
  `takeover/classes/shark/out`):** BP_SharkArea: timer 1.0 s `CheckForFood` over overlapping characters, IsSwimming -> `Shark.SetTarget(swimmer)`, else
  `RemoveTarget`. BP_Shark (ComponentHit on its mesh): cast OtherActor to UTCharacter; on success
  `GameplayStatics.ApplyDamage(char, 500.0, none, none, SharkDMG_C)` then `RemoveTarget`. It moves by VInterpTo/RInterpTo toward the target and roams
  to `GetRandomLocation`. Damage 500 on contact with the mesh, no other condition.

## 5th shift, 22:45Z 2026-12-25 - 00:35Z 2026-12-26: hands-free pipeline, unfinished path graphs, first builds

**The pipeline runs without an agent** (`tools/batch59/auto/`, installed as `<base>/work-mapport/auto` on host-a, host-b, host-d). State on host-a:
`work-mapport/batch59/auto/` (`STATUS.md`, `build.queue`, `test.queue`, `phase3.list`, `trouble.tsv`, `events.log`, `alerts/`). After a reboot run
`bash <base>/work-mapport/auto/start_auto.sh` on that host. Nothing in it publishes.
- Lanes claim jobs by priority: 1 never built, 2 failed without a pak, 2.5 graph-only repairs, 2.6 passed but unpublished, 3 full, 4+ repairs, 20+ CTF (blocked by the gate).
- `required.tsv`: a lane whose installed script lacks the named text takes no job (alert `lane-old-<host>`).
- `pak_gate.py`: before a bot test, an unfinished graph queues its own repair (once), a player start with no floor at all goes to trouble. Accept: `claims/<Map>/acceptfloor`.
- Two quick failures in a row stop a lane (exit 8): a badly set up host once sent 39 maps to trouble in 40 s.
- Bake lock and client lock have an owner file (`<lock>.owner`). Never hold the bake lock from outside while a build waits for it.
- Editor starts can be grouped per host: `echo 1 > <base>/work-mapport/batch59/MULTI_LEGS`; remove the file to go back. See "grouped starts" below.

### New fault classes

| Class | Cause | Fix | Guard | Affected |
|---|---|---|---|---|
| Unfinished path graph: bots don't use doors, jumps, pads | The editor's own automatic nav build ran first and ended the game's build request; links were then added one node per tick while the map was saved | 4d743d2: `nav_editor_build.py` waits for two passes over all nodes, never saves an unfinished graph; no background throttle, no automatic nav update | `nav_links_check.py` (reach of the pass), `pak_gate.py` | 52 of 107 paks. Basilica-v2: 5,254 -> 14,868 jump links |
| Collision shells hung on decoration | `faithful_restore.py` matched `COLLISION_BSP_n` (at the origin) to attached source actors with relative location 0 | d0dd962: shells are never candidates, attached ones are put back | `SHELL-CHECK`, floor check | LostMemories (10 of 15 shells); sweep of all levels running |
| Two bakes share shader temp files | All editors on a host used one `Intermediate/Shaders/tmp` | f9afcd1: `-ShaderWorkingDir` inside the container | `required.tsv` | Rooftops' bake crash |
| Pak of a failed build gets tested | A failed bake still left a pak; a manual import queued it | af87b48: the record decides | `sync_tests.py` | Rooftops |
| Cook killed at the step cap | 8 GB for 8,828 packages with many textures not in the cache | 76e34d6: once more with the bake cap, under the bake lock | status line | LostMemories |
| Repair refused after a half-failed repair | The level was the failed run's leftover | cea5cd1: the handed-off level comes back first | regression case | LostMemories |
| BSP-less map or late lights fail the QA gate | The gate knew only maps with BSP | 6c35a32 | `qa_rules.py` | Platforms, Serenity |
| Objective attached to a parent in the wrong place | Attach chain was not applied | 6e3aa86 `blitz_objectives.py` | `OBJECTIVE-CHECK` | U-Party |
| Streamed sublevel missing | The dumper reads only the persistent level | open | `SUBLEVEL-CHECK` | Only RuinCombat among 415 sources |
| BSP material taken by short name | A texture of the same name was used | 1103c41: by own path, only a MaterialInterface | regression case | TheObservatory |

### Facts worth keeping
- **Graph-only repair:** `REPAIR_ONLY=nav` with `RECONVERT_MODE=repair`: 14.6 min on host-a (graph 6, checks 3, closure 2, cook 4), no bake.
- **Bot proof (Basilica-v2, same host and settings):** old pak 1 of 4 runs with a capture, new pak 2 of 3 so far. A locked weapon room still holds bots (game fix, not the map).
- **Dark maps:** read exposure and lights from the saved level (`_probe_expo.py` on host-a), not from the convert logs: the sky leg's pin (-1.5) and light cap (400) are
  replaced by the faithful restore later. FR-CaveAssault has the author's values: dark as authored.
- **Grouped starts:** FR-Theatre restore and import 55 -> 19 min, 32 -> 9 editor starts, all 284 actors equal; the two remaining differences are in status files
  (assets the first build had already made; a counter of re-applied transforms). Being proven on FR-Pits (host-d) and FR-RuinCombat (host-c, a known-bad map).
- **host-c can't ssh to host-a;** its files go through the Mac. host-e has no key on it.
- **CTF gate:** open until a no-BSP map (Platforms) and a folder-case map (LavaGiant) are rebuilt, and the sky check has seen the last 8 stock maps. Left out of the CTF queue:
  CTF-Bloxeh, HillVille, NovemberCE-Xaer0 (two versions each; after Utulek), CTF-Hex-V6-3 (dump runs out of memory), 49 entries without a download, 1 download error.

## 5th shift, 00:35Z - 02:15Z 2026-12-26: host lists, own script copy per job, publishing counted from the release

### How it runs now
- **Lanes:** host-a 6, host-b 4 (a2-5 is off while the client slot is the brake; host-b gets no more), host-c 2 (push lanes a1-1, a1-2: host-a drives them, `batch59_push_job.sh`),
  host-d 2, host-e 3 (driven from the Mac, heat gate before the claim). One light bake at a time per host. The lane table and the real host names are in the local settings, outside git.
- **Host lists** (`hostlist.tsv`): host-d and host-e have a list of about 200 maps each. A list is a reservation, not a wall. Nothing may exist only on those two hosts.
- **Memory:** a claim must fit beside the running jobs (`MAPPORT_RAM_BUDGET_MB`); host-d keeps 4 GB. host-d also: at most one of light bake, big copy, client run at a time.
- **Own scripts per job** (`job_scripts.sh`, d77aed8): every job copies the scripts it started with to `<work>/job-scripts/w<ID>` and runs from there. The installer takes `.scripts.lock`.
  An install no longer changes a running job. `MAPPORT_OWN_SCRIPTS=0` = the old way.
- **Public maps are counted from the release's asset lists** (`auto/unpublished.py`, every 20 min), not from the archive. `UNPUBLISHED.md` beside `STATUS.md` lists every map that is not
  public with its next step; `never.tsv` = maps that are not to be published (FR-TestMap). Goal: 122.
- **Release gate** (`release_map.py`): a judged bot match of exactly that pak, look, drop, and a finished path graph in the saved AND the cooked level. `--nav-ok` is for a map whose original has no graph either.
- **Drop and walk points** come from the build's own outputs when nobody wrote any (`auto/p3spec.py`): 25 of 92 hand-made lines come out identical, 46 differ only in the order or in tied points, 20 hand-made
  ones start in a volume that hurts or without a floor, 1 is unexplained. A hand-made line is never overwritten.
- **Grouped editor starts** are on for the import groups: `MULTI_LEGS` = `G1,G2,G3,G4`. Import 1169 -> 642 s (FR-Pits), 1118 -> 592 s (FR-RuinCombat). R1 (before the bake) and RP1 (repair) are NOT proven, so
  don't write `1` into the file yet. Off again: remove the file.

### New fault classes
| Class | Cause | Fix | Guard | Affected |
|---|---|---|---|---|
| Old stair rule drops BSP pieces | convex cut of stairs lost pieces | stair rule before this shift | `floor check`, capsule sweep | published maps, rebuilt behind the never-built ones |
| Dead step ignored | a leg without its done marker was only a WARN | `step_dead` stops the build | regression `dead_step_stops_the_build` | Platforms, Schwanstein, Rooftops (rebuilds queued) |
| Hanging light bake | no log line for 15 min | bake watchdog; the map goes to another host | `BAKE-CHECK FAIL ... watchdog` | MeltDown family |
| Paused bake taken for a hang | the guard counted a heat pause as log silence | 25be5af | `test_rootless_guard.sh` (needs GNU stat) | host-e |
| Repair deletes the original mesh first | `mesh_normals_inplace.py` deleted before the replacement existed | d466363: bytes kept, read-only content left alone, exit 29 `WRONG-HOST` sends the map elsewhere | regression `original_mesh_survives` | U-Party; the shared tree was not damaged |
| Floor check reports falls through solid ground | after an ignored body the capsule was not lifted again | 1f08f8e `floor_sweep.py` | regression case | SteakIsland (39 points), Schwanstein, Serenity |
| Landscape in one mesh runs out of memory | 16 M triangles in one description | on agent/trouble1, editor proof open | regression case | Mars, TheObservatory |
| Volume body far larger than its hull | open (BlockingVolume_6: 20,000 uu too large, invisible) | open | open: bounds against the authored hull | SteakIsland; sweep ordered |
| Fresh claim taken away | the stale rule looked at the map's old log and the lane's last report | afc229b | `release_stale_rules` | Gardens01, Crescendo (no harm) |

### Facts worth keeping
- **Path links are not lost by a later save.** All 21 finished builds since the "wait before save" fix hold exactly the logged links in the cooked level. An uncooked `.umap` answers only "present" (1), never a count.
- **The path graph is not repeatable:** the same saved level gave 375 to 395 nodes and 49 or 51 team links in four runs (FR-Pits). Differences below about 5 % mean nothing.
- **host-d's AMD GPU** draws thick white streaks near the pawn that host-b does not show (FR-Pits, cause unknown). So no looks there; drops and walks only after the comparison on 3 maps.
- `claims/<Map>/fatal` can be left over from an earlier failed attempt; compare its time with the pak.
- A picture comparison by numbers missed the streaks (mean difference 0.2 to 2.0 of 255). Someone has to look.
- **Conveyor belts are not converted** (open, converter list): FR-ChocolateFactory (`BP_ConveyorBelt_C`, 1, public), FR-FudgeFactory (`BP_ConveyorVolume_C`, 4), FR-Spacecadet_01
  (`MyConveyorVolume_C`, 4, in the spawn area). Players simply walk there. A generic volume that adds a velocity (box extent + arrow direction + speed from the Blueprint) would cover all three. Other gameplay
  classes no leg claims: `BP_PowerupSwitcher_C` (2), `BP_TrebuchetSpawn_C`, `GBG_StumpJump_C`, `JumpPad1color_C`, `activationC_C` (6), `BP_SharkArea_C`; `MatineeActor` 11 maps.
- **The client's own bot match is skipped** when the headless server judged exactly that pak PASS or DOOR (`score_judged`, order of 2026-12-26); one pak in ten is played all the same.
- **Grey materials:** 21 of 98 client logs say "will use default material". Some are the known group "stock material does not compile on 5.9 (5.9.1)"; being sorted. `client_log_scan.py` names them in the record.
## Sky class: cube textures, material check, stock-map scan (agent/sky2, 2026-12-25)

**FR-8-Ball-v02 checker sky.** Two faults, both found by the new guard:
1. `billiard_hall_1k` (TextureCube, PF_FloatRGBA 256x256x6) had no pixels in the old bundle; the present dumper writes `cubemaps/<Name>.raw|.json|.png`
   (a redump on a build host (`utcc-stage/fr-redump`) differs from the batch host bundle ONLY by the 3 cube files + assets.json/bundle.json/provenance and the
   static parameters of 2 instances).
2. The saved level has NO override on Skybox_5: its mesh shows its own engine material (SkySphereMaterial, a checker), whatever the material is.
Fix chain (all idempotent): `mapsrc.py restore` copies `cubemaps/` -> `import_cubemaps.py` (DDS cube file from `cube_dds.py`, engine texture factory,
original object path, TC_HDR, SKYBOX group) -> `import_recovered.py` kind **unlit_cube** (master `M_RecoveredUnlitCube`: Emissive = TextureSampleParameterCube
"Cube" x ScalarParameter "EmissiveScale"; the instance sets "Cube") -> `repair_sky_material.py` (rebake step `skymat`) sets the source's override on the
live component and saves the level (BuiltData untouched).  Switch: **`REPAIR_SKYCUBE=1`** (reconvert_map.sh repair mode; off by default; stops on a bundle
without cubemaps: re-dump first).  Full builds: the cube import and the unlit_cube kind run inside import_recovered.py.
Proof on a scratch Content tree (hardlinks, `scratch-sky` on a worker host, nothing live touched): before `SKY-ACTOR-CHECK FAIL ... source material billiard_hall_1k_Mat is
not on the actor (it shows skyspherematerial)`; after `OK`, chain `billiard_hall_1k_Mat -> M_RecoveredUnlitCube`; second run `already`, no save;
**face order**: the engine's own DDS export of the imported texture is byte-identical to the dumper's raw (6 faces at offsets 0, 524288, ... in order).
NOT done: an in-game picture of the repaired sky (needs cook + pak + client run); the before picture is the published sheet (contact.png).
Pixel readback tip: `Exporter.run_asset_export_task` to .dds works for a TextureCube; .hdr asserts (TextureRenderTarget2D, no RHI) and kills the editor.

**SKY-ACTOR-CHECK now** (`sky_rules.py` pure rules, `sky_live.py` editor half, `bp_templates.sky_judge` classifier): a sky actor FAILs when its component has no
material, the default material, the converter's stand-in parent `M_Rock_Sandstone`, a texture parameter/sample without texture, or when the material the SOURCE
sets on the mesh is not on the live actor.  A source sky that is not placed is OK when the level has its own sky (`covered_by_level_sky`: SkyAtmosphere for a
mesh sky, SkyLight/SkyAtmosphere for the stock BP_Sky_Sphere_C; never a map's own Blueprint).  The line says `WARN (would FAIL)` until `MAPPORT_SKY_GATE=hold`
(then `FAIL`, which buildwarn_lines.sh picks).  Stock maps: 53 of 54 scanned (CTF-Wang_2 crashes the editor), 37 sky actors, 0 false alarms, 1 real (FR-Fort: Epic-internal HDR texture).
Deps: `self_audit.py` check `deps_sky` (FLAG, FAIL with the gate) when an unhealed dependency is a sky material or its texture; `unhealed_deps` in the record.
Tools: `sky_batch_check.py` (many levels, one editor, read-only; `discover` mode for stock), `tools/batch59/sky_actor_sweep.py` (records incl. `mats`),
`floor_sweep_leg.py` (shell check + floor_check.py over many levels, read-only).  Level A: `sky_material_fallbacks`, `cube_dds_faces`, `cube_master_kind`.
**Never** copy legs into a scan's work dir through symlinks into the live dir (a `cp -f` over a symlink wrote 5 live files on a worker host at 18:29): use real copies.

### 02:35Z - 02:45Z: three small classes

- **Wrong sampler type** (FR-Ozone `21_-_Default`, stock `M_TubaWater` on Grim, DormantCoast, CanyonWIP4, ChocolateFactory, Kingscoast01): 4.15 let it through, 5.x refuses the material and the client draws the default one. `ue_compat.fix_sampler_types` sets the type from the texture on every copy the converter makes; a stock material with a wrong node gets a map-local copy. Guard after the cook: `cook_material_check.py` (FAIL = our own material in the level, INFO = stock, 5.9.1 list). Proven on Grim's two materials (cooked shader map present); a whole-map cook with it and a picture are still owed. The message for the stock material stays in the log, because the stock mesh still references it.
- **"+" in a map name** (FR-Heist+): the container name of the client start took the map name as it is, docker refused it (rc=125) and the run had no samples. The name is made safe in `ut4view.sh` and `batch59_score_check.sh`; case `container_name_plus`.
- **A lent host with an old, incomplete script set**: FR-Chill_V2 failed at the gate after 30 minutes for a missing `qa_rules.py`. The push job must compare the build host's installed commit and its local imports before the claim (in work).

### 02:45Z - 03:00Z: volume bodies, landscape slots, looks

- **A volume body that grows** (FR-SteakIsland BlockingVolume_6): two hulls of one volume, a dome and a sliver on its surface, written as one brush gave overlapping polygons and a body over the whole island; bots stood inside it. A hull within 32 uu of a larger hull of the same volume is not written any more, except a walkable ledge more than 8 uu above it. Guard: `VOLUME-EXTENT-CHECK`. 84 maps have such a pair (candidates, not faults); the sweep over the built levels is running. A bot match of SteakIsland with the fix is owed.
- **Landscape meshes have no material slot** (all 23 maps with a landscape): `set_material()` does nothing on a mesh without a slot. The fix sets the slots; proof, guard and a repair without a bake are in work.
- **Look queue:** the check loop takes maps without a public version first.
- **Lent host:** the lane compares its installed commit with the queue host's before every claim (`fp_sync.sh`). A mixed set (new `rebake.sh`, old `mapport_env.sh`) cost FR-Double_Loh_Heaven a build.

### 03:00Z - 03:45Z: where the time goes, physics volume ties, look on host-a

- **30 s wait at editor starts.** The 5.9 cache graph listed a Zen server on localhost. The server belongs to whichever container started it first, the lock file lies in the shared home, so other containers
  could neither reach nor restart it and gave up after 30 s. Two hours of logs: host-a 339 of 774 starts, host-b 141 of 216, host-c 27 of 172, host-d 38 of 161. The graph is now `(ProjectPak,EnginePak,Shared)`,
  or `(...,Local,Shared)` where the share is read-only (`mapport_env.sh`, regression case `no_zen_wait`). A job that already runs keeps its exported settings; only new jobs change.
- **Most steps use one core.** Only light bake, shader compile and parts of the cook use more. More lanes help until memory ends: editor and cook peaks are 5.6 to 8.7 GB, more for big terrain. host-a has 4 lanes
  plus one look; host-c has 3 lanes. `mapport_wait_mem` waits silently for free memory (`MAPPORT_MIN_AVAIL_MB`, 9000 on host-c): check it first when a step does not start.
- **Physics volume tie (FR-BrokenStreet, being proven).** A pawn is in ONE physics volume; `UpdatePhysicsVolume` takes a hit only when its priority is higher than the current one. A `UTGameVolume` and a
  `KillZVolume` both have priority 0, so the first overlap wins and that order is not defined. Red starts lie in both.
- **Sky cube legs** (a59f82c, a0199d1) were merged but never installed on the build hosts: the FR-8-Ball repair ran the old import. `REPAIR_SKYCUBE` now stops at the start when a leg is missing.
- **Look on host-a:** four maps compared with host-b (Scrapyard, Spacecadet_01, Pits, Aquarium), same verdict, picture difference at noise level. "missing usage flag SplineMeshes" in the client log varies from
  run to run on every host, so one clean log does not prove a map free of it.

## 2026-12-26 04:00Z - 04:30Z: two maps public without a passing bot verdict
- FR-LavaGiant (e6aecae72d30, NO-CAPTURE route=no) was public for Linux from 03:59Z, FR-EternalCave-V5 (28535294305c, NO-CAPTURE route=yes) for all three systems. Both pulled, lists signed again (SIGN-OK on all three), records back to pending, holds stay until a new pak passes.
- Cause: both look loops set a record ready on a clean look alone (one with SCORECHECK=defer, one with its bot match as a note only); publishing asked nobody else. An empty file in batch59/scoreq means "bot match queued", never "playable".
- Fix: publish_gate.py. publish_ready.sh (Linux, Mac, archive, bundles) and the Windows script read the headless verdict of exactly the record's Linux checksum. Only PASS, WEAK, DOOR go out, or a line in batch59/publish_exceptions.tsv: map, sha256, who, date, reason with the proof file. batch59_check.sh leaves a passed map pending (CHECK_SETS_READY=1 is for tests). Test cases publish_gate_reads_the_verdict, look_loop_never_sets_ready. Dry run with both checksums as ready records: refused by both scripts.
- STATUS.md lists every public FR pak whose checksum has no passing verdict and no exception (every 10 minutes).
- At the time of the fix 65 FR paks were public for Linux after LavaGiant's removal: 54 passing, 11 not; EternalCave-V5 pulled, ten under retest: District-v5, ChocolateFactory, Diesel, CWLv9d, Emberstorm, Megapheus-v01, Diofra, FFwip7, Fortress-V5, MiddlePoint.

## Default material grid and stale colour stand-ins (agent/sky2, 2026-12-26)
- **Check `bundle/level/bsp.json.gz` before calling a grid a fault.** FR-Hydrodam's floor and walls show the engine checker because all 1369 BSP surfaces of the author's map name `/Engine/EngineMaterials/WorldGridMaterial` (no slot loss, no MatFix, no cook loss; its "missing=1" is the author's own map path). Share of BSP surfaces on WorldGridMaterial in the source (124 bundles): FR-CWLv9d 100%, FR-Hydrodam 100%, FR-Schwanstein 99%, FR-Heist+ 99%, FR-CastleRush 96%, FR-SleepyHoIIow 95%, FR-citadel 91%, FR-ChurchAttackA3 66%, FR-Scrapyard 53%, FR-BrokenStreet 52%, FR-Coastal 43%, FR-Lucalis and FR-MeltNite 38%; 56 more maps 5 to 37%. Some of those surfaces may be hidden shell polys: not separated.
- **Black rocks with white speckles (FR-Gardens01/02/03 `M_Shell_Rock2`):** the colour rule (matcolor.py) says TWIN of the stock M_Shell_Rock, but the cooked asset is the old M_RecoveredPBR instance with `shell_pebbles` (a mask) as BaseColor, made before the rule existed and kept by the build. Of 43 built maps with cooked files, 5 carry a stale decided material: Gardens01/02/03 (M_Shell_Rock2 on the PBR stand-in, M_Shell_Grass_Dark2 on the sandstone default), FR-Aquarium (fish_banner, REBASE) and FR-CastleTest03 (M_Shell_Plank2, TWIN). Proven cause: `_make_material` in import_recovered.py logged `mat exists (kept)` for any existing asset unless MAPPORT_MAT_UPGRADE=1 (repair); now `decision_mismatch` rebuilds an OUR-stand-in instance the colour rule would build differently, log line `mat decision-rebuild`. `mat_stale.py` prints `MAT-DECISION-CHECK OK|FAIL` after the cook (rebake.sh, warn only); the repair is `mat_upgrade2.sh` (REPAIR_MAT, default on in repair mode). Regression case `mat_decision_stale_gardens`.

## 2026-12-31: a map's own lift, and author lift exits without their lift (FR-Lifted01: 0 of 7 lift links)
**Symptom** NAV-LINKS-CHECK FAIL, no lift link: neither for the map's own lift Blueprint (`Generic_Lift_2way`) nor for the stock `Generic_Lift` beside it.
**Cause 1** The map's own copy of Generic_Lift is not in the tree (a Blueprint graph is not recoverable), so the Blueprint leg built a plain actor: no lift at all.
**Cause 2** `UTLiftExit` actors of the author come in through the level text import without `MyLift`.  `place_lift_exits` saw "already there" and placed nothing;
the path builder says "Failed to generate lift paths" for such an exit and the lift has no link.  Class-wide: every author-placed lift exit.
**Fix** `lift_cols.has_stock_lift_parts` (Lift Destination, Lift Move, Mesh, Top Preview): `import_gameplay.py` places such a class as the stock Generic_Lift with
the author's values (log `LIFT-STOCK`), `restore_bp_actors.py` builds nothing on top of it.  Its own graph behaviour (e.g. "2way") is NOT reproduced: the stock lift's is.
`nav_editor_build.py` gives every exit without a lift the lift the author's level names, else the lift at the author's lift spec (`lift_exits.rebind`).
**Guard** `LIFT-EXITS ... rebound=N; WARN exit <label> has no lift` in the nav log; NAV-LINKS-CHECK still holds a map with under half of the author's lift links.
Unit tests: `tests/test_lift_cols.py`, `tests/test_lift_exits.py`.

## 2026-12-31: matinee door pairs and one-shot rises (branch agent/trouble1-d, FR-U-Party)
Merged: two door leaves of one matinee stand open; a one-shot mesh rise is a stock Generic_Lift twin or a plate at its upper key (`door_plan.py`,
`open_trigger_doors.py`, case `matinee_pairs_and_rises_are_planned`).  U-Party's launchers are still missing.

## 2026-12-31: a "door" that nothing in the author's map opens (FR-CYA DoorCtru_Dice x3)
**Symptom** DOOR-SET-CHECK FAIL "author class DoorCtru_Dice_C, ours a plain Actor: no door function".  **Cause** the check counted by the class name.  The class only
has `Activate` / `Deactivate`, and no actor, button or level blueprint bytecode names the three actors: they never move in the author's map either (they are not the
start-room doors).  **Fix** `door_set_plan.inert`; `door_set_check.py` reads `<work>/<Map>-level_funcs.json` (`tools/levelscript/run.sh` on the source pak) and the
class dumps; without the bytecode nothing counts as inert.  **Guard** the verdict line names every door it counts that way.  Case `door_nothing_opens_needs_no_door_function`.

## 2026-12-31: U-Party launchers - what the author's class does (not built yet)
`FreeJump_C` (8 placed), read from the source pak with `tools/levelscript` (suffix `FreeJump.uasset`): a UTCharacter overlapping `Trigger` (box 16 half x scale 5)
gets `CharacterMovement.AddImpulse(Boost, true)` (world space, added to its velocity; class default -1200,100,2000), plus a sound and an emitter.  A repair would be a
class-wide leg: recognise this pattern in the class bytecode and place a stock jump pad with the matching launch.  U-Party also still needs over 15 GB on the client.
## 2026-12-31: Cliffhanger Generic_Lift4_1514
Not the lift-exit fault above: the author's level has no UTLiftExit actor (`LIFT-EXITS ... placed=7 already=0`); the nav log names UTLiftExit_6 as not linked to the navmesh.

## 2026-12-31: dropped ambient cues, music, horns and effects (FR-Kargo-V2, FR-HornWood05) - looked at, not changed
The recover leg brings no SoundCue / SoundWave / ParticleSystem of a map's own.  The cues play the map's own waves (Kargo-V2 46 of 47, HornWood05 5 of 6 with at
least one), and a map pak that ships its own SoundWave crashes a dedicated server without the SoundWave fix (`tools/gametest/soundwave_scan.py`).  So recovering
them has to wait for a released server with that fix; only cues whose waves are all in the base game could be rebuilt before (one per map).  The horn "script"
(`HornActivate_NoEffect_C`) is a Blueprint graph and is not recoverable as such.

Follow-up (same day, 9feb05b): the first build with the lift fix still left `Generic_Lift_2way` a plain actor - the placing leg only read dump type `UObject`,
and a map's own class has its class name there (`lift_cols.is_own_lift`).  The second build logs `LIFT-STOCK`; read `LIFT-EXITS` and NAV-LINKS-CHECK of that build.

2026-12-31 Lightmass crash "Array index out of bounds: N into an array of size N" (FR-Mars, no pak).
- Symptom: the bake stops right after "Marking Irradiance Photons complete".
- Cause: converter collision meshes made with the fast mesh build (spline bodies and other hidden bodies) were saved with
  an all-zero LightingGuid. Lightmass looks geometry up by that id, so all of them shared one mesh; one with more
  triangles read past its end (3510 = 1170 triangles, the smallest spline body; the others have up to 1638). Maps where
  nothing reads past the end are only lit with the wrong hidden shapes (hidden bodies cast no shadow).
- Fix: rebake_prep gives every hidden /Game/RecoveredMaps mesh a lighting id (lib/light_guid.py: a property change
  runs the full build, which computes the id from the mesh).
- Guard: LIGHT-ID-CHECK OK|FAIL in the rebake status; tests/test_light_guid.py.

2026-12-31 FR-TheObservatory walkways (2 plain actors, 29 spline meshes).
- Symptom: MATFIX-USAGE-MAT ... lacks SplineMeshes: 29 component slots -> NOT COPIED (29 NOT FIXED); the client draws the
  default material there. The geometry itself is built (BP-ACTOR meshes=29/29).
- Cause: matfix_usage took every NODE_Add... component for one a construction script rebuilds on load, also on a plain actor
  where no script runs and an override is saved like any other.
- Fix: bp_templates.rebuilt_on_load(component, actor class): only actors of a Blueprint class.
- Guard: tests/test_rebuilt_on_load.py; the NOT FIXED count of the MATFIX-USAGE-MAT line.

2026-12-31 FR-U-Party launchers (8 FreeJump actors stood as looks only).
- Symptom: "launchers missing": nothing throws the player.
- Cause: a map-local Blueprint does the throwing in its script (overlap, cast to character, AddImpulse of the variable Boost);
  the actor is built as a plain actor, so the script is gone.
- Fix: lib/launchers.py finds such classes in the class dumps (overlap binding + character cast + upward velocity variable);
  restore_bp_actors puts a stock UTJumpPad at the trigger with JumpTarget/JumpTime that give the script's velocity
  (instance value, else class default). The pad replaces the velocity where the script added to it.
- Account: map_account lists them as section "launchers", status replaced. Guard: LAUNCH-CHECK OK|FAIL; tests/test_launchers.py.
- Not covered: the jump sound (a map-own cue).

2026-12-31 collision guard on FR-RicSim_Bathroom and FR-Lucalis (no shared cause).
- RicSim: "MISSING ... bsp_8_n is 446, should 471 (1 render triangles lost, 1 uu2)". The lost triangle is a hairline: 1.1 uu2
  over 30760 uu, 0.00007 uu wide; the cook welds its corners away. Fix: cc_check counts a lost triangle only when it is also
  at least 0.01 uu wide (WIDTH_MIN). Guard: tests/test_cc_check.py.
- Lucalis: "NAV: sm_fr_lucalis_bsp_45_n EMPTY body 2 nav 0", a flat floor of 2 triangles whose cooked NavCollision is the
  124-byte empty stub, while its editor settings equal its good neighbour's. NOT FIXED, cause not found. The same stub sits
  in one small BSP mesh of the FudgeFactory, Quarry and TestMap paks. The guard is right: the floor has no navigation.

### 2026-12-31: node hand-off, a map's own lift without a destination, what FR-CYA still lacks

- Symptom: a hand-off stopped with "No module named 'pak_list'". Cause: job_scripts_make gave the clone copy handoff_own_packages.py but not pak_list.py, which it imports. Fix: lib/job_scripts.sh copies both. Guard: tools/batch59/test_job_scripts_clone.sh imports the module from the clone copy alone.
- Symptom: FR-CYA Generic_Lift_1335 a static platform. Cause: a lift was recognised by its parts including "Lift Destination", which a placement only carries where it differs from the class default. The other own lifts also got the stock lift's values for whatever they left unset. Fix: lift_cols.py needs the three parts only; import_gameplay.py fills unset lift values from the class dump (LIFT-DEFAULTS line; LIFT-DEFAULTS MISSING without a dump). Guard: tests/test_lift_cols.py. Also: restore_bp_actors.py counted the RESTORED_ stock stand-ins as missing (BP-ACTOR SHORT, UNHANDLED-CLASS in the account); it now counts them, and builds a logic-only actor that has a light.
- Still lacking, not built on purpose: conveyor_C (its graph moves overlapping actors every tick at "speed"; the stock game has no conveyor class), explosionRF_bp2_C (radial forces with bAutoActivate false that only the graph fires; nothing to see).

### 2026-12-31: spline bodies leg died before saving (FR-Mars)

- Symptom: TypeError on actors_to_ignore in spline_bodies.py, "StaticMeshActor ... ObjectInstance is null"; the map was not saved, walkway collision missing, and the build went on.
- Cause: the ignore list of the guard trace was read once at start; on a run over a level that already has the bodies (rebake) the leg destroys the old body and the list still holds it. Fix: read per actor, after the new body is there. convert_map.sh stops (DEAD-STEP) without the done marker; rebake.sh writes SPLINE-BODY-CHECK FAIL. Guard: tests/test_spline_bodies.py.

### 2026-12-31: lifts, plates and door pairs never looked at (FR-U-Party)

- Symptom: a lift, a moving plate and two doors stood still. Cause: the level events (the proof open_trigger_doors.py works from) were only wanted when door_plan.candidates found a single door-NAMED mesh; a mapsrc build has no pak to make them from and said nothing. Fix: candidates() is every matinee-moved collision mesh; without <Map>-lvlevents.json the build is held (DOORS-CHECK FAIL). The files are made with tools/levelscript/run.sh on the source pak and kept in the work dir. Guard: regress case on candidates().

### 2026-12-31: stand-in check ended the conversion (FR-Horus_WIP03); recovered meshes lost the author's floor (FR-RicSim_Bathroom-v01)

- Symptom: build ended after 83 s. Cause: an instance whose dump names no parent was "incomplete", and the check's exit code ended convert_map.sh (set -e, pipefail). Fix: PARENT-UNKNOWN is a warning; the check line cannot end the conversion (a FAIL still holds the map). Guard: tests/test_matstandin_parent.py.
- Symptom: pawn falls at an author path node on a trash bag scaled 25x. Cause: recovered meshes collide with their triangles; the author's pawn stood on the mesh's hull, 800 uu higher. Fix: spline_bodies.py adds the author's hulls as a hidden body where they stand 60 uu or more over the triangles or reach past them (lib/author_hulls.py, AUTHOR-HULL-CHECK). Guard: tests/test_author_hulls.py. Not covered: rotated box elements, spheres, capsules.

### 2026-12-31: lift links missing (FR-Lifted01 0 of 7, FR-Heist+ 3 of 7)

- Symptom: NAV-LINKS-CHECK lift under the original; "UTLiftExit failed to generate lift paths". Cause: no navmesh polygon on the lift at stops away from its resting place (the lift's own geometry export does not arrive). Fix: nav_editor_build.py puts a thin slab under the platform top at every stop for the build and removes it before the save (nav/lift_stops.py). Proof: FR-Lifted01 count-only nav build 0 -> 6 of 7. Guard: tests/test_lift_stops.py, nav_links_check.py.

### 2027-01-01: every author-hull body failed its check (FR-Nova_CUP 17, FR-Nexus_WIP1 1), reported as "spline body"

- Cause: the bodies had triangles only and no collision elements, so nothing blocked; a second run also met actors the first had destroyed; a movable (door, lift) could have got a standing body. Fix: convex elements as the spline bodies; earlier bodies removed first; movable components skipped; own finding AUTHORHULL-CHECK. Guard: tests/test_author_hulls.py, tests/test_qa_findings.py.

### 2027-01-01: BSP floor with empty navigation collision (FR-Lucalis, FR-TheObservatory) -- fix NOT YET PROVEN

- NavCollision is cached under the body setup's guid; the stub was presumably made while the body had no triangles yet. rebuild_bsp_textured.py now builds each bucket mesh a second time after its collision settings (new guid). The proof is the collision guard of the next Lucalis / TheObservatory build.

### 2027-01-01: Lightmass crash after clamping the volumetric grid (CTF-w00t-v04)

- Cause: the author's importance volume is 363k uu half width (brush 58k scaled 6x). Not a converter error, but 5.9 crashes on it. Fix: rebake_prep replaces a volume wider than 150000 uu (MAPPORT_LIV_MAX) by a fitted one. Guard: tests/test_liv_max.py.

### 2027-01-01: one path, different meshes across map paks (docs/ASSET-DUPLICATION.md), CollFix

- Measured on the Linux paks: 197 CollFix names are in 2 or more maps, 4 differ in geometry: one stock mesh got different names-to-source mappings per host (volcano rocks), and winding_fix.py added triangles to a shared copy (SM_Shell_Rock_B). With both maps installed one gets the other's mesh. Fix: the copy's name always holds the source hash; winding_fix copies to <name>__<Map> first. Guard: tests/test_collfix_names.py. Not checked: the other 200 or so differing paths (materials, textures, non-CollFix folders). Existing paks keep their old names until rebuilt.

### 2026-12-31: FR-U-Party rebuild still without lift, plate and doors
Symptom: the rebuilt level had no door/lift step at all. Cause: the build (started 02:43Z, pak converter 69c47b3d64) ran on scripts older than 851ec10; on its own
actor dump and level events the current planner finds them (door pair SM_Door_15/SM_Door2 opened, G_Lift_SM_26 and Plate2 as lifts). Fix: queued rebuild. Guard added:
a crash of `door_plan.py candidates` was swallowed and read as "no movers"; it now writes DOORS-CHECK FAIL, which holds the map. Before judging a fix on a rebuild,
compare the build's converter commit with the fix commit.
Same day, FR-RicSim_Bathroom-v01 n3507 (pawn dies): the floor there is the author's hull of trash_bag_single (scale 25; at the node the hull top is 765 uu above its
triangles). The failing build predates the author-hull fix; the queued rebuild must show the node passing.

### 2027-01-01: empty navigation collision, cause found (15 of 123 builds, mostly CTF)

- Symptom: COLLISION-GUARD "NAV: <bsp mesh> EMPTY body N nav 0". Cause: the job's private LegacyNavCollision folder is shared by all steps of the job; an editor step leaves an empty stub there and the cook takes it. Proof: two cooks of the failed CTF-Hackscanize level with an empty folder gave navigation collision on all 5 BSP meshes (the pipeline's cook had 2 empty). Fix: rebake.sh empties that bucket before each cook (ddc_private_fresh). Guard: tests/test_cook_fresh_nav.sh. Maps refused for this only: a resume (closure, cook, pak) is enough.
