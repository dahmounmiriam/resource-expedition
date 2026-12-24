"use client";

import dynamic from "next/dynamic";
import { useMemo, useState } from "react";
import { INK, type OrgPalette } from "@/lib/colors";
import { outline, surveyed } from "@/lib/terrain";
import type { Frame, Meta, Resource } from "@/lib/types";

const Troop = dynamic(() => import("./Troop"), { ssr: false });

const CELL = 32;
const GROUND: Record<string, string> = { ".": "#f4e9c4", f: "#d6dfb4", m: "#dfcba0", "~": "#b3d3e1" };
const LETTER: Record<Resource, string> = { food: "F", wood: "W", ore: "O", crystal: "C" };

interface Props {
  frame: Frame;
  meta: Meta;
  palette: OrgPalette;
  selected: string | null;
  onSelect: (id: string) => void;
}

/** The land as the expedition knows it. Tiles nobody has seen stay blank, as on an old chart. */
export function MapView({ frame, meta, palette, selected, onSelect }: Props) {
  const { terrain } = meta;
  const height = terrain.length;
  const width = terrain[0]?.length ?? 0;
  const known = useMemo(() => surveyed(frame.fog, width, height), [frame.fog, width, height]);

  const ground = useMemo(() => {
    const seen = (x: number, y: number) => known[y * width + x]!;
    const water = (x: number, y: number) => terrain[y]![x] === "~";
    return {
      tiles: terrain.flatMap((row, y) => [...row].flatMap((kind, x) => (seen(x, y) ? [{ x, y, kind }] : []))),
      coast: outline(width, height, CELL, (x, y) => seen(x, y) && water(x, y)),
      edge: outline(width, height, CELL, seen),
    };
  }, [known, terrain, width, height]);

  const teams = new Map(frame.teams.map((t) => [t.id, t]));
  const crowd = new Map<string, number>();
  /** Tiles with something to read on them. Agents stand beside it rather than on it. */
  const taken = new Set([...frame.nodes, ...frame.settlements, ...frame.sites].map((t) => `${t.x},${t.y}`));
  const agents = frame.agents.filter((a) => a.alive).map((a) => {
    const key = `${a.x},${a.y}`;
    const n = crowd.get(key) ?? 0;
    crowd.set(key, n + 1);
    const beside = taken.has(key);
    const ring = beside ? 19 : n === 0 ? 0 : 13;
    const angle = beside ? Math.PI - 0.3 - n * 2.2 : n * 1.9;
    return { ...a, px: (a.x + 0.5) * CELL + Math.cos(angle) * ring, py: (a.y + 0.5) * CELL + Math.sin(angle) * ring };
  }).sort((a, b) => a.py - b.py);
  const chosen = agents.find((a) => a.id === selected);
  /** False until the 3D layer is up, and for good where the browser has none. Agents are dots until then. */
  const [troop, setTroop] = useState(false);
  const leaders = new Set(frame.teams.filter((t) => t.active).map((t) => t.leader));
  const posts = useMemo(
    () => agents.map((a) => ({ agent: a, x: a.px, y: a.py + 7, color: palette.color(a.org), leads: leaders.has(a.id) })),
    [frame, palette], // eslint-disable-line react-hooks/exhaustive-deps
  );
  const box: [number, number, number, number] = [-8, -8, width * CELL + 16, height * CELL + 16];
  const share = Math.round((known.filter(Boolean).length / Math.max(1, known.length)) * 100);

  return (
    <div className="flex h-full flex-col">
      <div className="relative min-h-0 flex-1">
      <svg
        viewBox={box.join(" ")} className="absolute inset-0 size-full"
        role="img" aria-label={`Map, ${share}% surveyed`}
      >
        <defs>
          <pattern id="unsurveyed" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <path d="M0 0V8" stroke="#dbe6ec" strokeWidth="1.5" />
          </pattern>
        </defs>
        <rect width={width * CELL} height={height * CELL} fill="url(#unsurveyed)" stroke={INK} strokeOpacity="0.5" />
        {ground.tiles.map(({ x, y, kind }) => (
          <g key={`${x},${y}`}>
            <rect x={x * CELL} y={y * CELL} width={CELL + 0.5} height={CELL + 0.5} fill={GROUND[kind]} />
            {kind === "m" && (
              <path d={`M${x * CELL + 8} ${y * CELL + 21}l8 -11l8 11m-13 -3l2 3m3 -7l3 6`} fill="none" stroke="#8b7443" strokeWidth="1.1" opacity="0.6" />
            )}
            {kind === "f" && (
              <path d={`M${x * CELL + 9} ${y * CELL + 21}v-3m0 0a4 4 0 1 1 .1 0m11 6v-3m0 0a4 4 0 1 1 .1 0`} fill="none" stroke="#6f8245" strokeWidth="1.1" opacity="0.6" />
            )}
          </g>
        ))}
        <path d={ground.coast} stroke="#4f7f97" strokeWidth="1.4" strokeLinecap="round" />
        <path d={ground.edge} stroke={INK} strokeOpacity="0.45" strokeDasharray="4 4" />

        {frame.nodes.map((n) => (
          <g key={n.id} transform={`translate(${(n.x + 0.5) * CELL} ${(n.y + 0.5) * CELL})`} opacity={n.amount < 1 ? 0.35 : 1}>
            <title>{`${n.kind}, ${n.amount} of ${n.capacity} left`}</title>
            <rect x="-14" y="-9" width="28" height="18" rx="2" fill="#fff" fillOpacity="0.88" stroke={INK} strokeOpacity="0.35" />
            <text textAnchor="middle" y="4.5" fontSize="12.5" fill={INK} className="font-condensed">
              <tspan fontWeight="600">{LETTER[n.kind]}</tspan>
              {n.amount}
            </text>
          </g>
        ))}
        {frame.sites.map((s) => (
          <g key={s.id} transform={`translate(${(s.x + 0.5) * CELL} ${(s.y + 0.5) * CELL})`} opacity={s.done ? 0.45 : 1}>
            <title>{`${s.name}, ${s.done ? "finished" : `${Math.round(s.progress * 100)}% worked`}`}</title>
            <path d="M-10 9V-6M-3.5 9V-6M3.5 9V-6M10 9V-6M-13 9H13M-13 -8L0 -14L13 -8Z" fill="#fff" stroke={INK} strokeWidth="1.6" />
          </g>
        ))}
        {frame.settlements.map((s) => {
          const color = palette.color(s.team ? (teams.get(s.team)?.org ?? s.team) : null);
          return (
            <g key={s.id} transform={`translate(${(s.x + 0.5) * CELL} ${(s.y + 0.5) * CELL})`}>
              <title>{`${s.name}, level ${s.level}. ${Object.entries(s.stock).map(([k, v]) => `${v} ${k}`).join(", ") || "Empty stores"}`}</title>
              <path d="M-15 13V-3L0 -16L15 -3V13Z" fill={color} stroke="#fff" strokeWidth="2.5" />
              <text textAnchor="middle" y="9" fontSize="15" fontWeight="600" fill="#fff" className="font-condensed">{s.level}</text>
            </g>
          );
        })}
        {frame.threats.map((t) => (
          <g key={t.id} className="glide" style={{ transform: `translate(${(t.x + 0.5) * CELL}px, ${(t.y + 0.5) * CELL}px)` }}>
            <title>{`${t.name}, strength left ${t.hp}`}</title>
            <path d="M0 -13L13 10H-13Z" fill="#b42a2b" stroke="#fff" strokeWidth="2" strokeLinejoin="round" />
            <path d="M0 -5V3M0 6V7" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" />
          </g>
        ))}
        {agents.map((a) => (
          <g
            key={a.id} className="glide cursor-pointer" style={{ transform: `translate(${a.px}px, ${a.py}px)` }}
            onClick={() => onSelect(a.id)}
          >
            <title>{`${a.name}, ${a.role}. ${a.action}`}</title>
            {troop ? (
              <>
                <rect x="-11" y="-34" width="22" height="46" fill="transparent" />
                <ellipse cy="7" rx="11" ry="7.5" fill={palette.color(a.org)} fillOpacity="0.45" stroke={palette.color(a.org)} strokeWidth="1.5" />
              </>
            ) : (
              <>
                <circle r="13" fill="transparent" />
                <circle r="7.5" fill={palette.color(a.org)} stroke="#fff" strokeWidth="2" />
              </>
            )}
            {a.id === selected && (
              troop ? <ellipse cy="7" rx="15" ry="10.5" fill="none" stroke={INK} strokeWidth="2" /> : <circle r="11.5" fill="none" stroke={INK} strokeWidth="2" />
            )}
          </g>
        ))}
      </svg>
      <Troop gameId={meta.id} frame={frame} posts={posts} box={box} onReady={setTroop} />
      {/* Names go over the warriors, or a crowd would hide them. */}
      <svg viewBox={box.join(" ")} className="pointer-events-none absolute inset-0 size-full font-condensed" aria-hidden>
        <g textAnchor="middle" fontWeight="600" fill={INK} stroke="#fff" strokeWidth="3.5" paintOrder="stroke">
          {frame.settlements.map((s) => (
            <text key={s.id} x={(s.x + 0.5) * CELL} y={(s.y + 0.5) * CELL + 29} fontSize="14">{s.name}</text>
          ))}
          {chosen && <text x={chosen.px} y={chosen.py - (troop ? 44 : 16)} fontSize="15">{chosen.name}</text>}
        </g>
      </svg>
      </div>
      <p className="px-3 pb-2 text-xs text-ink-2">
        {share}% surveyed. F food, W wood, O ore, C crystal, with the amount left. Houses show their level. Columns are ancient
        sites that need a crew. Red triangles are threats.
      </p>
    </div>
  );
}
