'use client';

import { useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { focusIsLost } from '@/hooks/useFocusKeeper';
import { MessageSquareText } from '@/lib/icons';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Disclosure } from '@/components/ui/disclosure';
import { SmsArchive } from '@/components/sms/SmsArchive';
import { SmsFocusedMessage } from '@/components/sms/SmsFocusedMessage';
import type { SmsArchiveMode } from '@/types/sms';

const MESSAGE_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * « Consult my SMS »: the archive, open by default, with the message a
 * notification or a card named (`?message=`) shown first and focused. A value
 * that is not a message id is never read.
 */
export function SmsArchiveSection({
  lng,
  mode,
  onModeChange,
}: {
  lng: Language;
  /** The grouping the page's header toggles (owner, 2026-12-05). */
  mode: SmsArchiveMode;
  onModeChange: (mode: SmsArchiveMode) => void;
}) {
  const { t } = useTranslation(lng, 'translation');
  const params = useSearchParams();
  const message = params.get('message');
  const focused = message && MESSAGE_ID.test(message) ? message : null;
  // `?reply=1` opens the answer field with the message; a link never sends anything.
  const reply = params.get('reply') === '1';
  // Once that field closes, answer handed over or cancelled, the address lets `reply` go (the
  // message it named stays): a reload, a restored tab or a step back never reopens it.
  const replyClosed = () => {
    const url = new URL(window.location.href);
    if (!url.searchParams.has('reply')) return;
    url.searchParams.delete('reply');
    window.history.replaceState(window.history.state, '', url);
  };
  // An answer handed over lets the message go (owner 2026-12-14): the page returns to its
  // normal display — the block leaves at once, the address drops what named it, the keyboard
  // lands on the archive. A message named later is shown again.
  const [answeredMessage, setAnsweredMessage] = useState<string | null>(null);
  const shown = focused && focused !== answeredMessage ? focused : null;
  const archive = useRef<HTMLDivElement>(null);
  const handOn = useRef(false);
  const answered = () => {
    setAnsweredMessage(focused);
    handOn.current = true;
    const url = new URL(window.location.href);
    url.searchParams.delete('reply');
    url.searchParams.delete('message');
    window.history.replaceState(window.history.state, '', url);
  };
  useEffect(() => {
    if (shown || !handOn.current) return;
    handOn.current = false;
    if (focusIsLost()) archive.current?.focus();
  }, [shown]);
  const [open, setOpen] = useState(true);
  const [previousFocused, setPreviousFocused] = useState(focused);
  if (previousFocused !== focused) {
    setPreviousFocused(focused);
    if (focused) setOpen(true);
  }
  // Another grouping asked from the header opens what it lists, as a filter does.
  const [previousMode, setPreviousMode] = useState(mode);
  if (previousMode !== mode) {
    setPreviousMode(mode);
    setOpen(true);
  }
  return (
    <SmsArchive
      lng={lng}
      heading={false}
      enabled={open}
      onFiltersChange={() => setOpen(true)}
      mode={mode}
      onModeChange={onModeChange}
      renderResults={content => (
        <Disclosure
          key={focused ?? 'archive'}
          icon={MessageSquareText}
          title={t('sms.archive')}
          defaultOpen
          open={open}
          onOpenChange={setOpen}
        >
          <div
            ref={archive}
            tabIndex={-1}
            role="region"
            aria-label={t('sms.archive')}
            className="min-w-0 space-y-4 pt-2 outline-offset-4"
          >
            {shown && (
              <SmsFocusedMessage
                key={shown}
                messageId={shown}
                lng={lng}
                reply={reply}
                onReplyClosed={replyClosed}
                onAnswered={answered}
              />
            )}
            {content}
          </div>
        </Disclosure>
      )}
    />
  );
}
