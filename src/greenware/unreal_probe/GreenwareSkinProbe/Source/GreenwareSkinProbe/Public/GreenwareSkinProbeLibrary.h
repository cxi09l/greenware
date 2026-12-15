#pragma once

#include "Kismet/BlueprintFunctionLibrary.h"
#include "GreenwareSkinProbeLibrary.generated.h"

class USkeletalMeshComponent;
class USkeletalMesh;

/** Samples the current pose of the placed component, in component-space centimetres. */
UCLASS()
class GREENWARESKINPROBE_API UGreenwareSkinProbeLibrary : public UBlueprintFunctionLibrary
{
    GENERATED_BODY()

public:
    UFUNCTION(BlueprintCallable, Category = "Greenware")
    static TArray<FVector> ReadSkinVertices(USkeletalMeshComponent* Component);

    UFUNCTION(BlueprintCallable, Category = "Greenware")
    static TArray<FVector> ReadSkinLevel(USkeletalMeshComponent* Component, int32 Level);

    UFUNCTION(BlueprintCallable, Category = "Greenware")
    static bool SetSkinSwitch(USkeletalMesh* Mesh, const TArray<float>& Sizes);

    UFUNCTION(BlueprintCallable, Category = "Greenware")
    static TArray<float> ReadSkinSwitch(USkeletalMesh* Mesh);
};
