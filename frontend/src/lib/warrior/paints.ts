import { GRAIN, type Paint } from "./sculpt";

const metal = (color: string, rough: number): Paint => ({ color, rough, metal: 0.95, grain: GRAIN.steel });

export const STEEL = metal("#c3ccd3", 0.3);
export const IRON = metal("#717b84", 0.42);
export const GOLD = metal("#e2ad48", 0.28);
export const BRONZE = metal("#b98350", 0.34);
export const EDGE = metal("#eef3f6", 0.16);
export const MAIL: Paint = { color: "#929ca5", rough: 0.42, metal: 0.85, grain: GRAIN.mail };
export const TEAM: Paint = { color: "#ffffff", rough: 0.86, metal: 0, grain: GRAIN.cloth, team: 1 };
export const TEAM_DEEP: Paint = { ...TEAM, color: "#8f8f8f" };
export const TEAM_ENAMEL: Paint = { color: "#ffffff", rough: 0.38, metal: 0.1, grain: GRAIN.leather, team: 1 };
export const LINEN: Paint = { color: "#d9ccae", rough: 0.92, metal: 0, grain: GRAIN.cloth };
export const IVORY: Paint = { color: "#f3ead6", rough: 0.45, metal: 0.05, grain: GRAIN.leather };
export const WOOL: Paint = { color: "#5d5448", rough: 0.95, metal: 0, grain: GRAIN.cloth };
export const SLATE: Paint = { color: "#3c4652", rough: 0.93, metal: 0, grain: GRAIN.cloth };
export const LEATHER: Paint = { color: "#7d5231", rough: 0.68, metal: 0, grain: GRAIN.leather };
export const HIDE: Paint = { color: "#4a3222", rough: 0.72, metal: 0, grain: GRAIN.leather };
export const WOOD: Paint = { color: "#8a6038", rough: 0.7, metal: 0, grain: GRAIN.wood };
export const DARK: Paint = { color: "#0b0d10", rough: 0.9, metal: 0, grain: GRAIN.plain };
export const WAX: Paint = { color: "#a3262a", rough: 0.35, metal: 0, grain: GRAIN.plain };
export const fur = (color: string): Paint => ({ color, rough: 1, metal: 0, grain: GRAIN.fur });
export const skin = (color: string): Paint => ({ color, rough: 0.58, metal: 0, grain: GRAIN.skin });
