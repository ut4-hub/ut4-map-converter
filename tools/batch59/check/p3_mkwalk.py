import json,sys
# mk.py spec.json -> prints X (command string) and the frame total.  spec = [{"t":"warm","p":[x,y,z]},{"t":"drop","p":[..],"l":"label"},{"t":"walk","p":[..],"yaw":180,"vec":"X=-1.0","n":90,"l":".."}]
S=json.load(open(sys.argv[1]))
def samp(f,full=True):
    s="%d:BugIt,%d:getall UTCharacter Health,%d:getall UTCharacterMovement MovementMode"%(f,f+1,f+2)
    return ","+s
X="1690:ke * SetWeaponHand HAND_Hidden"+samp(1700)
X+=",1796:getall BrushComponent BrushBodySetup,1797:getall UTWorldSettings KillZ"
f=1800
team=1       # the test pawn is blue (team 1); a step with "team": T starts in a safe volume of team T: ke * ChangeTeam T (a plain console ChangeTeam did not take), the pawn dies and respawns at its team's own start after 90-110 frames, the teleport follows 250 frames later
for it in S:
    if it.get("team") is not None and it["team"]!=team and "p" in it:
        X+=",%d:ke * ChangeTeam %d"%(f,it["team"]); team=it["team"]; f+=250
    if "p" not in it:      # a warm item may name no position (hand-written spec): no teleport, the frame slot is kept
        f+=200; continue
    p=" ".join(str(v) for v in it["p"])
    if it["t"] in("warm","drop"):
        X+=",%d:BugItGo %s 0 0 0"%(f,p)
        for k in (4,70,170): X+=samp(f+k)
    else:
        X+=",%d:BugItGo %s 0 %d 0"%(f,p,it["yaw"])
        X+=samp(f+25)
        # the command list is split at commas: a vector with a comma ("X=0.6,Y=0.8") arrives as two broken commands and the pawn never moves (FR-FFwip7, 2026-12-26).
        # Such a direction is sent as one command per axis with the component as the scale: (X=1.0) 0.6 and (Y=1.0) 0.8 in the same frame
        ax = [(c.split("=")[0].strip(), float(c.split("=")[1])) for c in it["vec"].split(",") if "=" in c] if "," in it["vec"] else None
        for k in range(it["n"]):
            if ax: X += "".join(",%d:ke * AddMovementInput (%s=1.0) %s true" % (f + 30 + k, a, ("%g" % v)) for a, v in ax if v)
            else: X += ",%d:ke * AddMovementInput (%s) 1.0 true" % (f + 30 + k, it["vec"])
        e=f+30+it["n"]
        for k in range(f+42,e+60,12): X+=samp(k)
        X+=samp(e+120)
    f+=200
X+=",%d:getall BrushComponent BrushBodySetup"%(f+20)          # the volume list a second time (volume_client.py: union, a cut row is not OK)
print(f); print(X)
