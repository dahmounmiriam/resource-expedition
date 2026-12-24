import type { TurnStats } from "./types";

export const round = (v: number) => Math.round(v * 100) / 100;

/**
 * Averages over a few turns, since work comes in bursts.
 * Turns without a value are left out, and a stretch with none at all stays empty instead of reading as zero.
 */
export function smooth(history: TurnStats[], pick: (s: TurnStats) => number | null, window = 8): (number | null)[] {
  return history.map((_, i) => {
    const part = history.slice(Math.max(0, i - window + 1), i + 1).map(pick).filter((v): v is number => v !== null);
    return part.length ? round(part.reduce((sum, v) => sum + v, 0) / part.length) : null;
  });
}
