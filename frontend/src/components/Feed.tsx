"use client";

import { useMemo, useState } from "react";
import { groupByTurn, isVoice, tag, TOPICS, topicOf, type Topic } from "@/lib/feed";
import type { AgentView, GameEvent } from "@/lib/types";

const EVERYTHING = new Set<Topic>(TOPICS.map((t) => t.key));

interface Props {
  events: GameEvent[];
  agents: Map<string, AgentView>;
  onSelect: (id: string) => void;
}

export function Feed({ events, agents, onSelect }: Props) {
  const [topic, setTopic] = useState<Topic | null>(null);
  const [limit, setLimit] = useState(120);
  const shown = useMemo(() => (topic ? new Set([topic]) : EVERYTHING), [topic]);
  const groups = useMemo(() => groupByTurn(events, shown, limit), [events, shown, limit]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap gap-x-3 gap-y-1 border-b border-rule px-4 py-2.5" role="group" aria-label="Show events about">
        <Choice label="Everything" on={topic === null} pick={() => setTopic(null)} />
        {TOPICS.map((t) => (
          <Choice key={t.key} label={t.label} on={topic === t.key} pick={() => setTopic(t.key)} />
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
        {groups.length === 0 && (
          <p className="py-6 text-ink-2">
            {topic ? "Nothing like this has happened yet." : "Nothing has happened yet. Start the game to see agents decide."}
          </p>
        )}
        {groups.map((g) => (
          <section key={g.turn}>
            <h3 className="sticky top-0 z-10 bg-white py-1.5 font-semibold">{g.turn === 0 ? "Landing" : `Turn ${g.turn}`}</h3>
            <ul className="space-y-1.5">
              {g.events.map((e) => (
                <Line key={e.seq} event={e} agents={agents} onSelect={onSelect} />
              ))}
            </ul>
            {g.decisions.length > 0 && (
              <details className="mt-1.5 text-ink-2">
                <summary className="text-xs">
                  {g.decisions.length === 1 ? "What 1 agent was thinking" : `What ${g.decisions.length} agents were thinking`}
                </summary>
                <ul className="mt-1.5 space-y-1.5">
                  {g.decisions.map((e) => (
                    <Line key={e.seq} event={e} agents={agents} onSelect={onSelect} />
                  ))}
                </ul>
              </details>
            )}
          </section>
        ))}
        {groups.length > 0 && events.length > limit && (
          <button className="plain-button mt-4 text-ink-2" onClick={() => setLimit(limit + 200)}>Show earlier events</button>
        )}
      </div>
    </div>
  );
}

function Choice({ label, on, pick }: { label: string; on: boolean; pick: () => void }) {
  return (
    <button
      aria-pressed={on} onClick={pick}
      className={`border-b-2 text-xs ${on ? "border-ink font-semibold" : "border-transparent text-ink-2 hover:border-rule"}`}
    >
      {label}
    </button>
  );
}

export function Line({ event: e, agents, onSelect }: { event: GameEvent; agents: Map<string, AgentView>; onSelect: (id: string) => void }) {
  const actor = e.actor ? agents.get(e.actor) : undefined;
  const topic = topicOf(e);
  const born = e.type === "agent_created" && e.target;
  // Magenta is only for one agent creating another, not for arrivals, endings or refusals.
  const mark = born || e.type === "spawn_decision" ? "text-creation" : topic === "conflict" ? "text-danger" : "text-ink-3";
  return (
    <li className={born ? "-mx-2 rounded-sm bg-creation-wash px-2 py-1" : undefined}>
      {isVoice(e) && actor && (
        <>
          <button className="plain-button font-medium" onClick={() => onSelect(actor.id)}>{actor.name}</button>{" "}
        </>
      )}
      <span className={isVoice(e) ? "voice" : undefined}>
        {isVoice(e) || !actor ? e.text : <Named text={e.text} actor={actor} target={e.target ? agents.get(e.target) : undefined} onSelect={onSelect} />}
      </span>{" "}
      <span className={`whitespace-nowrap font-condensed text-xs ${mark}`}>{tag(e)}</span>
    </li>
  );
}

/** Turns the names of the agents involved into links to their profile. */
function Named({ text, actor, target, onSelect }: { text: string; actor: AgentView; target?: AgentView; onSelect: (id: string) => void }) {
  const people = [actor, ...(target && target.id !== actor.id ? [target] : [])];
  const parts = text.split(new RegExp(`\\b(${people.map((p) => p.name.replace(/[^\w ]/g, "\\$&")).join("|")})\\b(?!'s [A-Z])`));
  return parts.map((part, i) => {
    const person = people.find((p) => p.name === part);
    return person ? (
      <button key={i} className="plain-button font-medium" onClick={() => onSelect(person.id)}>{part}</button>
    ) : (
      <span key={i}>{part}</span>
    );
  });
}
