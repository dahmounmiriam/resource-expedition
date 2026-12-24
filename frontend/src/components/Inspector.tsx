"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import type { OrgPalette } from "@/lib/colors";
import { describe, lookOf } from "@/lib/persona";
import { asOf } from "@/lib/profile";
import type { AgentDetail, AgentView, Assessment, Frame } from "@/lib/types";
import { Line } from "./Feed";

const Portrait = dynamic(() => import("./Portrait"), { ssr: false });

interface Props {
  gameId: string;
  agentId: string;
  frame: Frame;
  replaying: boolean;
  agents: Map<string, AgentView>;
  palette: OrgPalette;
  onSelect: (id: string | null) => void;
  latest: number;
  onLatest: () => void;
}

export function Inspector({ gameId, agentId, frame, replaying, agents, palette, onSelect, latest, onLatest }: Props) {
  const [detail, setDetail] = useState<AgentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stale = false;
    Promise.all([api.agent(gameId, agentId), replaying ? api.events(gameId, { agent: agentId, turn_to: frame.turn, limit: 40 }) : null]).then(
      ([d, past]) => !stale && (setDetail(past ? { ...d, activity: past.reverse() } : d), setError(null)),
      (e: Error) => !stale && setError(e.message),
    );
    return () => {
      stale = true;
    };
  }, [gameId, agentId, frame.turn, replaying]);

  const then = agents.get(agentId);
  const ancestry = useMemo(() => {
    const line: AgentView[] = [];
    for (let a = then?.parent ? agents.get(then.parent) : undefined; a; a = a.parent ? agents.get(a.parent) : undefined) line.unshift(a);
    return line;
  }, [then, agents]);

  // Traits never change, so the figure is worked out once per agent, not once per turn.
  const known = detail?.id === agentId ? detail : null;
  const look = useMemo(() => known && lookOf(`${gameId}/${agentId}`, known), [gameId, agentId, known !== null]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <p className="p-4">{error}</p>;
  if (!detail || detail.id !== agentId) return <p className="p-4 text-ink-2">Reading the profile…</p>;
  const was = replaying ? frame.agents.find((a) => a.id === agentId) : undefined;
  if (replaying && !was)
    return (
      <div className="p-4">
        <button className="plain-button text-xs text-ink-2" onClick={() => onSelect(null)}>Back to the feed</button>
        <p className="mt-3">{detail.name} does not exist yet. It is created on turn {detail.created_turn}.</p>
      </div>
    );
  // The full profile only exists for the latest turn. While looking back, the saved picture says how the agent was.
  const d = was ? asOf(detail, was, frame) : detail;
  const decision = d.activity.find((e) => e.type === "decision" && e.actor === d.id);
  const options = (decision?.data.options ?? []) as { label: string; score: number; why?: string }[];
  const staffing = decision?.data.staffing as Assessment | null | undefined;
  const source = String(decision?.data.source ?? "mock");

  return (
    <div className="h-full overflow-y-auto">
      <div className="relative bg-deep">
        <button className="plain-button absolute left-4 top-3 z-10 text-xs text-ink-2" onClick={() => onSelect(null)}>Back to the feed</button>
        <div className="min-h-10">
          {look && (
            <Portrait look={look} name={d.name} color={palette.color(then?.org ?? null)} leads={d.alive && Boolean(d.team?.leads)}
              alive={d.alive} action={d.last_action} energy={d.energy} />
          )}
        </div>
      </div>
      <header className="border-b border-rule px-4 pb-4 pt-3">
        <h2 className="flex items-center gap-2 text-2xl font-semibold leading-tight">
          <span className="size-3.5 rounded-full" style={{ background: palette.color(then?.org ?? null) }} />
          {d.name}
        </h2>
        <p>
          {d.role}, generation {d.generation}. {d.alive ? sentence(d.state) : `${sentence(d.state)} on turn ${d.ended_turn}: ${d.end_reason}.`}
        </p>
        <p className="mt-1 text-ink-2">
          {d.team ? `${d.team.leads ? "Leads" : "Member of"} ${d.team.name}` : "Belongs to no team"}
        </p>
        {d.thought && <p className="voice mt-3 text-base">“{d.thought}”</p>}
        <p className="mt-1 text-ink-2">{sentence(d.last_action)}</p>
      </header>

      {look && (
        <Part title={`Why it looks like ${article(describe(look).title)}`}>
          <ul className="space-y-0.5">{describe(look).reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        </Part>
      )}

      <Part title="Where it comes from">
        <p>
          {ancestry.length === 0 ? "Came ashore, created by nobody." : (
            <>
              {ancestry.map((a) => (
                <span key={a.id}>
                  <Who person={a} onSelect={onSelect} /> <span className="text-creation" aria-label="created">➝</span>{" "}
                </span>
              ))}
              <strong className="font-semibold">{d.name}</strong>
            </>
          )}
        </p>
        <p className="mt-1">
          {d.children.length === 0 ? "Has created no agents." : (
            <>
              Created {d.children.map((c, i) => (
                <span key={c.id}>
                  {i > 0 && (i === d.children.length - 1 ? " and " : ", ")}
                  <Who person={c} onSelect={onSelect} />
                  <span className="text-ink-2"> ({c.alive ? c.role : "ended"})</span>
                </span>
              ))}.
            </>
          )}
        </p>
      </Part>

      {options.length > 0 && (
        <Part title={`Last decision, turn ${decision!.turn}`}>
          <ol className="space-y-1">
            {options.map((o, i) => (
              <Bar key={i} label={o.label} value={o.score} max={Math.max(1, ...options.map((x) => x.score))} strong={i === 0} />
            ))}
          </ol>
          {staffing?.verdict && (
            <p className="mt-2">
              On creating agents: <span className="voice">{staffing.verdict}</span>
              {staffing.missing.length > 0 && <> Missing: {staffing.missing.join(", ")}.</>}
            </p>
          )}
          <p className="mt-2 text-xs text-ink-2">
            {source === "mock" ? "Weighed by the built-in reasoner." : `Decided by ${source.replace(":", ", ")}.`}
          </p>
        </Part>
      )}

      {replaying ? (
        <p className="border-b border-rule px-4 py-3 text-ink-2">
          This is {d.name} on turn {frame.turn}. Goals, tasks, trust and results are kept for the latest turn only.{" "}
          <button className="underline underline-offset-2" onClick={onLatest}>Go to turn {latest}</button>
        </p>
      ) : <>
      <Part title="Objectives">
        {d.objectives.length === 0 && <p className="text-ink-2">None.</p>}
        <ul className="space-y-1">
          {d.objectives.slice().reverse().slice(0, 7).map((o) => (
            <Bar key={o.id} label={`${o.title}${o.status === "open" ? "" : ` (${o.status})`}`} value={o.progress} max={o.goal.amount}
              text={`${num(o.progress)} of ${num(o.goal.amount)}`} strong={o.status === "open"} />
          ))}
        </ul>
      </Part>

      <Part title="Tasks">
        {d.tasks.length === 0 && <p className="text-ink-2">None given or taken.</p>}
        <ul className="space-y-2">
          {d.tasks.slice(0, 8).map((t) => (
            <li key={t.id}>
              {t.title}{" "}
              <span className="text-ink-2">
                {t.mine ? <>asked by {t.issuer ? <Who person={t.issuer} onSelect={onSelect} /> : "someone"}</> : <>given to {t.assignee ? <Who person={t.assignee} onSelect={onSelect} /> : "someone"}</>}
                . {sentence(t.status)}, {num(t.progress)} of {num(t.goal)}
                {t.status === "active" && `, due turn ${t.deadline}`}
              </span>
            </li>
          ))}
        </ul>
      </Part>
      </>}

      <Part title="Skills and tools">
        <ul className="space-y-1">
          {Object.entries(d.skills).sort((a, b) => b[1] - a[1]).map(([k, v]) => <Bar key={k} label={sentence(k)} value={v} max={1} text={percent(v)} />)}
        </ul>
        <p className="mt-2">Tools: {d.tools.length ? d.tools.join(", ") : "none"}</p>
        {!replaying && <p>Carries: {Object.entries(d.inventory).filter(([, v]) => v! > 0).map(([k, v]) => `${num(v!)} ${k}`).join(", ") || "nothing"}</p>}
        <p>Energy: {num(d.energy)}</p>
      </Part>

      <Part title="Personality">
        <ul className="space-y-1">
          {Object.entries(d.personality).map(([k, v]) => <Bar key={k} label={sentence(k)} value={v} max={1} text={percent(v)} />)}
        </ul>
      </Part>

      <Part title="Memory">
        {!replaying && <p className="mb-2 text-ink-2">
          Knows {percent(d.surveyed)} of the land and {d.memory.places_known} resource sites
          {d.memory.told_by_others > 0 && `, ${d.memory.told_by_others} of them only from others`}.
          {d.memory.lessons.spawns > 0 && ` Trusts creating agents ${num(d.memory.lessons.delegation)} times as much as at first.`}
        </p>}
        <ul className="space-y-1">
          {d.memory.episodes.slice(0, 10).map((e, i) => (
            <li key={i}><span className="tabular text-ink-2">Turn {e.turn}</span> <span className="voice">{e.text}</span></li>
          ))}
        </ul>
      </Part>

      {!replaying && d.trust.length > 0 && (
        <Part title="Trust">
          <ul className="space-y-1">
            {d.trust.map((t) => (
              <li key={t.id} className="flex justify-between gap-3">
                <Who person={t} onSelect={onSelect} />
                <span className="tabular">{t.value > 0 ? "trusts" : "distrusts"} {percent(Math.abs(t.value))}</span>
              </li>
            ))}
          </ul>
        </Part>
      )}

      {!replaying && <Part title="Performance">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-1">
          {([
            ["Score", num(d.metrics.score)], ["Tasks completed", d.metrics.tasks_completed], ["Tasks failed", d.metrics.tasks_failed],
            ["Offers refused", d.metrics.tasks_rejected], ["Agents created", d.metrics.agents_created], ["Agreements", d.metrics.agreements],
            ["Tiles explored", d.metrics.explored], ["Goods delivered", num(d.metrics.deposited)], ["Work built", num(d.metrics.built)],
            ["Refused actions", d.metrics.invalid_actions],
          ] as const).map(([k, v]) => (
            <div key={k} className="flex justify-between gap-2"><dt className="text-ink-2">{k}</dt><dd className="tabular font-medium">{v}</dd></div>
          ))}
        </dl>
      </Part>}

      <Part title="Recent activity">
        <ul className="space-y-1.5">
          {d.activity.filter((e) => e.type !== "decision").slice(0, 15).map((e) => (
            <li key={e.seq} className="flex gap-2">
              <span className="tabular w-14 shrink-0 text-ink-2">Turn {e.turn}</span>
              <ul className="min-w-0"><Line event={e} agents={agents} onSelect={onSelect} /></ul>
            </li>
          ))}
        </ul>
      </Part>
    </div>
  );
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-b border-rule px-4 py-3">
      <h3 className="mb-1.5 font-semibold">{title}</h3>
      {children}
    </section>
  );
}

function Who({ person, onSelect }: { person: { id: string; name: string }; onSelect: (id: string) => void }) {
  return <button className="plain-button" onClick={() => onSelect(person.id)}>{person.name}</button>;
}

function Bar({ label, value, max, text, strong }: { label: string; value: number; max: number; text?: string; strong?: boolean }) {
  return (
    <li className="grid grid-cols-[1fr_auto] items-baseline gap-x-3">
      <span className={strong ? "font-medium" : undefined}>{label}</span>
      <span className="tabular text-xs text-ink-2">{text ?? num(value)}</span>
      <span className="col-span-2 h-1 bg-shoal-2"><span className="block h-1 bg-ink-2" style={{ width: `${Math.max(0, Math.min(1, value / (max || 1))) * 100}%` }} /></span>
    </li>
  );
}

const article = (word: string) => `${/^[aeiou]/i.test(word) ? "an" : "a"} ${word.toLowerCase()}`;
const num = (v: number) => (Math.abs(v) >= 100 ? Math.round(v).toString() : (Math.round(v * 10) / 10).toString());
const percent = (v: number) => `${Math.round(v * 100)}%`;
const sentence = (s: string) => (s ? s[0]!.toUpperCase() + s.slice(1) : "");
