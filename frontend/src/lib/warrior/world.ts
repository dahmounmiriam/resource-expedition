import { type DirectionalLight, MathUtils, PerspectiveCamera, Scene, Vector3, type WebGLRenderer } from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Look } from "@/lib/persona";
import type { AgentView, Frame } from "@/lib/types";
import { islands, links, type Dot } from "@/lib/universe";
import { light, makeRenderer } from "./light";
import { Marks, type Halo, type V3 } from "./marks";
import { LAND, ROCK, SANDBAR, Sea, TERRACE, type Spot } from "./sea";
import { Warrior } from "./warrior";

/** Chart units per metre. */
const UNIT = 34;
/** Miniatures stand taller than their ground would suggest. */
const STATURE = 1.5;
const ELEVATION = MathUtils.degToRad(37);
const DETAIL = 0.45;

export interface Picture {
  frame: Frame;
  dots: Map<string, Dot>;
  color: (org: string | null) => string;
  looks: Map<string, Look>;
  selected: string | null;
}
/** Where a label belongs on the screen, in pixels, and how large things are there. */
export type Place = (id: string, x: number, y: number, scale: number, depth: number) => void;

interface Figure {
  warrior: Warrior;
  agent: AgentView;
  spot: Spot;
  y: number;
  color: string;
  /** Seconds since it came ashore or was made; negative for those who were already here. */
  age: number;
  /** Seconds since it left the picture, or null while it is in it. */
  gone: number | null;
  /** The way it faces when it has nowhere to go. */
  home: number;
  walking: number;
}

const RISE = 0.7;
const PULSE = 2.6;
const ease = (t: number) => 1 - (1 - Math.min(1, Math.max(0, t))) ** 3;

/** The Agents view in three dimensions: every agent a warrior, every organization an island. */
export class World {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(28, 1, 0.5, 400);
  private readonly controls: OrbitControls;
  private readonly sun: DirectionalLight;
  private readonly sea = new Sea();
  private readonly marks = new Marks();
  private readonly figures = new Map<string, Figure>();
  private picture: Picture | null = null;
  private size = { width: 0, height: 0 };
  private started = false;
  private seconds = 0;
  private slow = 0;
  /** The camera looks down at a slant, so depth is stretched: enough to keep rows apart, and more when the window is tall. */
  private depth = 0;
  private sharpness = Math.min(2, typeof devicePixelRatio === "number" ? devicePixelRatio : 1);
  /** Set once the viewer moves the camera; it then stays where they put it. */
  moved = false;

  constructor(canvas: HTMLCanvasElement, private readonly place: Place, private readonly still: boolean) {
    this.renderer = makeRenderer(canvas);
    this.sun = light(this.scene, this.renderer);
    this.scene.add(this.sea.root, this.marks.root);
    this.controls = new OrbitControls(this.camera, canvas);
    Object.assign(this.controls, {
      enableDamping: !still, dampingFactor: 0.12, minPolarAngle: 0.12, maxPolarAngle: 1.28, minDistance: 5, maxDistance: 140,
      screenSpacePanning: false, zoomToCursor: true,
    });
    this.controls.addEventListener("start", () => { this.moved = true; });
  }

  private readonly spot = (d: Dot): Spot => ({ x: d.x / UNIT, z: (d.y / UNIT) * (this.depth || 1.5) });

  private stretch(): void {
    const { width, height } = this.size;
    const dots = [...(this.picture?.dots.values() ?? [])];
    if (!dots.length || !width) return;
    const reach = (get: (d: Dot) => number) => (Math.max(...dots.map(get)) - Math.min(...dots.map(get))) / UNIT;
    const room = ((reach((d) => d.x) + 4.5) * height) / width - 5;
    const goal = MathUtils.clamp(room / Math.max(0.1, reach((d) => d.y) * Math.sin(ELEVATION)), 1.5, 2.1);
    // Eased, because the islands move with it.
    this.depth = this.depth && this.started ? this.depth + (goal - this.depth) * 0.06 : goal;
  }

  onChange(listener: () => void): void {
    this.controls.addEventListener("change", listener);
  }

  resize(width: number, height: number): void {
    if (!width || !height) return;
    this.size = { width, height };
    this.renderer.setPixelRatio(this.sharpness);
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    if (!this.moved) this.aim(1);
  }

  /** Takes in a new turn. Figures appear, leave, change colours and change what they are doing. */
  show(picture: Picture): void {
    this.picture = picture;
    const { frame, dots } = picture;
    for (const agent of frame.agents) {
      const figure = this.figures.get(agent.id);
      if (!figure) continue;
      if (dots.has(agent.id)) {
        figure.gone = null;
        this.dress(figure, agent);
      }
    }
    for (const [id, figure] of this.figures) if (!dots.has(id)) figure.gone ??= 0;
    this.arrange();
  }

  private dress(figure: Figure, agent: AgentView): void {
    const { frame, color } = this.picture!;
    figure.agent = agent;
    figure.color = color(agent.org);
    figure.warrior.dress(figure.color, agent.alive && frame.teams.some((t) => t.active && t.leader === agent.id));
    figure.warrior.act(agent.action, agent.alive);
  }

  /** Sculpts missing figures, a few at a time so the page never stalls. Returns true when none are missing. */
  private recruit(limit: number): boolean {
    const p = this.picture;
    if (!p) return true;
    let made = 0;
    for (const agent of p.frame.agents) {
      const look = p.looks.get(agent.id);
      if (!look || !p.dots.has(agent.id) || this.figures.has(agent.id)) continue;
      if (made === limit) return false;
      made++;
      const warrior = new Warrior(look, DETAIL);
      this.scene.add(warrior.root);
      const born = this.started && agent.alive && agent.gen > 0 && p.frame.turn - agent.born <= 1;
      const figure: Figure = {
        warrior, agent, spot: this.spot(p.dots.get(agent.id)!), y: 0, color: "#000000", age: born ? 0 : this.started ? PULSE : -1, gone: null,
        home: ((look.seed % 100) / 100 - 0.5) * 0.9, walking: 0,
      };
      warrior.root.rotation.y = figure.home;
      this.figures.set(agent.id, figure);
      this.dress(figure, agent);
      warrior.update(0, agent.energy);
    }
    if (made) this.arrange();
    return true;
  }

  /** Puts the ground, the links and the shadows where the layout now has everyone. */
  arrange(): void {
    const p = this.picture;
    if (!p) return;
    this.stretch();
    const { frame, dots } = p;
    const isles = islands(frame, dots);
    const pair = ([a, b]: [Dot, Dot]): [Spot, Spot] => [this.spot(a), this.spot(b)];
    const height = new Map<string, number>();
    const [sandbars, rocks]: [Spot[], Spot[]] = [[], []];
    for (const isle of isles) {
      for (const d of isle.shore) height.set(d.id, LAND);
      for (const team of isle.inner) for (const d of team.dots) height.set(d.id, TERRACE);
    }
    for (const a of frame.agents) {
      const d = dots.get(a.id);
      if (!d || height.has(a.id)) continue;
      height.set(a.id, a.alive ? SANDBAR : ROCK);
      (a.alive ? sandbars : rocks).push(this.spot(d));
    }
    const at = new Map(isles.map((i) => [i.org, i]));
    this.sea.draw({
      shore: isles.flatMap((i) => i.shore.map(this.spot)),
      bridges: isles.flatMap((i) => i.bridges.map(pair)),
      inner: isles.flatMap((i) => i.inner.flatMap((t) => t.dots.map(this.spot))),
      innerBridges: isles.flatMap((i) => i.inner.flatMap((t) => t.bridges.map(pair))),
      sandbars, rocks,
      alliances: frame.alliances.flatMap(([a, b]) => {
        const [from, to] = [at.get(a), at.get(b)];
        if (!from || !to) return [];
        const pairs = from.shore.flatMap((x) => to.shore.map((y) => pair([x, y])));
        const gap = ([x, y]: [Spot, Spot]) => Math.hypot(x.x - y.x, x.z - y.z);
        return [pairs.reduce((best, next) => (gap(next) < gap(best) ? next : best))];
      }),
    });

    const { lineage, reports } = links(frame, new Set(dots.keys()));
    const point = (id: string, lift: number, toward?: string, back = 0): V3 => {
      const s = this.spot(dots.get(id)!);
      const y = (height.get(id) ?? 0) + lift;
      if (!toward) return [s.x, y, s.z];
      const t = this.spot(dots.get(toward)!);
      const gap = Math.hypot(t.x - s.x, t.z - s.z) || 1;
      return [s.x + ((t.x - s.x) / gap) * back, y, s.z + ((t.z - s.z) / gap) * back];
    };
    this.marks.draw(
      lineage.map(([a, b]) => ({ from: point(a, 0.02, b, 0.6), to: point(b, 0.05, a, 0.74), faded: p.selected !== null && a !== p.selected && b !== p.selected })),
      reports.map(([a, b]) => {
        const y = Math.max(height.get(a) ?? 0, height.get(b) ?? 0) + 0.02;
        const flat = ([x, , z]: V3): V3 => [x, y, z];
        return [flat(point(a, 0, b, 0.76)), flat(point(b, 0, a, 0.76))];
      }),
    );

    let [far, count] = [0, 0];
    const middle = new Vector3();
    for (const [id, d] of dots) {
      const s = this.spot(d);
      middle.add(new Vector3(s.x, 0, s.z));
      count++;
      const figure = this.figures.get(id);
      if (figure) figure.y = height.get(id) ?? 0;
    }
    middle.divideScalar(count || 1);
    for (const d of dots.values()) {
      const s = this.spot(d);
      far = Math.max(far, Math.hypot(s.x - middle.x, s.z - middle.z));
    }
    // The sun's shadow map covers exactly the inhabited water, so shadows stay sharp.
    const reach = Math.max(6, far + 3.5);
    const c = this.sun.shadow.camera;
    if (Math.abs(c.right - reach) > 0.4) {
      [c.left, c.right, c.top, c.bottom, c.near, c.far] = [-reach, reach, reach, -reach, 1, reach * 4 + 20];
      c.updateProjectionMatrix();
    }
    this.sun.target.position.copy(middle);
    this.sun.position.copy(middle).add(new Vector3(-0.42, 0.74, 0.52).multiplyScalar(reach * 2 + 8));
  }

  /** The camera position that shows every figure and label. */
  private aim(share: number): boolean {
    const p = this.picture;
    const { width, height } = this.size;
    if (!p?.dots.size || !width || !height) return true;
    const [back, up] = [new Vector3(0, Math.sin(ELEVATION), Math.cos(ELEVATION)), new Vector3(0, Math.cos(ELEVATION), -Math.sin(ELEVATION))];
    const ty = Math.tan(MathUtils.degToRad(this.camera.fov / 2));
    const tx = ty * this.camera.aspect;
    let [l, r, b, t] = [Infinity, -Infinity, Infinity, -Infinity];
    const q = new Vector3();
    for (const d of p.dots.values()) {
      const s = this.spot(d);
      for (const [dx, y, dz] of [[-2.1, 0, 2.4], [2.1, 0, 2.4], [-1.9, 4.1, 0], [1.9, 4.1, 0]] as const) {
        q.set(s.x + dx, y, s.z + dz);
        const [x, v, z] = [q.x, q.dot(up), q.dot(back)];
        l = Math.min(l, x - z * tx);
        r = Math.max(r, x + z * tx);
        b = Math.min(b, v - z * ty);
        t = Math.max(t, v + z * ty);
      }
    }
    const distance = Math.max(9, (r - l) / (2 * tx), (t - b) / (2 * ty));
    const cx = (l + r) / 2;
    const cv = (b + t) / 2;
    const target = new Vector3(cx, 0, 0).addScaledVector(up, cv);
    // Slide along the view until the target lies on the ground.
    target.addScaledVector(back, -target.y / back.y);
    const goal = new Vector3(cx, 0, 0).addScaledVector(up, cv).addScaledVector(back, distance);
    const near = goal.distanceTo(this.camera.position) < 0.02 && target.distanceTo(this.controls.target) < 0.02;
    const part = near ? 1 : share;
    this.camera.position.lerp(goal, part);
    this.controls.target.lerp(target, part);
    this.controls.update();
    return near;
  }

  fit(): void {
    this.moved = false;
    if (this.still) {
      this.aim(1);
      this.render();
    }
  }

  /** Brings the figures, then draws them once. For viewers who asked for less motion. */
  freeze(): void {
    while (!this.recruit(100));
    for (const [id, f] of this.figures) if (f.gone !== null) this.remove(id, f);
    this.started = true;
    if (!this.moved) this.aim(1);
    this.advance(0);
    this.render();
  }

  /** One step of the clock. */
  tick(seconds: number): void {
    const complete = this.recruit(this.started ? 2 : 3);
    if (complete && this.figures.size) this.started = true;
    this.seconds += seconds;
    if (!this.moved) this.aim(this.started ? 1 - Math.exp(-seconds * 5) : 1);
    else this.controls.update();
    this.sea.bob(this.seconds);
    this.advance(seconds);
    const before = performance.now();
    this.render();
    this.ease(seconds, performance.now() - before);
  }

  /** Lowers the sharpness when the computer cannot keep up, and gives up shadows after that. */
  private ease(seconds: number, spent: number): void {
    this.slow = seconds > 0.034 || spent > 24 ? this.slow + 1 : Math.max(0, this.slow - 0.5);
    if (this.slow < 45) return;
    this.slow = 0;
    if (this.sharpness <= 0.75) {
      this.sun.castShadow = false;
      return;
    }
    this.sharpness = Math.max(0.75, this.sharpness * 0.8);
    this.resize(this.size.width, this.size.height);
  }

  private advance(seconds: number): void {
    const p = this.picture;
    if (!p) return;
    const halos: Halo[] = [];
    for (const [id, f] of this.figures) {
      const root = f.warrior.root;
      const dot = p.dots.get(id);
      if (f.gone !== null) {
        f.gone += seconds;
        root.position.y = f.y - f.gone * 2.6;
        if (f.gone > 0.9) this.remove(id, f);
        continue;
      }
      if (!dot) continue;
      const goal = this.spot(dot);
      const [dx, dz] = [goal.x - f.spot.x, goal.z - f.spot.z];
      const pace = seconds > 0 ? Math.hypot(dx, dz) / seconds : 0;
      f.spot = goal;
      f.walking = pace > 0.35 && this.started ? 0.25 : Math.max(0, f.walking - seconds);
      const walks = f.walking > 0 && f.agent.alive;
      const facing = walks && pace > 0.35 ? Math.atan2(dx, dz) : walks ? root.rotation.y : f.home;
      const turn = MathUtils.euclideanModulo(facing - root.rotation.y + Math.PI, Math.PI * 2) - Math.PI;
      root.rotation.y += turn * (seconds ? 1 - Math.exp(-seconds * 7) : 1);
      if (f.age >= 0) f.age += seconds;
      const grown = f.age < 0 || f.age > RISE ? 1 : 0.15 + 0.85 * ease(f.age / RISE);
      root.scale.setScalar(f.warrior.look.height * STATURE * grown);
      root.position.set(f.spot.x, f.y, f.spot.z);
      f.warrior.update(seconds, f.agent.energy, walks);
      const hungry = f.agent.energy < 20;
      halos.push({
        at: [f.spot.x, f.y + 0.015, f.spot.z], color: hungry ? "#b42a2b" : f.color, energy: f.agent.alive ? Math.min(1, f.agent.energy / 100) : -1,
        chosen: id === p.selected, pulse: f.age >= 0 && f.age < PULSE ? (f.age / (PULSE / 2)) % 1 : -1,
      });
    }
    this.marks.ring(halos);
  }

  private remove(id: string, f: Figure): void {
    f.warrior.dispose();
    this.figures.delete(id);
  }

  render(): void {
    this.renderer.render(this.scene, this.camera);
    const p = this.picture;
    if (!p) return;
    const v = new Vector3();
    const { width, height } = this.size;
    const focal = height / 2 / Math.tan(MathUtils.degToRad(this.camera.fov / 2));
    const screen = (x: number, y: number, z: number): [number, number, number] => {
      v.set(x, y, z).applyMatrix4(this.camera.matrixWorldInverse);
      const depth = -v.z;
      v.applyMatrix4(this.camera.projectionMatrix);
      return [((v.x + 1) / 2) * width, ((1 - v.y) / 2) * height, depth];
    };
    for (const [id, d] of p.dots) {
      const s = this.spot(d);
      const ground = this.figures.get(id)?.y ?? LAND;
      const [x, y, depth] = screen(s.x, ground, s.z);
      const perMetre = focal / Math.max(0.1, depth);
      // Just past the energy ring, on the side facing the viewer.
      const tilt = Math.abs(this.camera.getWorldDirection(v).y);
      this.place(id, x, y + perMetre * 0.8 * tilt, perMetre, depth);
    }
    for (const isle of islands(p.frame, p.dots)) {
      const top = isle.shore.reduce((best, d) => (d.y < best.y ? d : best));
      const s = this.spot(top);
      const leads = p.frame.teams.some((t) => t.active && t.leader === top.id);
      const [x, y, depth] = screen(isle.label.x / UNIT, LAND + (leads && Math.abs(isle.label.x - top.x) < 60 ? 4.1 : 3.1), s.z);
      this.place(`org:${isle.org}`, x, y, focal / Math.max(0.1, depth), depth);
    }
  }

  /** Who stands under a point of the canvas. The nearest figure wins. */
  pick(px: number, py: number): string | null {
    const v = new Vector3();
    const { width, height } = this.size;
    const focal = height / 2 / Math.tan(MathUtils.degToRad(this.camera.fov / 2));
    let best: { id: string; depth: number } | null = null;
    for (const [id, f] of this.figures) {
      if (f.gone !== null) continue;
      const tall = f.warrior.look.height * STATURE * 1.95;
      const ends = [0, tall].map((h) => {
        v.set(f.spot.x, f.y + h, f.spot.z).applyMatrix4(this.camera.matrixWorldInverse);
        const depth = -v.z;
        v.applyMatrix4(this.camera.projectionMatrix);
        return { x: ((v.x + 1) / 2) * width, y: ((1 - v.y) / 2) * height, depth };
      });
      const [feet, crown] = [ends[0]!, ends[1]!];
      const reach = Math.max(12, (focal / feet.depth) * 0.55);
      const t = Math.min(1, Math.max(0, (feet.y - py) / (feet.y - crown.y || 1)));
      const gap = Math.hypot(px - (feet.x + (crown.x - feet.x) * t), py - (feet.y + (crown.y - feet.y) * t));
      if (gap < reach && (!best || feet.depth < best.depth)) best = { id, depth: feet.depth };
    }
    return best?.id ?? null;
  }

  get stats() {
    const { calls, triangles } = this.renderer.info.render;
    return { calls, triangles, figures: this.figures.size, sharpness: this.sharpness };
  }

  dispose(): void {
    for (const [id, f] of this.figures) this.remove(id, f);
    this.controls.dispose();
    this.sea.dispose();
    this.marks.dispose();
    this.scene.environment?.dispose();
    this.sun.dispose();
    this.renderer.dispose();
  }
}
