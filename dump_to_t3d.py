#!/usr/bin/env python3
"""dump_to_t3d.py <actors.json (source-shaped dump)> <out.t3d> [--package /Game/NoSuch/Pkg] [--selftest]

Inverse of t3d_to_dump.py: writes T3D level text from the dump-shaped export
list of an UNCOOKED-origin map (what `mapsrc.py restore` regenerates for a
mapsrc with origin=uncooked-source).  This is the build path for real
sources: mapsrc -> T3D -> the editor's level factory (import_t3d_source.py),
BSP source brushes included, on whatever engine is selected.

--selftest re-parses the written T3D with t3d_to_dump and checks that the
object graph is identical to the input (names, classes, properties, brush
polygons, references).
Pure python, no engine.
"""
import sys, os, json, re

def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'

class W(object):
    def __init__(self, ex, outpkg=None):
        self.ex = ex
        self.kids = {}
        for i, e in enumerate(ex):
            self.kids.setdefault(e.get("OuterIdx", -1), []).append(i)
        self.level = next(i for i, e in enumerate(ex) if e.get("Type") == "Level")
        self.pkg = None
        for e in ex:
            for v in (e.get("Properties") or {}).values():
                if isinstance(v, dict) and ":PersistentLevel" in str(v.get("ObjectName", "")):
                    self.pkg = re.sub(r"\.\d+$", "", v["ObjectPath"]); break
            if self.pkg: break
        self.pkg = self.pkg or "/Game/Maps/Map"
        self.leaf = self.pkg.rsplit("/", 1)[-1]
        # package path WRITTEN into the T3D.  It must not name a package that
        # exists in the content tree: an unresolved in-level reference would
        # otherwise resolve into that other map's objects and the imported
        # level could no longer be saved (cross-map private references).
        self.outpkg = outpkg or self.pkg
        self.outleaf = self.outpkg.rsplit("/", 1)[-1]

    def path(self, i):
        p = []
        while i is not None and i >= 0:
            p.append(self.ex[i]["Name"]); i = self.ex[i].get("OuterIdx", -1)
        return ".".join(reversed(p))

    def actor_of(self, i):
        while self.ex[i].get("OuterIdx", -1) not in (self.level, -1):
            i = self.ex[i]["OuterIdx"]
        return i

    def cls_of(self, i):
        return self.ex[i].get("ClassPath") or self.ex[i].get("Type")

    COMPREF = re.compile(r"(Component|^RootComponent$|^AttachParent$|^Brush$|^BrushBuilder$)")
    def ref(self, v, owner, key=""):
        m = re.search(r"^(.*)\.(\d+)$", v.get("ObjectPath") or "")
        if m and m.group(1) == self.pkg and ":PersistentLevel" in v.get("ObjectName", ""):
            j = int(m.group(2))
            # the editor writes component pointers of the same actor as bare names
            if key and self.COMPREF.search(key) and self.actor_of(j) == self.actor_of(owner) and j != self.actor_of(j):
                return q(self.ex[j]["Name"])
            return q("%s'%s.%s:%s'" % (self.cls_of(j), self.outpkg, self.outleaf, self.path(j)))
        mm = re.match(r"^([^']*)'(.*)'$", v.get("ObjectName") or "")
        cls, inner = (mm.group(1), mm.group(2)) if mm else ("Object", v.get("ObjectName", ""))
        pk = v.get("ObjectPath") or ""
        return q("%s'%s%s'" % (cls, pk, ("." + inner) if inner and not pk.endswith("." + inner) else ""))

    def val(self, v, owner, key=""):
        if isinstance(v, bool): return "True" if v else "False"
        if isinstance(v, int): return str(v)
        if isinstance(v, float): return "%.6f" % v
        if v is None: return "None"
        if isinstance(v, str): return q(v)
        if isinstance(v, list):
            return "(" + ",".join(self.val(x, owner) for x in v) + ")"
        if isinstance(v, dict):
            if "ObjectPath" in v and "ObjectName" in v and len(v) == 2:
                return self.ref(v, owner, key)
            if "SourceString" in v and "Key" in v:
                return "NSLOCTEXT(%s,%s,%s)" % (q(v.get("Namespace", "")), q(v["Key"]), q(v["SourceString"]))
            if list(v.keys()) == ["CultureInvariantString"]:
                return "INVTEXT(%s)" % q(v["CultureInvariantString"])
            return "(" + ",".join("%s=%s" % (k, self.val(x, owner)) for k, x in v.items()) + ")"
        return q(str(v))

    def props(self, i, ind, out):
        for k, v in (self.ex[i].get("Properties") or {}).items():
            if k == "CustomProperties" and isinstance(v, list):
                for line in v:
                    out.append("%sCustomProperties %s" % (ind, line))
            elif isinstance(v, list):
                if not v:
                    out.append("%s%s=()" % (ind, k))
                for n, x in enumerate(v):
                    out.append("%s%s(%d)=%s" % (ind, k, n, self.val(x, i)))
            else:
                out.append("%s%s=%s" % (ind, k, self.val(v, i, k)))

    def is_model(self, i):
        return (self.ex[i].get("Type") == "Model")

    def decl(self, i, ind, out):
        for c in self.kids.get(i, []):
            e = self.ex[c]
            if self.is_model(c):
                continue
            a = ""
            if e.get("ArchetypePath"):
                a = " Archetype=%s" % q("%s'%s'" % (self.cls_of(c), e["ArchetypePath"]))
            out.append("%sBegin Object Class=%s Name=%s%s" % (ind, self.cls_of(c), q(e["Name"]), a))
            self.decl(c, ind + "   ", out)
            out.append("%sEnd Object" % ind)

    def blocks(self, i, ind, out):
        for c in self.kids.get(i, []):
            e = self.ex[c]
            if self.is_model(c):
                out.append("%sBegin Brush Name=%s" % (ind, e["Name"]))
                polys = e.get("Polys") or []
                if polys:
                    out.append("%s   Begin PolyList" % ind)
                    for p in polys:
                        at = "".join(" %s=%s" % (k, p[k]) for k in p if k not in ("Vertices", "Origin", "Normal", "TextureU", "TextureV", "Other"))
                        out.append("%s      Begin Polygon%s" % (ind, at))
                        for k in ("Origin", "Normal", "TextureU", "TextureV"):
                            if k in p:
                                out.append("%s         %-8s %s" % (ind, k, ",".join("%+013.6f" % x for x in p[k])))
                        for vv in p.get("Vertices", []):
                            out.append("%s         Vertex   %s" % (ind, ",".join("%+013.6f" % x for x in vv)))
                        for o in p.get("Other", []):
                            out.append("%s         %s" % (ind, o))
                        out.append("%s      End Polygon" % ind)
                    out.append("%s   End PolyList" % ind)
                out.append("%sEnd Brush" % ind)
        for c in self.kids.get(i, []):
            if self.is_model(c):
                continue
            body = []
            self.blocks(c, ind + "   ", body)
            self.props(c, ind + "   ", body)
            if body:
                out.append("%sBegin Object Name=%s" % (ind, q(self.ex[c]["Name"])))
                out += body
                out.append("%sEnd Object" % ind)

    def write(self):
        out = ["Begin Map Name=%s" % self.outpkg, "   Begin Level NAME=PersistentLevel"]
        # The level factory insists that a WorldSettings actor is the FIRST actor
        # and then skips the first two (WorldSettings + builder brush) when it
        # imports into a level that already has them - which a blank map does.
        # (The editor's own export does not respect that order.)  So: world
        # settings first, the default builder brush (or a placeholder) second;
        # the world-settings properties travel in a sidecar the import leg applies.
        acts = list(self.kids.get(self.level, []))
        ws = [a for a in acts if (self.ex[a].get("Type") or "").endswith("WorldSettings")]
        bb = [a for a in acts if self.ex[a].get("Type") == "Brush"
              and str((self.ex[a].get("Properties") or {}).get("BrushType", "")).endswith("Brush_Default")]
        self.world_settings = ws[0] if ws else None
        head = ws[:1] + bb[:1]
        # The level-script actor's class lives INSIDE the source map package: naming
        # it would make the factory load that whole map (and bind references into
        # it).  The level blueprint is not representable as placed-actor text.
        own = lambda a: (self.ex[a].get("ClassPath") or "").startswith(self.pkg + ".")
        self.skipped_level_script = [self.ex[a]["Name"] for a in acts if own(a)]
        rest = [a for a in acts if a not in head and not own(a)
                and (self.ex[a].get("Type") or "") != "DefaultPhysicsVolume"]
        if not ws:
            out.append("      Begin Actor Class=/Script/Engine.WorldSettings Name=WorldSettings")
            out.append("      End Actor")
        for a in head + ([None] if not bb else []) + rest:
            if a is None:
                out.append("      Begin Actor Class=/Script/Engine.Brush Name=BuilderBrushPlaceholder")
                out.append("      End Actor")
                continue
            e = self.ex[a]
            extra = ""
            if e.get("ArchetypePath"):
                extra += " Archetype=%s" % q("%s'%s'" % (self.cls_of(a), e["ArchetypePath"]))
            if e.get("ParentActor"):
                extra += " ParentActor=%s" % e["ParentActor"]
            extra += " ExportPath=%s" % q("%s'%s.%s:PersistentLevel.%s'" % (self.cls_of(a), self.outpkg, self.outleaf, e["Name"]))
            out.append("      Begin Actor Class=%s Name=%s%s" % (self.cls_of(a), e["Name"], extra))
            self.decl(a, "         ", out)
            self.blocks(a, "         ", out)
            self.props(a, "         ", out)
            out.append("      End Actor")
        out.append("   End Level")
        for sf in self.ex[self.level].get("Surfaces") or []:
            out.append("Begin Surface"); out += ["   " + l for l in sf]; out.append("End Surface")
        out.append("End Map")
        return "\r\n".join(out) + "\r\n"

def main():
    src, dst = sys.argv[1], sys.argv[2]
    ex = json.load(open(src, encoding="utf-8"))
    outpkg = sys.argv[sys.argv.index("--package") + 1] if "--package" in sys.argv else None
    w = W(ex, outpkg)
    text = w.write()
    open(dst, "w", encoding="utf-8", newline="").write(text)
    wsi = w.world_settings
    json.dump({"class": w.cls_of(wsi), "props": ex[wsi].get("Properties") or {}} if wsi is not None else {},
              open(dst + ".worldsettings.json", "w"))
    print("t3d written: %s actors=%d bytes=%d package=%s (level-script actors not written: %s)" % (
        dst, len(w.kids.get(w.level, [])), len(text), w.pkg, w.skipped_level_script))
    if "--selftest" in sys.argv:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import t3d_to_dump as T
        pkg, objs, level, surfaces = T.parse_t3d(text)
        ex2, _ = T.to_exports(pkg, objs, level, surfaces)
        def canon(E):
            lv = next(i for i, e in enumerate(E) if e.get("Type") == "Level")
            def path(i):
                p = []
                while i is not None and i >= 0:
                    p.append(E[i]["Name"]); i = E[i].get("OuterIdx", -1)
                return ".".join(reversed(p))
            def nv(v):
                if isinstance(v, dict):
                    if "ObjectPath" in v and "ObjectName" in v and len(v) == 2:
                        m = re.search(r"\.(\d+)$", v["ObjectPath"])
                        if m and ":PersistentLevel" in v["ObjectName"]:
                            return {"$ref": path(int(m.group(1)))}
                        return {"$asset": v["ObjectPath"], "$n": v["ObjectName"].split("'")[-2] if "'" in v["ObjectName"] else v["ObjectName"]}
                    return {k: nv(x) for k, x in v.items()}
                if isinstance(v, list):
                    return [nv(x) for x in v]
                if isinstance(v, float):
                    return round(v, 4)
                return v
            return {path(i): (e.get("ClassPath"), nv(e.get("Properties") or {}), nv(e.get("Polys") or [])) for i, e in enumerate(E)}
        c1, c2 = canon(ex), canon(ex2)
        bad = [k for k in c1 if c1[k] != c2.get(k)]
        for nm in w.skipped_level_script:
            for k in [k for k in c1 if k == "PersistentLevel." + nm or k.startswith("PersistentLevel." + nm + ".")]:
                c1.pop(k)
        c2.pop("PersistentLevel.BuilderBrushPlaceholder", None); c2.pop("PersistentLevel.WorldSettings", None) if "PersistentLevel.WorldSettings" not in c1 else None
        print("selftest: objects %d -> %d, differing=%d extra=%d -> %s" % (
            len(c1), len(c2), len(bad), len(set(c2) - set(c1)), "IDENTICAL" if not bad and len(c1) == len(c2) else "DIFFERENT"))
        for k in bad[:4]:
            a, b = c1[k], c2.get(k)
            if b is None:
                print("  missing", k); continue
            for pk in a[1]:
                if a[1][pk] != b[1].get(pk):
                    print("  %s.%s: %s | %s" % (k, pk, json.dumps(a[1][pk])[:140], json.dumps(b[1].get(pk))[:140])); break
            else:
                print("  %s: class/polys differ %s | %s" % (k, a[0], b[0]))
        sys.exit(0 if not bad and len(c1) == len(c2) else 1)

if __name__ == "__main__":
    main()
