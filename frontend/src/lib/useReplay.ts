"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Frame, GameEvent } from "./types";

export interface Replay {
  /** The past turn on screen, or null when following the game live. */
  turn: number | null;
  frame: Frame | null;
  events: GameEvent[];
  playing: boolean;
  /** Turns shown each second. */
  pace: number;
  setPace: (pace: number) => void;
  show: (turn: number) => void;
  play: () => void;
  stop: () => void;
  live: () => void;
}

const PACE = 2;

/** Steps through recorded turns. Every turn is stored, so any moment can be shown exactly as it was. */
export function useReplay(id: string | null, lastTurn: number): Replay {
  const [turn, setTurn] = useState<number | null>(null);
  const [frame, setFrame] = useState<Frame | null>(null);
  const [events, setEvents] = useState<GameEvent[]>([]);
  const [playing, setPlaying] = useState(false);
  const [pace, setPace] = useState(PACE);
  const frames = useRef(new Map<number, Frame>());

  const live = useCallback(() => {
    setTurn(null);
    setPlaying(false);
    setFrame(null);
  }, []);

  useEffect(() => {
    frames.current.clear();
    live();
  }, [id, live]);

  useEffect(() => {
    if (!id || turn === null) return;
    let stale = false;
    const kept = frames.current.get(turn);
    Promise.all([kept ?? api.frame(id, turn), api.events(id, { turn_to: turn, limit: 400 })])
      .then(([picture, past]) => {
        frames.current.set(turn, picture);
        if (stale) return;
        setFrame(picture);
        setEvents(past);
      })
      .catch(() => !stale && live());
    return () => {
      stale = true;
    };
  }, [id, turn, live]);

  useEffect(() => {
    if (!playing || turn === null || frame?.turn !== turn) return;
    if (turn >= lastTurn) return setPlaying(false);
    const timer = setTimeout(() => setTurn(turn + 1), 1000 / pace);
    return () => clearTimeout(timer);
  }, [playing, turn, frame, lastTurn, pace]);

  return {
    turn,
    frame,
    events,
    playing,
    pace,
    setPace,
    show: useCallback((t: number) => {
      setPlaying(false);
      setTurn(t);
    }, []),
    play: useCallback(() => {
      setTurn((t) => (t === null || t >= lastTurn ? 0 : t));
      setPlaying(true);
    }, [lastTurn]),
    stop: useCallback(() => setPlaying(false), []),
    live,
  };
}
