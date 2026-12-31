
## 2026-12-31: a map's own lift, and author lift exits without their lift (FR-Lifted01: 0 of 7 lift links)
**Symptom** NAV-LINKS-CHECK FAIL, no lift link: neither for the map's own lift Blueprint (`Generic_Lift_2way`) nor for the stock `Generic_Lift` beside it.
**Cause 1** The map's own copy of Generic_Lift is not in the tree (a Blueprint graph is not recoverable), so the Blueprint leg built a plain actor: no lift at all.
**Cause 2** `UTLiftExit` actors of the author come in through the level text import without `MyLift`.  `place_lift_exits` saw "already there" and placed nothing;
the path builder says "Failed to generate lift paths" for such an exit and the lift has no link.  Class-wide: every author-placed lift exit.
**Fix** `lift_cols.has_stock_lift_parts` (Lift Destination, Lift Move, Mesh, Top Preview): `import_gameplay.py` places such a class as the stock Generic_Lift with
the author's values (log `LIFT-STOCK`), `restore_bp_actors.py` builds nothing on top of it.  Its own graph behaviour (e.g. "2way") is NOT reproduced: the stock lift's is.
`nav_editor_build.py` gives every exit without a lift the lift the author's level names, else the lift at the author's lift spec (`lift_exits.rebind`).
**Guard** `LIFT-EXITS ... rebound=N; WARN exit <label> has no lift` in the nav log; NAV-LINKS-CHECK still holds a map with under half of the author's lift links.
Unit tests: `tests/test_lift_cols.py`, `tests/test_lift_exits.py`.

## 2026-12-31: matinee door pairs and one-shot rises (branch agent/trouble1-d, FR-U-Party)
Merged: two door leaves of one matinee stand open; a one-shot mesh rise is a stock Generic_Lift twin or a plate at its upper key (`door_plan.py`,
`open_trigger_doors.py`, case `matinee_pairs_and_rises_are_planned`).  U-Party's launchers are still missing.
