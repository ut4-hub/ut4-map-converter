#!/usr/bin/env bash
# usage: apiscan.sh <UE tree>  -> normalized declarations of the engine API the mapport legs call
UE="$1"; S="$UE/Engine/Source"; P="$UE/Engine/Plugins"
decl() { # file-glob  name...
  local f="$1"; shift
  for n in "$@"; do
    hits=$(grep -rnE "(^|[^A-Za-z0-9_])$n[ ]*\(" $f 2>/dev/null | grep -vE "^\S+:[0-9]+:\s*//" | head -3)
    if [ -z "$hits" ]; then echo "$n | MISSING in $(echo $f | sed "s#$UE/##g" | cut -c1-90)"; continue; fi
    echo "$hits" | while IFS= read -r h; do
      file=${h%%:*}; rest=${h#*:}; ln=${rest%%:*}; txt=${rest#*:}
      pre=$(sed -n "$((ln>4?ln-4:1)),$((ln-1))p" "$file" | tr -d '\t\r' | tr '\n' ' ')
      dep=$(echo "$pre $txt" | grep -oE "UE_DEPRECATED\([^)]*\)|DeprecatedFunction|DeprecationMessage *= *\"[^\"]*\"" | tr '\n' ' ')
      echo "$n | $(echo "$txt" | tr -d '\t\r' | sed 's/  */ /g' | cut -c1-230) | ${dep:-}"
    done
  done
}
E=$S/Editor; R=$S/Runtime
decl "$E/UnrealEd/Public/Subsystems/EditorActorSubsystem.h" GetAllLevelActors SpawnActorFromClass SpawnActorFromObject DestroyActor
decl "$E/UnrealEd/Public/FileHelpers.h" LoadMap SaveMap NewBlankMap
decl "$P/Editor/EditorScriptingUtilities/Source/EditorScriptingUtilities/Public/EditorAssetLibrary.h" SaveAsset DoesAssetExist DeleteAsset LoadAsset DuplicateAsset LoadBlueprintClass MakeDirectory ListAssets SaveLoadedAsset
decl "$P/Editor/EditorScriptingUtilities/Source/EditorScriptingUtilities/Public/EditorLevelLibrary.h" GetEditorWorld GetAllLevelActorsOfClass GetAllLevelActors
decl "$P/Editor/EditorScriptingUtilities/Source/EditorScriptingUtilities/Public/EditorStaticMeshLibrary.h" GetLodBuildSettings SetLodBuildSettings GetNumUVChannels
decl "$E/StaticMeshEditor/Public/StaticMeshEditorSubsystem.h" GetLodBuildSettings SetLodBuildSettings GetNumUVChannels
decl "$E/UnrealEd/Public/Subsystems/UnrealEditorSubsystem.h" GetEditorWorld
decl "$R/Engine/Classes/Engine/StaticMesh.h" CreateStaticMeshDescription BuildFromStaticMeshDescriptions GetBounds GetNumSections GetMaterial GetNumVertices GetNumTriangles
decl "$R/StaticMeshDescription/Public/StaticMeshDescription.h $R/MeshDescription/Public/UMeshDescriptionBase.h $R/MeshDescription/Public/MeshDescriptionBase.h" CreateVertex SetVertexPosition CreateVertexInstance SetVertexInstanceUV SetVertexInstanceNormal CreateTriangle CreatePolygonGroup
decl "$E/MaterialEditor/Public/MaterialEditingLibrary.h" CreateMaterialExpression ConnectMaterialProperty ConnectMaterialExpressions RecompileMaterial SetMaterialInstanceParent SetMaterialInstanceTextureParameterValue SetMaterialInstanceVectorParameterValue
decl "$R/Engine/Classes/Kismet/KismetSystemLibrary.h" LineTraceSingle SphereTraceSingle ExecuteConsoleCommand QuitEditor GetComponentBounds
decl "$R/NavigationSystem/Public/NavigationSystem.h" GetNavigationSystem K2_ProjectPointToNavigation IsNavigationBeingBuilt
decl "$S/Developer/AssetTools/Public/IAssetTools.h" CreateAsset ImportAssetTasks
decl "$R/Engine/Classes/Exporters/Exporter.h" RunAssetExportTask
decl "$R/Engine/Classes/Components/SkyLightComponent.h" RecaptureSky
decl "$R/Engine/Classes/GameFramework/Actor.h" K2_AttachToComponent SetActorLabel GetActorBounds GetAttachParentActor SetFolderPath
decl "$R/Engine/Classes/Components/PrimitiveComponent.h" SetCollisionProfileName SetCollisionEnabled K2_LineTraceComponent
decl "$P/Runtime/ProceduralMeshComponent/Source/ProceduralMeshComponent/Public/KismetProceduralMeshLibrary.h" GetSectionFromStaticMesh
echo "--- properties"
for pat in "bGenerateLightmapUVs" "SrcLightmapIndex" "DstLightmapIndex" "MinLightmapResolution"; do echo "$pat | $(grep -n "$pat" $R/Engine/Classes/Engine/StaticMesh.h $R/Engine/Public/MeshBuildSettings.h $R/Engine/Classes/Engine/MeshBuildSettings.h 2>/dev/null | head -1 | sed "s#$UE/##" | tr -d '\t' | cut -c1-200)"; done
for pat in "LightMapCoordinateIndex" "LightMapResolution" "TObjectPtr<class UBodySetup> BodySetup\|UBodySetup. BodySetup"; do echo "$pat | $(grep -n -B3 "$pat;" $R/Engine/Classes/Engine/StaticMesh.h | tr -d '\t\r' | tr '\n' ' ' | cut -c1-330)"; done
echo "VertexData | $(grep -n -B2 "VertexData;" $R/Engine/Classes/PhysicsEngine/ConvexElem.h | tr -d '\t\r' | tr '\n' ' ' | cut -c1-260)"
echo "CollisionTraceFlag | $(grep -n -B2 "CollisionTraceFlag;" $R/Engine/Classes/PhysicsEngine/BodySetup.h $R/Engine/Classes/PhysicsEngine/BodySetupCore.h $R/PhysicsCore/Public/BodySetupCore.h 2>/dev/null | tr -d '\t\r' | tr '\n' ' ' | cut -c1-260)"
echo "--- commandlets / t3d / python"
echo "buildlighting | $(grep -c -i "BuildLighting" $E/UnrealEd/Private/Commandlets/ContentCommandlets.cpp) refs; AllowCommandletRendering=$(grep -rn "AllowCommandletRendering" $R/Launch/Private/LaunchEngineLoop.cpp | wc -l)"
echo "cook args | noiostore=$(grep -rn -i "noiostore\|SkipIoStore\|\"IoStore\"" $E/UnrealEd/Private/Commandlets/CookCommandlet.cpp $E/UnrealEd/Private/CookOnTheFlyServer.cpp $E/UnrealEd/Private/Cooker/*.cpp 2>/dev/null | wc -l) outputdir=$(grep -rn -i "\"OutputDir=\"\|Outputdir=" $E/UnrealEd/Private/Commandlets/CookCommandlet.cpp $E/UnrealEd/Private/CookOnTheFlyServer.cpp | wc -l) MemoryMaxUsedPhysical=$(grep -rn "MemoryMaxUsedPhysical" $E/UnrealEd/Private/ | wc -l)"
echo "MAP IMPORTADD | $(grep -n "IMPORTADD" $E/UnrealEd/Private/EditorServer.cpp | head -2 | tr -d '\t' | tr '\n' ' ')"
echo "LevelFactory brush | $(grep -c "GetBEGIN(&Str,TEXT(\"Brush\"))" $E/UnrealEd/Private/EditorObject.cpp) AVolume::PostEditImport=$(grep -rn "AVolume::PostEditImport" $R/Engine/Private/Volume.cpp | wc -l)"
echo "AllowCPUDevices | $(grep -n "AllowCPUDevices" $R/VulkanRHI/Private/VulkanRHI.cpp | head -1 | tr -d '\t' | cut -c1-200)"
echo "UnrealLightmass | $(ls -d $S/Programs/UnrealLightmass 2>/dev/null) GPULightmass=$(ls -d $P/Experimental/GPULightmass 2>/dev/null | wc -l)"
echo "AtmosphericFog class | $(grep -rln "class .*AAtmosphericFog " $R/Engine 2>/dev/null | wc -l)"
PY=$(ls -d $P/Experimental/PythonScriptPlugin 2>/dev/null)
echo "python | $(ls $S/ThirdParty/Python3/Linux/lib 2>/dev/null | head -3 | tr '\n' ' ') $(ls $S/ThirdParty/Python3/Linux/include 2>/dev/null | tr '\n' ' ') ver=$(cat $S/ThirdParty/Python3/Python3.tps 2>/dev/null | grep -o -i "python [0-9.]*" | head -1)"
echo "py callbacks | register_slate_post_tick_callback=$(grep -rn "register_slate_post_tick_callback" $PY/Source 2>/dev/null | wc -l) get_editor_subsystem=$(grep -rn "\"get_editor_subsystem\"" $PY/Source 2>/dev/null | wc -l) load_class=$(grep -rn "\"load_class\"" $PY/Source | wc -l) import_text=$(grep -rn "\"import_text\"" $PY/Source | wc -l) get_default_object=$(grep -rn "\"get_default_object\"" $PY/Source | wc -l)"
echo "pythonscript commandlet | $(ls $PY/Source/PythonScriptPlugin/Private/PythonScriptCommandlet.cpp 2>/dev/null | wc -l)"
echo "version | $(grep -E '"(Major|Minor|Patch)Version"' $UE/Engine/Build/Build.version | tr -d ' \n')"
