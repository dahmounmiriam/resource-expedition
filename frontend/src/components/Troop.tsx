"use client";

import { useEffect, useRef } from "react";
import { useLooks } from "@/lib/usePersonas";
import type { Frame } from "@/lib/types";
import { Field, type Post } from "@/lib/warrior/field";

interface Props {
  gameId: string;
  frame: Frame;
  posts: Post[];
  /** The map's own drawing area, in chart units: left, top, width and height. */
  box: [number, number, number, number];
  onReady: (ready: boolean) => void;
}

/** A see-through layer of warriors over the map. Clicks go through to the map below. */
export default function Troop({ gameId, frame, posts, box, onReady }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const field = useRef<Field | null>(null);
  const looks = useLooks(gameId, frame);
  const latest = useRef({ posts, looks });
  latest.current = { posts, looks };
  const shape = box.join();

  useEffect(() => {
    const surface = canvas.current!;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let f: Field;
    try {
      f = new Field(surface, still);
    } catch {
      return;
    }
    field.current = f;
    const fit = () => {
      const { clientWidth: w, clientHeight: h } = surface;
      if (!w || !h) return;
      // The map is centred and scaled to fit, so the canvas shows a bit more than the map on one axis.
      const [x, y, bw, bh] = shape.split(",").map(Number) as [number, number, number, number];
      const scale = Math.min(w / bw, h / bh);
      f.frame(w, h, { x: x + bw / 2 - w / scale / 2, y: y + bh / 2 - h / scale / 2, w: w / scale, h: h / scale });
      f.tick(0);
    };
    const watcher = new ResizeObserver(fit);
    watcher.observe(surface);
    fit();
    f.show(latest.current.posts, latest.current.looks);
    onReady(true);
    let handle = 0;
    let last = performance.now();
    const step = (now: number) => {
      f.tick(Math.min(0.1, Math.max(0, (now - last) / 1000)));
      last = now;
      handle = requestAnimationFrame(step);
    };
    if (!still) handle = requestAnimationFrame(step);
    return () => {
      cancelAnimationFrame(handle);
      watcher.disconnect();
      f.dispose();
      field.current = null;
      onReady(false);
    };
  }, [shape]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    field.current?.show(posts, looks);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) field.current?.tick(0);
  }, [posts, looks]);

  return <canvas ref={canvas} aria-hidden className="pointer-events-none absolute inset-0 size-full" />;
}
