# Rootless editor build worker (read-only NFS engine tree)

A build worker (convert, bake, cook, pak of one map at a time) on a host where we have docker but no root: no host
mounts, no packages, no services.  Additive and off by default: nothing here is used by node2/node3.
First used for the nixtop one-map test (HANDOFF-5.9.md, "nixtop editor-worker test").

How it differs from node2's worker (`node2_mapport_mounts.sh`, host bind + overlay mounts made with sudo):

| piece | node2 | rootless |
|---|---|---|
| engine tree | read-only bind mount of the shared tree | docker NFS volume (read-only export, `ro` mount, `soft`), `Engine/` and `UnrealTournament/` mounted by `volume-subpath` over a local stub dir that holds only what host-side scripts read (`Engine/Build/Build.version`, top-level files) |
| dirs the editor writes (Intermediate, Engine/Binaries/Linux, Engine/Programs, project DerivedDataCache, UdpMessaging) | overlays (upper dirs in `ue59-scratch/`) | plain local copies in `ue59-scratch/{Int,Bin,Prog,Ddc,Udp}` (about 6 GB), with the source host's upper dirs copied on top (Lightmass: libembree4, libtbb, AgentInterface.dll, the UdpMessaging module) |
| content tree | own local copy | `RL_CONTENT_MODE=copy`: own local copy, taken once from the export (about 39 GB). `RL_CONTENT_MODE=nfs`: nothing copied; `<base>/Content` is a view (top-level files, a names-only skeleton of every top-level dir, and a real local `RecoveredMaps/`); in the containers every top-level dir except `RecoveredMaps` is the read-only NFS volume by `volume-subpath`. Host-side legs only test file existence there (`recover_list.py`, `audit_census.py`), which the skeleton answers. A leg that saves a package OUTSIDE `RecoveredMaps/` fails in this mode (read-only): remove `work-mapport/FCOLL_INPLACE` (in-place collision edits of tree meshes) on such a worker |
| derived data | shared DDC share, read-write | own local store `ddc-local/` at the wrappers' `MAPPORT_DDC` knob (cold at first) |
| preflight | `mapport_mounts.sh` | `rootless_preflight.sh` |

Files: `rootless_host.env.example` (all parameters; the filled copy lives only on the worker), `rootless_lib.sh`,
`rootless_push_inputs.sh` (controller: image, upper dirs, live legs, clone, one mapsrc), `rootless_worker_setup.sh`,
`rootless_preflight.sh`, `rootless_guard.sh` (health guard), `rootless_measure.sh` (disk/memory sampler),
`rootless_run_map.sh` (one map; `RL_SHIP_TO`, `KEEP_LOCAL=0`), `rootless_leg_times.sh`, `rootless_worker_teardown.sh`.

## Source host (one-time, needs root there)

A read-only export of the engine tree and of a worker content tree to the worker's address only, e.g. runtime-only
(gone after a reboot of the source host; `exportfs -u <worker>:<path>` removes it):

    sudo exportfs -o ro,async,no_subtree_check,all_squash,anonuid=<uid of the tree owner>,anongid=<gid> <worker addr>:<engine tree>
    sudo exportfs -o ro,async,no_subtree_check,all_squash,anonuid=<uid>,anongid=<gid> <worker addr>:<content tree>

## Worker host

    mkdir -p <base>/rootless && copy this directory there; cp rootless_host.env.example <base>/rootless_host.env and fill in
    (controller)  W_SSH=.. W_BASE=<base> IMG_SSH=.. IMAGE=.. UP_SSH=.. UP_DIR=.. LEGS_SSH=.. LEGS_BASE=.. MAP=<Map> bash rootless_push_inputs.sh
    bash <base>/rootless/rootless_worker_setup.sh <base>          # volumes, image, tree copies, mapport_host.env, preflight
    (setsid nohup bash <base>/rootless/rootless_guard.sh <base> >> <base>/state/guard.out 2>&1 < /dev/null &)
    (setsid nohup bash <base>/rootless/rootless_measure.sh <base> 15 > /dev/null 2>&1 < /dev/null &)      # optional
    (setsid nohup bash <base>/rootless/rootless_run_map.sh <base> <Map> >> <base>/state/run.out 2>&1 < /dev/null &)
    bash <base>/rootless/rootless_worker_teardown.sh <base> [--purge]

Stop a build: `touch <base>/GUARD_STOP` does NOT stop it (that only ends the guard); end the build with
`kill -TERM -- -$(cat <base>/state/build.pgid)` and `docker stop` the container named `*-w<RL_WORKER_ID>`.
After a guard trip `<base>/GUARD_TRIPPED` holds the reason; preflight refuses to build until it is removed.

The bake and the GPU: every 5.9 bake on the batch hosts ran with the host render node in the bake container
(`rebake.sh`, `MAPPORT_REBAKE_GPU=auto`).  With `none` (Mesa llvmpipe) the 5.9 bake crashed (SIGSEGV at its first Vulkan
compute pipeline, nixtop 2026-12-25).  `rootless_run_map.sh` therefore runs the rebake in two calls: bake with
`RL_REBAKE_GPU` (the only container that may get `/dev/dri`), then nav, closure, cook, pak with `none`.  While the bake
runs the guard watches its log (`state/watch.log`) and records GPU memory in every sample.

Rules the set-up keeps: every container runs under `--memory == --memory-swap`, `--cpus`, `--cpu-shares`; editor and
cook legs `--network none`, the bake on the bridge with DNS off (the wrappers' own behaviour, untouched); every editor
leg gets the wrappers' arguments (`p.BodySetupSkipDDCThreshold`, DDC graph) because only `mapport_host.env` knobs are
set; nothing is written outside `<base>` except docker's own image/volume records.
