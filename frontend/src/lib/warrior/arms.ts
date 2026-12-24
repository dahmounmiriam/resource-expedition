import { BoxGeometry, ExtrudeGeometry, Matrix4, Shape, Vector3 } from "three";
import type { Look, Weapon } from "@/lib/persona";
import { DARK, EDGE, GOLD, HIDE, IRON, IVORY, LEATHER, STEEL, TEAM, TEAM_ENAMEL, WOOD } from "./paints";
import { place, type P3, type Paint, type Sculptor, type Weights } from "./sculpt";

/**
 * Weapons are drawn standing up: Y runs along the haft with the grip at zero, and the edge faces +Z.
 * `to` puts them in a hand or on a back.
 */
export function weapon(s: Sculptor, kind: Weapon, to: Matrix4, w: Weights, look: Look): void {
  const trim = look.gilded ? GOLD : IRON;
  const at = (p: P3, turn?: P3, size?: number | P3) => to.clone().multiply(place(p, turn, size));
  const move = (p: P3): P3 => new Vector3(...p).applyMatrix4(to).toArray() as P3;
  const rod = (from: number, until: number, r: number, paint: Paint, r2 = r) =>
    s.solid(s.cylinder(r2, r, until - from, 10), at([0, (from + until) / 2, 0]), paint, w);
  const ball = (p: P3, r: number | P3, paint: Paint) => s.solid(s.sphere(1, 14, 10), at(p, [0, 0, 0], r), paint, w);
  /** A flat plate given by its outline in (z, y), with bevelled edges. */
  const plate = (outline: [number, number][], thick: number, paint: Paint, bevel = 0.006) => {
    const shape = new Shape();
    outline.forEach(([z, y], i) => (i ? shape.lineTo(z, y) : shape.moveTo(z, y)));
    const g = new ExtrudeGeometry(shape, { depth: thick, bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 2 });
    g.translate(0, 0, -thick / 2);
    s.solid(g, at([0, 0, 0], [0, -Math.PI / 2, 0]), paint, w);
  };
  /** A blade tapering to a point: half-widths along its length. */
  const blade = (rows: [y: number, wide: number, thick: number][], paint: Paint, groove = 0) =>
    s.grid(16, rows.length - 1, (u, v) => {
      const [y, wide, thick] = rows[Math.round(v * (rows.length - 1))]!;
      const a = u * Math.PI * 2;
      const [c, n] = [Math.cos(a), Math.sin(a)];
      const flat = Math.sign(c) * Math.abs(c) ** 1.5 * thick * (groove && Math.abs(n) < 0.3 ? 1 - groove : 1);
      return move([flat, y, n * wide]);
    }, { paint, closed: true, weights: () => w });

  switch (kind) {
    case "spear": {
      rod(-1.06, 0.92, 0.0145, WOOD, 0.0125);
      rod(-1.1, -1.0, 0.017, IRON);
      rod(0.84, 0.99, 0.021, trim, 0.014);
      blade([[0.97, 0.012, 0.01], [1.02, 0.036, 0.009], [1.08, 0.044, 0.008], [1.18, 0.032, 0.006], [1.28, 0.014, 0.004], [1.33, 0.001, 0.001]], EDGE);
      s.solid(s.cylinder(0.006, 0.011, 0.15, 8), at([0, 0.93, 0], [Math.PI / 2, 0, 0]), trim, w);
      for (let i = 0; i < 9; i++) {
        const a = (i / 9) * Math.PI * 2;
        s.cord([[0, 0.85, 0], [Math.cos(a) * 0.026, 0.79, Math.sin(a) * 0.026], [Math.cos(a) * 0.034, 0.68, Math.sin(a) * 0.034]].map((p) => move(p as P3)), 0.013, TEAM, w, { taper: true });
      }
      break;
    }
    case "axe": {
      rod(-0.36, 0.56, 0.0165, WOOD, 0.014);
      rod(-0.39, -0.33, 0.021, trim);
      for (const y of [-0.09, -0.03, 0.03, 0.09]) rod(y - 0.026, y + 0.026, 0.0195, HIDE);
      rod(0.36, 0.52, 0.025, IRON);
      plate([[0.015, 0.39], [0.075, 0.375], [0.135, 0.31], [0.19, 0.235], [0.222, 0.33], [0.23, 0.44], [0.21, 0.54], [0.18, 0.6], [0.12, 0.52], [0.07, 0.495], [0.015, 0.49]], 0.014, STEEL);
      plate([[0.186, 0.225], [0.224, 0.33], [0.236, 0.44], [0.214, 0.55], [0.176, 0.612], [0.198, 0.53], [0.207, 0.44], [0.2, 0.34]], 0.002, EDGE, 0.004);
      plate([[-0.015, 0.41], [-0.1, 0.44], [-0.015, 0.475]], 0.012, IRON);
      break;
    }
    case "pick": {
      rod(-0.36, 0.55, 0.0165, WOOD, 0.014);
      rod(-0.39, -0.33, 0.021, trim);
      for (const y of [-0.06, 0, 0.06]) rod(y - 0.026, y + 0.026, 0.0195, HIDE);
      rod(0.4, 0.54, 0.028, trim);
      const beak = (dir: number, reach: number, drop: number) => s.grid(8, 8, (u, v) => {
        const a = u * Math.PI * 2;
        const r = 0.03 * (1 - v) ** 0.75 + 0.002;
        return move([Math.cos(a) * r * 0.8, 0.475 - v * v * drop + Math.sin(a) * r, dir * (0.01 + v * reach)]);
      }, { paint: (_, v) => (v > 0.7 ? EDGE : STEEL), closed: true, weights: () => w });
      beak(1, 0.3, 0.1);
      beak(-1, 0.22, 0.05);
      break;
    }
    case "hammer": {
      rod(-0.36, 0.5, 0.0175, WOOD, 0.015);
      rod(-0.4, -0.33, 0.023, trim);
      for (const y of [-0.06, 0, 0.06]) rod(y - 0.026, y + 0.026, 0.021, HIDE);
      const block = (z: number, size: P3, paint: Paint) => s.loft(
        [[-0.5, 0.86], [-0.42, 1], [0.42, 1], [0.5, 0.86]].map(([t, k]) => ({ at: move([0, 0.46, z + t! * size[2]]), rx: size[0] * k!, rz: size[1] * k!, n: 7, w })),
        paint, { sides: 24, smooth: 1, caps: [true, true], front: new Vector3(0, 1, 0).transformDirection(to).toArray() as P3 });
      block(0, [0.052, 0.062, 0.17], STEEL);
      block(0.105, [0.063, 0.073, 0.05], IRON);
      block(-0.105, [0.063, 0.073, 0.05], IRON);
      block(0, [0.057, 0.067, 0.03], trim);
      rod(0.52, 0.64, 0.022, STEEL, 0.001);
      break;
    }
    case "sword": {
      rod(-0.075, 0.075, 0.015, HIDE, 0.0135);
      ball([0, -0.1, 0], [0.022, 0.026, 0.026], trim);
      s.loft([[-0.12, 0.009], [-0.1, 0.013], [0, 0.017], [0.1, 0.013], [0.12, 0.009]].map(([z, r]) => ({ at: move([0, 0.09 + z! * z! * 1.4, z!]), rx: r!, rz: r!, w })), trim, { sides: 10, caps: [true, true], front: new Vector3(0, 1, 0).transformDirection(to).toArray() as P3 });
      blade([[0.095, 0.03, 0.0085], [0.3, 0.029, 0.008], [0.6, 0.026, 0.007], [0.82, 0.022, 0.006], [0.9, 0.014, 0.005], [0.95, 0.001, 0.001]], EDGE, 0.55);
      break;
    }
    case "staff": {
      rod(-1.06, 1.12, 0.0145, WOOD, 0.0125);
      rod(-1.1, -1.0, 0.017, GOLD);
      ball([0, 1.14, 0], 0.03, GOLD);
      rod(1.15, 1.28, 0.015, GOLD, 0.001);
      s.solid(s.cylinder(0.009, 0.009, 0.38, 8), at([0, 1.04, 0.02], [0, 0, Math.PI / 2]), GOLD, w);
      ball([0.19, 1.04, 0.02], 0.014, GOLD);
      ball([-0.19, 1.04, 0.02], 0.014, GOLD);
      banner(s, move, [0, 1.035, 0.024], 0.17, 0.5, w);
      break;
    }
    case "bow": {
      const limb = Array.from({ length: 25 }, (_, i): P3 => {
        const t = i / 12 - 1;
        return move([0, t * 0.66, 0.03 - t * t * 0.24 + Math.max(0, Math.abs(t) - 0.86) * 0.55]);
      });
      s.grid(8, 24, (u, v) => {
        const p = limb[Math.round(v * 24)]!;
        const r = 0.0165 * (1 - Math.abs(v * 2 - 1) ** 2 * 0.6);
        const a = u * Math.PI * 2;
        const side = new Vector3(1, 0, 0).transformDirection(to).multiplyScalar(Math.cos(a) * r);
        const out = new Vector3(0, 0, 1).transformDirection(to).multiplyScalar(Math.sin(a) * r);
        return [p[0] + side.x + out.x, p[1] + side.y + out.y, p[2] + side.z + out.z];
      }, { paint: (_, v) => (Math.abs(v - 0.5) < 0.09 ? HIDE : WOOD), closed: true, weights: () => w });
      s.cord([limb[1]!, limb[23]!], 0.0022, IVORY, w);
      break;
    }
  }
}

/** Cloth hanging from a bar, forked at the bottom, with a gold edge. */
export function banner(s: Sculptor, move: (p: P3) => P3, top: P3, half: number, drop: number, w: Weights): void {
  const at = (u: number, v: number): P3 => {
    const x = (u * 2 - 1) * half;
    const fork = 1 - 0.24 * (1 - Math.abs(u * 2 - 1));
    return move([top[0] + x, top[1] - v * drop * fork, top[2] + (1 + Math.sin(u * 7 + v * 2.5)) * 0.014 * (0.3 + v)]);
  };
  s.grid(36, 30, at, {
    paint: (u, v) => (Math.abs(u - 0.5) < 0.09 || Math.abs(v - 0.34) < 0.07 ? { ...IVORY, rough: 0.9 } : TEAM),
    weights: () => w, shade: (u, v) => 0.92 + Math.cos(u * 7 + v * 2.5) * 0.12,
  });
  s.cord(Array.from({ length: 15 }, (_, i) => at(i / 14, 1)), 0.0055, GOLD, w);
  for (const u of [0, 1]) s.cord(Array.from({ length: 13 }, (_, i) => at(u, i / 12)), 0.0045, GOLD, w);
}

/** Carried on the left forearm with its face outward. The painted pattern belongs to the agent, the colour to its side. */
export function shield(s: Sculptor, look: Look, w: Weights): void {
  const trim = look.gilded ? GOLD : IRON;
  const pattern = look.seed % 4;
  /** Ivory on the organization's colour. Edges are softened a little, or the mesh would show as a staircase. */
  const painted = (x: number, y: number): Paint => {
    const inside = [
      Math.min(Math.abs(x), Math.abs(y)) * Math.sign(x * y), // quarters
      Math.max(0.16 - Math.abs(x), 0.13 - Math.abs(y - 0.12)), // cross
      0.17 - Math.abs(y + 0.15 + Math.abs(x) * 0.9), // chevron
      0.2 - Math.abs(x - y * 0.7), // bend
    ][pattern]!;
    const team = Math.min(1, Math.max(0, 0.5 - inside / 0.05));
    return team < 0.5 ? { ...IVORY, team } : { ...TEAM_ENAMEL, team };
  };
  const [cx, cy] = [0.315, 1.06];
  /** The shield is drawn upright; on a hanging arm its top points forward, so that it stands up when the elbow bends. */
  const onArm = (p: P3): P3 => [p[0], cy - p[2], p[1] - cy];
  if (look.shield === "round") {
    const R = 0.29;
    const at = (a: number, r: number, lift = 0): P3 => onArm([cx + (1 - r * r) * 0.075 + lift, cy + Math.sin(a) * r * R, Math.cos(a) * r * R]);
    s.grid(96, 30, (u, v) => at(u * Math.PI * 2, 0.02 + v * 0.98), {
      closed: true, weights: () => w, paint: (u, v) => painted(Math.cos(u * Math.PI * 2) * v, Math.sin(u * Math.PI * 2) * v),
    });
    s.grid(24, 2, (u, v) => at(u * Math.PI * 2, 0.02 + v * 0.97, -0.012), { closed: true, weights: () => w, paint: WOOD });
    s.cord(Array.from({ length: 48 }, (_, i) => at((i / 48) * Math.PI * 2, 1)), 0.0135, trim, w, { closed: true });
    s.solid(s.sphere(1, 20, 10), place([cx + 0.07, cy, 0], [0, 0, 0], [0.045, 0.072, 0.072]), look.gilded ? GOLD : STEEL, w);
    for (let i = 0; i < 12; i++) s.solid(s.sphere(0.0095, 8, 6), place(at((i / 12) * Math.PI * 2, 0.88, 0.004)), trim, w);
    return;
  }
  const [top, tall, half] = [0.36, 0.92, 0.245];
  const width = (v: number) => half * (v < 0.32 ? 1 : Math.sqrt(Math.max(0, 1 - ((v - 0.32) / 0.68) ** 2)) * 0.97 + 0.03 * (1 - v));
  const at = (u: number, v: number, lift = 0): P3 => {
    const x = (u * 2 - 1) * width(v);
    return onArm([cx + 0.07 - x * x * 1.15 + lift, cy + top - v * tall + (1 - v) ** 6 * 0.035 * Math.cos((u * 2 - 1) * 1.57), x]);
  };
  s.grid(44, 60, at, { weights: () => w, paint: (u, v) => painted((u * 2 - 1) * (width(v) / half), 0.6 - v * 1.6) });
  s.grid(8, 10, (u, v) => at(0.02 + u * 0.96, v * 0.98, -0.014), { weights: () => w, paint: WOOD });
  const rim = [
    ...Array.from({ length: 27 }, (_, i) => at(0, i / 26)),
    ...Array.from({ length: 26 }, (_, i) => at(1, 1 - i / 26)),
    ...Array.from({ length: 19 }, (_, i) => at(1 - (i + 1) / 20, 0)),
  ];
  s.cord(rim, 0.0125, trim, w, { closed: true });
  s.solid(s.sphere(1, 18, 10), place(onArm([cx + 0.07, cy + 0.06, 0]), [0, 0, 0], [0.036, 0.055, 0.055]), look.gilded ? GOLD : STEEL, w);
}

/** A strap-on pack, a scabbard, a quiver: things that hang from the body. */
export function quiver(s: Sculptor, w: Weights): void {
  const to = place([-0.1, 1.24, -0.2], [0.12, 0, 0.42]);
  const at = (p: P3) => new Vector3(...p).applyMatrix4(to).toArray() as P3;
  s.loft([[-0.24, 0.038], [-0.22, 0.044], [0.2, 0.052], [0.22, 0.056]].map(([y, r]) => ({ at: at([0, y!, 0]), rx: r!, rz: r!, w })), LEATHER, { sides: 14, caps: [true, false] });
  s.solid(s.cylinder(0.05, 0.05, 0.01, 14), to.clone().multiply(place([0, 0.19, 0])), DARK, w);
  for (let i = 0; i < 7; i++) {
    const [a, r] = [i * 2.4, i ? 0.028 : 0];
    const [x, z] = [Math.cos(a) * r, Math.sin(a) * r];
    s.cord([at([x, 0.1, z]), at([x * 1.4, 0.36, z * 1.4])], 0.0035, WOOD, w);
    for (const turn of [0, Math.PI / 3, -Math.PI / 3])
      s.solid(new BoxGeometry(0.026, 0.075, 0.0015), to.clone().multiply(place([x * 1.35, 0.33, z * 1.35], [0, turn, 0])), i % 2 ? TEAM : IVORY, w);
  }
}
