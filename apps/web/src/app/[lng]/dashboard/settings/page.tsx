'use client';

/**
 * Settings — master-detail shell.
 *
 * A rail of every visible section (grouped by tab and group, each group
 * folded until its band is pressed or one of its sections is opened) beside a
 * pane that mounts ONE section, resolved through `SETTINGS_SECTION_REGISTRY`.
 * With no selection the pane shows the overview cards; below `lg` the rail
 * itself is the landing and the pane takes over the screen with a back control
 * (drill-down).
 *
 * The page renders from the tables (`SETTINGS_SECTIONS` order, shell model
 * groups) — it hand-lists nothing, so a section exists here if and only if
 * the tables declare it, for both audiences at once. The former page spelled
 * out two full layouts (~330 duplicated lines) and stacked 51 collapsed
 * accordions; the section components themselves are unchanged.
 *
 * ## URL contract
 *
 * `?section=<token>` is both the deep-link API (17+ callers via
 * `settingsSectionHref`, OAuth returns, raw links) and the selection state:
 * picking a section writes it with `history.replaceState`, so a reload or a
 * share lands on the same pane; the overview clears it. An unknown token is
 * dropped from the URL and lands on the overview.
 */

import React from 'react';
import { toast } from 'sonner';

import { APP_VERSION } from '@/lib/version';
import { useAuth } from '@/hooks/useAuth';
import { useLanguageParam } from '@/hooks/useLanguageParam';
import { useRouter, useSearchParams } from 'next/navigation';
import { useFeedReturn } from '@/components/feed/FeedVisit';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { CONNECTOR_LABELS, isValidConnectorType } from '@/constants/connectors';
import {
  EXISTING_MAIL_UNACKNOWLEDGED,
  connectorOAuthErrorKey,
} from '@/lib/connectors/oauth-errors';
import { askExistingMailConfirmation } from '@/stores/liaMailboxStore';
import {
  COMPOSIO_RETURN_PARAM,
  COMPOSIO_RETURN_TOOLKIT_PARAM,
  composioReturnNotice,
} from '@/lib/composio';
import {
  MCP_OAUTH_TOAST,
  resolveMcpOAuthOutcome,
  resumeApplicationMCPOAuthReturn,
} from '@/lib/mcp-oauth-callback';
import { FeatureErrorBoundary } from '@/components/errors';
import { PortraitShortcut } from '@/components/settings/PortraitShortcut';
import { SettingsOverview } from '@/components/settings/SettingsOverview';
import { SettingsPane } from '@/components/settings/SettingsPane';
import { SettingsRail } from '@/components/settings/SettingsRail';
import { SettingsSearch } from '@/components/settings/SettingsSearch';
import { useSettingsAvailability } from '@/hooks/useSettingsAvailability';
import { useTranslation } from '@/i18n/client';
import { buildSettingsShellModel } from '@/lib/settings-shell-model';
import { isSettingsSectionToken, type SettingsSectionToken } from '@/lib/settings-sections';
import { cn } from '@/lib/utils';
import { Settings } from '@/lib/icons';
import { SectionHeader } from '@/components/ui/section-header';

interface SettingsPageProps {
  params: Promise<{ lng: string }>;
}

/** Where the rail and the pane stand side by side: below it, the pane has a way back of its own. */
const SETTINGS_WIDE = '(min-width: 1024px)';

/** Rewrite `?section=` in place — selection state, not navigation. */
function writeSectionParam(token: SettingsSectionToken | null): void {
  const url = new URL(window.location.href);
  if (token) {
    url.searchParams.set('section', token);
  } else {
    url.searchParams.delete('section');
  }
  window.history.replaceState({}, '', url.toString());
}

type Translate = ReturnType<typeof useTranslation>['t'];
type ReturnParams = { get(name: string): string | null };
type LandSection = (token: SettingsSectionToken) => void;

/** Drop these query parameters from the address, without a navigation. */
function clearParams(...names: string[]): void {
  const url = new URL(window.location.href);
  for (const name of names) url.searchParams.delete(name);
  window.history.replaceState({}, '', url.toString());
}

function showBulkReconnectOutcome(params: ReturnParams, t: Translate): boolean {
  const provider = params.get('oauth_bulk_provider');
  const mode = params.get('oauth_bulk_mode') ?? 'reconnect';
  const activatedText = params.get('oauth_bulk_activated');
  const deniedText = params.get('oauth_bulk_denied');
  if (
    (provider !== 'google' && provider !== 'microsoft') ||
    (mode !== 'connect' && mode !== 'reconnect') ||
    activatedText === null ||
    !/^\d{1,3}$/.test(activatedText) ||
    deniedText === null ||
    !/^\d{1,3}$/.test(deniedText)
  )
    return false;

  const activated = Number(activatedText);
  const denied = Number(deniedText);
  const messageFamily = mode === 'connect' ? 'bulk_connect' : 'bulk_reconnect';
  if (activated === 0) {
    toast.error(t(`settings.connectors.${messageFamily}.denied`));
  } else if (denied > 0) {
    toast.success(t(`settings.connectors.${messageFamily}.partial`, { activated, denied }));
  } else {
    toast.success(t(`settings.connectors.${messageFamily}.success`, { count: activated }));
  }
  clearParams(
    'oauth_bulk_provider',
    'oauth_bulk_activated',
    'oauth_bulk_denied',
    'oauth_bulk_mode'
  );
  return true;
}

/** Say how a Composio Connect Link's return went (ADR-413); `section` lands the MCP pane. */
function showComposioReturn(params: ReturnParams, t: Translate): boolean {
  const notice = composioReturnNotice(params);
  if (!notice) return false;
  toast[notice.kind](t(notice.key, { toolkit: notice.toolkit }));
  clearParams(COMPOSIO_RETURN_PARAM, COMPOSIO_RETURN_TOOLKIT_PARAM);
  return true;
}

function showConnectorOAuthError(error: string, t: Translate): void {
  if (error === EXISTING_MAIL_UNACKNOWLEDGED) {
    // Not an error to say but a question to ask: the mailbox's card asks it.
    askExistingMailConfirmation();
  } else {
    const key =
      error === 'account_mismatch'
        ? 'settings.connectors.bulk_reconnect.account_mismatch'
        : connectorOAuthErrorKey(error);
    toast.error(t(key));
  }
  clearParams('connector_error');
}

/**
 * A return this page announces: it recognises its own parameters, says the outcome
 * once, cleans them, and may land a section. False: not its return.
 */
type ReturnAnnouncer = (params: ReturnParams, t: Translate, land: LandSection) => boolean;

function announceBulkReconnect(params: ReturnParams, t: Translate, land: LandSection): boolean {
  if (!showBulkReconnectOutcome(params, t)) return false;
  land('connectors');
  return true;
}

function announceConnectorError(params: ReturnParams, t: Translate, land: LandSection): boolean {
  const error = params.get('connector_error');
  if (!error) return false;
  showConnectorOAuthError(error, t);
  land('connectors');
  return true;
}

function announceConnectorAdded(params: ReturnParams, t: Translate, land: LandSection): boolean {
  const connectorType = params.get('connector_type');
  if (params.get('connector_added') !== 'true' || !connectorType) return false;
  // Get connector display name from centralized constants
  // Handle legacy google_gmail -> gmail mapping
  const normalizedType = connectorType === 'google_gmail' ? 'gmail' : connectorType;
  const displayName = isValidConnectorType(normalizedType)
    ? CONNECTOR_LABELS[normalizedType]
    : t('settings.connectors.unknown_connector');
  toast.success(t('settings.connectors.connected_success', { name: displayName }));
  clearParams('connector_added', 'connector_type', 'connector_id');
  // Land on the connectors pane (no page reload — the section refetches).
  land('connectors');
  return true;
}

/** A personal MCP server's authorization (evolution F2.1). */
function announceMcpOAuth(params: ReturnParams, t: Translate): boolean {
  const outcome = resolveMcpOAuthOutcome(params.get('mcp_oauth'));
  if (!outcome) return false;
  const { kind, key } = MCP_OAUTH_TOAST[outcome];
  // A message naming the remedy names the button that offers it.
  toast[kind](t(key, { action: t('settings.mcp.connect_oauth') }));
  clearParams('mcp_oauth', 'server_id', 'application_command_id', 'error');
  resumeApplicationMCPOAuthReturn(outcome, params.get('application_command_id'));
  return true;
}

/** A connector authorization's error, named by no family of its own. */
function announceAuthorizationError(params: ReturnParams, t: Translate): boolean {
  const error = params.get('error');
  if (!error) return false;
  toast.error(t(connectorOAuthErrorKey(error)));
  clearParams('error');
  return true;
}

/**
 * In order, the first that recognises its parameters wins (one toast per arrival). A
 * return naming its family comes before the anonymous `error`: a personal MCP server's
 * failed authorization carries one too (`mcp_oauth=error&error=oauth_failed`).
 */
const RETURN_ANNOUNCERS: readonly ReturnAnnouncer[] = [
  announceBulkReconnect,
  announceConnectorError,
  announceConnectorAdded,
  showComposioReturn,
  announceMcpOAuth,
  announceAuthorizationError,
];

export default function SettingsPage({ params }: SettingsPageProps) {
  const { user } = useAuth();
  const searchParams = useSearchParams();
  const lng = useLanguageParam(params);
  const { t } = useTranslation(lng);

  /** Section shown in the pane; null = the overview. */
  const [active, setActive] = React.useState<SettingsSectionToken | null>(null);
  const router = useRouter();
  const wide = useMediaQuery(SETTINGS_WIDE);
  // A section a card of the feed opened goes back to the feed (ADR-422 amendment 2026-12-17):
  // on a phone its own way back leads there and holds it; on a wide screen, with no way back of
  // its own, the frame's shows. The router's search names the section the page arrived on (the
  // page's own writes leave it untouched).
  const arrived = active !== null && active === searchParams.get('section');
  const feedReturn = useFeedReturn(arrived && !wide);
  /** Monotonic counter: each search pick asks the pane for one focus move. */
  const [focusRequest, setFocusRequest] = React.useState(0);
  const returnRef = React.useRef<{ element: HTMLElement | null; scroll: number }>({
    element: null,
    scroll: 0,
  });
  const railRef = React.useRef<HTMLElement>(null);

  // Track if OAuth callback toast has been shown (prevents duplicate toasts)
  const oauthToastShownRef = React.useRef(false);

  // The same flags the « my shortcuts » picker reads (ADR-277): one hook,
  // so the shell and the picker cannot disagree about what exists.
  const availability = useSettingsAvailability();

  const model = React.useMemo(() => buildSettingsShellModel(availability), [availability]);

  const openSection = React.useCallback(
    (token: SettingsSectionToken, { focus = false }: { focus?: boolean } = {}) => {
      if (!window.matchMedia(SETTINGS_WIDE).matches) {
        returnRef.current = {
          element: document.activeElement instanceof HTMLElement ? document.activeElement : null,
          scroll: window.scrollY,
        };
        focus = true;
      }
      setActive(token);
      if (focus) setFocusRequest(count => count + 1);
      writeSectionParam(token);
      // Land at the top of the pane. Instant, not smooth: `behavior: 'smooth'`
      // in JS ignores `prefers-reduced-motion`.
      window.scrollTo({ top: 0 });
    },
    []
  );

  const closeSection = React.useCallback(() => {
    setActive(null);
    writeSectionParam(null);
    requestAnimationFrame(() => {
      const previous = returnRef.current;
      // No row to go back to (the section came from a link): the rail's first
      // band. Never its first `button`: that is a row, and a row of a folded
      // group takes no focus, which would drop the keyboard on `<body>`.
      const target = previous.element?.isConnected
        ? previous.element
        : railRef.current?.querySelector<HTMLElement>('summary');
      target?.focus({ preventScroll: true });
      window.scrollTo({ top: previous.scroll });
    });
  }, []);

  // `?section=` arrivals — a deep link, the starter checklist, a briefing
  // card, an OAuth return. One firing per router navigation: our own
  // `history.replaceState` writes do not touch the router's search params.
  const [navigation, setNavigation] = React.useState<typeof searchParams | null>(null);
  if (navigation !== searchParams) {
    setNavigation(searchParams);
    const section = searchParams.get('section');
    setActive(section && isSettingsSectionToken(section) ? section : null);
  }
  React.useEffect(() => {
    const section = searchParams.get('section');
    if (section && !isSettingsSectionToken(section)) writeSectionParam(null);
  }, [searchParams]);

  // Authorization return toasts (connectors, Composio, MCP): one per arrival; landing
  // on the connectors section is a pane selection.
  React.useEffect(() => {
    if (oauthToastShownRef.current) return;
    const land: LandSection = token => {
      setActive(token);
      writeSectionParam(token);
    };
    oauthToastShownRef.current = RETURN_ANNOUNCERS.some(announce =>
      announce(searchParams, t, land)
    );
  }, [searchParams, t]);

  if (!user) return null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <SectionHeader
        level={1}
        icon={Settings}
        title={t('settings.title')}
        description={t('settings.subtitle')}
      />

      {/* Default stretch alignment on purpose: the aside must be as tall as
          the row for its sticky child to have travel room — `items-start`
          would clamp it to the rail's own height and the rail would scroll
          away with the page (measured in the browser, first e2e pass). */}
      <div className="lg:flex lg:gap-8">
        {/* The rail — the landing screen below `lg`, a sticky sidebar above. */}
        <aside ref={railRef} className={cn('lg:w-64 lg:shrink-0', active && 'hidden lg:block')}>
          <div className="space-y-4 lg:sticky lg:top-[calc(5rem+var(--dashboard-bars-h,0px))] lg:max-h-[calc(100dvh-6rem-var(--dashboard-bars-h,0px))] lg:overflow-y-auto lg:pb-4 lg:pr-1">
            <SettingsSearch
              lng={lng}
              availability={availability}
              onSelect={result => openSection(result.token, { focus: true })}
            />
            <SettingsRail lng={lng} model={model} activeToken={active} onSelect={openSection} />
          </div>
        </aside>

        {/* The pane — one open section, or the overview cards. */}
        <div className={cn('min-w-0 flex-1', !active && 'hidden lg:block')}>
          {active ? (
            <SettingsPane
              lng={lng}
              token={active}
              availability={availability}
              onBack={
                feedReturn && arrived
                  ? () => router.push(feedReturn.href, { scroll: false })
                  : closeSection
              }
              backLabel={feedReturn && arrived ? feedReturn.label : undefined}
              focusRequest={focusRequest}
            />
          ) : (
            <SettingsOverview lng={lng} model={model} onSelect={openSection}>
              {/* QW-10: "What LIA understands about you" — jumps to the
                  portrait inside Journals (renders only with a portrait). */}
              <FeatureErrorBoundary feature="journals">
                <PortraitShortcut
                  journalsOffered={availability.journalsEnabled}
                  onOpen={() => openSection('journals')}
                />
              </FeatureErrorBoundary>
            </SettingsOverview>
          )}
        </div>
      </div>

      {/* Version */}
      <p className="text-xs text-muted-foreground text-center pt-4">v{APP_VERSION}</p>
    </div>
  );
}
