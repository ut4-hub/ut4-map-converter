using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using CUE4Parse.FileProvider;
using CUE4Parse.UE4.Assets;
using CUE4Parse.UE4.Assets.Exports;
using CUE4Parse.UE4.Assets.Exports.Material;
using CUE4Parse.UE4.Assets.Exports.StaticMesh;
using CUE4Parse.UE4.Assets.Exports.Texture;
using CUE4Parse.UE4.Objects.UObject;
using CUE4Parse.UE4.Versions;
using CUE4Parse.Compression;
using CUE4Parse_Conversion.Textures;
using Newtonsoft.Json;
using SkiaSharp;

class UmapDump
{
    static DefaultFileProvider Mount(string dir)
    {
        var zlib = Environment.GetEnvironmentVariable("ZLIBNG_PATH");
        if (!string.IsNullOrEmpty(zlib))
        {
            ZlibHelper.Initialize(zlib);
            Console.Error.WriteLine($"ZlibHelper initialized from {zlib}");
        }
        var egameStr = Environment.GetEnvironmentVariable("UE_EGAME") ?? "GAME_UE4_15";
        var egame = (EGame) Enum.Parse(typeof(EGame), egameStr);
        Console.Error.WriteLine($"EGame: {egame}");
        var provider = new DefaultFileProvider(dir, SearchOption.TopDirectoryOnly, true,
            new VersionContainer(egame));
        provider.Initialize();
        provider.Mount();
        Console.Error.WriteLine($"Mounted. {provider.Files.Count} files visible.");
        return provider;
    }

    // Resolve the map umap inside the pak.  Community paks are frequently
    // renamed for release (e.g. FR-RAILROADS-WindowsNoEditor.pak contains
    // FR-RAILTWO.umap), so an exact/substring name match can fail.  Fallback:
    // if the pak carries exactly ONE .umap, that is unambiguously the map.
    static string FindUmap(DefaultFileProvider provider, string want)
    {
        var key = provider.Files.Keys.FirstOrDefault(k =>
            k.EndsWith(".umap", StringComparison.OrdinalIgnoreCase) &&
            k.Contains(want, StringComparison.OrdinalIgnoreCase));
        if (key != null) return key;
        var umaps = provider.Files.Keys
            .Where(k => k.EndsWith(".umap", StringComparison.OrdinalIgnoreCase))
            .ToList();
        if (umaps.Count == 1)
        {
            Console.Error.WriteLine(
                $"WARN: no umap matching '{want}'; pak has exactly one umap - using {umaps[0]}");
            return umaps[0];
        }
        Console.Error.WriteLine(umaps.Count == 0
            ? "Could not find umap (pak has none). Sample keys:"
            : $"Could not find umap matching '{want}' and pak has {umaps.Count} umaps (ambiguous):");
        foreach (var k in (umaps.Count > 0 ? umaps.Take(40) : provider.Files.Keys.Take(40)))
            Console.Error.WriteLine("  " + k);
        Environment.Exit(2);
        return null;
    }

    static void Main(string[] args)
    {
        if (args.Length > 0 && args[0] == "recover")
        {
            Recover(args[1], args[2], args.Skip(3).ToArray());
            return;
        }
        if (args.Length > 0 && args[0] == "landheights")
        {
            // landheights <dirWithPak> <umapNameSubstr> <out.json>
            var prov = Mount(args[1]);
            var mk = FindUmap(prov, args[2]);
            var mp = prov.LoadPackage(mk);
            var exps = mp.GetExports().ToArray();
            var texByName = new Dictionary<string, UTexture2D>();
            foreach (var ex in exps)
                if (ex is UTexture2D t2) texByName[t2.Name] = t2;
            var bmpCache = new Dictionary<string, SKBitmap>();
            var comps = new List<Dictionary<string, object>>();
            double[] rootLoc = { 0, 0, 0 }; double[] rootScale = { 100, 100, 100 };
            foreach (var ex in exps)
            {
                if (ex.ExportType == "SceneComponent" && ex.Name == "RootComponent0" &&
                    ex.Outer != null && ex.Outer.Name.StartsWith("Landscape"))
                {
                    var rl = ex.GetOrDefault<CUE4Parse.UE4.Objects.Core.Math.FVector>("RelativeLocation");
                    var rs = ex.GetOrDefault<CUE4Parse.UE4.Objects.Core.Math.FVector>("RelativeScale3D",
                        new CUE4Parse.UE4.Objects.Core.Math.FVector(100, 100, 100));
                    rootLoc = new double[] { rl.X, rl.Y, rl.Z };
                    rootScale = new double[] { rs.X, rs.Y, rs.Z };
                }
                if (ex.ExportType != "LandscapeComponent") continue;
                int size = ex.GetOrDefault<int>("ComponentSizeQuads", 31);
                int bx = ex.GetOrDefault<int>("SectionBaseX", 0);
                int by = ex.GetOrDefault<int>("SectionBaseY", 0);
                var hsb = ex.GetOrDefault<CUE4Parse.UE4.Objects.Core.Math.FVector4>("HeightmapScaleBias");
                var hmRef = ex.GetOrDefault<CUE4Parse.UE4.Assets.Exports.UObject>("HeightmapTexture");
                if (hmRef == null) { Console.Error.WriteLine($"  {ex.Name}: no heightmap"); continue; }
                if (!bmpCache.TryGetValue(hmRef.Name, out var bmp))
                {
                    if (!(hmRef is UTexture2D hmt)) { Console.Error.WriteLine($"  {ex.Name}: heightmap not Texture2D"); continue; }
                    bmp = hmt.Decode();
                    if (bmp == null) { Console.Error.WriteLine($"  {ex.Name}: decode failed"); continue; }
                    bmpCache[hmRef.Name] = bmp;
                }
                int w = bmp.Width, h = bmp.Height;
                int tx0 = (int) Math.Round(hsb.Z * w);
                int ty0 = (int) Math.Round(hsb.W * h);
                int n = size + 1;
                var rows = new int[n][];
                for (int y = 0; y < n; y++)
                {
                    rows[y] = new int[n];
                    for (int x = 0; x < n; x++)
                    {
                        var c = bmp.GetPixel(Math.Min(tx0 + x, w - 1), Math.Min(ty0 + y, h - 1));
                        rows[y][x] = (c.Red << 8) | c.Green;
                    }
                }
                comps.Add(new Dictionary<string, object> {
                    { "bx", bx }, { "by", by }, { "size", size }, { "heights", rows },
                    { "tex", hmRef.Name }
                });
                Console.Error.WriteLine($"  {ex.Name}: base=({bx},{by}) hm={hmRef.Name} {w}x{h} bias=({hsb.Z:F4},{hsb.W:F4})");
            }
            File.WriteAllText(args[3], JsonConvert.SerializeObject(new {
                rootLoc, rootScale, comps
            }));
            Console.Error.WriteLine($"landheights: {comps.Count} components -> {args[3]}");
            return;
        }
        if (args.Length > 0 && args[0] == "savepkg")
        {
            // savepkg <dirWithPak> <outDir> <pkgPath1> [...] - write raw package bytes
            var prov = Mount(args[1]);
            Directory.CreateDirectory(args[2]);
            foreach (var gp in args.Skip(3))
            {
                var relp = gp.StartsWith("/Game/") ? gp.Substring("/Game/".Length) : gp;
                var k2 = prov.Files.Keys.FirstOrDefault(k =>
                    k.EndsWith("/" + relp + ".uasset", StringComparison.OrdinalIgnoreCase) ||
                    k.Equals("UnrealTournament/Content/" + relp + ".uasset", StringComparison.OrdinalIgnoreCase));
                if (k2 == null) { Console.Error.WriteLine($"NOT-IN-PAK {gp}"); continue; }
                foreach (var ext in new[] { "", "exp", "bulk" })
                {
                    var kk = ext == "" ? k2 : k2.Substring(0, k2.Length - "asset".Length) + ext;
                    if (!prov.Files.ContainsKey(kk)) continue;
                    var data = prov.Files[kk].Read();
                    var of = Path.Combine(args[2], Path.GetFileName(kk));
                    File.WriteAllBytes(of, data);
                    Console.Error.WriteLine($"saved {of} ({data.Length})");
                }
            }
            return;
        }
        if (args.Length > 0 && args[0] == "dumppkg")
        {
            // dumppkg <dirWithPak> <outDir> <pkgPath1> [pkgPath2 ...]
            // Dumps ALL exports of each package (BodySetup collision, material
            // params, mesh props) as JSON - authored-truth reference for the
            // conversion pipeline.
            var prov = Mount(args[1]);
            Directory.CreateDirectory(args[2]);
            foreach (var gp in args.Skip(3))
            {
                var relp = gp.StartsWith("/Game/") ? gp.Substring("/Game/".Length) : gp;
                var k2 = prov.Files.Keys.FirstOrDefault(k =>
                    k.EndsWith("/" + relp + ".uasset", StringComparison.OrdinalIgnoreCase) ||
                    k.Equals("UnrealTournament/Content/" + relp + ".uasset", StringComparison.OrdinalIgnoreCase));
                if (k2 == null) { Console.Error.WriteLine($"NOT-IN-PAK {gp}"); continue; }
                try
                {
                    var p2 = prov.LoadPackage(k2);
                    var outf = Path.Combine(args[2], relp.Replace('/', '_') + ".json");
                    File.WriteAllText(outf, JsonConvert.SerializeObject(p2.GetExports().ToArray(), Formatting.Indented));
                    Console.Error.WriteLine($"dumped {gp}");
                }
                catch (Exception ex) { Console.Error.WriteLine($"LOAD-FAIL {gp}: {ex.Message}"); }
            }
            return;
        }
        // default mode: dump actor JSON. args: <dirWithPak> <umapNameSubstr> <outJson>
        var dir = args[0];
        var want = args[1];
        var outJson = args[2];
        var provider = Mount(dir);
        var key = FindUmap(provider, want);
        Console.Error.WriteLine($"Loading package key: {key}");
        var pkg = provider.LoadPackage(key);
        var exports = pkg.GetExports().ToArray();
        Console.Error.WriteLine($"Exports: {exports.Length}");
        File.WriteAllText(outJson, JsonConvert.SerializeObject(exports, Formatting.Indented));
        Console.Error.WriteLine($"Wrote {outJson}");
    }

    // recover <dirWithPak> <outDir> <pkgPath1> [pkgPath2 ...]
    // Exports, for each /Game/... package found in the pak:
    //   UStaticMesh    -> meshes/<Name>.json   (geometry+uv+normals+sections+materials)
    //   UTexture2D     -> textures/<Name>.png  (+ .meta.json with srgb/target path)
    //   UMaterial*     -> materials/<Name>.json (full property dump + texture refs)
    // plus manifest.json mapping asset name -> original /Game path + kind.
    static void Recover(string dir, string outDir, string[] pkgPaths)
    {
        var provider = Mount(dir);
        Directory.CreateDirectory(Path.Combine(outDir, "meshes"));
        Directory.CreateDirectory(Path.Combine(outDir, "textures"));
        Directory.CreateDirectory(Path.Combine(outDir, "materials"));
        var manifest = new List<Dictionary<string, object>>();

        foreach (var gamePath in pkgPaths)
        {
            var rel = gamePath.StartsWith("/Game/") ? gamePath.Substring("/Game/".Length) : gamePath;
            var key = provider.Files.Keys.FirstOrDefault(k =>
                k.EndsWith("/" + rel + ".uasset", StringComparison.OrdinalIgnoreCase) ||
                k.Equals("UnrealTournament/Content/" + rel + ".uasset", StringComparison.OrdinalIgnoreCase));
            if (key == null)
            {
                Console.Error.WriteLine($"NOT-IN-PAK {gamePath}");
                manifest.Add(new Dictionary<string, object> { { "path", gamePath }, { "kind", "missing" } });
                continue;
            }
            Console.Error.WriteLine($"loading {key}");
            IPackage pkg;
            try { pkg = provider.LoadPackage(key); }
            catch (Exception ex)
            {
                Console.Error.WriteLine($"LOAD-FAIL {gamePath}: {ex.Message}");
                continue;
            }
            foreach (var exp in pkg.GetExports())
            {
                try
                {
                    switch (exp)
                    {
                        case UStaticMesh sm:
                            ExportMesh(sm, gamePath, outDir, manifest);
                            break;
                        case UTexture2D tex:
                            ExportTexture(tex, gamePath, outDir, manifest);
                            break;
                        case UMaterialInterface mat:
                            ExportMaterial(mat, pkg, gamePath, outDir, manifest);
                            break;
                        default:
                            Console.Error.WriteLine($"  skip export {exp.ExportType} {exp.Name}");
                            break;
                    }
                }
                catch (Exception ex)
                {
                    Console.Error.WriteLine($"EXPORT-FAIL {exp.Name}: {ex}");
                }
            }
        }
        File.WriteAllText(Path.Combine(outDir, "manifest.json"),
            JsonConvert.SerializeObject(manifest, Formatting.Indented));
        Console.Error.WriteLine($"manifest: {manifest.Count} entries");
    }

    static void ExportMesh(UStaticMesh sm, string gamePath, string outDir, List<Dictionary<string, object>> manifest)
    {
        var lod = sm.RenderData?.LODs?.FirstOrDefault(l => l?.PositionVertexBuffer != null && l.IndexBuffer != null);
        if (lod == null) { Console.Error.WriteLine($"  mesh {sm.Name}: no usable LOD"); return; }
        var pos = lod.PositionVertexBuffer!.Verts;
        var uvItems = lod.VertexBuffer?.UV;
        var idx = lod.IndexBuffer!;
        var indices = new int[idx.Length];
        for (int i = 0; i < idx.Length; i++) indices[i] = (int) idx[i];

        var positions = pos.Select(v => new[] { v.X, v.Y, v.Z }).ToArray();
        float[][] normals = null, uvs = null;
        if (uvItems != null && uvItems.Length == pos.Length)
        {
            normals = uvItems.Select(u => { var n = (CUE4Parse.UE4.Objects.Core.Math.FVector) u.Normal[2]; return new[] { n.X, n.Y, n.Z }; }).ToArray();
            uvs = uvItems.Select(u => new[] { u.UV[0].U, u.UV[0].V }).ToArray();
        }
        var sections = lod.Sections.Select(s => new Dictionary<string, object> {
            { "materialIndex", s.MaterialIndex }, { "firstIndex", s.FirstIndex }, { "numTriangles", s.NumTriangles }
        }).ToArray();
        var mats = (sm.Materials ?? Array.Empty<ResolvedObject>())
            .Select(m => m?.GetPathName() ?? "").ToArray();
        // 4.15 cooked meshes: StaticMaterials MaterialInterface refs often fail to
        // resolve (mats all empty) even though the package IMPORT TABLE carries the
        // slot materials (e.g. HorusObelisk -> /Game/Substance/Hieroglyfs).  Fall
        // back to material-classed imports in import-table order so the editor leg
        // can bind original slot materials instead of a generic default.
        if ((mats.Length == 0 || mats.All(string.IsNullOrEmpty)) && sm.Owner is Package op)
        {
            var fallback = new List<string>();
            foreach (var imp in op.ImportMap)
            {
                var cls = imp.ClassName.Text;
                if (cls != "Material" && cls != "MaterialInstanceConstant" && cls != "MaterialInstanceDynamic") continue;
                var outerIdx = imp.OuterIndex; string pkgName = null;
                while (!outerIdx.IsNull)
                {
                    var o = op.ImportMap[-outerIdx.Index - 1];
                    pkgName = o.ObjectName.Text; outerIdx = o.OuterIndex;
                }
                if (pkgName != null) fallback.Add(pkgName + "." + imp.ObjectName.Text);
            }
            if (fallback.Count > 0)
            {
                mats = fallback.ToArray();
                Console.Error.WriteLine($"  mesh {sm.Name}: slot materials from IMPORT TABLE ({string.Join(",", fallback)})");
            }
        }
        var outFile = Path.Combine(outDir, "meshes", sm.Name + ".json");
        File.WriteAllText(outFile, JsonConvert.SerializeObject(new {
            name = sm.Name, target = gamePath, positions, normals, uvs, indices, sections, materials = mats
        }));
        Console.Error.WriteLine($"  mesh {sm.Name}: {positions.Length} verts {indices.Length/3} tris {mats.Length} mats");
        manifest.Add(new Dictionary<string, object> { { "path", gamePath }, { "kind", "mesh" }, { "file", "meshes/" + sm.Name + ".json" }, { "name", sm.Name } });
    }

    static void ExportTexture(UTexture2D tex, string gamePath, string outDir, List<Dictionary<string, object>> manifest)
    {
        var bmp = tex.Decode();
        if (bmp == null) { Console.Error.WriteLine($"  texture {tex.Name}: decode failed"); return; }
        var png = Path.Combine(outDir, "textures", tex.Name + ".png");
        using (var fs = File.OpenWrite(png))
            bmp.Encode(SKEncodedImageFormat.Png, 100).SaveTo(fs);
        File.WriteAllText(png + ".meta.json", JsonConvert.SerializeObject(new {
            name = tex.Name, target = gamePath, srgb = tex.SRGB,
            compression = tex.CompressionSettings.ToString(), width = bmp.Width, height = bmp.Height
        }));
        Console.Error.WriteLine($"  texture {tex.Name}: {bmp.Width}x{bmp.Height} srgb={tex.SRGB}");
        manifest.Add(new Dictionary<string, object> { { "path", gamePath }, { "kind", "texture" }, { "file", "textures/" + tex.Name + ".png" }, { "name", tex.Name } });
    }

    static void ExportMaterial(UMaterialInterface mat, IPackage pkg, string gamePath, string outDir, List<Dictionary<string, object>> manifest)
    {
        // texture references from the package import table (external) - the editor leg
        // resolves each against stock content first, then recovered textures
        var texRefs = new List<string>();
        if (pkg is Package p)
        {
            foreach (var imp in p.ImportMap)
            {
                if (imp.ClassName.Text != "Texture2D" && imp.ClassName.Text != "TextureCube") continue;
                // walk outer chain to find the package name
                var outerIdx = imp.OuterIndex;
                string pkgName = null;
                while (!outerIdx.IsNull)
                {
                    var o = p.ImportMap[-outerIdx.Index - 1];
                    pkgName = o.ObjectName.Text;
                    outerIdx = o.OuterIndex;
                }
                if (pkgName != null) texRefs.Add(pkgName + "." + imp.ObjectName.Text);
            }
        }
        var outFile = Path.Combine(outDir, "materials", mat.Name + ".json");
        File.WriteAllText(outFile, JsonConvert.SerializeObject(new {
            name = mat.Name, target = gamePath, type = mat.ExportType,
            textureRefs = texRefs.Distinct().ToArray(),
            properties = mat
        }, Formatting.Indented, new JsonSerializerSettings { ReferenceLoopHandling = ReferenceLoopHandling.Ignore, Error = (s, e) => e.ErrorContext.Handled = true }));
        Console.Error.WriteLine($"  material {mat.Name} ({mat.ExportType}) texrefs={texRefs.Count}");
        manifest.Add(new Dictionary<string, object> { { "path", gamePath }, { "kind", "material" }, { "file", "materials/" + mat.Name + ".json" }, { "name", mat.Name } });
    }
}
