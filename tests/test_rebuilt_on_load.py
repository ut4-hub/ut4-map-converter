import os, sys
sys.path.insert(0, os.environ.get("MAPPORT_SCRIPTS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import bp_templates as bt
assert bt.rebuilt_on_load("NODE_AddSplineMeshComponent-1_0", "/Game/x/Pathway.Pathway_C")
assert not bt.rebuilt_on_load("NODE_AddSplineMeshComponent-1_0", "/Script/Engine.Actor")
assert not bt.rebuilt_on_load("StaticMeshComponent0", "/Game/x/Pathway.Pathway_C")
assert "bp_templates.rebuilt_on_load" in open(os.path.join(os.environ.get("MAPPORT_SCRIPTS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "materials"), "matfix_usage.py")).read()
print("test_rebuilt_on_load OK")
