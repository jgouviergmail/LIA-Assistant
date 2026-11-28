'use client';

import { useState } from 'react';
import { Check, UserPlus, Users } from '@/lib/icons';
import { Avatar } from '@/components/ui/avatar';
import { ListSkeleton } from '@/components/ui/skeleton';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { usePeerRecipientsState } from '@/hooks/usePeerRecipients';
import type { FocusController } from '@/hooks/useFocus';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { inviteIsSettled, inviteOutcome, type InviteOutcome } from '@/lib/focus/refusal';
import { connectionsSettingsPath } from '@/lib/peers/recipients';
import type { FocusRhythm } from '@/types/focus';

/** What the invitation list asks of the controller, and nothing else. */
export type FocusInviting = Pick<FocusController, 'status' | 'rhythmCommand' | 'lastRefusal'>;

/**
 * The host's connections, each with the one act that concerns them.
 *
 * The server publishes the people who joined, never those still invited: an
 * invitation used to leave no trace, and a second click on the same person came
 * back as a generic failure. Each row now states what became of its invitation,
 * from the command's own answer. That memory is this screen's: after a reload
 * the server says « already invited » the moment the person is asked again.
 *
 * Loading, failure and « no connection yet » are told apart in the words every
 * surface listing connections uses (`settings.peers.recipients`).
 */
export function FocusInviteList({
  rhythm,
  focus,
  lng,
}: {
  rhythm: FocusRhythm;
  focus: FocusInviting;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const peers = usePeerRecipientsState(true);
  const [outcomes, setOutcomes] = useState<Readonly<Record<string, InviteOutcome>>>({});
  const busy = focus.status === 'busy' || focus.status === 'uncertain';
  const invitable = peers.recipients.filter(
    peer => !rhythm.participants.some(person => person.id === peer.peer_id)
  );
  const invite = (peerId: string) => {
    if (busy) return;
    // The row owns its refusal: it reads the code and says why, so the page's
    // generic notice stays silent about it.
    void focus.rhythmCommand(rhythm, { action: 'invite', peer_id: peerId }, true).then(accepted => {
      const outcome = inviteOutcome(accepted, focus.lastRefusal());
      setOutcomes(current => ({ ...current, [peerId]: outcome }));
    });
  };
  if (peers.loading && !peers.recipients.length)
    return <ListSkeleton rows={3} label={t('settings.peers.recipients.loading')} />;
  if (peers.error && !peers.recipients.length)
    return (
      <p role="alert" className="text-sm text-destructive">
        {t('settings.peers.recipients.load_error')}
      </p>
    );
  if (!peers.recipients.length)
    return (
      <p className="flex items-start gap-2 text-sm text-muted-foreground">
        <Users className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        {t('settings.peers.recipients.no_connection', { path: connectionsSettingsPath(t) })}
      </p>
    );
  if (!invitable.length)
    return <p className="text-sm text-muted-foreground">{t('focus.together.everyone_in')}</p>;
  return (
    <ul aria-label={t('focus.together.people')} className="grid gap-2 @2xl:grid-cols-2">
      {invitable.map(peer => (
        <li
          key={peer.id}
          className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border bg-card px-3 py-2"
        >
          <span aria-hidden="true" className="flex shrink-0">
            <Avatar name={peer.peer_display_name} size="sm" effect="none" disableHover />
          </span>
          <span className="min-w-0 flex-1 basis-24 break-words text-sm font-medium">
            {peer.peer_display_name}
          </span>
          <InviteAct
            name={peer.peer_display_name}
            outcome={outcomes[peer.peer_id]}
            busy={busy}
            lng={lng}
            onInvite={() => invite(peer.peer_id)}
          />
        </li>
      ))}
    </ul>
  );
}

/** One person's act, or what became of it once it was asked. */
function InviteAct({
  name,
  outcome,
  busy,
  lng,
  onInvite,
}: {
  name: string;
  outcome: InviteOutcome | undefined;
  busy: boolean;
  lng: Language;
  onInvite: () => void;
}) {
  const { t } = useTranslation(lng);
  if (outcome === 'sent')
    return (
      <Badge variant="success" role="status" className="max-w-full whitespace-normal">
        <Check className="size-3.5 shrink-0" aria-hidden="true" />
        {t('focus.together.invite_sent')}
      </Badge>
    );
  return (
    <>
      {!inviteIsSettled(outcome) && (
        <Button
          variant="outline"
          className="min-h-11"
          aria-label={t('focus.invite_name', { name })}
          aria-disabled={busy}
          onClick={onInvite}
        >
          <UserPlus className="size-4" aria-hidden="true" />
          {t('focus.invite')}
        </Button>
      )}
      {outcome && (
        <p role="status" className="basis-full text-xs leading-relaxed text-muted-foreground">
          {t(`focus.together.invite_${outcome}`)}
        </p>
      )}
    </>
  );
}
