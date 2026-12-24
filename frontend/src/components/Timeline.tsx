"use client";

import { useMemo } from "react";
import { CREATION, INK } from "@/lib/colors";
import { RECORDED } from "@/lib/recording";
import type { Replay } from "@/lib/useReplay";
import type { GameEvent, TurnStats } from "@/lib/types";

const W = 1000;
const H = 46;

interface Props {
  history: TurnStats[];
  events: GameEvent[];
  liveTurn: number;
  maxTurns: number;
  replay: Replay;
}

/** The whole game at a glance, and the control for looking back at any turn. */
export function Timeline({ history, events, liveTurn, maxTurns, replay }: Props) {
  const x = (turn: number) => (turn / Math.max(1, maxTurns)) * W;
  const peak = Math.max(6, ...history.map((s) => s.alive));
  const area = useMemo(() => {
    if (!history.length) return "";
    const y = (n: number) => H - (n / peak) * (H - 6);
    return `M0 ${H}${history.map((s) => `L${x(s.turn)} ${y(s.alive)}`).join("")}L${x(history.at(-1)!.turn)} ${H}Z`;
  }, [history, peak, maxTurns]); // eslint-disable-line react-hooks/exhaustive-deps
  const stages = events.filter((e) => e.type === "stage" && e.turn > 0 && e.text.startsWith("New goal"));
  const at = replay.turn ?? liveTurn;

  return (
    <div className="flex items-center gap-4 border-t border-rule bg-white px-4 py-2.5">
      {!RECORDED && <div className="w-36 shrink-0">
        {replay.turn === null ? (
          <>
            <button className="button w-full" disabled={liveTurn === 0} onClick={replay.play}>Replay</button>
            <p className="mt-1 text-center text-xs text-ink-2">from the landing</p>
          </>
        ) : (
          <>
            <button className="button button-main w-full" onClick={replay.live}>Back to live</button>
            <button className="plain-button mt-1 w-full !text-center text-xs" onClick={replay.playing ? replay.stop : replay.play}>
              {replay.playing ? "Stop here" : at >= liveTurn ? "Replay from the landing" : "Play from here"}
            </button>
          </>
        )}
      </div>}
      <div className="relative min-w-0 flex-1">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="block h-[46px] w-full" aria-hidden>
          <path d={area} fill="#cfe4ed" />
          <path d={`M0 ${H}H${W}`} stroke="#9fb2c0" vectorEffect="non-scaling-stroke" />
          {history.filter((s) => s.created > 0).map((s) => (
            <path key={s.turn} d={`M${x(s.turn)} ${H}V${H - 6 - s.created * 5}`} stroke={CREATION} strokeWidth="2.5" vectorEffect="non-scaling-stroke" />
          ))}
          {stages.map((e) => (
            <path key={e.seq} d={`M${x(e.turn)} 0V${H}`} stroke={INK} strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
          ))}
          <path d={`M${x(at)} 0V${H}`} stroke={INK} strokeWidth="2" vectorEffect="non-scaling-stroke" />
        </svg>
        <input
          type="range" min={0} max={maxTurns} value={at} disabled={liveTurn === 0} aria-label="Look back at a turn"
          aria-valuetext={`Turn ${at}`} className="absolute inset-0 h-[46px] w-full cursor-ew-resize opacity-0"
          onChange={(e) => {
            const turn = Math.min(Number(e.target.value), liveTurn);
            if (turn === liveTurn) replay.live();
            else replay.show(turn);
          }}
        />
        <div className="mt-1 flex justify-between gap-3 whitespace-nowrap text-xs text-ink-2">
          <span>{RECORDED ? `Turn ${at}. Drag to any moment.` : replay.turn === null ? "Drag to look back." : `Showing turn ${at}.`}</span>
          <span className="hidden xl:inline">Area: agents alive. <span className="text-creation">Magenta: agents created.</span> Dashed: a goal was met.</span>
          <span>Turn {maxTurns}</span>
        </div>
      </div>
    </div>
  );
}
