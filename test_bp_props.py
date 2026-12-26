#!/usr/bin/env python3
"""Level A: the pure rules of the Blueprint per-placement settings leg (bp_props.py): which properties are the author's,
which skips hold a map, the slot rule for material overrides.  No engine."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import bp_props as bp
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)

# --- play relevance: what the author did to a lift / door / jump pad changes play, a sound or a colour does not
ok(bp.play_prop("Generic_Lift_C", "Lift Mesh"), "lift mesh is play")
ok(bp.play_prop("Generic_Lift_C", "Lift Destination"), "lift destination is play")
ok(bp.play_prop("BP_TeamDoor_C/StaticMeshComponent", "BodyInstance"), "door collision is play")
ok(bp.play_prop("BaseJumpPad_C", "JumpTarget"), "jump pad target is play")
ok(bp.play_prop("BP_Teleporter_New_C", "TeleportTarget"), "teleporter target is play")
ok(bp.play_prop("BP_TeamDoor_C", "MyTeam"), "door team is play (the word Team is not cosmetic)")
ok(not bp.play_prop("Generic_Lift_C", "OpenStartSound"), "lift sound is a look")
ok(not bp.play_prop("BaseJumpPad_C", "JumpPadColor"), "jump pad colour is a look")
ok(not bp.play_prop("BaseJumpPad_C/StaticMeshComponent", "CastShadow"), "shadow is a look")
ok(not bp.play_prop("BP_TeamDeco_Banner_C", "MyTeamColor"), "deco colour is a look")
ok(not bp.play_prop("BP_SplineMesh_C", "Collision"), "spline mesh is not a play class")
ok(not bp.play_prop("WeaponBase_C", "TakenSound"), "pickup sound is a look")

# --- the author's properties of a component: not bookkeeping, not what the construction script wrote
pr = {"AttachParent": {"ObjectName": "x", "ObjectPath": "y"}, "CreationMethod": "EComponentCreationMethod::SimpleConstructionScript",
      "bNetAddressable": True, "OverrideMaterials": [None], "StaticMesh": {"ObjectName": "StaticMesh'a'", "ObjectPath": "/Game/a.0"},
      "RelativeLocation": {"X": 1, "Y": 2, "Z": 3}, "OnComponentBeginOverlap": {"InvocationList": []},
      "UCSModifiedProperties": [{"MemberName": "OverrideMaterials"}]}
names = [k for k, _ in bp.author_props(pr)]
ok(names == ["StaticMesh", "RelativeLocation"], "author_props: mesh and offset only, got %s" % names)
ok([k for k, _ in bp.author_props(pr, is_root=True)] == ["StaticMesh"], "the root's own transform is the actor's")
own = {"ObjectName": "SceneComponent'/Game/Maps/X.X:PersistentLevel.Pad1.Root'", "ObjectPath": "UnrealTournament/Content/Maps/X.5"}
ok(bp.author_props({"Parent": own}, same_actor="Pad1") == [], "a reference to a component of the same actor is structural")
ok(len(bp.author_props({"Parent": own}, same_actor="Pad2")) == 1, "a reference to another actor's component is kept")
ok(bp.creation({"CreationMethod": "EComponentCreationMethod::Instance"}) == "instance", "instance component recognised")
ok(bp.creation({"CreationMethod": "EComponentCreationMethod::UserConstructionScript"}) == "ucs", "script component recognised")
ok(bp.creation({}) == "native", "no creation method = native")

# --- material slots: only an empty live slot is filled, an existing material (another leg's choice) stays
ok(bp.mesh_slot_fill([None, "M1", None], ["A", "B", None]) == [0], "slot 0 empty and wanted; slot 1 has a material; slot 2 not wanted")
ok(bp.mesh_slot_fill([], ["A", None, "C"]) == [0, 2], "no live slots: every wanted slot")

# --- the verdict
t = bp.Tally()
t.skip("asset-not-shipped", "Generic_Lift_C", "-", "Lift Mesh")
t.skip("no-live-comp", "BP_TeamDeco_Banner_C", "Light", "Intensity")
t.ok("set")
ok(t.verdict().startswith("BPPROPS-CHECK OK"), "an unshipped asset and a missing deco part do not hold the map: %s" % t.verdict())
ok(any(l.startswith("BPPROPS-ASSET-WARN Generic_Lift_C") for l in t.lines()), "an unshipped play asset is named as a warning")
t.skip("no-live-comp", "BaseJumpPad_C", "StaticMesh", "StaticMesh")
v = t.verdict()
ok(v.startswith("BPPROPS-CHECK FAIL") and "BaseJumpPad_C" in v, "a jump pad deck that cannot be added holds the map: %s" % v)
t2 = bp.Tally(); t2.skip("no-live-actor", "BP_ConveyorVolume_C", "-", "BP_ConveyorVolume2")
ok(t2.verdict().startswith("BPPROPS-CHECK FAIL"), "an unbuilt conveyor volume holds the map")
t3 = bp.Tally(); t3.skip("unconvertible", "Generic_Lift_C", "-", "OpenStartSound")
ok(t3.verdict().startswith("BPPROPS-CHECK OK"), "an unconvertible lift sound is a look")
# --- what the class's own scripts write again at every load is not touched (a second run must change nothing)
ok(bp.script_owned("BaseJumpPad_C/StaticMeshComponent", "SM_Indicator", "RelativeLocation"), "the jump pad cone offset is the script's")
ok(not bp.script_owned("BaseJumpPad_C", "JumpPadMesh", "RelativeLocation"), "the pad mesh offset is the author's")
ok(bp.script_owned("LineUpZone_C", "LineUpCamera", "RelativeRotation"), "the line-up zone belongs to restore_lineups")
ok(bp.stock_twin("Generic_Lift_2way", {"Generic_Lift", "BaseJumpPad"}) == "Generic_Lift", "a lift of the Generic_Lift family gets the stock lift as twin")
ok(bp.stock_twin("Generic_Lift", {"Generic_Lift"}) is None, "the stock class itself is not its own twin")
ok(bp.stock_twin("BP_Door", {"Generic_Lift"}) is None, "other classes get no twin")
ok(bp.lift_class("Generic_Lift_2way_C") and not bp.lift_class("BP_TeamDoor_C"), "lift class test")
print("FAILED %d" % len(fails) if fails else "ALL OK")
sys.exit(1 if fails else 0)
