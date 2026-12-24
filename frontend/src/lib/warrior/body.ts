import type { BufferGeometry } from "three";
import { randomFrom, type Look } from "@/lib/persona";
import { quiver, shield, weapon } from "./arms";
import { coif, face, hair, helmet } from "./head";
import { DARK, fur, GOLD, HIDE, IRON, IVORY, LEATHER, LINEN, MAIL, skin, SLATE, STEEL, TEAM, TEAM_DEEP, WAX, WOOL } from "./paints";
import { B, type Joint } from "./rig";
import { place, Sculptor, type P3, type Paint, type Ring, type Weights } from "./sculpt";

const on = (joint: Joint): Weights => [[B[joint], 1]];
const between = (a: Joint, b: Joint, t = 0.5): Weights => [[B[a], 1 - t], [B[b], t]];
const FRONT = Math.PI / 2;
const step = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
const TORSO: [y: number, rx: number, rz: number, z: number, w: Weights][] = [
  [0.87, 0.128, 0.108, 0, on("hips")], [0.95, 0.15, 0.118, 0, on("hips")], [1.04, 0.138, 0.106, 0.002, between("hips", "spine")],
  [1.13, 0.134, 0.104, 0.004, on("spine")], [1.23, 0.158, 0.122, 0.006, between("spine", "chest")], [1.33, 0.184, 0.137, 0.006, on("chest")],
  [1.42, 0.182, 0.126, 0, on("chest")], [1.475, 0.13, 0.096, -0.004, on("chest")], [1.525, 0.064, 0.064, -0.004, between("chest", "neck")],
];

/** Builds the whole figure, standing with its arms down. The rig poses it from there. */
export function sculptWarrior(look: Look, detail = 1): BufferGeometry {
  const s = new Sculptor(detail);
  const k = look.bulk;
  const next = randomFrom(`outfit${look.seed}`);
  const trim = look.gilded ? GOLD : IRON;
  const plate = look.gilded && look.calling === "captain" ? GOLD : STEEL;
  const flesh = skin(look.skin);
  const heavy = look.calling === "knight" || look.calling === "captain";

  /** The torso, `out` metres above the body, from one height to another. */
  const wrap = (from: number, until: number, out: number, paint: Paint, shape?: (a: number, t: number) => number, sides = 32) => {
    const rows = TORSO.filter(([y]) => y >= from - 1e-6 && y <= until + 1e-6);
    s.loft(rows.map(([y, rx, rz, z, w]): Ring => ({ at: [0, y, z], rx: rx * k + out, rz: rz * k + out, n: 2.25, w })), paint, { sides, smooth: 4, shape });
  };
  /** A point on the front or side of the torso. */
  const onTorso = (a: number, y: number, out: number): P3 => {
    const i = Math.max(0, Math.min(TORSO.length - 2, TORSO.findIndex((r) => r[0] > y) - 1));
    const [p, q] = [TORSO[i]!, TORSO[i + 1]!];
    const t = (y - p[0]) / (q[0] - p[0]);
    const mix = (j: 1 | 2 | 3) => p[j] + (q[j] - p[j]) * t;
    return [Math.cos(a) * (mix(1) * k + out), y, mix(3) + Math.sin(a) * (mix(2) * k + out)];
  };

  // --- legs ---------------------------------------------------------------------
  const trousers = { knight: MAIL, captain: SLATE, ranger: WOOL, raider: LINEN, mason: WOOL, herald: SLATE }[look.calling];
  const boots = look.calling === "ranger" || look.calling === "herald" ? LEATHER : HIDE;
  for (const [L, side] of [["L", 1], ["R", -1]] as const) {
    const [leg, shin, foot, arm, fore, hand] = [`leg${L}`, `shin${L}`, `foot${L}`, `arm${L}`, `fore${L}`, `hand${L}`] as [Joint, Joint, Joint, Joint, Joint, Joint];
    const ring = (x: number, y: number, z: number, rx: number, rz: number, w: Weights, n = 2): Ring => ({ at: [side * x, y, z], rx, rz, n, w });
    s.loft([
      ring(0.085, 0.965, 0, 0.082 * k, 0.1 * k, between("hips", leg, 0.4)), ring(0.1, 0.86, 0, 0.092 * k, 0.1 * k, on(leg)),
      ring(0.108, 0.68, 0.005, 0.076 * k, 0.084 * k, on(leg)), ring(0.114, 0.56, 0.01, 0.06 * k, 0.067 * k, between(leg, shin, 0.18)),
      ring(0.115, 0.5, 0.012, 0.056 * k, 0.062 * k, between(leg, shin)), ring(0.116, 0.43, 0.004, 0.056 * k, 0.064 * k, between(leg, shin, 0.86)),
      ring(0.118, 0.32, -0.008, 0.058 * k, 0.066 * k, on(shin)), ring(0.12, 0.12, -0.01, 0.043, 0.049, on(shin)),
    ], trousers, { sides: 18 });
    const high = look.calling === "ranger" ? 0.43 : 0.36;
    s.loft([
      ring(0.12, 0.075, -0.012, 0.049, 0.058, between(shin, foot, 0.5)), ring(0.12, 0.16, -0.012, 0.052, 0.058, on(shin)),
      ring(0.118, high - 0.08, -0.008, 0.068 * k, 0.075 * k, on(shin)), ring(0.117, high, -0.004, 0.071 * k, 0.078 * k, on(shin)),
      ring(0.117, high + 0.005, -0.004, 0.079 * k, 0.086 * k, on(shin)), ring(0.117, high - 0.045, -0.006, 0.08 * k, 0.087 * k, on(shin)),
    ], boots, { sides: 18, shape: (a, t) => 1 + Math.sin(t * 40) * 0.012 * step(0.5, 0.1, t) + Math.sin(a * 3) * 0.006 });
    const shoe = heavy ? STEEL : boots;
    s.loft([[-0.088, 0.026, 0.026, 0.05], [-0.072, 0.045, 0.044, 0.05], [-0.01, 0.05, 0.056, 0.058], [0.055, 0.053, 0.045, 0.047], [0.115, 0.055, 0.033, 0.035], [0.155, 0.043, 0.025, 0.028], [0.176, 0.012, 0.009, 0.026]]
      .map(([z, rx, ry, y]) => ({ at: [side * (0.12 + Math.max(0, z!) * 0.12), y!, z!] as P3, rx: rx!, rz: ry!, n: 2.7, w: on(foot) })), shoe,
    { sides: 18, front: [0, 1, 0], shape: heavy ? (_, t) => 1 + ((t * 9) % 1) * 0.045 : undefined });
    s.loft([[-0.09, 0.034], [0.0, 0.05], [0.09, 0.056], [0.172, 0.03]].map(([z, rx]) => ({ at: [side * (0.12 + Math.max(0, z!) * 0.12), 0.012, z!] as P3, rx: rx!, rz: 0.011, n: 4, w: on(foot) })), HIDE, { sides: 12, front: [0, 1, 0], caps: [true, true] });

    if (heavy) {
      // Shin guards and knee plates
      s.loft([ring(0.12, 0.115, -0.006, 0.054, 0.063, on(shin)), ring(0.119, 0.2, -0.008, 0.062, 0.07, on(shin)), ring(0.118, 0.33, -0.006, 0.072 * k, 0.082 * k, on(shin)), ring(0.117, 0.44, 0.004, 0.071 * k, 0.08 * k, on(shin))],
        plate, { sides: 24, shape: (a) => 1 + 0.1 * Math.exp(-(((a - FRONT) / 0.3) ** 2)) });
      s.solid(s.sphere(1, 18, 12), place([side * 0.115, 0.505, 0.034], [0, 0, 0], [0.066 * k, 0.068, 0.056 * k]), plate, between(leg, shin));
      s.solid(s.torus(0.058 * k, 0.0062, 8, 26), place([side * 0.115, 0.505, 0.05], [0.1, 0, 0]), trim, between(leg, shin));
      s.solid(s.sphere(1, 12, 8), place([side * (0.115 + 0.062 * k), 0.505, 0.012], [0, 0, 0], [0.012, 0.042, 0.042]), plate, between(leg, shin));
    }
    if (look.calling === "knight")
      s.loft([ring(0.112, 0.575, 0.01, 0.071 * k, 0.079 * k, on(leg)), ring(0.109, 0.68, 0.006, 0.084 * k, 0.094 * k, on(leg)), ring(0.103, 0.8, 0.003, 0.097 * k, 0.108 * k, on(leg))], STEEL, { sides: 22, shape: (a) => 1 + 0.06 * Math.exp(-(((a - FRONT) / 0.3) ** 2)) });
    if (look.calling === "raider")
      for (let i = 0; i < 5; i++) s.cord(Array.from({ length: 14 }, (_, j): P3 => {
        const a = (j / 14) * Math.PI * 2;
        return [side * 0.119 + Math.cos(a) * (0.056 + i * 0.0045) * k, 0.13 + i * 0.05 + Math.cos(a) * 0.012, -0.01 + Math.sin(a) * (0.062 + i * 0.005) * k];
      }), 0.0058, LEATHER, on(shin), { closed: true });

    // --- arms -------------------------------------------------------------------
    const bare = look.calling === "raider";
    const sleeve = { knight: MAIL, captain: TEAM, ranger: LINEN, raider: flesh, mason: LINEN, herald: TEAM_DEEP }[look.calling];
    const [x0, x1, x2] = [0.215 * (0.6 + 0.4 * k), 0.24 * (0.6 + 0.4 * k), 0.25 * (0.6 + 0.4 * k)];
    s.loft([
      ring(x0 - 0.045, 1.485, 0, 0.03, 0.045, between("chest", arm, 0.3)), ring(x0 - 0.004, 1.452, 0, 0.066 * k, 0.074 * k, between("chest", arm, 0.7)),
      ring(x0 + 0.01, 1.39, 0, 0.066 * k, 0.074 * k, on(arm)), ring(x0 + 0.016, 1.29, 0.002, (bare ? 0.06 : 0.056) * k, (bare ? 0.066 : 0.06) * k, on(arm)),
      ring(x1, 1.2, 0, 0.046 * k, 0.05 * k, between(arm, fore, 0.3)), ring(x1, 1.165, 0, 0.045 * k, 0.05 * k, between(arm, fore, 0.6)),
      ring(x1 + 0.003, 1.1, 0.004, 0.051 * k, 0.055 * k, on(fore)), ring(x2 - 0.004, 1.0, 0.01, 0.039 * k, 0.042 * k, on(fore)), ring(x2, 0.93, 0.014, 0.029, 0.034, between(fore, hand, 0.4)),
    ], sleeve, { sides: 18, shape: bare ? (a, t) => 1 + 0.05 * Math.exp(-(((a - FRONT) / 0.7) ** 2) - ((t - 0.35) / 0.09) ** 2) : undefined });
    const guard = heavy ? plate : look.calling === "herald" ? IVORY : LEATHER;
    s.loft([ring(x2, 0.945, 0.014, 0.036, 0.041, on(fore)), ring(x2 - 0.003, 1.0, 0.01, 0.045 * k, 0.049 * k, on(fore)), ring(x1 + 0.004, 1.09, 0.005, 0.058 * k, 0.062 * k, on(fore)), ring(x1 + 0.002, 1.115, 0.004, 0.061 * k, 0.065 * k, on(fore))], guard, { sides: 20 });
    for (const [y, r] of [[1.115, 0.062], [0.95, 0.037]] as const)
      s.cord(Array.from({ length: 20 }, (_, j): P3 => [side * (y > 1 ? x1 + 0.002 : x2) + Math.cos((j / 20) * Math.PI * 2) * r * (y > 1 ? k : 1), y, 0.006 + Math.sin((j / 20) * Math.PI * 2) * (r + 0.004) * (y > 1 ? k : 1)]), 0.0052, trim, on(fore), { closed: true });
    if (heavy) s.solid(s.sphere(1, 16, 10), place([side * x1, 1.178, -0.008], [0, 0, 0], [0.057 * k, 0.05, 0.06 * k]), plate, between(arm, fore));
    if (bare) for (const y of [1.33, 1.312]) s.cord(Array.from({ length: 20 }, (_, j): P3 => [side * (x0 + 0.014) + Math.cos((j / 20) * Math.PI * 2) * 0.066 * k, y, Math.sin((j / 20) * Math.PI * 2) * 0.072 * k]), 0.0062, GOLD, on(arm), { closed: true });
    // A closed fist. Weapons pass through it from back to front.
    const glove = heavy ? STEEL : look.calling === "raider" || look.calling === "herald" ? flesh : HIDE;
    const [hx, hy, hz] = [side * x2, 0.862, 0.018];
    s.solid(s.box(0.036, 0.074, 0.08, 4, 0.016), place([hx + side * 0.021, hy + 0.014, hz]), glove, on(hand));
    for (let i = 0; i < 4; i++)
      s.solid(s.torus(0.0285, 0.0118, 8, 14, 4.3), place([hx, hy, hz + 0.0305 - i * 0.0205], [0, 0, side > 0 ? 1.92 : -3.08]), glove, on(hand), 1 - i * 0.02);
    s.solid(s.torus(0.03, 0.0128, 8, 12, 2.4), place([hx - side * 0.002, hy + 0.012, hz + 0.036], [0.5, 0, side > 0 ? 0.35 : 0.39]), glove, on(hand));

    pauldron(side, arm);
  }

  function pauldron(side: 1 | -1, arm: Joint): void {
    const w = between("chest", arm, 0.62);
    const dome = (top: number, bottom: number, size: number, paint: Paint, edge: Paint | null, tilt = 0.34) => {
      const at = (u: number, v: number): P3 => {
        const a = u * Math.PI * 2;
        const e = top + (bottom - top) * v;
        const [x, y, z] = [Math.cos(e) * Math.cos(a) * size, Math.sin(e) * size * 0.98, Math.cos(e) * Math.sin(a) * size * 1.12];
        return [side * (0.212 * (0.55 + 0.45 * k) + 0.012 + x * Math.cos(tilt) + y * Math.sin(tilt)), 1.432 - x * Math.sin(tilt) + y * Math.cos(tilt), z];
      };
      s.grid(30, 8, at, { paint, closed: true, weights: () => w });
      if (edge) s.cord(Array.from({ length: 30 }, (_, i) => at(i / 30, 1)), 0.0058, edge, w, { closed: true });
    };
    switch (look.calling) {
      case "knight":
      case "captain":
        dome(-0.02, -0.62, 0.112 * k, plate, trim);
        dome(0.2, -0.3, 0.112 * k, plate, trim);
        dome(1.57, 0.02, 0.114 * k, plate, trim);
        break;
      case "mason":
        dome(1.57, -0.1, 0.103 * k, LEATHER, trim);
        break;
      case "herald":
        dome(1.57, 0.12, 0.1 * k, look.gilded ? GOLD : STEEL, look.gilded ? STEEL : GOLD);
        break;
      default:
    }
  }

  // --- body and outfit ------------------------------------------------------------
  s.loft([[1.47, 0.07, 0.07], [1.54, 0.055, 0.06], [1.6, 0.054, 0.062], [1.64, 0.05, 0.06]].map(([y, rx, rz], i) => ({ at: [0, y!, -0.004] as P3, rx: rx!, rz: rz!, w: i < 1 ? on("chest") : i < 2 ? on("neck") : on("head") })), flesh, { sides: 16 });

  /** Cloth or mail hanging from the belt. It follows both legs. */
  const skirt = (from: number, to: number, flare: number, paint: Paint | ((u: number, v: number) => Paint), folds: number, depth = 0.05, out = 0) =>
    s.grid(64, 12, (u, v) => {
      const a = u * Math.PI * 2;
      const fold = 1 + Math.sin(a * folds + Math.sin(a * 3)) * depth * v;
      const drop = (from - to) * v;
      // Clears the hips first, then flares.
      const r = (0.156 + 0.056 * step(0, 0.17, drop) + v * flare) * k * fold + out;
      return [Math.cos(a) * r, from + (to - from) * v + Math.sin(a * folds) * 0.006 * v, Math.sin(a) * r * 0.87 + 0.004];
    }, {
      paint, closed: true, shade: (u, v) => 0.95 + Math.sin(u * Math.PI * 2 * folds + Math.sin(u * Math.PI * 6)) * 0.2 * v,
      weights: (u, v) => {
        const left = step(-0.55, 0.55, Math.cos(u * Math.PI * 2));
        const pull = 0.94 * step(0.02, 0.3, (from - to) * v);
        return [[B.hips, 1 - pull], [B.legL, pull * left], [B.legR, pull * (1 - left)]];
      },
    });
  const belt = (y: number, paint: Paint, wide = 0.026, out = 0.02) => {
    s.loft([[-1, 0], [-0.9, 0.006], [0.9, 0.006], [1, 0]].map(([t, o]) => ({ at: [0, y + t! * wide, 0.002] as P3, rx: 0.14 * k + out + o!, rz: 0.108 * k + out + o!, n: 2.25, w: between("hips", "spine", 0.4) })), paint, { sides: 32, smooth: 1 });
    const z = 0.11 * k + out + 0.006;
    s.solid(s.box(0.062, 0.058, 0.014, 3, 0.006), place([0, y, z]), trim === IRON ? STEEL : GOLD, between("hips", "spine", 0.4));
    s.solid(s.box(0.036, 0.03, 0.016, 2, 0.004), place([0, y, z + 0.002]), HIDE, between("hips", "spine", 0.4));
  };

  switch (look.calling) {
    case "knight": {
      wrap(0.87, 1.525, 0.004, MAIL);
      skirt(1.02, 0.56, 0.02, MAIL, 7, 0.02, -0.014);
      wrap(0.95, 1.475, 0.015, TEAM, (a, t) => 1 + Math.sin(a * 9) * 0.008 * (1 - t));
      skirt(1.04, 0.62, 0.045, TEAM, 9);
      if (look.gilded) {
        wrap(1.13, 1.42, 0.026, STEEL, chestPlate);
        for (const y of [1.14, 1.415]) s.cord(Array.from({ length: 40 }, (_, i) => onTorso((i / 40) * Math.PI * 2, y, 0.03)), 0.0068, GOLD, y > 1.3 ? on("chest") : on("spine"), { closed: true });
      } else emblem();
      if (!look.faceShown) coif(s);
      break;
    }
    case "captain": {
      wrap(0.87, 1.525, 0.004, TEAM);
      skirt(1.03, 0.66, 0.02, TEAM, 11, 0.05, -0.006);
      wrap(1.04, 1.475, 0.018, plate, chestPlate, 48);
      s.cord(Array.from({ length: 40 }, (_, i) => onTorso((i / 40) * Math.PI * 2, 1.05, 0.023)), 0.0078, trim, between("hips", "spine", 0.5), { closed: true });
      for (let i = 0; i < 18; i++) {
        const a = (i / 18) * Math.PI * 2;
        const left = step(-0.5, 0.5, Math.cos(a));
        const strip = (v: number): Weights => [[B.hips, 1 - v * 0.8], [B.legL, v * 0.8 * left], [B.legR, v * 0.8 * (1 - left)]];
        s.grid(4, 6, (u, v) => {
          const b = a + (u - 0.5) * 0.29;
          const r = (0.164 + 0.056 * step(0, 0.17, v * 0.24)) * k + 0.012;
          return [Math.cos(b) * r, 1.045 - v * 0.24, Math.sin(b) * r * 0.85];
        }, { paint: (_, v) => (v > 0.88 ? GOLD : LEATHER), weights: (_, v) => strip(v), shade: (u) => 0.72 + Math.sin(u * Math.PI) * 0.34 });
        s.solid(s.sphere(0.0085, 8, 6), place([Math.cos(a) * (0.212 * k + 0.014), 0.925, Math.sin(a) * (0.212 * k + 0.014) * 0.85]), GOLD, strip(0.5));
      }
      sash();
      break;
    }
    case "ranger": {
      wrap(0.87, 1.525, 0.004, LINEN);
      wrap(0.95, 1.475, 0.014, LEATHER, (a, t) => 1 + 0.012 * Math.sin(t * 34) * step(0.9, 0.5, t) + 0.02 * chestShape(a, t));
      skirt(1.03, 0.68, 0.025, LEATHER, 6, 0.03);
      for (let i = 0; i < 6; i++) {
        const y = 1.12 + i * 0.045;
        s.cord([onTorso(FRONT + 0.16, y, 0.02), onTorso(FRONT, y + 0.016, 0.026), onTorso(FRONT - 0.16, y, 0.02)], 0.0042, IVORY, on(y > 1.25 ? "chest" : "spine"));
      }
      break;
    }
    case "raider": {
      wrap(0.87, 1.525, 0.004, MAIL);
      skirt(1.02, 0.6, 0.02, MAIL, 7, 0.02, -0.014);
      skirt(1.05, 0.67, 0.035, TEAM, 8, 0.06);
      wrap(0.95, 1.33, 0.013, look.colours > 0.35 ? TEAM : LEATHER);
      mantle();
      break;
    }
    case "mason": {
      wrap(0.87, 1.525, 0.004, LINEN);
      wrap(0.95, 1.475, 0.018, TEAM, (_, t) => 1 + 0.012 * Math.abs(Math.sin(t * 25)));
      for (let row = 0; row < 6; row++) for (let i = 0; i < 16; i++) {
        const a = ((i + (row % 2) / 2) / 16) * Math.PI * 2;
        const y = 1.1 + row * 0.058;
        s.solid(s.sphere(0.0072, 6, 5), place(onTorso(a, y, 0.021)), trim, on(y > 1.24 ? "chest" : "spine"));
      }
      skirt(1.03, 0.68, 0.03, TEAM, 8);
      // Leather apron, front only
      s.grid(16, 14, (u, v) => {
        const a = FRONT + (0.5 - u) * (v < 0.42 ? 1.25 : 1.75);
        if (v < 0.42) return onTorso(a, 1.32 - (v / 0.42) * 0.27, 0.032);
        const d = (v - 0.42) / 0.58;
        const r = (0.158 + 0.056 * step(0, 0.17, d * 0.44) + d * 0.04) * k + 0.022;
        return [Math.cos(a) * r, 1.05 - d * 0.44, Math.sin(a) * r * 0.86 + 0.006];
      }, {
        paint: HIDE, shade: (u, v) => 0.95 + Math.sin(u * 12 + v * 3) * 0.06,
        weights: (u, v) => {
          if (v < 0.42) return on(v < 0.2 ? "chest" : "spine");
          const d = ((v - 0.42) / 0.58) * 0.9;
          const left = step(0.2, 0.8, u);
          return [[B.hips, 1 - d], [B.legR, d * (1 - left)], [B.legL, d * left]].map(([b, x]) => [b!, x!]) as Weights;
        },
      });
      for (const side of [1, -1]) s.cord([onTorso(FRONT - side * 0.6, 1.32, 0.034), onTorso(FRONT - side * 0.7, 1.4, 0.034), [side * 0.085, 1.5, 0.05], [side * 0.075, 1.52, -0.03]], 0.0085, HIDE, on("chest"));
      break;
    }
    case "herald": {
      wrap(0.87, 1.525, 0.006, TEAM);
      skirt(1.04, 0.24, 0.075, (u) => (Math.abs(((u + 0.25) % 1) - 0.5) < 0.07 ? IVORY : TEAM), 11, 0.07);
      wrap(1.23, 1.475, 0.02, look.gilded ? GOLD : STEEL, chestPlate, 40);
      s.cord(Array.from({ length: 40 }, (_, i) => onTorso((i / 40) * Math.PI * 2, 1.235, 0.024)), 0.0062, GOLD, between("spine", "chest"), { closed: true });
      s.cord(Array.from({ length: 48 }, (_, i): P3 => [Math.cos((i / 48) * Math.PI * 2) * 0.289 * k, 0.245, Math.sin((i / 48) * Math.PI * 2) * 0.251 * k + 0.004]), 0.0095, GOLD, between("legL", "legR"), { closed: true });
      break;
    }
  }
  belt(1.055, look.calling === "captain" ? LEATHER : HIDE);

  function chestShape(a: number, t: number): number {
    const f = a - FRONT;
    const pecs = Math.exp(-(((Math.abs(f) - 0.45) / 0.33) ** 2) - ((t - 0.66) / 0.17) ** 2);
    return pecs - 0.5 * Math.exp(-((f / 0.09) ** 2)) * step(0.95, 0.7, t);
  }
  function chestPlate(a: number, t: number): number {
    if (look.calling === "captain") {
      const f = a - FRONT;
      const abs = Math.exp(-((f / 0.4) ** 2)) * step(0.5, 0.36, t) * Math.max(0, Math.cos(t * 42)) * 0.014;
      return 1 + 0.06 * chestShape(a, t) + abs;
    }
    return 1 + 0.075 * Math.exp(-(((a - FRONT) / 0.24) ** 2)) * step(0, 0.4, t) * step(1.05, 0.7, t);
  }
  /** A painted device on the chest, different for each agent. */
  function emblem(): void {
    const [cy, r] = [1.31, 0.062];
    const put = (x: number, y: number, z = 0.0195): P3 => onTorso(FRONT - x / (0.16 * k), cy + y, z);
    const lines: [number, number][][] = [
      [[[0, r], [0, -r * 1.3]], [[-r * 0.8, r * 0.25], [r * 0.8, r * 0.25]]],
      [[[-r * 0.8, -r * 0.5], [0, r * 0.5], [r * 0.8, -r * 0.5]], [[-r * 0.8, -r], [0, 0], [r * 0.8, -r]]],
      [Array.from({ length: 17 }, (_, i): [number, number] => [Math.cos((i / 16) * Math.PI * 2) * r * 0.75, Math.sin((i / 16) * Math.PI * 2) * r * 0.75])],
      [[[-r * 0.7, r * 0.7], [r * 0.7, -r * 0.7]], [[r * 0.7, r * 0.7], [-r * 0.7, -r * 0.7]]],
    ][(look.seed >> 3) % 4] as [number, number][][];
    for (const line of lines) {
      const fine = line.flatMap(([x, y], i) => {
        const to = line[i + 1];
        return to ? Array.from({ length: 6 }, (_, j): P3 => put(x + ((to[0] - x) * j) / 6, y + ((to[1] - y) * j) / 6)) : [put(x, y)];
      });
      s.cord(fine, 0.0095, IVORY, on("chest"));
    }
  }
  /** A band of the organization's colour across the breastplate. */
  function sash(): void {
    const line = (o: number) => Array.from({ length: 26 }, (_, i) => {
      const t = i / 25;
      return onTorso(FRONT - 1.0 + t * 2.3, 1.43 - t * 0.35 + o, 0.029);
    });
    for (const o of [-0.022, -0.011, 0, 0.011, 0.022]) s.cord(line(o), 0.009, TEAM, on("chest"));
  }
  function mantle(): void {
    const pelt = ["#5a4433", "#6f5a48", "#3d3129", "#8a7a68"][look.seed % 4]!;
    s.loft([[1.55, 0.085, 0.085], [1.5, 0.17, 0.135], [1.43, 0.232, 0.17], [1.37, 0.235, 0.172]].map(([y, rx, rz]) => ({ at: [0, y!, -0.004] as P3, rx: rx! * k, rz: rz! * k, w: on("chest") })), fur(pelt), { sides: 30 });
    for (let row = 0; row < 5; row++) {
      const count = 24 + row * 4;
      for (let i = 0; i < count; i++) {
        const a = ((i + next() * 0.7) / count) * Math.PI * 2;
        const t = row / 4;
        const [rx, rz, y] = [(0.12 + t * 0.12) * k, (0.105 + t * 0.075) * k, 1.545 - t * 0.155];
        const lean = 1.95 + t * 0.75 + (next() - 0.5) * 0.35;
        const cone = s.cone(0.024, 0.085 + next() * 0.035, 5);
        cone.translate(0, 0.035, 0);
        cone.rotateX(lean);
        cone.rotateY(FRONT - a);
        s.solid(cone, place([Math.cos(a) * rx, y, Math.sin(a) * rz]), fur(pelt), on("chest"), 0.75 + next() * 0.45);
      }
    }
    s.solid(s.sphere(1, 14, 10), place([0.045, 1.465, 0.158 * k], [0, 0, 0], [0.021, 0.021, 0.012]), GOLD, on("chest"));
    s.solid(s.sphere(1, 14, 10), place([-0.045, 1.465, 0.158 * k], [0, 0, 0], [0.021, 0.021, 0.012]), GOLD, on("chest"));
    s.cord([[0.045, 1.46, 0.168 * k], [0.02, 1.443, 0.176 * k], [-0.02, 1.443, 0.176 * k], [-0.045, 1.46, 0.168 * k]], 0.0055, GOLD, on("chest"));
  }

  // --- cape -------------------------------------------------------------------------
  if (look.calling === "captain" || look.calling === "ranger" || (look.calling === "knight" && look.colours > 0.6)) {
    const cloth = look.calling === "ranger" && look.colours <= 0.3 ? TEAM_DEEP : TEAM;
    const long = look.calling === "ranger" ? 1.0 : 1.18;
    s.grid(40, 22, (u, v) => {
      const x = u * 2 - 1;
      const wide = (0.175 + 0.15 * v ** 0.7) * k;
      const folds = Math.cos(x * 13 + v * 0.8) * (0.006 + 0.024 * v);
      return [Math.sin(x * 1.35) * wide, 1.475 - v * long - x * x * 0.035 * (1 - v), -0.105 - 0.055 * Math.min(1, v * 4) - 0.085 * v + x * x * (0.105 - 0.05 * v) + folds];
    }, {
      paint: cloth,
      shade: (u, v) => 0.9 - Math.cos((u * 2 - 1) * 13 + v * 0.8) * 0.2 * (0.3 + v),
      weights: (_, v) => {
        const spots: [number, number][] = [[0, B.chest], [0.12, B.cape1], [0.45, B.cape2], [0.85, B.cape3]];
        const i = v < 0.12 ? 0 : v < 0.45 ? 1 : v < 0.85 ? 2 : 3;
        const [p, q] = [spots[i]!, spots[i + 1]];
        if (!q) return [[p[1], 1]];
        const t = (v - p[0]) / (q[0] - p[0]);
        return [[p[1], 1 - t], [q[1], t]];
      },
    });
    if (look.calling !== "ranger") for (const side of [1, -1]) s.solid(s.sphere(1, 14, 10), place([side * 0.135 * k, 1.462, 0.085], [0.3, side * 0.5, 0], [0.024, 0.024, 0.012]), GOLD, on("chest"));
  }

  // --- things carried ---------------------------------------------------------------
  const strap = (paint: Paint) => s.cord(Array.from({ length: 22 }, (_, i) => {
    const t = i / 21;
    return onTorso(FRONT - 1.05 + t * 2.5, 1.44 - t * 0.38, 0.034);
  }), 0.0095, paint, on("chest"));
  if (look.satchel) {
    strap(LEATHER);
    s.solid(s.box(0.085, 0.19, 0.2, 4, 0.03), place([-0.205 * k, 0.96, -0.02], [0, 0, -0.08]), LEATHER, on("hips"));
    s.solid(s.box(0.092, 0.1, 0.206, 4, 0.03), place([-0.209 * k, 1.012, -0.02], [0, 0, -0.08]), HIDE, on("hips"));
    s.solid(s.box(0.012, 0.03, 0.026, 2, 0.004), place([-0.257 * k, 0.965, -0.02]), GOLD, on("hips"));
    s.solid(s.cylinder(0.042, 0.042, 0.25, 16), place([-0.205 * k, 1.085, -0.02], [Math.PI / 2, 0, 0]), WOOL, on("hips"));
  }
  if (look.compass) {
    const at = place([0.115 * k, 0.985, 0.125 * k], [0.15, 0.55, 0]);
    s.solid(s.cylinder(0.036, 0.036, 0.014, 26), at.clone().multiply(place([0, 0, 0], [Math.PI / 2, 0, 0])), GOLD, on("hips"));
    s.solid(s.cylinder(0.029, 0.029, 0.0155, 26), at.clone().multiply(place([0, 0, 0], [Math.PI / 2, 0, 0])), IVORY, on("hips"));
    s.solid(s.cone(0.006, 0.046, 4), at.clone().multiply(place([0, 0, 0.0095], [0, 0, 0.7])), WAX, on("hips"));
    s.cord([[0.112 * k, 1.05, 0.128 * k], [0.115 * k, 1.02, 0.13 * k]], 0.004, GOLD, on("hips"));
  }
  if (look.seal) {
    s.cord([onTorso(FRONT + 0.75, 1.45, 0.034), onTorso(FRONT + 0.4, 1.37, 0.038), onTorso(FRONT, 1.32, 0.045), onTorso(FRONT - 0.4, 1.37, 0.038), onTorso(FRONT - 0.75, 1.45, 0.034)], 0.0055, GOLD, on("chest"));
    const p = onTorso(FRONT, 1.29, 0.047);
    s.solid(s.cylinder(0.036, 0.036, 0.012, 24), place(p, [Math.PI / 2, 0, 0]), GOLD, on("chest"));
    s.solid(s.cylinder(0.028, 0.03, 0.016, 18), place([p[0], p[1], p[2] + 0.002], [Math.PI / 2, 0, 0]), WAX, on("chest"));
  }
  const RIGHT: P3 = [-0.25 * (0.6 + 0.4 * k), 0.862, 0.018];
  weapon(s, look.weapon, look.weapon === "bow" ? place([-RIGHT[0], RIGHT[1], RIGHT[2]], [FRONT, 0, 0]) : place(RIGHT, [FRONT, 0, 0]), on(look.weapon === "bow" ? "handL" : "handR"), look);
  if (look.weapon === "bow") quiver(s, on("chest"));
  if (look.weapon === "sword") scabbard();
  if (look.spare) weapon(s, look.spare, place([0.02, 1.2, look.calling === "captain" || look.calling === "ranger" ? -0.235 : -0.185 * k], [0.06, 0, 0.62], look.spare === "spear" ? 0.8 : 1), on("chest"), look);
  if (look.shield !== "none") shield(s, look, on("foreL"));

  function scabbard(): void {
    const line = Array.from({ length: 10 }, (_, i): Ring => {
      const t = i / 9;
      return { at: [(0.19 + t * 0.05) * k, 1.03 - t * 0.68, 0.03 - t * 0.3], rx: 0.012, rz: 0.031 - t * 0.008, w: on("hips") };
    });
    s.loft(line, look.colours > 0.5 ? { ...HIDE, color: "#2d2320" } : LEATHER, { sides: 12, smooth: 1, caps: [true, true] });
    for (const i of [0, 9]) s.solid(s.sphere(1, 12, 8), place(line[i]!.at, [0.4, 0, 0], [0.016, 0.03, 0.036]), trim, on("hips"));
  }

  // --- head -------------------------------------------------------------------------
  const { hidesHair } = helmet(s, look);
  if (look.faceShown) {
    face(s, look);
    hair(s, look, hidesHair);
  } else s.solid(s.sphere(0.08, 12, 8), place([0, 1.69, 0]), DARK, on("head"));
  return s.finish();
}
