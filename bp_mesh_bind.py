#!/usr/bin/env python3
"""bp_mesh_bind.py -- the mesh of a Blueprint actor whose native parent is a StaticMeshActor.

BP_Rotate_Mesh_C (a stock Blueprint: StaticMeshActor + RotatingMovement) is placed once per rotating prop and carries
its mesh ONLY on the instance (StaticMeshComponent0 / StaticMesh in the level).  The class exists in the editor tree,
so faithful_restore spawns it, but the mesh binding of an imported actor is owned by legs that look for plain
StaticMeshActors; this class fell between them: 14 fans on FR-Flux_UT4, 6 rocks on the published FR-FaceClassic-v04, 3 on
Canyon_MMT, every one an actor with no mesh (invisible).  This helper binds mesh, material overrides and collision
profile from the actor dump for EVERY Blueprint actor whose live actor is a StaticMeshActor.

bind(dump, live_by_name, asset_ok, log) -> dict(counts)
  dump           the actors.json export list
  live_by_name   {source name: live actor}   (the caller resolves labels: name / RESTORED_<name>)
  asset_ok(path) -> bool
Pure selection logic (wanted(...)) is separate so the test can run without the engine.
"""


def _is_bp(e):
    cp = e.get("ClassPath") or ""
    return cp.endswith("_C") and cp.startswith("/Game/")


def _asset(v):
    """package path (no object name) of an asset ref dict, None for in-level refs"""
    if not isinstance(v, dict):
        return None
    p = v.get("ObjectPath") or ""
    if not p:
        return None
    if ":PersistentLevel." in str(v.get("ObjectName", "")):
        return None
    if p.startswith("UnrealTournament/Content/"):
        p = "/Game/" + p[len("UnrealTournament/Content/"):]
    return p.rsplit(".", 1)[0] if p.count(".") and p.rsplit(".", 1)[1].isdigit() else p


def wanted(dump):
    """[(actor name, component name, mesh pkg path, [override material pkg paths or None], profile)] for every Blueprint
    actor export that has a StaticMeshComponent export with a StaticMesh set"""
    out = []
    names = {}
    for i, e in enumerate(dump):
        if e.get("Type") == "StaticMeshComponent":
            names.setdefault(e.get("Outer"), []).append(e)
    for e in dump:
        if not _is_bp(e) or e.get("Name") not in names:
            continue
        for c in names[e["Name"]]:
            p = c.get("Properties") or {}
            mesh = _asset(p.get("StaticMesh"))
            if not mesh:
                continue
            mats = [_asset(x) for x in (p.get("OverrideMaterials") or [])]
            prof = ((p.get("BodyInstance") or {}).get("CollisionProfileName")) or None
            out.append((e["Name"], c["Name"], mesh, mats, prof))
    return out


def bind(dump, live_by_name, asset_ok, log=print):
    import unreal
    cnt = {"wanted": 0, "set": 0, "already": 0, "no_actor": 0, "not_sma": 0, "asset_missing": 0, "mats": 0, "failed": 0}
    missing = []
    for an, cn, mesh, mats, prof in wanted(dump):
        a = live_by_name.get(an)
        cnt["wanted"] += 1
        if a is None:
            cnt["no_actor"] += 1; continue
        if not isinstance(a, unreal.StaticMeshActor):
            cnt["not_sma"] += 1; continue
        comp = a.static_mesh_component
        if comp is None:
            cnt["failed"] += 1; continue
        if comp.get_editor_property("static_mesh") is not None:
            cnt["already"] += 1; continue
        if not asset_ok(mesh):
            cnt["asset_missing"] += 1; missing.append("%s:%s" % (an, mesh)); continue
        try:
            sm = unreal.load_asset(mesh)
            if sm is None:
                cnt["asset_missing"] += 1; missing.append("%s:%s" % (an, mesh)); continue
            comp.set_static_mesh(sm)
            for i, mp in enumerate(mats):
                if mp and asset_ok(mp):
                    mt = unreal.load_asset(mp)
                    if mt is not None:
                        comp.set_material(i, mt); cnt["mats"] += 1
            if prof:
                try:
                    comp.set_collision_profile_name(prof)
                except Exception:
                    pass
            cnt["set"] += 1
        except Exception as ex:
            cnt["failed"] += 1; log("bp mesh bind failed %s: %r" % (an, ex))
    if missing:
        log("BP-MESH asset missing: %s" % missing[:20])
    return cnt
