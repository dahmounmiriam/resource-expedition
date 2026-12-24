import type { Frame } from "./types";

/**
 * Colours for organizations, in an order checked for colour-blind separation.
 * Magenta is left out on purpose: it always means "an agent created an agent".
 */
export const ORG_COLORS = ["#257de0", "#f47230", "#00b894", "#6a4ce2", "#f2a600", "#008a17"];
export const NO_ORG = "#6d7d8c";
export const CREATION = "#a61e6c";
export const INK = "#16283c";

/** Gives each organization a colour it keeps for as long as it exists. */
export class OrgPalette {
  private slots = new Map<string, number>();

  /**
   * No two organizations in one frame share a colour. Unused colours go first, then those of organizations that are gone.
   * Looking back can bring a gone organization face to face with whoever took its colour; the later one then moves.
   */
  update(frame: Frame): void {
    const taken = new Set<number>();
    const waiting: string[] = [];
    for (const { id } of frame.orgs) {
      const slot = this.slots.get(id);
      if (slot === undefined || taken.has(slot)) waiting.push(id);
      else taken.add(slot);
    }
    const used = new Set(this.slots.values());
    for (const id of waiting) {
      const all = ORG_COLORS.map((_, slot) => slot).filter((slot) => !taken.has(slot));
      const slot = all.find((s) => !used.has(s)) ?? all[0] ?? ORG_COLORS.length;
      this.slots.set(id, slot);
      taken.add(slot);
      used.add(slot);
    }
  }

  /** Beyond the last colour, organizations share grey and are told apart by name. */
  color = (org: string | null): string => (org === null ? NO_ORG : (ORG_COLORS[this.slots.get(org) ?? ORG_COLORS.length] ?? NO_ORG));
}
