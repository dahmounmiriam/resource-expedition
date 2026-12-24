import { Vector3 } from "three";
import type { Look } from "@/lib/persona";
import { DARK, GOLD, IRON, IVORY, LEATHER, MAIL, skin, STEEL, TEAM, TEAM_DEEP, fur } from "./paints";
import { B } from "./rig";
import { GRAIN, place, type P3, type Paint, type Sculptor, type Weights } from "./sculpt";

const HEAD: Weights = [[B.head, 1]];
const C: P3 = [0, 1.69, 0.004];
const FRONT = Math.PI / 2;
const rad = (degrees: number) => (degrees * Math.PI) / 180;
const step = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

/** Small swellings and hollows that turn an egg into a face: direction, spread, height. */
const RELIEF: [P3, number, number][] = [
  [[0, -0.86, 0.6], 0.26, 0.012], [[0.3, -0.72, 0.62], 0.24, 0.004], [[-0.3, -0.72, 0.62], 0.24, 0.004],
  [[0.32, 0.24, 0.91], 0.2, 0.0065], [[-0.32, 0.24, 0.91], 0.2, 0.0065],
  [[0.36, 0.0, 0.93], 0.15, -0.013], [[-0.36, 0.0, 0.93], 0.15, -0.013],
  [[0.58, -0.22, 0.78], 0.2, 0.0065], [[-0.58, -0.22, 0.78], 0.2, 0.0065],
  [[0, -0.47, 0.88], 0.17, 0.007], [[0, -0.62, 0.8], 0.09, -0.003],
  [[0, 0.2, -1], 0.6, 0.008],
];

/** A point on the skin of the head, `out` metres above it. `a` turns around it (a quarter turn is the face), `e` rises from the jaw to the crown. */
function headAt(a: number, e: number, out: number, look: Look): P3 {
  const d = new Vector3(Math.cos(e) * Math.cos(a), Math.sin(e), Math.cos(e) * Math.sin(a));
  let lift = out;
  for (const [dir, spread, height] of RELIEF) {
    const gap = 1 - d.dot(new Vector3(...dir).normalize());
    lift += height * Math.exp(-gap / (spread * spread)) * (look.slight && height > 0 ? 0.75 : 1);
  }
  const jaw = 1 - (look.slight ? 0.34 : 0.24) * step(0.1, -0.95, d.y);
  return [C[0] + d.x * (0.082 * jaw + lift), C[1] + d.y * (0.116 + lift), C[2] + d.z * (0.097 * (0.5 + 0.5 * jaw) + lift)];
}

export function face(s: Sculptor, look: Look): void {
  const flesh = skin(look.skin);
  const lips: Paint = { ...flesh, color: mixHex(look.skin, "#a03c38", look.slight ? 0.5 : 0.3) };
  const stubble = look.beard === "short" ? 0.4 : 0;
  s.grid(44, 34, (u, v) => headAt(u * Math.PI * 2, rad(-88 + v * 176), 0, look), {
    closed: true, weights: () => HEAD,
    paint: (u, v) => {
      const [a, e] = [u * Math.PI * 2, -88 + v * 176];
      const ahead = Math.abs(a - FRONT);
      const cheek = Math.exp(-(((ahead - 0.62) / 0.24) ** 2) - ((e + 14) / 12) ** 2);
      const jaw = stubble * step(1.35, 1.0, ahead) * step(-12, -30, e);
      return { ...flesh, color: mixHex(mixHex(look.skin, mixHex(look.skin, "#c4574a", 0.5), cheek * 0.4), look.hair, jaw) };
    },
    shade: (u, v) => {
      const [a, e] = [Math.abs(u * Math.PI * 2 - FRONT), -88 + v * 176];
      return 1 - 0.3 * Math.exp(-(((a - 0.37) / 0.17) ** 2) - ((e - 2) / 8) ** 2) - 0.35 * step(-55, -80, e);
    },
  });
  // Nose
  const bridge = headAt(FRONT, rad(8), -0.004, look);
  s.loft([
    { at: bridge, rx: 0.0075, rz: 0.007, w: HEAD },
    { at: [0, 1.682, bridge[2] + 0.008], rx: 0.0085, rz: 0.01, w: HEAD },
    { at: [0, 1.662, bridge[2] + 0.017], rx: 0.0135, rz: 0.013, w: HEAD },
    { at: [0, 1.65, bridge[2] + 0.012], rx: 0.0125, rz: 0.01, w: HEAD },
    { at: [0, 1.645, bridge[2]], rx: 0.004, rz: 0.004, w: HEAD },
  ], flesh, { sides: 12 });
  for (const x of [0.0115, -0.0115]) s.solid(s.sphere(1, 10, 8), place([x, 1.655, bridge[2] + 0.007], [0, 0, 0], [0.0075, 0.0075, 0.01]), flesh, HEAD, 0.95);
  // Mouth
  const lipLine = (e: number, half: number, out: number, dip: number) =>
    Array.from({ length: 9 }, (_, i) => {
      const t = i / 4 - 1;
      return headAt(FRONT + t * half, rad(e + dip * t * t), out, look);
    });
  s.cord(lipLine(-30.5, 0.27, 0.0005, -1.5), 0.0038, lips, HEAD);
  s.cord(lipLine(-34.5, 0.22, 0.0005, 2), 0.0046, lips, HEAD);
  s.cord(lipLine(-32.4, 0.28, 0.0028, -0.5), 0.0017, { ...lips, color: "#4a1c1a" }, HEAD);
  for (const side of [1, -1]) {
    // Eye, looking ahead
    const eye: P3 = [side * 0.0315, 1.6935, 0.0755];
    s.grid(16, 18, (u, v) => {
      const [a, r] = [u * Math.PI * 2, v * Math.PI * 0.6];
      return [eye[0] + Math.sin(r) * Math.cos(a) * 0.0148, eye[1] + Math.sin(r) * Math.sin(a) * 0.0148, eye[2] + Math.cos(r) * 0.0148];
    }, {
      closed: true, weights: () => HEAD,
      paint: (_, v) => ({ color: v < 0.16 ? "#08090a" : v < 0.38 ? look.eyes : "#cfc6ba", rough: 0.16, metal: 0, grain: GRAIN.plain }),
    });
    const lid = (from: number, until: number, r: number, paint: Paint) => s.grid(12, 5, (u, v) => {
      const [a, e] = [rad(12 + u * 156), rad(from + (until - from) * v)];
      return [eye[0] + Math.cos(a) * Math.cos(e) * r, eye[1] + Math.sin(e) * r, eye[2] + Math.sin(a) * Math.cos(e) * r];
    }, { paint, weights: () => HEAD, shade: () => 0.86 });
    lid(17, 85, 0.0167, flesh);
    lid(11, 19, 0.0171, { ...flesh, color: mixHex(look.skin, "#1c1210", look.slight ? 0.85 : 0.6) });
    lid(-80, -24, 0.0163, flesh);
    const brow = Array.from({ length: 7 }, (_, i) => headAt(FRONT - side * (0.16 + i * 0.075), rad(13 + i * 1.7 - (i > 4 ? (i - 4) * 2.6 : 0)), 0.0025, look));
    s.cord(brow, look.slight ? 0.0042 : 0.0058, fur(look.hair), HEAD, { taper: true });
    // Ear
    s.solid(s.sphere(1, 12, 10), place([side * 0.083, 1.687, -0.006], [0, side * 0.35, side * -0.1], [0.009, 0.028, 0.017]), flesh, HEAD, 0.92);
    s.solid(s.sphere(1, 8, 8), place([side * 0.089, 1.689, -0.003], [0, 0, 0], [0.006, 0.016, 0.009]), flesh, HEAD, 0.62);
  }
  if (look.scar) {
    const side = look.seed % 2 ? 1 : -1;
    s.cord([30, 14, -4, -22].map((e, i) => headAt(FRONT - side * (0.34 + i * 0.05), rad(e), 0.0012, look)), 0.0023, { ...flesh, color: mixHex(look.skin, "#e9b3a6", 0.6) }, HEAD);
  }
}

/** The hairline, in degrees above the ears, for each direction around the head. */
const hairline = (look: Look) => (a: number) => {
  const off = Math.abs(((a - FRONT + Math.PI * 3) % (Math.PI * 2)) - Math.PI);
  return off < 1.0 ? 43 - 6 * (off ** 2) : 43 - 6 - (look.hairStyle === "short" ? 58 : 72) * step(1.0, 1.5, off);
};

export function hair(s: Sculptor, look: Look, underHelmet: boolean): void {
  const paint = fur(look.hair);
  const strands = (a: number, e: number) => Math.sin(a * 23 + Math.sin(e * 5) * 1.2) * 0.0022 + Math.sin(a * 9 + e * 6) * 0.002;
  if (look.hairStyle !== "bald" && !underHelmet) {
    const line = hairline(look);
    s.grid(64, 14, (u, v) => {
      const a = u * Math.PI * 2;
      const e = rad(line(a) + (90 - line(a)) * v);
      return headAt(a, e, 0.002 + 0.013 * step(0, 0.2, v) + strands(a, e) * step(0, 0.15, v), look);
    }, { paint, closed: true, weights: () => HEAD, shade: (u, v) => 0.92 + strands(u * Math.PI * 2, rad(v * 90)) * 45 });
  }
  if (look.hairStyle === "long") {
    s.grid(26, 12, (u, v) => {
      const a = rad(188 + u * 164);
      const flare = 1 + v * 0.35 + Math.sin(u * 40) * 0.05;
      return [Math.cos(a) * 0.092 * flare, 1.69 - v * 0.29 + Math.cos(u * 25) * 0.012 * v, -0.004 + Math.sin(a) * (0.106 + v * 0.03) - Math.sin(v * 2.4) * 0.012];
    }, { paint, weights: (_, v) => (v < 0.35 ? HEAD : [[B.head, 1 - (v - 0.35) * 1.3], [B.chest, (v - 0.35) * 1.3]]), shade: (u, v) => 0.88 + Math.sin(u * 40) * 0.14 - v * 0.1 });
  }
  if (look.hairStyle === "braid") {
    for (let i = 0; i < 10; i++) {
      const t = i / 9;
      const w: Weights = t < 0.3 ? HEAD : [[B.head, 1 - t], [B.chest, t]];
      s.solid(s.sphere(1, 10, 8), place([0.05 + t * 0.055, 1.625 - t * 0.31, -0.085 + step(0.1, 0.7, t) * 0.205 + Math.sin(t * 3) * 0.02], [0, 0, i % 2 ? 0.55 : -0.55], [0.023 - t * 0.006, 0.026, 0.02 - t * 0.004]), paint, w, i % 2 ? 0.9 : 1.05);
    }
    s.solid(s.cylinder(0.017, 0.017, 0.022, 10), place([0.107, 1.3, 0.125]), GOLD, [[B.chest, 1]]);
  }
  if (look.beard === "full") {
    s.grid(40, 12, (u, v) => {
      const off = (u * 2 - 1) * 1.42;
      const top = -12 - 25 * Math.exp(-((off / 0.36) ** 2)) + (Math.abs(off) > 1 ? (Math.abs(off) - 1) * 45 : 0);
      const e = rad(-78 + (top + 78) * v);
      const body = Math.sin(Math.min(1, v * 1.15) * Math.PI) ** 0.6 * step(1.42, 1.1, Math.abs(off));
      const p = headAt(FRONT + off, e, 0.002 + body * (0.014 + strands(u * 14, e) * 1.6), look);
      const long = Math.exp(-((off / 0.5) ** 2)) * step(0.75, 0.05, v) * 0.055;
      return [p[0] * (1 - long * 3), p[1] - long, p[2] + long * 0.35];
    }, { paint, weights: () => HEAD, shade: (u) => 0.88 + Math.sin(u * 70) * 0.14 });
    for (const side of [1, -1])
      s.cord([0.02, 0.12, 0.22, 0.31, 0.37].map((off, i) => headAt(FRONT - side * off, rad(-22.5 - i * i * 1.1), 0.006, look)), 0.0085, paint, HEAD, { taper: true });
  }
}

/** A metal or cloth shell around the head, open wherever its lower edge rises. Its rim is trimmed. */
function shell(s: Sculptor, lower: (a: number) => number, out: number, paint: Paint, rim: Paint | null, peak: (a: number, e: number) => number = () => 0): void {
  const at = (a: number, e: number): P3 => {
    const d = [Math.cos(e) * Math.cos(a), Math.sin(e), Math.cos(e) * Math.sin(a)] as const;
    const o = out + peak(a, e);
    return [d[0] * (0.086 + o), C[1] + d[1] * (0.117 + o), C[2] + d[2] * (0.103 + o)];
  };
  s.grid(72, 20, (u, v) => {
    const a = u * Math.PI * 2;
    return at(a, rad(lower(a) + (90 - lower(a)) * v));
  }, { paint, closed: true, weights: () => HEAD });
  if (rim) s.cord(Array.from({ length: 72 }, (_, i) => at((i / 72) * Math.PI * 2, rad(lower((i / 72) * Math.PI * 2)))), 0.0062, rim, HEAD, { closed: true });
}
const fromFront = (a: number) => Math.abs(((a - FRONT + Math.PI * 3) % (Math.PI * 2)) - Math.PI);

/** Feathers or bristles standing along the crown. */
function crest(s: Sculptor, from: number, until: number, height: number, thick: number, base: number, paint: Paint): void {
  s.grid(12, 40, (u, v) => {
    const a = u * Math.PI * 2;
    const e = rad(from + (until - from) * v);
    const h = height * Math.sin(Math.min(1, v * 1.6 + 0.12) * Math.PI * 0.5) ** 0.7 * (1 - 0.25 * v) * (1 + Math.sin(v * 95) * 0.035);
    const r = base + h / 2 + (Math.sin(a) * h) / 2;
    return [Math.cos(a) * thick * (0.7 + 0.5 * Math.sin(a)), C[1] + Math.sin(e) * (r + 0.014), C[2] + Math.cos(e) * r];
  }, { paint, closed: true, weights: () => HEAD, shade: (_, v) => 0.88 + Math.sin(v * 95) * 0.16 });
}

export function helmet(s: Sculptor, look: Look): { hidesHair: boolean } {
  const trim = look.gilded ? GOLD : IRON;
  switch (look.calling) {
    case "knight": {
      if (!look.faceShown) {
        const wall = (a: number, y: number, out = 0): P3 => {
          const rows: [number, number, number][] = [[1.5, 0.101, 0.112], [1.6, 0.108, 0.126], [1.7, 0.107, 0.127], [1.78, 0.101, 0.118], [1.835, 0.08, 0.094], [1.862, 0.045, 0.054], [1.872, 0.001, 0.001]];
          const i = Math.max(0, Math.min(rows.length - 2, rows.findIndex((r) => r[0] > y) - 1));
          const [p, q] = [rows[i]!, rows[i + 1]!];
          const t = (y - p[0]) / (q[0] - p[0]);
          const keel = 1 + 0.12 * Math.exp(-((fromFront(a) / 0.42) ** 2)) * step(1.86, 1.72, y);
          return [Math.cos(a) * (p[1] + (q[1] - p[1]) * t + out), y, C[2] + Math.sin(a) * ((p[2] + (q[2] - p[2]) * t) * keel + out)];
        };
        s.grid(64, 38, (u, v) => wall(u * Math.PI * 2, 1.5 + v * 0.3719), { paint: STEEL, closed: true, weights: () => HEAD });
        const band = (y: number, tall: number, reach: number, out: number, paint: Paint) =>
          s.grid(30, 2, (u, v) => wall(FRONT + (u * 2 - 1) * reach, y + (v - 0.5) * tall, out), { paint, weights: () => HEAD });
        band(1.7, 0.017, 0.86, 0.0012, DARK);
        for (const y of [1.688, 1.712]) s.cord(Array.from({ length: 27 }, (_, i) => wall(FRONT + (i / 13 - 1) * 0.92, y, 0.002)), 0.0048, trim, HEAD);
        s.cord([1.505, 1.56, 1.62, 1.68, 1.72, 1.77, 1.81].map((y) => wall(FRONT, y, 0.003)), 0.0068, trim, HEAD);
        s.cord(Array.from({ length: 48 }, (_, i) => wall((i / 48) * Math.PI * 2, 1.502, 0.002)), 0.0065, trim, HEAD, { closed: true });
        for (const side of [1, -1])
          for (let i = 0; i < 9; i++) {
            const p = wall(FRONT + side * (0.24 + (i % 3) * 0.17), 1.645 - Math.floor(i / 3) * 0.03, 0.0008);
            s.solid(s.sphere(0.0052, 8, 6), place(p), DARK, HEAD);
          }
        if (look.plume > 0.4) crest(s, 78, 200, 0.05 + look.plume * 0.1, 0.021, 0.122, TEAM);
        return { hidesHair: true };
      }
      shell(s, (a) => 27 - 88 * step(0.62, 0.86, fromFront(a)), 0.013, STEEL, trim, (a, e) => 0.012 * Math.exp(-((fromFront(a) / 0.2) ** 2)) * step(0.3, 1, e) + 0.016 * step(1.1, 1.5, e));
      coif(s);
      if (look.plume > 0.4) crest(s, 82, 195, 0.05 + look.plume * 0.1, 0.021, 0.128, TEAM);
      return { hidesHair: true };
    }
    case "ranger": {
      const cloth = look.colours > 0.3 ? TEAM : TEAM_DEEP;
      shell(s, (a) => 47 - 116 * step(0.55, 1.12, fromFront(a)), 0.027, cloth, cloth,
        (a, e) => 0.05 * Math.exp(-(((e - 0.5) / 0.5) ** 2)) * step(2.0, 3.1, fromFront(a)) + 0.012 * step(1.3, 0.7, fromFront(a)) + Math.sin(a * 7) * 0.003);
      s.loft([[1.6, 0.108, 0.118, -0.004], [1.55, 0.118, 0.125, -0.002], [1.49, 0.185, 0.155, 0], [1.43, 0.245, 0.182, 0.004], [1.385, 0.262, 0.192, 0.006]].map(([y, rx, rz, z], i) => ({ at: [0, y!, z!] as P3, rx: rx!, rz: rz!, w: i < 1 ? HEAD : [[B.chest, 1]] as Weights })), cloth, { sides: 40, shape: (a, t) => 1 + Math.sin(a * 6 + 1) * 0.03 * t + Math.sin(a * 13) * 0.015 * t });
      if (!look.slight && look.plume < 0.35) s.grid(20, 6, (u, v) => headAt(FRONT + (u * 2 - 1) * 1.15, rad(-62 + v * 52), 0.0075 + Math.sin(v * 9 + u * 4) * 0.0015, look), { paint: { ...TEAM_DEEP, color: "#6a6a6a" }, weights: () => HEAD });
      return { hidesHair: false };
    }
    case "raider": {
      if (look.plume < 0.35) {
        s.cord(Array.from({ length: 48 }, (_, i) => headAt((i / 48) * Math.PI * 2, rad(33 - 16 * step(0.8, 1.8, fromFront((i / 48) * Math.PI * 2))), 0.013, look)), 0.009, LEATHER, HEAD, { closed: true });
        return { hidesHair: false };
      }
      const edge = (a: number) => 21 - 10 * step(0.7, 1.5, fromFront(a));
      shell(s, edge, 0.016, IRON, null, (_, e) => 0.018 * step(1.0, 1.55, e));
      const ring = (deg: number, out: number) => Array.from({ length: 60 }, (_, i): P3 => {
        const a = (i / 60) * Math.PI * 2;
        const e = rad(edge(a) + deg);
        return [Math.cos(e) * Math.cos(a) * (0.086 + out), C[1] + Math.sin(e) * (0.117 + out), C[2] + Math.cos(e) * Math.sin(a) * (0.103 + out)];
      });
      for (const d of [0, 5, 10]) s.cord(ring(d, 0.019), 0.0068, trim, HEAD, { closed: true });
      for (let k = 0; k < 4; k++)
        s.cord(Array.from({ length: 14 }, (_, i): P3 => {
          const [a, e] = [FRONT + (k * Math.PI) / 2, rad(24 + i * 5.1)];
          const o = 0.02 + 0.018 * step(1.0, 1.55, e);
          return [Math.cos(e) * Math.cos(a) * (0.086 + o), C[1] + Math.sin(e) * (0.117 + o), C[2] + Math.cos(e) * Math.sin(a) * (0.103 + o)];
        }), 0.0085, trim, HEAD);
      s.loft([[1.745, 0.012], [1.715, 0.0125], [1.685, 0.012], [1.658, 0.017], [1.648, 0.012]].map(([y, r]) => ({ at: [0, y!, 0.124 + (1.745 - y!) * 0.09] as P3, rx: r!, rz: 0.0045, n: 3, w: HEAD })), trim, { sides: 14, caps: [true, true] });
      if (look.gilded)
        for (const side of [1, -1])
          s.grid(12, 16, (u, v) => {
            const [a, r] = [u * Math.PI * 2, 0.03 * (1 - v) ** 0.8 + 0.002];
            const bend = v * 1.75;
            return [side * (0.088 + Math.sin(bend) * 0.12 + Math.cos(a) * r * Math.cos(bend) * 0.6), 1.765 + (1 - Math.cos(bend)) * 0.115 + Math.sin(a) * r, 0.012 + v * 0.045 + Math.cos(a) * r * 0.7];
          }, { closed: true, weights: () => HEAD, paint: (_, v) => ({ ...IVORY, color: mixHex("#8d7350", "#f1e6cd", v) }), shade: (_, v) => 0.92 + Math.sin(v * 60) * 0.07 });
      return { hidesHair: true };
    }
    case "mason": {
      s.loft([[1.722, 0.196, 0.212], [1.729, 0.197, 0.213], [1.745, 0.155, 0.17], [1.756, 0.116, 0.131], [1.79, 0.111, 0.126], [1.835, 0.092, 0.105], [1.866, 0.05, 0.058], [1.878, 0.002, 0.002]].map(([y, rx, rz]) => ({ at: [0, y!, C[2]] as P3, rx: rx!, rz: rz!, w: HEAD })), STEEL, { sides: 48, smooth: 3, shape: (a, t) => 1 + 0.05 * Math.exp(-((fromFront(a) / 0.13) ** 2)) * step(0.4, 0.6, t) * step(1, 0.9, t) });
      s.cord(Array.from({ length: 52 }, (_, i): P3 => [Math.cos((i / 52) * Math.PI * 2) * 0.197, 1.7245, C[2] + Math.sin((i / 52) * Math.PI * 2) * 0.213]), 0.0062, trim, HEAD, { closed: true });
      s.cord(Array.from({ length: 48 }, (_, i): P3 => [Math.cos((i / 48) * Math.PI * 2) * 0.118, 1.764, C[2] + Math.sin((i / 48) * Math.PI * 2) * 0.133]), 0.0075, look.gilded ? GOLD : LEATHER, HEAD, { closed: true });
      s.cord([[0.094, 1.74, 0.01], [0.09, 1.66, 0.02], [0.062, 1.592, 0.05], [0, 1.566, 0.082], [-0.062, 1.592, 0.05], [-0.09, 1.66, 0.02], [-0.094, 1.74, 0.01]], 0.0055, LEATHER, HEAD);
      return { hidesHair: true };
    }
    case "captain": {
      shell(s, (a) => {
        const f = fromFront(a);
        return 25 - 78 * step(0.5, 0.66, f) + 34 * step(0.98, 1.12, f) - 42 * step(1.45, 1.75, f);
      }, 0.015, look.gilded ? GOLD : STEEL, look.gilded ? STEEL : GOLD, (a, e) => 0.012 * step(1.0, 1.5, e) + 0.01 * step(2, 3, fromFront(a)) * step(-0.3, -0.8, e));
      s.cord(Array.from({ length: 21 }, (_, i): P3 => {
        const a = FRONT + (i / 10 - 1) * 0.85;
        const e = rad(33 - Math.abs(i / 10 - 1) * 8);
        return [Math.cos(e) * Math.cos(a) * 0.106, C[1] + Math.sin(e) * 0.137, C[2] + Math.cos(e) * Math.sin(a) * 0.125];
      }), 0.0085, GOLD, HEAD);
      crest(s, 48, 212, 0.07 + look.plume * 0.095, 0.024, 0.13, TEAM);
      return { hidesHair: true };
    }
    case "herald": {
      const line = (a: number) => rad(34 - 13 * step(0.6, 1.8, fromFront(a)));
      s.cord(Array.from({ length: 60 }, (_, i) => headAt((i / 60) * Math.PI * 2, line((i / 60) * Math.PI * 2), 0.0155, look)), 0.0075, GOLD, HEAD, { closed: true });
      s.solid(s.sphere(1, 14, 10), place(headAt(FRONT, line(FRONT), 0.021, look), [0, 0, 0], [0.013, 0.017, 0.008]), { color: "#ffffff", rough: 0.08, metal: 0, grain: GRAIN.plain, team: 1 }, HEAD);
      if (look.plume > 0.45)
        for (const side of [1, -1])
          for (let k = 0; k < 4; k++)
            s.grid(6, 10, (u, v) => {
              const [spread, len] = [0.35 + k * 0.32, 0.17 - k * 0.026];
              const wide = Math.sin(Math.min(1, v * 0.9 + 0.12) * Math.PI) * 0.017;
              const [y, z] = [Math.cos(spread) * v * len, -Math.sin(spread) * v * len];
              return [side * (0.099 + v * 0.022 + k * 0.002), 1.725 + y + (u * 2 - 1) * wide * Math.sin(spread), -0.008 + z + (u * 2 - 1) * wide * Math.cos(spread)];
            }, { paint: k % 2 ? IVORY : GOLD, weights: () => HEAD });
      return { hidesHair: false };
    }
  }
}

/** Mail over the neck and shoulders, up to the jaw. */
export function coif(s: Sculptor): void {
  s.loft([[1.63, 0.1, 0.108, 0.0], [1.59, 0.092, 0.106, 0.004], [1.545, 0.105, 0.11, 0], [1.485, 0.165, 0.145, 0], [1.43, 0.205, 0.162, 0.004]].map(([y, rx, rz, z], i) => ({ at: [0, y!, z!] as P3, rx: rx!, rz: rz!, w: (i < 2 ? [[B.head, 0.8], [B.neck, 0.2]] : [[B.chest, 1]]) as Weights })), MAIL, { sides: 32 });
}

function mixHex(a: string, b: string, t: number): string {
  const part = (hex: string, i: number) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16);
  return `#${[0, 1, 2].map((i) => Math.round(part(a, i) + (part(b, i) - part(a, i)) * Math.min(1, Math.max(0, t))).toString(16).padStart(2, "0")).join("")}`;
}
