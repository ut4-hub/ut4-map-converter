"""Add 'landheights' mode: decode a map package's Landscape heightmaps into
per-component height grids (JSON) - everything needed to rebuild the terrain
as a static mesh.  usage: landheights <dirWithPak> <umapNameSubstr> <out.json>"""
src = open("Program.cs").read()
if "landheights" in src:
    print("already patched")
    raise SystemExit

anchor = '        if (args.Length > 0 && args[0] == "dumppkg")'
block = '''        if (args.Length > 0 && args[0] == "landheights")
        {
            // landheights <dirWithPak> <umapNameSubstr> <out.json>
            var prov = Mount(args[1]);
            var mk = prov.Files.Keys.FirstOrDefault(k =>
                k.EndsWith(".umap", StringComparison.OrdinalIgnoreCase) &&
                k.Contains(args[2], StringComparison.OrdinalIgnoreCase));
            if (mk == null) { Console.Error.WriteLine("no umap"); Environment.Exit(2); }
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
'''
assert anchor in src, "anchor missing"
src = src.replace(anchor, block + anchor)
open("Program.cs", "w").write(src)
print("patched landheights")
