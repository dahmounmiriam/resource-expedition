import { Bone, Euler, MathUtils, Quaternion, Skeleton, Vector3 } from "three";
import type { Look, Move } from "@/lib/persona";
import type { P3 } from "./sculpt";

/** Every joint, in the order the skeleton lists them. A warrior faces +Z, so its left hand is at +X. */
export const B = {
  hips: 0, spine: 1, chest: 2, neck: 3, head: 4,
  armL: 5, foreL: 6, handL: 7, armR: 8, foreR: 9, handR: 10,
  legL: 11, shinL: 12, footL: 13, legR: 14, shinR: 15, footR: 16,
  cape1: 17, cape2: 18, cape3: 19,
} as const;
export type Joint = keyof typeof B;

/** Where each joint sits while the figure is being sculpted, standing with its arms down. */
export const JOINTS: Record<Joint, { at: P3; on: Joint | null }> = {
  hips: { at: [0, 0.95, 0], on: null },
  spine: { at: [0, 1.08, 0], on: "hips" },
  chest: { at: [0, 1.26, 0], on: "spine" },
  neck: { at: [0, 1.51, -0.01], on: "chest" },
  head: { at: [0, 1.59, 0], on: "neck" },
  armL: { at: [0.215, 1.44, 0], on: "chest" },
  foreL: { at: [0.24, 1.17, 0], on: "armL" },
  handL: { at: [0.25, 0.92, 0.015], on: "foreL" },
  armR: { at: [-0.215, 1.44, 0], on: "chest" },
  foreR: { at: [-0.24, 1.17, 0], on: "armR" },
  handR: { at: [-0.25, 0.92, 0.015], on: "foreR" },
  legL: { at: [0.1, 0.93, 0], on: "hips" },
  shinL: { at: [0.115, 0.5, 0.01], on: "legL" },
  footL: { at: [0.12, 0.09, -0.01], on: "shinL" },
  legR: { at: [-0.1, 0.93, 0], on: "hips" },
  shinR: { at: [-0.115, 0.5, 0.01], on: "legR" },
  footR: { at: [-0.12, 0.09, -0.01], on: "shinR" },
  cape1: { at: [0, 1.46, -0.13], on: "chest" },
  cape2: { at: [0, 1.12, -0.19], on: "cape1" },
  cape3: { at: [0, 0.74, -0.23], on: "cape2" },
};
const NAMES = Object.keys(B) as Joint[];
const THIGH = 0.43;
const SHIN = 0.41;
/** From the ankle joint to the sole. */
const SOLE = 0.09;

export function makeSkeleton(): { skeleton: Skeleton; bones: Bone[] } {
  const bones = NAMES.map((name) => {
    const bone = new Bone();
    bone.name = name;
    return bone;
  });
  NAMES.forEach((name, i) => {
    const { at, on } = JOINTS[name];
    const from: P3 = on ? JOINTS[on].at : [0, 0, 0];
    bones[i]!.position.set(at[0] - from[0], at[1] - from[1], at[2] - from[2]);
    if (on) bones[B[on]]!.add(bones[i]!);
  });
  bones[0]!.updateMatrixWorld(true);
  return { skeleton: new Skeleton(bones), bones };
}

/** Turns for some joints, in radians, plus a turn of the whole body. The hips find their own height. */
type Pose = Partial<Record<Joint, P3>>;

const add = (base: Pose, ...more: Pose[]): Pose => {
  const out: Pose = { ...base };
  for (const pose of more)
    for (const [joint, turn] of Object.entries(pose) as [Joint, P3][]) {
      const old = out[joint] ?? [0, 0, 0];
      out[joint] = [old[0] + turn[0], old[1] + turn[1], old[2] + turn[2]];
    }
  return out;
};

const mix = (a: Pose, b: Pose, t: number): Pose => {
  const out: Pose = {};
  for (const joint of NAMES) {
    const [p, q] = [a[joint], b[joint]];
    if (!p && !q) continue;
    out[joint] = [0, 1, 2].map((i) => MathUtils.lerp(p?.[i] ?? 0, q?.[i] ?? 0, t)) as P3;
  }
  return out;
};

const STANCE: Pose = {
  legL: [-0.1, 0.12, 0.09], shinL: [0.12, 0, 0], footL: [-0.02, 0.18, -0.09],
  legR: [0.07, -0.2, -0.11], shinR: [0.1, 0, 0], footR: [-0.17, -0.2, 0.11],
  spine: [0.02, 0, 0], chest: [-0.03, 0.06, 0],
};

/** Arm positions, solved so that the grip, the weapon's direction and the shield's face land where they should. */
const ARMS = {
  planted: { armR: [-0.1, -0.32, -0.34], foreR: [-1.15, -0.19, 0.08], handR: [-0.26, -0.12, 0.33] },
  shoulder: { armR: [0.05, -0.33, -0.1], foreR: [-1.39, -0.38, 0.02], handR: [-0.84, -0.21, 0.25] },
  upright: { armR: [-0.08, -0.29, -0.16], foreR: [-1.02, -0.35, -0.06], handR: [-0.14, -0.03, 0.25] },
  loose: { armR: [0.08, 0, -0.24], foreR: [-0.4, 0, 0], handR: [0, 0, 0] },
  guardLong: { armR: [0.65, -0.12, -0.41], foreR: [-1.82, -0.09, 0.03], handR: [0.83, -0.12, 0.02] },
  guardShort: { armR: [0.11, -0.11, -0.3], foreR: [-1.84, -0.34, -0.09], handR: [0.24, -0.08, 0.12] },
  raised: { armR: [-1.5, 0.46, -0.27], foreR: [-2.19, -0.27, -0.06], handR: [0.95, -0.29, -0.49] },
  landed: { armR: [-0.89, 0.12, 0.15], foreR: [-0.05, -0.1, 0.11], handR: [0.89, -0.19, -0.1] },
  raisedL: { armL: [-1.85, -1.06, -0.18], foreL: [-1.06, 0.07, -0.36], handL: [-0.12, 0.36, -0.03] },
  landedL: { armL: [-0.43, -1.11, -0.16], foreL: [-0.78, 0.9, -0.35], handL: [0.29, 0.6, -0.18] },
  drawn: { armR: [0.92, -0.97, -0.29], foreR: [-1.65, -0.64, 0.36], handR: [0.92, 0.6, 0.76] },
  thrust: { armR: [-1.05, 0.85, -0.2], foreR: [-0.04, -0.9, 0.35], handR: [0.97, -0.19, 0.75] },
  slashed: { armR: [-1.05, 0.33, 0.15], foreR: [-0.05, -0.22, 0.06], handR: [0.95, 0.05, 0.58] },
  hail: { armR: [-1.26, 0.49, -1.71], foreR: [-1.02, -0.91, 0.36], handR: [0.98, -0.58, 0.75] },
  kneel: { armR: [-0.62, -0.01, -0.74], foreR: [-1.96, -0.64, -0.09], handR: [0.91, -0.19, 0.03] },
  shield: { armL: [-0.18, -1.1, 0.44], foreL: [-1.43, 0.63, -0.2] },
  shieldUp: { armL: [-1.19, -1.26, -0.15], foreL: [-1.08, 0.9, -0.35] },
  bow: { armL: [0.04, 0.24, 0.23], foreL: [-1.04, 0.23, 0.04], handL: [-0.36, 0.11, -0.05] },
  hip: { armL: [0.72, -0.54, 0.72], foreL: [-1.56, 0.57, -0.11], handL: [0.95, 0.11, -0.09] },
} satisfies Record<string, Pose>;

const isLong = (look: Look) => look.weapon === "spear" || look.weapon === "staff";

/** How each weapon is carried when nothing is happening. */
function carry(look: Look): Pose {
  if (look.weapon === "bow") return { ...ARMS.loose, ...ARMS.bow };
  const right = isLong(look) ? ARMS.planted : look.weapon === "sword" ? ARMS.upright : ARMS.shoulder;
  return { ...right, ...(look.shield === "none" ? ARMS.hip : ARMS.shield) };
}

const wave = (t: number, speed: number, shift = 0) => Math.sin(t * speed + shift);
const ease = (x: number) => x * x * (3 - 2 * x);

/** The pose for a movement at a moment. Swings, marching and kneeling are all worked out from the clock. */
export function pose(move: Move, t: number, look: Look, energy: number): Pose {
  const breath = wave(t, 1.7);
  const weary = energy < 20 ? 1 : 0;
  const shielded = look.shield !== "none";
  const alive: Pose = {
    chest: [breath * 0.018 + weary * 0.26, 0, 0],
    spine: [weary * 0.16, wave(t, 0.43) * 0.05, wave(t, 0.61) * 0.015],
    head: [breath * -0.012 + weary * 0.3, wave(t, 0.37, look.seed) * 0.3 + wave(t, 0.9, look.seed) * 0.08, 0],
    armL: [breath * 0.02, 0, 0], armR: [breath * -0.012, 0, 0],
  };
  const ready: Pose = {
    ...STANCE, legL: [-0.42, 0.1, 0.08], shinL: [0.5, 0, 0], footL: [-0.06, 0, -0.08],
    legR: [0.3, -0.3, -0.1], shinR: [0.26, 0, 0], footR: [-0.52, 0, 0.1],
  };
  switch (move) {
    case "march": {
      const p = t * 4.6;
      const step = (side: number): [P3, P3, P3] => {
        const s = Math.sin(p + side);
        const lift = Math.max(0, Math.cos(p + side));
        const thigh = -s * 0.42 - lift * 0.22;
        const shin = 0.12 + lift * 0.85;
        return [[thigh, 0, 0], [shin, 0, 0], [-(thigh + shin) * 0.85, 0, 0]];
      };
      const [legL, shinL, footL] = step(0);
      const [legR, shinR, footR] = step(Math.PI);
      const left = shielded || look.weapon === "bow" ? {} : { armL: [Math.sin(p) * 0.5, 0, 0.16] as P3, foreL: [-0.55, 0, 0] as P3, handL: [0, 0, 0] as P3 };
      return add({ ...carry(look), ...left, legL, shinL, footL, legR, shinR, footR }, {
        hips: [0, Math.sin(p) * 0.09, Math.cos(p) * 0.03], spine: [0.07, Math.sin(p) * -0.06, 0], chest: [weary * 0.2, Math.sin(p) * -0.09, 0],
        armR: [Math.sin(p) * -0.07, 0, 0], head: [-0.06 + weary * 0.3, 0, 0],
      });
    }
    case "chop":
    case "hammer": {
      const k = (t * (move === "chop" ? 0.62 : 0.95)) % 1;
      // Slow lift, quick fall, a beat of rest where the blow lands.
      const up = k < 0.45 ? ease(k / 0.45) : k < 0.55 ? 1 : k < 0.7 ? 1 - ease((k - 0.55) / 0.15) : 0;
      const bend = 1 - up;
      const arms = mix({ ...ARMS.landed, ...(shielded ? ARMS.shield : ARMS.landedL) }, { ...ARMS.raised, ...(shielded ? ARMS.shield : ARMS.raisedL) }, up);
      return add({ ...ready, ...arms }, { spine: [-0.1 + bend * 0.26, 0, 0], chest: [-0.1 + bend * 0.24, 0, 0], head: [0.1, 0, 0] });
    }
    case "guard":
      return add({ ...ready, ...(look.weapon === "bow" ? carry(look) : isLong(look) ? ARMS.guardLong : ARMS.guardShort), ...(shielded ? ARMS.shieldUp : look.weapon === "bow" ? {} : ARMS.landedL) }, {
        hips: [0, -0.18, 0], chest: [0.05 + breath * 0.02, 0.06, 0], head: [0, 0.12 + wave(t, 0.7) * 0.25, 0],
      });
    case "strike": {
      const k = (t * 0.8) % 1;
      const hit = k < 0.4 ? 0 : k < 0.52 ? ease((k - 0.4) / 0.12) : k < 0.72 ? 1 : 1 - ease((k - 0.72) / 0.28);
      const arms = isLong(look) ? mix(ARMS.drawn, ARMS.thrust, hit) : mix(ARMS.raised, ARMS.slashed, hit);
      return add({ ...ready, ...(look.weapon === "bow" ? carry(look) : arms), ...(shielded ? ARMS.shieldUp : look.weapon === "bow" ? {} : ARMS.landedL) }, {
        legL: [-hit * 0.38, 0, 0], shinL: [hit * 0.35, 0, 0], footL: [hit * 0.03, 0, 0], legR: [hit * 0.25, 0, 0], footR: [-hit * 0.2, 0, 0],
        hips: [0, -0.2 + hit * 0.4, 0], spine: [hit * 0.16, 0, 0], chest: [hit * 0.08, -0.15 + hit * 0.3, 0], head: [-hit * 0.15, 0.2 - hit * 0.35, 0],
      });
    }
    case "rest":
      return add({ ...carry(look), ...(isLong(look) ? ARMS.kneel : {}) }, {
        legL: [-1.5, 0.12, 0.14], shinL: [1.5, 0, 0], legR: [-0.02, -0.1, -0.08], shinR: [1.62, 0, 0], footR: [0.75, 0, 0],
        spine: [0.08, 0, 0], chest: [0.06 + breath * 0.02, 0, 0], head: [0.3, wave(t, 0.3, look.seed) * 0.12, 0],
      });
    case "hail":
      return add({ ...STANCE, ...carry(look), ...(look.weapon === "bow" ? {} : ARMS.hail) }, alive, { armR: [wave(t, 3.2) * 0.08, 0, 0], chest: [-0.1, 0, 0], head: [-0.18, 0, 0] });
    default:
      return add({ ...STANCE, ...carry(look) }, alive);
  }
}

const euler = new Euler();
const turn = new Quaternion();

/** Moves the bones a share of the way toward a pose, then sets the hips so that the lower foot stands on the ground. */
export function apply(bones: Bone[], goal: Pose, share: number, bulk = 1): void {
  for (const name of NAMES) {
    if (name.startsWith("cape")) continue;
    const g = goal[name] ?? [0, 0, 0];
    turn.setFromEuler(euler.set(g[0], g[1], g[2]));
    const bone = bones[B[name]]!;
    if (share >= 1) bone.quaternion.copy(turn);
    else bone.quaternion.slerp(turn, share);
  }
  const reach = (leg: Bone, shin: Bone) => {
    const thigh = down.set(0, -THIGH, 0).applyQuaternion(leg.quaternion).y;
    const both = turn.copy(leg.quaternion).multiply(shin.quaternion);
    const ankle = thigh + down.set(0, -SHIN, 0).applyQuaternion(both).y;
    // A kneeling leg rests on its knee, not on its foot.
    return Math.min(ankle - SOLE, thigh - 0.065 * bulk);
  };
  const lowest = Math.min(reach(bones[B.legL]!, bones[B.shinL]!), reach(bones[B.legR]!, bones[B.shinR]!));
  bones[0]!.position.y = 0.02 - lowest;
}
const down = new Vector3();

/** Lets the cape trail behind the way the body moves. */
export function sway(bones: Bone[], move: Move, t: number): void {
  const busy = move === "march" ? 1 : move === "strike" || move === "chop" ? 0.6 : 0.25;
  const lean = move === "rest" ? -0.1 : 0;
  [B.cape1, B.cape2, B.cape3].forEach((bone, i) => {
    bones[bone]!.rotation.set(
      lean + busy * 0.14 + Math.sin(t * (1.6 + busy * 2.6) - i * 0.9) * (0.025 + busy * 0.05) * (i + 1) * 0.7,
      0,
      Math.sin(t * 1.1 - i * 0.7) * 0.02 * (i + 1),
    );
  });
}
