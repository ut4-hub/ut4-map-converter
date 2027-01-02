# Released with decoration missing or still (fix later)

Decision 2027-01-01: a map may be released when the only things it lacks are decoration. Decoration means no effect on
gameplay: not a door, lift, trigger, teleporter, damage source, collision players rely on, pickup or objective. Each entry
was checked in the author's data (class dump and actor components) before release.

| Map | Object | What is wrong | To fix |
|---|---|---|---|
| CTF-Face-SE-UT99_metal-4 | Rotating_Skybox_FaceSE | does not turn (no collision) | rotating movement and timeline of a map Blueprint |
| CTF-Face2-UT99_metal-4 | Rotating_Skybox_Face2 | does not turn (no collision) | same |
| CTF-Rankin-PRO | SkeletalMeshActor SK_HangingBanner_02 x28 | missing (no collision) | convert skeletal mesh actors |
| CTF-KyotoTower | SkeletalMeshActor waterplane x2 | missing (scaled to 0.0005 across, no water volume) | convert skeletal mesh actors |
| CTF-November-UT99_metal-4 | BP_NovMovingLight x1 | rotating spot light missing | build Blueprint lights |
| CTF-DiamondSwordCE-UT99_metal-1 | BP_DiamondMovingLight x8 | rotating spot lights missing | build Blueprint lights |
| CTF-DiamondSwordCE-UT99_metal-1 | ScrollingText2 x2 | scrolling wall text missing | convert TextRender actors |
| CTF-Hypothermia | HeatMapDeployer, HeatMapLoader, HeatMapVisualizer | the author's heat map analysis tool is missing | none needed for play |
| CTF-Abydoz-V2 | MatineeActor x1 | the camera fly-through does not play | convert Matinee camera tracks |
| CTF-Clockwork | Clock_C x1 | the clock tower chimes do not sound | build Blueprint sounds |
| CTF-CrazyLadysLilPets | BallSpawnDummy, BlueGoalDummy, RedGoalDummy | placeholder dummy props without meshes are missing | none needed for play |
