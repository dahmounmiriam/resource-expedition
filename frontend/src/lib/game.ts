import type { Frame, GameEvent, LiveMessage, Meta, Status, TurnStats } from "./types";

const MAX_EVENTS = 3000;

export interface GameView {
  meta: Meta | null;
  status: Status | null;
  live: Frame | null;
  events: GameEvent[];
  history: TurnStats[];
  connection: "connecting" | "open" | "lost" | "missing";
}

export const emptyView: GameView = { meta: null, status: null, live: null, events: [], history: [], connection: "connecting" };

export type GameAction = LiveMessage | { type: "connection"; connection: GameView["connection"] } | { type: "clear" };

/** Folds everything the server pushes into one picture. Pure, so it can be tested and replayed. */
export function reduce(view: GameView, message: GameAction): GameView {
  switch (message.type) {
    case "clear":
      return emptyView;
    case "connection":
      return { ...view, connection: message.connection };
    case "hello":
      return {
        meta: message.meta,
        status: message.status,
        live: message.frame,
        events: message.events,
        history: message.history,
        connection: "open",
      };
    case "status":
      return { ...view, status: message.status };
    case "rules":
      return {
        ...view,
        status: message.status,
        meta: view.meta && { ...view.meta, rules: message.rules, max_turns: Number(message.rules.max_turns) },
        events: join(view.events, message.events),
      };
    case "turn": {
      const stats = message.frame.stats;
      const last = view.history.at(-1)?.turn ?? 0;
      return {
        ...view,
        status: message.status,
        live: message.frame,
        events: join(view.events, message.events),
        history: stats && stats.turn > last ? [...view.history, stats] : view.history,
      };
    }
  }
}

function join(old: GameEvent[], fresh: GameEvent[]): GameEvent[] {
  const last = old.at(-1)?.seq ?? 0;
  const news = fresh.filter((e) => e.seq > last);
  return news.length ? [...old, ...news].slice(-MAX_EVENTS) : old;
}
