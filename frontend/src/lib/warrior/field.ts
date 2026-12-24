import { type DirectionalLight, Mesh, OrthographicCamera, PlaneGeometry, Scene, ShadowMaterial, type WebGLRenderer } from "three";
import type { Look } from "@/lib/persona";
import type { AgentView } from "@/lib/types";
import { light, makeRenderer } from "./light";
import { Warrior } from "./warrior";

/** Chart units per metre: a warrior is a little taller than a tile. */
const UNIT = 27;
const SLANT = (42 * Math.PI) / 180;
/** Seconds to walk to the next tile. */
const WALK = 0.7;

interface Marcher {
  warrior: Warrior;
  agent: AgentView;
  x: number;
  y: number;
  from: [number, number];
  to: [number, number];
  since: number;
}
export interface Post {
  agent: AgentView;
  x: number;
  y: number;
  color: string;
  leads: boolean;
}

/** Warriors standing on the flat map. The camera has no perspective, so a point of the map and its warrior always line up. */
export class Field {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new OrthographicCamera(-1, 1, 1, -1, 0.1, 400);
  private readonly people = new Map<string, Marcher>();
  private readonly sun: DirectionalLight;
  private readonly free: () => void;
  private posts: Post[] = [];
  private looks = new Map<string, Look>();

  constructor(canvas: HTMLCanvasElement, private readonly still: boolean) {
    this.renderer = makeRenderer(canvas);
    const sun = (this.sun = light(this.scene, this.renderer));
    const ground = new Mesh(new PlaneGeometry(300, 300).rotateX(-Math.PI / 2), new ShadowMaterial({ color: "#16283c", opacity: 0.2 }));
    ground.receiveShadow = true;
    this.scene.add(ground);
    const c = sun.shadow.camera;
    [c.left, c.right, c.top, c.bottom, c.near, c.far] = [-26, 26, 26, -26, 1, 120];
    this.free = () => {
      ground.geometry.dispose();
      ground.material.dispose();
      sun.dispose();
    };
  }

  /** `box` is the part of the map, in chart units, that the canvas covers. */
  frame(width: number, height: number, box: { x: number; y: number; w: number; h: number }): void {
    this.renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
    this.renderer.setSize(width, height, false);
    const [cx, cy] = [(box.x + box.w / 2) / UNIT, (box.y + box.h / 2) / UNIT];
    Object.assign(this.camera, { left: -box.w / 2 / UNIT, right: box.w / 2 / UNIT, top: box.h / 2 / UNIT, bottom: -box.h / 2 / UNIT });
    this.camera.updateProjectionMatrix();
    const z = cy / Math.sin(SLANT);
    this.camera.position.set(cx, Math.sin(SLANT) * 120, z + Math.cos(SLANT) * 120);
    this.camera.lookAt(cx, 0, z);
    this.sun.target.position.set(cx, 0, z);
    this.sun.position.set(cx - 18, 34, z + 24);
  }

  show(posts: Post[], looks: Map<string, Look>): void {
    this.posts = posts;
    this.looks = looks;
    const here = new Set(posts.map((p) => p.agent.id));
    for (const [id, m] of this.people) if (!here.has(id)) {
      m.warrior.dispose();
      this.people.delete(id);
    }
    for (const post of posts) {
      const m = this.people.get(post.agent.id);
      if (!m) continue;
      this.brief(m, post);
      if (m.to[0] !== post.x || m.to[1] !== post.y) Object.assign(m, { from: [m.x, m.y], to: [post.x, post.y], since: 0 });
    }
  }

  private brief(m: Marcher, post: Post): void {
    m.agent = post.agent;
    m.warrior.dress(post.color, post.leads);
    m.warrior.act(post.agent.action, post.agent.alive);
  }

  tick(seconds: number): void {
    let made = 0;
    for (const post of this.posts) {
      const look = this.looks.get(post.agent.id);
      if (!look || this.people.has(post.agent.id) || (made === 2 && !this.still)) continue;
      made++;
      const m: Marcher = { warrior: new Warrior(look, 0.36), agent: post.agent, x: post.x, y: post.y, from: [post.x, post.y], to: [post.x, post.y], since: WALK };
      m.warrior.root.rotation.y = ((look.seed % 100) / 100 - 0.5) * 0.9;
      this.scene.add(m.warrior.root);
      this.people.set(post.agent.id, m);
      this.brief(m, post);
    }
    for (const m of this.people.values()) {
      m.since += this.still ? WALK : seconds;
      const t = Math.min(1, m.since / WALK);
      [m.x, m.y] = [m.from[0] + (m.to[0] - m.from[0]) * t, m.from[1] + (m.to[1] - m.from[1]) * t];
      const root = m.warrior.root;
      root.position.set(m.x / UNIT, 0, m.y / UNIT / Math.sin(SLANT));
      if (t < 1) {
        const facing = Math.atan2(m.to[0] - m.from[0], (m.to[1] - m.from[1]) / Math.sin(SLANT));
        const turn = ((facing - root.rotation.y + Math.PI * 5) % (Math.PI * 2)) - Math.PI;
        root.rotation.y += turn * (1 - Math.exp(-seconds * 12));
      }
      m.warrior.update(seconds, m.agent.energy, t < 1);
    }
    this.renderer.render(this.scene, this.camera);
  }

  dispose(): void {
    for (const m of this.people.values()) m.warrior.dispose();
    this.people.clear();
    this.free();
    this.scene.environment?.dispose();
    this.renderer.dispose();
  }
}
