'use client';

import { LanguageDraftProvider } from '@/components/language-quarter/LanguageDraftProvider';
import { useEffect, useState } from 'react';
import { useRouter, usePathname } from 'next/navigation';
import { useAuth } from '@/hooks/useAuth';
import { ApplicationRecordingDeviceRegistration } from '@/hooks/useApplicationRecordingDevice';
import { useLanguageParam } from '@/hooks/useLanguageParam';
import { useLastKnownLocationSync } from '@/hooks/useLastKnownLocationSync';
import { fallbackLng } from '@/i18n/settings';
import {
  getLanguageFromPath,
  buildLocalizedPath,
  switchLanguageInPath,
} from '@/utils/i18n-path-utils';
import Link from 'next/link';
import { ExecutionModeMenu } from '@/components/execution-mode-menu';
import { VoiceToggle } from '@/components/voice-toggle';
import { TokensDisplayToggle } from '@/components/tokens-display-toggle';
import { ThemeToggle } from '@/components/theme-toggle';
import { LanguageSelector } from '@/components/LanguageSelector';
import { PersonalitySelector } from '@/components/PersonalitySelector';
import { ConnectorHealthAlert } from '@/components/connectors/ConnectorHealthAlert';
import { FeedReturnControl } from '@/components/feed/FeedReturnControl';
import { FeedVisitProvider } from '@/components/feed/FeedVisit';
import { OnboardingTour } from '@/components/onboarding';
import { AvatarProvider } from '@/components/avatars/AvatarProvider';
import { AvatarPreferenceSaveProvider } from '@/components/avatars/AvatarPreferenceSaveProvider';
import { ApplicationEyes } from '@/components/eyes/ApplicationEyes';
import { LAUNCHER_CLEARANCE_CLASS, isChatRoute } from '@/components/companion/CompanionPresence';
import { usePsycheStore } from '@/stores/psycheStore';
import { ShortcutsDock } from '@/components/shortcuts/ShortcutsDock';
import { BroadcastProvider } from '@/lib/broadcast';
import { BroadcastModal } from '@/components/broadcast';
import {
  MeetingRecorderBannerSlot,
  MeetingRecorderProvider,
} from '@/components/meetings/MeetingRecorderProvider';
import { AppCosmos } from '@/components/landing/cosmic/AppCosmos';
import { DashboardMobileNavMenu } from '@/components/dashboard/DashboardMobileNavMenu';
import { MeetingRecorderControl } from '@/components/meetings/MeetingRecorderControl';
import { RadioBannerSlot } from '@/components/radio/RadioBanner';
import { NoticeBannerSlot } from '@/components/notices/NoticeBannerSlot';
import { noticeBannerOffered } from '@/lib/notifications/events';
import { RadioControl } from '@/components/radio/RadioControl';
import { AppConfigSeedContext, useAppConfig } from '@/hooks/useAppConfig';
import { originFromPathname, withOrigin } from '@/lib/back-origin';
import { radioAvailable } from '@/lib/radio/availability';
import {
  destinationPath,
  HEADER_ICON_GAP,
  HEADER_ICON_SLOT,
  PAGE_FRAME_RAIL,
  PAGE_FRAME_WINDOW,
  type DashboardDestination,
} from '@/lib/dashboard-nav';
import { offeredNavEntries } from '@/components/dashboard/offered-destinations';
import { DashboardHeaderNav } from '@/components/dashboard/DashboardHeaderNav';
import { meetingsAvailable } from '@/lib/meetings/availability';
import { smsAvailable } from '@/lib/sms/availability';
import { useTranslation } from '@/i18n/client';
import { LogOut } from '@/lib/icons';
import { MonochromeIcons } from '@/lib/icon-style-context';
import { LoadingSpinner } from '@/components/ui/loading-spinner';

interface DashboardLayoutProps {
  children: React.ReactNode;
  params: Promise<{ lng: string }>;
}

/**
 * How a page stands in the shell. A scene owns its animation budget while the
 * shared application providers stay mounted; the « Tools » section runs the whole
 * window on a computer, every other page the rail. `frame` is what the notice
 * above the page takes, so that it never stands narrower than a tool.
 */
function dashboardPresentation(pathname: string | null, toolsOpen: boolean) {
  if (pathname?.endsWith('/dashboard/world')) {
    return {
      background: null,
      frame: PAGE_FRAME_RAIL,
      mainClass: 'w-full px-2 pb-2 pt-2 sm:px-4',
      hideEyes: true,
    };
  }
  const frame = toolsOpen ? PAGE_FRAME_WINDOW : PAGE_FRAME_RAIL;
  // A page on the rail keeps room under its last row for the floating launcher; the chat
  // shows none, and a tool runs the whole window.
  const bottom = toolsOpen || isChatRoute(pathname) ? 'pb-0' : LAUNCHER_CLEARANCE_CLASS;
  return {
    background: <AppCosmos />,
    frame,
    mainClass: `${frame} pt-4 ${bottom}`,
    hideEyes: false,
  };
}

export default function DashboardLayout({ children, params }: DashboardLayoutProps) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, isLoading, logout } = useAuth();
  useEffect(() => {
    // The companion also lives on pages that never fetch psyche. An account
    // switch must release the previous account's mood before it animates here.
    usePsycheStore.getState().bindOwner(user?.id ?? null);
  }, [user?.id]);
  const lng = useLanguageParam(params);
  const { t } = useTranslation(lng);
  // ADR-258: the recorder lives here so a recording survives navigation.
  // Read from the first render, never after the session (`/config` is public),
  // and handed to every page under the layout as its starting point.
  const { config: appConfig } = useAppConfig();
  // ADR-258: the meetings destination exists only where the instance offers
  // the feature — the same row feeds the desktop nav and the mobile menu, its
  // destinations the world's « Application » links (`offeredDestinations`);
  // a group holds its members the instance offers (owner, 2026-11-20).
  const entries = offeredNavEntries(appConfig, !!user?.is_superuser);
  // ADR-324: the radio is offered — header control, logo-menu entry, bar —
  // only where the instance offers it NOW (the operator's switch included).
  const radioEnabled = radioAvailable(appConfig);
  // The screen the reader is leaving, so a destination that draws a back
  // button knows where it leads (`lib/back-origin.ts`).
  const origin = originFromPathname(pathname);
  const linkTo = (destination: DashboardDestination) =>
    destination.carriesOrigin
      ? withOrigin(destinationPath(destination.segment), origin)
      : destinationPath(destination.segment);
  // Keep the backend's last-known location fed wherever the user navigates
  // (opt-in and throttle enforced inside; inert for anonymous visitors).
  useLastKnownLocationSync();
  // The server flag decides visibility. A confirmed completion closes the
  // current account's dialog while its profile refresh is still in flight.
  const [onboardingCompletedFor, setOnboardingCompletedFor] = useState<string | null>(null);
  const showOnboarding = !!user && !user.onboarding_completed && onboardingCompletedFor !== user.id;

  // Use pathname-extracted language for nav detection (immediate, no async delay)
  // This avoids the async timing issue with useLanguageParam
  const pathLng = pathname ? getLanguageFromPath(pathname) : fallbackLng;
  const basePath = buildLocalizedPath('/dashboard', pathLng);
  // Explicit /fr URLs and their unprefixed canonical links identify the same
  // destination. Reuse the locale normalizer before comparing either shape.
  const normalizedPathname = pathname ? switchLanguageInPath(pathname, pathLng) : null;

  // Keep one active-route predicate for the desktop links and the phone menu.
  const isActiveRoute = (route: string): boolean => {
    if (!normalizedPathname) return false;

    if (route === '') {
      // Dashboard home: active only when exactly at /[lng]/dashboard (with or without trailing slash)
      return normalizedPathname === basePath || normalizedPathname === `${basePath}/`;
    }

    // Sub-routes: check if pathname starts with /[lng]/dashboard/[route]
    const targetPath = `${basePath}/${route}`;
    return normalizedPathname === targetPath || normalizedPathname.startsWith(`${targetPath}/`);
  };

  const presentation = dashboardPresentation(pathname, isActiveRoute('tools'));
  const buildHref = (route: string) => buildLocalizedPath(route, pathLng);

  useEffect(() => {
    if (!isLoading && pathLng) {
      if (!user) {
        // User not logged in -> redirect to login
        router.push(buildLocalizedPath('/login', pathLng));
      } else if (!user.is_active) {
        // Deactivated user -> information page
        router.push(buildLocalizedPath('/account-inactive', pathLng));
      }
    }
  }, [user, isLoading, router, pathLng]);

  // Handler for onboarding completion
  const handleOnboardingComplete = () => {
    setOnboardingCompletedFor(user?.id ?? null);
  };

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="flex flex-col items-center gap-3">
          <LoadingSpinner size="xl" />
          <p className="text-sm text-muted-foreground">{t('common.loading')}</p>
        </div>
      </div>
    );
  }

  // Nothing is rendered while a redirect is in flight. For an account awaiting
  // activation this is not cosmetic: the shell below mounts the broadcast
  // provider and the navbar, which each open an EventSource on
  // /notifications/stream, plus the pages' polling hooks and the avatar proxy.
  // The server answers 403 to every one of them, and EventSource cannot read a
  // status — a 403 reaches `onerror` bare, so the hook replays a permanent
  // verdict as if it were a dropped connection, five times.
  //
  // Measured over 7 days in production for five verified-but-not-yet-activated
  // accounts (225 calls in one day for one of them): 82 on /notifications/stream,
  // 57 on /agents/runs/active, 56 on the avatar proxy, 40 on broadcasts/unread,
  // 35 on /personalities. Four of the five had signed up in the previous three
  // days — this is the standard entry path, and it looks like a broken app.
  // A component that never mounts cannot poll.
  if (!user || !user.is_active) {
    return null;
  }

  return (
    <BroadcastProvider isAuthenticated={!!user}>
      <AppConfigSeedContext.Provider value={appConfig}>
        {/* SEO: Prevent search engines and AI bots from indexing authenticated pages */}
        <meta name="robots" content="noindex, nofollow, noarchive, nosnippet, noimageindex" />

        {/* ADR-258/259: the recorder lives ABOVE the header so a recording
          survives navigation and the header's controls can read it. */}
        <MeetingRecorderProvider ownerId={user.id} lng={lng} enabled={meetingsAvailable(appConfig)}>
          <ApplicationRecordingDeviceRegistration />
          <AvatarPreferenceSaveProvider key={user.id}>
            <AvatarProvider>
              {/* No background on this root: the landing's cosmos paints the page
            ground (`AppCosmos`, fixed layers on a negative z-index that
            an in-flow background here would cover). The header stays opaque,
            and so do the pages' own panels and cards (owner, 2026-10-03). */}
              <div className="min-h-screen">
                {presentation.background}

                {/* Admin Broadcast Modal */}
                <BroadcastModal lng={lng} />

                {/* Navbar — opaque: the cosmos paints the page ground, never the header. */}
                <header className="lia-dashboard-header sticky top-0 z-50 w-full border-b border-border bg-background shadow-sm">
                  {/* The row stands on the rail on every page: its icons never move
              from one page to the next, and its two ends line up with the page
              under it (owner, 2026-11-04). */}
                  <div className={`${PAGE_FRAME_RAIL} flex h-16 items-center justify-between`}>
                    {/* Logo & Navigation. `min-w-0` makes THIS group the one that
                yields when the row is tight, so the trailing controls — the
                logout button in particular — are never pushed off-screen. */}
                    <div className="flex min-w-0 items-center gap-4 xl:gap-8">
                      {/* A2: below `dock` the nav below is hidden, so the logo becomes
                  the way to every page instead of a dead "go home" link.
                  Two exclusive elements, never one changing role — a link at
                  one width and a button at another cannot announce itself.
                  R01 moved the boundary from `md` to `lg`: with five
                  destinations the fr/de/es/it labels clip between 768 and
                  1024 px (measured by dashboard-header-reachability). The
                  the complete row uses `dock` (1184 px), measured on 2026-12-01: the
                  widest row ran 24 px under the controls at 1024 px. */}
                      <div className="dock:hidden">
                        <DashboardMobileNavMenu
                          lng={lng}
                          radioEnabled={radioEnabled}
                          buildHref={buildHref}
                          linkTo={linkTo}
                          translate={t}
                          isActiveRoute={isActiveRoute}
                          triggerLabel={t('common.menu')}
                          entries={entries}
                        />
                      </div>
                      <Link
                        href={buildLocalizedPath('/dashboard', pathLng)}
                        className="hidden shrink-0 items-center gap-2 group dock:flex"
                      >
                        <div className="flex h-10 w-12 items-center justify-center rounded-xl bg-gradient-to-br from-primary to-primary/80 shadow-md group-hover:shadow-lg transition-all">
                          <span className="text-sm font-bold text-primary-foreground">LIA</span>
                        </div>
                      </Link>
                      {/* R01: rendered from the same entries the mobile menu maps,
                  as dashboard-nav.ts always claimed. The hand-maintained copy
                  here was the drift this kills. */}
                      <DashboardHeaderNav
                        entries={entries}
                        buildHref={buildHref}
                        linkTo={linkTo}
                        translate={t}
                        isActiveRoute={isActiveRoute}
                      />
                    </div>

                    {/* User Actions. `shrink-0` on the whole group: when the nav and
                the control labels show together the row used to overflow —
                silently, because the root is `overflow-x: hidden`. The nav
                needs `dock` (1184 px; `lg` from R01 to 2026-11-26), so the
                tight band is 1184–1280 px.
                Pinned by the header-reachability spec. */}
                    <div className="flex shrink-0 items-center flex-1 dock:flex-none">
                      {/* Icons container - evenly spaced while the logo-menu layout is
                  active (below `dock`); from `dock` every control takes
                  the destinations' slot and gap, so both sides of the row stand
                  at one pitch (owner, 2026-10-31). The wrappers are flex boxes:
                  a block holding an inline button adds a line's descent under
                  it and lifts the icon off the row's centre. */}
                      <div
                        className={`flex items-center flex-1 justify-evenly dock:justify-end ${HEADER_ICON_GAP}`}
                      >
                        <ExecutionModeMenu lng={lng} className={HEADER_ICON_SLOT} />
                        {/* ADR-259: record / stop a meeting from any page. Below `dock`
                    the logo menu carries the same command (no width for a
                    seventh control on a phone — measured). */}
                        <div className="hidden dock:flex">
                          <MeetingRecorderControl lng={lng} className={HEADER_ICON_SLOT} />
                        </div>
                        {/* ADR-324: the radio on and off from any page; below `dock`
                    the logo menu carries it, like the recorder. */}
                        <div className="hidden dock:flex">
                          <RadioControl
                            lng={lng}
                            enabled={radioEnabled}
                            className={HEADER_ICON_SLOT}
                          />
                        </div>
                        <VoiceToggle lng={lng} className={HEADER_ICON_SLOT} />
                        {/* Token counters are observation, not action: they only earn
                    their width once the row has room to spare. That moved from
                    `xl` to `2xl` when a SIXTH destination joined the nav —
                    measured at 1280 px in German, the last nav link and the
                    first control overlapped, and the counters are the one
                    element in the row nobody navigates with. */}
                        <div className="hidden 2xl:flex">
                          <TokensDisplayToggle lng={lng} className={HEADER_ICON_SLOT} />
                        </div>
                        <ThemeToggle className={HEADER_ICON_SLOT} />
                        <PersonalitySelector className={HEADER_ICON_SLOT} />
                        <LanguageSelector currentLocale={lng} className={HEADER_ICON_SLOT} />
                      </div>

                      {/* Logout button — never compressible: signing out must stay
                  possible at every width. From `dock` it takes the row's slot;
                  its margin is wider than the icons' gap because the eye
                  measures a FILLED box from its edge, not from its glyph — 12 px
                  sets that edge as far from the flag as one glyph stands from
                  the next. */}
                      <button
                        onClick={logout}
                        className={`flex shrink-0 items-center justify-center h-11 w-11 max-[380px]:h-9 max-[380px]:w-9 ${HEADER_ICON_SLOT} rounded-lg bg-destructive text-destructive-foreground cursor-pointer transition-colors hover:bg-destructive/90 ml-2 dock:ml-3 shadow-sm`}
                        title={t('navigation.logout')}
                        aria-label={t('navigation.logout')}
                      >
                        <MonochromeIcons>
                          <LogOut className="h-4 w-4" />
                        </MonochromeIcons>
                      </button>
                    </div>
                  </div>
                </header>

                {/* OAuth connector health: the persistent banner renders HERE, under
            the sticky header and above the page, while the modal it ships
            with is portalled and unaffected by this position. */}
                <ConnectorHealthAlert lng={lng} pageFrame={presentation.frame} />

                {/* Main Content - Reduced top spacing, no bottom padding for full-page apps */}
                <main className={presentation.mainClass}>
                  {/* The unread notifications: first under the header, on every page,
              until the person reads them (ADR-406). */}
                  <NoticeBannerSlot
                    lng={lng}
                    enabled={noticeBannerOffered(appConfig)}
                    smsOffered={smsAvailable(appConfig)}
                  />
                  {/* The recording banner: sticky under the header, on every page, so
              the capture can always be seen and stopped (ADR-259). */}
                  <MeetingRecorderBannerSlot lng={lng} />
                  {/* The radio's bar, under the recorder's when both show (ADR-324):
              a station that cannot be seen cannot be stopped. */}
                  <RadioBannerSlot lng={lng} />
                  {/* The feed's visit: a card opened from the feed leads back to it, at the
              card, from the page it opened (ADR-422 amendment 2026-12-17). */}
                  <FeedVisitProvider lng={lng}>
                    <FeedReturnControl />
                    <LanguageDraftProvider key={user?.id ?? ''}>{children}</LanguageDraftProvider>
                  </FeedVisitProvider>
                </main>

                {/* The guided tour, while the account has not finished it. */}
                {showOnboarding && (
                  <OnboardingTour
                    lng={lng}
                    open={showOnboarding}
                    onComplete={handleOnboardingComplete}
                  />
                )}

                {/* One animated avatar and its notification shortcut across all pages. */}
                <ApplicationEyes hidePresentation={presentation.hideEyes} ownerId={user?.id} />
                {/* The pinned settings sections, on every dashboard screen (ADR-277);
            renders nothing until one is pinned. */}
                <ShortcutsDock lng={lng} />
              </div>
            </AvatarProvider>
          </AvatarPreferenceSaveProvider>
        </MeetingRecorderProvider>
      </AppConfigSeedContext.Provider>
    </BroadcastProvider>
  );
}
