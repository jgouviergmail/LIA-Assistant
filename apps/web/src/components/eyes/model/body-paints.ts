/**
 * What each companion is made of. A material says how it answers the light (its kind), its
 * colour, the colour it turns to in its deep or worn part, the light its edges catch, and how
 * much it shines. Colours are the web's own; the shader reads them as light.
 */
import { linearColour } from './colour';

/** How the shader treats a material; the numbers are the ones it compares. */
export const BODY_KINDS = {
  /** Varnished plastic: BIP, the shell of the screen, a polished shoe. */
  varnish: 0,
  /** Dark glass, lit from behind by a face. */
  glass: 1,
  /** Metal seen through its patina. */
  metal: 2,
  /** Fired enamel, slightly worn on its edges. */
  enamel: 3,
  skin: 4,
  /** Locks of hair; the first coordinate runs across the strands. */
  hair: 5,
  cloth: 6,
  satin: 7,
  /** Soft vinyl the light goes through: the little spirits. */
  jelly: 8,
  cloud: 9,
  planet: 10,
  /** A tube of light. */
  neon: 11,
  /** The bright panel of the screen. */
  panel: 12,
  /** Mother-of-pearl: LIA's own spirit. */
  pearl: 13,
} as const;
export type BodyKind = keyof typeof BODY_KINDS;

export interface BodyPaint {
  readonly kind: BodyKind;
  readonly colour: string;
  readonly deep: string;
  readonly edge: string;
  readonly gloss: number;
  /** How much of `edge` the rim of the shape catches. */
  readonly sheen: number;
}

export const bodyPaint = (
  kind: BodyKind,
  colour: string,
  deep: string,
  gloss: number,
  edge = '#ffffff',
  sheen = 0
): BodyPaint => ({ kind, colour, deep, gloss, edge, sheen });

export type Palette = Readonly<Record<string, BodyPaint>>;

/** The three tables the shader reads, in the order of the file's own materials. */
export function bodyTables(materials: readonly string[], palette: Palette) {
  const colours = new Float32Array(materials.length * 4);
  const deeps = new Float32Array(materials.length * 4);
  const edges = new Float32Array(materials.length * 4);
  materials.forEach((name, i) => {
    const known = palette[name];
    if (!known) throw new Error(`no paint for the material ${name}`);
    colours.set([...linearColour(known.colour), BODY_KINDS[known.kind]], i * 4);
    deeps.set([...linearColour(known.deep), known.gloss], i * 4);
    edges.set([...linearColour(known.edge), known.sheen], i * 4);
  });
  return { colours, deeps, edges };
}
