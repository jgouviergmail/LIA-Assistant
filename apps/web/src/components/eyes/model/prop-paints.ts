/**
 * What each material of the props is made of: how it answers the light, its colour, the
 * colour it turns to in its thin, deep or shaded part, and its gloss. Colours are linear.
 */
import { linearColour } from './colour';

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

/** Every material a file of props may name (`scripts/assets/props/`). */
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
  // What the theatre brings: Puce is coral, so that she reads beside a blue and white robot.
  coral: paint('paint', '#ff7c50', '#c84d2c', 0.9),
  pin: paint('paint', '#e0aa45', '#a9741f', 1),
  ceramic: paint('paint', '#fffaf2', '#d8cdbd', 1),
  ink: paint('paint', '#1e222d', '#101218', 1),
  coffee: paint('paint', '#4b2513', '#2a1108', 1),
  red: paint('paint', '#f2405a', '#b3142f', 1),
  iron: paint('paint', '#454e63', '#232938', 0.9),
  page: paint('thin', '#fcfbf6', '#ccd5e2', 0.3),
  'page-shade': paint('thin', '#dbe4f0', '#a9b8cc', 0.3),
  'bow-red': paint('paint', '#b01e36', '#6d0f20', 0.9),
  /** A brow taken away: white, to be seen in the colour of whoever lost it. */
  light: paint('glow', '#ffffff', '#a8c4d8', 0.2),
  /** A line drawn with a finger on a misty glass. */
  trace: paint('gust', '#1d6fd0', '#1d6fd0', 0),
};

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
