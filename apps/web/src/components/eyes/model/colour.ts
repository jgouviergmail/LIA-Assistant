/** Colours of the web, read as light. */

/** One channel of a web colour (`#rrggbb`), as light. */
function linear(hex: string, at: number): number {
  const value = parseInt(hex.slice(at, at + 2), 16) / 255;
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

export const linearColour = (hex: string): [number, number, number] => [
  linear(hex, 1),
  linear(hex, 3),
  linear(hex, 5),
];
