/** Local world contracts. No application data or renderer object belongs here. */
import type { VenueId } from '@/types/language';
import type { ActivityKey } from './activity-catalogue';
import type { SceneTarget } from './scene-interactions';
import type { Facing } from './art/actor-direction';
import type { PoseSlot } from './pose-slots';
export interface Point {
  x: number;
  y: number;
}
export interface Size {
  width: number;
  height: number;
}
export interface Rect extends Point, Size {}
export type ZoneId =
  | 'language-quarter'
  /** The open air between the named places: no room, no garden bed, no quarter. */
  | 'grounds'
  | 'theatre'
  | 'garden'
  | 'arrival'
  | 'library'
  | 'home'
  | 'meeting'
  | 'multimedia'
  | 'phone'
  | 'memory'
  | 'cafeteria'
  | 'engineering'
  | 'gym'
  | 'divination'
  | 'restroom'
  | 'terrace';
export type Tone = 'sage' | 'teal' | 'clay' | 'violet' | 'amber' | 'cream';
export type Ground =
  | 'grass'
  | 'path'
  | 'wood'
  | 'tile'
  | 'deck'
  | 'water'
  | 'marble'
  | 'violet-carpet'
  | 'carpet'
  | 'checker'
  | 'slate';
/** The look a language-quarter storefront borrows; every venue practises every language. */
export type StorefrontLook =
  | 'civic'
  | 'italian'
  | 'german'
  | 'english'
  | 'spanish'
  | 'french'
  | 'chinese';
export type PropKind =
  | 'storefront'
  | 'marketStall'
  | 'kiosk'
  | 'piazzaFountain'
  | 'bandstand'
  | 'streetLamp'
  | 'alphabetBlocks'
  | 'languageSign'
  | 'theatreStage'
  | 'theatreCurtain'
  | 'theatreSign'
  | 'theatreSeats'
  | 'theatreCarpet'
  | 'costumerack'
  | 'proptrunk'
  | 'spotlight'
  | 'stanchion'
  | 'flamingo'
  | 'molehill'
  | 'nomolesign'
  | 'pond'
  | 'sidetable'
  | 'waterlily'
  | 'sink'
  | 'tablelamp'
  | 'rock'
  | 'reeds'
  | 'cat'
  | 'bench'
  | 'display'
  | 'billiards'
  | 'arcade'
  | 'poster'
  | 'drawingtable'
  | 'wallphone'
  | 'smartphone'
  | 'callbook'
  | 'archive'
  | 'readingdesk'
  | 'bar'
  | 'bottles'
  | 'jukebox'
  | 'labtable'
  | 'machine'
  | 'weightbench'
  | 'dumbbells'
  | 'mirror'
  | 'crystal'
  | 'toilet'
  | 'lounger'
  | 'vegetable'
  | 'nightstand'
  | 'alarm'
  | 'promiseboard'
  | 'partition'
  | 'parasol'
  | 'wallCorner'
  | 'wall'
  | 'sideWall'
  | 'window'
  | 'sideWindow'
  | 'desk'
  | 'chair'
  | 'shelf'
  | 'plant'
  | 'tree'
  | 'sofa'
  | 'table'
  | 'lamp'
  | 'planter'
  | 'fountain'
  | 'sign'
  | 'telescope'
  | 'easel'
  | 'bed'
  | 'flowers'
  | 'mosaic'
  | 'rug'
  | 'beam'
  | 'noticeboard'
  | 'mailbox'
  | 'telephone'
  | 'calendar'
  | 'clock'
  | 'herbarium'
  | 'writingdesk'
  | 'meetingtable'
  | 'radio'
  | 'counter'
  | 'parcels'
  | 'shrub'
  | 'tallgrass'
  | 'steppingstone'
  | 'pier'
  | 'rowboat'
  | 'scarecrow'
  | 'beehive'
  | 'birdbath'
  | 'pathlight'
  | 'garland'
  | 'wheelbarrow'
  | 'gnome'
  | 'log'
  | 'mushrooms'
  | 'pinwheel';
export type WallFinish = 'plaster' | 'oak' | 'brick' | 'glass' | 'acoustic' | 'slate';
export type TreeSpecies =
  | 'broadleaf'
  | 'birch'
  | 'conifer'
  | 'flowering'
  | 'willow'
  | 'maple'
  | 'poplar'
  | 'pine';
export interface TreePresentation {
  species: TreeSpecies;
  maturity: 'young' | 'mature' | 'grand';
  variant: 0 | 1;
}
export interface WorldProp extends Point {
  tree?: TreePresentation;
  /** Public bounded architectural family, never account content. */
  support?: string;
  wallFinish?: WallFinish;
  wallConnections?: number;
  wallWindow?: boolean;
  /** Stable authored identity for interactions; independent of placement. */
  key?: string;
  /** A language-quarter storefront's public look (the venue it opens is its `key`). */
  look?: StorefrontLook;
  /** Optional linked activity, including a chair whose confirmed pose opens it. */
  activity?: ActivityKey;
  /** Explicit generic table association, independent of coordinates and room proximity. */
  tableKey?: string;
  facing?: Facing;
  id: string;
  kind: PropKind;
  width: number;
  depth: number;
  height: number;
  tone: Tone;
  blocking: boolean;
}
/** The public words the scene paints: names, the Theatre's and the quarter's signs. */
export interface WorldLabels {
  player: string;
  bip: string;
  theatre?: string;
  /** The language quarter's gate. */
  quarter?: string;
  /** Each venue's sign, in the quarter's language. */
  signs?: Readonly<Partial<Record<VenueId, string>>>;
}
export interface GroundPatch extends Rect {
  kind: Ground;
}
export interface WorldZone extends Rect {
  /** Cosmetic shelter is authored independently of flooring or wall material. */
  covered?: boolean;
  id: ZoneId;
  tone: Tone;
  arrival: Point;
}
export interface WorldDefinition extends Size {
  movement?: { readonly walk: number; readonly run: number };
  id: string;
  version: number;
  spawn: Point;
  bipSpawn: Point;
  zones: readonly WorldZone[];
  grounds: readonly GroundPatch[];
  props: readonly WorldProp[];
}
export interface Actor {
  emote?: import('./emote-timeline').VisualEmote | null;
  publicId?: string;
  appearance?: import('./avatar-catalogue').AvatarAppearance;
  label?: string;
  running?: boolean;
  pose?: PoseSlot | null;
  /** Local visual heading, derived from motion; never private or authoritative state. */
  heading?: number;
  position: Point;
  facing: number;
  walking: boolean;
  phase: number;
  path: Point[];
}
export interface Visitor extends Actor {
  id: string;
  label: string;
  from: Point;
  target: Point;
  blend: number;
}
export interface Camera extends Size {
  center: Point;
  zoom: number;
  following: boolean;
}
export type Quality = 'low' | 'balanced' | 'high';
/** A local presentation label, independent from assistant state and transport. */
export type WorldActingState =
  | 'idle'
  | 'thinking'
  | 'reading'
  | 'creating'
  | 'responding'
  | 'listening'
  | 'speaking'
  | 'waiting'
  | 'error'
  | 'success'
  | 'prepared';
export interface WorldMetrics {
  cosmeticEffects?: number;
  fps: number;
  frameP95: number;
  renderP95: number;
  sprites: number;
  textureBytes: number;
}
export interface WorldSnapshot {
  acting?: WorldActingState;
  hover?: import('./scene-pointer').SceneHover | null;
  nearby?: SceneTarget | null;
  player: Point;
  bip: Point;
  zone: ZoneId;
  zoom: number;
  following: boolean;
  bipFollowing: boolean;
  metrics: WorldMetrics;
}
