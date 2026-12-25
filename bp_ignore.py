"""bp_ignore.py -- map-local Blueprint classes that do nothing a player can see or feel in a match (pure python).

restore_bp_actors.py does not build them and does not count them as short ("BP-ACTOR SHORT"); the record
<Map>-bpactors.json names them under "ignored" with the reason, and audit_census.py files them as editor-only
(authoring) or a low known gap (cosmetic).  A class goes on this list only with evidence from its class dump
(bundle/other/*.json): the dumps carry no graph bytecode, so "does nothing" is read from the components, the
variables and the function names, and every entry says what that evidence was.

kind "authoring": an authoring helper of the map's author (screenshot camera cycler, scale tool).
kind "cosmetic":  reacts to a player but only with an animation or a sound; no damage, no movement, no state.

NOT on this list on purpose: BP_SharkArea_C / BP_Shark_C (FR-Oudegracht): the class carries a damage type
(SharkDMG_C, "was eaten by a shark") and hit events on a character cast; that is gameplay.
"""
IGNORED = {
    "Screenshots_C": ("authoring", "FR-NightCity: a SceneComponent, variables Cameras / CurrentCamera / Enabled, functions TakeScreenshot + "
                      "ReceiveBeginPlay (GetAllActorsOfClass, GetPlayerController): cycles the author's cameras for screenshots; Enabled "
                      "is the class default (false) in the placed actor"),
    "ScreenshotController_C": ("authoring", "FR-Garden, FR-Pits: same graph as Screenshots_C, Enabled not set on the placed actor"),
    "ScreenshotController_BO_C": ("authoring", "FR-Aquarium: same graph as Screenshots_C, Enabled not set on the placed actor"),
    "MapScaler_C": ("authoring", "FR-CastleTest03: editor-time scale tool (ScaleActors, ScaleBSP, StoreUndo, RestoreUndo, ...), no components, "
                    "no BeginPlay / Tick; LastScale=0.75 says the scaling was applied in the editor and is in the cooked actors"),
    "MontageTrigger_C": ("cosmetic", "FR-Poundhouse01, FR-Lifted01: a 40000x60000x2000 box (Pawn overlap) whose graph casts to UTCharacter and "
                         "plays an animation montage + attached sound (CallFunc_Montage_Play, SpawnSoundAttached); no damage or state variable"),
}

def leaf(class_path):
    return (class_path or "").rsplit(".", 1)[-1]

def ignored(class_path):
    """(kind, reason) of a class path / leaf name, or None"""
    return IGNORED.get(leaf(class_path))
