# Cloth, soft tissue and muscle

Secondary motion is movement added in the player on top of a finished, skinned character. It never replaces good skinning: with the simulation off, the outfit must still fit.

## Decide what to simulate

- Simulate a coarse cage for each loose garment and bind the drawn mesh to it. A few thousand cage points for two clothed characters is enough.
- Leave skin-tight layers out. They move a centimetre at most, so let them follow the skin and the soft tissue.
- Pull each cage point toward its skinned position and limit how far it may leave it, by garment and distance from a seam. Hanging straps can follow their skinned shape and swing about it. Fully free straps catch on a moving thigh and end up behind the legs.
- Collide with capsules fitted to the exported body. Push a point out on the side its target is on, so a limb cannot carry cloth through itself.

## Soft tissue and muscle

- Give the body a sparse set of spring points under the skin, each following its bone with a delay. Tune by region: stiff at the forearm and shin, loose at the belly and thigh. Spread the movement over the whole body.
- Drive muscle from the effort of the current move and use it twice: a tensed region bulges a little and its springs stiffen.
- Keep it in the background: the viewer should notice the move, not the cloth or the body. Start low and settle soon after a landing. Store the settings per region, and offer a strength control that goes to zero.
- Add an impulse at the point of a landed hit.

## Keep it cheap

- Run it in GPU compute and let the vertex shader read the result from the same buffer. Reading results back to the CPU stalls the frame.
- Count dispatches. Solving constraints one colour at a time with a separate stretch limit took 224 dispatches a frame on Saltline. One pass per iteration over all points, with both rules in it and over-relaxation, took 51 and cut the time on an integrated GPU from about 12 ms to about 2.
- Compute each constraint's reference length once a frame instead of in every pass.
- Prepare cages in a worker and let play begin before they are ready.
- Measure on the slowest graphics chip you support. A desktop card hides a cost that takes most of a frame on a laptop.

## Check it

Play the same scripted moves with the simulation at zero, normal and full strength, and at 30, 60 and 144 frames a second. Record edge stretch against the longer of the bind and skinned length, depth inside the capsules, how many points of an inner layer show through an outer one, and movement left after a few seconds of standing still. Then look at it: numbers do not show a crumpled collar. Test taking a garment off, switching characters, a hidden tab that comes back, and a browser without compute support.
