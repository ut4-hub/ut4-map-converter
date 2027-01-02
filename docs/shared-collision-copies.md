# Maps whose pak carries a shared collision copy without its source hash (measured 2027-01-01, Linux paks)

All installed map paks share one path namespace. Before commit 30737cc a copy under `RecoveredMaps/CollFix/` could get the plain mesh name, so two maps
could ship different meshes under one path. Checked in a client: with the FR-Gardens02 and FR-Ashes01 paks both mounted, FR-Ashes01 loads
FR-Gardens02's `volcano_coverrock` (collision 4.08 KB instead of its own 3.65 KB). Two other sampled pairs with different cooked bytes were the same at
run time, so the list below is an upper bound: maps that carry such a name where another pak has different bytes under it (a difference of 16 bytes,
a GUID, is not counted). Builds with 30737cc or later use hashed names; the pak step now holds a fresh build that carries an unhashed one
(SHARED-COPY-CHECK). Each map needs one full rebuild; they are queued behind the never-built CTF maps.

| Map | Record at measurement | Copies |
|---|---|---|
| CTF-Access-R3 | ready | SM_Sheet_500 |
| CTF-Beatitude-UT99_metal-4 | ready | SM_Sheet_500_N |
| CTF-Central-Point | pending | SM_Sheet_500_N |
| CTF-Citadel__v-1_1c | pending | SM_StarSphere |
| CTF-Coret-UT99_metal-4 | pending | SM_Sheet_500, SM_StarSphere |
| CTF-EternalCave-UT99_metal-4 | pending | SM_Sheet_500 |
| CTF-FP-Anfractous2-PRO | ready | SM_Sheet_500 |
| CTF-Grendel | ready | SM_Sheet_500, SM_StarSphere |
| CTF-LavaFury | pending | SM_Castle_ChainB, SM_Castle_Torch_WholeAngle |
| CTF-November-UT99_metal-4 | ready | SM_Sheet_500 |
| CTF-Paleo | pending | SM_Sheet_500_N |
| CTF-Ranel | pending | SM_Sheet_500_N |
| CTF-RavenBreak_SHELL | ready | SM_Sheet_500_tesselated |
| CTF-RemodCoret | pending | SM_Sheet_500, SM_Sheet_500_tesselated |
| CTF-SpaceLego-beta8 | ready | SM_Sheet_500, SM_StarSphere, Sm_Plane |
| CTF-Sprinta-R3M2 | ready | SM_Castle_Flag01, SM_Lightring, SM_Wires01 |
| CTF-Switchback-v2 | ready | SM_Fan_Guard_Optimized, SM_Glass, SM_Liandri_Floor_Hatch01_Hinge, SM_Liandri_Sprocket_Ring |
| CTF-TestingGround-02 | pending | Skybox |
| CTF-UnrealDrunklet-beta9 | pending | SM_WR_Slope_500 |
| CTF-UnrealSprint-beta13 | pending | SM_Sheet_500, Sm_Plane |
| FR-8-Ball-v02 | ready | SM_WR_Slope_500, Skybox |
| FR-AlphainSpain | pending | SM_JM_Rock_Flat02, SM_RallyPad_CableSocket, SM_Rock_Arrowhead, SM_Rock_Shale02 (+2) |
| FR-Aquarium | ready | DouglasFir_Mobile, Plant_1, SM_Castle_Flag01, SM_Chill_CastleWall_DoorA_01 (+1) |
| FR-Ashes01 | pending | SM_Shell_Rock_F, volcano_coverrock, volcano_jumprock |
| FR-Avast | ready | SM_Sheet_500_N |
| FR-Aycombohon | pending | SM_Chill_SnowMound_03, SM_Sheet_500_N, SM_TeamDeco_DropShip_Body, SM_TeamDeco_DropShip_Ramp |
| FR-Basilica-v2 | ready | SM_Shell_Crater_Shallow, SM_Shell_DirtMound, SM_Shell_Rock_B, SM_Shell_Rock_C (+3) |
| FR-Blackstone-UC | ready | SM_FirePot, SM_Shell_Rock_B, SM_Tuba_Stairs_250x250 |
| FR-Blackstone-stock | failed | SM_FirePot, SM_Shell_Rock_B, SM_Tuba_Stairs_250x250 |
| FR-BrokenStreet | ready | SM_Statue_Regal_1_LOW |
| FR-CWLv9d | failed | SM_Castle_Gate_Whole_Large, SM_Rock_Spike, SM_Sheet_500, SM_Statue_Male (+1) |
| FR-CYA | ready | SM_RockScatter_E |
| FR-CanyonWIP4 | ready | SM_Castle_Gate_Beam_Wood_Metal, SM_Fan_Guard_Optimized, SM_FirePot, SM_JM_Rock_Flat02 (+30) |
| FR-Canyon_MMT | ready | SM_Castle_Gate_Whole_Large, SM_Chill_StoneArch_Circle, SM_LI_TechPanelGirder2, SM_Lightring (+4) |
| FR-CastleRush | pending | SM_Sheet_500_N |
| FR-CastleTest03 | ready | SM_Castle_Gate_Whole01, SM_Shell_Rock_B, SM_Shell_Rock_C, Stairs_500Wide_500Tall |
| FR-CaveAssault | pending | Skybox |
| FR-CelticCavesV14 | pending | SM_Shell_Rock_B, SM_Shell_Rock_C, SM_Shell_Rock_D, SM_Shell_Rock_F (+6) |
| FR-Ceres | ready | SM_Liandri_Railing_Cap02, SM_Liandri_Railing_Strait02, SM_Lightring, SM_Scaffolding_Pole400 (+13) |
| FR-Cheops | ready | SM_FirePot |
| FR-Chill_V2 | pending | SM_Castle_ChainA, SM_Castle_ChainA_Link, SM_Castle_ChainB, SM_Castle_Metal_Trim04Whole (+11) |
| FR-Chopse | pending | SM_Castle_ChainA, SM_Castle_ChainA_Link, SM_TeamDeco_Chevrons |
| FR-ChurchAttackA3 | ready | Barrel_01, SM_Castle_ChainA_Link, SM_Castle_ChainB |
| FR-City | pending | SM_Antenna_03, SM_BlastDoor_1000, SM_Cave_Ivy_01d, SM_Fence_01_Post (+9) |
| FR-Coastal | ready | Debris01, Debris_Wall01, Doorway2, SM_Shell_Rock_F (+1) |
| FR-Crescendo | ready | Debris01, Debris_Wall01, SM_Castle_ChainB, SM_Castle_Gate_Whole_Large (+11) |
| FR-D-Day-v3 | pending | SM_Shell_Crater_Shallow, SM_WR_Corner_Bend90_250, SM_WR_SlopeOut_Bend90_1000, SM_WR_StraightRampCap_500 (+2) |
| FR-Decimatus-Beta005W | pending | SM_Liandri_Railing_Strait01, SM_Liandri_Railing_Strait02, SM_MERGED_SM_RockBG_01, SM_Sheet_500_tesselated (+10) |
| FR-Diesel | ready | SM_Liandri_Railing_Cap02, SM_Liandri_Railing_Strait01, SM_Sheet_500_N |
| FR-Diofra | ready | SM_Statue_Regal_1_LOW, SM_TeamDeco_Chevrons |
| FR-District-CUP | pending | SM_Sheet_500_tesselated, SM_WR_Corner_Bend90_250, Shape_Cylinder, Sm_Plane |
| FR-District-v5 | pending | SM_Sheet_500_tesselated, SM_WR_Corner_Bend90_250, Shape_Cylinder, Sm_Plane |
| FR-DormantCoast | ready | SM_MERGED_Tallwoodenbox |
| FR-Double_Loh_Heaven | pending | SM_FortRun_WaterSheet_01, SM_Sheet_Waterfall_500, SM_Shell_DirtMound, SM_Shell_Rock_C (+4) |
| FR-Downtown-v01 | pending | SM_Tut_CautionTape, SM_WR_Corner_Bend90_250, SM_WR_StraightCorner_250, SM_WR_Straight_Bend90_500 (+2) |
| FR-Downtown-v02 | ready | SM_Sheet_500_N, SM_Tut_CautionTape, SM_WR_Corner_Bend90_250, SM_WR_StraightCorner_250 (+5) |
| FR-Emberstorm | pending | Desert_Rock_Izzie, SM_Castle_Gate_Whole_Large, SM_Rock_AllUp, SM_Rock_Gen_RK_01 (+3) |
| FR-EternalCave-V5 | pending | SM_Fern_01, SM_FieldGrass_01, SM_Statue_Male, Skybox |
| FR-FFwip7 | ready | SM_Liandri_Railing_Cap01, SM_Liandri_Railing_Strait01, SM_Liandri_Railing_Strait02, SM_Sheet_500_tesselated (+4) |
| FR-FaceClassic-v04 | pending | SM_StarSphere, S_EV_FogSheet_012_N |
| FR-Fallen-v13 | pending | SM_Shell_Rock_C, SM_Shell_Rock_F, SM_Statue_Male, SM_Statue_Regal_1_LOW (+8) |
| FR-Fallen-v14 | ready | SM_Shell_Rock_C, SM_Shell_Rock_F, SM_Statue_Regal_1_LOW, SM_WR_Corner_Bend90_250 (+7) |
| FR-Flux_UT4 | pending | SM_DoorA_Whole_Wide1_VerticalMirrored, SM_LI_TechPanel, SM_LI_TechPanelGirder2, SM_Liandri_Railing_Strait01 (+1) |
| FR-Forever-Beta003 | ready | SM_Sheet_500_N, SM_Sheet_500_tesselated, SM_Sheet_Waterfall_500, SM_Shell_DirtMound (+10) |
| FR-Fortress-V5 | ready | SM_Sheet_500_N, Skybox |
| FR-Foundry-WIP6 | pending | SM_Chill_SnowMound_01, SM_Chill_SnowMound_03, SM_Liandri_Railing_Angled01, SM_Liandri_Railing_Cap02 (+9) |
| FR-FudgeFactory | pending | SM_Sheet_500_N, SM_Sheet_500_tesselated, Shape_Cylinder |
| FR-Gardens01 | ready | SM_Shell_Rock_F, SM_TeamDeco_Chevrons, volcano_steprock |
| FR-Gardens02 | ready | SM_Shell_Rock_F, SM_TeamDeco_Chevrons, volcano_coverrock, volcano_steprock |
| FR-Gardens03 | ready | SM_Shell_Rock_F, SM_TeamDeco_Chevrons, volcano_steprock |
| FR-Grim | ready | SM_Castle_ChainA, SM_Castle_Gate_Beam_Wood_Metal, SM_Castle_Gate_Whole01, SM_Castle_Gate_Whole_Large (+8) |
| FR-H21-Alpha0007W | ready | SM_Sheet_500_N, SM_Sheet_500_tesselated |
| FR-Heist+ | pending | SM_Liandri_Railing_Angled01, SM_Liandri_Railing_Cap01, SM_Liandri_Railing_Cap02, SM_Liandri_Railing_Strait01 (+27) |
| FR-HighRoad-UC | pending | SM_Castle_Gate_Whole_Large, SM_Sheet_500_N, SM_Sheet_Waterfall_500, SM_Shell_DirtMound |
| FR-Honeycomb | ready | SM_Chill_SnowMound_03, SM_TeamDeco_DropShip_Body, SM_TeamDeco_DropShip_Ramp |
| FR-HornWood04 | pending | SM_Castle_Torch_WholeAngle, SM_Shell_Rock_C, SM_Skydome, SM_Temple_Stairs_03 (+1) |
| FR-HornWood05 | ready | SM_Castle_Torch_WholeAngle, SM_Shell_Rock_C, SM_Shell_Rock_F, SM_Skydome (+2) |
| FR-Horus_WIP03 | ready | SM_Castle_Gate_Whole01, SM_Castle_Stone_Trim03_Arch01, SM_Chill_SnowMound_01, SM_Chill_SnowMound_03 (+4) |
| FR-Hydrodam | ready | SM_Sheet_500_N |
| FR-Invictus-Beta009W | ready | SM_FirePot, SM_Sheet_500_N, SM_Sheet_500_tesselated, SM_Sheet_Waterfall_500 (+4) |
| FR-Kingscoast01 | ready | DouglasFir_Desktop, DouglasFir_Mobile, SM_Castle_ChainA_Link, SM_Castle_Flag01 (+6) |
| FR-LavaGiant | ready | Shape_Cylinder, volcano_coverrock, volcano_jumprock, volcano_steprock |
| FR-Library | ready | SM_Railing_02_Corner_B, SM_Sheet_500_N |
| FR-Lifted01 | pending | SM_BlastDoor_1000_Floor, SM_Overhang_Cap, SM_Railing_02_Corner_B, SM_Shell_LanternArm (+6) |
| FR-Loh-IV | pending | Debris01, Debris_Wall01, SM_FortRun_WaterSheet_01, SM_NaliCross (+8) |
| FR-LostMemories | ready | SM_Castle_ChainA_Link, SM_Castle_ChainB, SM_Castle_Flag01, SM_Castle_Metal_Trim01b_50_withChainA (+9) |
| FR-LostTree_Test | ready | SM_Chill_StoneArch_Circle, SM_Circle, SM_Sheet_500, SM_Sheet_Waterfall_500 (+3) |
| FR-Lucalis | pending | SM_Castle_Metal_Trim01b_50_withChainA, SM_Castle_Metal_Trim04Whole, SM_Cave_Grass_01a, SM_FieldGrass_01 (+12) |
| FR-Mall | ready | DouglasFir_Desktop, SM_Liandri_Railing_Cap01, SM_Liandri_Railing_Strait01, volcano_interiorlava |
| FR-Megapheus-v01 | pending | SM_Sheet_500_tesselated, Shape_Cylinder |
| FR-MeltDown2025a | pending | SM_BR_TallGirder, SM_BlastDoor_1000_Floor, SM_Liandri_Railing_Angled01, SM_Liandri_Railing_Cap01 (+34) |
| FR-MeltDown_wip2 | ready | SM_BR_TallGirder, SM_Liandri_Railing_Angled01, SM_Liandri_Railing_Cap01, SM_Liandri_Railing_Cap02 (+33) |
| FR-MeltDownpdv2019mai24 | ready | SM_BR_TallGirder, SM_DoorA_Whole_Wide1_VerticalMirrored, SM_LI_TechPanel, SM_Liandri_DoorA_Window_Whole_Extended (+38) |
| FR-MeltNite | ready | SM_BR_TallGirder, SM_Liandri_Railing_Angled01, SM_Liandri_Railing_Cap01, SM_Liandri_Railing_Cap02 (+33) |
| FR-Meltup | ready | DouglasFir_Desktop, DouglasFir_Mobile, SM_BR_TallGirder, SM_Fern_01 (+39) |
| FR-MiddlePoint | pending | Rock_Garble1, SM_Castle_Flag01, SM_Castle_Gate_Whole01, SM_Cave_Ivy_01d (+10) |
| FR-MoonPatrol | pending | SM_RallyPad_Connector, SM_Sheet_500_N |
| FR-Morbias | ready | SM_LI_TechPanelGirder2, SM_RallyPad_Connector, SM_StarSphere, SM_WR_Straight_Bend90_500 (+1) |
| FR-Morbias_Gothic | pending | SM_Castle_Gate_Whole_Large, SM_MERGED_SideRedBridgePillar, SM_Rock_AllUp, SM_Rock_Arrowhead (+2) |
| FR-Morphine-Beta006 | ready | SM_BR_TallGirder, SM_Liandri_Railing_Cap01, SM_Liandri_Railing_Cap02, SM_Liandri_Railing_Corner02 (+14) |
| FR-NecrisLohBeta | pending | SM_FortRun_WaterSheet_01, SM_Sheet_Waterfall_500, SM_Shell_DirtMound, SM_Shell_Rock_B (+6) |
| FR-NecrisLohBetaoptimized | ready | SM_FortRun_WaterSheet_01, SM_Sheet_Waterfall_500, SM_Shell_DirtMound, SM_Shell_Rock_B (+5) |
| FR-Nemphis-V5 | pending | SM_FirePot, SM_Sheet_500_N, SM_Temple_Altar_03, SM_WR_Corner_Bend90_250 (+2) |
| FR-Nexus_WIP1 | pending | SM_BR_TallGirder, SM_Liandri_Railing_Angled01, SM_Liandri_Railing_Cap02, SM_Liandri_Railing_Strait01 (+17) |
| FR-NightCity | pending | SM_Statue_Male |
| FR-Nova_CUP | pending | SM_Liandri_DoorA_Window_Whole, SM_Liandri_Railing_Cap02, SM_Liandri_Railing_Strait02, SM_Sheet_500_N (+13) |
| FR-Nova_WIP2 | pending | SM_BlastDoor_1000, SM_Fan_Guard_Optimized, SM_Liandri_Railing_Cap02, SM_Liandri_Railing_Strait02 (+12) |
| FR-Oudegracht | pending | DouglasFir_Desktop, SM_FieldGrass_01, SM_Skydome, Statue01 |
| FR-Ozone | pending | Barrel_01, DouglasFir_Desktop, Plant_1, SM_Fence_01_Brace (+20) |
| FR-Pits | pending | SM_Sheet_500_N |
| FR-Platforms | pending | SM_TeamDeco_LightDetail |
| FR-Poundhouse01 | ready | SM_Chill_SnowMound_01, SM_Scaffolding_Pole400, SM_Shell_Rock_B, SM_Shell_Rock_F (+2) |
| FR-Process | pending | Skybox |
| FR-Quarry | pending | Doorway2, Rock_Garble1, SM_Fence_01_Brace, SM_Fence_01_Post (+10) |
| FR-RAILROADS | ready | Statue01 |
| FR-RicSim_Bathroom-v01 | pending | SM_Sheet_250R, SM_Sheet_500_N, SM_Shell_DirtMound, SM_Shell_Rock_B (+6) |
| FR-RiverCity | pending | DouglasFir_Desktop, SM_Castle_Gate_Whole01, SM_Rock_Arrowhead, SM_Skydome |
| FR-Rooftops | ready | DouglasFir_Mobile, SM_Castle_Stone_Trim03_Arch01, SM_FortRun_WaterSheet_01, SM_Statue_Regal_1_LOW (+2) |
| FR-RuinCombat_FlagRun_Demo | pending | SM_BR_TallGirder, SM_Liandri_Railing_Angled01, SM_Liandri_Railing_Cap01, SM_Liandri_Railing_Cap02 (+33) |
| FR-Ruination-Beta002 | ready | SM_FirePot, SM_Sheet_500_N, SM_Sheet_500_tesselated, SM_Sheet_Waterfall_500 (+5) |
| FR-Scrapyard | ready | Desert_Rock_Izzie, SM_Fence_01_Post, SM_Overhang_Cap, SM_Railing_02_Corner_B (+3) |
| FR-Serenity_UT4 | ready | SM_Rock_AllUp, SM_Rock_Arrowhead, SM_Sheet_500 |
| FR-SleepyHoIIow | ready | SM_Sheet_500, Statue01 |
| FR-Spacecadet_01 | ready | SM_Glass, SM_RallyPad_CableSocket, SM_RallyPad_Connector, SM_StarSphere |
| FR-Sprint | ready | SM_Sheet_Waterfall_500, SM_Shell_Rock_B, Statue01 |
| FR-Station | ready | SM_Sheet_500_N, Skybox |
| FR-SteakIsland | ready | SM_Sheet_250R, SM_WR_Corner_Bend90_250, SM_WR_Straight_Bend90_1250, Shape_Cylinder |
| FR-TestMap | pending | SM_RallyPad_CableSocket, SM_RallyPad_Connector, SM_Sheet_500_N, SM_WR_Corner_Bend90_250 (+1) |
| FR-Thatcher_003 | ready | SM_Castle_ChainA, SM_Castle_Flag01, SM_MERGED_CastleWoodenPillar, SM_MERGED_Tallwoodenbox (+4) |
| FR-TheObservatory | pending | Skybox |
| FR-U-Party | pending | SM_Antenna_03, SM_Cave_Grass_01a, SM_Fence_01_Post, SM_Fern_01 (+14) |
| FR-Villa | ready | DouglasFir_Desktop, DouglasFir_Mobile, SM_Sheet_500_N, Skybox (+1) |
| FR-andAction | ready | Shape_Cylinder |
| FR-citadel | ready | SM_Sheet_500_N |
| ctf-aerowalkqw | pending | SM_Skydome, Sm_Plane |
