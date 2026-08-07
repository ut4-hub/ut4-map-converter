import io
src = open("Program.cs").read()
if 'dumppkg' in src:
    print("already patched")
    raise SystemExit
anchor = "        // default mode: dump actor JSON. args: <dirWithPak> <umapNameSubstr> <outJson>"
block = '''        if (args.Length > 0 && args[0] == "dumppkg")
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
'''
assert anchor in src, "anchor missing"
src = src.replace(anchor, block + anchor)
open("Program.cs", "w").write(src)
print("patched")
