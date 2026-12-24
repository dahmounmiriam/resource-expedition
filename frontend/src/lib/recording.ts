import type { Traits } from "./persona";
import type { AgentDetail, Frame, GameEvent, GameSummary, LiveMessage, Meta, Status, TurnStats } from "./types";

/** True when this build plays back one saved game instead of talking to a game server. */
export const RECORDED = process.env.NEXT_PUBLIC_RECORDING === "1";
/** Where people can get the code, shown only next to a recording. */
export const SOURCE = process.env.NEXT_PUBLIC_SOURCE_URL ?? "";

/** What `python -m expedition.record` writes. */
export interface Recording {
  meta: Meta;
  status: Status;
  frames: Frame[];
  events: GameEvent[];
  history: TurnStats[];
  personas: Record<string, Traits>;
  agents: Record<string, Omit<AgentDetail, "activity">>;
}

/** The events a server would send for the same query. */
export function pick(events: GameEvent[], query: Record<string, string | number>): GameEvent[] {
  const { turn_to = Infinity, types, agent, limit = 200 } = query;
  return events
    .filter((e) => e.turn <= Number(turn_to) && (!types || e.type === types) && (!agent || e.actor === agent || e.target === agent))
    .slice(-Number(limit));
}

let file: Promise<Recording> | null = null;

function open(): Promise<Recording> {
  file ??= fetch(`${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/recording.json`)
    .then((r) => {
      if (!r.ok) throw new Error();
      return r.json() as Promise<Recording>;
    })
    .catch(() => {
      file = null;
      throw new Error("The recording could not be loaded.");
    });
  return file;
}

/** Answers the dashboard's questions from the recording. */
export const recorded = {
  games: async (): Promise<GameSummary[]> => {
    const { meta, status } = await open();
    return [{ id: meta.id, name: meta.name, seed: meta.seed, status: status.status, outcome: status.outcome, turn: status.turn, provider: "mock", created_at: "" }];
  },
  worldEvents: async () => [],
  personas: async () => (await open()).personas,
  frame: async (_: string, turn: number) => {
    const frame = (await open()).frames[turn];
    if (!frame) throw new Error("The recording has no such turn.");
    return frame;
  },
  events: async (_: string, query: Record<string, string | number>) => pick((await open()).events, query),
  agent: async (_: string, id: string): Promise<AgentDetail> => {
    const { agents, events } = await open();
    const found = agents[id];
    if (!found) throw new Error("The recording has no such agent.");
    return { ...found, activity: pick(events, { agent: id, limit: 40 }).reverse() };
  },
};

/** The first message a server would send to a viewer who arrives after the end. */
export async function hello(): Promise<LiveMessage> {
  const { meta, status, frames, events, history } = await open();
  return { type: "hello", meta, status, frame: frames.at(-1)!, events: events.slice(-250), history };
}
