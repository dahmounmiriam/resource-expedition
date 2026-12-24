"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api } from "@/lib/api";
import { limits, patchOf, read, RULE_SECTIONS, type Field } from "@/lib/rules";
import type { Picture, Provider, RulesInfo, RuleTree, RuleValue } from "@/lib/types";

function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref} onClose={onClose} aria-label={title}
      className="m-auto max-h-[92vh] w-[min(46rem,94vw)] overflow-y-auto rounded-md border border-ink bg-white p-0 text-ink"
    >
      <div className="sticky top-0 z-10 flex items-center justify-between border-b border-rule bg-white px-5 py-3">
        <h2 className="text-lg font-semibold">{title}</h2>
        <button className="button h-8" onClick={() => ref.current?.close()}>Close</button>
      </div>
      {children}
    </dialog>
  );
}

function RuleFields({ info, values, set, live }: {
  info: RulesInfo; values: Record<string, RuleValue>; set: (path: string, value: RuleValue) => void; live: boolean;
}) {
  return RULE_SECTIONS.map((section) => {
    const fields = section.fields.filter((f) => !live || info.live.includes(f.path.split(".")[0]!));
    if (!fields.length) return null;
    return (
      <fieldset key={section.title} className="border-t border-rule px-5 py-4">
        <legend className="float-left mb-3 w-full font-semibold">
          {section.title}
          {section.note && <span className="block font-normal text-ink-2">{section.note}</span>}
        </legend>
        <div className="clear-both grid gap-x-6 gap-y-3 sm:grid-cols-2">
          {fields.map((f) => <RuleField key={f.path} field={f} value={values[f.path] ?? null} set={(v) => set(f.path, v)} range={limits(info.schema, f.path)} />)}
        </div>
      </fieldset>
    );
  });
}

function RuleField({ field: f, value, set, range }: { field: Field; value: RuleValue; set: (v: RuleValue) => void; range: { min?: number; max?: number } }) {
  if (f.kind === "switch")
    return (
      <label className="flex items-center gap-2">
        <input type="checkbox" className="size-4 accent-ink" checked={Boolean(value)} onChange={(e) => set(e.target.checked)} /> {f.label}
      </label>
    );
  if (f.kind === "choice")
    return (
      <label className="grid grid-cols-[1fr_9rem] items-center gap-3">
        <span>{f.label}</span>
        <select className="field" value={String(value)} onChange={(e) => set(e.target.value)}>
          {f.choices!.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
      </label>
    );
  const text = [f.hint, range.max !== undefined ? `${range.min ?? 0} to ${range.max}` : ""].filter(Boolean)[0];
  return (
    <label className="grid grid-cols-[1fr_5.5rem] items-center gap-3">
      <span>{f.label}{text && <span className="block text-xs text-ink-2">{text}</span>}</span>
      <input
        type="number" required step="any" min={range.min} max={range.max} className="field tabular text-right"
        value={value === null ? "" : Number(value)} onChange={(e) => set(e.target.value === "" ? null : Number(e.target.value))}
      />
    </label>
  );
}

const PATHS = RULE_SECTIONS.flatMap((s) => s.fields.map((f) => f.path));
const pick = (tree: RuleTree) => Object.fromEntries(PATHS.map((p) => [p, read(tree, p) ?? null])) as Record<string, RuleValue>;

export function NewGameDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (p: Picture) => void }) {
  const [info, setInfo] = useState<RulesInfo | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [values, setValues] = useState<Record<string, RuleValue>>({});
  const [name, setName] = useState("The Resource Expedition");
  const [seed, setSeed] = useState("");
  const [mind, setMind] = useState({ provider: "mock", model: "", agents: 4, calls: 300 });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([api.rules(), api.providers()]).then(
      ([r, p]) => {
        setInfo(r);
        setValues(pick(r.defaults));
        setProviders(p);
      },
      (e: Error) => setError(e.message),
    );
  }, []);

  const provider = providers.find((p) => p.provider === mind.provider);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!info) return;
    setBusy(true);
    setError(null);
    const rules = patchOf(info.defaults, values);
    if (mind.provider !== "mock")
      rules.mind = { provider: mind.provider, model: mind.model || null, llm_agents_per_turn: mind.agents, max_calls: mind.calls };
    try {
      onCreated(await api.create({ name: name.trim(), seed: seed === "" ? null : Number(seed), rules }));
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Dialog title="New expedition" onClose={onClose}>
      <form onSubmit={submit}>
        <div className="grid gap-4 px-5 py-4 sm:grid-cols-[1fr_12rem]">
          <label className="block">Name
            <input className="field mt-1" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="block">Seed
            <input className="field tabular mt-1" type="number" min={0} max={2147483647} placeholder="Random" value={seed} onChange={(e) => setSeed(e.target.value)} />
          </label>
          <p className="text-ink-2 sm:col-span-2">
            The seed shapes the land and the founders. With the built-in reasoner, the same seed and rules play out the same way every time.
          </p>
        </div>

        <fieldset className="border-t border-rule px-5 py-4">
          <legend className="float-left mb-2 w-full font-semibold">How agents reason</legend>
          <div className="clear-both space-y-2">
            {providers.map((p) => (
              <label key={p.provider} className="flex items-baseline gap-2">
                <input type="radio" name="provider" className="accent-ink" checked={mind.provider === p.provider} onChange={() => setMind({ ...mind, provider: p.provider, model: "" })} />
                <span><span className="font-medium">{p.label}</span> <span className="text-ink-2">{p.note}{!p.ready && ". Not set up yet"}</span></span>
              </label>
            ))}
          </div>
          {provider && provider.provider !== "mock" && (
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              <label>Model
                <input className="field mt-1" value={mind.model} placeholder={provider.default_model ?? ""} onChange={(e) => setMind({ ...mind, model: e.target.value })} />
              </label>
              <label>Agents asking per turn
                <input className="field tabular mt-1" type="number" min={0} max={100} required value={mind.agents} onChange={(e) => setMind({ ...mind, agents: Number(e.target.value) })} />
              </label>
              <label>Calls allowed in this game
                <input className="field tabular mt-1" type="number" min={0} required value={mind.calls} onChange={(e) => setMind({ ...mind, calls: Number(e.target.value) })} />
              </label>
              <p className="text-ink-2 sm:col-span-3">
                The agents with most at stake ask the model. The others, and any agent whose call fails, use the built-in reasoner.
                {provider.provider !== "ollama" && " Calls are billed to the account whose key the server holds."}
              </p>
            </div>
          )}
        </fieldset>

        {info && <RuleFields info={info} values={values} live={false} set={(path, value) => setValues((v) => ({ ...v, [path]: value }))} />}
        <Footer error={error} busy={busy || !info} label="Create expedition" />
      </form>
    </Dialog>
  );
}

export function RulesDialog({ gameId, rules, onClose }: { gameId: string; rules: RuleTree; onClose: () => void }) {
  const [info, setInfo] = useState<RulesInfo | null>(null);
  const [values, setValues] = useState(() => pick(rules));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.rules().then(setInfo, (e: Error) => setError(e.message));
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const patch = patchOf(rules, values);
    if (!Object.keys(patch).length) return onClose();
    setBusy(true);
    try {
      await api.changeRules(gameId, patch);
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Dialog title="Rules of this game" onClose={onClose}>
      <form onSubmit={submit}>
        <p className="px-5 py-3 text-ink-2">Changes apply from the next turn. Lowering a limit does not remove agents that already exist.</p>
        {info && <RuleFields info={info} values={values} live set={(path, value) => setValues((v) => ({ ...v, [path]: value }))} />}
        <Footer error={error} busy={busy || !info} label="Change rules" />
      </form>
    </Dialog>
  );
}

function Footer({ error, busy, label }: { error: string | null; busy: boolean; label: string }) {
  return (
    <div className="sticky bottom-0 flex items-center justify-between gap-4 border-t border-rule bg-white px-5 py-3">
      <p className="text-danger" role="alert">{error}</p>
      <button className="button button-main shrink-0" disabled={busy}>{label}</button>
    </div>
  );
}
