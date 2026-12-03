/**
 * Where each card of the home leads (owner, 2026-12-02): its icon opens its section's page.
 *
 * Exhaustive BY TYPE (`Record<BriefingSection, …>`), like the cards' icons: a new card says
 * where it leads, or that it has no page of its own (`null`). A page this instance does not
 * offer now is no door: the verdicts are the header's own (`offered-destinations`), and a tool
 * of « Tools » is offered with the Tools (`workbenchAvailable`), as the cards' rows open there.
 *
 * Pure: `BriefingCard` reads it with the dashboard layout's configuration.
 */
import type { AppConfig } from '@/hooks/useAppConfig';
import type { Language } from '@/i18n/settings';
import { mediaAvailable } from '@/lib/media/availability';
import { newsRecordsAvailable } from '@/lib/news/availability';
import { smsAvailable } from '@/lib/sms/availability';
import { workbenchAvailable } from '@/lib/workbench/availability';
import { remindersHref } from '@/lib/workbench/section-paths';
import { toolHref } from '@/lib/workbench/search';
import type { WorkbenchToolId } from '@/lib/workbench/types';
import { workboardAvailable } from '@/lib/workboard/availability';
import type { BriefingSection } from '@/types/briefing';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

/** The page a card's icon opens. */
export interface CardPage {
  /** Its localized address. */
  href: string;
  /** i18n key of the page's name, which the link is named for. */
  nameKey: string;
}

type CardPageOf = (lng: Language, config: AppConfig | null) => CardPage | null;

/** A page of the dashboard, offered where `offered` says so (always, without one). */
function page(
  segment: string,
  nameKey: string,
  offered?: (config: AppConfig | null) => boolean
): CardPageOf {
  return (lng, config) =>
    offered === undefined || offered(config)
      ? { href: buildLocalizedPath(`/dashboard/${segment}`, lng), nameKey }
      : null;
}

/** A tool of « Tools », offered with the Tools; `query` names a place in it. */
function tool(id: WorkbenchToolId, query?: string): CardPageOf {
  return (lng, config) =>
    workbenchAvailable(config)
      ? {
          href: query ? `${toolHref(id, lng)}?${query}` : toolHref(id, lng),
          nameKey: `workbench.tools.${id}.label`,
        }
      : null;
}

const NO_PAGE: CardPageOf = () => null;

/** Each card's page. */
const CARD_PAGES: Readonly<Record<BriefingSection, CardPageOf>> = {
  weather: page('weather', 'navigation.weather'),
  agenda: tool('calendar'),
  mails: tool('mail'),
  // A birthday opens its contact; the card gathers people, not a page of its own.
  birthdays: NO_PAGE,
  // Their page of « Tools », or their section of the settings where the Tools are off.
  reminders: (lng, config) => ({
    href: remindersHref(lng, config),
    nameKey: 'reminders.settings.title',
  }),
  health: page('health', 'navigation.health'),
  // The SMS' stable address: it forwards to their section of « Tools » where it is offered.
  sms: page('sms', 'navigation.sms', smsAvailable),
  for_you: NO_PAGE,
  // The view across the lists that shows what the card shows: late, today, coming.
  tasks: tool('tasks', 'view=timeline'),
  // The card lists the files of the connected drive: the files tool opens them.
  documents: tool('files'),
  workboard: page('workboard', 'navigation.workboard', workboardAvailable),
  media: page('media', 'navigation.media', mediaAvailable),
  news: page('news', 'navigation.news', newsRecordsAvailable),
};

/**
 * @param kind - The card.
 * @param lng - The page's language.
 * @param config - The app configuration, possibly not loaded (then only an ungated page).
 * @returns The page the card's icon opens; null where it has none on this instance.
 */
export function cardPage(
  kind: BriefingSection,
  lng: Language,
  config: AppConfig | null
): CardPage | null {
  return CARD_PAGES[kind](lng, config);
}
