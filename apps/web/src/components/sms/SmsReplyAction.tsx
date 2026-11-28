'use client';

/**
 * « Reply » on a received SMS of the page (owner request 2026-11-25): an icon at the left of its
 * deletion opens the answer field in a dialog, who texted already named. The field is the page's
 * own (`SmsReply`): a number is answered on itself, a name on a line the person chooses, and
 * where sending is not set up it leads to its settings. Nothing stands here where the instance
 * does not offer sending, nor outside the SMS page, which alone reads whether it can send.
 */
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Reply } from '@/lib/icons';
import { SmsReply } from './SmsReply';
import { useSmsSendingStatus } from './SmsSendingContext';
import type { Language } from '@/i18n/settings';
import type { SmsLine } from '@/types/sms';

export function SmsReplyAction({
  message,
  lng,
  className,
}: {
  /** The received SMS being answered. */
  message: SmsLine;
  lng: Language;
  className?: string;
}) {
  const { t } = useTranslation();
  const status = useSmsSendingStatus();
  const [open, setOpen] = useState(false);
  // The page reads this status only where the instance offers sending: no second read here.
  if (!status?.offered) return null;
  const label = t('sms.send.reply_open');
  const close = () => setOpen(false);
  return (
    <>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className={className}
        aria-label={`${label} · ${message.display_name}`}
        title={label}
        onClick={() => setOpen(true)}
      >
        <Reply className="h-4 w-4" aria-hidden="true" />
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        {/* Its words are the field's own (« Answer to … », the line): no second description. */}
        <DialogContent className="sm:max-w-lg" aria-describedby={undefined}>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Reply className="h-4 w-4 text-primary" aria-hidden="true" />
              {label}
            </DialogTitle>
          </DialogHeader>
          <SmsReply
            lng={lng}
            name={message.display_name}
            received={message}
            onSent={close}
            onCancel={close}
          />
        </DialogContent>
      </Dialog>
    </>
  );
}
