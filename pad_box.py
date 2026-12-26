"""Jump pad trigger box, widened for the nav build only.

UTJumpPad::AddSpecialPaths looks for the pad's nav polygon around the ACTOR location with the half height of the TriggerBox cylinder.  The
author's pads lie a few units below the floor (FR-LostMemories: 3 and 13 uu), and our nav floor is a few units higher than the original's, so a
polygon 3 uu outside +-30 was not found and the pad got no link (pad_links 0 of the author's 4).  The box is therefore made taller for the
build and set back to the author's value BEFORE the map is saved: the pad must not trigger earlier in play than in the original.

widen(actors, half_z) -> {actor name: (box component, original extent)}; restore(saved) puts the original extents back and returns a status line list.
"""
try:
    import unreal
except ImportError:      # the regression cases bring a stand-in
    unreal = None

HALF_Z = 70.0

def _is_pad(a):
    try: return "JumpPad" in a.get_class().get_name() or "StumpJump" in a.get_name()
    except Exception: return False

def pad_boxes(actors):
    out = []
    for a in actors:
        if not _is_pad(a): continue
        try: boxes = a.get_components_by_class(unreal.BoxComponent)
        except Exception: continue
        for c in boxes or []:
            if str(c.get_name()) == "TriggerBox": out.append((a, c))
    return out

def widen(actors, half_z=HALF_Z):
    saved = {}; lines = []
    for a, c in pad_boxes(actors):
        try:
            e = c.get_editor_property("box_extent")
            orig = (e.x, e.y, e.z)
            if e.z >= half_z:
                lines.append("PAD-BOX %s extent z %.0f already >= %.0f" % (a.get_name(), e.z, half_z)); continue
            c.set_editor_property("box_extent", unreal.Vector(e.x, e.y, half_z))
            saved[a.get_name()] = (c, orig)
            lines.append("PAD-BOX %s widened for the nav build: extent z %.0f -> %.0f" % (a.get_name(), orig[2], half_z))
        except Exception as ex:
            lines.append("PAD-BOX %s widen failed %r" % (a.get_name(), ex))
    return saved, lines

def restore(saved):
    lines = []
    for name, (c, orig) in sorted(saved.items()):
        try:
            c.set_editor_property("box_extent", unreal.Vector(*orig))
            e = c.get_editor_property("box_extent")
            ok = abs(e.x - orig[0]) < 0.01 and abs(e.y - orig[1]) < 0.01 and abs(e.z - orig[2]) < 0.01
            lines.append("PAD-BOX %s restored extent (%.0f,%.0f,%.0f) %s" % (name, e.x, e.y, e.z, "OK" if ok else "FAIL"))
        except Exception as ex:
            lines.append("PAD-BOX %s restore FAILED %r" % (name, ex))
    return lines
