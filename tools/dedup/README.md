# Duplicate-asset measurement

Reproduces [`docs/ASSET-DUPLICATION.md`](../../docs/ASSET-DUPLICATION.md). Read only: nothing is written on the hosts.

```sh
UT_DEDUP_SSH=... UT_DEDUP_ROOTS=... UT_DEDUP_SRC=... UT_DEDUP_ORIG=... UT_DEDUP_ORIG_DIRS=... \
UT_DEDUP_BASE=... UT_DEDUP_REPOS=... tools/dedup/collect.sh <data dir> <out dir>
```

The settings are described at the top of `collect.sh`. Output: `report.txt` (all numbers),
`asset-name-reuse.tsv`, `asset-duplication-top.tsv`.

| file | does |
|---|---|
| `pak_hashes.py` | sha1 and stored size of every pak entry (4.15 and 5.x indexes), without UnrealPak; checked against `UnrealPak -List` |
| `mapsrc_refs.py` | asset references and source content hashes of every map source record |
| `select_paks.py` | one pak per map and platform from the hosts' listings |
| `analyze.py` | the statistics |
