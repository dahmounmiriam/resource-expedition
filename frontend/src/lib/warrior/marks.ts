import { Color, DynamicDrawUsage, Float32BufferAttribute, Group, InstancedBufferAttribute, InstancedBufferGeometry, Mesh, ShaderMaterial } from "three";
import { CREATION, INK } from "@/lib/colors";

export type V3 = readonly [number, number, number];
export interface Arc {
  from: V3;
  to: V3;
  faded: boolean;
}
export interface Halo {
  at: V3;
  color: string;
  /** Share of full energy, from 0 to 1. Less than nothing for statues, which have none. */
  energy: number;
  chosen: boolean;
  /** How far the newcomer's pulse has spread, from 0 to 1. */
  pulse: number;
}

/** One drawing of a shape per item, with numbers that change per item. */
class Batch {
  readonly mesh: Mesh<InstancedBufferGeometry, ShaderMaterial>;
  private room = 0;
  constructor(shape: { position: number[]; extra?: number[]; index: number[] }, private readonly fields: Record<string, number>, material: ShaderMaterial) {
    const g = new InstancedBufferGeometry();
    g.setAttribute("position", new Float32BufferAttribute(shape.position, 3));
    if (shape.extra) g.setAttribute("extra", new Float32BufferAttribute(shape.extra, 2));
    g.setIndex(shape.index);
    this.mesh = new Mesh(g, material);
    this.mesh.frustumCulled = false;
  }

  fill(rows: number[][]): void {
    const g = this.mesh.geometry;
    if (rows.length > this.room) {
      this.room = Math.ceil(rows.length * 1.5) + 8;
      // Freed first: the graphics card keeps a buffer at the size it was made.
      g.dispose();
      for (const [name, width] of Object.entries(this.fields)) {
        const a = new InstancedBufferAttribute(new Float32Array(this.room * width), width);
        a.setUsage(DynamicDrawUsage);
        g.setAttribute(name, a);
      }
    }
    let start = 0;
    for (const [name, width] of Object.entries(this.fields)) {
      const a = g.getAttribute(name) as InstancedBufferAttribute | undefined;
      if (!a) return;
      rows.forEach((row, i) => { for (let k = 0; k < width; k++) a.array[i * width + k] = row[start + k]!; });
      a.needsUpdate = true;
      start += width;
    }
    g.instanceCount = rows.length;
    this.mesh.visible = rows.length > 0;
  }

  dispose(): void {
    this.mesh.geometry.dispose();
    this.mesh.material.dispose();
  }
}

/** A tube along X from 0 to 1, whose last part swells into an arrowhead. */
function tube(rows: number, sides: number) {
  const [position, extra, index]: [number[], number[], number[]] = [[], [], []];
  const sections: [along: number, head: number, radius: number][] = [
    ...Array.from({ length: rows + 1 }, (_, i): [number, number, number] => [i / rows, 0, 1]), [0, 1, 3.4], [0.5, 1, 1.9], [1, 1, 0.01],
  ];
  sections.forEach(([along, head, radius], r) => {
    for (let i = 0; i < sides; i++) {
      const a = (i / sides) * Math.PI * 2;
      position.push(along, Math.cos(a), Math.sin(a));
      extra.push(head, radius);
      if (r > 0) {
        const [p, q] = [(r - 1) * sides, r * sides];
        const n = (i + 1) % sides;
        index.push(p + i, q + i, q + n, p + i, q + n, p + n);
      }
    }
  });
  return { position, extra, index };
}

/** Everything drawn on or over the ground that is a statement rather than a thing. */
export class Marks {
  readonly root = new Group();
  private readonly arcs: Batch;
  private readonly ties: Batch;
  private readonly halos: Batch;

  constructor() {
    this.arcs = new Batch(tube(26, 7), { a: 3, b: 3, lift: 1, fade: 1 }, new ShaderMaterial({
      transparent: true, toneMapped: false,
      uniforms: { color: { value: new Color(CREATION) } },
      vertexShader: `attribute vec2 extra; attribute vec3 a, b; attribute float lift, fade; varying float vFade; varying vec3 vN;
void main(){
  float len = distance(a, b) + lift;
  float tip = 1. - min(.45, .36 / len);
  float t = extra.x > .5 ? mix(tip, 1., position.x) : position.x * tip;
  vec3 p = mix(a, b, t); p.y += lift * 4. * t * (1. - t);
  vec3 T = normalize(b - a + vec3(0., lift * 4. * (1. - 2. * t), 0.) + vec3(1e-5, 0., 0.));
  vec3 S = normalize(cross(T, vec3(0., 1., 1e-4))); vec3 U = cross(S, T);
  vec3 n = S * position.y + U * position.z;
  vFade = fade; vN = n;
  gl_Position = projectionMatrix * viewMatrix * vec4(p + n * .034 * extra.y, 1.);
}`,
      fragmentShader: `uniform vec3 color; varying float vFade; varying vec3 vN;
void main(){ gl_FragColor = vec4(color * (.86 + .22 * vN.y), vFade);
#include <colorspace_fragment>
}`,
    }));
    this.arcs.mesh.renderOrder = 5;

    const strip = { position: [0, 0, -1, 1, 0, -1, 1, 0, 1, 0, 0, 1], index: [0, 2, 1, 0, 3, 2] };
    this.ties = new Batch(strip, { a: 3, b: 3 }, new ShaderMaterial({
      transparent: true, depthWrite: false, toneMapped: false,
      uniforms: { color: { value: new Color(INK) } },
      vertexShader: `attribute vec3 a, b; void main(){ vec3 d = normalize(b - a + vec3(1e-5, 0., 0.)); vec3 s = vec3(-d.z, 0., d.x);
  gl_Position = projectionMatrix * viewMatrix * vec4(mix(a, b, position.x) + s * position.z * .026, 1.); }`,
      fragmentShader: `uniform vec3 color; void main(){ gl_FragColor = vec4(color, .42);
#include <colorspace_fragment>
}`,
    }));
    this.ties.mesh.renderOrder = 1;

    const plate = { position: [-1, 0, -1, 1, 0, -1, 1, 0, 1, -1, 0, 1], index: [0, 2, 1, 0, 3, 2] };
    this.halos = new Batch(plate, { a: 3, tone: 3, energy: 1, chosen: 1, pulse: 1 }, new ShaderMaterial({
      transparent: true, depthWrite: false, toneMapped: false,
      uniforms: { ink: { value: new Color(INK) }, creation: { value: new Color(CREATION) } },
      vertexShader: `attribute vec3 a, tone; attribute float energy, chosen, pulse; varying vec2 vP; varying vec3 vTone; varying vec3 vState;
void main(){ vP = position.xz * 1.7; vTone = tone; vState = vec3(energy, chosen, pulse);
  gl_Position = projectionMatrix * viewMatrix * vec4(a + vec3(vP.x, 0., vP.y), 1.); }`,
      fragmentShader: `uniform vec3 ink, creation; varying vec2 vP; varying vec3 vTone; varying vec3 vState;
float band(float r, float mid, float half_, float px){ return clamp((half_ - abs(r - mid)) / px + .5, 0., 1.); }
void over(inout vec4 c, vec3 top, float k){ c = vec4(mix(c.rgb, top, k + (1. - k) * step(c.a, 0.)), k + c.a * (1. - k)); }
void main(){
  float r = length(vP), px = max(fwidth(r), 1e-4);
  float turn = fract(atan(vP.x, -vP.y) / 6.2831853);
  vec4 c = vec4(vTone, 0.);
  if (vState.x >= 0.) {
    float ring = band(r, .72, .062, px);
    over(c, vec3(1.), band(r, .72, .088, px) * .9);
    float edge = clamp((vState.x - turn) * 6.2831853 * r / px + .5, 0., 1.);
    over(c, mix(vec3(.72, .78, .81), vTone, edge), ring);
  }
  if (vState.y > .5) over(c, ink, band(r, .92, .035, px));
  if (vState.z >= 0.) over(c, creation, band(r, .5 + vState.z * 1.1, .055, px) * (1. - vState.z));
  if (c.a < .004) discard;
  gl_FragColor = c;
#include <colorspace_fragment>
}`,
    }));
    this.halos.mesh.renderOrder = 2;
    this.root.add(this.arcs.mesh, this.ties.mesh, this.halos.mesh);
  }

  draw(created: Arc[], reports: [V3, V3][]): void {
    this.arcs.fill(created.map(({ from, to, faded }) => {
      const gap = Math.hypot(to[0] - from[0], to[2] - from[2]);
      return [...from, ...to, Math.min(3.4, 0.9 + gap * 0.2), faded ? 0.18 : 0.95];
    }));
    this.ties.fill(reports.map(([a, b]) => [...a, ...b]));
  }

  ring(halos: Halo[]): void {
    const c = new Color();
    this.halos.fill(halos.map((h) => {
      c.set(h.color);
      return [...h.at, c.r, c.g, c.b, h.energy, h.chosen ? 1 : 0, h.pulse];
    }));
  }

  dispose(): void {
    for (const b of [this.arcs, this.ties, this.halos]) b.dispose();
  }
}
