"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { OrgPalette } from "@/lib/colors";
import { RECORDED, SOURCE } from "@/lib/recording";
import type { GameEvent, GameSummary, Picture, WorldEvent } from "@/lib/types";
import { useGame } from "@/lib/useGame";
import { useReplay, type Replay } from "@/lib/useReplay";
import { Agents } from "./Agents";
import { Analytics } from "./Analytics";
import { NewGameDialog, RulesDialog } from "./Dialogs";
import { Feed } from "./Feed";
import { Inspector } from "./Inspector";
import { MapView } from "./MapView";
import { Overview } from "./Overview";
import { Timeline } from "./Timeline";

const VIEWS = ["Agents", "Map", "Analytics"] as const;
const SPEEDS = [0.5, 1, 2, 5, 10, 20];
const PACES = [1, 2, 5, 10];

export function Dashboard() {
  const [games, setGames] = useState<GameSummary[] | null>(null);
  const [gameId, setGameId] = useState<string | null>(null);
  const [view, setView] = useState<(typeof VIEWS)[number]>("Agents");
  const [selected, setSelected] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"new" | "rules" | null>(null);
  const [worldEvents, setWorldEvents] = useState<WorldEvent[]>([]);
  const [stages, setStages] = useState<GameEvent[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  /** Why the first load has not worked yet. It is retried until it does. */
  const [failed, setFailed] = useState<string | null>(null);

  const side = useRef<HTMLElement>(null);

  // On a phone the profile sits below the graph, so bring it into view.
  useEffect(() => {
    if (selected && matchMedia("(max-width: 1023px)").matches) side.current?.scrollIntoView({ behavior: "smooth" });
  }, [selected]);

  const game = useGame(gameId);
  const { meta, status, live } = game;
  const replay = useReplay(gameId, status?.turn ?? 0);
  const frame = replay.turn === null ? live : (replay.frame ?? live);
  const looking = replay.turn !== null && replay.frame !== null;

  // A recording starts by itself, except for people who asked for less motion.
  const { play, show } = replay;
  const loaded = RECORDED && status !== null;
  useEffect(() => {
    if (!loaded) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) show(0);
    else play();
  }, [loaded]); // eslint-disable-line react-hooks/exhaustive-deps

  const say = useCallback((e: unknown) => setNotice(e instanceof Error ? e.message : String(e)), []);
  const refresh = useCallback(() => api.games().then((g) => { setGames(g); return g; }), []);

  const open = useCallback((id: string | null) => {
    setSelected(null);
    setGameId(id);
    history.replaceState(null, "", id ? `#${id}` : location.pathname);
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () => {
      Promise.all([refresh(), api.worldEvents()]).then(
        ([list, kinds]) => {
          setFailed(null);
          setWorldEvents(kinds);
          open((!RECORDED && location.hash.slice(1)) || list[0]?.id || null);
        },
        (e: Error) => {
          setFailed(e.message);
          timer = setTimeout(load, 3000);
        },
      );
    };
    load();
    return () => clearTimeout(timer);
  }, [refresh, open]);

  // A finished or renamed game should read correctly in the list.
  useEffect(() => {
    if (status?.status) refresh().catch(() => undefined);
  }, [status?.status, gameId, refresh]);

  useEffect(() => {
    if (!gameId) return;
    api.events(gameId, { types: "stage", limit: 40 }).then(setStages, () => undefined);
  }, [gameId, live?.stage.index]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 7000);
    return () => clearTimeout(timer);
  }, [notice]);

  const palettes = useRef({ id: "", palette: new OrgPalette() });
  if (gameId && palettes.current.id !== gameId) palettes.current = { id: gameId, palette: new OrgPalette() };
  const palette = palettes.current.palette;
  if (live) palette.update(live);
  if (frame) palette.update(frame);

  const agents = useMemo(() => new Map((frame?.agents ?? []).map((a) => [a.id, a])), [frame]);
  const everyone = useMemo(() => new Map([...(live?.agents ?? []), ...(frame?.agents ?? [])].map((a) => [a.id, a])), [live, frame]);

  const act = (work: Promise<unknown>) => void work.catch(say);
  const created = (p: Picture) => {
    setDialog(null);
    refresh().catch(() => undefined);
    open(p.meta.id);
  };
  const running = status?.status === "running";
  const over = status?.status === "finished";

  if (failed) return <Blank>{failed} This page keeps checking and opens as soon as it answers.</Blank>;
  if (!games) return <Blank>Opening the chart…</Blank>;
  const missing = game.connection === "missing";
  if (!gameId || missing)
    return (
      <Blank>
        <h1 className="text-3xl font-semibold text-ink">{missing ? "There is no such expedition" : "The Resource Expedition"}</h1>
        <p className="mb-5 mt-2 max-w-md">
          {missing
            ? "The link may be old, or the expedition was deleted."
            : "Three founders land on unmapped ground. They decide for themselves whether to explore, build, bargain, or create other agents, who can do the same."}
        </p>
        <div className="flex gap-2">
          <button className="button button-main" onClick={() => setDialog("new")}>Start an expedition</button>
          {missing && games[0] && <button className="button" onClick={() => open(games[0]!.id)}>Open the latest one</button>}
        </div>
        {dialog === "new" && <NewGameDialog onClose={() => setDialog(null)} onCreated={created} />}
      </Blank>
    );
  if (!meta || !status || !frame)
    return <Blank>{game.connection === "lost" ? "The game server is not answering. Trying again…" : "Opening the chart…"}</Blank>;

  return (
    <div className="grid min-h-screen lg:h-screen lg:grid-cols-[17.5rem_minmax(0,1fr)_23.5rem] lg:grid-rows-[auto_minmax(0,1fr)_auto]">
      <aside className="order-3 border-t border-rule bg-white lg:order-none lg:row-span-3 lg:overflow-y-auto lg:border-r lg:border-t-0">
        {!RECORDED && <div className="border-b border-rule p-4 pb-3">
          <div className="flex gap-2">
            <select className="field min-w-0 flex-1" aria-label="Expedition" value={meta.id} onChange={(e) => open(e.target.value)}>
              {!games?.some((g) => g.id === meta.id) && <option value={meta.id}>{meta.name}</option>}
              {games?.map((g) => <option key={g.id} value={g.id}>{g.name}, seed {g.seed}, {g.outcome ?? `turn ${g.turn}`}</option>)}
            </select>
            <button className="button" onClick={() => setDialog("new")}>New</button>
          </div>
        </div>}
        <Overview meta={meta} status={status} frame={frame} palette={palette} connection={game.connection} replaying={looking && !(RECORDED && frame.turn === status.turn)} onSelect={setSelected} />
      </aside>

      <div className="order-1 flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-rule bg-white px-4 py-2.5 lg:order-none lg:col-span-2">
        {RECORDED ? <Player replay={replay} last={status.turn} /> : <><div className="flex gap-2">
          {running ? (
            <button className="button button-main w-24" onClick={() => act(api.pause(meta.id))}>Pause</button>
          ) : (
            <button className="button button-main w-24" disabled={over} onClick={() => { replay.live(); act(api.start(meta.id)); }}>{status.turn === 0 ? "Start" : "Resume"}</button>
          )}
          <button className="button" disabled={running || over} onClick={() => { replay.live(); act(api.step(meta.id)); }}>One turn</button>
          <button
            className="button" title="Starts again with the same seed and rules. This run stays in the list."
            onClick={() => act(api.reset(meta.id).then((p) => { open(p.meta.id); setNotice("Started over with the same seed. The previous run is still in the list."); }))}
          >
            Reset
          </button>
        </div>
        <label className="flex items-center gap-2">Speed
          <select className="field w-36" value={SPEEDS.includes(status.speed) ? status.speed : ""} onChange={(e) => act(api.speed(meta.id, Number(e.target.value)))}>
            {!SPEEDS.includes(status.speed) && <option value="">{status.speed} turns a second</option>}
            {SPEEDS.map((s) => <option key={s} value={s}>{s === 1 ? "1 turn a second" : `${s} turns a second`}</option>)}
          </select>
        </label>
        <button className="button" disabled={over} onClick={() => setDialog("rules")}>Change rules</button>
        <label>
          <span className="sr-only">Cause a world event</span>
          <select
            className="field w-44" disabled={over} value=""
            onChange={(e) => { replay.live(); act(api.inject(meta.id, e.target.value)); }}
          >
            <option value="" disabled>Cause an event</option>
            {worldEvents.map((w) => <option key={w.key} value={w.key} title={w.description}>{w.name}</option>)}
          </select>
        </label></>}
        <p className="text-base font-semibold lg:hidden">Turn {frame.turn}</p>
        <nav className="ml-auto flex gap-5" aria-label="View">
          {VIEWS.map((v) => (
            <button key={v} aria-pressed={v === view} onClick={() => setView(v)} className={`border-b-2 py-1 text-base ${v === view ? "border-ink font-semibold" : "border-transparent text-ink-2 hover:border-rule"}`}>{v}</button>
          ))}
        </nav>
      </div>

      <main className="order-1 h-[70vh] min-h-0 min-w-0 bg-deep lg:order-none lg:h-auto">
        {view === "Agents" && <Agents key={meta.id} gameId={meta.id} frame={frame} palette={palette} selected={selected} onSelect={setSelected} />}
        {view === "Map" && <MapView frame={frame} meta={meta} palette={palette} selected={selected} onSelect={setSelected} />}
        {view === "Analytics" && <Analytics history={game.history.filter((s) => s.turn <= frame.turn)} frame={frame} palette={palette} />}
      </main>

      <aside ref={side} className="order-2 h-[80vh] min-h-0 border-t border-rule bg-white lg:border-t-0 lg:order-none lg:row-span-2 lg:h-auto lg:border-l" aria-label={selected ? "Agent profile" : "Live feed"}>
        {selected ? (
          <Inspector gameId={meta.id} agentId={selected} frame={frame} replaying={looking} agents={everyone} palette={palette} onSelect={setSelected} latest={status.turn} onLatest={replay.live} />
        ) : (
          <Feed events={looking ? replay.events : game.events} agents={agents.size ? everyone : agents} onSelect={setSelected} />
        )}
      </aside>

      <div className="order-1 lg:order-none">
        <Timeline history={game.history} events={stages} liveTurn={status.turn} maxTurns={meta.max_turns} replay={replay} />
      </div>

      {notice && (
        <div role="alert" className="fixed bottom-24 left-1/2 z-50 flex max-w-[90vw] -translate-x-1/2 items-center gap-4 rounded-sm bg-ink px-4 py-2.5 text-white">
          {notice}
          <button className="underline underline-offset-2" onClick={() => setNotice(null)}>Dismiss</button>
        </div>
      )}
      {dialog === "new" && <NewGameDialog onClose={() => setDialog(null)} onCreated={created} />}
      {dialog === "rules" && <RulesDialog gameId={meta.id} rules={meta.rules} onClose={() => setDialog(null)} />}
    </div>
  );
}

/** The controls when there is no server, only one saved game. */
function Player({ replay, last }: { replay: Replay; last: number }) {
  const ended = replay.turn === null || replay.turn >= last;
  return (
    <>
      <div className="flex gap-2">
        <button className="button button-main w-28" onClick={replay.playing ? replay.stop : replay.play}>
          {replay.playing ? "Pause" : ended ? "Play again" : "Play"}
        </button>
        {!ended && <button className="button" onClick={() => replay.show(last)}>Go to the end</button>}
      </div>
      <label className="flex items-center gap-2">Speed
        <select className="field w-36" value={replay.pace} onChange={(e) => replay.setPace(Number(e.target.value))}>
          {PACES.map((p) => <option key={p} value={p}>{p === 1 ? "1 turn a second" : `${p} turns a second`}</option>)}
        </select>
      </label>
      {SOURCE && <a className="underline underline-offset-2" href={SOURCE}>Run your own game</a>}
    </>
  );
}

function Blank({ children }: { children: React.ReactNode }) {
  return <div className="flex min-h-screen flex-col items-start justify-center px-[12vw] text-ink-2">{children}</div>;
}
