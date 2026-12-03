'use client';

import { BellPlus, Cake, Gift, PenLine, Phone } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { BriefingCard } from '../BriefingCard';
import type { CardItemAction } from './CardItemActions';
import { CardItemRow } from './CardItemRow';
import { useHomeReminder } from './useHomeActs';
import { useHomeTools, type HomeTools } from '../HomeTools';
import { chatDraftHref, chatIntentHref } from '@/lib/chat-href';
import { birthdayHref, homeLanguage, telHref } from '@/lib/briefing-tools';
import { useDashboardChat } from '../DashboardNavigation';
import type { Language } from '@/i18n/settings';
import type { BirthdayItem, BirthdaysData, BriefingWindows, CardSection } from '@/types/briefing';

interface BirthdaysCardProps {
  section: CardSection<BirthdaysData>;
  /** The windows the API built the cards with — the empty state names the horizon. */
  windows: BriefingWindows;
  isRefreshing: boolean;
  onRefresh: () => void;
  staggerIndex?: number;
}

export function BirthdaysCard({
  section,
  windows,
  isRefreshing,
  onRefresh,
  staggerIndex,
}: BirthdaysCardProps) {
  const { i18n } = useTranslation();
  const openChat = useDashboardChat();
  const lng = homeLanguage(i18n.language);
  const tools = useHomeTools();
  return (
    <BriefingCard<BirthdaysData>
      kind="birthdays"
      titleKey="dashboard.briefing.cards.birthdays.title"
      icon={<Cake className="h-5 w-5" />}
      tone="rose"
      section={section}
      isRefreshing={isRefreshing}
      onRefresh={onRefresh}
      emptyStateKey="dashboard.briefing.cards.birthdays.empty"
      emptyStateValues={{ count: windows.birthdays_horizon_days }}
      renderContent={data => (
        <BirthdaysContent
          data={data}
          lng={lng}
          tools={tools}
          onOpenChat={draft => openChat(chatDraftHref(lng, draft))}
          onExecute={intent => openChat(chatIntentHref(lng, intent))}
        />
      )}
      staggerIndex={staggerIndex}
    />
  );
}

function BirthdaysContent({
  data,
  lng,
  tools,
  onOpenChat,
  onExecute,
}: {
  data: BirthdaysData;
  lng: Language;
  tools: HomeTools;
  onOpenChat: (draft: string) => void;
  onExecute: (intent: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const { remind, dialog } = useHomeReminder(lng);
  /** Direct first — write, call, a reminder: no model — then LIA's wishes. */
  const actsOf = (birthday: BirthdayItem): CardItemAction[] => {
    const name = { name: birthday.contact_name };
    const { email } = birthday;
    const call = birthday.phone ? telHref(birthday.phone) : null;
    const messageIntent = t('dashboard.briefing.intents_exec.birthday_message', name);
    return [
      ...(email && tools.offers('compose')
        ? [
            {
              icon: PenLine,
              label: t('dashboard.briefing.home_acts.write', name),
              onSelect: () => tools.go({ kind: 'compose', to: email }),
            },
          ]
        : []),
      ...(call
        ? [{ icon: Phone, label: t('dashboard.briefing.home_acts.call', name), href: call }]
        : []),
      {
        icon: BellPlus,
        label: t('dashboard.briefing.home_acts.remind'),
        onSelect: () => remind(t('dashboard.briefing.remind_words.birthday', name)),
      },
      {
        icon: Gift,
        label: messageIntent,
        opensChat: true,
        onSelect: () => onExecute(messageIntent),
      },
    ];
  };
  const dateFormat = new Intl.DateTimeFormat(i18n.language || 'fr', {
    day: 'numeric',
    month: 'long',
    timeZone: 'UTC',
  });
  return (
    <>
      {dialog}
      <ul className="space-y-0.5" role="list">
        {data.items.map((birthday, index) => {
          // The contact opens in the contacts tool where the Tools are offered; else (QW-9) the
          // chat, prefilled with a birthday-message intent.
          const intent = t('dashboard.briefing.intents.birthday', {
            name: birthday.contact_name,
          });
          const href = tools.offered ? birthdayHref(birthday, lng) : null;
          const target = href
            ? {
                href,
                ariaLabel: t('dashboard.briefing.open_in.birthday', {
                  name: birthday.contact_name,
                }),
              }
            : { onSelect: () => onOpenChat(intent), ariaLabel: intent };
          return (
            <CardItemRow
              key={birthday.contact_id ?? index}
              {...target}
              tooltip={birthday.contact_name}
              contentClassName="flex flex-col gap-1.5 leading-snug"
              actions={actsOf(birthday)}
            >
              <span className="flex items-center gap-1.5 text-xs font-medium text-rose-600 dark:text-rose-300 tabular-nums">
                <Cake className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                {birthday.days_until === 0
                  ? t('dashboard.briefing.cards.birthdays.today')
                  : t('dashboard.briefing.cards.birthdays.in_days', {
                      count: birthday.days_until,
                    })}
              </span>
              <span className="line-clamp-2 break-words text-sm font-semibold text-foreground/90">
                {birthday.contact_name}
              </span>
              <span className="text-xs text-muted-foreground">
                {birthday.age_at_next !== null && (
                  <>
                    {t('dashboard.briefing.cards.birthdays.age_next', {
                      count: birthday.age_at_next,
                    })}{' '}
                    ·{' '}
                  </>
                )}
                {/* A birthday is a civil month/day, even when its year is unknown.
                  A fixed leap year preserves February 29; UTC prevents a day shift. */}
                {dateFormat.format(new Date(`2000-${birthday.date_iso.slice(-5)}T00:00:00Z`))}
              </span>
            </CardItemRow>
          );
        })}
      </ul>
    </>
  );
}
