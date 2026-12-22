// Muscle effort read from what a character is doing: strikes, kicks, gait,
// jumps, landings and guard. Values are 0..1 targets per region and side;
// TissueWorld smooths them with each region's rise and fall times.

import type { Region, Side } from './tissue.ts';
import { performancePose } from '../world/performance.ts';
import type { Actor } from '../world/actor.ts';

export type Efforts = (region: Region, side: Side, value: number) => void;

const bump = (phase: number) => Math.max(0, Math.cos(2 * Math.PI * phase)) ** 2;

export function effortsOf(actor: Actor, set: Efforts): void {
  const level = new Map<string, [Region, Side, number]>();
  const add = (region: Region, side: Side, value: number) => {
    const key = `${region}/${side}`;
    const old = level.get(key);
    if (!old || value > old[2]) level.set(key, [region, side, value]);
  };
  const trunk = (region: Region, value: number) => { for (const s of ['center', 'left', 'right'] as const) add(region, s, value); };
  const leg = (side: Side, thigh: number, calf: number, glutes: number) => { add('thigh', side, thigh); add('calf', side, calf); add('glutes', side, glutes); };
  const arm = (side: Side, upper: number, fore: number) => { add('upper_arm', side, upper); add('forearm', side, fore); };

  // Posture: a little tone everywhere it shows.
  const guard = actor.guard;
  for (const s of ['left', 'right'] as const) {
    arm(s, 0.08 + 0.3 * guard, 0.06 + 0.35 * guard);
    leg(s, 0.08 + 0.15 * guard, 0.08 + 0.2 * guard, 0.05);
  }
  trunk('belly', 0.1 * guard);

  // Gait: each leg drives during its own stance, harder when running.
  const drive = actor.air > 0 ? 0 : actor.pace * (0.35 + 0.65 * actor.sprint);
  for (const [s, offset] of [['left', 0], ['right', 0.5]] as const) {
    const push = drive * (0.2 + 0.8 * bump(actor.phase + offset - 0.12));
    leg(s, push, drive * (0.2 + 0.8 * bump(actor.phase + offset - 0.3)), push * 0.8);
    arm(s, 0.45 * actor.sprint * (0.3 + 0.7 * bump(actor.phase + offset + 0.5)), 0.2 * actor.sprint);
  }

  // Jump: load, flight, landing. How long a landing lasts comes from the
  // action being played, so retimed clips need no change here.
  const action = actor.action;
  const landing = action?.kind === 'land' ? Math.max(0, 1 - action.time / action.clip.seconds) : 0;
  const load = actor.crouch > 0 ? 1 : Math.min(1, 1.6 * landing);
  if (load > 0) {
    for (const s of ['left', 'right'] as const) leg(s, load, load, load);
    trunk('belly', 0.7 * load);
  }
  if (actor.air > 0) for (const s of ['left', 'right'] as const) leg(s, 0.3, 0.3, 0.2);

  // Being hit: the trunk braces and lets go as the reaction plays out.
  const hurt = actor.hurt;
  if (hurt) {
    const brace = Math.min(1, hurt.scale) * Math.max(0, 1 - hurt.time / hurt.clip.seconds);
    trunk('belly', 0.8 * brace);
    trunk('back', 0.5 * brace);
  }

  // Moves: the limb comes from the move itself, the timing from its envelopes.
  const playing = actor.moves.current;
  if (playing) {
    const { extend, arc } = performancePose(playing);
    const hit = Math.max(0, Math.min(1, extend)), wind = Math.max(0, Math.min(1, arc));
    const effort = Math.max(hit, 0.45 * wind);
    const limb = playing.spec.limb;
    if (!limb) {
      trunk('belly', 0.7 * wind); trunk('back', 0.5 * wind);
      for (const s of ['left', 'right'] as const) leg(s, 0.45 * wind, 0.35 * wind, 0.3 * wind);
    } else {
      const side = limb.startsWith('left') ? 'left' : 'right';
      if (limb.endsWith('hand')) {
        arm(side, effort, effort);
        trunk('back', 0.65 * hit); trunk('chest', 0.55 * hit); trunk('belly', 0.65 * effort);
      } else {
        leg(side, Math.max(hit, 0.6 * wind), Math.max(0.8 * hit, 0.4 * wind), 0.6 * effort);
        leg(side === 'left' ? 'right' : 'left', 0.7 * wind, 0.6 * wind, 0.9 * wind);
        trunk('belly', Math.max(0.8 * hit, 0.5 * wind));
      }
    }
  }
  for (const [region, side, value] of level.values()) set(region, side, value);
}
