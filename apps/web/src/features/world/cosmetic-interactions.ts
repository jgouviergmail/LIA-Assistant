import type { Point, PropKind, WorldProp } from './types';
import { authoredActivity } from './activity-catalogue';
import { hasDecorScreen } from './decor-presentation';
export const COSMETIC_ACTIONS = [
  'cat',
  'butterfly',
  'pond',
  'fountain',
  'plant',
  'billiards',
  'machine',
  'lamp',
  'screen',
  'workout',
  // The garden's and the theatre's own turns: one object, one gag.
  'flamingo',
  'mole',
  'hive',
  'scarecrow',
  'pinwheel',
  'birdbath',
  'boat',
  'gnome',
  'frog',
  'tree',
  'vegetable',
  'garland',
  'trunk',
  'spotlight',
  // Everything else that can be poked answers in its own small way.
  'nudge',
] as const;
/**
 * Two responses belong to no object of their own: a bird only ever moves aside, and the
 * saucer is what the flamingo's poke becomes after dark.
 */
export const UNBOUND_RESPONSES = ['bird', 'saucer'] as const;
export type CosmeticActionId =
  | (typeof COSMETIC_ACTIONS)[number]
  | (typeof UNBOUND_RESPONSES)[number];
/** Who set a response off: the person, or LIA on its own rounds. */
export type CosmeticAuthor = 'player' | 'lia';
export interface CosmeticTarget {
  readonly id: string;
  readonly action: CosmeticActionId;
  readonly point: Point;
  readonly elevation: number;
  readonly origin?: Point;
  readonly by?: CosmeticAuthor;
}
/** The frog's own leaf; the other lilies only bob. */
export const FROG_LILY = 'frog-lily';
const PROP_ACTIONS: Partial<Record<PropKind, CosmeticActionId>> = {
  cat: 'cat',
  pond: 'pond',
  fountain: 'fountain',
  plant: 'plant',
  planter: 'plant',
  billiards: 'billiards',
  machine: 'machine',
  lamp: 'lamp',
  tablelamp: 'lamp',
  display: 'screen',
  desk: 'screen',
  weightbench: 'workout',
  flamingo: 'flamingo',
  molehill: 'mole',
  nomolesign: 'mole',
  beehive: 'hive',
  scarecrow: 'scarecrow',
  pinwheel: 'pinwheel',
  birdbath: 'birdbath',
  rowboat: 'boat',
  gnome: 'gnome',
  tree: 'tree',
  vegetable: 'vegetable',
  garland: 'garland',
  proptrunk: 'trunk',
  spotlight: 'spotlight',
  waterlily: 'nudge',
  rock: 'nudge',
  log: 'nudge',
  shrub: 'nudge',
  tallgrass: 'nudge',
  mushrooms: 'nudge',
  pathlight: 'nudge',
  parasol: 'nudge',
  wheelbarrow: 'nudge',
  stanchion: 'nudge',
  costumerack: 'nudge',
  bottles: 'nudge',
  dumbbells: 'nudge',
  mirror: 'nudge',
  sink: 'nudge',
  nightstand: 'nudge',
  sidetable: 'nudge',
};
/** How high above its ground point a response is centred, when the object's own height misleads. */
const ELEVATIONS: Partial<Record<CosmeticActionId, number>> = {
  pond: 0.12,
  fountain: 0.3,
  // A crown is taller than the screen: the response is judged at the trunk.
  tree: 1,
  garland: 1.6,
};
function actionOf(prop: WorldProp): CosmeticActionId | undefined {
  if (prop.kind === 'waterlily' && prop.key === FROG_LILY) return 'frog';
  return PROP_ACTIONS[prop.kind];
}
export function cosmeticPropTarget(prop: WorldProp): CosmeticTarget | null {
  if (authoredActivity(prop.activity ?? prop.key)) return null;
  const action = actionOf(prop);
  if (!action || (action === 'screen' && !hasDecorScreen(prop))) return null;
  return {
    id: prop.id,
    action,
    point: { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 },
    elevation: ELEVATIONS[action] ?? prop.height * 0.7,
  };
}
export function cosmeticActionForId(
  world: { props: readonly WorldProp[] },
  id: string
): CosmeticActionId | null {
  if (id === 'ambient-cat') return 'cat';
  if (id === 'ambient-gnome') return 'gnome';
  if (/^ambient-butterfly-[0-3]$/.test(id)) return 'butterfly';
  const prop = world.props.find(item => item.id === id);
  return prop ? (cosmeticPropTarget(prop)?.action ?? null) : null;
}
