/** Reads the survey bitmask: bit (y * width + x) is set when somebody has seen the tile. */
export function surveyed(fog: string, width: number, height: number): boolean[] {
  const bits = new Array<boolean>(width * height).fill(false);
  for (let i = 0; i < fog.length; i++) {
    const nibble = parseInt(fog[fog.length - 1 - i]!, 16);
    for (let b = 0; b < 4; b++) {
      const index = i * 4 + b;
      if (nibble & (1 << b) && index < bits.length) bits[index] = true;
    }
  }
  return bits;
}

/** The outline between tiles where `inside` holds and tiles where it does not, as one SVG path. */
export function outline(width: number, height: number, cell: number, inside: (x: number, y: number) => boolean): string {
  const at = (x: number, y: number) => x >= 0 && y >= 0 && x < width && y < height && inside(x, y);
  let path = "";
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) {
      if (!at(x, y)) continue;
      const [l, t, r, b] = [x * cell, y * cell, (x + 1) * cell, (y + 1) * cell];
      if (!at(x, y - 1)) path += `M${l} ${t}H${r}`;
      if (!at(x, y + 1)) path += `M${l} ${b}H${r}`;
      if (!at(x - 1, y)) path += `M${l} ${t}V${b}`;
      if (!at(x + 1, y)) path += `M${r} ${t}V${b}`;
    }
  return path;
}
