'use client';
import { ClassificationBadges } from '@/components/chat/ClassificationBadges';

/**
 * The three provider-backed sections of the 360° view (Bloc C).
 *
 * Exported one by one rather than as a block: the reader asked for a precise
 * order — contact card, commitments, memories, calls, mail, meetings — which
 * interleaves them with the database-local sections. A single block could not
 * honour that.
 *
 * What makes these different from the local ones:
 *
 * - **no counts.** A provider page cannot prove how many rows exist behind it,
 *   and ADR-185 forbids a count that is not exact. Mail and meetings state
 *   their WINDOW instead — the scope of the answer.
 * - **"could not look" is not "found nothing".** A missing connector, a card
 *   with no address and an empty result are three different sentences.
 * - **they are cached** (up to six hours for the address book), so each one
 *   carries a refresh control: without it, a correction made in the address
 *   book stays invisible for half a day.
 */

import { CalendarDays, Contact, Mail } from '@/lib/icons';
import { useTranslation } from 'react-i18next';

import { Badge } from '@/components/ui/badge';
import { directionTone } from '@/lib/status-tone';

import {
  CollapsibleSection,
  RefreshButton,
  SectionBadge,
  SectionRow,
  SectionRowTitle,
  SectionRows,
} from '@/components/relations/CollapsibleSection';
import { ContactCardBody } from '@/components/relations/ContactCardBody';
import { RelationWhen } from '@/components/relations/RelationWhen';
import type {
  ContactCard,
  ContextSection,
  ContextStatus,
  ExchangedEmail,
  RelationContext,
  SharedEvent,
} from '@/hooks/useRelations';

/** Section keys, mirroring the backend's `?refresh=` vocabulary. */
export const CONTEXT_SECTIONS = ['contact', 'emails', 'events'] as const;
export type ContextSectionKey = (typeof CONTEXT_SECTIONS)[number];

/** True when a section holds something worth a card. */
export function hasPayload(section: ContextSection | undefined): boolean {
  return (
    section !== undefined &&
    section.status === 'ok' &&
    (section.contact !== null || section.emails.length > 0 || section.events.length > 0)
  );
}

/** The address-book card a contact section shows — null when it shows none. */
function shownContactCard(section: ContextSection | undefined): ContactCard | null {
  return hasPayload(section) && section?.contact ? section.contact : null;
}

/**
 * The address-book card the sheet shows, read from the whole context.
 *
 * The contact section and the quick actions below the debrief read the SAME
 * condition: an action never offers a value the sheet does not display.
 */
export function contactCardOf(context: RelationContext | null | undefined): ContactCard | null {
  return shownContactCard(context?.contact);
}

export function ProviderContactSection({
  section,
  busy,
  onRefresh,
}: {
  section: ContextSection | undefined;
  busy: boolean;
  onRefresh: () => void;
}) {
  const { t, i18n } = useTranslation();
  const card = shownContactCard(section);
  if (!card) return null;

  return (
    <CollapsibleSection
      icon={Contact}
      title={t('relations.section_contact')}
      action={
        <RefreshButton label={t('relations.refresh_section')} busy={busy} onRefresh={onRefresh} />
      }
    >
      <ContactCardBody card={card} locale={i18n.language} />
    </CollapsibleSection>
  );
}

/**
 * Mail exchanged: each row reads as it is, nothing to tick (owner request
 * 2026-11-24 — the selection that handed a summary to the chat is withdrawn;
 * the chat itself reads a person's mail when asked).
 */
export function ProviderEmailsSection({
  section,
  windowDays,
  busy,
  onRefresh,
}: {
  section: ContextSection | undefined;
  windowDays: number;
  busy: boolean;
  onRefresh: () => void;
}) {
  const { t } = useTranslation();

  if (!hasPayload(section)) return null;
  const emails: ExchangedEmail[] = section?.emails ?? [];

  return (
    <CollapsibleSection
      icon={Mail}
      title={t('relations.section_emails')}
      // Counted like every other section: without it, a folded block gave the
      // reader nothing to choose from. The number is what the section HOLDS
      // right now — these come from a live provider read, not from a stored
      // aggregate, so it describes exactly what unfolding will show.
      badge={<SectionBadge>{emails.length}</SectionBadge>}
      action={
        <RefreshButton label={t('relations.refresh_section')} busy={busy} onRefresh={onRefresh} />
      }
    >
      <SectionRows>
        {emails.map(email => {
          const received = email.direction === 'received';
          return (
            <SectionRow key={email.id} className="py-1.5">
              <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-0.5 py-1.5 [overflow-wrap:anywhere]">
                {/* One tone per direction — sent and received were both primary
                  blue, so nothing but the wording separated them while
                  scanning. */}
                <Badge variant={directionTone(email.direction)} size="sm">
                  {received
                    ? t('relations.peer_message_received')
                    : t('relations.peer_message_sent')}
                </Badge>
                {/* How long ago AND when — the second is the one a reader needs
                  before replying. The line every dated row of the card now
                  shares; the phrase carries its own AA-safe look. */}
                <RelationWhen start={email.occurred_at} />
                {/* The SUBJECT is the row's own title and sat at the same weight
                  as its excerpt. Emphasised rather than badged: a tag around a
                  whole subject line would wrap into a coloured block, and this
                  one has to stay readable at any length. */}
                <span className="mt-1 w-full text-sm font-semibold text-foreground">
                  {email.subject}
                </span>
                <ClassificationBadges value={email.classification} replyState={email.reply_state} />
                {/* The subject alone rarely says what an exchange was about
                  ("Re: Re: point"). Four lines at most — enough for the
                  provider's whole preview on a desktop, twice the two lines a
                  phone used to cut it at (owner request 2026-10-22): the
                  excerpt informs the row, it must not become it. Full
                  `text-muted-foreground` — the diluted variants fall under the
                  4.5:1 AA floor at this size, the trap already closed on the
                  timestamps above. */}
                {email.excerpt && (
                  <span className="line-clamp-4 w-full text-xs leading-relaxed text-muted-foreground">
                    {email.excerpt}
                  </span>
                )}
              </div>
            </SectionRow>
          );
        })}
      </SectionRows>

      {/* The scope, never a total: a window is not the whole mailbox. */}
      <p className="text-px-11 text-muted-foreground">
        {t('relations.emails_window', { count: windowDays })}
      </p>
    </CollapsibleSection>
  );
}

/**
 * One meeting row — the role is TEXT, never a colour alone.
 *
 * Titled like a mail row (owner request 2026-10-21): its markers, then WHEN,
 * on the line above what the meeting is.
 */
function EventRow({ event, showRole }: { event: SharedEvent; showRole: boolean }) {
  const { t } = useTranslation();
  return (
    <SectionRow className="[overflow-wrap:anywhere]">
      <SectionRowTitle>
        {showRole && (
          // The house badge rather than a grey inline span: a role is a fact
          // about the meeting, and it sat next to an "upcoming" pill that was
          // already tinted — two markers on one line, one of them looking
          // disabled.
          <Badge variant="default" size="sm">
            {event.role === 'organizer'
              ? t('relations.event_role_organizer')
              : t('relations.event_role_attendee')}
          </Badge>
        )}
        {!event.is_past && (
          <Badge variant="info" size="sm">
            {t('relations.event_upcoming')}
          </Badge>
        )}
        {/* A meeting is a SLOT: the reader needs the day and both hours to
            know whether they can be there, not only how far off it is — and
            an upcoming one reads "in 3 d", never a past it does not have. */}
        <RelationWhen start={event.starts_at} end={event.ends_at} />
      </SectionRowTitle>
      <p className="flex flex-wrap items-baseline gap-2 text-sm text-foreground/90">
        {event.summary}
        <ClassificationBadges value={event.classification} />
      </p>
    </SectionRow>
  );
}

export function ProviderEventsSection({
  section,
  windowDays,
  busy,
  onRefresh,
}: {
  section: ContextSection | undefined;
  windowDays: number;
  busy: boolean;
  onRefresh: () => void;
}) {
  const { t } = useTranslation();
  if (!hasPayload(section)) return null;
  const events: SharedEvent[] = section?.events ?? [];
  // Apple exposes no organizer at all. Labelling everything "attendee" there
  // would state a role nobody verified, so the label is dropped instead.
  const showRole = events.some(event => event.organizer_known);

  return (
    <CollapsibleSection
      icon={CalendarDays}
      title={t('relations.section_events')}
      badge={<SectionBadge>{events.length}</SectionBadge>}
      action={
        <RefreshButton label={t('relations.refresh_section')} busy={busy} onRefresh={onRefresh} />
      }
    >
      <SectionRows>
        {events.map(event => (
          <EventRow key={event.id} event={event} showRole={showRole} />
        ))}
      </SectionRows>
      <p className="text-px-11 text-muted-foreground">
        {t('relations.events_window', { count: windowDays })}
      </p>
      {/* A window read in part says so: a meeting the cut hid must not read as
          one that does not exist (ADR-185). */}
      {section?.truncated && (
        <p className="text-px-11 text-muted-foreground">{t('relations.events_window_cut')}</p>
      )}
    </CollapsibleSection>
  );
}

/**
 * The one sentence a set of unusable sections is allowed to say — as a VALUE.
 *
 * Not a component: one that returns null still yields a truthy JSX element, so
 * a `=== null` guard would never fire and the block would render an empty
 * shell instead of disappearing.
 *
 * Ranked, because several can be true at once and the most actionable wins:
 * the address book first (it is what turns a name into an address, so without
 * it the other two report `no_address` and blaming the card would describe one
 * that does not exist), then the missing address, then a read failure, then a
 * meetings window read in part that found nothing — no section is drawn for
 * it, so this is the only place its cut can be said. A mail or calendar
 * connector the user simply chose not to plug in stays silent — a relationship
 * page is not a settings page.
 */
export function providerNoteKey(context: RelationContext | null): string | null {
  if (context === null) return null;
  const statuses: ContextStatus[] = [
    context.contact.status,
    context.emails.status,
    context.events.status,
  ];
  if (context.contact.status === 'not_configured') return 'relations.provider_none';
  if (context.emails.status === 'no_address' || context.events.status === 'no_address') {
    return 'relations.provider_no_address';
  }
  if (statuses.includes('error')) return 'relations.provider_error';
  if (context.events.truncated && !hasPayload(context.events)) {
    return 'relations.events_window_cut';
  }
  return null;
}

export function ProviderNote({ noteKey }: { noteKey: string | null }) {
  const { t } = useTranslation();
  if (noteKey === null) return null;
  return <p className="text-xs text-muted-foreground">{t(noteKey)}</p>;
}
