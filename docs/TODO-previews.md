# Preview clips: TODO

- [ ] Re-record the clips made before the skeletal-mesh fix in `tools/previews/preview_path.py`.
      They were recorded with `ShowFlag.SkeletalMeshes 0`, so CTF and Blitz flags (and other skeletal
      meshes, such as weapon pickups) are missing. A clip is only redone when its pak sha changes, so
      this needs a forced re-record (for example a render version stored with each entry in
      `videos-59.json`, plus a cache-busting change on the catalog page).
