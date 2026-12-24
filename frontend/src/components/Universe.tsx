"use client";

import {
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  ViewportPortal,
  useReactFlow,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import { CREATION, INK, type OrgPalette } from "@/lib/colors";
import type { AgentView, Frame } from "@/lib/types";
import { islands, links, type Dot, type Island, type UniverseLayout } from "@/lib/universe";

type AgentNode = Node<{ agent: AgentView; color: string; leads: boolean; fresh: boolean }, "agent">;
type TieEdge = Edge<{ faded: boolean }, "lineage" | "reports">;

const SIZE = 44;
/** Declared rather than measured: the library forgets measured ones whenever nodes move, and links would blink out. */
const HANDLES = (["source", "target"] as const).map((type) => ({ type, position: Position.Top, x: SIZE / 2, y: SIZE / 2, width: 0, height: 0 }));
const RING = 2 * Math.PI * 20;

const AgentDot = memo(function AgentDot({ data, selected }: NodeProps<AgentNode>) {
  const { agent: a, color, leads, fresh } = data;
  const hungry = a.alive && a.energy < 20;
  return (
    <div
      className="relative"
      style={{ width: SIZE, height: SIZE, opacity: a.alive ? 1 : 0.45 }}
      title={`${a.name}, ${a.role}. Generation ${a.gen}. ${a.alive ? `Energy ${a.energy}. ${a.action}` : a.state}`}
    >
      {fresh && <span className="born absolute inset-0 rounded-full border-2 border-creation" />}
      <svg viewBox="0 0 44 44" className="absolute inset-0 overflow-visible">
        {selected && <circle cx="22" cy="22" r="26" fill="none" stroke={INK} strokeWidth="2" />}
        <circle cx="22" cy="22" r="22" fill="#fff" />
        <circle cx="22" cy="22" r="20" fill="none" stroke="#d9e2e7" strokeWidth="4" />
        {a.alive && (
          <circle
            cx="22" cy="22" r="20" fill="none" stroke={hungry ? "#b42a2b" : color} strokeWidth="4"
            strokeDasharray={`${(Math.min(100, a.energy) / 100) * RING} ${RING}`} transform="rotate(-90 22 22)"
          />
        )}
        <text x="22" y="28" textAnchor="middle" fontSize="18" fontWeight="600" fill={INK} className="font-condensed">
          {a.gen}
        </text>
        {leads && <path d="M35 -5V10M35 -5L48 -0.5L35 4" fill={color} stroke={INK} strokeWidth="1.5" strokeLinejoin="round" />}
        {!a.alive && <path d="M10 34L34 10" stroke={INK} strokeWidth="2" />}
      </svg>
      <div className="halo pointer-events-none absolute left-1/2 top-full mt-1 w-32 -translate-x-1/2 text-center font-condensed leading-tight">
        <div className="text-[15px] font-semibold">{a.name}</div>
        <div className="text-[13px] text-ink-2">{hungry ? "starving" : a.alive ? a.role : a.state}</div>
      </div>
      <Handle type="source" position={Position.Top} isConnectable={false} className="!left-1/2 !top-1/2 !opacity-0" />
      <Handle type="target" position={Position.Top} isConnectable={false} className="!left-1/2 !top-1/2 !opacity-0" />
    </div>
  );
});

/** Stops a line at the edge of the circle it points to. */
function trim(x1: number, y1: number, x2: number, y2: number, by: number): [number, number] {
  const length = Math.hypot(x2 - x1, y2 - y1) || 1;
  return [x2 - ((x2 - x1) / length) * by, y2 - ((y2 - y1) / length) * by];
}

function Lineage({ sourceX: x1, sourceY: y1, targetX: x2, targetY: y2, data }: EdgeProps<TieEdge>) {
  // A gentle bow keeps "created" readable where the pair also has a straight "answers to" line.
  const cx = (x1 + x2) / 2 - (y2 - y1) * 0.16;
  const cy = (y1 + y2) / 2 + (x2 - x1) * 0.16;
  const [ex, ey] = trim(cx, cy, x2, y2, SIZE / 2 + 7);
  const angle = (Math.atan2(ey - cy, ex - cx) * 180) / Math.PI;
  return (
    <g opacity={data?.faded ? 0.25 : 1}>
      <path d={`M${x1} ${y1}Q${cx} ${cy} ${ex} ${ey}`} fill="none" stroke={CREATION} strokeWidth="2" />
      <path d="M-5 -4.5L5 0L-5 4.5Z" fill={CREATION} transform={`translate(${ex} ${ey}) rotate(${angle})`} />
    </g>
  );
}

function Reports({ sourceX, sourceY, targetX, targetY }: EdgeProps<TieEdge>) {
  return <path d={`M${sourceX} ${sourceY}L${targetX} ${targetY}`} stroke={INK} strokeOpacity="0.35" strokeWidth="1.2" fill="none" />;
}

const nodeTypes = { agent: AgentDot };
const edgeTypes = { lineage: Lineage, reports: Reports };

const DEPTHS = [
  { r: 84, fill: "#e6f1f5" },
  { r: 66, fill: "#cfe4ed" },
  { r: 50, fill: "#b3d3e1" },
];

function Blob({ dots, bridges, r, fill }: { dots: Dot[]; bridges: [Dot, Dot][]; r: number; fill: string }) {
  return (
    <>
      {bridges.map(([a, b]) => (
        <line key={a.id + b.id} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={fill} strokeWidth={r * 1.7} strokeLinecap="round" />
      ))}
      {dots.map((d) => (
        <circle key={d.id} cx={d.x} cy={d.y} r={r} fill={fill} />
      ))}
    </>
  );
}

/** Organizations as islands: contour bands around the members, buff land, darker ground for nested teams. */
function Sea({ islands, alliances }: { islands: Island[]; alliances: [string, string][] }) {
  const at = new Map(islands.map((i) => [i.org, i]));
  /** The two members of different islands that lie closest, so an alliance runs coast to coast. */
  const nearest = (a: Island, b: Island): [Dot, Dot] => {
    const pairs = a.shore.flatMap((p) => b.shore.map((q): [Dot, Dot] => [p, q]));
    const gap = ([p, q]: [Dot, Dot]) => Math.hypot(p.x - q.x, p.y - q.y);
    return pairs.reduce((best, pair) => (gap(pair) < gap(best) ? pair : best));
  };
  return (
    <svg className="pointer-events-none absolute left-0 top-0 overflow-visible" width="1" height="1" style={{ zIndex: -1 }} aria-hidden>
      {DEPTHS.map(({ r, fill }) => (
        <g key={r}>
          {islands.map((i) => (
            <Blob key={i.org} dots={i.shore} bridges={i.bridges} r={r} fill={fill} />
          ))}
        </g>
      ))}
      {alliances.map(([a, b]) => {
        const [from, to] = [at.get(a), at.get(b)];
        if (!from || !to) return null;
        const [p, q] = nearest(from, to);
        return (
          <line key={a + b} x1={p.x} y1={p.y} x2={q.x} y2={q.y} stroke={INK} strokeWidth="3" strokeDasharray="2 9" strokeLinecap="round" />
        );
      })}
      {islands.map((i) => (
        <g key={i.org}>
          <Blob dots={i.shore} bridges={i.bridges} r={37.5} fill="#7f94a3" />
          <Blob dots={i.shore} bridges={i.bridges} r={36} fill="#f4e9c4" />
          {i.inner.map((t) => (
            <Blob key={t.team} dots={t.dots} bridges={t.bridges} r={31} fill="#e9d8a0" />
          ))}
        </g>
      ))}
    </svg>
  );
}

export interface ViewProps {
  frame: Frame;
  palette: OrgPalette;
  selected: string | null;
  onSelect: (id: string | null) => void;
  /** Already holds everyone in `visible`. The view only moves it along. */
  layout: UniverseLayout;
  visible: Set<string>;
  /** Goes up each time the viewer asks to see everyone. */
  fits: number;
}

function Graph({ frame, palette, selected, onSelect, layout, visible, fits }: ViewProps) {
  const [, redraw] = useState(0);
  const flow = useReactFlow();
  const stage = useRef<HTMLDivElement>(null);
  /** Set once the viewer pans or zooms; the view then stays where they put it. */
  const moved = useRef(false);

  /** Moves the view a share of the way toward showing everyone. Returns true once it is there. */
  const follow = (share: number): boolean => {
    const { clientWidth: width = 0, clientHeight: height = 0 } = stage.current ?? {};
    if (moved.current || !width || !height) return true;
    const goal = layout.view(width, height);
    const now = flow.getViewport();
    const near = Math.abs(goal.x - now.x) + Math.abs(goal.y - now.y) < 2 && Math.abs(goal.zoom - now.zoom) < 0.004;
    const part = near ? 1 : share;
    void flow.setViewport({
      x: now.x + (goal.x - now.x) * part, y: now.y + (goal.y - now.y) * part, zoom: now.zoom + (goal.zoom - now.zoom) * part,
    });
    return near;
  };

  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      layout.settle();
      redraw((n) => n + 1);
      follow(1);
      return;
    }
    let handle = 0;
    let last = performance.now();
    const animate = (now: number) => {
      // Steps follow the clock, so a slow browser shows fewer frames rather than a slower drift.
      const passed = Math.max(0, now - last);
      last = now;
      const active = layout.moving && layout.tick(Math.min(12, Math.max(1, Math.round(passed / 12))));
      if (active) redraw((n) => n + 1);
      const arrived = follow(1 - Math.exp(-passed / 160));
      if (active || !arrived) handle = requestAnimationFrame(animate);
    };
    handle = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(handle);
  }, [layout, frame, visible]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    moved.current = false;
    follow(1);
  }, [fits]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const watcher = new ResizeObserver(() => follow(1));
    if (stage.current) watcher.observe(stage.current);
    return () => watcher.disconnect();
  }, [layout]); // eslint-disable-line react-hooks/exhaustive-deps

  const leaders = useMemo(() => new Set(frame.teams.filter((t) => t.active).map((t) => t.leader)), [frame]);
  const nodes: AgentNode[] = frame.agents.flatMap((agent) => {
    const dot = layout.dots.get(agent.id);
    if (!dot) return [];
    return [{
      id: agent.id, type: "agent" as const, position: { x: dot.x - SIZE / 2, y: dot.y - SIZE / 2 }, selected: agent.id === selected,
      width: SIZE, height: SIZE, handles: HANDLES, draggable: false,
      ariaLabel: `${agent.name}, ${agent.role}, generation ${agent.gen}`,
      data: {
        agent, color: palette.color(agent.org), leads: leaders.has(agent.id),
        fresh: agent.gen > 0 && frame.turn - agent.born <= 1,
      },
    }];
  });
  const { lineage, reports } = links(frame, visible);
  const edges: TieEdge[] = [
    ...reports.map(([a, b]) => ({ id: `r${a}`, source: a, target: b, type: "reports" as const })),
    ...lineage.map(([a, b]) => ({
      id: `l${b}`, source: a, target: b, type: "lineage" as const,
      data: { faded: selected !== null && a !== selected && b !== selected },
    })),
  ];
  const sea = islands(frame, layout.dots);
  const names = new Map(frame.teams.map((t) => [t.id, t.name]));

  return (
    <div ref={stage} className="h-full">
      <ReactFlow
        nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
        onInit={() => follow(1)} minZoom={0.2} maxZoom={2}
        nodesConnectable={false} nodesDraggable={false} elementsSelectable
        onNodeClick={(_, node) => onSelect(node.id)} onPaneClick={() => onSelect(null)}
        onNodesChange={(changes) => {
          // Enter on a focused agent arrives here.
          for (const c of changes) if (c.type === "select" && c.selected) onSelect(c.id);
        }}
        onMoveStart={(event) => { if (event) moved.current = true; }}
        aria-label="Every agent, grouped by organization"
      >
        <ViewportPortal>
          <Sea islands={sea} alliances={frame.alliances} />
          {sea.map((i) => (
            <div
              key={i.org}
              className="pointer-events-none absolute flex -translate-x-1/2 -translate-y-full items-center gap-2 whitespace-nowrap text-[17px] font-semibold"
              style={{ left: i.label.x, top: i.label.y }}
            >
              <span className="size-3 rounded-full" style={{ background: palette.color(i.org) }} />
              {names.get(i.org)}
            </div>
          ))}
        </ViewportPortal>
      </ReactFlow>
    </div>
  );
}

/** The flat chart: agents as circles. */
export function Universe(props: ViewProps) {
  return (
    <ReactFlowProvider>
      <Graph {...props} />
    </ReactFlowProvider>
  );
}
