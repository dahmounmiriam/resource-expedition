"use client";

import { useEffect, useMemo, useRef } from "react";
import { useLooks } from "@/lib/usePersonas";
import { World } from "@/lib/warrior/world";
import type { ViewProps } from "./Universe";

interface Props extends ViewProps {
  gameId: string;
  /** Called when the browser cannot draw in 3D. */
  onFail: () => void;
}

/** Below this many pixels per metre there is only room for a name, and then only for a number. */
const ROOM_FOR_ROLE = 27;
const ROOM_FOR_NAME = 15;

/** Every agent as a warrior, dressed by its own traits and doing what it last did. */
export function Warriors({ gameId, frame, palette, selected, onSelect, layout, visible, fits, onFail }: Props) {
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const labels = useRef(new Map<string, HTMLElement>());
  const world = useRef<World | null>(null);
  const looks = useLooks(gameId, frame);
  const picture = useMemo(() => ({ frame, dots: layout.dots, color: palette.color, looks, selected }), [frame, layout, visible, palette, looks, selected]); // eslint-disable-line react-hooks/exhaustive-deps
  const latest = useRef(picture);
  latest.current = picture;

  useEffect(() => {
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const place = (id: string, x: number, y: number, scale: number, depth: number) => {
      const label = labels.current.get(id);
      if (!label) return;
      const size = Math.min(1, Math.max(0.82, scale / 36));
      const org = id.startsWith("org:");
      if (org && x > 0 && x < stage.current!.clientWidth) {
        // An island near the edge keeps its whole name on the screen.
        const half = (label.offsetWidth * size) / 2 + 6;
        x = Math.max(half, Math.min(stage.current!.clientWidth - half, x));
        if (y > 0) y = Math.max(label.offsetHeight * size + 4, y);
      }
      label.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, ${org ? "-100%" : "0"}) scale(${size.toFixed(3)})`;
      label.style.zIndex = String(org ? 1 : 1000 - Math.round(depth * 4));
      label.dataset.room = scale >= ROOM_FOR_ROLE ? "role" : scale >= ROOM_FOR_NAME ? "name" : "number";
      label.style.visibility = depth > 0.5 ? "visible" : "hidden";
    };
    let w: World;
    try {
      w = new World(canvas.current!, place, still);
    } catch {
      onFail();
      return;
    }
    world.current = w;
    if (process.env.NODE_ENV !== "production") Object.assign(window, { __world: w });
    const settle = () => {
      layout.settle();
      w.freeze();
    };
    const watcher = new ResizeObserver(([entry]) => {
      w.resize(entry!.contentRect.width, entry!.contentRect.height);
      if (still) settle();
    });
    watcher.observe(stage.current!);
    w.resize(stage.current!.clientWidth, stage.current!.clientHeight);
    w.show(latest.current);
    if (still) {
      w.onChange(() => w.render());
      settle();
    }

    let handle = 0;
    let last = performance.now();
    const step = (now: number) => {
      const passed = Math.min(100, Math.max(0, now - last));
      last = now;
      if (layout.moving) {
        // Steps follow the clock, so a slow browser shows fewer frames rather than a slower drift.
        layout.tick(Math.min(12, Math.max(1, Math.round(passed / 12))));
        w.arrange();
      }
      w.tick(passed / 1000);
      handle = requestAnimationFrame(step);
    };
    if (!still) handle = requestAnimationFrame(step);
    return () => {
      cancelAnimationFrame(handle);
      watcher.disconnect();
      w.dispose();
      world.current = null;
    };
  }, [layout]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const w = world.current;
    if (!w) return;
    w.show(picture);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      layout.settle();
      w.arrange();
      w.freeze();
    }
  }, [picture, layout]);

  useEffect(() => {
    if (fits) world.current?.fit();
  }, [fits]);

  const keep = (id: string) => (element: HTMLElement | null) => {
    if (element) labels.current.set(id, element);
    else labels.current.delete(id);
  };
  const names = new Map(frame.teams.map((t) => [t.id, t.name]));
  const orgs = frame.orgs.filter((o) => frame.agents.some((a) => a.alive && a.org === o.id));
  const pressed = useRef({ x: 0, y: 0 });
  const under = (e: { clientX: number; clientY: number }) => {
    const box = canvas.current!.getBoundingClientRect();
    return world.current?.pick(e.clientX - box.left, e.clientY - box.top) ?? null;
  };

  return (
    <div ref={stage} className="relative h-full overflow-hidden" role="group" aria-label="Every agent as a warrior, grouped by organization">
      <canvas
        ref={canvas} aria-hidden className="absolute inset-0 size-full touch-none"
        title="Drag to turn, right-drag to move, scroll to zoom"
        onPointerDown={(e) => { pressed.current = { x: e.clientX, y: e.clientY }; }}
        onPointerMove={(e) => { if (!e.buttons) e.currentTarget.style.cursor = under(e) ? "pointer" : "grab"; }}
        onClick={(e) => {
          // A drag that turned the view is not a choice.
          if (Math.hypot(e.clientX - pressed.current.x, e.clientY - pressed.current.y) < 5) onSelect(under(e));
        }}
      />
      {frame.agents.filter((a) => visible.has(a.id)).map((a) => {
        const hungry = a.alive && a.energy < 20;
        return (
          <button
            key={a.id} ref={keep(a.id)} onClick={() => onSelect(a.id)} aria-pressed={a.id === selected}
            aria-label={`${a.name}, ${a.role}, generation ${a.gen}`}
            title={`${a.name}, ${a.role}. Generation ${a.gen}. ${a.alive ? `Energy ${a.energy}. ${a.action}` : a.state}`}
            className="tag halo absolute left-0 top-0 origin-top whitespace-nowrap text-center font-condensed leading-tight"
          >
            <span className="flex items-center justify-center gap-1 text-[15px] font-semibold">
              <span
                className="grid size-[18px] place-items-center rounded-full border-2 bg-white text-[12px] leading-none"
                style={{ borderColor: a.alive ? palette.color(a.org) : "#8d99a3", textShadow: "none" }}
              >
                {a.gen}
              </span>
              <span className="tag-name">{a.name}</span>
            </span>
            <span className={`tag-role block text-[13px] ${hungry ? "font-semibold text-danger" : "text-ink-2"}`}>{hungry ? "starving" : a.alive ? a.role : a.state}</span>
          </button>
        );
      })}
      {orgs.map((o) => (
        <div
          key={o.id} ref={keep(`org:${o.id}`)}
          className="halo pointer-events-none absolute left-0 top-0 flex origin-bottom items-center gap-2 whitespace-nowrap text-[17px] font-semibold"
        >
          <span className="size-3 rounded-full" style={{ background: palette.color(o.id) }} />
          {names.get(o.id)}
        </div>
      ))}
    </div>
  );
}
