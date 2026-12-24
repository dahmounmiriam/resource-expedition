import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type Simulation,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";
import type { Frame } from "./types";

export interface Dot extends SimulationNodeDatum {
  id: string;
  x: number;
  y: number;
  org: string | null;
}

interface Tie extends SimulationLinkDatum<Dot> {
  length: number;
  pull: number;
}

export interface Links {
  /** Who created whom. */
  lineage: [string, string][];
  /** Who answers to whom inside an organization: member to leader, team leader to the parent team's leader. */
  reports: [string, string][];
}

/** The two hierarchies in a frame. They often differ, since agents need not stay with their creator. */
export function links(frame: Frame, visible: Set<string>): Links {
  const teams = new Map(frame.teams.map((t) => [t.id, t]));
  const lineage: [string, string][] = [];
  const reports: [string, string][] = [];
  for (const a of frame.agents) {
    if (!visible.has(a.id)) continue;
    if (a.parent && visible.has(a.parent)) lineage.push([a.parent, a.id]);
    const team = a.team ? teams.get(a.team) : undefined;
    if (!team || !a.alive) continue;
    if (team.leader !== a.id) reports.push([a.id, team.leader]);
    else {
      const above = team.parent ? teams.get(team.parent)?.leader : undefined;
      if (above && above !== a.id) reports.push([a.id, above]);
    }
  }
  return { lineage, reports: reports.filter(([, to]) => visible.has(to)) };
}

const ISLAND_MARGIN = 108;

/** Pushes whole organizations apart, so each keeps its own island. */
function separateOrgs() {
  let dots: Dot[] = [];
  const force = (alpha: number) => {
    const groups = new Map<string, Dot[]>();
    for (const d of dots) {
      const key = d.org ?? `alone:${d.id}`;
      groups.set(key, [...(groups.get(key) ?? []), d]);
    }
    const circles = [...groups.values()].map((members) => {
      const x = members.reduce((s, d) => s + d.x, 0) / members.length;
      const y = members.reduce((s, d) => s + d.y, 0) / members.length;
      return { x, y, r: Math.max(...members.map((d) => Math.hypot(d.x - x, d.y - y))) + ISLAND_MARGIN, members };
    });
    for (let i = 0; i < circles.length; i++)
      for (let j = i + 1; j < circles.length; j++) {
        const [a, b] = [circles[i]!, circles[j]!];
        const dx = b.x - a.x || 0.1;
        const dy = b.y - a.y || 0.1;
        const gap = Math.hypot(dx, dy);
        const overlap = a.r + b.r - gap;
        if (overlap <= 0) continue;
        const push = (overlap / gap) * alpha * 0.35;
        // The smaller island moves more.
        const share = b.members.length / (a.members.length + b.members.length);
        for (const d of a.members) {
          d.vx = (d.vx ?? 0) - dx * push * share;
          d.vy = (d.vy ?? 0) - dy * push * share;
        }
        for (const d of b.members) {
          d.vx = (d.vx ?? 0) + dx * push * (1 - share);
          d.vy = (d.vy ?? 0) + dy * push * (1 - share);
        }
      }
  };
  force.initialize = (nodes: Dot[]) => {
    dots = nodes;
  };
  return force;
}

/** A force layout that keeps its shape between turns: agents drift when they change sides, and children start at their creator. */
export class UniverseLayout {
  dots = new Map<string, Dot>();
  private sim: Simulation<Dot, Tie>;

  constructor() {
    this.sim = forceSimulation<Dot, Tie>([])
      .force("charge", forceManyBody<Dot>().strength(-300).distanceMax(360))
      .force("collide", forceCollide<Dot>(60))
      .force("orgs", separateOrgs())
      .force("x", forceX<Dot>(0).strength(0.018))
      .force("y", forceY<Dot>(0).strength(0.04))
      .stop();
  }

  /** Returns true when the picture has to move. */
  update(frame: Frame, visible: Set<string>): boolean {
    const before = [...this.dots.keys()].join();
    let moved = false;
    const next = new Map<string, Dot>();
    for (const a of frame.agents) {
      if (!visible.has(a.id)) continue;
      const old = this.dots.get(a.id);
      const near = this.dots.get(a.parent ?? "") ?? next.get(a.parent ?? "");
      const angle = next.size * 2.4;
      const dot = old ?? {
        id: a.id,
        org: a.org,
        x: near ? near.x + Math.cos(angle) * 12 : Math.cos(angle) * 60 * Math.sqrt(next.size + 1),
        y: near ? near.y + Math.sin(angle) * 12 : Math.sin(angle) * 60 * Math.sqrt(next.size + 1),
      };
      if (dot.org !== a.org) {
        dot.org = a.org;
        moved = true;
      }
      next.set(a.id, dot);
    }
    this.dots = next;
    const { lineage, reports } = links(frame, visible);
    const ties: Tie[] = reports.map(([from, to]) => {
      const nested = frame.teams.some((t) => t.leader === from && t.active);
      return { source: from, target: to, length: nested ? 150 : 118, pull: nested ? 0.3 : 0.5 };
    });
    ties.push(...lineage.map(([from, to]) => ({ source: from, target: to, length: 230, pull: 0.012 })));
    const shape = ties.map((t) => `${t.source}${t.target}`).join();
    this.sim.nodes([...next.values()]);
    this.sim.force("link", forceLink<Dot, Tie>(ties).id((d) => d.id).distance((t) => t.length).strength((t) => t.pull));
    if (shape !== this.shape || [...next.keys()].join() !== before) moved = true;
    this.shape = shape;
    if (moved) this.sim.alpha(Math.max(this.sim.alpha(), before ? 0.45 : 1));
    return moved;
  }
  private shape = "";

  /** Advances the layout. Returns false once it has settled. */
  tick(steps = 1): boolean {
    this.sim.tick(steps);
    return this.moving;
  }

  get moving(): boolean {
    return this.dots.size > 0 && this.sim.alpha() > 0.03;
  }

  /** Pan and zoom that show every island whole, with its coast and name, in a space of this size. */
  view(width: number, height: number): { x: number; y: number; zoom: number } {
    const dots = [...this.dots.values()];
    if (!dots.length) return { x: width / 2, y: height / 2, zoom: 1 };
    const left = Math.min(...dots.map((d) => d.x)) - 96;
    const right = Math.max(...dots.map((d) => d.x)) + 96;
    const top = Math.min(...dots.map((d) => d.y)) - 100;
    const bottom = Math.max(...dots.map((d) => d.y)) + 92;
    const zoom = Math.max(0.2, Math.min(1.1, width / (right - left), height / (bottom - top)));
    return { x: width / 2 - ((left + right) / 2) * zoom, y: height / 2 - ((top + bottom) / 2) * zoom, zoom };
  }

  settle(): void {
    for (let i = 0; i < 300 && this.tick(); i++);
  }
}

export interface Island {
  org: string;
  /** Segments joining each member to whoever it answers to, so the coastline wraps the whole group. */
  bridges: [Dot, Dot][];
  shore: Dot[];
  /** Agents in teams nested below the organization's own. */
  inner: { team: string; name: string; dots: Dot[]; bridges: [Dot, Dot][] }[];
  label: { x: number; y: number };
}

export function islands(frame: Frame, dots: Map<string, Dot>): Island[] {
  const { reports } = links(frame, new Set(dots.keys()));
  return frame.orgs.flatMap((org) => {
    const members = frame.agents.filter((a) => a.alive && a.org === org.id && dots.has(a.id));
    if (!members.length) return [];
    const ids = new Set(members.map((a) => a.id));
    const own = members.map((a) => dots.get(a.id)!);
    const bridge = (keep: Set<string>) =>
      reports.filter(([a, b]) => keep.has(a) && keep.has(b)).map(([a, b]): [Dot, Dot] => [dots.get(a)!, dots.get(b)!]);
    const inner = frame.teams
      .filter((t) => t.active && t.parent && t.org === org.id)
      .map((t) => {
        const crew = new Set(members.filter((a) => a.team === t.id).map((a) => a.id));
        return { team: t.id, name: t.name, dots: [...crew].map((id) => dots.get(id)!), bridges: bridge(crew) };
      })
      .filter((t) => t.dots.length > 0);
    return [
      {
        org: org.id,
        bridges: bridge(ids),
        shore: own,
        inner,
        label: { x: own.reduce((s, d) => s + d.x, 0) / own.length, y: Math.min(...own.map((d) => d.y)) - 58 },
      },
    ];
  });
}
