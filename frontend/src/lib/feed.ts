import type { GameEvent } from "./types";

export type Topic = "creation" | "decisions" | "teams" | "work" | "talk" | "conflict" | "world";

export const TOPICS: { key: Topic; label: string; types: string[] }[] = [
  { key: "creation", label: "Creation", types: ["agent_created", "agent_ended", "spawn_decision", "spawn_refused"] },
  { key: "decisions", label: "Decisions", types: ["decision"] },
  { key: "teams", label: "Teams", types: ["team", "alliance", "review"] },
  { key: "work", label: "Work", types: ["task", "objective", "site", "resource", "action_rejected"] },
  { key: "talk", label: "Talk", types: ["message", "negotiation", "trade"] },
  { key: "conflict", label: "Conflict", types: ["conflict", "raid", "threat"] },
  { key: "world", label: "World", types: ["world_event", "discovery", "stage", "game_over", "operator", "llm", "turn"] },
];

const TOPIC_OF = new Map(TOPICS.flatMap((t) => t.types.map((type) => [type, t.key] as const)));

export const topicOf = (event: GameEvent): Topic => TOPIC_OF.get(event.type) ?? "world";

/** Words an agent chose for itself, as opposed to facts the engine recorded. */
export const isVoice = (event: GameEvent): boolean => event.type === "decision" || event.type === "message";

export interface TurnGroup {
  turn: number;
  events: GameEvent[];
  /** Set aside when every topic is shown, since each living agent decides every turn. */
  decisions: GameEvent[];
}

/** Newest turn first. Within a turn, events stay in the order they happened. */
export function groupByTurn(events: GameEvent[], shown: Set<Topic>, limit: number): TurnGroup[] {
  const groups: TurnGroup[] = [];
  let count = 0;
  for (let i = events.length - 1; i >= 0 && count < limit; i--) {
    const event = events[i]!;
    const topic = topicOf(event);
    if (!shown.has(topic)) continue;
    let group = groups.at(-1);
    if (group?.turn !== event.turn) groups.push((group = { turn: event.turn, events: [], decisions: [] }));
    if (topic === "decisions" && shown.size > 1) group.decisions.unshift(event);
    else {
      group.events.unshift(event);
      count++;
    }
  }
  return groups;
}

const READS_AS: Record<string, string> = {
  spawn_decision: "chose to create",
  agent_created: "created",
  agent_ended: "ended",
  spawn_refused: "refused",
  action_rejected: "refused",
};

/** A short note on what kind of event this is, only where its own words do not already say so. */
export function tag(event: GameEvent): string {
  if (event.type === "agent_created" && !event.target) return "arrived";
  if (event.type in READS_AS) return READS_AS[event.type]!;
  if (event.type === "message") return event.data.channel === "broadcast" ? "to everyone" : event.data.channel === "team" ? "to team" : "message";
  if (event.type === "negotiation") return event.data.agreed ? "agreed" : "negotiation";
  if (event.type === "world_event") return event.data.source === "operator" ? "you caused" : "world event";
  return "";
}
