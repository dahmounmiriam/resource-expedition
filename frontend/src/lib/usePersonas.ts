"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { lookOf, type Look, type Traits } from "./persona";
import type { Frame } from "./types";

/** How every agent looks. Asked for again only when someone unknown turns up, since looks never change. */
export function useLooks(gameId: string, frame: Frame): Map<string, Look> {
  const [traits, setTraits] = useState<Record<string, Traits>>({});
  const made = useRef(new Map<string, Look>());
  const unknown = frame.agents.some((a) => !traits[a.id]);
  const [attempt, retry] = useState(0);

  useEffect(() => {
    if (!unknown) return;
    let stale = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    api.personas(gameId).then(
      (all) => !stale && setTraits(all),
      () => { if (!stale) timer = setTimeout(() => retry((n) => n + 1), 1500); },
    );
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [gameId, unknown, frame.turn, attempt]);

  return useMemo(() => {
    for (const [id, t] of Object.entries(traits)) if (!made.current.has(id)) made.current.set(id, lookOf(`${gameId}/${id}`, t));
    return new Map(made.current);
  }, [gameId, traits]);
}
