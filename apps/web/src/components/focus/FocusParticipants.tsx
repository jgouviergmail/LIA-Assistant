'use client';

import { Avatar } from '@/components/ui/avatar';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusRhythm } from '@/types/focus';

type Participant = FocusRhythm['participants'][number];

/**
 * Who is in a shared session, as people: a face of initials, a name, and « You »
 * for the reader's own entry. The host is said in words beside the name, so the
 * mark never rests on a colour or a place in the list.
 */
export function FocusParticipants({
  participants,
  ownerId,
  lng,
}: {
  participants: readonly Participant[];
  ownerId: string;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  if (!participants.length) return null;
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-muted-foreground">
        {t('focus.together.participants')}
      </p>
      <ul className="flex flex-wrap gap-2">
        {participants.map(person => (
          <li
            key={person.id}
            className="flex max-w-full items-center gap-2 rounded-full border bg-card py-1 pl-1 pr-3 text-sm"
          >
            {/* The initials only picture the name printed beside them. */}
            <span aria-hidden="true" className="flex shrink-0">
              <Avatar name={person.name} size="xs" effect="none" disableHover />
            </span>
            <span className="min-w-0 break-words">
              {person.id === ownerId ? t('focus.together.you') : person.name}
              {person.organizer ? ` · ${t('focus.host')}` : ''}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The host of a session among its participants, when one is still in it. */
export function sessionHost(participants: readonly Participant[]): Participant | undefined {
  return participants.find(person => person.organizer);
}
