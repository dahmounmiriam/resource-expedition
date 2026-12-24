import type { AgentDetail, AgentView, Frame, Person } from "./types";

/** An agent's profile as it was in a saved picture. Skills, tools and character are kept, since they never change. */
export function asOf(detail: AgentDetail, was: AgentView, frame: Frame): AgentDetail {
  const team = frame.teams.find((t) => t.id === was.team);
  const then = new Map(frame.agents.map((a) => [a.id, a]));
  return {
    ...detail,
    role: was.role,
    state: was.state,
    alive: was.alive,
    ended_turn: was.ended,
    energy: was.energy,
    thought: was.thought,
    last_action: was.action,
    team: team ? { id: team.id, name: team.name, leads: team.leader === was.id } : null,
    children: detail.children.flatMap((c): Person[] => {
      const child = then.get(c.id);
      return child ? [{ id: c.id, name: c.name, role: child.role, alive: child.alive }] : [];
    }),
    memory: { ...detail.memory, episodes: detail.memory.episodes.filter((e) => e.turn <= frame.turn) },
  };
}
