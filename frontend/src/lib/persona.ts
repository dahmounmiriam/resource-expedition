/** Turns what an agent is into how it looks. Everything visible on a warrior stands for something true about the agent. */

export interface Traits {
  skills: Record<string, number>;
  tools: string[];
  personality: Record<string, number>;
}

export type Calling = "knight" | "ranger" | "raider" | "mason" | "captain" | "herald";
export type Weapon = "spear" | "axe" | "pick" | "hammer" | "sword" | "staff" | "bow";

export interface Look {
  seed: number;
  /** The kind of warrior, from the agent's best skill. */
  calling: Calling;
  bestSkill: string;
  /** In hand: a tool the agent carries, or what its calling fights with when it has none. */
  weapon: Weapon;
  /** Other tools it carries, strapped to its back. */
  spare: Weapon | null;
  /** Careful agents carry one; the more careful, the bigger. */
  shield: "none" | "round" | "kite";
  /** Sociable agents show their face. */
  faceShown: boolean;
  /** Ambition, from 0 to 1: height of the plume or horns. */
  plume: number;
  /** Ambitious agents wear gilded armour. */
  gilded: boolean;
  /** Loyalty, from 0 to 1: how much of the outfit is in the organization's colour. */
  colours: number;
  satchel: boolean;
  compass: boolean;
  seal: boolean;
  /** Chance details, so that no two agents look alike. */
  slight: boolean;
  bulk: number;
  height: number;
  skin: string;
  hair: string;
  hairStyle: "short" | "long" | "braid" | "bald";
  beard: "none" | "short" | "full";
  eyes: string;
  scar: boolean;
}

const CALLING: Record<string, Calling> = {
  combat: "knight", scouting: "ranger", gathering: "raider", building: "mason", strategy: "captain", diplomacy: "herald",
};
const TOOL_WEAPON: [string, Weapon][] = [["spear", "spear"], ["axe", "axe"], ["pickaxe", "pick"], ["toolkit", "hammer"]];
/** The tool each calling reaches for first. */
const FAVOURITE: Record<Calling, Weapon[]> = {
  knight: ["spear"], ranger: ["spear"], raider: ["axe", "pick"], mason: ["hammer", "axe"], captain: ["spear"], herald: ["spear"],
};
const OWN: Record<Calling, Weapon> = {
  knight: "sword", ranger: "bow", raider: "sword", mason: "sword", captain: "sword", herald: "staff",
};

const SKIN = ["#f0c6a4", "#e3ad85", "#cf9368", "#b27650", "#8d5a3a", "#6b4129", "#4c2f20"];
const HAIR = ["#1d1714", "#3a2417", "#5f3a1f", "#8f5a2b", "#b98a4a", "#7a2f17", "#8b8782", "#d8d3ca"];
const EYES = ["#3b2a1c", "#5a3d22", "#4d6b3c", "#3f6f8f", "#5f7480"];

/** A repeatable stream of numbers from 0 to 1 for one agent. */
export function randomFrom(text: string): () => number {
  let h = 2166136261;
  for (const c of text) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    h ^= h >>> 16;
    return (h >>> 0) / 4294967296;
  };
}

/** The same agent always looks the same. `key` should name both the game and the agent. */
export function lookOf(key: string, traits: Traits): Look {
  const next = randomFrom(key);
  const pick = <T,>(list: T[]): T => list[Math.floor(next() * list.length)]!;
  const { skills, tools, personality: p } = traits;
  const bestSkill = Object.keys(CALLING).reduce((best, s) => ((skills[s] ?? 0) > (skills[best] ?? 0) ? s : best), "combat");
  const calling = CALLING[bestSkill]!;
  const armed = TOOL_WEAPON.filter(([tool]) => tools.includes(tool)).map(([, weapon]) => weapon);
  const weapon = FAVOURITE[calling].find((w) => armed.includes(w)) ?? armed[0] ?? OWN[calling];
  const caution = p.caution ?? 0.5;
  const strength = ((skills.combat ?? 0) + (skills.gathering ?? 0) + (skills.building ?? 0)) / 2;
  const slight = next() < 0.45;
  return {
    seed: Math.floor(next() * 1e6),
    calling,
    bestSkill,
    weapon,
    spare: armed.find((w) => w !== weapon) ?? null,
    shield: weapon === "bow" || caution < 0.45 ? "none" : caution < 0.65 ? "round" : "kite",
    faceShown: calling !== "knight" || (p.sociability ?? 0.5) >= 0.5,
    plume: p.ambition ?? 0.5,
    gilded: (p.ambition ?? 0.5) > 0.6,
    colours: p.loyalty ?? 0.5,
    satchel: tools.includes("satchel"),
    compass: tools.includes("compass"),
    seal: tools.includes("seal"),
    slight,
    bulk: (slight ? 0.92 : 1) + Math.min(0.16, strength * 0.12) + (next() - 0.5) * 0.06,
    height: (slight ? 0.96 : 1) + (next() - 0.5) * 0.08,
    skin: pick(SKIN),
    hair: pick(HAIR),
    hairStyle: slight ? pick(["long", "braid", "short", "braid"]) : pick(["short", "short", "long", "bald"]),
    beard: slight ? "none" : pick(["none", "short", "full", "full"]),
    eyes: pick(EYES),
    scar: next() < 0.25,
  };
}

const TITLE: Record<Calling, string> = {
  knight: "Knight", ranger: "Ranger", raider: "Wildlander", mason: "Mason", captain: "Captain", herald: "Herald",
};
const WEAPON: Record<Weapon, string> = {
  spear: "a spear", axe: "a war axe", pick: "a war pick", hammer: "a war hammer", sword: "a sword", staff: "a herald's staff", bow: "a bow",
};

/** What the outfit says about the agent, in words. */
export function describe(look: Look): { title: string; reasons: string[] } {
  const carried = [
    look.spare && WEAPON[look.spare], look.satchel && "a satchel", look.compass && "a compass", look.seal && "a seal",
  ].filter(Boolean) as string[];
  const reasons = [
    `Dressed as a ${TITLE[look.calling].toLowerCase()} because ${look.bestSkill} is its best skill.`,
    `Fights with ${WEAPON[look.weapon]}${carried.length ? `, and carries ${carried.join(", ").replace(/, ([^,]*)$/, " and $1")}` : ""}.`,
  ];
  if (look.shield !== "none") reasons.push(look.shield === "kite" ? "Tall shield: very cautious." : "Round shield: cautious.");
  if (look.gilded) reasons.push("Gilded armour: ambitious.");
  if (!look.faceShown) reasons.push("Closed helmet: keeps to itself.");
  return { title: TITLE[look.calling], reasons };
}

export type Move = "idle" | "march" | "chop" | "hammer" | "guard" | "strike" | "rest" | "hail";

/** The movement that matches the last thing the engine recorded an agent doing. */
export function moveOf(action: string, alive: boolean): Move {
  if (!alive) return "rest";
  const kind = action.split(":")[0]!.trim();
  if (kind === "move") return "march";
  if (kind === "gather") return "chop";
  if (kind === "build" || kind === "work site" || kind === "found") return "hammer";
  if (kind === "guard") return "guard";
  if (kind === "attack" || kind === "raid") return "strike";
  if (kind === "rest" || kind === "eat") return "rest";
  if (kind === "spawn") return "hail";
  return "idle";
}
