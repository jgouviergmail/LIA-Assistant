'use client';
import { useId, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { MessageSquareText, Send } from '@/lib/icons';
import { TimelineDayGroup } from '@/components/ui/timeline-group';
import { projectSmsDays } from '@/lib/sms/timeline';
import { cn } from '@/lib/utils';
import { smsStateKey } from '@/lib/sms/sending';
import { SwipeRow } from '@/components/ui/swipe-row';
import {
  SmsEraseButton,
  smsDayEraseScope,
  useSmsErasureOffered,
  useSmsMessageSlide,
} from './SmsErasure';
import { SmsReplyAction } from './SmsReplyAction';
import { SmsSentActions } from './SmsSentActions';
import type { SmsLine } from '@/types/sms';
import type { Language } from '@/i18n/settings';

/** A sent SMS is handed over while it is `queued` or `sending`: no erasure takes it then. */
const IN_FLIGHT = new Set(['queued', 'sending']);

/** Whether a message may be erased now: its button and its slide alike. */
function isErasable(message: SmsLine): boolean {
  return !(message.state && IN_FLIGHT.has(message.state));
}

export function SmsMessageCard({
  message,
  lng,
  timezone,
  className,
  title,
  replyDoor = true,
  slides = false,
}: {
  /** Received or sent; a sent one says where its hand-off stands and what it offers. */
  message: SmsLine;
  lng: Language;
  timezone: string;
  /** Padding override, for a host that already frames the message as a row. */
  className?: string;
  /**
   * The host's own title line, in place of the sender and date header: a
   * relationship's section already names the person, so its rows are titled
   * by WHEN, like every other row of that card (owner request 2026-10-21).
   */
  title?: ReactNode;
  /** False where the host carries the answer itself (the message a notification opens). */
  replyDoor?: boolean;
  /**
   * Its row slides to erase it: on a phone the erase button leaves the eye (owner, 2026-12-05),
   * never the keyboard nor a screen reader, and shows itself where the keyboard reaches it.
   */
  slides?: boolean;
}) {
  const { t } = useTranslation();
  const headingId = useId();
  const sent = message.direction === 'out';
  const stateKey = smsStateKey(message);
  return (
    <article className={cn('min-w-0 space-y-2 p-4 sm:p-5', className)} aria-labelledby={headingId}>
      {title ? (
        <h3 id={headingId} className="flex min-w-0 flex-wrap items-baseline gap-2">
          {title}
        </h3>
      ) : (
        <>
          <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-1">
            <h3 id={headingId} className="flex min-w-0 items-center gap-2 text-sm font-semibold">
              {sent ? (
                <Send className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
              ) : (
                <MessageSquareText className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
              )}
              <span className="break-words">
                {sent ? t('sms.sent_to', { name: message.display_name }) : message.display_name}
              </span>
            </h3>
            <time dateTime={message.received_at} className="text-xs text-muted-foreground">
              {new Intl.DateTimeFormat(lng, {
                timeZone: timezone,
                dateStyle: 'medium',
                timeStyle: 'short',
              }).format(new Date(message.received_at))}
            </time>
          </div>
          {message.display_name !== message.sender && (
            <p className="break-words text-xs text-muted-foreground">{message.sender}</p>
          )}
        </>
      )}
      {stateKey && (
        <p className="text-xs text-muted-foreground">
          {t(stateKey)}
          {message.author === 'assistant' && ` · ${t('sms.sent_by_assistant')}`}
        </p>
      )}
      {/* The controls sit in the bottom-right corner, on the body's last
          line: stacked under the date it made the header three times taller
          than its title and pushed the message away from its sender. */}
      <div className="flex min-w-0 items-end gap-2">
        <p
          className="min-w-0 flex-1 whitespace-pre-wrap break-words text-sm leading-relaxed [overflow-wrap:anywhere]"
          dir="auto"
        >
          {message.body}
        </p>
        {/* A received SMS is answered from here, at the left of its deletion (owner request
            2026-11-25); a host that titles its rows wraps the card in a link: no door inside,
            and a host that carries the answer under the text keeps that one door. */}
        {!sent && !title && replyDoor && (
          <SmsReplyAction message={message} lng={lng} className="-my-1.5 shrink-0" />
        )}
        <MessageErase message={message} slides={slides} />
      </div>
      {/* A host that titles its rows (a relationship's section) wraps the card in a link:
          no control inside it. */}
      {sent && !title && <SmsSentActions message={message} />}
    </article>
  );
}

/**
 * A message's erase, while it may be erased: on a phone, where its row slides to erase it, the
 * button leaves the eye (owner, 2026-12-05), never the keyboard nor a screen reader, and shows
 * itself where the keyboard reaches it.
 */
function MessageErase({ message, slides }: { message: SmsLine; slides: boolean }) {
  if (!isErasable(message)) return null;
  return (
    <SmsEraseButton
      kind="message"
      target={message.display_name}
      scope={() => ({ message_ids: [message.id] })}
      className={cn('-my-1.5 shrink-0', slides && 'max-sm:sr-only max-sm:focus-within:not-sr-only')}
    />
  );
}
/**
 * A message of a list: a finger slides it aside, either way, to erase it as its button does
 * (owner, 2026-12-05). Over the ground of its day, so what slides hides the act's colour.
 */
function SmsMessageRow({
  message,
  lng,
  timezone,
  surface = 'card',
}: {
  message: SmsLine;
  lng: Language;
  timezone: string;
  surface?: 'card' | 'background';
}) {
  const erasable = isErasable(message);
  const slide = useSmsMessageSlide(message.id, erasable);
  // Held whether or not an erasure is on its way, so the button does not flicker back meanwhile.
  const slides = useSmsErasureOffered() && erasable;
  return (
    <SwipeRow
      as="div"
      onSwipe={slide}
      surfaceClassName={surface === 'card' ? 'bg-card' : 'bg-background'}
    >
      <SmsMessageCard message={message} lng={lng} timezone={timezone} slides={slides} />
    </SwipeRow>
  );
}

export function SmsMessageList({
  messages,
  lng,
  timezone,
  eraseDays = false,
  surface,
}: {
  /** Shown newest first, everywhere (owner, 2026-11-19). */
  messages: readonly SmsLine[];
  lng: Language;
  timezone: string;
  eraseDays?: boolean;
  /** `background` inside a card-coloured fold, so the days still alternate with it. */
  surface?: 'card' | 'background';
}) {
  const id = useId();
  return (
    <div className="min-w-0 space-y-6">
      {projectSmsDays(messages, lng, timezone).map(group => (
        <TimelineDayGroup
          key={group.key}
          headingId={`${id}-${group.key}`}
          heading={group.title}
          aside={
            eraseDays && (
              <SmsEraseButton
                kind="day"
                target={group.title}
                scope={() => smsDayEraseScope(group.key, timezone)}
              />
            )
          }
          level={2}
          dayNumber={group.day}
          month={group.month}
          surface={surface}
        >
          <div className="divide-y divide-border">
            {group.messages.map(message => (
              <SmsMessageRow
                key={message.id}
                message={message}
                lng={lng}
                timezone={timezone}
                surface={surface}
              />
            ))}
          </div>
        </TimelineDayGroup>
      ))}
    </div>
  );
}
