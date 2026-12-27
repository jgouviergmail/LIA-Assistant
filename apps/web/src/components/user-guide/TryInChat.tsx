'use client';

/**
 * « Try it »: opens the chat with the sentence already written, never sent.
 *
 * The same door as the examples of the help page (`openChatDeepLink`): the reader
 * changes a name or a date, then decides.
 */

import { Button, type ButtonProps } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { openChatDeepLink } from '@/lib/chat-deep-link';
import { chatDraftHref } from '@/lib/chat-href';
import { MessageSquare } from '@/lib/icons';

export interface TryInChatProps {
  lng: Language;
  /** The sentence to write in the chat. */
  sentence: string;
  /** What the button says; « Try it in the chat » by default. */
  label?: string;
  size?: ButtonProps['size'];
  className?: string;
}

export function TryInChat({ lng, sentence, label, size = 'sm', className }: TryInChatProps) {
  const { t } = useTranslation(lng);
  return (
    <Button
      type="button"
      variant="softPrimary"
      size={size}
      className={className}
      onClick={() => openChatDeepLink(chatDraftHref(lng, sentence))}
    >
      <MessageSquare aria-hidden="true" />
      {label ?? t('user_guide.chapter.try')}
      {/* Three of them on one page: the sentence tells them apart. */}
      <span className="sr-only">{`: ${sentence}`}</span>
    </Button>
  );
}
