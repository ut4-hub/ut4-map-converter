"""light_guid.py - a Lightmass lighting id for converter-built meshes that no leg rebuilds.

A mesh made with build_from_static_mesh_descriptions (fast build, the default) is saved with an all-zero LightingGuid.
Lightmass exports and looks up mesh geometry by that id, so two such meshes in one level share one geometry: a mesh with
more triangles than the shared one crashes the bake (FR-Mars, nine spline bodies: "Array index out of bounds: 3510 into
an array of size 3510" = 1170 triangles read past their end), otherwise it is silently lit with the wrong shape.
Any property change on the asset runs the engine's full build, which computes the id from the mesh's own content.
Visible meshes get that from the lightmap-UV and normals steps of rebake_prep; hidden collision bodies need it here."""

def give_lighting_id(mesh, save):
    """Change the (unused: the mesh is hidden) lightmap resolution, which rebuilds the asset, and save it.
    Returns None, or the reason why the mesh still has no lighting id."""
    try:
        want = 4 if int(mesh.get_editor_property("light_map_resolution")) != 4 else 8
        mesh.set_editor_property("light_map_resolution", want)
        if int(mesh.get_editor_property("light_map_resolution")) != want:
            return "light_map_resolution did not change"
        save(mesh.get_path_name().split(".")[0])
    except Exception as ex:
        return repr(ex)
    return None

def verdict(done, bad):
    return "LIGHT-ID-CHECK %s hidden_meshes=%d%s" % ("FAIL" if bad else "OK", done, (" without an id: " + ", ".join(bad[:8])) if bad else "")
