#include "GreenwareSkinProbeLibrary.h"

#include "Components/SkeletalMeshComponent.h"
#include "Engine/SkeletalMesh.h"
#include "Modules/ModuleManager.h"
#include "SkeletalRenderPublic.h"

IMPLEMENT_MODULE(FDefaultModuleImpl, GreenwareSkinProbe)

TArray<FVector> UGreenwareSkinProbeLibrary::ReadSkinVertices(USkeletalMeshComponent* Component)
{
    return ReadSkinLevel(Component, 0);
}

TArray<FVector> UGreenwareSkinProbeLibrary::ReadSkinLevel(USkeletalMeshComponent* Component, int32 Level)
{
    TArray<FVector> Positions;
    if (!IsValid(Component) || !Component->IsRegistered() || !Component->GetMeshObject() ||
        !Component->GetSkinnedAsset() || Level < 0 || Level >= Component->GetSkinnedAsset()->GetLODNum())
    {
        return Positions;
    }

    TArray<FFinalSkinVertex> Vertices;
    Component->GetCPUSkinnedVertices(Vertices, Level);
    Positions.Reserve(Vertices.Num());
    for (const FFinalSkinVertex& Vertex : Vertices)
    {
        Positions.Emplace(Vertex.Position);
    }
    return Positions;
}

bool UGreenwareSkinProbeLibrary::SetSkinSwitch(USkeletalMesh* Mesh, const TArray<float>& Sizes)
{
    if (!IsValid(Mesh) || Sizes.Num() != Mesh->GetLODNum() || Sizes.IsEmpty())
    {
        return false;
    }
    for (int32 Index = 0; Index < Sizes.Num(); ++Index)
    {
        if (!FMath::IsFinite(Sizes[Index]) || Sizes[Index] <= 0.0f ||
            (Index > 0 && Sizes[Index] >= Sizes[Index - 1]) || !Mesh->GetLODInfo(Index))
        {
            return false;
        }
    }
    Mesh->Modify();
    for (int32 Index = 0; Index < Sizes.Num(); ++Index)
    {
        FSkeletalMeshLODInfo* Info = Mesh->GetLODInfo(Index);
        Info->ScreenSize.Default = Sizes[Index];
        Info->LODHysteresis = 0.0f;
    }
    Mesh->PostEditChange();
    return true;
}

TArray<float> UGreenwareSkinProbeLibrary::ReadSkinSwitch(USkeletalMesh* Mesh)
{
    TArray<float> Sizes;
    if (IsValid(Mesh))
    {
        for (int32 Index = 0; Index < Mesh->GetLODNum(); ++Index)
        {
            Sizes.Add(Mesh->GetLODInfo(Index)->ScreenSize.GetValue());
        }
    }
    return Sizes;
}
