'use client';

import { useLayoutEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { focusInto, focusIsLost } from '@/hooks/useFocusKeeper';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { PUBLIC_THREAD } from './public-message-protocol';
import type { MailboxClientState } from './mailbox-client';
import type { WorldParticipant } from './useWorldSession';
import type { MessageScrollStore } from './message-scroll-store';
import type { WorldConversation } from './conversation-directory';

/**
 * What both conversation presentations share. It lives apart from the full panel so the
 * always-mounted compact bar never pulls the lazily loaded `WorldMessagePanel` chunk in.
 */
export interface WorldMessagePanelProps {
  lng: Language;
  state: MailboxClientState;
  participants: WorldParticipant[];
  conversations: readonly WorldConversation[];
  tokensVisible: boolean;
  canSend: boolean;
  draft: string;
  recipient: string;
  recipientAlias?: string;
  publicHasDraft?: boolean;
  consent: boolean;
  feedback: boolean;
  scrollStore?: MessageScrollStore;
  onDraft(value: string): void;
  onRecipient(value: string): void;
  onConsent(value: boolean): void;
  onSubmit(): void;
  onTranslate(id: string): void;
  onCheck(): void;
  onDiscard(): void;
  onRetry(): void;
}
export function threadMessages(mailbox: MailboxClientState['mailbox'], recipient: string) {
  if (recipient === PUBLIC_THREAD) return mailbox?.public_messages ?? [];
  return (mailbox?.messages ?? []).filter(
    message => (message.outgoing ? message.recipient_id : message.sender_id) === recipient
  );
}
export function composerEnabled(props: WorldMessagePanelProps): boolean {
  if (!props.canSend || props.state.status !== 'online') return false;
  return props.recipient !== PUBLIC_THREAD || props.state.mailbox?.public_available === true;
}

/**
 * Focus the first control after `marker` in its conversation, else its first one — never the
 * composer's field, where typing would land unasked and a phone would raise its keyboard.
 */
function focusAfter(marker: HTMLElement): void {
  const scope = marker.closest<HTMLElement>('section, [role="dialog"]') ?? marker.parentElement;
  if (!scope) return;
  if (focusInto(scope, { fields: false, after: marker })) return;
  focusInto(scope, { fields: false });
}

/** The offline line's Retry; it says when it leaves the screen holding the keyboard. */
function RetryButton({
  label,
  busy,
  onRetry,
  onLeftFocused,
}: {
  label: string;
  busy: boolean;
  onRetry(): void;
  onLeftFocused(): void;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const left = useRef(onLeftFocused);
  useLayoutEffect(() => {
    left.current = onLeftFocused;
  });
  // A layout cleanup runs before React takes the node out: the focus is still on it then.
  useLayoutEffect(() => {
    const node = button.current;
    return () => {
      if (node && document.activeElement === node) left.current();
    };
  }, []);
  return (
    <Button
      ref={button}
      size="sm"
      variant="outline"
      className="min-h-11"
      isLoading={busy}
      onClick={onRetry}
    >
      {label}
    </Button>
  );
}

/** Transport/permission feedback remains independent of the conversation layout. */
export function MessageFeedback(props: WorldMessagePanelProps) {
  const { t } = useTranslation(props.lng);
  const { state } = props;
  // The offline line stays said, its Retry busy, while the line reconnects: taken away, the
  // Retry would throw the keyboard to the page (owner rule 2026-11-26). Back online, it leaves,
  // and if it held the keyboard, the keyboard goes to what follows it.
  const [said, setSaid] = useState(false);
  const shown =
    state.status === 'unavailable' || props.feedback || (said && state.status === 'connecting');
  if (shown !== said) setSaid(shown);
  const reconnecting = shown && state.status === 'connecting';
  const marker = useRef<HTMLSpanElement>(null);
  const handOff = useRef(false);
  useLayoutEffect(() => {
    if (!handOff.current) return;
    handOff.current = false;
    if (focusIsLost() && marker.current) focusAfter(marker.current);
  });
  return (
    <>
      <span ref={marker} hidden />
      {shown && (
        <div
          role="status"
          className="flex flex-wrap items-center gap-2 rounded-lg border border-border p-2 text-sm"
        >
          {t('world.messages.offline')}
          <RetryButton
            label={t('common.retry')}
            busy={reconnecting}
            onRetry={props.onRetry}
            onLeftFocused={() => {
              handOff.current = true;
            }}
          />
        </div>
      )}
      {state.sending === 'rejected' && (
        <p role="status" className="text-sm text-destructive">
          {t('world.messages.rejected')}
        </p>
      )}
      {state.sending === 'uncertain' && (
        <div role="status" className="rounded-lg border border-border p-2 text-sm">
          <p>{t('world.messages.unknown_send')}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button size="sm" className="min-h-11" onClick={props.onCheck}>
              {t('world.messages.check')}
            </Button>
            <Button size="sm" variant="outline" className="min-h-11" onClick={props.onDiscard}>
              {t(
                'world.messages.' + (state.operation === 'send' ? 'discard' : 'discard_translation')
              )}
            </Button>
          </div>
        </div>
      )}
      {!props.canSend && <p className="text-xs text-foreground/80">{t('world.messages.home')}</p>}
    </>
  );
}
