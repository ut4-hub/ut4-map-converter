# Map base packs

Tool for [`docs/BASEPACK.md`](../../docs/BASEPACK.md).

| file | does |
|---|---|
| `basepack.py` | inventory, cut, manifest, measure, repack (on a Linux host with UE 5.9 `UnrealPak`) |
| `basepack_step.sh` | one maintenance pass over all three platforms, from the publishing machine |
| `config.json` | every setting |

```sh
BP_SSH=<host> BP_ROOT=<dir on it> BP_UNREALPAK=<path on it> [BP_CACHE=<dir with released paks>] \
  bash tools/basepack/basepack_step.sh        # FORCE=1 to run before the hour is over
```

On the host (with `BP_ROOT` and `BP_UNREALPAK` set):

```sh
python3 basepack.py measure --plat linux --thresholds 2,3,5
python3 basepack.py cut     --plat linux --force     # do not wait for the next part to be due
python3 basepack.py repack  <map pak> --out <new pak> --plat linux
```
