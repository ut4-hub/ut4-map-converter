# Upload scripts

They run on the machine that holds the release signing key. `drain-loop.sh` starts `tick.sh` every few minutes; one pass uploads the released Linux paks,
starts the missing Mac cooks (`mac-step.sh`), uploads Windows paks (`publish-win.sh`), merges the map source and updates the catalog pictures.
By hand: `note.sh` (catalog sentence or "Broken, fixing later" badge), `pull-map.sh` / `unpull-map.sh` (take a map offline and back).
`cc_admit.sh`, `cc_look.sh`, `newpak.sh`, `public_sha.sh`, `navcmp.py` are helpers for checking one map.
Addresses come from `hosts.env` (see `hosts.env.example`), never from these files.
