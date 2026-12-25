#!/usr/bin/env python3
"""One gametype per map, from the map name and the download manifest's gametype column (shared by mapsrc_batch.py and
the UTCC tools).  The value is the <Gametype>/ directory a map's mapsrc is published under.

  gametypes.py <Map name> [<manifest gametype column>]      print the gametype

Rules (canonical()):
  1. a name prefix in PREFIX_WINS decides whatever the manifest says (the map's own default game mode is that mode);
  2. the manifest lists SEVERAL ("ELI,TDM,DM"): the one the name prefix stands for when the prefix is known, else the
     first listed;
  3. the manifest lists ONE: that one;
  4. the manifest has a row but no gametype: the name prefix when known, else Misc;
  5. a token that is not in GT is Misc (never a made-up directory such as "ELITDMDM" or "AS2").
"""
import re, sys
# manifest token / map-name prefix (upper case) -> gametype directory
GT = {"FR": "FlagRun", "DM": "Deathmatch", "CTF": "CTF", "ICTF": "CTF", "DUEL": "Duel", "TDM": "TeamDeathmatch",
      "AS": "Assault", "AS2": "Assault",          # AS2 = the 2021 Assault mod (/Game/Assault/UTASGameMode)
      "BT": "BunnyTrack",                         # /Game/BT/Gamemode/BT_Game
      "BR": "BombingRun", "DOM": "Domination",
      "CL": "Clutch",                             # /Game/ClutchV2/UT4Clutch_GM
      "KO": "KnockOut",                           # /Game/Laambo/Maps/KnockOut/BP_KOv8GameMode
      "ELI": "Elimination", "ELIM": "Elimination",
      "SD": "Showdown", "TSD": "Showdown", "ONS": "Onslaught", "WAR": "Warfare", "KOTH": "KingOfTheHill",
      "LMS": "LastManStanding", "SIEGE": "Siege"}
# prefixes whose maps the manifest files under another type (KO-* are listed as DM; their game mode is KnockOut)
PREFIX_WINS = {"KO": "KnockOut"}
MISC = "Misc"
KNOWN = set(GT.values()) | {MISC}

def prefix(name):
    return name.split("-", 1)[0].strip().upper() if "-" in name else ""

def tokens(manifest_gt):
    return [t for t in (re.sub(r"[^A-Za-z0-9]+", "", x.split("(")[0]).upper() for x in (manifest_gt or "").split(",")) if t]

def canonical(name, manifest_gt):
    """the gametype of a map that HAS a manifest row (manifest_gt may be empty)"""
    pre, toks = prefix(name), tokens(manifest_gt)
    if pre in PREFIX_WINS:
        return PREFIX_WINS[pre]
    if len(toks) > 1:
        return GT.get(pre) or GT.get(toks[0], MISC)
    if toks:
        return GT.get(toks[0], MISC)
    return GT.get(pre, MISC)

if __name__ == "__main__":
    print(canonical(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""))
