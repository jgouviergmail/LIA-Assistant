'use client';

/** Independent notification sources, grouped by received versus upcoming.
 * Pages stay lazy and independently ordered; no global timeline is inferred
 * from partial pages. Decisions precede both registers. */

import { useRef, useState, type ReactNode } from 'react';
import {
  Bell,
  BellRing,
  CalendarClock,
  History,
  Lightbulb,
  MessageSquare,
  Sparkles,
  SquareKanban,
  Star,
  type LucideIcon,
} from '@/lib/icons';
import { useTranslation } from 'react-i18next';

import { SmsHubSection } from '@/components/sms/SmsHubSection';
import { AlertsViewActions } from '@/components/notifications/AlertsViewActions';
import { DiscussionsHubSection } from '@/components/notifications/DiscussionsHubSection';
import { OfficialWeatherHubSection, useOfficialWeatherWarnings } from './OfficialWeatherHubSection';
import { HeartbeatHistory } from '@/components/settings/HeartbeatHistory';
import { InterestNotificationHistory } from '@/components/settings/InterestNotificationHistory';
import { WeatherAlertFiringList } from '@/components/settings/weather-alerts/WeatherAlertActivity';
import { HubSection, type HubSectionProps } from '@/components/notifications/HubSection';
import { ProposalList } from '@/components/habits/ProposalRow';
import { NeedsMeList } from '@/components/workboard/NeedsMeList';
import type { TicketRow } from '@/types/workboard';
import { PendingRemindersList } from '@/components/notifications/PendingRemindersList';
import { RelayedMessagesList } from '@/components/notifications/RelayedMessagesList';
import { ScheduledActionsList } from '@/components/notifications/ScheduledActionsList';
import { RetryButton } from '@/components/ui/retry-button';
import { SectionHeader } from '@/components/ui/section-header';
import { useAuth } from '@/hooks/useAuth';
import { useDebounce } from '@/hooks/useDebounce';
import { AlertListToolbar } from './AlertListToolbar';
import { alertCategoryAvailability } from '@/lib/alert-categories';
import {
  alertParams,
  ALERT_CATEGORIES,
  DEFAULT_ALERT_CRITERIA,
  scheduledDisplayRows,
  type AlertCriteria,
  type AlertCategory,
} from '@/lib/alert-query';
import { useAppConfig } from '@/hooks/useAppConfig';
import { capabilityAvailable, capabilityMounted } from '@/lib/capability-availability';
import {
  useProposalDecisions,
  type HabitProposal,
  type HabitProposalsPage,
} from '@/hooks/useHabitProposals';
import { useHubCounts, type HubCounts, type HubSectionKey } from '@/hooks/useHubCounts';
import { todayBeside, type KnownFigures } from '@/lib/hub-day';
import { usePagedSection, type PagedSection } from '@/hooks/usePagedSection';
import { getIntlLocale, type Language } from '@/i18n/settings';
import { publishApplicationResources, type ApplicationResource } from '@/lib/application-resources';
import type { HeartbeatNotification } from '@/hooks/useHeartbeatHistory';
import type { InterestNotification } from '@/hooks/useInterestNotificationHistory';
import type { PendingReminder } from '@/components/notifications/PendingRemindersList';
import type { RelayedMessage } from '@/components/notifications/RelayedMessagesList';
import type { ScheduledActionRow } from '@/components/notifications/ScheduledActionsList';
import type { WeatherAlertFiring, WeatherAlertFiringPage } from '@/types/weather-alerts';
import { settingsSectionHref } from '@/lib/settings-sections';
import Link from 'next/link';

/** The resources whose readers on this page re-read on the application signal. */
const SIGNALLED_RESOURCES: ReadonlySet<ApplicationResource> = new Set<ApplicationResource>([
  'sms',
  'proactive_discussions',
]);

/**
 * The section queries, and the fold state that gates them.
 *
 * Extracted from the component so the component reads as what it is — an
 * ORDER of sections — and stays under the shrink-only complexity ratchet.
 */
type HubPage = { total: number; as_of?: string };

function useHubSections(criteria: AlertCriteria) {
  const selected = (category: AlertCategory) =>
    !criteria.category || criteria.category === category;
  const display = { params: alertParams(criteria), selectAsOf: (page: HubPage) => page.as_of };
  const { config } = useAppConfig();
  const available = alertCategoryAvailability(config);
  // The proposals' router refuses once the operator switched the habits off.
  const habitsEnabled = capabilityAvailable(config, 'habits');
  const heartbeatMounted = capabilityMounted(config, 'heartbeat');
  const weatherAlertsMounted = capabilityMounted(config, 'weather_alerts');
  // ONE read for all badges, so a folded section can be chosen from
  // rather than opened to find out whether it holds anything.
  const {
    counts,
    error: countsError,
    loading: countsLoading,
    refetch: retryCounts,
    ownerId,
  } = useHubCounts();

  // One open-state per section: `Disclosure` unmounts its children
  // when closed, and these flags are what gate each query.
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const isOpen = (key: AlertCategory | 'offers') =>
    Boolean(open[key]) && (key === 'offers' || selected(key));
  const openProactiveSection = (key: 'official_weather' | 'weather_alerts') =>
    Boolean(open[key]) && selected('proactive');
  const track = (key: string) => (value: boolean) =>
    setOpen(previous => ({ ...previous, [key]: value }));

  // Proposals (ADR-375): what LIA proposes from what it learned of the
  // person's usage. Same fold-gated read as every section; the flag gate
  // mirrors the backend (the proposals router is mounted with habits).
  const offers = usePagedSection<HabitProposalsPage, HabitProposal>({
    path: '/habits/proposals',
    selectItems: payload => payload.proposals,
    selectTotal: payload => payload.total,
    enabled: isOpen('offers') && habitsEnabled,
  });

  const peers = usePagedSection<
    { messages: RelayedMessage[]; total: number; as_of?: string },
    RelayedMessage
  >({
    path: '/peers/messages',
    ...display,
    selectItems: payload => payload.messages,
    selectTotal: payload => payload.total,
    // Gate-keeper (ADR-061): a disabled subsystem is never offered at all.
    enabled: isOpen('peer_messages') && available.peer_messages,
  });

  const proactive = usePagedSection<
    { notifications: HeartbeatNotification[]; total: number; as_of?: string },
    HeartbeatNotification
  >({
    path: '/heartbeat/history',
    ...display,
    selectItems: payload => payload.notifications,
    selectTotal: payload => payload.total,
    enabled: isOpen('proactive') && heartbeatMounted,
  });

  const officialWeatherOpen = openProactiveSection('official_weather');
  const officialWeather = useOfficialWeatherWarnings(officialWeatherOpen);
  const weatherAlerts = usePagedSection<WeatherAlertFiringPage, WeatherAlertFiring>({
    path: '/weather-alerts/history',
    params: display.params,
    selectAsOf: payload => payload.as_of ?? undefined,
    selectItems: payload => payload.items,
    selectTotal: payload => payload.total,
    enabled: weatherAlertsMounted && openProactiveSection('weather_alerts'),
  });

  const interests = usePagedSection<
    { notifications: InterestNotification[]; total: number; as_of?: string },
    InterestNotification
  >({
    path: '/interests/notifications/history',
    ...display,
    selectItems: payload => payload.notifications,
    selectTotal: payload => payload.total,
    enabled: isOpen('interests'),
  });

  const reminders = usePagedSection<
    { reminders: PendingReminder[]; total: number; as_of?: string },
    PendingReminder
  >({
    path: '/reminders',
    ...display,
    selectItems: payload => payload.reminders,
    selectTotal: payload => payload.total,
    enabled: isOpen('reminders'),
  });

  const scheduled = usePagedSection<
    { scheduled_actions: ScheduledActionRow[]; total: number; as_of?: string },
    ScheduledActionRow
  >({
    path: '/scheduled-actions',
    pagination: 'client',
    queryKey: JSON.stringify(alertParams(criteria)),
    selectItems: payload => scheduledDisplayRows(payload.scheduled_actions, criteria),
    selectTotal: payload => scheduledDisplayRows(payload.scheduled_actions, criteria).length,
    enabled: isOpen('scheduled'),
  });

  // The workboard (ADR-276): tickets that need THIS person — a run stopped on
  // their answer, or something overdue. Flag-gated like every program section.
  const workboard = usePagedSection<
    { tickets: TicketRow[]; total: number; as_of?: string; categories?: Record<string, string> },
    TicketRow
  >({
    path: '/workboard/needs-me',
    ...display,
    selectItems: payload => payload.tickets,
    selectTotal: payload => payload.total,
    enabled: isOpen('workboard') && available.workboard,
  });
  const workboardEnabled = available.workboard;

  // One press re-reads what the page shows. Every OPEN section restarts its
  // query (a folded one has none to restart). The totals, the SMS archive and
  // the discussion openings re-read on the application's resource signal —
  // the one a write elsewhere sends — so one publication refreshes all three
  // without a second read racing it.
  const refreshAll = () => {
    for (const section of [
      offers,
      peers,
      proactive,
      weatherAlerts,
      interests,
      reminders,
      scheduled,
      workboard,
    ]) {
      section.refetch();
    }
    if (officialWeatherOpen) void officialWeather.refetchVerified();
    if (ownerId) publishApplicationResources(ownerId, SIGNALLED_RESOURCES);
    else void retryCounts();
  };

  return {
    config,
    available,
    counts,
    criteria,
    selected,
    countsError,
    countsLoading,
    retryCounts,
    refreshAll,
    track,
    offers,
    peers,
    proactive,
    heartbeatMounted,
    officialWeather,
    weatherAlerts,
    weatherAlertsMounted,
    interests,
    reminders,
    scheduled,
    workboard,
    workboardEnabled,
    habitsEnabled,
  };
}

/** The hub's figures for one section; `undefined` while not known. */
function knownFigures(counts: HubCounts | undefined, key: HubSectionKey): KnownFigures {
  return { total: counts?.[key] ?? undefined, today: counts?.today?.[key] ?? undefined };
}

/**
 * Everything `HubSection` needs, derived from one paged section.
 *
 * Generic over the row type so no call site has to erase it — the five
 * sections carry five different shapes and each keeps its own.
 */
function sectionShell<TItem>(
  key: string,
  section: PagedSection<TItem>,
  t: (key: string) => string,
  onOpenChange: (open: boolean) => void,
  /** The hub's own figures, known before the section is ever opened. */
  known: KnownFigures,
  searched = false
) {
  // The section's own total once it has data — it is the one that follows a
  // deletion — and the hub's count until then. Two sources for one figure
  // would be a contradiction; this is one figure with two moments.
  const total = section.items === undefined ? (searched ? undefined : known.total) : section.total;
  return {
    title: t(`notifications_hub.sections.${key}.title`),
    subtitle: t(`notifications_hub.sections.${key}.subtitle`),
    emptyLabel: t(
      searched ? 'notifications_hub.filter.no_results' : `notifications_hub.sections.${key}.empty`
    ),
    errorLabel: t(`notifications_hub.sections.${key}.error`),
    total,
    today: todayBeside(total, known, searched),
    page: section.page,
    totalPages: section.totalPages,
    onPageChange: section.setPage,
    onRetry: section.refetch,
    firstLoad: section.firstLoad,
    loading: section.loading,
    error: section.error,
    isEmpty: (section.items?.length ?? 0) === 0,
    onOpenChange,
  };
}

/**
 * The shell maker both registers use, so the two can never derive one section's
 * figures differently.
 */
function shellsFor(sections: ReturnType<typeof useHubSections>, t: (key: string) => string) {
  return <TItem,>(key: string, section: PagedSection<TItem>, countKey: HubSectionKey) =>
    sectionShell(
      key,
      section,
      t,
      sections.track(key),
      knownFigures(sections.counts, countKey),
      key !== 'offers' && Boolean(sections.criteria.q.trim())
    );
}

/** The workboard section (ADR-276), extracted for the same reason as the
 * proposals one: the flag gate and the rows live with the section, so the hub
 * component does not grow a branch per program. */
function WorkboardHubSection({
  enabled,
  section,
  tickets,
  categories,
  lng,
}: {
  enabled: boolean;
  section: Omit<HubSectionProps, 'icon' | 'children'>;
  tickets: readonly TicketRow[] | undefined;
  /** Name of each category the page's tickets are filed under, by id. */
  categories: Readonly<Record<string, string>> | undefined;
  lng: string;
}) {
  if (!enabled) return null;
  return (
    <HubSection icon={SquareKanban} {...section}>
      <NeedsMeList tickets={tickets ?? []} categories={categories} lng={lng as Language} />
    </HubSection>
  );
}

/** The proposals section (ADR-375), extracted so the hub component stays
 * under the CC ratchet: the flag gate, the decisions and the rows live here.
 * An empty list says WHY it is empty: switched off is not « nothing yet ». */
function ProposalsHubSection({
  enabled,
  section,
  offers,
  lng,
}: {
  enabled: boolean;
  section: Omit<HubSectionProps, 'icon' | 'children'>;
  offers: PagedSection<HabitProposal, HabitProposalsPage>;
  lng: string;
}) {
  const { t } = useTranslation();
  const summaryRef = useRef<HTMLElement>(null);
  const decisions = useProposalDecisions({
    lng,
    onDecided: restoreFocus => {
      if (restoreFocus) summaryRef.current?.focus();
      offers.refetch();
    },
  });
  if (!enabled) return null;
  const learningOff = offers.payload?.learning_enabled === false;
  return (
    <HubSection
      icon={Lightbulb}
      {...section}
      emptyLabel={
        learningOff ? t('notifications_hub.sections.offers.learning_off') : section.emptyLabel
      }
      summaryRef={summaryRef}
    >
      <ProposalList
        proposals={(offers.items ?? []).filter(proposal => !decisions.decided.has(proposal.id))}
        decisions={decisions}
      />
    </HubSection>
  );
}

/** Each register owns a heading and a single quiet surface, not nested cards. */
function NotificationRegister({
  id,
  title,
  icon,
  children,
  className,
}: {
  id: string;
  title: string;
  icon: LucideIcon;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      aria-labelledby={id}
      className={`min-w-0 rounded-surface border border-border bg-card p-4 sm:p-5 ${className ?? ''}`}
    >
      <SectionHeader
        id={id}
        title={title}
        icon={icon}
        level={2}
        className="border-b border-border pb-4"
      />
      <div className="divide-y divide-border">{children}</div>
    </section>
  );
}

/** Delivered histories share presentation while retaining their own query gates. */
function DeliveredNotifications({
  sections,
  locale,
  lng,
}: {
  sections: ReturnType<typeof useHubSections>;
  locale: string;
  lng: Language;
}) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { available, track, peers, proactive, interests } = sections;
  const shell = shellsFor(sections, t);
  return (
    <>
      {' '}
      {available.peer_messages && (
        <div hidden={!sections.selected('peer_messages')}>
          <HubSection icon={MessageSquare} {...shell('peer_messages', peers, 'peer_messages')}>
            <RelayedMessagesList
              messages={peers.items ?? []}
              locale={locale}
              presentation="timeline"
            />
          </HubSection>
        </div>
      )}
      {sections.heartbeatMounted && (
        <div hidden={!sections.selected('proactive')}>
          <HubSection icon={Sparkles} {...shell('proactive', proactive, 'proactive')}>
            <HeartbeatHistory
              notifications={proactive.items}
              total={proactive.total}
              firstLoad={false}
              loading={proactive.loading}
              error={null}
              locale={locale}
              presentation="timeline"
            />
          </HubSection>
        </div>
      )}
      <div hidden={!sections.selected('proactive')}>
        <OfficialWeatherHubSection
          lng={lng}
          reading={sections.officialWeather}
          criteria={sections.criteria}
          onOpenChange={track('official_weather')}
        />
      </div>
      {sections.weatherAlertsMounted && (
        <div hidden={!sections.selected('proactive')}>
          <HubSection
            icon={BellRing}
            {...shell('weather_alerts', sections.weatherAlerts, 'weather_alerts')}
            controls={
              <Link
                href={settingsSectionHref(lng, 'weather-alerts')}
                className="inline-flex rounded-sm text-sm font-medium text-primary underline underline-offset-4"
              >
                {t('weather_page.alerts_configure')}
              </Link>
            }
          >
            <WeatherAlertFiringList
              lng={lng}
              items={sections.weatherAlerts.items ?? []}
              timeZone={user?.timezone || undefined}
            />
          </HubSection>
        </div>
      )}
      <div hidden={!sections.selected('interests')}>
        <HubSection icon={Star} {...shell('interests', interests, 'interests')}>
          <InterestNotificationHistory
            notifications={interests.items}
            total={interests.total}
            firstLoad={false}
            loading={interests.loading}
            error={null}
            locale={locale}
            presentation="timeline"
          />
        </HubSection>
      </div>
    </>
  );
}

function OwnedNotificationsHub({
  lng,
  onOpenJournal,
}: {
  lng: Language;
  onOpenJournal?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const locale = getIntlLocale(i18n.language as Language);
  const [criteria, setCriteria] = useState<AlertCriteria>(DEFAULT_ALERT_CRITERIA);
  const { config: appConfig } = useAppConfig();
  const available = alertCategoryAvailability(appConfig);
  if (criteria.category && !available[criteria.category])
    setCriteria({ ...criteria, category: '' });
  const q = useDebounce(criteria.q, 300);
  const sections = useHubSections({ ...criteria, q });
  const {
    config,
    counts,
    offers,
    reminders,
    scheduled,
    workboard,
    workboardEnabled,
    habitsEnabled,
  } = sections;
  const shell = shellsFor(sections, t);
  // The two sections that read their own pages take the hub's figures as props.
  const discussions = knownFigures(counts, 'discussions');
  const smsToday = knownFigures(counts, 'sms').today;

  return (
    <div className="min-w-0 space-y-6">
      <SectionHeader
        title={t('notifications_hub.title')}
        icon={Bell}
        level={1}
        description={t('notifications_hub.subtitle')}
        actions={
          <AlertsViewActions
            onOpenJournal={onOpenJournal}
            lng={lng}
            view="hub"
            switchable={!onOpenJournal && Boolean(config?.features?.activity_timeline_enabled)}
            busy={sections.countsLoading}
            onRefresh={sections.refreshAll}
          />
        }
      />

      {sections.countsError && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive/5 p-3">
          <p role="alert" className="text-sm text-destructive">
            {t('notifications_hub.counts_error')}
          </p>
          <RetryButton
            size="sm"
            variant="default"
            busy={sections.countsLoading}
            onRetry={() => void sections.retryCounts()}
          >
            {t('common.retry')}
          </RetryButton>
        </div>
      )}

      <AlertListToolbar
        value={criteria}
        onChange={setCriteria}
        categories={ALERT_CATEGORIES.filter(category => available[category])}
      />

      {habitsEnabled && (
        <div className="rounded-surface border border-primary/20 bg-primary/5 px-4 sm:px-5">
          <ProposalsHubSection
            enabled
            section={shell('offers', offers, 'offers')}
            offers={offers}
            lng={lng}
          />
        </div>
      )}

      {/* Future first in linear/mobile reading. Independent registers retain
          the accepted desktop placement: delivered left, upcoming right. */}
      <div className="grid min-w-0 items-start gap-5 lg:grid-cols-2">
        <NotificationRegister
          id="hub-upcoming"
          title={t('notifications_hub.groups.upcoming')}
          icon={CalendarClock}
          className="lg:col-start-2 lg:row-start-1"
        >
          <div hidden={!sections.selected('reminders')}>
            <HubSection icon={Bell} {...shell('reminders', reminders, 'reminders')}>
              <PendingRemindersList reminders={reminders.items ?? []} locale={locale} />
            </HubSection>
          </div>
          <div hidden={!sections.selected('scheduled')}>
            <HubSection icon={CalendarClock} {...shell('scheduled', scheduled, 'scheduled')}>
              <ScheduledActionsList actions={scheduled.items ?? []} locale={locale} />
            </HubSection>
          </div>
          <WorkboardHubSection
            enabled={workboardEnabled && sections.selected('workboard')}
            section={shell('workboard', workboard, 'workboard')}
            tickets={workboard.items}
            categories={workboard.payload?.categories}
            lng={lng}
          />
        </NotificationRegister>

        <NotificationRegister
          id="hub-received"
          title={t('notifications_hub.groups.received')}
          icon={History}
          className="lg:col-start-1 lg:row-start-1"
        >
          <DeliveredNotifications sections={sections} locale={locale} lng={lng} />
          <DiscussionsHubSection
            total={discussions.total}
            today={discussions.today}
            locale={locale}
            criteria={sections.criteria}
            selected={sections.selected('discussions')}
          />
          <SmsHubSection
            lng={lng}
            total={counts?.sms}
            today={smsToday}
            criteria={sections.criteria}
            selected={sections.selected('sms')}
          />
        </NotificationRegister>
      </div>
    </div>
  );
}

export function NotificationsHub(props: { lng: Language; onOpenJournal?: () => void }) {
  const { user } = useAuth();
  return <OwnedNotificationsHub key={user?.id ?? 'signed-out'} {...props} />;
}
