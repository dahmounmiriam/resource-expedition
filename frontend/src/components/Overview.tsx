"use client";

import { RECORDED } from "@/lib/recording";
import type { ReactNode } from "react";
import type { OrgPalette } from "@/lib/colors";
import { RESOURCES, type Frame, type Meta, type Status } from "@/lib/types";

interface Props {
  meta: Meta;
  status: Status;
  frame: Frame;
  palette: OrgPalette;
  connection: string;
  replaying: boolean;
  onSelect: (id: string) => void;
}

/** The title block of the chart: where the expedition stands right now. */
export function Overview({ meta, status, frame, palette, connection, replaying, onSelect }: Props) {
  const { stage, stats } = frame;
  const alive = frame.agents.filter((a) => a.alive);
  const teams = new Map(frame.teams.map((t) => [t.id, t]));
  const orgs = [...frame.orgs].sort((a, b) => b.ready - a.ready || b.size - a.size);
  const names = (ids: string[]) => ids.map((id) => teams.get(id)?.name ?? "a former team");
  const mind = meta.rules.mind as { provider: string; model: string | null; max_calls: number; max_tokens_total: number };

  return (
    <div className="space-y-5 p-4">
      <header>
        <h1 className="text-[1.65rem] font-semibold leading-[1.1]">{meta.name}</h1>
        <p className="tabular mt-3 flex items-baseline gap-2">
          <span className="text-4xl font-semibold leading-none">{frame.turn}</span>
          <span className="text-ink-2">of {meta.max_turns} turns</span>
        </p>
        <p className={status.status === "finished" && !replaying ? "mt-2 text-lg font-semibold leading-snug" : "mt-1.5"} role="status">
          {connection === "lost" ? "Connection lost. Trying again…" : replaying ? (RECORDED ? "A recording of a real game." : `Looking back. The game is at turn ${status.turn}.`) : headline(status, frame, names)}
        </p>
        {status.error && <p className="mt-2 text-danger">{status.error}</p>}
      </header>

      <section>
        <h2 className="font-semibold">Goal {Math.min(stage.index + 1, stage.count)} of {stage.count}: {stage.name}</h2>
        <p className="text-ink-2">
          {stage.description} One organization or alliance needs a level {stage.level} settlement and{" "}
          {listed(Object.entries(stage.stock).map(([k, v]) => `${v} ${k}`))}.
        </p>
        <ul className="mt-3 space-y-2.5">
          {orgs.map((o) => {
            const team = teams.get(o.id);
            if (!team) return null;
            return (
              <li key={o.id}>
                <div className="flex items-baseline justify-between gap-2">
                  <button className="flex min-w-0 items-baseline gap-2 text-left font-medium hover:underline" onClick={() => onSelect(team.leader)} title="Show its leader">
                    <span className="size-2.5 shrink-0 rounded-full" style={{ background: palette.color(o.id) }} />
                    <span className="truncate">{team.name}</span>
                  </button>
                  <span className="tabular text-xs text-ink-2">{Math.round(o.ready * 100)}%</span>
                </div>
                <div className="mt-1 h-1.5 bg-shoal-2"><div className="h-full" style={{ width: `${o.ready * 100}%`, background: palette.color(o.id) }} /></div>
                <p className="mt-0.5 text-xs text-ink-2">
                  {o.size} {o.size === 1 ? "agent" : "agents"}{o.allies.length > 0 && `, allied with ${listed(names(o.allies))}`}
                </p>
              </li>
            );
          })}
          {orgs.length === 0 && <li className="text-ink-2">Nobody has formed a team yet.</li>}
        </ul>
      </section>

      <section>
        <h2 className="font-semibold">The expedition</h2>
        <dl className="mt-1">
          <Row k="Agents alive" v={alive.length} note={`${frame.agents.length} ever`} />
          <Row k="Created by other agents" v={frame.agents.filter((a) => a.parent).length} accent />
          <Row k="Deepest generation" v={Math.max(0, ...alive.map((a) => a.gen))} note={`limit ${(meta.rules.spawning as { max_depth: number }).max_depth}`} />
          <Row k="Teams" v={frame.teams.filter((t) => t.active).length} note={`in ${frame.orgs.length} ${frame.orgs.length === 1 ? "organization" : "organizations"}`} />
          <Row k="Tasks under way" v={stats?.tasks_open ?? 0} note={stats ? `${stats.tasks_completed} completed` : undefined} />
          <Row k="Objectives reached" v={stats?.objectives_completed ?? 0} note={stats ? `of ${stats.objectives_total}` : undefined} />
        </dl>
      </section>

      <section>
        <h2 className="font-semibold">In the stores</h2>
        <dl className="mt-1">
          {RESOURCES.map((r) => <Row key={r} k={r[0]!.toUpperCase() + r.slice(1)} v={Math.round(stats?.stock[r] ?? 0)} />)}
        </dl>
      </section>

      {frame.effects.length > 0 && (
        <section>
          <h2 className="font-semibold">Conditions</h2>
          <ul>{frame.effects.map((e) => <li key={e.kind}>{e.name} until turn {e.until}</li>)}</ul>
        </section>
      )}

      <section className="text-xs text-ink-2">
        <p>Seed {meta.seed}. {mind.provider === "mock" ? "Agents use the built-in reasoner." : `Some agents each turn ask ${mind.model ?? mind.provider}.`}</p>
        {mind.provider !== "mock" && stats && (
          <p className="tabular">Used {stats.llm_calls} of {mind.max_calls} calls, {stats.llm_tokens.toLocaleString()} of {mind.max_tokens_total.toLocaleString()} tokens.</p>
        )}
      </section>
    </div>
  );
}

function headline(status: Status, frame: Frame, names: (ids: string[]) => string[]): string {
  if (status.status === "finished") {
    if (status.outcome === "victory") return `${listed(names(frame.winners))} reached the final goal${frame.winners.length > 1 ? " together" : ""}.`;
    return status.outcome === "collapse" ? "The expedition collapsed. Nobody is left." : "Time ran out before the goal was met.";
  }
  return { ready: "Ready to start.", running: "Running.", paused: "Paused." }[status.status];
}

function Row({ k, v, note, accent }: { k: ReactNode; v: ReactNode; note?: string; accent?: boolean }) {
  return (
    <div className="tabular flex items-baseline gap-2 border-t border-rule py-1 first:border-0">
      <dt className="flex-1">{k}</dt>
      {note && <span className="text-xs text-ink-2">{note}</span>}
      <dd className={`min-w-8 text-right font-semibold ${accent ? "text-creation" : ""}`}>{v}</dd>
    </div>
  );
}

const listed = (parts: string[]) => (parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : (parts[0] ?? "nothing else"));
