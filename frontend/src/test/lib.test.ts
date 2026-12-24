import { describe, expect, it } from "vitest";
import { groupByTurn, TOPICS, type Topic } from "../lib/feed";
import { emptyView, reduce } from "../lib/game";
import { ORG_COLORS, OrgPalette } from "../lib/colors";
import { describe as explain, lookOf, moveOf, type Traits } from "../lib/persona";
import { asOf } from "../lib/profile";
import { pick } from "../lib/recording";
import { limits, patchOf } from "../lib/rules";
import { smooth } from "../lib/series";
import { outline, surveyed } from "../lib/terrain";
import type { AgentDetail, AgentView, Frame, GameEvent, LiveMessage, TeamView, TurnStats } from "../lib/types";
import { islands, links, UniverseLayout } from "../lib/universe";
import { sculptWarrior } from "../lib/warrior/body";

const agent = (id: string, more: Partial<AgentView> = {}): AgentView => ({
  id, name: id, role: "r", gen: 0, parent: null, team: null, org: null, state: "active", alive: true, energy: 80, x: 0, y: 0,
  score: 0, rate: 0, action: "", thought: "", born: 0, ended: null, created: 0, ...more,
});
const team = (id: string, leader: string, more: Partial<TeamView> = {}): TeamView => ({
  id, name: id, leader, members: 1, parent: null, org: id, active: true, score: 0, rate: 0, created: 0, done: 0, failed: 0,
  objective: null, ...more,
});
const frame = (more: Partial<Frame>): Frame => ({
  turn: 1, status: "running", outcome: null, winners: [], progress: 0, agents: [], teams: [], orgs: [], alliances: [],
  stage: { index: 0, count: 1, name: "", description: "", level: 1, stock: {} }, settlements: [], nodes: [], sites: [],
  threats: [], effects: [], fog: "0", stats: null, ...more,
});
const org = (id: string) => ({ id, size: 1, ready: 0, allies: [] });
const event = (seq: number, turn: number, type = "task"): GameEvent => ({
  seq, turn, type, text: `e${seq}`, actor: null, target: null, team: null, data: {},
});
const status = { id: "g", status: "running", turn: 1, speed: 1, outcome: null, turn_ms: 1, error: null } as const;
const all = new Set<Topic>(TOPICS.map((t) => t.key));

/** a leads team t1 with b; b created c, and c leads t2, nested under t1, with d. e is alone. */
const nested = frame({
  agents: [
    agent("a", { team: "t1", org: "t1" }),
    agent("b", { team: "t1", org: "t1", parent: "a", gen: 1 }),
    agent("c", { team: "t2", org: "t1", parent: "b", gen: 2 }),
    agent("d", { team: "t2", org: "t1", parent: "c", gen: 3 }),
    agent("e"),
  ],
  teams: [team("t1", "a"), team("t2", "c", { parent: "t1", org: "t1" })],
  orgs: [{ id: "t1", size: 4, ready: 0, allies: [] }],
});
const everyone = new Set(["a", "b", "c", "d", "e"]);

describe("live state", () => {
  it("ignores events and statistics it already has", () => {
    const turn = (n: number, events: GameEvent[]): LiveMessage => ({
      type: "turn", status: { ...status, turn: n }, events,
      frame: frame({ turn: n, stats: { turn: n } as Frame["stats"] }),
    });
    let view = reduce(emptyView, turn(1, [event(1, 1), event(2, 1)]));
    view = reduce(view, turn(1, [event(2, 1), event(3, 1)]));
    view = reduce(view, turn(2, [event(4, 2)]));
    expect(view.events.map((e) => e.seq)).toEqual([1, 2, 3, 4]);
    expect(view.history.map((h) => h.turn)).toEqual([1, 2]);
  });
});

describe("feed", () => {
  it("groups by turn, newest first, and sets routine decisions aside", () => {
    const groups = groupByTurn([event(1, 1), event(2, 2, "decision"), event(3, 2), event(4, 2)], all, 50);
    expect(groups.map((g) => g.turn)).toEqual([2, 1]);
    expect(groups[0]!.events.map((e) => e.seq)).toEqual([3, 4]);
    expect(groups[0]!.decisions).toHaveLength(1);
  });
  it("lists decisions in full when they are all that is asked for", () => {
    const [only] = groupByTurn([event(1, 1, "decision"), event(2, 1)], new Set<Topic>(["decisions"]), 50);
    expect(only!.events.map((e) => e.seq)).toEqual([1]);
  });
});

describe("hierarchies", () => {
  it("separates who created whom from who answers to whom", () => {
    expect(links(nested, everyone)).toEqual({
      lineage: [["a", "b"], ["b", "c"], ["c", "d"]],
      reports: [["b", "a"], ["c", "a"], ["d", "c"]],
    });
  });
  it("draws one island per organization, with nested teams inside", () => {
    const layout = new UniverseLayout();
    layout.update(nested, everyone);
    layout.settle();
    const [island, ...rest] = islands(nested, layout.dots);
    expect(rest).toEqual([]);
    expect(island!.shore.map((d) => d.id)).toEqual(["a", "b", "c", "d"]);
    expect(island!.inner.map((t) => [t.team, t.dots.length])).toEqual([["t2", 2]]);
  });
  it("keeps agents apart, and still when nothing changed", () => {
    const layout = new UniverseLayout();
    layout.update(nested, everyone);
    layout.settle();
    const dots = [...layout.dots.values()];
    for (const p of dots) for (const q of dots) if (p !== q) expect(Math.hypot(p.x - q.x, p.y - q.y)).toBeGreaterThan(60);
    expect(layout.update({ ...nested, turn: 2 }, everyone)).toBe(false);
  });
  it("starts a newcomer beside its creator", () => {
    const layout = new UniverseLayout();
    layout.update(nested, everyone);
    layout.settle();
    const d = layout.dots.get("d")!;
    const from = { x: d.x, y: d.y };
    const grown = { ...nested, agents: [...nested.agents, agent("f", { parent: "d", gen: 4, team: "t2", org: "t1" })] };
    expect(layout.update(grown, new Set([...everyone, "f"]))).toBe(true);
    const f = layout.dots.get("f")!;
    expect(Math.hypot(f.x - from.x, f.y - from.y)).toBeLessThan(20);
  });
});

describe("colours", () => {
  it("stay with an organization when others come and go", () => {
    const palette = new OrgPalette();
    palette.update(frame({ orgs: [org("t1"), org("t2")] }));
    const second = palette.color("t2");
    palette.update(frame({ orgs: [org("t2"), org("t3")] }));
    expect(palette.color("t2")).toBe(second);
    expect(palette.color("t3")).toBe(ORG_COLORS[2]);
  });
  it("reuses a colour only when none is unused, and never twice in one frame", () => {
    const palette = new OrgPalette();
    palette.update(frame({ orgs: ["a", "b", "c", "d", "e", "f"].map(org) }));
    palette.update(frame({ orgs: ["b", "c", "d", "e", "f", "g"].map(org) }));
    expect(palette.color("g")).toBe(ORG_COLORS[0]);
    palette.update(frame({ orgs: ["a", "g"].map(org) }));
    expect(palette.color("a")).not.toBe(palette.color("g"));
  });
});

describe("charts", () => {
  it("leaves a gap where nobody was alone instead of showing zero", () => {
    const turns = [2, null, null, null, 0].map((solo_rate) => ({ solo_rate })) as TurnStats[];
    expect(smooth(turns, (s) => s.solo_rate, 2)).toEqual([2, 2, null, null, 0]);
  });
});

describe("view", () => {
  it("keeps every agent in sight, whatever the shape of the space", () => {
    const layout = new UniverseLayout();
    const crowd = Array.from({ length: 24 }, (_, i) => agent(`a${i}`, { org: `o${i % 5}` }));
    layout.update(frame({ agents: crowd }), new Set(crowd.map((a) => a.id)));
    layout.settle();
    for (const [width, height] of [[900, 600], [360, 700]] as const) {
      const { x, y, zoom } = layout.view(width, height);
      for (const dot of layout.dots.values()) {
        expect(dot.x * zoom + x).toBeGreaterThan(0);
        expect(dot.x * zoom + x).toBeLessThan(width);
        expect(dot.y * zoom + y).toBeGreaterThan(0);
        expect(dot.y * zoom + y).toBeLessThan(height);
      }
    }
  });
});

describe("map", () => {
  it("reads the survey mask the server writes", () => {
    // Tiles (0,0), (3,0) and (1,1) of a 4 by 2 map: bits 0, 3 and 5.
    const mask = (0b00101001).toString(16);
    expect(surveyed(mask, 4, 2)).toEqual([true, false, false, true, false, true, false, false]);
  });
  it("outlines a region without inner edges", () => {
    expect(outline(3, 1, 10, (x) => x < 2).match(/M/g)).toHaveLength(6);
  });
});

describe("rules form", () => {
  it("sends only what changed", () => {
    const base = { spawning: { max_depth: 5, max_agents: 36 }, max_turns: 180 };
    expect(patchOf(base, { "spawning.max_depth": 2, "spawning.max_agents": 36, max_turns: 90 })).toEqual({
      spawning: { max_depth: 2 }, max_turns: 90,
    });
  });
  it("takes its ranges from the server's schema", () => {
    const schema = {
      properties: { spawning: { $ref: "#/$defs/SpawnRules" } },
      $defs: { SpawnRules: { properties: { max_depth: { minimum: 0, maximum: 12 } } } },
    };
    expect(limits(schema, "spawning.max_depth")).toEqual({ min: 0, max: 12 });
  });
});

describe("warriors", () => {
  const traits = (best: string, more: Partial<Traits> = {}): Traits => ({
    skills: { [best]: 0.9, trivia: 0.1 }, tools: [], personality: { ambition: 0.5, sociability: 0.5, loyalty: 0.5, caution: 0.5 }, ...more,
  });
  const nature = (more: Record<string, number>) => ({ personality: { ambition: 0.5, sociability: 0.5, loyalty: 0.5, caution: 0.5, ...more } });

  it("gives an agent the same looks every time, and its neighbour others", () => {
    expect(lookOf("g/a1", traits("combat"))).toEqual(lookOf("g/a1", traits("combat")));
    expect(lookOf("g/a1", traits("combat")).seed).not.toBe(lookOf("g/a2", traits("combat")).seed);
  });
  it("dresses each best skill differently", () => {
    const skills = ["combat", "scouting", "gathering", "building", "strategy", "diplomacy"];
    expect(new Set(skills.map((s) => lookOf("k", traits(s)).calling)).size).toBe(6);
  });
  it("shows every tool the agent carries", () => {
    const look = lookOf("k", traits("gathering", { tools: ["axe", "pickaxe", "satchel", "compass", "seal"] }));
    expect([look.weapon, look.spare].sort()).toEqual(["axe", "pick"]);
    expect([look.satchel, look.compass, look.seal]).toEqual([true, true, true]);
    const bare = lookOf("k", traits("gathering"));
    expect([bare.spare, bare.satchel, bare.compass, bare.seal]).toEqual([null, false, false, false]);
  });
  it("lets character show", () => {
    expect(lookOf("k", traits("combat", nature({ caution: 0.95 }))).shield).toBe("kite");
    expect(lookOf("k", traits("combat", nature({ caution: 0.05 }))).shield).toBe("none");
    expect(lookOf("k", traits("combat", nature({ sociability: 0.05 }))).faceShown).toBe(false);
    expect(lookOf("k", traits("combat", nature({ ambition: 0.95 }))).gilded).toBe(true);
    expect(explain(lookOf("k", traits("combat", nature({ ambition: 0.95 })))).reasons.join(" ")).toContain("ambitious");
  });
  it("moves the way the engine says it acted", () => {
    expect(["move: moved to (9, 10)", "gather: gathered 3 wood", "raid: took 11.4 wood", "rest: rested", ""].map((a) => moveOf(a, true)))
      .toEqual(["march", "chop", "strike", "rest", "idle"]);
    expect(moveOf("raid: took 11.4 wood", false)).toBe("rest");
  });
  it("sculpts a sound body for every calling, lighter from afar", () => {
    for (const skill of ["combat", "scouting", "gathering", "building", "strategy", "diplomacy"]) {
      const look = lookOf(skill, traits(skill, { tools: ["compass", "satchel"] }));
      const [near, far] = [sculptWarrior(look), sculptWarrior(look, 0.45)];
      const points = near.getAttribute("position");
      expect(points.array.every(Number.isFinite) && near.getAttribute("normal").array.every(Number.isFinite)).toBe(true);
      expect(Math.max(...near.index!.array.slice(0, 5000))).toBeLessThan(points.count);
      const shares = near.getAttribute("skinWeight");
      for (let i = 0; i < shares.count; i += 97) expect(shares.getX(i) + shares.getY(i) + shares.getZ(i) + shares.getW(i)).toBeCloseTo(1, 2);
      expect(far.getAttribute("position").count).toBeLessThan(points.count / 2.5);
    }
  });
});

describe("looking back", () => {
  it("answers event queries the way the server does", () => {
    const log = [event(1, 1), event(2, 2, "stage"), { ...event(3, 3), actor: "a1" }, { ...event(4, 9), target: "a1" }];
    const seqs = (query: Record<string, string | number>) => pick(log, query).map((e) => e.seq);
    expect(seqs({ turn_to: 3, limit: 2 })).toEqual([2, 3]);
    expect(seqs({ types: "stage" })).toEqual([2]);
    expect(seqs({ agent: "a1" })).toEqual([3, 4]);
    expect(seqs({ agent: "a1", turn_to: 3 })).toEqual([3]);
  });
  it("shows a profile as it was, without children who came later", () => {
    const person = (id: string) => ({ id, name: id, role: "digger", alive: false });
    const now = {
      id: "a1", role: "captain", state: "ended", alive: false, ended_turn: 90, children: [person("a2"), person("a3")],
      memory: { episodes: [{ turn: 80 }, { turn: 3 }] }, skills: { combat: 1 },
    } as unknown as AgentDetail;
    const past = frame({ turn: 5, agents: [agent("a1", { team: "t1", role: "scout" }), agent("a2")], teams: [team("t1", "a1")] });
    const then = asOf(now, past.agents[0]!, past);
    expect(then).toMatchObject({ role: "scout", alive: true, ended_turn: null, team: { name: "t1", leads: true }, skills: { combat: 1 } });
    expect(then.children).toEqual([{ id: "a2", name: "a2", role: "r", alive: true }]);
    expect(then.memory.episodes).toHaveLength(1);
  });
});
