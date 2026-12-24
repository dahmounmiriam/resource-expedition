import { BufferAttribute, BufferGeometry, Color, ConeGeometry, CylinderGeometry, Matrix4, SphereGeometry, TorusGeometry, Vector3 } from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";

/** What a surface is made of. The number is the pattern the shader draws on it. */
export const GRAIN = { plain: 0, mail: 1, cloth: 2, leather: 3, wood: 4, steel: 5, fur: 6, skin: 7 } as const;

export interface Paint {
  color: string;
  rough: number;
  metal: number;
  grain: number;
  /** Share of the organization's colour, so a warrior that changes sides changes colours without being rebuilt. */
  team?: number;
}

/** Which bones move a point, and how much. */
export type Weights = [bone: number, share: number][];
export type P3 = [number, number, number];

export interface Ring {
  at: P3;
  rx: number;
  rz: number;
  /** 2 is an ellipse, higher is boxier. */
  n?: number;
  w: Weights;
}

interface GridOptions {
  paint: Paint | ((u: number, v: number) => Paint);
  weights: (u: number, v: number) => Weights;
  closed?: boolean;
  /** Darkens creases, the way a painter washes a miniature. */
  shade?: (u: number, v: number) => number;
}

interface LoftOptions {
  sides?: number;
  /** Extra rings between the given ones, for smooth curves. */
  smooth?: number;
  /** Pushes the surface in or out. `a` runs around it, with a quarter turn at the front; `t` runs along it. */
  shape?: (a: number, t: number) => number;
  caps?: [boolean, boolean];
  front?: P3;
}

const color = new Color();
const point = new Vector3();
const normal = new Vector3();

/** Collects every part of a figure into one skinned mesh, so a warrior is a single thing to draw. */
export class Sculptor {
  private pos: number[] = [];
  private nor: number[] = [];
  private col: number[] = [];
  private mat: number[] = [];
  private bone: number[] = [];
  private share: number[] = [];
  private index: number[] = [];

  /** `detail` thins out every curve: 1 for a portrait, about half of that for a figure seen from afar. */
  constructor(private readonly detail = 1) {}

  private fewer(count: number, least: number): number {
    return Math.min(count, Math.max(least, Math.round(count * this.detail)));
  }

  // Ready-made shapes for `solid`, with as many faces as the detail asks for.
  sphere(r: number, around = 12, down = 8): BufferGeometry {
    return new SphereGeometry(r, this.fewer(around, 6), this.fewer(down, 4));
  }
  cylinder(top: number, bottom: number, height: number, around = 12): BufferGeometry {
    return new CylinderGeometry(top, bottom, height, this.fewer(around, 6));
  }
  cone(r: number, height: number, around = 8): BufferGeometry {
    return new ConeGeometry(r, height, this.fewer(around, 4));
  }
  torus(r: number, tube: number, around = 8, along = 20, arc = Math.PI * 2): BufferGeometry {
    return new TorusGeometry(r, tube, this.fewer(around, 5), this.fewer(along, 7), arc);
  }
  box(x: number, y: number, z: number, round = 2, radius = 0.01): BufferGeometry {
    const shape = new RoundedBoxGeometry(x, y, z, this.fewer(round, 1), radius);
    shape.deleteAttribute("uv");
    return mergeVertices(shape, 1e-5);
  }

  private vertex(p: Vector3, n: Vector3, paint: Paint, w: Weights, shade: number): number {
    this.pos.push(p.x, p.y, p.z);
    this.nor.push(n.x, n.y, n.z);
    color.set(paint.color);
    // Lit from above and darker toward the feet, so shapes read even in flat light.
    const light = shade * (0.8 + 0.2 * (n.y * 0.5 + 0.5)) * (0.84 + 0.16 * Math.min(1, Math.max(0, p.y / 0.7)));
    this.col.push(color.r * light, color.g * light, color.b * light);
    this.mat.push(paint.rough, paint.metal, paint.team ?? 0, paint.grain);
    for (let i = 0; i < 4; i++) {
      this.bone.push(w[i]?.[0] ?? 0);
      this.share.push(w[i]?.[1] ?? 0);
    }
    return this.pos.length / 3 - 1;
  }

  /** A surface given by a function of u and v, both from 0 to 1. */
  grid(nu: number, nv: number, at: (u: number, v: number) => P3, o: GridOptions): this {
    return this.mesh(this.fewer(nu, 5), this.fewer(nv, 2), at, o);
  }

  private mesh(nu: number, nv: number, at: (u: number, v: number) => P3, o: GridOptions): this {
    const cols = o.closed ? nu : nu + 1;
    const points: Vector3[] = [];
    for (let j = 0; j <= nv; j++) for (let i = 0; i < cols; i++) points.push(new Vector3(...at(i / nu, j / nv)));
    const normals = points.map(() => new Vector3());
    const faces: number[] = [];
    const id = (i: number, j: number) => j * cols + (o.closed ? i % nu : i);
    const [e1, e2, f] = [new Vector3(), new Vector3(), new Vector3()];
    for (let j = 0; j < nv; j++)
      for (let i = 0; i < nu; i++) {
        const quad = [id(i, j), id(i + 1, j), id(i + 1, j + 1), id(i, j + 1)] as const;
        for (const [a, b, c] of [[quad[0], quad[1], quad[2]], [quad[0], quad[2], quad[3]]] as const) {
          f.crossVectors(e1.subVectors(points[b]!, points[a]!), e2.subVectors(points[c]!, points[a]!));
          if (f.lengthSq() < 1e-14) continue;
          faces.push(a, b, c);
          normals[a]!.add(f);
          normals[b]!.add(f);
          normals[c]!.add(f);
        }
      }
    // Turn the surface so that it faces away from its own middle.
    const middle = points.reduce((s, p) => s.add(p), new Vector3()).divideScalar(points.length);
    const outward = points.reduce((s, p, i) => s + normals[i]!.dot(e1.subVectors(p, middle)), 0) >= 0 ? 1 : -1;
    const base = this.pos.length / 3;
    points.forEach((p, k) => {
      const [u, v] = [(k % cols) / nu, Math.floor(k / cols) / nv];
      const paint = typeof o.paint === "function" ? o.paint(u, v) : o.paint;
      this.vertex(p, normals[k]!.normalize().multiplyScalar(outward), paint, o.weights(u, v), o.shade?.(u, v) ?? 1);
    });
    for (let k = 0; k < faces.length; k += 3) {
      const [a, b, c] = [faces[k]! + base, faces[k + 1]! + base, faces[k + 2]! + base];
      if (outward > 0) this.index.push(a, b, c);
      else this.index.push(a, c, b);
    }
    return this;
  }

  /** A skin stretched over rings: limbs, bodies, sleeves, boots. */
  loft(rings: Ring[], paint: Paint, { sides: around = 16, smooth: extra = 3, shape, caps = [false, false], front = [0, 0, 1] }: LoftOptions = {}): this {
    const [sides, smooth] = [this.fewer(around, 7), this.fewer(extra, 1)];
    const spans = rings.length - 1;
    const nv = spans * smooth;
    const path = rings.map((r) => new Vector3(...r.at));
    const F = new Vector3(...front);
    const frames = Array.from({ length: nv + 1 }, (_, j) => {
      const s = Math.min(spans - 1e-6, (j / nv) * spans);
      const [i, k] = [Math.floor(s), s - Math.floor(s)];
      const [a, b] = [rings[i]!, rings[i + 1]!];
      const curve = (get: (r: Ring) => number) =>
        spline(get(rings[i - 1] ?? a), get(a), get(b), get(rings[i + 2] ?? b), k);
      const at = new Vector3(curve((r) => r.at[0]), curve((r) => r.at[1]), curve((r) => r.at[2]));
      const ahead = path[i + 1]!.clone().sub(path[i]!);
      const T = (ahead.lengthSq() < 1e-10 ? new Vector3(0, 1, 0) : ahead).normalize();
      const side = new Vector3().crossVectors(T, F).normalize();
      return {
        at, side, ahead: new Vector3().crossVectors(side, T).normalize(),
        rx: Math.max(0.0004, curve((r) => r.rx)), rz: Math.max(0.0004, curve((r) => r.rz)), n: curve((r) => r.n ?? 2),
        w: blend(a.w, b.w, k),
      };
    });
    const at = (u: number, v: number): P3 => {
      const f = frames[Math.round(v * nv)]!;
      const a = u * Math.PI * 2;
      const [c, s] = [Math.cos(a), Math.sin(a)];
      const push = shape?.(a, v) ?? 1;
      const x = Math.sign(c) * Math.abs(c) ** (2 / f.n) * f.rx * push;
      const z = Math.sign(s) * Math.abs(s) ** (2 / f.n) * f.rz * push;
      point.copy(f.at).addScaledVector(f.side, x).addScaledVector(f.ahead, z);
      return [point.x, point.y, point.z];
    };
    this.mesh(sides, nv, at, {
      paint, closed: true, weights: (_, v) => frames[Math.round(v * nv)]!.w,
      shade: shape && ((u, v) => Math.min(1.1, Math.max(0.55, 1 + (shape(u * Math.PI * 2, v) - 1) * 3))),
    });
    caps.forEach((cap, end) => {
      if (!cap) return;
      const f = frames[end ? nv : 0]!;
      const n = path[end ? spans : 1]!.clone().sub(path[end ? spans - 1 : 0]!).normalize().multiplyScalar(end ? 1 : -1);
      const hub = this.vertex(f.at, n, paint, f.w, 1);
      const rim = Array.from({ length: sides }, (_, i) => this.vertex(point.set(...at(i / sides, end)), n, paint, f.w, 1));
      rim.forEach((r, i) => this.index.push(hub, r, rim[(i + 1) % sides]!));
    });
    return this;
  }

  /** A cord along a path: rims, straps, bowstrings. */
  cord(path: P3[], radius: number, paint: Paint, w: Weights, { closed = false, sides = 6, taper = false } = {}): this {
    const skip = path.length > 8 ? Math.max(1, Math.round(0.8 / this.detail)) : 1;
    const points = path.filter((_, i) => i % skip === 0 || (!closed && i === path.length - 1)).map((p) => new Vector3(...p));
    const count = points.length;
    const at = (u: number, v: number): P3 => {
      const j = Math.round(v * (closed ? count : count - 1));
      const p = points[j % count]!;
      const before = points[closed ? (j - 1 + count) % count : Math.max(0, j - 1)]!;
      const after = points[closed ? (j + 1) % count : Math.min(count - 1, j + 1)]!;
      const T = after.clone().sub(before).normalize();
      const side = new Vector3().crossVectors(T, Math.abs(T.y) > 0.9 ? new Vector3(1, 0, 0) : new Vector3(0, 1, 0)).normalize();
      const up = new Vector3().crossVectors(side, T);
      const r = taper ? radius * (1 - v * 0.85) : radius;
      const a = u * Math.PI * 2;
      point.copy(p).addScaledVector(side, Math.cos(a) * r).addScaledVector(up, Math.sin(a) * r);
      return [point.x, point.y, point.z];
    };
    return this.mesh(this.fewer(sides, 4), closed ? count : count - 1, at, { paint, closed: true, weights: () => w });
  }

  /** Any ready-made shape, placed and tied to bones. */
  solid(shape: BufferGeometry, place: Matrix4, paint: Paint, w: Weights, shade = 1): this {
    const p = shape.getAttribute("position");
    const n = shape.getAttribute("normal");
    const base = this.pos.length / 3;
    const mirrored = place.determinant() < 0;
    for (let i = 0; i < p.count; i++) {
      point.fromBufferAttribute(p, i).applyMatrix4(place);
      normal.fromBufferAttribute(n, i).transformDirection(place);
      this.vertex(point, normal, paint, w, shade);
    }
    const order = shape.index ? Array.from(shape.index.array) : Array.from({ length: p.count }, (_, i) => i);
    for (let i = 0; i < order.length; i += 3) {
      const [a, b, c] = [order[i]! + base, order[i + 1]! + base, order[i + 2]! + base];
      if (mirrored) this.index.push(a, c, b);
      else this.index.push(a, b, c);
    }
    shape.dispose();
    return this;
  }

  finish(): BufferGeometry {
    const g = new BufferGeometry();
    const floats = (list: number[], size: number) => new BufferAttribute(new Float32Array(list), size);
    g.setAttribute("position", floats(this.pos, 3));
    // Where each point was sculpted, so that patterns stay put when the figure moves.
    g.setAttribute("rest", floats(this.pos, 3));
    g.setAttribute("normal", floats(this.nor, 3));
    g.setAttribute("color", floats(this.col, 3));
    g.setAttribute("surface", floats(this.mat, 4));
    g.setAttribute("skinIndex", new BufferAttribute(new Uint16Array(this.bone), 4));
    g.setAttribute("skinWeight", floats(this.share, 4));
    g.setIndex(this.index);
    return g;
  }
}

function spline(p0: number, p1: number, p2: number, p3: number, t: number): number {
  const m1 = (p2 - p0) / 2;
  const m2 = (p3 - p1) / 2;
  const [t2, t3] = [t * t, t * t * t];
  return (2 * t3 - 3 * t2 + 1) * p1 + (t3 - 2 * t2 + t) * m1 + (-2 * t3 + 3 * t2) * p2 + (t3 - t2) * m2;
}

function blend(a: Weights, b: Weights, t: number): Weights {
  const mix = new Map<number, number>();
  for (const [bone, share] of a) mix.set(bone, share * (1 - t));
  for (const [bone, share] of b) mix.set(bone, (mix.get(bone) ?? 0) + share * t);
  const list = [...mix].filter(([, share]) => share > 0.001).sort((x, y) => y[1] - x[1]).slice(0, 4);
  const sum = list.reduce((s, [, share]) => s + share, 0);
  return list.map(([bone, share]) => [bone, share / sum]);
}

/** Position, turn (in radians) and size, as one matrix. */
export function place(at: P3, turn: P3 = [0, 0, 0], size: number | P3 = 1): Matrix4 {
  const [sx, sy, sz] = typeof size === "number" ? [size, size, size] : size;
  const m = new Matrix4().makeRotationZ(turn[2]);
  m.premultiply(new Matrix4().makeRotationY(turn[1])).premultiply(new Matrix4().makeRotationX(turn[0]));
  m.scale(new Vector3(sx, sy, sz));
  return m.setPosition(...at);
}
