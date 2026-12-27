/**
 * The destinations this instance offers NOW — one list for the header, the
 * menu the logo opens on a phone and the world's « Application » links.
 *
 * `visibleDestinations` reads flags; WHICH value each flag takes is decided
 * here, once. The deployment ceiling mounts a section's routes and the
 * operator's switch can still close them (ADR-280): every gated destination
 * is offered where the instance offers it now, so a destination the operator
 * switched off is a dead link nowhere. News retains a passive archive door
 * when its published spending switch is off; its acts have their own guard.
 * The header spelled four of the six by
 * hand and read the meetings and the knowledge spaces from their ceilings;
 * the world's list read the ceilings alone.
 */
import { worldAvailable } from '@/features/world/availability';
import type { AppConfig } from '@/hooks/useAppConfig';
import { settingsCapabilityVerdicts } from '@/hooks/useSettingsAvailability';
import {
  navEntries,
  visibleDestinations,
  type DashboardDestination,
  type DashboardNavEntry,
  type DestinationFeatures,
} from '@/lib/dashboard-nav';
import { isSectionAvailable, SETTINGS_SEARCH_META } from '@/lib/settings-search';
import { feedAvailable } from '@/lib/feed/availability';
import { mediaAvailable } from '@/lib/media/availability';
import { newsRecordsAvailable } from '@/lib/news/availability';
import { meetingsAvailable } from '@/lib/meetings/availability';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import { smsAvailable } from '@/lib/sms/availability';
import { workbenchAvailable } from '@/lib/workbench/availability';
import { workboardAvailable } from '@/lib/workboard/availability';
import { writingAvailable } from '@/lib/writing/availability';
import { languageQuarterAvailable, theatreAvailable } from '@/lib/training/availability';

/** What the list is read from: the deployment's ceilings and the operator's switches. */
export interface OfferConfig {
  features?: DestinationFeatures;
  capabilities?: AppConfig['capabilities'];
}

/**
 * @param config - The app configuration (`useAppConfig().config`), possibly not loaded.
 * @returns The destinations of the table this instance offers now, in order.
 */
export function offeredDestinations(
  config: OfferConfig | null | undefined
): readonly DashboardDestination[] {
  // `Required`: a flag added to the table with no door here fails the type
  // check, rather than hiding its destination or reading a ceiling.
  const offered: Required<DestinationFeatures> = {
    feed_enabled: feedAvailable(config),
    language_quarter_enabled: languageQuarterAvailable(config),
    theatre_enabled: theatreAvailable(config),
    world_enabled: worldAvailable(config),
    media_enabled: mediaAvailable(config),
    news_enabled: newsRecordsAvailable(config),
    workbench_enabled: workbenchAvailable(config),
    // The SMS are a section of « Tools », right after the mailbox (owner, 2026-12-01):
    // the row draws their own door only where the instance offers them and no tools.
    sms_enabled: smsAvailable(config) && !workbenchAvailable(config),
    meetings_enabled: meetingsAvailable(config),
    workboard_enabled: workboardAvailable(config),
    rag_spaces_enabled: ragSpacesAvailable(config),
    writing_enabled: writingAvailable(config),
  };
  return visibleDestinations(offered);
}

/**
 * The header row this instance offers NOW: its destinations, and its groups
 * with the members offered — a settings section among them only where the
 * settings pane would mount it (`isSectionAvailable`, the pane's own gate).
 *
 * Read like the destinations: what is not known yet is closed, so a door never
 * flashes in before the configuration answers. What the header cannot learn
 * without a request of its own — the device's vibration, the debug panel's
 * grant, the model that lives in the account — is closed too: no group member
 * depends on any of them.
 *
 * @param config - The layout's read of the app configuration, possibly not loaded.
 * @param isSuperuser - Whether the account administers the instance.
 * @returns The row's entries, in display order.
 */
export function offeredNavEntries(
  config: AppConfig | null,
  isSuperuser: boolean
): readonly DashboardNavEntry[] {
  const availability = {
    isSuperuser,
    ...settingsCapabilityVerdicts(config),
    hapticsSupported: false,
    debugUserAccess: false,
    livedIn: false,
  };
  return navEntries(offeredDestinations(config), token =>
    isSectionAvailable(SETTINGS_SEARCH_META[token].gate, availability)
  );
}
