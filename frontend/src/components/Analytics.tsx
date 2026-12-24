"use client";

import { useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CREATION, type OrgPalette } from "@/lib/colors";
import { round, smooth } from "@/lib/series";
import type { Frame, TurnStats } from "@/lib/types";

const MAIN = "#257de0";
const SECOND = "#f47230";

interface Series {
  key: string;
  label: string;
  color: string;
  dash?: string;
}

type Row = { turn: number } & Record<string, number | null>;

export function Analytics({ history, frame, palette }: { history: TurnStats[]; frame: Frame; palette: OrgPalette }) {
  if (history.length < 2)
    return <p className="p-6 text-ink-2">Charts appear after the second turn. Start the game or take a step.</p>;

  let total = frame.agents.filter((a) => a.gen === 0 && a.born === 0).length;
  const gathered = smooth(history, (s) => s.gathered);
  const eaten = smooth(history, (s) => s.consumed);
  const team = smooth(history, (s) => s.team_rate);
  const solo = smooth(history, (s) => s.solo_rate);
  const rows: Row[] = history.map((s, i) => ({
    turn: s.turn, alive: s.alive, total: (total += s.created), created: s.created, ended: s.ended,
    complexity: round(s.complexity), depth: s.max_depth, gathered: gathered[i] ?? null, eaten: eaten[i] ?? null,
    tasks: s.tasks_closed ? Math.round((s.tasks_completed / s.tasks_closed) * 100) : null,
    objectives: s.objectives_total ? Math.round((s.objectives_completed / s.objectives_total) * 100) : null,
    team: team[i] ?? null, solo: solo[i] ?? null,
  }));
  const teams = frame.teams.filter((t) => t.active).sort((a, b) => b.score - a.score);

  return (
    <div className="h-full overflow-y-auto p-5">
      <div className="grid gap-x-8 gap-y-7 xl:grid-cols-2">
        <Chart title="Population" note="Agents alive, and all who ever lived" rows={rows}
          series={[{ key: "total", label: "Ever", color: SECOND }, { key: "alive", label: "Alive", color: MAIN }]} />
        <Chart title="Agents created and ended" note="Per turn" rows={rows} bars
          series={[{ key: "created", label: "Created", color: CREATION }, { key: "ended", label: "Ended", color: MAIN }]} />
        <Chart title="Organizational complexity" note="How evenly agents spread over teams, times how deeply teams nest" rows={rows}
          series={[{ key: "complexity", label: "Complexity", color: MAIN }]} />
        <Chart title="Deepest living generation" note="Zero means only founders are alive" rows={rows} step
          series={[{ key: "depth", label: "Generation", color: CREATION }]} />
        <Chart title="Resources gathered and eaten" note="Units per turn, averaged over 8 turns" rows={rows}
          series={[{ key: "gathered", label: "Gathered", color: MAIN }, { key: "eaten", label: "Eaten", color: SECOND }]} />
        <Chart title="Goals reached" note="Share of closed tasks and of personal objectives that succeeded" rows={rows} unit="%"
          series={[{ key: "tasks", label: "Tasks", color: MAIN }, { key: "objectives", label: "Objectives", color: SECOND }]} />
        <Chart title="Alone or together" note="Score per agent per turn, averaged over 8 turns" rows={rows}
          series={[{ key: "team", label: "In a team of 2 or more", color: MAIN }, { key: "solo", label: "Alone", color: SECOND }]} />
        <section>
          <h3 className="font-semibold">Team performance</h3>
          <p className="text-xs text-ink-2">Score so far, and tasks finished or failed</p>
          <table className="mt-2 w-full">
            <thead className="text-left text-xs text-ink-2">
              <tr><th className="py-1 font-normal">Team</th><th className="w-1/4 font-normal">Score</th><th className="whitespace-nowrap pl-3 text-right font-normal">Now, per turn</th><th className="whitespace-nowrap pl-3 text-right font-normal">Done</th><th className="whitespace-nowrap pl-3 text-right font-normal">Failed</th></tr>
            </thead>
            <tbody className="tabular">
              {teams.slice(0, 9).map((t) => (
                <tr key={t.id} className="border-t border-rule">
                  <td className="py-1.5 pr-3"><span className="flex items-baseline gap-2"><span className="size-2.5 shrink-0 rounded-full" style={{ background: palette.color(t.org) }} />{t.name}</span></td>
                  <td className="pr-3">
                    <span className="flex items-center gap-2">
                      <span className="h-3 rounded-r-sm" style={{ width: `${(t.score / Math.max(1, teams[0]!.score)) * 70}%`, background: palette.color(t.org) }} />
                      {Math.round(t.score)}
                    </span>
                  </td>
                  <td className="text-right">{t.rate.toFixed(1)}</td>
                  <td className="text-right">{t.done}</td>
                  <td className="text-right">{t.failed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </div>
  );
}

function Chart({ title, note, rows, series, bars, step, unit = "" }: {
  title: string; note: string; rows: Row[]; series: Series[]; bars?: boolean; step?: boolean; unit?: string;
}) {
  const [table, setTable] = useState(false);
  const last = rows.at(-1)?.turn ?? 0;
  const every = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((n) => last / n <= 7) ?? 1000;
  const ticks = rows.map((r) => r.turn).filter((turn) => turn % every === 0);
  const axes: ReactNode = [
    <CartesianGrid key="g" vertical={false} stroke="#dfe8ed" />,
    <XAxis key="x" dataKey="turn" tickLine={false} axisLine={{ stroke: "#9fb2c0" }} tick={{ fontSize: 12, fill: "#4b6075" }} ticks={ticks} interval="preserveStartEnd" />,
    <YAxis key="y" width={38} tickLine={false} axisLine={false} tick={{ fontSize: 12, fill: "#4b6075" }} allowDecimals={!bars && !step} unit={unit} />,
    <Tooltip key="t" isAnimationActive={false} cursor={bars ? { fill: "#e6f1f5" } : { stroke: "#9fb2c0" }} content={(p) => <Readout {...p} series={series} unit={unit} />} />,
  ];
  return (
    <section>
      <div className="flex items-baseline justify-between gap-4">
        <h3 className="font-semibold">{title}</h3>
        <button className="plain-button text-xs text-ink-2" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</button>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 text-xs text-ink-2">
        <span>{note}</span>
        {series.length > 1 && series.map((s) => (
          <span key={s.key} className="flex items-center gap-1.5">
            <span className={bars ? "size-2.5 rounded-sm" : "h-0.5 w-4"} style={{ background: s.color }} />{s.label}
          </span>
        ))}
      </div>
      {table ? (
        <div className="mt-2 h-[190px] overflow-y-auto">
          <table className="tabular w-full text-right">
            <thead className="sticky top-0 bg-white text-xs text-ink-2"><tr><th className="text-left font-normal">Turn</th>{series.map((s) => <th key={s.key} className="font-normal">{s.label}</th>)}</tr></thead>
            <tbody>{rows.slice().reverse().map((r) => <tr key={r.turn} className="border-t border-rule"><td className="text-left">{r.turn}</td>{series.map((s) => <td key={s.key}>{shown(r[s.key], unit)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : (
        <div className="mt-2 h-[190px]">
          <ResponsiveContainer width="100%" height="100%">
            {bars ? (
              <BarChart data={rows} barGap={2} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
                {axes}
                {series.map((s) => <Bar key={s.key} dataKey={s.key} fill={s.color} radius={[3, 3, 0, 0]} maxBarSize={12} isAnimationActive={false} />)}
              </BarChart>
            ) : (
              <LineChart data={rows} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
                {axes}
                {series.map((s) => (
                  <Line key={s.key} dataKey={s.key} stroke={s.color} strokeWidth={2} dot={false} type={step ? "stepAfter" : "linear"}
                    activeDot={{ r: 4, stroke: "#fff", strokeWidth: 2 }} isAnimationActive={false} />
                ))}
              </LineChart>
            )}
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}

interface ReadoutProps {
  active?: boolean;
  label?: string | number;
  payload?: readonly { payload?: unknown }[];
  series: Series[];
  unit: string;
}

const shown = (value: number | null | undefined, unit: string) => (value == null ? "none" : `${value}${unit}`);

function Readout({ active, label, payload, series, unit }: ReadoutProps) {
  const row = payload?.[0]?.payload as Row | undefined;
  if (!active || !row) return null;
  return (
    <div className="rounded-sm border border-ink/30 bg-white px-2.5 py-1.5 text-xs">
      <div className="text-ink-2">Turn {label}</div>
      {series.map((s) => (
        <div key={s.key} className="flex items-center gap-2">
          <span className="h-0.5 w-3" style={{ background: s.color }} />
          <strong className="tabular font-semibold">{shown(row[s.key], unit)}</strong>
          <span className="text-ink-2">{s.label}</span>
        </div>
      ))}
    </div>
  );
}
