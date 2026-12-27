/**
 * The lashes of the feminine faces: said once, drawn by the shaders, and kept clear by the rule
 * of the brows (`faces.ts`). Each is rooted in the upper lid and goes down with it.
 */

/** One lash, outwards and up from the middle of its eye. */
export interface Lash {
  /** Where it is rooted: a share of half the width of the eye. */
  readonly at: number;
  /** The way it goes, and how much less up it goes once the lid is shut. */
  readonly out: number;
  readonly up: number;
  readonly falls: number;
  readonly long: number;
  /** Half its thickness, where it starts and where it ends. */
  readonly root: number;
  readonly tip: number;
}

/** Light behind the glass, in units of the model. */
export const LIGHT_LASHES: readonly Lash[] = [
  { at: 0.97, out: 0.92, up: 0.34, falls: 1.05, long: 0.062, root: 0.0125, tip: 0.0085 },
  { at: 0.77, out: 0.72, up: 0.64, falls: 1.05, long: 0.057, root: 0.0125, tip: 0.0088 },
  { at: 0.57, out: 0.52, up: 0.94, falls: 1.05, long: 0.052, root: 0.0125, tip: 0.0091 },
];
/** Ink on a skin, for an eye half a quarter of a unit wide: the others are drawn to its size. */
export const INK_LASHES: readonly Lash[] = [
  { at: 0.93, out: 0.8, up: 0.46, falls: 0.9, long: 0.085, root: 0.0115, tip: 0.0026 },
  { at: 0.74, out: 0.58, up: 0.76, falls: 0.9, long: 0.073, root: 0.0115, tip: 0.0039 },
];

/** The lid meets the outline of the eye a little inside its very corner. */
const CORNER = 0.985;

/** How far a point is from one lash, in GLSL: `eye` is half its size, `lid` how much its upper
 * lid is shut, then its slope. */
export const LASH = `
float lashAt(vec2 p, vec2 eye, vec2 lid, vec4 way, vec3 size) {
  float x = way.x * eye.x, open = 1.16 * eye.y + lid.y * x * .6, shut = (.16 * way.x * way.x - .28) * eye.y;
  vec2 root = vec2(x, min(mix(open, shut, lid.x), eye.y * sqrt(max(1. - way.x * way.x * ${CORNER}, 0.))));
  vec2 to = normalize(vec2(way.y, way.z - way.w * lid.x)), d = p - root;
  float l = clamp(dot(d, to), 0., size.x);
  return length(d - to * l) - mix(size.y, size.z, l / size.x);
}
`;

const real = (value: number) => (Number.isInteger(value) ? `${value}.` : String(value));
/** One statement for each lash: `draw` is given the expression of its distance. */
export const eachLash = (
  lashes: readonly Lash[],
  scale: string,
  draw: (distance: string) => string
) =>
  lashes
    .map(({ at, out, up, falls, long, root, tip }) => {
      const way = [at, out, up, falls].map(real).join(', '),
        size = [long, root, tip].map(real).join(', ');
      return draw(
        `lashAt(vec2(u, q.y), vec2(RX, RY), lids.xz, vec4(${way}), vec3(${size}) * ${scale})`
      );
    })
    .join('\n    ');

/** What a lash is rooted in, as the rig now shows it. */
export interface Lid {
  readonly halfWidth: number;
  readonly halfHeight: number;
  /** Height of the edge of the upper lid at a distance outwards, and how much it is shut. */
  readonly topAt: (outwards: number) => number;
  readonly shut: number;
}

/** From its root to its tip, as the shaders draw it. */
export function lashLine(
  { at, out, up, falls, long }: Lash,
  scale: number,
  { halfWidth, halfHeight, topAt, shut }: Lid
): readonly [root: readonly [number, number], tip: readonly [number, number]] {
  const x = at * halfWidth,
    y = Math.min(topAt(x), halfHeight * Math.sqrt(1 - at * at * CORNER));
  const rises = up - falls * shut,
    far = (long * scale) / Math.hypot(out, rises);
  return [
    [x, y],
    [x + out * far, y + rises * far],
  ];
}
