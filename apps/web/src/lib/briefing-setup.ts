/**
 * Cards that are not configured yet (W7) — naming the silence.
 *
 * ## The defect
 *
 * `BriefingCard` returns `null` on `status === 'not_configured'`, and SEVEN of
 * the nine cards can reach that status: weather, agenda, mails, birthdays,
 * health, tasks and documents each raise `ConnectorNotConfiguredError` when
 * their source is missing (`apps/api/src/domains/briefing/fetchers.py`). Only
 * `reminders` and `for_you` always resolve — and both are empty for a new
 * account.
 *
 * So the very first screen after signing up renders two empty cards and seven
 * invisible holes: no card, no message, no path to the settings. The existing
 * fallback in `TodayBriefing` only covers the case where the user HID every
 * card themselves (`sections.length === 0`), which is a different situation.
 *
 * ## What this module does
 *
 * It answers, purely: among the cards the user actually wants to see, which
 * ones are waiting for a configuration, and where does each one get configured.
 * The rendering is one discreet line — never seven promotional cards, which
 * would be worse than the silence, and unaffordable on mobile.
 *
 * Hidden cards are deliberately excluded: asking someone to connect a card they
 * chose to hide would be noise, not help.
 */

import {
  BRIEFING_SECTION_NAMES,
  ERROR_CODE_LOCATION_NOT_CONFIGURED,
  type BriefingSection,
  type CardsBundle,
} from '@/types/briefing';
import { type SettingsSectionToken } from '@/lib/settings-sections';

/**
 * Where each card gets configured.
 *
 * Verified against the fetchers, one raise site at a time:
 *  - weather      → the person's ADDRESS (`location_not_configured`), the one
 *                   piece they own: the provider is the instance's Google
 *                   Weather (ADR-307), so any other `not_configured` is the
 *                   INSTANCE's ({@link PERSON_FIXABLE_ONLY})
 *  - agenda/mails/birthdays/tasks/documents → the corresponding connector
 *  - health       → the `health-metrics` toggle (or the server-side flag)
 *  - reminders/for_you → local tables, never `not_configured`, hence `null`
 *  - workboard    → `not_configured` only when the INSTANCE switched the
 *                   workboard off (ADR-280): nothing the person can configure,
 *                   hence `null` — and {@link INSTANCE_GATED_SECTIONS} keeps it
 *                   out of the hint altogether
 *
 * `null` means "this card cannot report a missing configuration", NOT "we do
 * not know where to send the user" — the completeness test pins the difference.
 */
export const SECTION_SETTINGS_TARGET: Readonly<
  Record<BriefingSection, SettingsSectionToken | null>
> = {
  weather: 'location',
  agenda: 'connectors',
  mails: 'connectors',
  birthdays: 'connectors',
  tasks: 'connectors',
  documents: 'connectors',
  health: 'health-metrics',
  sms: 'sms',
  reminders: null,
  for_you: null,
  workboard: null,
  // The person's country and favourite channels have defaults: nothing to set up first.
  media: null,
  news: 'news',
};

/**
 * Cards whose `not_configured` is the INSTANCE's decision, never a setting the
 * person could change. The hint names cards waiting for the person; naming one
 * of these would ask them to configure what only an operator can switch on.
 */
export const INSTANCE_GATED_SECTIONS: ReadonlySet<BriefingSection> = new Set<BriefingSection>([
  'workboard',
  // SMS returns not_configured only when the deployment disables it.
  'sms',
  // So does Media: the section switched off by the instance, or a country it no longer serves.
  'media',
]);

/**
 * Cards that reach the hint only with ONE error code: the piece the person
 * owns. Any other `not_configured` of such a card is the instance's decision —
 * the weather's provider is the instance's Google Weather (ADR-307), so a card
 * the instance withholds names nothing the person could switch on.
 */
export const PERSON_FIXABLE_ONLY: ReadonlyMap<BriefingSection, string> = new Map<
  BriefingSection,
  string
>([
  ['weather', ERROR_CODE_LOCATION_NOT_CONFIGURED],
  ['news', 'news_sources_not_configured'],
]);

/** Whether a `not_configured` card waits for the PERSON, not the instance. */
function waitsForThePerson(
  section: BriefingSection,
  errorCode: string | null | undefined
): boolean {
  if (INSTANCE_GATED_SECTIONS.has(section)) return false;
  const only = PERSON_FIXABLE_ONLY.get(section);
  return only === undefined || errorCode === only;
}

/**
 * Where ONE unconfigured card sends the person.
 *
 * The section's own destination, unless the server named the missing piece:
 * a weather card with a provider and no address (`location_not_configured`)
 * is fixed in the location settings — the connectors page, where its provider
 * already is, would offer a new account nothing to do.
 */
function targetOf(
  section: BriefingSection,
  errorCode: string | null | undefined
): SettingsSectionToken | null {
  if (errorCode === ERROR_CODE_LOCATION_NOT_CONFIGURED) return 'location';
  return SECTION_SETTINGS_TARGET[section];
}

/** A card the user wants to see but that has no data source yet. */
export interface UnconfiguredCard {
  section: BriefingSection;
  /** Settings section to deep-link to, when one exists. */
  target: SettingsSectionToken | null;
}

/** A source-management label is more actionable than the unconfigured card's title. */
export const SETUP_LINK_LABEL_KEYS: Readonly<Partial<Record<BriefingSection, string>>> = {
  news: 'dashboard.briefing.cards.news.sources',
};

/**
 * List the visible cards that report a missing configuration.
 *
 * Args:
 *   cards: The bundle returned by `/briefing/cards`.
 *   visible: The sections the user actually displays, in preference order.
 *
 * Returns:
 *   One entry per unconfigured card, in the order the grid uses. Empty when
 *   everything is configured — the caller then renders nothing at all.
 */
export function unconfiguredCards(
  cards: CardsBundle | undefined,
  visible: readonly BriefingSection[]
): UnconfiguredCard[] {
  if (!cards) return [];
  return visible
    .filter(
      section =>
        cards[section]?.status === 'not_configured' &&
        waitsForThePerson(section, cards[section]?.error_code)
    )
    .map(section => ({ section, target: targetOf(section, cards[section]?.error_code) }));
}

/** Completeness guard: the table must cover every declared section. */
export function assertSettingsTargetCompleteness(): void {
  const missing = BRIEFING_SECTION_NAMES.filter(section => !(section in SECTION_SETTINGS_TARGET));
  if (missing.length > 0) {
    throw new Error(`SECTION_SETTINGS_TARGET is missing: ${missing.join(', ')}`);
  }
}
