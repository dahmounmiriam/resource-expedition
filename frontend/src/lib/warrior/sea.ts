import {
  BufferGeometry, Color, CylinderGeometry, DynamicDrawUsage, Euler, ExtrudeGeometry, Float32BufferAttribute, Group, IcosahedronGeometry, InstancedMesh, LatheGeometry,
  type Material, Matrix4, Mesh, MeshBasicMaterial, MeshStandardMaterial, PlaneGeometry, Quaternion, ShadowMaterial, Shape, Vector2, Vector3,
} from "three";
import { randomFrom } from "@/lib/persona";

/** A spot on the chart, in metres. */
export interface Spot {
  x: number;
  z: number;
}
export interface Ground {
  /** Everyone's island ground, one group per organization, with the links that join it into one coast. */
  shore: Spot[];
  bridges: [Spot, Spot][];
  /** Raised ground under teams nested inside an organization. */
  inner: Spot[];
  innerBridges: [Spot, Spot][];
  /** Agents without an organization stand on a sandbar of their own, ended ones on a rock. */
  sandbars: Spot[];
  rocks: Spot[];
  /** Coast to coast. */
  alliances: [Spot, Spot][];
}

export const LAND = 0.34;
export const TERRACE = 0.5;
export const SANDBAR = 0.14;
export const ROCK = 0.26;
const RADIUS = 1.14;
const INNER = 0.95;
const matrix = new Matrix4();
const spin = new Quaternion();
const at = new Vector3();
const size = new Vector3();

/** Many copies of one shape, with room that grows as needed. */
class Copies {
  private mesh: InstancedMesh;

  constructor(private readonly home: Group, shape: BufferGeometry, material: Material, private readonly set: (mesh: InstancedMesh) => void = () => {}) {
    this.mesh = this.make(shape, material, 48);
  }

  private make(shape: BufferGeometry, material: Material, room: number): InstancedMesh {
    const mesh = new InstancedMesh(shape, material, room);
    mesh.instanceMatrix.setUsage(DynamicDrawUsage);
    mesh.frustumCulled = false;
    mesh.count = 0;
    this.set(mesh);
    this.home.add(mesh);
    return mesh;
  }

  fill<T>(items: T[], put: (item: T, m: Matrix4, index: number) => void): void {
    if (items.length > this.mesh.instanceMatrix.count) {
      const old = this.mesh;
      this.mesh = this.make(old.geometry, old.material as Material, Math.ceil(items.length * 1.5));
      old.removeFromParent();
      old.dispose();
    }
    items.forEach((item, i) => {
      put(item, matrix, i);
      this.mesh.setMatrixAt(i, matrix);
    });
    this.mesh.count = items.length;
    this.mesh.instanceMatrix.needsUpdate = true;
  }

  dispose(): void {
    this.mesh.geometry.dispose();
    (this.mesh.material as Material).dispose();
    this.mesh.dispose();
  }
}

/** The side of an island, from the grass edge down into the water: height share, and how far it leans out. */
const EDGE: [number, number][] = [[1, -0.075], [0.93, -0.02], [0.8, 0.0], [0.62, 0.035], [0.36, 0.05], [0.16, 0.12], [-0.25, 0.2]];
const TOP = new Color("#f4e9c4");
const SIDE = [new Color("#f1e3b6"), new Color("#dcc68d"), new Color("#c2a873"), new Color("#a98f64"), new Color("#c9b685"), new Color("#eadfb9")];

function tint(g: BufferGeometry, height: (y: number) => number): BufferGeometry {
  const p = g.getAttribute("position");
  const n = g.getAttribute("normal");
  const colours: number[] = [];
  const c = new Color();
  for (let i = 0; i < p.count; i++) {
    const h = height(p.getY(i));
    if (n.getY(i) > 0.97 && h > 0.95) c.copy(TOP);
    else {
      const k = Math.min(SIDE.length - 1.001, Math.max(0, (1 - h) * (SIDE.length - 1)));
      c.lerpColors(SIDE[Math.floor(k)]!, SIDE[Math.floor(k) + 1]!, k % 1);
    }
    colours.push(c.r, c.g, c.b);
  }
  g.setAttribute("color", new Float32BufferAttribute(colours, 3));
  return g;
}

/** A round piece of ground, one metre high and wide. Its rim keeps its width when the disc grows. */
function disc(r: number, h: number): BufferGeometry {
  const line = [new Vector2(0, h), ...EDGE.map(([y, out]) => new Vector2(r + out * Math.min(1, h * 2.6), y * h))].reverse();
  const g = new LatheGeometry(line, 44);
  g.computeVertexNormals();
  return tint(g, (y) => y / h);
}

/** Ground between two people: the same edge as the disc, drawn along one metre of X. */
function neck(half: number, h: number): BufferGeometry {
  const lean = Math.min(1, h * 2.6);
  const shape = new Shape();
  const right = EDGE.map(([y, out]) => new Vector2(half + out * lean, y * h));
  shape.setFromPoints([...right, ...right.map((p) => new Vector2(-p.x, p.y)).reverse()]);
  const g = new ExtrudeGeometry(shape, { depth: 1, bevelEnabled: false, steps: 1 });
  g.rotateY(Math.PI / 2);
  g.computeVertexNormals();
  return tint(g, (y) => y / h);
}

/** Speckles and soft patches fixed to the chart, so that touching pieces of ground match. */
function soil(color = "#ffffff"): MeshStandardMaterial {
  const m = new MeshStandardMaterial({ color, vertexColors: true, roughness: 0.96, metalness: 0 });
  m.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec3 vGround;")
      .replace("#include <project_vertex>", "#include <project_vertex>\nvec4 g4 = vec4(transformed, 1.0);\n#ifdef USE_INSTANCING\ng4 = instanceMatrix * g4;\n#endif\nvGround = (modelMatrix * g4).xyz;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>
varying vec3 vGround;
float gh(vec3 p){ p = fract(p * .3183099 + .1); p *= 17.; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float gn(vec3 x){ vec3 i = floor(x), f = fract(x); f = f*f*(3.-2.*f);
  return mix(mix(mix(gh(i), gh(i+vec3(1,0,0)), f.x), mix(gh(i+vec3(0,1,0)), gh(i+vec3(1,1,0)), f.x), f.y),
             mix(mix(gh(i+vec3(0,0,1)), gh(i+vec3(1,0,1)), f.x), mix(gh(i+vec3(0,1,1)), gh(i+vec3(1,1,1)), f.x), f.y), f.z); }`)
      .replace("#include <color_fragment>", "#include <color_fragment>\ndiffuseColor.rgb *= .9 + .12 * gn(vGround * vec3(1.1, 5., 1.1) + 40.) + .07 * gn(vGround * 9.);");
  };
  m.customProgramCacheKey = () => "soil";
  return m;
}

const flat = (color: string) => new MeshBasicMaterial({ color, toneMapped: false, depthTest: false, depthWrite: false });

function span(a: Spot, b: Spot, y: number, m: Matrix4): void {
  const [dx, dz] = [b.x - a.x, b.z - a.z];
  spin.setFromEuler(new Euler(0, Math.atan2(-dz, dx), 0));
  m.compose(at.set(a.x, y, a.z), spin, size.set(Math.max(0.001, Math.hypot(dx, dz)), 1, 1));
}

/** The chart itself: depth contours, islands, terraces, sandbars, and the buoys between allies. */
export class Sea {
  readonly root = new Group();
  private readonly depths: { discs: Copies; necks: Copies; r: number }[];
  private readonly land: [Copies, Copies];
  private readonly terrace: [Copies, Copies];
  private readonly sandbars: Copies;
  private readonly rocks: Copies;
  private readonly buoys: Copies;
  private readonly tufts: Copies;
  private readonly pebbles: Copies;
  private readonly water: Mesh;
  private line: Spot[] = [];

  constructor() {
    this.depths = [["#e6f1f5", 2.5], ["#cfe4ed", 2.02], ["#b3d3e1", 1.6]].map(([color, r], i) => {
      const order = (mesh: InstancedMesh) => { mesh.renderOrder = -20 + i; };
      const round = new CylinderGeometry(1, 1, 0.001, 56).translate(0, 0, 0);
      const strip = new PlaneGeometry(1, 2).rotateX(-Math.PI / 2).translate(0.5, 0, 0);
      return { r: r as number, discs: new Copies(this.root, round, flat(color as string), order), necks: new Copies(this.root, strip, flat(color as string), order) };
    });
    const solid = (mesh: InstancedMesh) => { mesh.receiveShadow = true; mesh.castShadow = true; };
    const ground = (r: number, h: number, color?: string): [Copies, Copies] => [new Copies(this.root, disc(r, h), soil(color), solid), new Copies(this.root, neck(r * 0.8, h), soil(color), solid)];
    this.land = ground(RADIUS, LAND);
    this.terrace = ground(INNER, TERRACE, "#f3dfae");
    this.sandbars = new Copies(this.root, disc(0.86, SANDBAR), soil(), solid);
    this.rocks = new Copies(this.root, disc(0.78, ROCK), soil("#b9c0c4"), solid);
    const buoy = new LatheGeometry([[0, -0.1], [0.1, -0.08], [0.15, 0], [0.13, 0.07], [0.07, 0.12], [0.045, 0.22], [0, 0.23]].map(([x, y]) => new Vector2(x, y)), 18);
    this.buoys = new Copies(this.root, buoy, new MeshStandardMaterial({ color: "#16283c", roughness: 0.4 }), solid);
    this.tufts = new Copies(this.root, grass(), new MeshStandardMaterial({ color: "#8f9d55", roughness: 1 }), solid);
    this.pebbles = new Copies(this.root, new IcosahedronGeometry(0.075, 0), new MeshStandardMaterial({ color: "#b5a586", roughness: 1, flatShading: true }), solid);
    this.water = new Mesh(new PlaneGeometry(400, 400).rotateX(-Math.PI / 2), new ShadowMaterial({ color: "#16283c", opacity: 0.13 }));
    this.water.receiveShadow = true;
    this.water.renderOrder = -10;
    this.root.add(this.water);
  }

  draw(g: Ground): void {
    const round = (y: number, r = 1) => (p: Spot, m: Matrix4) => void m.makeScale(r, 1, r).setPosition(p.x, y, p.z);
    const joined = (y: number, half = 1) => ([a, b]: [Spot, Spot], m: Matrix4) => {
      span(a, b, y, m);
      m.scale(size.set(1, 1, half));
    };
    for (const d of this.depths) {
      d.discs.fill([...g.shore, ...g.sandbars, ...g.rocks], (p, m, i) => round(0, i < g.shore.length ? d.r : d.r * 0.72)(p, m));
      d.necks.fill(g.bridges, joined(0, d.r * 0.85));
    }
    this.land[0].fill(g.shore, round(0));
    this.land[1].fill(g.bridges, joined(0));
    this.terrace[0].fill(g.inner, round(0));
    this.terrace[1].fill(g.innerBridges, joined(0));
    this.sandbars.fill(g.sandbars, round(0));
    this.rocks.fill(g.rocks, round(0));

    this.line = g.alliances.flatMap(([a, b]) => {
      const gap = Math.hypot(b.x - a.x, b.z - a.z);
      const count = Math.max(0, Math.floor((gap - 2 * (RADIUS + 0.35)) / 0.62));
      return Array.from({ length: count + 1 }, (_, i) => {
        const t = (RADIUS + 0.35 + (count ? i / count : 0.5) * (gap - 2 * (RADIUS + 0.35))) / gap;
        return { x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t };
      });
    });
    this.bob(0);

    // A little growth near the edge of the ground, clear of the person standing in the middle.
    const spots = (salt: string, each: number, near: number, far: number) =>
      g.shore.flatMap((p, i) => {
        const next = randomFrom(`${salt}${i}`);
        return Array.from({ length: each }, () => {
          const [a, r] = [next() * Math.PI * 2, near + next() * (far - near)];
          const height = g.inner.some((q) => Math.hypot(q.x - p.x, q.z - p.z) < 0.01) ? TERRACE : LAND;
          return { x: p.x + Math.cos(a) * r, z: p.z + Math.sin(a) * r, y: height, turn: next() * 6, size: 0.65 + next() * 0.7 };
        });
      });
    const strew = (o: { x: number; y: number; z: number; turn: number; size: number }, m: Matrix4) => {
      m.compose(at.set(o.x, o.y, o.z), spin.setFromEuler(new Euler(0, o.turn, 0)), size.setScalar(o.size));
    };
    this.tufts.fill(spots("tuft", 3, 0.74, 0.86), strew);
    this.pebbles.fill(spots("pebble", 2, 0.72, 0.88), strew);
  }

  /** Buoys ride the swell. */
  bob(seconds: number): void {
    this.buoys.fill(this.line, (p, m, i) => {
      const lean = Math.sin(seconds * 1.3 + i * 0.9) * 0.14;
      m.compose(at.set(p.x, Math.sin(seconds * 1.7 + i * 0.7) * 0.025 + 0.03, p.z), spin.setFromEuler(new Euler(lean, 0, lean * 0.6)), size.setScalar(1));
    });
  }

  dispose(): void {
    for (const c of [...this.depths.flatMap((d) => [d.discs, d.necks]), ...this.land, ...this.terrace, this.sandbars, this.rocks, this.buoys, this.tufts, this.pebbles]) c.dispose();
    this.water.geometry.dispose();
    (this.water.material as Material).dispose();
  }
}

/** A handful of blades. */
function grass(): BufferGeometry {
  const next = randomFrom("grass");
  const [points, normals, faces]: [number[], number[], number[]] = [[], [], []];
  for (let i = 0; i < 9; i++) {
    const [a, lean, h, w] = [next() * Math.PI * 2, 0.04 + next() * 0.09, 0.12 + next() * 0.13, 0.013];
    const [cx, cz] = [Math.cos(a) * 0.035, Math.sin(a) * 0.035];
    const [sx, sz] = [-Math.sin(a) * w, Math.cos(a) * w];
    const base = points.length / 3;
    points.push(cx - sx, 0, cz - sz, cx + sx, 0, cz + sz, cx + Math.cos(a) * lean, h, cz + Math.sin(a) * lean);
    for (let k = 0; k < 3; k++) normals.push(Math.cos(a) * 0.4, 0.9, Math.sin(a) * 0.4);
    faces.push(base, base + 1, base + 2, base, base + 2, base + 1);
  }
  const g = new BufferGeometry();
  g.setAttribute("position", new Float32BufferAttribute(points, 3));
  g.setAttribute("normal", new Float32BufferAttribute(normals, 3));
  g.setIndex(faces);
  return g;
}
