import type { SettingsSectionToken } from '@/lib/settings-sections';
import type { GeneratedAssetTab } from '@/types/generated-assets';
import type { SceneActivity, WorldWorkspace } from './activity-catalogue';
import type { LanguageVenue } from '@/types/training';
import type { FolkId } from './quarter-folk';
import type { AppConfig } from '@/hooks/useAppConfig';
import { bookmarksReadable } from '@/lib/bookmarks/availability';
import { meetingsAvailable } from '@/lib/meetings/availability';
import { ragSpacesAvailable } from '@/lib/rag-spaces/availability';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import { smsAvailable } from '@/lib/sms/availability';
import { workboardAvailable } from '@/lib/workboard/availability';
import { languageQuarterAvailable, theatreAvailable } from '@/lib/training/availability';
import { worldActions } from './functions';
import type { BoardFilters } from '@/types/workboard';
import type { DashboardDestination } from '@/components/dashboard/DashboardNavigation';
import { CABINET_GAMES, type CabinetId } from './game-catalogue';
import type { TextTranslator } from '@/i18n/types';

export const WORKSPACE_SELECTION = {
  language: 'world-language',
  theatre: 'world-theatre',
  dashboard: 'world-dashboard',
  registers: 'world-registers',
  relations: 'world-relations',
  meetings: 'world-meetings',
  workboard: 'world-workboard',
  focus: 'world-focus',
  alerts: 'world-alerts',
  sms: 'world-sms',
  spaces: 'world-spaces',
} as const satisfies Record<WorldWorkspace, string>;
export type WorkspaceSelection = (typeof WORKSPACE_SELECTION)[WorldWorkspace];
/** A workspace titled by its own page's title rather than a world activity's name. */
const WORKSPACE_TITLES: Partial<Record<WorldWorkspace, string>> = {
  registers: 'registers.title',
  spaces: 'spaces.title',
};
export type WorldSelection =
  | SettingsSectionToken
  | WorkspaceSelection
  | 'lia'
  | 'lia-menu'
  | 'catalogue'
  | 'place'
  | 'world-peers'
  | 'configuration'
  | 'world-radio'
  | 'world-arcade'
  | 'world-avatar';
export interface ActivityEntry {
  cabinet?: CabinetId;
  selection: WorldSelection;
  draft?: string;
  tab?: GeneratedAssetTab;
  venue?: LanguageVenue;
  /** The character of the quarter the person came to talk with. */
  npc?: FolkId;
  meetingId?: string;
  workboardFilters?: BoardFilters;
  ticketId?: string;
  smsMessageId?: string;
  smsReply?: boolean;
}
export function dashboardEntry(destination: DashboardDestination): ActivityEntry {
  switch (destination.kind) {
    case 'theatre':
    case 'language':
      return { selection: WORKSPACE_SELECTION[destination.kind] };
    case 'focus':
      return { selection: WORKSPACE_SELECTION.focus };
    case 'settings':
      return { selection: destination.token ?? 'configuration' };
    case 'draft':
      return { selection: 'lia', draft: destination.draft };
    case 'workboard':
      return {
        selection: WORKSPACE_SELECTION.workboard,
        workboardFilters: destination.filters,
        ticketId: destination.ticketId,
      };
    case 'meeting':
      return { selection: WORKSPACE_SELECTION.meetings, meetingId: destination.id };
    case 'gallery':
      return { selection: 'generated-assets', tab: destination.tab };
    case 'registers':
      return { selection: WORKSPACE_SELECTION.registers };
    case 'sms':
      return {
        selection: WORKSPACE_SELECTION.sms,
        smsMessageId: destination.messageId,
        ...(destination.reply ? { smsReply: true } : {}),
      };
  }
}
type Translate = TextTranslator;
export function workspaceFromSelection(selection: WorldSelection): WorldWorkspace | null {
  for (const id of Object.keys(WORKSPACE_SELECTION) as WorldWorkspace[])
    if (WORKSPACE_SELECTION[id] === selection) return id;
  return null;
}
/** Project one authorized activity identity into its stable modal/non-modal hosts. */
export function activityPresentation(selection: WorldSelection | null, authorized: boolean) {
  const open = authorized && selection !== null;
  const conversation = selection === 'lia';
  const dashboardOpen = open && selection === WORKSPACE_SELECTION.dashboard;
  return {
    open,
    conversation,
    dashboardOpen,
    nativeOpen: open && !dashboardOpen,
    dockActive: open && conversation,
  };
}
export function activityEntry(activity: SceneActivity | 'lia', t: Translate): ActivityEntry {
  if (activity === 'lia') return { selection: 'lia-menu' };
  switch (activity.kind) {
    case 'arcade':
      return { selection: 'world-arcade', cabinet: activity.id };
    case 'world':
      return { selection: 'world-avatar' };
    case 'native':
      return { selection: activity.token };
    case 'gallery':
      return { selection: 'generated-assets', tab: activity.tab };
    case 'workspace':
      return {
        selection: WORKSPACE_SELECTION[activity.id],
        ...(activity.venue && { venue: activity.venue }),
        ...(activity.npc && { npc: activity.npc }),
      };
    case 'widget':
      return { selection: 'world-radio' };
    case 'compose':
      return { selection: 'lia', draft: t('world.activities.' + activity.id + '_draft') };
    case 'command':
      return {
        selection: 'lia',
        draft: worldActions(t).find(item => item.id === activity.id)?.insertText,
      };
  }
}
export function activityTitle(activity: SceneActivity, t: Translate): string {
  switch (activity.kind) {
    case 'arcade':
      return t('world.arcade.games.' + CABINET_GAMES[activity.id] + '.title');
    case 'world':
      return t('world.avatar.change');
    case 'native':
      return t(SETTINGS_SEARCH_META[activity.token].titleKey);
    case 'gallery':
      return t('world.activities.gallery', {
        family: t('settings.generated_assets.family.' + activity.tab),
      });
    case 'workspace':
      if (activity.venue) return t('languageQuarter.venues.' + activity.venue);
      return t(WORKSPACE_TITLES[activity.id] ?? 'world.activities.' + activity.id);
    case 'widget':
      return t('radio.page.title');
    case 'compose':
      return t('world.activities.' + activity.id);
    case 'command':
      return worldActions(t).find(item => item.id === activity.id)?.label ?? '';
  }
}
/**
 * Whether a workspace may open: what the instance offers NOW.
 *
 * The deployment ceiling mounts a workspace's routes and the operator's switch
 * can still close them (ADR-280); read from the ceiling alone, a workspace
 * stayed offered after the switch and opened on a refusal.
 */
export function workspaceAvailable(id: WorldWorkspace, config: AppConfig | null): boolean {
  const gates: Partial<Record<WorldWorkspace, boolean>> = {
    language: languageQuarterAvailable(config),
    theatre: theatreAvailable(config),
    meetings: meetingsAvailable(config),
    workboard: workboardAvailable(config),
    sms: smsAvailable(config),
    spaces: ragSpacesAvailable(config),
  };
  return Object.hasOwn(gates, id) ? gates[id] === true : true;
}

export function activityAvailable(
  activity: SceneActivity | 'lia',
  policy: {
    native: ReadonlySet<SettingsSectionToken>;
    commands: ReadonlySet<string>;
    radio: boolean;
    config: AppConfig | null;
  }
): boolean {
  if (activity === 'lia') return true;
  switch (activity.kind) {
    case 'arcade':
      return policy.config?.features.world_arcade_enabled === true;
    case 'world':
      return true;
    case 'native':
      return policy.native.has(activity.token);
    case 'gallery':
      return (
        policy.native.has('generated-assets') &&
        (activity.tab !== 'bookmarks' || bookmarksReadable(policy.config))
      );
    case 'workspace':
      return workspaceAvailable(activity.id, policy.config);
    case 'widget':
      return policy.radio;
    case 'compose':
      return true;
    case 'command':
      return policy.commands.has(activity.id);
  }
}

/** Activity discovery opens the real workspace; the separate settings menu keeps native configuration. */
export function catalogueSelection(selection: WorldSelection, settings: boolean): WorldSelection {
  if (settings) return selection;
  // The workboard is no settings section any more (owner, 2026-11-11): its
  // workspace is reached from the desk, never from a function of this list.
  const workspace = {
    meetings: 'world-meetings',
    sms: 'world-sms',
  } as const;
  return Object.hasOwn(workspace, selection)
    ? workspace[selection as keyof typeof workspace]
    : selection;
}
