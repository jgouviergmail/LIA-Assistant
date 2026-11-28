/**
 * The roofs of the language quarter's houses (ADR-396), declared once: where each roof meets its
 * walls, how high its ridge stands, how far it reaches past the walls, and what its street edge
 * is. A house's recipe (`quarter-houses.ts`) builds its roof from this declaration, and the string
 * of lights hung along that street edge (owner's request, 21 Nov) reads the same numbers, on the
 * house's sprite as in its glow at night (`atmosphere.ts`), which never paints a house.
 *
 * Measures are in the recipe's design units (`HOUSE_SCALE` tiles each, `quarter-facade.ts`): `u`
 * along the facade, `v` into the house (negative in front of it), `z` up.
 */
import type { VenueId } from '@/types/language';
import { HOUSE_SCALE, venueOfProp } from '../language-quarter';
import type { StorefrontLook, WorldProp } from '../types';
import { hooksAlong, type Festoon, type Hook } from './festoon';
import type { Vec } from './quarter-facade';

/** A house seen from its street, measured in its own design units. */
export interface Measures {
  /** Along the facade, into the house, and up. */
  readonly length: number;
  readonly depth: number;
  readonly height: number;
}

export function measuresOf(o: Pick<WorldProp, 'width' | 'depth' | 'height'>): Measures {
  return {
    length: o.width / HOUSE_SCALE,
    depth: o.depth / HOUSE_SCALE,
    height: o.height / HOUSE_SCALE,
  };
}

/**
 * What a roof shows the street along its foot: the fascia of a slope running along the facade, the
 * two rakes of a gable turned to the street, the upturned edge of flared eaves, the top of a
 * parapet standing on its cornice, the lip of a mansard, or the top of a wall a glazed roof stands
 * back from.
 */
export type StreetEdge = 'fascia' | 'rakes' | 'flared' | 'parapet' | 'lip' | 'wall';

/** A house's roof, as its recipe builds it and as its string of lights hangs from it. */
export interface RoofLine {
  readonly edge: StreetEdge;
  /** Where the roof meets the walls, and its highest line. */
  readonly eave: number;
  readonly ridge: number;
  /** How far the roof reaches past the walls. */
  readonly over: number;
  /** How high a parapet stands on the street front's cornice; none, zero. */
  readonly parapet: number;
}

/** A Parisian house: its ground floor, then its storeys over it. */
export const FRENCH_STOREYS = { ground: 2.1, storey: 1.35 } as const;
/** How many storeys a Parisian house raises over its ground floor. */
export function frenchFloors(venue: VenueId): number {
  return venue === 'hotel' ? 2 : 1;
}

/** How Chinese eaves flare past a hipped roof's foot: outward, up at the middle, up at the horns. */
export const FLARE = { reach: 0.22, lift: 0.14, horn: 0.32 } as const;

/** The fascia board's depth under a slope's foot, and the bargeboards' under a gable's rakes. */
export const FASCIA = 0.08;
export const BARGEBOARD = 0.1;
/** The upturned edge's depth under flared eaves. */
const FLARE_EDGE = 0.06;
/** How far a parapet's face stands proud of the facade, on its cornice. */
export const PARAPET_FRONT = 0.04;
/** How far a mansard's lip stands proud of the facade. */
export const MANSARD_LIP = 0.06;

type Line = (m: Measures, venue: VenueId) => RoofLine;

/** A flat roof behind a parapet `parapet` high, its eave at `eave`. */
function flat(eave: number, parapet: number): RoofLine {
  return { edge: 'parapet', eave, ridge: eave + parapet, over: 0, parapet };
}

/** The clinic's flat roof, which a civic house of no recipe of its own borrows too. */
const clinic: Line = () => flat(3.75, 0.22);
const CIVIC: Readonly<Partial<Record<VenueId, Line>>> = {
  station: () => ({ edge: 'fascia', eave: 3.9, ridge: 3.9 + 1.25, over: 0.25, parapet: 0 }),
  post_office: () => flat(3.7, 0.34),
  clinic,
  agency: () => flat(3.7, 0.28),
  coworking: m => ({ edge: 'wall', eave: 4.05, ridge: m.height, over: 0, parapet: 0 }),
};

const ROOF_LINES: Readonly<Record<StorefrontLook, Line>> = {
  civic: (m, venue) => (CIVIC[venue] ?? clinic)(m, venue),
  italian: (m, venue) => ({
    edge: 'fascia',
    eave: venue === 'trattoria' ? 3.2 : 3.35,
    ridge: m.height - 0.58,
    over: 0.3,
    parapet: 0,
  }),
  // The bakery turns its gable to the street; its neighbour, the length of its slope.
  german: (m, venue) =>
    venue === 'bakery'
      ? { edge: 'rakes', eave: 3.3, ridge: m.height - 0.08, over: 0.22, parapet: 0 }
      : { edge: 'fascia', eave: 3.3, ridge: m.height - 0.1, over: 0.22, parapet: 0 },
  // Its slates stand back behind a parapet: the street sees the parapet's top.
  english: () => ({ edge: 'parapet', eave: 3.62, ridge: 3.62 + 0.7, over: 0.05, parapet: 0.4 }),
  spanish: () => flat(3.2, 0.42),
  french: (m, venue) => ({
    edge: 'lip',
    eave: FRENCH_STOREYS.ground + FRENCH_STOREYS.storey * frenchFloors(venue) + 0.15,
    ridge: m.height - 0.3,
    over: 0,
    parapet: 0,
  }),
  chinese: m => ({ edge: 'flared', eave: 3.3, ridge: m.height - 0.3, over: 0.34, parapet: 0 }),
};

/** The roof of a house in `look`, for `venue`, on a house of measures `m`. */
export function roofLine(look: StorefrontLook, m: Measures, venue: VenueId): RoofLine {
  return ROOF_LINES[look](m, venue);
}

/**
 * How low a slope's foot comes once it reaches `over` past the walls: a slope rising `rise` over
 * `run` keeps falling past the eave at the same pitch.
 */
export function overhangFoot(eave: number, rise: number, run: number, over: number): number {
  return eave - (rise / run) * over;
}

/** The roof's street edge, corner to corner, in the house's frame: where its string of lights hangs. */
export function streetEdge(m: Measures, line: RoofLine): Vec[] {
  const L = m.length,
    o = line.over,
    rise = line.ridge - line.eave;
  switch (line.edge) {
    case 'fascia': {
      const foot = overhangFoot(line.eave, rise, m.depth / 2, o) - FASCIA;
      return [
        [-o, -o, foot],
        [L + o, -o, foot],
      ];
    }
    case 'rakes': {
      const foot = overhangFoot(line.eave, rise, L / 2, o) - BARGEBOARD;
      return [
        [-o, -o, foot],
        [L / 2, -o, line.ridge - BARGEBOARD],
        [L + o, -o, foot],
      ];
    }
    case 'flared': {
      const foot = overhangFoot(line.eave, rise, m.depth / 2, o) - FLARE_EDGE,
        front = -o - FLARE.reach;
      return [
        [-o - FLARE.reach, front, foot + FLARE.horn],
        [L / 2, front, foot + FLARE.lift],
        [L + o + FLARE.reach, front, foot + FLARE.horn],
      ];
    }
    case 'parapet':
      return [
        [0, -PARAPET_FRONT - 0.01, line.eave + line.parapet],
        [L, -PARAPET_FRONT - 0.01, line.eave + line.parapet],
      ];
    case 'lip':
      return [
        [0, -MANSARD_LIP - 0.01, line.eave],
        [L, -MANSARD_LIP - 0.01, line.eave],
      ];
    case 'wall':
      return [
        [0, -0.02, line.eave],
        [L, -0.02, line.eave],
      ];
  }
}

/** About how long a swag of a house's string runs from hook to hook, in tiles. */
const HOUSE_SWAG = 2.2;
/** How far each swag sags, and about how far apart its bulbs hang, in tiles. */
const HOUSE_SAG = 0.22;
const HOUSE_SPACING = 0.55;

/** A point of a house's frame, in its prop's own frame (tiles). */
function inProp(o: Pick<WorldProp, 'depth'>, [u, v, z]: Vec): Hook {
  return { x: u * HOUSE_SCALE, y: o.depth - v * HOUSE_SCALE, z: z * HOUSE_SCALE };
}

/**
 * The string of lights along a house's roof, in its prop's frame: swags from hook to hook along
 * the roof's street edge. A prop that opens no venue carries none.
 */
export function houseFestoon(o: WorldProp): Festoon | null {
  const venue = venueOfProp(o);
  if (!venue) return null;
  const m = measuresOf(o);
  const edge = streetEdge(m, roofLine(o.look ?? 'civic', m, venue)).map(at => inProp(o, at));
  return { hooks: hooksAlong(edge, HOUSE_SWAG), sag: HOUSE_SAG, spacing: HOUSE_SPACING };
}
