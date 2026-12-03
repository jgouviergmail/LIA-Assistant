'use client';
import { useDashboardRoute } from '../DashboardNavigation';
import { BellPlus, MessageSquare, Phone, Reply, ShieldBan, UserPlus } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { BriefingCard } from '../BriefingCard';
import { getIntlLocale } from '@/i18n/settings';
import { formatNumberLocale } from '@/lib/briefing-utils';
import { homeLanguage, telHref } from '@/lib/briefing-tools';
import { useLocalizedRouter } from '@/hooks/useLocalizedRouter';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useSmsManagement } from '@/hooks/useSmsManagement';
import { smsAvailable, smsSendingAvailable } from '@/lib/sms/availability';
import { SmsConfirmation } from '@/components/sms/SmsConfirmation';
import type { CardItemAction } from './CardItemActions';
import { CardItemRow } from './CardItemRow';
import { useHomeReminder } from './useHomeActs';
import { useHomeTools } from '../HomeTools';
import type { CardSection, SmsCardItem, SmsData } from '@/types/briefing';
interface Props {
  section?: CardSection<SmsData>;
  isRefreshing: boolean;
  onRefresh: () => void;
  staggerIndex?: number;
}
export function SmsCard({ section, isRefreshing, onRefresh, staggerIndex }: Props) {
  if (!section) return null;
  return (
    <BriefingCard<SmsData>
      kind="sms"
      titleKey="dashboard.briefing.cards.sms.title"
      icon={<MessageSquare className="h-5 w-5" />}
      tone="sky"
      section={section}
      isRefreshing={isRefreshing}
      onRefresh={onRefresh}
      emptyStateKey="dashboard.briefing.cards.sms.empty"
      renderContent={data => <SmsContent data={data} />}
      staggerIndex={staggerIndex}
    />
  );
}
/**
 * A message opens on the SMS page; its menu (owner, 2026-11-07) opens a reply, calls the sender, saves them in
 * the contacts tool where an address book is connected, blocks them through the reviewed command
 * the SMS page uses (it asks first, `SmsConfirmation`), or sets a reminder. No model in any of it.
 */
function SmsContent({ data }: { data: SmsData }) {
  const { t, i18n } = useTranslation();
  const router = useLocalizedRouter();
  const navigate = useDashboardRoute(router.push);
  const lng = homeLanguage(i18n.language);
  const tools = useHomeTools();
  const management = useSmsManagement();
  // The block is SMS's own command: offered only while the instance offers SMS (a closed
  // route would answer a refusal only).
  const { config } = useAppConfig();
  const manages = smsAvailable(config);
  const { remind, dialog } = useHomeReminder(lng);
  const dates = new Intl.DateTimeFormat(getIntlLocale(lng), {
    dateStyle: 'short',
    timeStyle: 'short',
    timeZone: data.timezone,
  });
  const actsOf = (item: SmsCardItem): CardItemAction[] => {
    const call = telHref(item.sender);
    const who = { sender: item.display_name };
    return [
      ...(smsSendingAvailable(config)
        ? [
            {
              icon: Reply,
              label: t('sms.send.reply_open'),
              onSelect: () =>
                navigate(`/${lng}/dashboard/sms?message=${encodeURIComponent(item.id)}&reply=1`),
            },
          ]
        : []),
      ...(call
        ? [
            {
              icon: Phone,
              label: t('dashboard.briefing.home_acts.call', { name: item.display_name }),
              href: call,
            },
          ]
        : []),
      // Only a sender the address book does not name yet: a named one is already a contact.
      ...(tools.offers('contact') && item.display_name === item.sender
        ? [
            {
              icon: UserPlus,
              label: t('dashboard.briefing.home_acts.add_contact', who),
              onSelect: () =>
                tools.go({ kind: 'contact', name: '', email: '', phone: item.sender }),
            },
          ]
        : []),
      ...(manages
        ? [
            {
              icon: ShieldBan,
              label: t('dashboard.briefing.home_acts.block', who),
              busy: management.busy,
              onSelect: () =>
                void management.propose('sms_sender_block.update', {
                  sender: item.sender,
                  blocked: true,
                }),
            },
          ]
        : []),
      {
        icon: BellPlus,
        label: t('dashboard.briefing.home_acts.remind'),
        onSelect: () => remind(t('dashboard.briefing.remind_words.sms', who)),
      },
    ];
  };
  return (
    <div className="min-w-0 space-y-3">
      {dialog}
      <SmsConfirmation actions={management} />
      <div className="flex items-baseline gap-2">
        <span className="text-3xl font-bold tabular-nums text-sky-700 dark:text-sky-300 tracking-tight">
          {formatNumberLocale(data.total, lng)}
        </span>
        <span className="text-sm text-muted-foreground">
          {t('dashboard.briefing.cards.sms.total')}
        </span>
      </div>
      <ul className="space-y-1.5" role="list">
        {(data.items ?? []).map(item => {
          const date = dates.format(new Date(item.received_at));
          const sender =
            item.display_name === item.sender
              ? item.sender
              : `${item.display_name} · ${item.sender}`;
          const excerpt = item.body_truncated ? `${item.body_excerpt}…` : item.body_excerpt;
          return (
            <CardItemRow
              key={item.id}
              ariaLabel={`${t('sms.open_message')} · ${item.display_name} · ${date}`}
              tooltip={`${excerpt}\n${sender}`}
              onSelect={() => navigate(`/dashboard/sms?message=${encodeURIComponent(item.id)}`)}
              contentClassName="flex flex-col gap-1.5 leading-snug"
              actions={actsOf(item)}
            >
              <span className="flex items-center gap-1.5 text-xs font-medium text-sky-700 dark:text-sky-300 tabular-nums">
                <MessageSquare className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <time dateTime={item.received_at}>{date}</time>
              </span>
              <span
                className="line-clamp-2 break-words text-sm font-semibold text-foreground/90"
                dir="auto"
              >
                {excerpt}
              </span>
              <span className="line-clamp-2 break-words text-xs text-muted-foreground">
                {sender}
              </span>
            </CardItemRow>
          );
        })}
      </ul>
    </div>
  );
}
