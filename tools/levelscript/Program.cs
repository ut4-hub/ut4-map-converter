// levelscript <dirWithPak> <outDir> <umapSuffix>
// Reads the cooked level blueprint of a map: every Function export of the level (event functions, ExecuteUbergraph) with its Kismet bytecode
// (CUE4Parse ReadScriptData = true), written as <outDir>/level_funcs.json.  lvl_triggers.py turns that into what the events do.
using System;
using System.IO;
using System.Linq;
using CUE4Parse.Compression;
using CUE4Parse.FileProvider;
using CUE4Parse.UE4.Versions;
using Newtonsoft.Json;
class P {
  static void Main(string[] a) {
    var z = Environment.GetEnvironmentVariable("ZLIBNG_PATH"); if (!string.IsNullOrEmpty(z)) ZlibHelper.Initialize(z);
    var prov = new DefaultFileProvider(a[0], SearchOption.TopDirectoryOnly, true, new VersionContainer(EGame.GAME_UE4_15));
    prov.Initialize(); prov.Mount();
    prov.ReadScriptData = true;
    Directory.CreateDirectory(a[1]);
    var k = prov.Files.Keys.FirstOrDefault(x => x.EndsWith(a[2], StringComparison.OrdinalIgnoreCase));
    if (k == null) { Console.Error.WriteLine("NOT-IN-PAK " + a[2]); Environment.Exit(3); }
    var p = prov.LoadPackage(k);
    var ex = p.GetExports().Where(e => e.ExportType == "Function" || e.ExportType == "BlueprintGeneratedClass" || e.ExportType == "LevelScriptBlueprint").ToArray();
    Console.Error.WriteLine("exports " + ex.Length);
    File.WriteAllText(Path.Combine(a[1], "level_funcs.json"), JsonConvert.SerializeObject(ex, new JsonSerializerSettings { Formatting = Formatting.Indented, MaxDepth = 64 }));
  }
}
