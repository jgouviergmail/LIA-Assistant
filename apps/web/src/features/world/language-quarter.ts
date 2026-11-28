/**
 * The language quarter of the World (ADR-396): a small town east of the house, keeping the
 * border the house keeps along the World's north edge, entered by a gate at the end of the walk
 * from the terrace.
 *
 * Built for the 2.5D camera that looks at it from the south-east, and still a town that makes
 * sense to walk in: every house turns its facade to a street or a square on its south side, and
 * every street is wider than the houses across it are tall, so no door is hidden behind a roof.
 * Three rows, from the back: the rue Haute under the wood (the station and its clock tower, the
 * post office, the hotel, the clinic, the agency, the coworking loft, the noodle bar); the
 * grand-rue that continues the walk from the gate (the tapas bar, the pub and the tea house, their
 * terraces out on the street, then the bookshop, the boutique, the bakery, the pharmacy); and the
 * café and the trattoria on the Grand-Place, their terraces out on the square, the market's
 * stalls and the fountain before them. The entrance plaza opens on the square and on a little
 * green with the bandstand in its middle; a lane runs past it down to the theatre, which stands
 * apart, in line with the private studio. The park south of the square looks back at the town,
 * over the meadow and its orchard.
 *
 * Every venue of the catalogue is one house, opened by its own door (`key`), drawn in the look its
 * culture lends it (`look`), the same fact the server's catalogue states for the venue
 * (`catalog.VENUES`, held equal by `test_world_quarter_looks.py`). Private practice starts on
 * activation, never by walking in.
 */
import type { VenueId } from '@/types/language';
import { VENUE_ACTIVITY } from './activity-catalogue';
import { associateTables, furnish } from './house-authoring';
import { plantTree } from './tree-catalogue';
import type {
  GroundPatch,
  Point,
  PropKind,
  Rect,
  StorefrontLook,
  WorldProp,
  WorldZone,
} from './types';

/**
 * Tiles per design unit of a house: its recipe is written at the size of a door of 1.5 and a
 * storey of 1.35, and the World's people stand 1.9 tall. Every house of the quarter is built this
 * much larger, so that its door takes a person and its storeys match the rooms of the house.
 */
export const HOUSE_SCALE = 1.6;

/** The town's north edge: the border the house keeps along the World's north edge. */
const TOWN_TOP = 6;

export const LANGUAGE_ZONE: WorldZone = {
  id: 'language-quarter',
  x: 74,
  y: TOWN_TOP,
  width: 54,
  height: 54,
  covered: false,
  tone: 'teal',
  arrival: { x: 78.5, y: 31.5 },
};

/** The rows' fronts, the streets in front of them, and the Grand-Place. */
const ROW_A = TOWN_TOP;
const ROW_B = 20.5;
const GRAND_RUE = 26.5;
const ROW_C = 35.5;
const SQUARE_TOP = 41.5;
const PARK_TOP = 54;
const HOUSE_DEPTH = 6;
/** The entrance plaza's south edge, where the lane down to the theatre starts. */
const PLAZA_BOTTOM = 42;

/** The Grand-Place, south of the cafés, open to the plaza and the park. */
export const QUARTER_SQUARE: Rect = {
  x: 92,
  y: SQUARE_TOP,
  width: 36,
  height: PARK_TOP - SQUARE_TOP,
};

/** A house's front: toward +y (south, facing 1). */
type Front = 1;

/** Where each venue keeps its house, the look its culture lends it, and which way it opens. */
interface QuarterHouse {
  kind: Extract<PropKind, 'storefront' | 'marketStall' | 'kiosk'>;
  look: StorefrontLook;
  x: number;
  y: number;
  width: number;
  depth: number;
  height: number;
  facing: Front;
}

/** A house of a row: its width in tiles, its height in the recipe's design units. */
function house(
  look: StorefrontLook,
  x: number,
  row: number,
  width: number,
  height: number
): QuarterHouse {
  return {
    kind: 'storefront',
    look,
    x,
    y: row,
    width,
    depth: HOUSE_DEPTH,
    height: height * HOUSE_SCALE,
    facing: 1,
  };
}

export const QUARTER_STOREFRONTS: Readonly<Record<VenueId, QuarterHouse>> = {
  // The rue Haute: the station at the gate's end, its clock tower over the town, the post office
  // and the hotel beside it, then the offices.
  station: house('civic', 74, ROW_A, 9, 8.4),
  post_office: house('civic', 83, ROW_A, 6, 5.2),
  hotel: house('french', 89, ROW_A, 8, 6.6),
  clinic: house('civic', 97, ROW_A, 6, 5.2),
  agency: house('civic', 103, ROW_A, 6, 5),
  coworking: house('civic', 112, ROW_A, 7, 5.4),
  noodles: house('chinese', 120, ROW_A, 6, 4.4),
  // The grand-rue: the bars first, a step back from the gate, then the shops.
  tapas: house('spanish', 77, ROW_B, 6, 4.2),
  pub: house('english', 85, ROW_B, 6, 4.6),
  teahouse: house('chinese', 91, ROW_B, 7, 4.8),
  bookshop: house('english', 101, ROW_B, 6, 4.6),
  boutique: house('french', 107, ROW_B, 6, 4.8),
  bakery: house('german', 116, ROW_B, 6, 5.2),
  pharmacy: house('german', 122, ROW_B, 6, 4.4),
  // The Grand-Place: the café and the trattoria, their terraces out on the square.
  cafe: house('italian', 106, ROW_C, 6, 4.6),
  trattoria: house('italian', 115, ROW_C, 6, 4.4),
  // On the square: the market's stall, beside another; between the plaza and the café, on the
  // way from the gate to the square, the tourist office.
  market: {
    kind: 'marketStall',
    look: 'spanish',
    x: 97.5,
    y: 49,
    width: 4.5,
    depth: 3,
    height: 3.8,
    facing: 1,
  },
  tourist_office: {
    kind: 'kiosk',
    look: 'civic',
    x: 96.2,
    y: 36,
    width: 3.6,
    depth: 3.6,
    height: 4.6,
    facing: 1,
  },
};

/** How high the bandstand's stage stands above the green: the floor its chess set is on. */
export const BANDSTAND_FLOOR = 0.5;
/** The bandstand's footprint, in the middle of the green at the entrance. */
const BANDSTAND: Rect = { x: 78, y: 43.5, width: 6, height: 6 };
/**
 * How tall the bandstand stands, to its finial: its eaves high enough over the chess player that
 * the camera sees his head under them, never the roof sitting on it.
 */
export const BANDSTAND_HEIGHT = 6.4;
/**
 * The chess set on the bandstand's floor, turned square to the camera so that it reads as a
 * player before his board: the half side of the table's top and of its board, how far each stool
 * stands from its centre, one up the stage behind it, one down the stage before it, and how far
 * the whole set stands forward of the stage's centre, so that its player sits under the middle
 * of the roof.
 */
export const CHESS = { half: 0.5, board: 0.4, stool: 0.8, forward: 0.42 } as const;
/**
 * A point of the turned chess set: `across` it, to the camera's right, and `toward` the camera,
 * from its centre. The table's edges run along the World's diagonals, so the camera sees them
 * level: its front edge straight before it, the stools one above the other on the screen.
 */
export function chessPoint(centre: Point, across: number, toward: number): Point {
  return {
    x: centre.x + (across + toward) / Math.SQRT2,
    y: centre.y + (toward - across) / Math.SQRT2,
  };
}
/** Where the chess set stands on a stage centred at `stage`: a step forward of its middle. */
export function chessCentre(stage: Point): Point {
  return chessPoint(stage, 0, CHESS.forward);
}
/** Where the town's chess player sits: on the stool up the stage, behind his board. */
export const CHESS_PLAYER_SEAT = chessPoint(
  chessCentre({ x: BANDSTAND.x + BANDSTAND.width / 2, y: BANDSTAND.y + BANDSTAND.height / 2 }),
  0,
  -CHESS.stool
);

/** The little green at the entrance, between the walk, the plaza and the lane. */
export const QUARTER_GREEN: Rect = { x: 74, y: PLAZA_BOTTOM, width: 14, height: 9 };

/** Trees of the town stand in a square of turf each, never on its paving. */
const TOWN_TREES = [
  [108.5, 53.5, 'flowering', 'young', 1],
  [118.5, 53.5, 'broadleaf', 'young', 1],
  // A lime in the rue Haute's gap, a plane at the square's east end over its bench.
  [110.5, 9.5, 'broadleaf', 'young', 1],
  [126.5, 52.5, 'broadleaf', 'young', 0],
] as const;

export const LANGUAGE_GROUNDS: GroundPatch[] = [
  // The whole town on the one paving the house's walks are laid with, round every house, from
  // its north edge to the park: streets, alleys and squares alike.
  {
    x: LANGUAGE_ZONE.x,
    y: TOWN_TOP,
    width: LANGUAGE_ZONE.width,
    height: PARK_TOP - TOWN_TOP,
    kind: 'path',
  },
  { ...QUARTER_GREEN, kind: 'grass' },
  ...TOWN_TREES.map(([x, y]) => ({
    x: Math.floor(x),
    y: Math.floor(y),
    width: 1,
    height: 1,
    kind: 'grass' as const,
  })),
];

/** Whether a word names a venue of the quarter. */
function isVenue(word: string): word is VenueId {
  return Object.hasOwn(QUARTER_STOREFRONTS, word);
}

/** Every venue of the quarter, in the order the houses are listed. */
export function quarterVenues(): VenueId[] {
  return Object.keys(QUARTER_STOREFRONTS).filter(isVenue);
}

const HOUSE_PROPS: WorldProp[] = quarterVenues().map(venue => {
  const place = QUARTER_STOREFRONTS[venue];
  return {
    id: `${place.kind}:${place.x}:${place.y}`,
    kind: place.kind,
    x: place.x,
    y: place.y,
    width: place.width,
    depth: place.depth,
    height: place.height,
    tone: 'teal',
    key: 'language-' + venue,
    activity: VENUE_ACTIVITY[venue],
    facing: place.facing,
    look: place.look,
    blocking: true,
  };
});

/**
 * A street lamp every few houses, on the kerb in front of the facades, between two doors: the
 * camera sees a lamp before the house behind it, so its light never shines through a roof.
 */
const LAMPS: readonly (readonly [number, number])[] = [
  // The grand-rue, before the bars and the shops.
  [82.7, 27.1],
  [90.6, 27.1],
  [99.5, 27.1],
  [107, 27.1],
  [114.5, 27.1],
  [121.8, 27.1],
  // The rue Haute, between the doors of the station, the post office, the hotel and the offices.
  [83, 12.6],
  [89, 12.6],
  [97.2, 12.6],
  [103, 12.6],
  [110.5, 12.6],
  [119.5, 12.6],
  // The Grand-Place, and where it opens on the plaza west of the café, past the tourist office.
  [103.2, 41.2],
  [102.6, 53.3],
  [113.5, 53.3],
];

const FURNITURE = furnish({ x: 0, y: 0 }, [
  // The gate over the grand-rue's mouth, its name toward the quarter: a person walks under it.
  [
    'languageSign',
    74,
    GRAND_RUE,
    0.8,
    ROW_C - GRAND_RUE,
    5.8,
    'teal',
    'language-sign',
    1,
    'language',
  ],
  // The welcome: alphabet blocks of the six languages, lavender behind them and never before
  // them, benches facing them.
  ['flowers', 80.4, 35.9, 3, 0.8, 0.6, 'violet'],
  ['flowers', 79.9, 36.6, 0.8, 2.6, 0.6, 'violet'],
  ['alphabetBlocks', 80.8, 36.8, 2.2, 2.2, 3.4, 'teal'],
  ['bench', 77.6, 37, 1, 3, 1.1, 'sage', 'quarter-bench-plaza-west', 0],
  ['bench', 84.4, 37, 1, 3, 1.1, 'sage', 'quarter-bench-plaza-east', 2],
  ['planter', 75, 36, 1, 1, 1, 'sage'],
  ['planter', 75, 40.5, 1, 1, 1, 'sage'],
  ['flowers', 76.2, 35.8, 2.6, 0.8, 0.5, 'clay'],
  ['flowers', 76.2, 41, 2.6, 0.8, 0.5, 'violet'],
  // The little green at the entrance, between the walk and the lane: the bandstand in its
  // middle, a bench either side looking at it, flowers at its corners.
  [
    'bandstand',
    BANDSTAND.x,
    BANDSTAND.y,
    BANDSTAND.width,
    BANDSTAND.height,
    BANDSTAND_HEIGHT,
    'cream',
    'quarter-bandstand',
  ],
  ['bench', 75.5, 45, 1, 3, 1.1, 'sage', 'quarter-bench-bandstand', 0],
  ['bench', 85.5, 45, 1, 3, 1.1, 'sage', 'quarter-bench-bandstand-e', 2],
  ['flowers', 74.6, 49.9, 3, 0.9, 0.5, 'violet'],
  ['flowers', 84.4, 49.9, 3, 0.9, 0.5, 'amber'],
  // The bars' terraces out on the grand-rue, looking across it at the plaza, the middle of the
  // street left to whoever comes in by the gate. The tapas bar's standing tables are barrels.
  ['sidetable', 77.2, 27.3, 0.9, 0.9, 1.05, 'clay'],
  ['sidetable', 78.4, 28.6, 0.9, 0.9, 1.05, 'clay'],
  ['bench', 85, 28, 3, 1, 1.1, 'clay', 'quarter-pub-bench', 1],
  ['chair', 91, 28, 1, 1, 1.1, 'clay', 'quarter-teahouse-w', 1],
  ['table', 92, 28, 1, 1, 0.8, 'cream', 'quarter-teahouse-table'],
  ['chair', 93, 28, 1, 1, 1.1, 'clay', 'quarter-teahouse-e', 1],
  // The café's and the trattoria's terraces: two chairs either side of a little table, looking
  // at the square.
  ['chair', 106, 43, 1, 1, 1.1, 'teal', 'quarter-cafe-a-w', 1],
  ['table', 107, 43, 1, 1, 0.8, 'cream', 'quarter-cafe-table-a'],
  ['chair', 108, 43, 1, 1, 1.1, 'teal', 'quarter-cafe-a-e', 1],
  ['chair', 106, 45, 1, 1, 1.1, 'teal', 'quarter-cafe-b-w', 1],
  ['table', 107, 45, 1, 1, 0.8, 'cream', 'quarter-cafe-table-b'],
  ['chair', 108, 45, 1, 1, 1.1, 'teal', 'quarter-cafe-b-e', 1],
  ['chair', 115, 43, 1, 1, 1.1, 'clay', 'quarter-trattoria-a-w', 1],
  ['table', 116, 43, 1, 1, 0.8, 'clay', 'quarter-trattoria-table-a'],
  ['chair', 117, 43, 1, 1, 1.1, 'clay', 'quarter-trattoria-a-e', 1],
  ['chair', 115, 45, 1, 1, 1.1, 'clay', 'quarter-trattoria-b-w', 1],
  ['table', 116, 45, 1, 1, 0.8, 'clay', 'quarter-trattoria-table-b'],
  ['chair', 117, 45, 1, 1, 1.1, 'clay', 'quarter-trattoria-b-e', 1],
  // The market's other stall, beside its own.
  ['marketStall', 92.5, 49, 4.5, 3, 3.8, 'clay'],
  // The fountain a step south of the terraces, so that a person walks between them.
  ['piazzaFountain', 109.5, 47, 5, 5, 2.8, 'teal'],
  // The painter's easel south of the fountain, its canvas turned toward the square, clear of
  // the cell a person walks round the fountain by.
  ['easel', 110.2, 52.6, 1, 0.8, 2.2, 'violet', 'quarter-easel', 1],
  ['bench', 107, 47.5, 1, 3, 1.1, 'sage', 'quarter-bench-fountain-w', 0],
  ['bench', 116, 48, 1, 3, 1.1, 'sage', 'quarter-bench-fountain-e', 2],
  // A bench under a plane tree at the square's east end, looking back at the fountain.
  ['bench', 126, 48, 1, 3, 1.1, 'sage', 'quarter-bench-square-e', 2],
  // The park south of the square: its seats look back at the town.
  ['bench', 99, 56, 3, 1, 1.1, 'sage', 'quarter-bench-park-w', 3],
  ['bench', 113, 56, 3, 1, 1.1, 'sage', 'quarter-bench-park-e', 3],
  ['flowers', 95, 57, 3, 1, 0.5, 'violet'],
  ['flowers', 104, 57, 4, 1, 0.5, 'clay'],
  ['flowers', 118, 57, 4, 1, 0.5, 'violet'],
  ...LAMPS.map(([x, y]) => ['streetLamp', x, y, 0.4, 0.4, 4.2, 'amber'] as const),
]).map(prop => (prop.kind === 'languageSign' ? { ...prop, blocking: false } : prop));

const TREES = [
  ...TOWN_TREES.map(([x, y, species, maturity, variant]) =>
    plantTree(x, y, species, maturity, variant)
  ),
  // The park's trees, between the town and the meadow.
  plantTree(92.5, 58.5, 'maple', 'mature', 0),
  plantTree(110.5, 58.5, 'broadleaf', 'mature', 1),
  plantTree(126.5, 57.5, 'flowering', 'mature', 0),
];

/** The terraces' tables and the chairs that sit at them, named once (`seat-context.ts`). */
const TERRACES = associateTables(FURNITURE, {
  'quarter-cafe-table-a': ['quarter-cafe-a-w', 'quarter-cafe-a-e'],
  'quarter-cafe-table-b': ['quarter-cafe-b-w', 'quarter-cafe-b-e'],
  'quarter-trattoria-table-a': ['quarter-trattoria-a-w', 'quarter-trattoria-a-e'],
  'quarter-trattoria-table-b': ['quarter-trattoria-b-w', 'quarter-trattoria-b-e'],
  'quarter-teahouse-table': ['quarter-teahouse-w', 'quarter-teahouse-e'],
});

export const LANGUAGE_PROPS: WorldProp[] = [...HOUSE_PROPS, ...TERRACES, ...TREES];

/**
 * The wood round the town, no part of the quarter: its belt along the World's north edge, behind
 * the rue Haute as the house's is behind the house, and the trees along the meadow's far rim.
 */
export const EAST_WOOD: WorldProp[] = (
  [
    [99.5, 2.5, 'conifer', 'grand', 0],
    [104.5, 4.5, 'pine', 'mature', 1],
    [110.5, 2.5, 'birch', 'mature', 0],
    [115.5, 3.5, 'conifer', 'mature', 1],
    [121.5, 2.5, 'pine', 'grand', 0],
    [126.5, 4.5, 'birch', 'young', 1],
    [95.5, 81.5, 'maple', 'mature', 0],
    [101.5, 82.5, 'broadleaf', 'grand', 1],
    [107.5, 81.5, 'flowering', 'mature', 0],
    [112.5, 82.5, 'maple', 'young', 0],
    [90.5, 81.5, 'broadleaf', 'mature', 1],
    [104.5, 78.5, 'flowering', 'young', 1],
    [124.5, 72.5, 'conifer', 'mature', 0],
    [126.5, 77.5, 'pine', 'mature', 0],
    [99.5, 77.5, 'birch', 'mature', 1],
  ] as const
).map(([x, y, species, maturity, variant]) => plantTree(x, y, species, maturity, variant));

const QUARTER_IDS: ReadonlySet<string> = new Set(LANGUAGE_PROPS.map(prop => prop.id));

/** Whether a prop belongs to the quarter: by identity, never by where it happens to stand. */
export function isQuarterProp(prop: Pick<WorldProp, 'id'>): boolean {
  return QUARTER_IDS.has(prop.id);
}

/** The venue a house, stall or kiosk opens on; null for anything else. */
export function venueOfProp(prop: Pick<WorldProp, 'key'>): VenueId | null {
  const word = prop.key?.startsWith('language-') ? prop.key.slice('language-'.length) : '';
  return isVenue(word) ? word : null;
}

/** Where a person stands to open a quarter house: before its door, in the street south of it. */
export function frontOf(prop: Pick<WorldProp, 'x' | 'y' | 'width' | 'depth'>): {
  x: number;
  y: number;
} {
  return { x: Math.floor(prop.x + prop.width / 2) + 0.5, y: Math.ceil(prop.y + prop.depth) + 0.5 };
}
