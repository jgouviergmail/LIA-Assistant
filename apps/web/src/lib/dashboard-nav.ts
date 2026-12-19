/**
 * The dashboard's destinations, in one place (A2, extended by R01).
 *
 * Below `dock` (1184 px since 2026-12-01, after the complete row ran under the
 * controls at 1024 px; `lg` since R01 — five destinations clipped in
 * fr/de/es/it between 768 and 1024 px) the header's `<nav>` is hidden, and nothing once
 * replaced it: a phone user could reach the dashboard (through the logo) and
 * no other page at all. The way back existed only by typing a URL.
 *
 * This table is what both surfaces render: the desktop `<nav>` and the mobile
 * menu the logo opens. Two lists would drift, and the one that drifted would be
 * the mobile one — the one nobody looks at on a large screen.
 *
 * Knowledge spaces also have their own destination after the workboard; the
 * chat indicator and settings section remain direct doors to the same screen.
 *
 * A GROUP gathers several doors behind one entry of the row (owner, 2026-11-20):
 * the destinations that name it, then the settings sections it declares. Both
 * renderers read the row through `navEntries`, never the table and the groups
 * apart.
 */

import type { SettingsSectionToken } from '@/lib/settings-sections';

/**
 * The flags a destination may depend on, named after the deployment flags of
 * `useAppConfig().features`. What each is WORTH is decided by
 * `offeredDestinations` (`components/dashboard/offered-destinations.ts`): what
 * the instance offers now, the operator's switch included — never the
 * deployment ceiling alone.
 */
export interface DestinationFeatures {
  feed_enabled?: boolean;
  language_quarter_enabled?: boolean;
  theatre_enabled?: boolean;
  world_enabled?: boolean;
  media_enabled?: boolean;
  news_enabled?: boolean;
  meetings_enabled?: boolean;
  workbench_enabled?: boolean;
  sms_enabled?: boolean;
  rag_spaces_enabled?: boolean;
  workboard_enabled?: boolean;
  writing_enabled?: boolean;
}

/** A destination of the dashboard shell. */
export interface DashboardDestination {
  /** Path suffix appended to the localized `/dashboard` root ('' = the root). */
  segment:
    | ''
    | 'feed'
    | 'chat'
    | 'weather'
    | 'tools'
    | 'world'
    | 'media'
    | 'news'
    | 'relations'
    | 'sms'
    | 'meetings'
    | 'workboard'
    | 'focus'
    | 'language'
    | 'theatre'
    | 'health'
    | 'spaces'
    | 'writing'
    | 'notifications'
    | 'settings'
    | 'faq';
  /** i18n key of the visible label. */
  labelKey: string;
  /**
   * Instance flag the destination needs. Absent = always offered. A gated
   * destination whose flag is off is not a dead link, it does not exist:
   * every renderer reads the table through `offeredDestinations`.
   */
  feature?: keyof DestinationFeatures;
  /**
   * Stamp the link with the screen the reader is leaving (`?from=`), so the
   * destination can offer a way BACK to it (`lib/back-origin.ts`).
   *
   * Declared per destination rather than applied to all: an origin nobody
   * reads is a query parameter on every URL of the app, and only a screen
   * that draws a back button has any use for one. Meetings is that screen —
   * six doors lead to it and its list had no way back at all (owner,
   * 2026-09-10).
   */
  carriesOrigin?: boolean;
  /**
   * The group of the row the destination is reached through (`DASHBOARD_NAV_GROUPS`).
   * Absent = the destination is an entry of the row itself.
   */
  group?: DashboardNavGroupId;
}

/** The groups of the header row. */
export type DashboardNavGroupId = 'inform' | 'document' | 'training';

/** A group of the header row: ONE entry opening the doors it gathers. */
export interface DashboardNavGroup {
  id: DashboardNavGroupId;
  /** i18n key of the group's name: the trigger's accessible name, the row's title, the menu's heading. */
  labelKey: string;
  /**
   * Settings sections the group opens after its destinations, in menu order.
   * Each is named by the title its section wears (`SETTINGS_SEARCH_META`).
   */
  settingsSections: readonly SettingsSectionToken[];
}

/**
 * 2026-11-20 (owner): one group gathers what a person practises for themselves —
 * Focus, Theatre, the Language Quarter and the Health data page. Habits remain in
 * Settings, outside this menu.
 *
 * 2026-12-01 (owner): the row is three rubrics, each named by what a person comes
 * to do. « S'informer » gathers the weather, the Media section and News;
 * « Documenter » the meetings, the workboard, the knowledge spaces and the writing
 * desk; the practice group is renamed « S'entraîner ».
 */
export const DASHBOARD_NAV_GROUPS: Readonly<Record<DashboardNavGroupId, DashboardNavGroup>> = {
  inform: { id: 'inform', labelKey: 'navigation.inform', settingsSections: [] },
  document: { id: 'document', labelKey: 'navigation.document', settingsSections: [] },
  training: { id: 'training', labelKey: 'navigation.training', settingsSections: [] },
};

/**
 * Display order, shared by the desktop nav and the mobile menu.
 *
 * 2026-08-03: `notifications` joins the table, to the right of `relations` —
 * what LIA sends the reader was scattered across four settings sections
 * (device notifications, proactivity, interests, channels) with no single
 * place answering "what reached me, and what is coming?".
 *
 * 2026-09-03 (ADR-258): `meetings` joins between `relations` and
 * `notifications` — the recordings and their minutes had a page, a settings
 * section and a slash command, but no door in the header. SEVEN labels is the
 * widest this row has ever been; the renderer keeps labels from `xl`, and the
 * header paid for the seventh elsewhere: the language control shows its flag
 * alone at every width (the popup names the languages) and the personality
 * title waits for `2xl`. The label is deliberately SHORT in every locale.
 *
 * 2026-10-31 (ADR-369): `tools` joins the row — the « Tools » section where
 * the person reads and acts on their own services by hand. It is gated like
 * the world: offered only where the instance offers it NOW
 * (`workbenchAvailable`, the operator's switch included). NINE labels fit the
 * `2xl` row in German only with the short « Start » and « Tools » (measured on
 * dev: « Startseite » + « Werkzeuge » overflowed by 49 px, every other locale
 * fitting). The row is capped at 1536 px, so a wider breakpoint buys NO room:
 * a tenth destination must be paid for elsewhere.
 *
 * 2026-10-31 (owner): `tools` sits right after `world`, whose label was « 3D »
 * in every language. 2026-11-20 (owner): it is the world's own title,
 * « Le monde de LIA » (`world.title`, in each language).
 *
 * 2026-10-31 (owner): `sms` joins right after `relations` — the SMS themselves
 * (consult, block a sender, erase), moved out of Settings › SMS, which keeps
 * how SMS reach LIA. Gated like the tools: offered where the instance offers SMS
 * NOW (`smsAvailable`, the operator's switch included).
 *
 * 2026-10-31 (owner): the desktop row draws the destinations as ICONS ALONE at
 * every width — the label is the accessible name, and the menu the logo opens
 * below `dock` still writes it out. Ten labels no longer fit the `2xl` row
 * (measured: the last destination ran under the controls in fr/de/es/it at
 * 1536 px), and the row's width stopped depending on how long a label is in one
 * language. The label was the browser's tooltip too until 2026-11-26 (owner):
 * under a mouse the row now draws it itself, as the title of the pointed icon
 * (`DashboardHeaderNav`, `lib/dock/`).
 *
 * 2026-11-04 (owner): the row stands on the pages' rail, so a wider window gives
 * it room up to the rail's ceiling, where it was capped at 1536 px.
 *
 * 2026-11-11 (owner): `workboard` joins right after `meetings`. ADR-276 had
 * refused the board a door here (D16: seven labels was the measured maximum)
 * and reached it from a settings section; the row has drawn icons alone since
 * 2026-10-31, so a twelfth slot is 40 px, and the settings section is gone —
 * its figures stand above the board's own filters. Gated like the tools and
 * the SMS: offered where the instance offers the board NOW
 * (`workboardAvailable`, the operator's switch included).
 *
 * 2026-11-20 (owner): Focus, Theatre and the Language Quarter leave the row for
 * the « Dévelop. personnel » group (`DASHBOARD_NAV_GROUPS`), right before the
 * alerts, in that order. The group stands where its first member stands here.
 *
 * 2026-11-20 (owner): `weather` joins right after `chat` — the person's place
 * read in full (the conditions, the hours, the days, the official alerts),
 * where the dashboard's card is a glance.
 *
 * 2026-11-21 (owner): the row is reordered — `tools` and `sms` right after
 * `chat`; `weather` and `world` right after `spaces`, before the
 * « Dévelop. personnel » group. The relative orders above that this replaces
 * (`tools` after `world`, `sms` after `relations`, `weather` after `chat`) no
 * longer hold; `meetings` → `workboard` → `spaces` still follow each other.
 *
 * 2026-11-26 (owner): `media` joins right after `world` — the TV guides and the
 * cinema. Gated like the world: offered where the instance offers it NOW
 * (`mediaAvailable`, the operator's switch included). A « Loisirs » group gathers
 * the two only if the row ever overflows at `dock` (then 1064 px; 1184 px after the 2026-12-01 proof).
 *
 * 2026-12-01 (owner): the row reads Home, Chat, Tools, Relations, « S'informer »
 * (weather, Media, News), « Documenter » (meetings, workboard, knowledge, writing),
 * « S'entraîner », the world, the alerts, the settings and the help. The orders
 * above that this replaces no longer hold. The SMS are a tool of « Tools », right
 * after the mailbox (`lib/workbench/sections.ts`): their destination stays in the
 * table for an instance that offers the SMS and no tools, the one place its door
 * is drawn in the row (`offeredDestinations`).
 *
 * 2026-12-14 (owner, ADR-422): `feed` joins right after Home — the person's context in one
 * list of cards. Gated like the tools: offered where the instance offers it NOW
 * (`feedAvailable`, the operator's switch included).
 */
export const DASHBOARD_DESTINATIONS: readonly DashboardDestination[] = [
  { segment: '', labelKey: 'navigation.dashboard' },
  { segment: 'feed', labelKey: 'navigation.feed', feature: 'feed_enabled' },
  { segment: 'chat', labelKey: 'navigation.chat' },
  { segment: 'tools', labelKey: 'navigation.tools', feature: 'workbench_enabled' },
  { segment: 'sms', labelKey: 'navigation.sms', feature: 'sms_enabled' },
  { segment: 'relations', labelKey: 'navigation.relations' },
  { segment: 'weather', labelKey: 'navigation.weather', group: 'inform' },
  { segment: 'media', labelKey: 'navigation.media', feature: 'media_enabled', group: 'inform' },
  { segment: 'news', labelKey: 'navigation.news', feature: 'news_enabled', group: 'inform' },
  {
    segment: 'meetings',
    labelKey: 'navigation.meetings',
    feature: 'meetings_enabled',
    carriesOrigin: true,
    group: 'document',
  },
  {
    segment: 'workboard',
    labelKey: 'navigation.workboard',
    feature: 'workboard_enabled',
    group: 'document',
  },
  {
    segment: 'spaces',
    labelKey: 'navigation.spaces',
    feature: 'rag_spaces_enabled',
    group: 'document',
  },
  {
    segment: 'writing',
    labelKey: 'navigation.writing',
    feature: 'writing_enabled',
    group: 'document',
  },
  { segment: 'focus', labelKey: 'navigation.focus', group: 'training' },
  {
    segment: 'theatre',
    labelKey: 'navigation.theatre',
    feature: 'theatre_enabled',
    group: 'training',
  },
  {
    segment: 'language',
    labelKey: 'navigation.language',
    feature: 'language_quarter_enabled',
    group: 'training',
  },
  { segment: 'health', labelKey: 'navigation.health', group: 'training' },
  { segment: 'world', labelKey: 'navigation.world', feature: 'world_enabled' },
  { segment: 'notifications', labelKey: 'navigation.notifications' },
  { segment: 'settings', labelKey: 'navigation.settings' },
  { segment: 'faq', labelKey: 'navigation.faq' },
];

/**
 * The header row's icon geometry from `dock` (owner, 2026-10-31; the row's
 * breakpoint since 2026-11-26, `lg` before): every icon —
 * a destination or a control — takes this 36 px slot, and both groups space
 * their icons by this gap, so the row stands at ONE pitch on both sides. Below
 * `dock` the destinations live in the logo's menu and the controls keep their
 * 44 px touch target (both pinned by the header-reachability spec). Whole
 * literal classes: Tailwind only generates what it reads written out.
 */
export const HEADER_ICON_SLOT = 'dock:h-9 dock:w-9 dock:min-w-9 dock:px-0';
export const HEADER_ICON_GAP = 'dock:gap-1';

/**
 * The horizontal frame of a dashboard page, which the notice above it takes too.
 * The rail is every page's and the header's, centred under the theme's
 * `--container-page` (owner, 2026-11-04: half as wide again as the 1280 px it was,
 * so that the interface breathes when the screen allows it). The window is the
 * « Tools » section's (owner, 2026-11-04: on any screen a tool had the rail's
 * 1216 px): from `lg` the whole window behind a 16 px gutter, and below `lg` the
 * same frame as the rail. The rail's gutter grows with the window instead of
 * stepping (`gutter-page`, styles/globals.css; owner, 2026-11-26), so a wider
 * window never narrows a page. Whole literal classes, as above.
 */
export const PAGE_FRAME_RAIL = 'w-full max-w-page mx-auto gutter-page';
export const PAGE_FRAME_WINDOW = 'w-full gutter-page lg:px-4';

/**
 * The table, filtered by what each flag is worth.
 *
 * The rule alone: it does not decide a flag's value. Production code reaches
 * it through `offeredDestinations`, its one caller (guarded), which gives each
 * flag the effective state of its capability.
 *
 * Args:
 *   features: The value of each flag, possibly unknown — an unknown flag
 *     reads as OFF, so a gated destination never flashes in before the
 *     configuration answers.
 *
 * Returns:
 *   The table, in order, without the gated destinations whose flag is off.
 */
export function visibleDestinations(
  features: DestinationFeatures | null | undefined
): readonly DashboardDestination[] {
  return DASHBOARD_DESTINATIONS.filter(
    destination => destination.feature === undefined || features?.[destination.feature] === true
  );
}

/** One entry of the header row: a destination, or a group and the members it offers. */
export type DashboardNavEntry =
  | { kind: 'destination'; destination: DashboardDestination }
  | {
      kind: 'group';
      group: DashboardNavGroup;
      /** Its offered destinations, in table order. */
      destinations: readonly DashboardDestination[];
      /** Its offered settings sections, in the group's order. */
      settingsSections: readonly SettingsSectionToken[];
    };

/**
 * The header row, composed from the destinations and the settings sections offered.
 *
 * A group stands where its first member stands in the table, whether or not
 * that member is offered, so it never moves along the row from one instance to
 * another; a group with no member offered does not exist, and a group this
 * instance offers ONE door of is that door, in the group's place.
 *
 * Args:
 *   offered: The destinations offered (`offeredDestinations`), in table order.
 *   sectionOffered: Whether a settings section exists for this account here.
 *
 * Returns:
 *   The row's entries, in display order.
 */
export function navEntries(
  offered: readonly DashboardDestination[],
  sectionOffered: (token: SettingsSectionToken) => boolean
): readonly DashboardNavEntry[] {
  const offeredSegments = new Set(offered.map(destination => destination.segment));
  const entries: DashboardNavEntry[] = [];
  const placed = new Set<DashboardNavGroupId>();
  for (const destination of DASHBOARD_DESTINATIONS) {
    const id = destination.group;
    if (id === undefined) {
      if (offeredSegments.has(destination.segment)) {
        entries.push({ kind: 'destination', destination });
      }
      continue;
    }
    if (placed.has(id)) continue;
    placed.add(id);
    const group = DASHBOARD_NAV_GROUPS[id];
    const destinations = DASHBOARD_DESTINATIONS.filter(
      member => member.group === id && offeredSegments.has(member.segment)
    );
    const settingsSections = group.settingsSections.filter(sectionOffered);
    const [only] = destinations;
    if (only !== undefined && destinations.length + settingsSections.length === 1) {
      // A rubric gathering ONE door is that door: no menu to open for a single choice.
      entries.push({ kind: 'destination', destination: only });
    } else if (destinations.length + settingsSections.length > 0) {
      entries.push({ kind: 'group', group, destinations, settingsSections });
    }
  }
  return entries;
}

/**
 * Route of a destination, before localization.
 *
 * Args:
 *   segment: The destination's segment.
 *
 * Returns:
 *   `/dashboard` for the root, `/dashboard/<segment>` otherwise.
 */
export function destinationPath(segment: DashboardDestination['segment']): string {
  return segment ? `/dashboard/${segment}` : '/dashboard';
}

// Deliberately NO active-state helper here: the layout already owns
// `isActiveRoute`, which handles nested routes (`/dashboard/settings/x` still
// highlights Settings). A second implementation would be the one that drifts.
