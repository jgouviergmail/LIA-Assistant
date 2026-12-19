/**
 * What each material of the props is made of: how it answers the light, its colour, the
 * colour it turns to in its thin, deep or shaded part, and its gloss. Colours are linear.
 */

/** How the shader treats a material; the numbers are the ones it compares. */
export const PROP_KINDS = {
  /** Varnished toy paint. */
  paint: 0,
  /** Knitted wool; its coordinates count stitches. */
  wool: 1,
  /** Faceted ice; its second coordinate is the height in the crystal. */
  ice: 2,
  water: 3,
  cloud: 4,
  /** Gives light: the sun, lightning, a spark. */
  glow: 5,
  /** A flat card with a soft round edge: mist, breath, a halo. */
  mist: 6,
  /** A line of wind; its first coordinate runs along it. */
  gust: 7,
  /** Thin and lit through: a leaf, a sail of cloth. */
  thin: 8,
} as const;

export interface PropPaint {
  readonly kind: keyof typeof PROP_KINDS;
  readonly colour: string;
  readonly turned: string;
  readonly gloss: number;
}

const paint = (
  kind: PropPaint['kind'],
  colour: string,
  turned: string,
  gloss: number
): PropPaint => ({ kind, colour, turned, gloss });

/** Every material the file of props may name (`PROP_MATERIALS`, `export_bip3d.py`). */
export const PROP_PAINTS: Readonly<Record<string, PropPaint>> = {
  cloth: paint('thin', '#17838c', '#0c5f6b', 0.5),
  'cloth-light': paint('thin', '#f6ead0', '#dcc79b', 0.4),
  'cloth-lining': paint('thin', '#0f5c66', '#0a424c', 0.15),
  brass: paint('paint', '#d9a03a', '#a66f1c', 1),
  metal: paint('paint', '#aeb6c4', '#7d8695', 1),
  cloud: paint('cloud', '#ffffff', '#9fb4cb', 0),
  bolt: paint('glow', '#ffe26a', '#ff9d1c', 0.4),
  sun: paint('glow', '#ffd95a', '#ff9a24', 0.5),
  ray: paint('glow', '#ffc53d', '#ff9120', 0.3),
  water: paint('water', '#e6f7ff', '#2f97e6', 1),
  snow: paint('ice', '#ffffff', '#a9d6f5', 0.5),
  gust: paint('gust', '#a9c3d6', '#a9c3d6', 0),
  leaf: paint('thin', '#7cbb3c', '#4d8f2a', 0.5),
  'leaf-under': paint('thin', '#8fc656', '#5c9a35', 0.25),
  'leaf-rib': paint('paint', '#b4d878', '#7cae46', 0.3),
  frost: paint('ice', '#ffffff', '#b9dff5', 0.4),
  ice: paint('ice', '#f2fcff', '#4fb4ea', 1),
  wool: paint('wool', '#14818a', '#0b5762', 0),
  'wool-light': paint('wool', '#f7ecd4', '#c9b489', 0),
  paper: paint('thin', '#f0604f', '#b93a30', 0.25),
  'paper-light': paint('thin', '#ffe3c4', '#e2ab85', 0.25),
  wood: paint('paint', '#e9c48f', '#a9743f', 0.5),
  spark: paint('glow', '#ffe9a3', '#ffb02e', 0.6),
  mark: paint('paint', '#2f93ff', '#1560d8', 1),
  soft: paint('mist', '#ffffff', '#ffffff', 0),
};

/** One channel of a web colour, as light. */
function linear(hex: string, at: number): number {
  const value = parseInt(hex.slice(at, at + 2), 16) / 255;
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}
export const linearColour = (hex: string): [number, number, number] => [
  linear(hex, 1),
  linear(hex, 3),
  linear(hex, 5),
];

/** The two tables the shader reads, in the order of the file's own materials. */
export function paintTables(materials: readonly string[]) {
  const colours = new Float32Array(materials.length * 4);
  const turned = new Float32Array(materials.length * 4);
  materials.forEach((name, i) => {
    const known = PROP_PAINTS[name];
    if (!known) throw new Error(`no paint for the material ${name}`);
    colours.set([...linearColour(known.colour), PROP_KINDS[known.kind]], i * 4);
    turned.set([...linearColour(known.turned), known.gloss], i * 4);
  });
  return { colours, turned };
}
