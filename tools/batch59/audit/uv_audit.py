# read-only audit: the map-own meshes mesh_uv_restore.py handles (mapsrc bundle meshes/*.json with >= 2 UV channels):
# final asset (and its _N clone, which the level's static components use) against the authored values.  No map is loaded.
# env MAPPORT_AUDIT_MAPS=a,b,c  MAPPORT_AUDIT_ROOTS=dir1:dir2 (mapsrc roots)  MAPPORT_STATUS
import unreal, os, sys, json, glob
sys.path.insert(0, os.environ.get("MAPPORT_WORK", "")); import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
sms = ue.static_mesh_lib()
def st(x):
    return (sms.get_num_uv_channels(x, 0), int(x.get_editor_property("light_map_coordinate_index")), int(x.get_editor_property("light_map_resolution")))
for M in os.environ["MAPPORT_AUDIT_MAPS"].split(","):
    md = None
    for r in os.environ["MAPPORT_AUDIT_ROOTS"].split(":"):
        if glob.glob(os.path.join(r, M, "bundle", "meshes", "*.json")): md = os.path.join(r, M, "bundle", "meshes"); break
    if not md: m("MAP %s no bundle meshes" % M); continue
    n = single = absent = 0; flags = {}
    for jf in sorted(glob.glob(os.path.join(md, "*.json"))):
        try:
            j = json.load(open(jf)); t = j.get("target"); ch = j.get("uvChannels") or []
            if not t: continue
            if len(ch) < 2: single += 1; continue
            want = len(ch); jl = int(j.get("lightMapCoordinateIndex") or 0); jr = int(j.get("lightMapResolution") or 0)
            x = unreal.load_asset(t) if ue.assets.does_asset_exist(t) or True else None
            if x is None or not isinstance(x, unreal.StaticMesh): absent += 1; continue
            n += 1; rows = [("asset", st(x))]
            c = unreal.load_asset(t + "_N") if ue.assets.does_asset_exist(t + "_N") else None
            if c is not None: rows.append(("clone", st(c)))
            fl = []
            for who, (nuv, lci, res) in rows:
                if nuv < want: fl.append("%s:CHANNELS %d<%d" % (who, nuv, want))
                if lci < 1: fl.append("%s:INDEX0" % who)
                elif lci >= nuv: fl.append("%s:INDEX>=channels" % who)
                elif jl >= 1 and lci != jl: fl.append("%s:INDEX %d!=authored %d" % (who, lci, jl))
                if jl >= 1 and jr > 0 and res != jr: fl.append("%s:RES %d!=authored %d" % (who, res, jr))
            m("MESH %s %s authored(ch=%d idx=%d res=%d) %s %s" % (M, t, want, jl, jr, " ".join("%s(ch=%d idx=%d res=%d)" % ((w,) + s) for w, s in rows), ("FLAGS " + "; ".join(fl)) if fl else "ok"))
            for f in fl: flags.setdefault(f.split(":", 1)[1].split()[0], []).append(t.rsplit("/", 1)[-1])
        except Exception as ex:
            m("ERR %s %s %r" % (M, os.path.basename(jf), ex))
    m("MAP %s meshes=%d single_channel_json=%d absent=%d %s" % (M, n, single, absent, " ".join("%s=%d[%s]" % (k, len(set(v)), ",".join(sorted(set(v))[:8])) for k, v in sorted(flags.items())) or "no flags"))
m("done")
