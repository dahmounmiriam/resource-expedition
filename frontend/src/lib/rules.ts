import type { JsonSchema, RuleTree, RuleValue } from "./types";

export interface Field {
  path: string;
  label: string;
  hint?: string;
  kind?: "number" | "switch" | "choice";
  choices?: { value: string; label: string }[];
}

export interface Section {
  title: string;
  note?: string;
  fields: Field[];
}

/** The rules worth exposing in a form. Every other rule can still be set through the API. */
export const RULE_SECTIONS: Section[] = [
  {
    title: "Recursion limits",
    note: "The engine enforces these on every creation, whatever an agent wants.",
    fields: [
      { path: "spawning.max_depth", label: "Deepest generation", hint: "0 means only founders" },
      { path: "spawning.max_agents", label: "Agents alive at once" },
      { path: "spawning.max_total_created", label: "Agents over the whole game" },
      { path: "spawning.max_children_per_agent", label: "Living children per agent" },
      { path: "spawning.max_spawns_per_turn", label: "Creations per turn, everyone" },
      { path: "spawning.cooldown_turns", label: "Turns between creations", hint: "Per agent" },
    ],
  },
  {
    title: "Cost of creating",
    fields: [
      { path: "spawning.cost_food", label: "Food" },
      { path: "spawning.cost_wood", label: "Wood" },
      { path: "spawning.energy_cost", label: "Creator's energy" },
      { path: "spawning.cost_growth_per_depth", label: "Rise per generation", hint: "0.12 is 12%" },
    ],
  },
  {
    title: "Teams and rivalry",
    fields: [
      { path: "spawning.max_team_size", label: "Members per team" },
      { path: "social.allow_alliances", label: "Alliances", kind: "switch" },
      { path: "social.allow_trade", label: "Trade", kind: "switch" },
      { path: "social.allow_raids", label: "Raids", kind: "switch" },
      { path: "social.allow_secession", label: "Leaving with a team", kind: "switch" },
    ],
  },
  {
    title: "Survival and endings",
    fields: [
      { path: "max_turns", label: "Turns before time runs out" },
      { path: "economy.upkeep", label: "Energy used per turn" },
      { path: "termination.starvation_turns", label: "Turns survived without energy" },
      {
        path: "termination.release_policy",
        label: "A released agent",
        kind: "choice",
        choices: [
          { value: "independent", label: "goes its own way" },
          { value: "terminate", label: "is ended" },
        ],
      },
      { path: "events.event_chance", label: "Chance of a surprise per turn", hint: "0 to 1" },
      { path: "events.threat_chance", label: "Chance of a threat per turn", hint: "0 to 1" },
    ],
  },
];

export function read(tree: RuleTree, path: string): RuleValue | undefined {
  return path.split(".").reduce<RuleValue | undefined>(
    (at, key) => (at && typeof at === "object" && !Array.isArray(at) ? at[key] : undefined),
    tree,
  );
}

/** Only what differs from `base`, in the nested form the server merges. */
export function patchOf(base: RuleTree, values: Record<string, RuleValue>): RuleTree {
  const patch: RuleTree = {};
  for (const [path, value] of Object.entries(values)) {
    if (read(base, path) === value) continue;
    const keys = path.split(".");
    let at = patch;
    for (const key of keys.slice(0, -1)) at = (at[key] ??= {}) as RuleTree;
    at[keys.at(-1)!] = value;
  }
  return patch;
}

/** The allowed range of a rule, read from the server's own schema so the two cannot disagree. */
export function limits(schema: JsonSchema, path: string): { min?: number; max?: number } {
  let at: JsonSchema | undefined = schema;
  const resolve = (s: JsonSchema | undefined): JsonSchema | undefined =>
    s?.$ref ? schema.$defs?.[s.$ref.split("/").at(-1)!] : s;
  for (const key of path.split(".")) at = resolve(resolve(at)?.properties?.[key]);
  return { min: at?.minimum, max: at?.maximum };
}
