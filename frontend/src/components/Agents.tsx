"use client";

import dynamic from "next/dynamic";
import { useMemo, useState, type ReactNode } from "react";
import { CREATION, INK, type OrgPalette } from "@/lib/colors";
import type { Frame } from "@/lib/types";
import { UniverseLayout } from "@/lib/universe";
import { Universe } from "./Universe";

/** Loaded on demand: the 3D library is large, and the flat view does not need it. */
const Warriors = dynamic(() => import("./Warriors").then((m) => m.Warriors), { ssr: false, loading: () => <p className="p-4 text-ink-2">Mustering the warriors…</p> });

interface Props {
  gameId: string;
  frame: Frame;
  palette: OrgPalette;
  selected: string | null;
  onSelect: (id: string | null) => void;
}

const REMEMBER = "expedition.flat";

/** Everyone, grouped by organization: as warriors on islands, or as circles on a flat chart. */
export function Agents({ gameId, frame, palette, selected, onSelect }: Props) {
  const [flat, setFlat] = useState(() => {
    try {
      return localStorage.getItem(REMEMBER) === "yes";
    } catch {
      return false;
    }
  });
  const [no3d, setNo3d] = useState(false);
  const [showEnded, setShowEnded] = useState(false);
  const [fits, setFits] = useState(0);
  const layout = useMemo(() => new UniverseLayout(), [gameId]); // eslint-disable-line react-hooks/exhaustive-deps

  const visible = useMemo(() => {
    const ids = new Set(frame.agents.filter((a) => a.alive || showEnded).map((a) => a.id));
    if (selected) ids.add(selected);
    return ids;
  }, [frame, showEnded, selected]);

  // The first picture appears already settled; later changes animate from where agents were.
  const first = layout.dots.size === 0;
  useMemo(() => layout.update(frame, visible), [layout, frame, visible]);
  if (first) layout.settle();

  const choose = (next: boolean) => {
    setFlat(next);
    try {
      localStorage.setItem(REMEMBER, next ? "yes" : "no");
    } catch { /* The choice then lasts for this visit only. */ }
  };
  const view = { frame, palette, selected, onSelect, layout, visible, fits };
  const solid = !flat && !no3d;

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-rule bg-white px-4 py-1.5 text-xs text-ink-2">
        <span><Key><path d="M1 6H15" stroke={CREATION} strokeWidth="2" /><path d="M14 2L21 6L14 10Z" fill={CREATION} /></Key>created</span>
        <span><Key><path d="M1 6H21" stroke={INK} strokeOpacity="0.5" strokeWidth="1.2" /></Key>answers to</span>
        <span><Key><path d="M2 6H21" stroke={INK} strokeWidth="3" strokeDasharray="1 6" strokeLinecap="round" /></Key>allied</span>
        <span><Key><path d="M7 11V1L17 3.5L7 6" fill={INK} stroke={INK} /></Key>leads a team</span>
        <span>The number is the generation, the ring is energy.</span>
        <div className="ml-auto flex flex-wrap items-center gap-x-4 gap-y-1">
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={showEnded} onChange={(e) => setShowEnded(e.target.checked)} className="accent-ink" />
            Show ended agents
          </label>
          <button className="plain-button" onClick={() => setFits((n) => n + 1)}>Fit all</button>
          <div role="group" aria-label="How agents are drawn" className="flex overflow-hidden rounded-sm border border-ink/30">
            {([["3D", false], ["Flat", true]] as const).map(([name, value]) => (
              <button
                key={name} aria-pressed={!solid === value} disabled={!value && no3d} onClick={() => choose(value)}
                title={!value && no3d ? "This browser cannot draw in 3D" : undefined}
                className={`px-2.5 py-0.5 disabled:opacity-45 ${!solid === value ? "bg-ink text-white" : "bg-white hover:bg-shoal-1"}`}
              >
                {name}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="min-h-0 flex-1">
        {solid ? <Warriors {...view} gameId={gameId} onFail={() => setNo3d(true)} /> : <Universe {...view} />}
      </div>
    </div>
  );
}

function Key({ children }: { children: ReactNode }) {
  return <svg viewBox="0 0 22 12" className="mr-1 inline-block h-3 w-[22px] align-middle" aria-hidden>{children}</svg>;
}
