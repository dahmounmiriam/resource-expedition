/** Shapes sent by the server. See backend/expedition/api/views.py. */

export type Stock = Partial<Record<Resource, number>>;
export type Resource = "food" | "wood" | "ore" | "crystal";
export const RESOURCES: Resource[] = ["food", "wood", "ore", "crystal"];

export interface AgentView {
  id: string;
  name: string;
  role: string;
  /** Recursion depth: 0 for founders, one more than the creator for everyone else. */
  gen: number;
  parent: string | null;
  team: string | null;
  org: string | null;
  state: string;
  alive: boolean;
  energy: number;
  x: number;
  y: number;
  score: number;
  rate: number;
  action: string;
  thought: string;
  born: number;
  ended: number | null;
  created: number;
}

export interface TeamView {
  id: string;
  name: string;
  leader: string;
  members: number;
  parent: string | null;
  org: string | null;
  active: boolean;
  score: number;
  rate: number;
  created: number;
  done: number;
  failed: number;
  objective: { title: string; progress: number; goal: number; status: string } | null;
}

export interface OrgView {
  id: string;
  size: number;
  ready: number;
  allies: string[];
}

export interface Settlement {
  id: string;
  name: string;
  x: number;
  y: number;
  team: string | null;
  level: number;
  work: number;
  stock: Stock;
}

export interface TurnStats {
  turn: number;
  alive: number;
  created: number;
  ended: number;
  teams: number;
  organizations: number;
  alliances: number;
  max_depth: number;
  complexity: number;
  stock: Stock;
  gathered: number;
  consumed: number;
  tasks_open: number;
  tasks_completed: number;
  tasks_closed: number;
  objectives_completed: number;
  objectives_total: number;
  messages: number;
  /** Null on a turn when nobody was in a team, or nobody was alone. */
  team_rate: number | null;
  solo_rate: number | null;
  objective_progress: number;
  llm_calls: number;
  llm_tokens: number;
}

export interface Frame {
  turn: number;
  status: string;
  outcome: string | null;
  winners: string[];
  stage: { index: number; count: number; name: string; description: string; level: number; stock: Stock };
  progress: number;
  agents: AgentView[];
  teams: TeamView[];
  orgs: OrgView[];
  alliances: [string, string][];
  settlements: Settlement[];
  nodes: { id: string; kind: Resource; x: number; y: number; amount: number; capacity: number }[];
  sites: { id: string; name: string; x: number; y: number; progress: number; done: boolean }[];
  threats: { id: string; name: string; x: number; y: number; hp: number }[];
  effects: { kind: string; name: string; until: number }[];
  /** Hex bitmask of every tile anyone has surveyed. */
  fog: string;
  stats: TurnStats | null;
}

export interface GameEvent {
  seq: number;
  turn: number;
  type: string;
  text: string;
  actor: string | null;
  target: string | null;
  team: string | null;
  data: Record<string, unknown>;
}

export interface Status {
  id: string;
  status: "ready" | "running" | "paused" | "finished";
  turn: number;
  speed: number;
  outcome: string | null;
  turn_ms: number;
  error: string | null;
}

export type RuleTree = { [key: string]: RuleValue };
export type RuleValue = string | number | boolean | null | RuleValue[] | RuleTree;

export interface Meta {
  id: string;
  name: string;
  seed: number;
  terrain: string[];
  max_turns: number;
  rules: RuleTree;
}

export interface Picture {
  meta: Meta;
  status: Status;
  frame: Frame;
}

export type LiveMessage =
  | ({ type: "hello"; events: GameEvent[]; history: TurnStats[] } & Picture)
  | { type: "turn"; status: Status; frame: Frame; events: GameEvent[] }
  | { type: "status"; status: Status }
  | { type: "rules"; status: Status; rules: RuleTree; events: GameEvent[] };

export interface GameSummary {
  id: string;
  name: string;
  seed: number;
  status: string;
  outcome: string | null;
  turn: number;
  provider: string;
  created_at: string;
}

export interface Person {
  id: string;
  name: string;
  role: string;
  alive: boolean;
}

export interface Assessment {
  demand: Record<string, number>;
  capacity: Record<string, number>;
  missing: string[];
  benefit: number;
  cost: number;
  verdict: string;
}

export interface AgentDetail {
  id: string;
  name: string;
  role: string;
  generation: number;
  created_turn: number;
  ended_turn: number | null;
  end_reason: string | null;
  state: string;
  state_log: [number, string][];
  alive: boolean;
  personality: Record<string, number>;
  skills: Record<string, number>;
  tools: string[];
  objectives: { id: string; title: string; goal: { amount: number }; progress: number; origin: string; status: string }[];
  pos: [number, number];
  energy: number;
  inventory: Stock;
  thought: string;
  last_action: string;
  metrics: {
    score: number;
    explored: number;
    gathered: Stock;
    deposited: number;
    built: number;
    fought: number;
    tasks_completed: number;
    tasks_failed: number;
    tasks_rejected: number;
    agents_created: number;
    messages_sent: number;
    agreements: number;
    invalid_actions: number;
    recent_scores: number[];
  };
  parent: Person | null;
  children: Person[];
  team: { id: string; name: string; leads: boolean } | null;
  surveyed: number;
  memory: {
    episodes: { turn: number; kind: string; text: string; salience: number }[];
    places_known: number;
    told_by_others: number;
    lessons: { delegation: number; spawns: number; spawn_successes: number };
  };
  trust: (Person & { value: number })[];
  tasks: {
    id: string;
    title: string;
    status: string;
    progress: number;
    goal: number;
    deadline: number;
    issuer: Person | null;
    assignee: Person | null;
    mine: boolean;
    trail: string[];
  }[];
  activity: GameEvent[];
}

export interface Provider {
  provider: string;
  label: string;
  ready: boolean;
  default_model: string | null;
  note: string;
}

export interface WorldEvent {
  key: string;
  name: string;
  description: string;
}

export interface RulesInfo {
  defaults: RuleTree;
  schema: JsonSchema;
  live: string[];
}

export interface JsonSchema {
  $ref?: string;
  $defs?: Record<string, JsonSchema>;
  properties?: Record<string, JsonSchema>;
  minimum?: number;
  maximum?: number;
  anyOf?: JsonSchema[];
  description?: string;
  type?: string;
}
