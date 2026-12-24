import type { Traits } from "./persona";
import { RECORDED, recorded } from "./recording";
import type { AgentDetail, Frame, GameEvent, GameSummary, Picture, Provider, RuleTree, RulesInfo, Status, WorldEvent } from "./types";

/** The server address: set at build time, or port 8200 on whatever host serves this page. */
export function apiBase(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (configured) return configured.replace(/\/$/, "");
  return typeof window === "undefined" ? "http://localhost:8200" : `${location.protocol}//${location.hostname}:8200`;
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(apiBase() + path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(`The game server at ${apiBase()} is not answering. Start it, then try again.`, 0);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const text = typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : "";
    throw new ApiError(text ? text[0]!.toUpperCase() + text.slice(1) : `The server refused (${response.status}).`, response.status);
  }
  return data as T;
}

const game = (id: string) => `/api/games/${encodeURIComponent(id)}`;

const server = {
  games: () => call<GameSummary[]>("/api/games"),
  create: (body: { name: string; seed: number | null; rules: RuleTree }) => call<Picture>("/api/games", "POST", body),
  remove: (id: string) => call<void>(game(id), "DELETE"),
  start: (id: string) => call<Status>(`${game(id)}/start`, "POST"),
  pause: (id: string) => call<Status>(`${game(id)}/pause`, "POST"),
  step: (id: string) => call<Status>(`${game(id)}/step`, "POST"),
  speed: (id: string, speed: number) => call<Status>(`${game(id)}/speed`, "POST", { speed }),
  reset: (id: string) => call<Picture>(`${game(id)}/reset`, "POST"),
  inject: (id: string, event: string) => call<{ events: GameEvent[] }>(`${game(id)}/inject`, "POST", { event }),
  changeRules: (id: string, patch: RuleTree) => call<RuleTree>(`${game(id)}/rules`, "PATCH", patch),
  personas: (id: string) => call<Record<string, Traits>>(`${game(id)}/personas`),
  agent: (id: string, agent: string) => call<AgentDetail>(`${game(id)}/agents/${encodeURIComponent(agent)}`),
  frame: (id: string, turn: number) => call<Frame>(`${game(id)}/frames/${turn}`),
  events: (id: string, query: Record<string, string | number>) =>
    call<GameEvent[]>(`${game(id)}/events?${new URLSearchParams(Object.entries(query).map(([k, v]) => [k, String(v)]))}`),
  rules: () => call<RulesInfo>("/api/rules"),
  worldEvents: () => call<WorldEvent[]>("/api/world-events"),
  providers: () => call<Provider[]>("/api/providers"),
  liveUrl: (id: string) => `${apiBase().replace(/^http/, "ws")}/ws/games/${encodeURIComponent(id)}`,
};

export const api: typeof server = RECORDED ? { ...server, ...recorded } : server;
