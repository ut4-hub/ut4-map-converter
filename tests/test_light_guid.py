import os, sys
sys.path.insert(0, os.environ.get("MAPPORT_SCRIPTS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import light_guid

class Mesh:
    def __init__(self, res, stuck=False): self.res, self.stuck, self.sets = res, stuck, 0
    def get_editor_property(self, k): return self.res
    def set_editor_property(self, k, v):
        self.sets += 1
        if not self.stuck: self.res = v
    def get_path_name(self): return "/Game/RecoveredMaps/SM_X.SM_X"

saved = []
for res in (4, 8, 64):
    m = Mesh(res); assert light_guid.give_lighting_id(m, saved.append) is None and m.res != res and m.sets == 1
assert saved == ["/Game/RecoveredMaps/SM_X"] * 3
assert light_guid.give_lighting_id(Mesh(64, stuck=True), saved.append)
assert light_guid.verdict(9, []) == "LIGHT-ID-CHECK OK hidden_meshes=9"
assert light_guid.verdict(1, ["SM_Y: x"]).startswith("LIGHT-ID-CHECK FAIL")
print("test_light_guid OK")
