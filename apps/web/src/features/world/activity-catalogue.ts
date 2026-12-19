/** Closed, public action vocabulary. These are identities, never executable user content. */
import type { SettingsSectionToken } from '@/lib/settings-sections';
import type { GeneratedAssetTab } from '@/types/generated-assets';
import type { VenueId } from '@/types/language';
import type { LanguageVenue } from '@/types/training';
import type { CabinetId } from './game-catalogue';
import type { FolkId } from './quarter-folk';

export type WorldWorkspace =
  | 'language'
  | 'theatre'
  | 'dashboard'
  | 'relations'
  | 'meetings'
  | 'workboard'
  | 'focus'
  | 'alerts'
  | 'sms'
  | 'spaces'
  | 'registers';
export type SceneActivity =
  | { kind: 'arcade'; id: CabinetId }
  | { kind: 'world'; id: 'appearance' }
  | { kind: 'native'; token: SettingsSectionToken }
  | { kind: 'command'; id: string }
  | { kind: 'compose'; id: 'image' | 'call' }
  | { kind: 'gallery'; tab: GeneratedAssetTab }
  /** A workspace; the quarter's opens on a venue, or on a conversation with a character. */
  | { kind: 'workspace'; id: WorldWorkspace; venue?: LanguageVenue; npc?: FolkId }
  | { kind: 'widget'; id: 'radio' };
/** A conversation with a character of the language quarter: its workspace, on that character. */
export function encounterActivity(npc: FolkId): SceneActivity {
  return { kind: 'workspace', id: 'language', npc };
}
export const ACTIVITY_CATALOGUE = {
  // Each venue of the language quarter opens the quarter's workspace on that venue.
  'language-clinic': { kind: 'workspace', id: 'language', venue: 'clinic' },
  'language-pharmacy': { kind: 'workspace', id: 'language', venue: 'pharmacy' },
  'language-agency': { kind: 'workspace', id: 'language', venue: 'agency' },
  'language-bookshop': { kind: 'workspace', id: 'language', venue: 'bookshop' },
  'language-cafe': { kind: 'workspace', id: 'language', venue: 'cafe' },
  'language-trattoria': { kind: 'workspace', id: 'language', venue: 'trattoria' },
  'language-station': { kind: 'workspace', id: 'language', venue: 'station' },
  'language-hotel': { kind: 'workspace', id: 'language', venue: 'hotel' },
  'language-post_office': { kind: 'workspace', id: 'language', venue: 'post_office' },
  'language-coworking': { kind: 'workspace', id: 'language', venue: 'coworking' },
  'language-pub': { kind: 'workspace', id: 'language', venue: 'pub' },
  'language-boutique': { kind: 'workspace', id: 'language', venue: 'boutique' },
  'language-bakery': { kind: 'workspace', id: 'language', venue: 'bakery' },
  'language-tapas': { kind: 'workspace', id: 'language', venue: 'tapas' },
  'language-teahouse': { kind: 'workspace', id: 'language', venue: 'teahouse' },
  'language-noodles': { kind: 'workspace', id: 'language', venue: 'noodles' },
  'language-market': { kind: 'workspace', id: 'language', venue: 'market' },
  'language-tourist_office': { kind: 'workspace', id: 'language', venue: 'tourist_office' },
  language: { kind: 'workspace', id: 'language' },
  theatre: { kind: 'workspace', id: 'theatre' },
  'arcade-tic-tac-toe': { kind: 'arcade', id: 'arcade-tic-tac-toe' },
  'arcade-four-in-row': { kind: 'arcade', id: 'arcade-four-in-row' },
  'arcade-reversi': { kind: 'arcade', id: 'arcade-reversi' },
  appearance: { kind: 'world', id: 'appearance' },
  // The knowledge spaces have no settings section any more (owner request 2026-12-18):
  // the library opens their screen, as the desk opens the workboard.
  knowledge: { kind: 'workspace', id: 'spaces' },
  'open-loops': { kind: 'native', token: 'open-loops' },
  workboard: { kind: 'workspace', id: 'workboard' },
  focus: { kind: 'workspace', id: 'focus' },
  relations: { kind: 'workspace', id: 'relations' },
  tasks: { kind: 'command', id: 'tasks' },
  memories: { kind: 'native', token: 'memories' },
  profile: { kind: 'native', token: 'psyche' },
  assets: { kind: 'gallery', tab: 'images' },
  'asset-images': { kind: 'gallery', tab: 'images' },
  'asset-documents': { kind: 'gallery', tab: 'documents' },
  'asset-screenshots': { kind: 'gallery', tab: 'screenshots' },
  'asset-bookmarks': { kind: 'gallery', tab: 'bookmarks' },
  'generate-image': { kind: 'compose', id: 'image' },
  weather: { kind: 'command', id: 'weather' },
  mail: { kind: 'command', id: 'emails' },
  agenda: { kind: 'command', id: 'agenda' },
  news: { kind: 'command', id: 'news' },
  phone: { kind: 'compose', id: 'call' },
  'recent-calls': { kind: 'native', token: 'telephony-calls' },
  sms: { kind: 'workspace', id: 'sms' },
  reminders: { kind: 'native', token: 'reminders' },
  routines: { kind: 'native', token: 'scheduled-actions' },
  interests: { kind: 'native', token: 'interests' },
  habits: { kind: 'native', token: 'habits' },
  health: { kind: 'native', token: 'health-metrics' },
  journals: { kind: 'native', token: 'journals' },
  peers: { kind: 'native', token: 'peer-connections' },
  meetings: { kind: 'workspace', id: 'meetings' },
  skills: { kind: 'native', token: 'skills' },
  mcp: { kind: 'native', token: 'mcp-servers' },
  plugins: { kind: 'native', token: 'plugins' },
  radio: { kind: 'widget', id: 'radio' },
} as const satisfies Readonly<Record<string, SceneActivity>>;
export type ActivityKey = keyof typeof ACTIVITY_CATALOGUE;
/** The activity each venue's storefront opens: one per venue of the catalogue, none missing. */
export const VENUE_ACTIVITY = {
  clinic: 'language-clinic',
  pharmacy: 'language-pharmacy',
  agency: 'language-agency',
  bookshop: 'language-bookshop',
  cafe: 'language-cafe',
  trattoria: 'language-trattoria',
  station: 'language-station',
  hotel: 'language-hotel',
  post_office: 'language-post_office',
  coworking: 'language-coworking',
  pub: 'language-pub',
  boutique: 'language-boutique',
  bakery: 'language-bakery',
  tapas: 'language-tapas',
  teahouse: 'language-teahouse',
  noodles: 'language-noodles',
  market: 'language-market',
  tourist_office: 'language-tourist_office',
} as const satisfies Readonly<Record<VenueId, ActivityKey>>;
export function authoredActivity(key: string | undefined): SceneActivity | null {
  return key && Object.hasOwn(ACTIVITY_CATALOGUE, key)
    ? ACTIVITY_CATALOGUE[key as ActivityKey]
    : null;
}
