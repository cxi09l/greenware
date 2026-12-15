#ifndef GREENWARE_MOTION_INCLUDED
#define GREENWARE_MOTION_INCLUDED
// PointPhase.xyz is a Greenware point in metres and PointPhase.w is phase in turns.
// SlideMask.xyz uses the same axes. SlideMask.w is 1 for a moving family and 0 for a fixed one.
// Control holds anchor height, reference height, clock in turns and the transition fraction.
float3 GreenwareSlide(float4 SlideMask, float4 Control)
{
    return SlideMask.xyz * saturate(Control.w);
}

float3 GreenwareWind(float Height, float Phase, float Moving, float4 Control)
{
    float rise = Height - Control.x;
    float beat = sin(6.28318530718 * (Control.z + Phase));
    return float3(0.085, -0.025, 0.0) * beat * Moving * rise * rise / Control.y;
}

void GreenwareMotion_float(float4 PointPhase, float4 SlideMask, float4 Control, out float3 UnityOffset)
{
    float3 travel = GreenwareSlide(SlideMask, Control);
    float phase = PointPhase.w - 0.25 * travel.x;
    float3 v = travel + GreenwareWind(PointPhase.z + travel.z, phase, SlideMask.w, Control);
    UnityOffset = float3(-v.x, v.z, -v.y);
}

void GreenwareTint_float(float4 PointPhase, float4 SlideMask, float4 Control,
                         float4 Root, float4 Tip, out float3 Tint)
{
    float z = PointPhase.z + GreenwareSlide(SlideMask, Control).z;
    Tint = lerp(Root.xyz, Tip.xyz, saturate((z - Root.w) / Tip.w));
}

void GreenwareMotion_half(half4 PointPhase, half4 SlideMask, half4 Control, out half3 UnityOffset)
{
    float3 offset;
    GreenwareMotion_float(PointPhase, SlideMask, Control, offset);
    UnityOffset = (half3)offset;
}

void GreenwareTint_half(half4 PointPhase, half4 SlideMask, half4 Control,
                        half4 Root, half4 Tip, out half3 Tint)
{
    float3 colour;
    GreenwareTint_float(PointPhase, SlideMask, Control, Root, Tip, colour);
    Tint = (half3)colour;
}
#endif
