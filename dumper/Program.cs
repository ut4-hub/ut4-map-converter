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
    static DefaultFileProvider Mount(string dir, string egameOverride = null)
    {
        var zlib = Environment.GetEnvironmentVariable("ZLIBNG_PATH");
        if (!string.IsNullOrEmpty(zlib))
        {
            ZlibHelper.Initialize(zlib);
            Console.Error.WriteLine($"ZlibHelper initialized from {zlib}");
        }
        var egameStr = egameOverride ?? Environment.GetEnvironmentVariable("UE_EGAME") ?? "GAME_UE4_15";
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
        if (args.Length > 0 && args[0] == "levelfuncs")
        {
            // levelfuncs <dirWithPak> <umapNameSubstr> <out.json>
            // The level blueprint's Function exports with their Kismet bytecode (the level-event file lvl_triggers.py turns into
            // door proofs).  Writes [] when the level has none.
            var prov = Mount(args[1]);
            prov.ReadScriptData = true;
            var mk = FindUmap(prov, args[2]);
            var mp = prov.LoadPackage(mk);
            var fx = mp.GetExports().Where(e => e.ExportType == "Function" || e.ExportType == "BlueprintGeneratedClass" || e.ExportType == "LevelScriptBlueprint").ToArray();
            File.WriteAllText(args[3], JsonConvert.SerializeObject(fx, new JsonSerializerSettings { Formatting = Formatting.Indented, MaxDepth = 64, ReferenceLoopHandling = ReferenceLoopHandling.Ignore }));
            Console.Error.WriteLine($"levelfuncs: {fx.Length} exports");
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
            // A Landscape root without RelativeScale3D has the CLASS DEFAULT 128,128,256 (ALandscapeProxy's constructor),
            // not 100,100,100 (FR-City: 12 components ended at x 189 instead of 9009).  This json still carries ONE
            // root and no rotation: import_landscape.py takes every component's own actor transform from the level
            // dump (landscape_xform.py) and uses these two only when there is no dump.
            double[] rootLoc = { 0, 0, 0 }; double[] rootScale = { 128, 128, 256 };
            foreach (var ex in exps)
            {
                if (ex.ExportType == "SceneComponent" && ex.Name == "RootComponent0" &&
                    ex.Outer != null && (ex.Outer.ExportType.StartsWith("Landscape") || ex.Outer.Name.StartsWith("Landscape")))
                {
                    var rl = ex.GetOrDefault<CUE4Parse.UE4.Objects.Core.Math.FVector>("RelativeLocation");
                    var rs = ex.GetOrDefault<CUE4Parse.UE4.Objects.Core.Math.FVector>("RelativeScale3D",
                        new CUE4Parse.UE4.Objects.Core.Math.FVector(128, 128, 256));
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
        if (args.Length > 0 && args[0] == "extractall")
        {
            // extractall <dirWithPak> <outDir>
            // Engine-independent raw material for mapsrc: EVERY package in the
            // pak.  Meshes/textures/materials go through the recover exporters
            // (neutral geometry JSON / PNG / param JSON); every package whose
            // exports are of any other kind (Blueprint classes, particle
            // systems, sound cues, curves, ...) is dumped as full property
            // JSON under other/, so nothing in the pak is left unrepresented.
            var prov = Mount(args[1]);
            var outDir2 = args[2];
            var all = prov.Files.Values
                .Where(f => f.Path.EndsWith(".uasset", StringComparison.OrdinalIgnoreCase))
                .Select(f => f.Path).Distinct().OrderBy(x => x).ToList();
            var game = new List<string>();
            foreach (var path in all)
            {
                var noext = path.Substring(0, path.Length - ".uasset".Length);
                int ci = noext.IndexOf("Content/", StringComparison.OrdinalIgnoreCase);
                game.Add(ci >= 0 ? "/Game/" + noext.Substring(ci + "Content/".Length) : noext);
            }
            Console.Error.WriteLine($"extractall: {game.Count} packages");
            Recover(args[1], outDir2, game.ToArray());
            Directory.CreateDirectory(Path.Combine(outDir2, "other"));
            var inv = new List<Dictionary<string, object>>();
            for (int i = 0; i < all.Count; i++)
            {
                try
                {
                    var pk = prov.LoadPackage(all[i]);
                    var exps = pk.GetExports().ToArray();
                    var kinds = exps.Select(e => e.ExportType).Distinct().OrderBy(x => x).ToArray();
                    bool neutral = exps.Any(e => e is UStaticMesh || e is UTexture2D || e is UMaterialInterface);
                    string other = null;
                    if (!neutral)
                    {
                        other = "other/" + game[i].TrimStart('/').Replace('/', '_') + ".json";
                        File.WriteAllText(Path.Combine(outDir2, other), JsonConvert.SerializeObject(exps, Formatting.Indented));
                    }
                    inv.Add(new Dictionary<string, object> { { "path", game[i] }, { "exports", kinds }, { "other", other } });
                }
                catch (Exception ex)
                {
                    inv.Add(new Dictionary<string, object> { { "path", game[i] }, { "error", ex.Message } });
                }
            }
            File.WriteAllText(Path.Combine(outDir2, "packages.json"), JsonConvert.SerializeObject(inv, Formatting.Indented));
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
        if (args.Length > 0 && args[0] == "census")
        {
            // census <mapPakDir> <basePakDir|-> <out.json>
            //
            // COMPLETENESS-CENSUS support (self_audit leg): full accounting of
            // every bit the original map could draw from, on BOTH sides:
            //   * MAP PAK side: every package in the community pak, with its
            //     export inventory (name,class) + its package imports.
            //   * BASE side: BFS every external /Game//Engine reference through
            //     the ORIGINAL-era base client pak (basePakDir; env
            //     UE_BASE_EGAME, default GAME_UE4_16 for the final 4.15 build)
            //     so the whole original reference graph is enumerated.
            // Every graph node is classified by source: mappak / base415 /
            // MISSING (resolves from neither = a true loss) / loadfail.
            // Output: one JSON consumed by audit_census.py.
            Census(args[1], args[2], args[3]);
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
        // Annotate every export with its TRUE class / archetype / outer taken
        // from the package tables.  CUE4Parse reports actors whose class lives
        // outside the pak (every stock Blueprint instance) as bare "UObject"
        // with no class, which forced downstream legs to GUESS the class from
        // the object name.  The export table always carries the real class
        // import path (+ the archetype since UE4.14), so emit them:
        //   ClassPath      /Game/.../BP_Foo.BP_Foo_C   or /Script/Engine.PointLight
        //   ArchetypePath  the object template (CDO or component template)
        //   OuterIdx       export index of the outer (-1 = package root)
        //   Flags          raw EObjectFlags
        // through a temporary file, never one string: a level with about 10,000 exports serialises past .NET's string limit ("Out of memory", CTF-Hex)
        Newtonsoft.Json.Linq.JArray arr;
        var tmp = outJson + ".tmp";
        using (var w = new JsonTextWriter(new StreamWriter(tmp))) JsonSerializer.CreateDefault().Serialize(w, exports);
        using (var r = new JsonTextReader(new StreamReader(tmp))) arr = Newtonsoft.Json.Linq.JArray.Load(r);
        File.Delete(tmp);
        if (pkg is Package lp)
        {
            int n = Math.Min(lp.ExportMap.Length, arr.Count);
            for (int i = 0; i < n; i++)
            {
                var ex = lp.ExportMap[i];
                if (!(arr[i] is Newtonsoft.Json.Linq.JObject jo)) continue;
                jo["ClassPath"] = IndexPath(lp, ex.ClassIndex);
                jo["ArchetypePath"] = IndexPath(lp, ex.TemplateIndex);
                jo["OuterIdx"] = (ex.OuterIndex != null && ex.OuterIndex.IsExport) ? ex.OuterIndex.Index - 1 : -1;
                jo["Flags"] = ex.ObjectFlags;
            }
        }
        using (var w = new JsonTextWriter(new StreamWriter(outJson)) { Formatting = Formatting.Indented }) arr.WriteTo(w);
        Console.Error.WriteLine($"Wrote {outJson}");
    }

    // Full object path of a package index, walked through the import/export
    // tables WITHOUT loading the referenced package (works for classes that
    // only exist in the base pak): "<package>.<outer>.<object>".
    static string IndexPath(Package p, CUE4Parse.UE4.Objects.UObject.FPackageIndex idx)
    {
        if (idx == null || idx.IsNull) return null;
        var parts = new List<string>();
        var cur = idx;
        int guard = 0;
        bool rootIsExport = false;
        while (cur != null && !cur.IsNull && guard++ < 64)
        {
            if (cur.IsImport)
            {
                int ii = -cur.Index - 1;
                if (ii < 0 || ii >= p.ImportMap.Length) break;
                var im = p.ImportMap[ii];
                parts.Add(im.ObjectName.Text);
                cur = im.OuterIndex;
                rootIsExport = false;
            }
            else
            {
                int ei = cur.Index - 1;
                if (ei < 0 || ei >= p.ExportMap.Length) break;
                var e = p.ExportMap[ei];
                parts.Add(e.ObjectName.Text);
                cur = e.OuterIndex;
                rootIsExport = true;
            }
        }
        if (rootIsExport) parts.Add(p.Name.StartsWith("/") ? p.Name : "/" + p.Name);
        parts.Reverse();
        return string.Join(".", parts);
    }

    // ---- census helpers ----------------------------------------------------

    static string GamePathOfKey(string key)
    {
        // "UnrealTournament/Content/X.uasset" -> "/Game/X";  "Engine/Content/X.umap" -> "/Engine/X"
        var k = key;
        foreach (var ext in new[] { ".uasset", ".umap" })
            if (k.EndsWith(ext, StringComparison.OrdinalIgnoreCase))
                k = k.Substring(0, k.Length - ext.Length);
        if (k.StartsWith("UnrealTournament/Content/", StringComparison.OrdinalIgnoreCase))
            return "/Game/" + k.Substring("UnrealTournament/Content/".Length);
        if (k.StartsWith("Engine/Content/", StringComparison.OrdinalIgnoreCase))
            return "/Engine/" + k.Substring("Engine/Content/".Length);
        return "/" + k;   // unknown mount root - keep visible, never silently drop
    }

    static Dictionary<string, string> PkgIndexOf(DefaultFileProvider prov)
    {
        // lowercase /Game//Engine package path -> pak file key (.uasset or .umap)
        var d = new Dictionary<string, string>();
        foreach (var key in prov.Files.Keys)
        {
            if (!key.EndsWith(".uasset", StringComparison.OrdinalIgnoreCase) &&
                !key.EndsWith(".umap", StringComparison.OrdinalIgnoreCase)) continue;
            var gp = GamePathOfKey(key).ToLowerInvariant();
            if (!d.ContainsKey(gp)) d[gp] = key;
        }
        return d;
    }

    static List<string> PackageImportsOf(IPackage pkg)
    {
        var outp = new List<string>();
        if (pkg is Package p)
        {
            foreach (var imp in p.ImportMap)
            {
                if (imp.ClassName.Text != "Package") continue;
                if (imp.OuterIndex != null && !imp.OuterIndex.IsNull) continue;
                var n = imp.ObjectName.Text;
                if (!string.IsNullOrEmpty(n)) outp.Add(n);
            }
        }
        return outp.Distinct().ToList();
    }

    static object ExportInventoryOf(IPackage pkg)
    {
        var list = new List<object>();
        if (pkg is Package p)
        {
            foreach (var e in p.ExportMap)
            {
                string cls = e.ClassName;
                if (string.IsNullOrEmpty(cls))
                {
                    var ci = e.ClassIndex;
                    if (ci.IsImport) cls = p.ImportMap[-ci.Index - 1].ObjectName.Text;
                    else if (ci.IsExport) cls = p.ExportMap[ci.Index - 1].ObjectName.Text;
                    else cls = "UClass";
                }
                list.Add(new { name = e.ObjectName.Text, cls });
            }
        }
        return list;
    }

    static void Census(string mapPakDir, string basePakDir, string outJson)
    {
        var mapProv = Mount(mapPakDir);
        var mapIdx = PkgIndexOf(mapProv);
        DefaultFileProvider baseProv = null;
        Dictionary<string, string> baseIdx = null;
        if (basePakDir != "-")
        {
            var baseGame = Environment.GetEnvironmentVariable("UE_BASE_EGAME") ?? "GAME_UE4_16";
            baseProv = Mount(basePakDir, baseGame);
            baseIdx = PkgIndexOf(baseProv);
        }

        var mappak = new Dictionary<string, object>();          // pkg -> {exports, imports}
        var graph = new Dictionary<string, object>();           // pkg -> {source, imports}
        var queue = new Queue<string>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        foreach (var kv in mapIdx)
        {
            var gp = GamePathOfKey(kv.Value);
            List<string> imports = new List<string>();
            object exports = new List<object>();
            try
            {
                var pkg = mapProv.LoadPackage(kv.Value);
                imports = PackageImportsOf(pkg);
                exports = ExportInventoryOf(pkg);
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine($"MAPPAK-LOADFAIL {gp}: {ex.Message}");
                mappak[gp] = new { error = ex.Message };
                graph[gp] = new { source = "mappak-loadfail", imports = new List<string>() };
                seen.Add(gp);
                continue;
            }
            mappak[gp] = new { exports, imports };
            graph[gp] = new { source = "mappak", imports };
            seen.Add(gp);
            foreach (var im in imports)
                if ((im.StartsWith("/Game/") || im.StartsWith("/Engine/")) && seen.Add(im))
                    queue.Enqueue(im);
        }
        Console.Error.WriteLine($"census: {mappak.Count} map-pak packages, walking base refs...");

        int nBase = 0, nMissing = 0, nFail = 0;
        while (queue.Count > 0)
        {
            var gp = queue.Dequeue();
            var lgp = gp.ToLowerInvariant();
            if (mapIdx.ContainsKey(lgp)) continue;              // already covered above
            if (baseIdx == null || !baseIdx.TryGetValue(lgp, out var key))
            {
                graph[gp] = new { source = "MISSING", imports = new List<string>() };
                nMissing++;
                continue;
            }
            try
            {
                var pkg = baseProv.LoadPackage(key);
                var imports = PackageImportsOf(pkg);
                graph[gp] = new { source = "base415", imports };
                nBase++;
                foreach (var im in imports)
                    if ((im.StartsWith("/Game/") || im.StartsWith("/Engine/")) && seen.Add(im))
                        queue.Enqueue(im);
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine($"BASE-LOADFAIL {gp}: {ex.Message}");
                graph[gp] = new { source = "base415-loadfail", imports = new List<string>() };
                nFail++;
            }
            if ((nBase + nMissing + nFail) % 500 == 0)
                Console.Error.WriteLine($"  ...walked {nBase + nMissing + nFail} base refs (queue {queue.Count})");
        }

        File.WriteAllText(outJson, JsonConvert.SerializeObject(new
        {
            mapPakDir, basePakDir,
            mappak_packages = mappak.Count,
            base_walked = nBase, missing = nMissing, base_loadfail = nFail,
            mappak, graph
        }, Formatting.Indented));
        Console.Error.WriteLine(
            $"census: wrote {outJson}  mappak={mappak.Count} base415={nBase} MISSING={nMissing} loadfail={nFail}");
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
                        case UTextureCube cube:
                            ExportTextureCube(cube, gamePath, outDir, manifest);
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

    // Two packages of one map can hold an asset with the SAME short name (/Game/RestrictedAssets/.../M_Glass and
    // /Game/StarterContent/.../M_Glass).  The first package that claims a name keeps the file name every earlier build used
    // (<Name>.json / <Name>.png); every further package with that name gets <Name>__<8 hex of sha1(package path)>.  The manifest
    // "file" always says which file holds which package path.  A map without such a clash is written exactly as before.
    static readonly Dictionary<string, string> NameClaims = new Dictionary<string, string>();
    static string UniqueName(string outDir, string kind, string name, string gamePath)
    {
        var key = outDir + "|" + kind + "|" + name;
        if (!NameClaims.TryGetValue(key, out var first)) { NameClaims[key] = gamePath; return name; }
        if (first == gamePath) return name;
        using (var sha = System.Security.Cryptography.SHA1.Create())
        {
            var h = sha.ComputeHash(System.Text.Encoding.UTF8.GetBytes(gamePath));
            return name + "__" + BitConverter.ToString(h, 0, 4).Replace("-", "").ToLowerInvariant();
        }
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
        // v2 additions (mapsrc): EVERY uv channel (channel 0 alone loses the
        // authored lightmap unwrap), tangents, vertex colours, the lightmap
        // settings and the authored simple collision (BodySetup AggGeom).
        float[][][] uvChannels = null; float[][] tangents = null; int[][] colors = null;
        if (uvItems != null && uvItems.Length == pos.Length && uvItems.Length > 0)
        {
            int nch = uvItems[0].UV.Length;
            uvChannels = new float[nch][][];
            for (int c = 0; c < nch; c++)
                uvChannels[c] = uvItems.Select(u => c < u.UV.Length ? new[] { u.UV[c].U, u.UV[c].V } : new[] { 0f, 0f }).ToArray();
            tangents = uvItems.Select(u => { var t = (CUE4Parse.UE4.Objects.Core.Math.FVector) u.Normal[0]; return new[] { t.X, t.Y, t.Z }; }).ToArray();
        }
        var cvb = lod.ColorVertexBuffer;
        if (cvb != null && cvb.Data != null && cvb.Data.Length == pos.Length)
            colors = cvb.Data.Select(c => new[] { (int) c.R, (int) c.G, (int) c.B, (int) c.A }).ToArray();
        object collision = null;
        try
        {
            var bs = sm.BodySetup?.Load<UObject>();
            if (bs != null)
                collision = Newtonsoft.Json.Linq.JToken.Parse(JsonConvert.SerializeObject(bs))["Properties"];
        }
        catch (Exception ex) { Console.Error.WriteLine($"  mesh {sm.Name}: collision read failed: {ex.Message}"); }
        int lmIndex = sm.GetOrDefault("LightMapCoordinateIndex", 0);
        int lmRes = sm.GetOrDefault("LightMapResolution", 0);
        var fileName = UniqueName(outDir, "mesh", sm.Name, gamePath);
        var outFile = Path.Combine(outDir, "meshes", fileName + ".json");
        File.WriteAllText(outFile, JsonConvert.SerializeObject(new {
            name = sm.Name, target = gamePath, positions, normals, uvs, indices, sections, materials = mats,
            format = 2, uvChannels, tangents, colors, collision,
            lightMapCoordinateIndex = lmIndex, lightMapResolution = lmRes,
            numLods = sm.RenderData?.LODs?.Length ?? 0
        }));
        Console.Error.WriteLine($"  mesh {sm.Name}: {positions.Length} verts {indices.Length/3} tris {mats.Length} mats");
        manifest.Add(new Dictionary<string, object> { { "path", gamePath }, { "kind", "mesh" }, { "file", "meshes/" + fileName + ".json" }, { "name", sm.Name } });
    }

    static void ExportTexture(UTexture2D tex, string gamePath, string outDir, List<Dictionary<string, object>> manifest)
    {
        var bmp = tex.Decode();
        if (bmp == null) { Console.Error.WriteLine($"  texture {tex.Name}: decode failed"); return; }
        var fileName = UniqueName(outDir, "texture", tex.Name, gamePath);
        var png = Path.Combine(outDir, "textures", fileName + ".png");
        using (var fs = File.OpenWrite(png))
            bmp.Encode(SKEncodedImageFormat.Png, 100).SaveTo(fs);
        File.WriteAllText(png + ".meta.json", JsonConvert.SerializeObject(new {
            name = tex.Name, target = gamePath, srgb = tex.SRGB,
            compression = tex.CompressionSettings.ToString(), width = bmp.Width, height = bmp.Height
        }));
        Console.Error.WriteLine($"  texture {tex.Name}: {bmp.Width}x{bmp.Height} srgb={tex.SRGB}");
        manifest.Add(new Dictionary<string, object> { { "path", gamePath }, { "kind", "texture" }, { "file", "textures/" + fileName + ".png" }, { "name", tex.Name } });
    }

    // Cube textures (sky / reflection cubemaps): the pixels of the first mip, which no other output carries
    // (the package's property dump under other/ has sizes and format only).
    //   cubemaps/<Name>.raw   first mip exactly as cooked: the faces +X,-X,+Y,-Y,+Z,-Z one after the other, each
    //                         sizeX x faceSizeY in the engine pixel format (PF_FloatRGBA = 4 half floats per pixel)
    //   cubemaps/<Name>.png   8-bit preview, the six faces stacked top to bottom (HDR range is clipped)
    //   cubemaps/<Name>.json  name, target path, format, sizes, slices, srgb
    // Manifest kinds are new (texturecube*), with an empty "path": readers that only know mesh/texture/material
    // skip them and the map's external-reference list is unchanged.
    static void ExportTextureCube(UTextureCube cube, string gamePath, string outDir, List<Dictionary<string, object>> manifest)
    {
        var mip = cube.GetFirstMip();
        if (mip?.BulkData?.Data == null || mip.BulkData.Data.Length == 0) { Console.Error.WriteLine($"  texturecube {cube.Name}: no mip data"); return; }
        int slices = cube.PlatformData.GetNumSlices(); if (slices <= 0) slices = 6;
        Directory.CreateDirectory(Path.Combine(outDir, "cubemaps"));
        var rel = "cubemaps/" + UniqueName(outDir, "cube", cube.Name, gamePath);
        File.WriteAllBytes(Path.Combine(outDir, rel + ".raw"), mip.BulkData.Data);
        bool png = false;
        try
        {
            var bmp = ((UTexture) cube).Decode(mip);
            if (bmp != null)
            {
                using (var fs = File.Create(Path.Combine(outDir, rel + ".png")))
                    bmp.Encode(SKEncodedImageFormat.Png, 100).SaveTo(fs);
                png = true;
            }
        }
        catch (Exception ex) { Console.Error.WriteLine($"  texturecube {cube.Name}: preview decode failed: {ex.Message}"); }
        File.WriteAllText(Path.Combine(outDir, rel + ".json"), JsonConvert.SerializeObject(new {
            name = cube.Name, target = gamePath, format = cube.Format.ToString(), sizeX = mip.SizeX, faceSizeY = mip.SizeY / slices,
            slices, srgb = cube.SRGB, compression = cube.CompressionSettings.ToString(), rawBytes = mip.BulkData.Data.Length, preview = png
        }));
        Console.Error.WriteLine($"  texturecube {cube.Name}: {mip.SizeX}x{mip.SizeY / slices} x{slices} {cube.Format} raw={mip.BulkData.Data.Length} png={png}");
        foreach (var (kind, ext) in new[] { ("texturecube-raw", ".raw"), ("texturecube-meta", ".json"), ("texturecube", ".png") })
        {
            if (ext == ".png" && !png) continue;
            manifest.Add(new Dictionary<string, object> { { "path", "" }, { "target", gamePath }, { "kind", kind }, { "file", rel + ext }, { "name", cube.Name } });
        }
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
        var fileName = UniqueName(outDir, "material", mat.Name, gamePath);
        var outFile = Path.Combine(outDir, "materials", fileName + ".json");
        var json = JsonConvert.SerializeObject(new {
            name = mat.Name, target = gamePath, type = mat.ExportType,
            textureRefs = texRefs.Distinct().ToArray(),
            properties = mat
        }, Formatting.Indented, new JsonSerializerSettings { ReferenceLoopHandling = ReferenceLoopHandling.Ignore, Error = (s, e) => e.ErrorContext.Handled = true });
        // Static parameter set of a material instance (static switches, component masks): serialized natively after
        // the properties, so it is not in "properties".  Appended as one extra key ONLY when the instance has one;
        // the text before it is byte-identical to what earlier dumper builds wrote.
        if (mat is UMaterialInstance mi && mi.StaticParameters != null)
        {
            var sp = mi.StaticParameters;
            var spJson = JsonConvert.SerializeObject(new {
                switches = (sp.StaticSwitchParameters ?? new CUE4Parse.UE4.Assets.Exports.Material.Parameters.FStaticSwitchParameter[0])
                    .Select(x => new { name = x.Name, value = x.Value, overridden = x.bOverride, guid = x.ExpressionGuid.ToString() }).ToArray(),
                componentMasks = (sp.StaticComponentMaskParameters ?? new CUE4Parse.UE4.Assets.Exports.Material.Parameters.FStaticComponentMaskParameter[0])
                    .Select(x => new { name = x.Name, r = x.R, g = x.G, b = x.B, a = x.A, overridden = x.bOverride, guid = x.ExpressionGuid.ToString() }).ToArray()
            }, Formatting.Indented).Replace("\n", "\n  ");
            int close = json.LastIndexOf('}');
            if (close > 0) json = json.Substring(0, close).TrimEnd() + ",\n  \"staticParameters\": " + spJson + "\n}";
        }
        File.WriteAllText(outFile, json);
        Console.Error.WriteLine($"  material {mat.Name} ({mat.ExportType}) texrefs={texRefs.Count}");
        manifest.Add(new Dictionary<string, object> { { "path", gamePath }, { "kind", "material" }, { "file", "materials/" + fileName + ".json" }, { "name", mat.Name } });
    }
}
