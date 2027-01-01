# Duplicate assets across maps, and a possible global base pack

Measured 2027-01-01. Measurement only: cooking, packaging, installer and published files are unchanged.
Rule for any follow-up: lossless. A file may leave a map pak only if a byte-identical copy (same sha1) is shipped elsewhere.
All savings below count only such byte-identical copies.

Sizes are bytes as stored (compressed) in the pak, 1 GB = 10^9. "Asset" = one package path, with its
`.uasset/.uexp/.ubulk/.umap` files taken together. Scripts: [`tools/dedup/`](../tools/dedup/). Tables:
[`asset-name-reuse.tsv`](asset-name-reuse.tsv) (1000 most referenced assets over all source records) and
[`asset-duplication-top.tsv`](asset-duplication-top.tsv) (500 assets with the most duplicate bytes in built 5.9 paks).

## What was covered

| data | maps | what it gives | kind |
|---|---|---|---|
| map source records (`mapsrc`) | 1243 | which asset paths each map refers to; content hashes for the assets a record carries | measured, names and source content |
| built 5.9 Linux paks | 205 (152 of them published; FR 133, CTF 44, DM 28) | exact cooked bytes per asset | measured |
| built 5.9 Windows / Mac paks | 173 / 146 | the same, per platform | measured |
| original 4.15 community paks (Windows) | 1233 | exact duplication inside the old cooked paks | measured, but 4.15 and not 5.9 |

About 1280 distinct map names across all of these, about 1075 of them without a 5.9 pak. Anything said about those
in 5.9 terms is an estimate. Test maps and second copies of the same pak are left out; 5 original paks could not be read.

## Headlines

* Built Linux paks: 16.20 GB, 12.56 GB unique by file sha1: **3.63 GB (22.4 %) duplicate**. Published ones alone:
  11.85 GB, 21.3 % duplicate. Windows 18.0 %, Mac 23.2 % (different map sets).
* Original 4.15 paks, 1233 maps: 108.8 GB, **30.6 GB (28.1 %) duplicate**.
* A pack of the assets found byte-identical in at least 5 built maps is **268 MB** and removes **2.22 GB net (13.7 %)** from
  the built set. At 10 maps: 82 MB, 1.22 GB (7.5 %). At 2 maps: 1155 MB, 3.57 GB (22.1 %).
* Neither the installer nor its block store removes any of this today.

## 1. Reuse by name, from the source records (all 1243 maps)

By game type: DM 725, CTF 278, FR 131, BT 39, AS 23, BR 16, other 31.

| referred to by at least | asset paths | asset names (leaf only, any folder) |
|---|---|---|
| 2 maps | 19844 | 23626 |
| 5 maps | 5498 | 6786 |
| 10 maps | 2486 | 2794 |
| 5 % (63) | 109 | 122 |
| 10 % (125) | 50 | 52 |
| 25 % (311) | 24 | 24 |
| 50 % (622) | 17 | 17 |

94091 distinct paths, 77353 distinct leaf names. 8892 leaf names are used under more than one path, so a leaf name alone
does not identify an asset; everything else here goes by full path.

**Same path, same content?** Records carry the recovered data (geometry, texture, material) of the assets that came out
of the map's own pak, so those can be checked. Of paths in 2 or more maps:

| | paths |
|---|---|
| source bytes identical in every map that has them | 14528 |
| **same path, different source content** | 2122 |
| name only: a reference without data, content not verified | 920 |
| already in the client base pak | 2262 |
| only one map has the data | 12 |

Among the paths with data in 2 or more maps (18006), 3372 (19 %) differ between maps. Records were written at different
times, so a few of these may come from the extractor rather than the author.

Reuse joined with size (a size is the most common 5.9 cooked copy; else the 4.15 copy times 0.96, the measured ratio on
4040 assets present in both):

| referred to by at least | paths | in base pak | not in base, 5.9 size measured | not in base, size from 4.15 | no size | size of one copy of those not in base |
|---|---|---|---|---|---|---|
| 2 maps | 19844 | 2262 | 2858 | 14387 | 337 | 9.4 GB |
| 5 maps | 5498 | 1502 | 1696 | 2128 | 172 | 2.3 GB |
| 10 maps | 2486 | 927 | 918 | 580 | 61 | 0.8 GB |
| 5 % | 109 | 94 | 15 | 0 | 0 | 18 MB |
| 10 % | 50 | 49 | 1 | 0 | 0 | 0 |

The records list what a map refers to directly, not everything those assets pull in (a material's textures, for one), so
these sizes are lower bounds. The assets referred to by very many maps are nearly all in the base pak already; what is
duplicated is a long tail shared by 5 to 20 % of maps at most.

## 2. What the client already has, and why stock files ship inside map paks

The Linux 5.9 base pak (4.98 GB) holds 13511 assets, among them 10821 under `RestrictedAssets` and 54 under
`StarterContent`. It was cooked for the maps it ships, so it has only what those reach. A map pak is the map's full
dependency closure **minus the base pak's file list** (`cook/mac_make_paklist.py`, `convert/rebake.sh`), so every
`RestrictedAssets` or `StarterContent` file the base maps never touch has to travel inside each map pak that needs it.
This is deliberate: without it the client logs missing packages and shows default materials.

In the 205 Linux paks: 9235 `RestrictedAssets` asset copies (6.29 GB, including 2.66 GB of the maps' own files under
`RestrictedAssets/Maps`) and 557 `StarterContent` copies (0.69 GB) that the base pak does not have.

**Separate finding:** six maps that are in the base pak (CTF-Face, CTF-TitanPass, DM-BioTower, DM-Chill, DM-Outpost23,
FR-Fort) are also published as map paks with **different** bytes, 0.67 GB per platform on a full install. Which copy is
current, and whether one can be dropped, needs a decision; it is not a pack question.

## 3. Duplication in built paks (Linux, measured)

### By folder

| folder | in all paks GB | unique GB | duplicate GB |
|---|---|---|---|
| /Game/RestrictedAssets/Environments | 3.163 | 1.024 | 2.139 |
| /Game/StarterContent | 0.687 | 0.213 | 0.475 |
| /Game/RestrictedAssets/Epic | 0.591 | 0.226 | 0.365 |
| /Game/RestrictedAssets/Audio | 0.266 | 0.049 | 0.217 |
| /Engine/MapTemplates | 0.106 | 0.006 | 0.099 |
| /Game/RecoveredMaps | 7.368 | 7.274 | 0.095 |
| /Game/RestrictedAssets/Maps | 2.657 | 2.576 | 0.081 |
| /Game/KiteDemo | 0.164 | 0.122 | 0.042 |

In the original 4.15 paks the order is the same at the top (`RestrictedAssets/Environments` 5.9 GB duplicate,
`StarterContent` 4.7, `RestrictedAssets/Epic` 4.0), followed by community asset packs that many authors used
(`AL2` 1.7, `EternalTemple` 1.2, `SciFi_Kitbash` 0.8, `FantasyDungeon` 0.7).

### How widely identical content is shared

| same content in at least | assets | one copy of each | bytes in all paks |
|---|---|---|---|
| 2 maps | 1843 | 1163 MB | 4.75 GB |
| 5 maps | 468 | 269 MB | 2.49 GB |
| 10 maps | 151 | 82 MB | 1.30 GB |
| 5 % (11) | 137 | 77 MB | 1.25 GB |
| 10 % (21) | 40 | 18 MB | 0.48 GB |
| 25 % (52) | 9 | 0.7 MB | 0.06 GB |
| 50 % (103) | 0 | 0 | 0 |

## 4. Candidate packs

The pack holds, for each path meeting the threshold, its most common content. A map pak drops a file only when its own
copy has exactly those bytes; otherwise it keeps its copy.

### Built Linux set (205 maps, measured)

| threshold | pack | removed from map paks | net saving, all maps | break-even | extra download for 1 / 5 / 20 / 50 maps (negative = saves) |
|---|---|---|---|---|---|
| 2 maps | 1155 MB | 4.73 GB | 3.57 GB (22.1 %) | 50 maps | +1132 / +1040 / +694 / +2 MB |
| **5 maps** | **268 MB** | 2.49 GB | **2.22 GB (13.7 %)** | 22 maps | +256 / +207 / +25 / -339 MB |
| 10 maps | 82 MB | 1.30 GB | 1.22 GB (7.5 %) | 13 maps | +76 / +50 / -45 / -235 MB |
| 10 % | 18 MB | 0.48 GB | 0.46 GB (2.8 %) | 8 maps | +16 / +7 / -28 / -98 MB |
| 25 % | 1 MB | 0.06 GB | 0.06 GB (0.4 %) | 2 maps | 0 / -1 / -5 / -14 MB |

The per-player columns use the average saving per map. The installer installs the **whole map set** by default
(`--no-maps` skips it), so for a default install the "net saving, all maps" column is what a player gets. The columns for
few maps apply to people who copy single paks.

Published paks only (152): 5 maps: 209 MB pack, 1.66 GB net (14.0 %). 10 maps: 63 MB, 0.87 GB.

### Original 4.15 paks (1233 maps, measured, 4.15)

| threshold | pack | net saving | break-even |
|---|---|---|---|
| 2 maps | 8.8 GB | 29.8 GB (27.4 %) | 282 maps |
| 5 maps | 2.0 GB | 19.6 GB (18.0 %) | 114 maps |
| 13 maps (1 %) | 450 MB | 10.5 GB (9.7 %) | 50 maps |
| 25 maps | 144 MB | 5.4 GB (4.9 %) | 32 maps |
| 5 % | 10 MB | 0.8 GB (0.8 %) | 14 maps |

This is the best guide to how duplication behaves over the whole catalogue: it grows with the number of maps, and beyond
the stock folders it is thinly spread community content.

### All 1243 maps in 5.9 (estimate)

Measured saving per map of each game type, applied to the number of source records of that type, gives about 76 GB of
map paks, and:

| pack (chosen from the built set) | net saving |
|---|---|
| 11+ built maps, 77 MB | about 5.1 GB (6.6 %) |
| 21+ built maps, 18 MB | about 2.6 GB (3.4 %) |

Treat this as a floor. The built set is mostly FR and stock maps, so a pack chosen from it misses what community DM and
CTF maps share among themselves. The 4.15 table above suggests a pack chosen from the full catalogue would reach roughly
10 % at a few hundred MB. That figure is not a 5.9 measurement.

## 5. Same path, different bytes

This matters for a shared pack, and already today.

* Built Linux paks: 383 of 9088 paths have more than one content (790 map copies differ from the common one, 0.17 GB).
  204 of the 383 are under `/Game/RecoveredMaps/`: shared clone folders whose names are reused for per-map content
  (`CollFix/SM_Sheet_500_n`: 32 contents in 44 maps). Then `Tidu` 64, `RestrictedAssets/Environments` 18, `GSC` 15.
* Original 4.15 paks: 2726 of 93903 paths; of the 1282 paths in 10 or more maps, 404 differ.
* **Today:** all installed map paks share one path namespace, so where two of them carry the same path with different
  content, the client loads only one of them for both maps. (`cook/mac_make_paklist.py` records a shipped bug of exactly
  this kind.) Whether any current case is visible in game was not tested.
* **For a pack:** a map whose copy differs keeps it, and its pak must take priority over the pack. Check the mount order
  before relying on that.

### How deterministic is the 5.9 cook?

For recovered assets with **equal source data** in two or more built Linux paks (894 cases): 842 (94 %) cooked to one
content, 52 to several; 53 of 2792 copies differ from the majority. Mostly deterministic, not entirely. Samples:

* `T_Metal_Gold_N`: `.uexp` and `.ubulk` identical, only the `.uasset` header differs (hash field, and the folder written
  `textures` in one and `Textures` in the other).
* `RestrictedAssets/Sand/Meshes/Bell01`: `.uexp` 183 KB in one map, 349 KB in another: a real content difference.
* `BP_TeamDeco_Panel_A`: same name table, about 300 bytes differ in `.uexp`; cause not established.

Of all differing variants, 520 differ in `.uasset` and `.uexp`, 9 in `.uasset` only.

**Across platforms** the cooked bytes are often not the same: Linux and Windows agree on 73 % of the (map, asset) pairs
they both have, Linux and Mac on 39 %. A pack has to be built **per platform**.

## 6. Does the installer already deduplicate?

No, for maps. The content-addressed block store (`client-<platform>-store-59`) holds the **client** only, keyed by the
sha256 of whole files (large ones split into parts). Map paks are downloaded whole from `maps-<platform>-v2`; the
installer (checked in `docs/install.sh` of ut4-install) skips a pak it already has, and nothing is shared between paks.
The same store behaviour means an added base-pack file would be downloaded once and skipped on later updates as long as
its bytes do not change, while any change to it downloads all of it again.

## Recommendation

1. **Fix the path conflicts first.** Give per-map content under `/Game/RecoveredMaps/` per-map names (or make the shared
   clones identical). It is a correctness issue on its own and a precondition for a clean pack.
2. **Then one pack per platform at about "5 maps"** (268 MB, 14 % of today's built set). It is the middle of the curve:
   "2 maps" saves 8 points more but costs 1.2 GB up front and is mostly pairs; "10 maps" leaves half of the saving behind.
3. **Choose its contents late and freeze it**, from the cooked set once most maps are built, not from today's 205. A pack
   that changes is downloaded again in full. Version it, and let later additions go into a second pack.
4. It needs no recook in the existing pipeline in principle: cut map paks against "base list + pack list"
   (`MAPPORT_BASEPAK_LIST`, pak step only). The list works by **path**, so the pak step must also keep a map's file when
   its sha1 differs from the pack's; without that the change is not lossless. Verify with a client on a sample of maps.
5. If extra download for partial installs or a frozen pack is unwanted, the other lossless route is installer-side:
   store map pak **entries** by hash and rebuild each pak byte for byte (checked against the signed sha256). That removes
   all 22 % of duplicate download with no cooking change, but saves no disk, is installer work, and needs the entries
   bundled (about 19000 unique files against a limit of 1000 assets per GitHub release).
