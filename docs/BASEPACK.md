# Map base packs

One shared pack per platform (linux, win, mac) holding the assets that several 5.9 map paks carry byte for byte.
Background: [ASSET-DUPLICATION.md](ASSET-DUPLICATION.md). Tool: [`tools/basepack/`](../tools/basepack/).

**Nothing uses the packs yet.** Published map paks, the client and the installer are unchanged. The packs are kept
up to date so that map paks can be repacked against them later.

## Rules

* **Shared** means: the same asset path with the same content (sha1 of the uncompressed bytes) in at least
  `min_maps` different maps of one platform (`config.json`, currently 2). An asset is its `.uasset/.uexp/.ubulk`
  files together. Never in a pack: levels (`.umap` packages), non-asset files, and any path the client's own base
  pak ships (stable and nightly lists).
* **Append only.** A pack is a series of parts. A part never changes and a path is in at most one part, with one
  content, for ever. Newly shared assets go into a new part, so a player who has parts 1..n downloads only what
  came after. A new part is cut when 64 MB is waiting, or something is waiting and the last part is a day old;
  parts are at most about 256 MB.
* **A map whose copy differs keeps its copy.** Where one path has several contents, the pack takes the one most
  maps have at the time of cutting. A later change of the common content (a converter fix, say) does not change
  the pack: the rebuilt maps carry their own copy. Dead entries cost disk until a new generation.
* **A new generation** (`basepack.py reset`) rebuilds from scratch and makes every player download the pack
  again. Do that only before the first client uses the packs, or when dead entries are worth one full download.

## The threshold

Measured 2027-01-01 on the released map paks (stored bytes, 1 GB = 10^9). Net = removed from all map paks minus
the pack; break-even = the number of maps from which the pack pays for itself.

| platform (paks, total) | min_maps | pack | net saving | break-even |
|---|---|---|---|---|
| linux (232, 16.1 GB) | 2 | 1.01 GB | 3.59 GB (22.3 %) | 51 maps |
| | 3 | 0.59 GB | 3.17 GB (19.7 %) | 37 maps |
| | 5 | 0.31 GB | 2.55 GB (15.8 %) | 25 maps |
| win (216, 14.8 GB) | 2 | 0.93 GB | 2.73 GB (18.5 %) | 55 maps |
| | 3 | 0.52 GB | 2.32 GB (15.7 %) | 40 maps |
| | 5 | 0.22 GB | 1.66 GB (11.2 %) | 25 maps |
| mac (187, 14.3 GB) | 2 | 0.95 GB | 3.80 GB (26.5 %) | 37 maps |
| | 3 | 0.53 GB | 3.38 GB (23.6 %) | 25 maps |
| | 5 | 0.29 GB | 2.85 GB (19.9 %) | 17 maps |

`min_maps` in `config.json` is the one setting. Raising it only affects later parts; to apply a new value to what
is already packed, run `basepack.py reset --plat <p>` and `cut --force` for each platform (seconds, nothing is
downloaded again), and delete the unused release of the old generation. Do that before anyone uses the packs.

## Where

GitHub release `basepack-<plat>-59-g<generation>` in ut4-install: the parts and `manifest-<plat>.json.gz`.
Installer, `ut4-play` and client look only for their own tags (`client-*`, `maps-*`), so they never see it.
`release` in `config.json` sets `off`, `draft` (visible to maintainers only) or `public` (pre-release, never
"latest"). Publishing a draft is `gh release edit <tag> --draft=false`.

## Manifest

```json
{"format": 1, "platform": "linux", "generation": 1, "min_maps": 2,
 "parts": [{"n": 1, "name": "0000-ut4-basepack-linux-g1-p0001.pak", "size": 0, "sha256": "...", "assets": 0, "files": 0}],
 "files": [{"path": "UnrealTournament/Content/...", "sha1": "...", "size": 0, "part": 1, "maps": ["CTF-..."]}],
 "totals": {"map_paks": 0, "map_paks_bytes": 0, "removable_bytes": 0, "pack_bytes": 0, "net_bytes": 0}}
```

`sha1` and `size` are of the uncompressed file. `maps` lists the maps whose published pak has exactly these bytes.
Totals are stored (compressed) bytes. State as of part N is the files with `part <= N`.

## How it is kept up to date

`basepack_step.sh`, from the publish loop, at most once an hour, in the background with its own lock: asks each
`maps-<plat>-v2` release for its asset list, reads only paks whose sha256 is new (each pak once; the inventory of
path and sha1 is kept, the download is deleted), cuts a part when one is due, writes the manifest and uploads.
Content of a shared asset is taken from the pak that made it shared, so nothing is fetched twice.
All work is on a build host at the lowest priority.

## Repacking a map pak against a pack

```sh
python3 basepack.py repack CTF-x-LinuxNoEditor.pak --out new/CTF-x-LinuxNoEditor.pak --plat linux
```

Drops every asset whose files are all in the pack with the same bytes, writes the rest into a new pak, and then
checks that each file of the original is byte-identical in the new pak or, if absent there, in the real pack
parts. It fails, and removes the output, otherwise.

## Before a client may use the packs

1. **Mount order: every map pak must rank above the pack**, or a map with its own copy of a path gets the pack's.
   The engine ranks `Content/Paks` above `Saved/Paks`, and among equals the file name that sorts higher wins.
   Parts are named `0000-...` so that any map pak beats them *in the same folder or a higher-ranked one*. So:
   install parts in `Saved/Paks/` (not `DownloadedPaks`, not `Content/Paks` while map paks may sit in
   `DownloadedPaks`). A map pak the running game downloads and mounts itself is mounted at order 0, below the
   pack, until the next start. A client change that mounts the packs below order 0 removes both caveats.
2. **Test in the game.** The check above is about bytes. No repacked map has been loaded in a client yet.
3. **Sign the packs** like the map releases, and have the installer fetch the manifest's parts before any
   repacked map pak is published.
4. **Same path, different content** between two map paks is already ambiguous today. With a pack, the map that
   differs now always wins over the pack's content, whichever name sorts higher. Fixing those conflicts
   ([ASSET-DUPLICATION.md](ASSET-DUPLICATION.md), section 5) removes that.
