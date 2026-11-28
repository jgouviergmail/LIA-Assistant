'use client';

/**
 * « New SMS » (spec 2026-11-18, § 5.7): the composer in a dialog, opened by the page's action
 * or by a link's `?to=` (a number prefilled — a link never sends anything). It stays open after
 * a send, so what became of each recipient is read where it was written.
 */
import { useTranslation } from 'react-i18next';
import { MessageSquarePlus } from '@/lib/icons';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { SmsComposer } from './SmsComposer';
import type { SmsRecipient } from './SmsRecipientField';
import type { Language } from '@/i18n/settings';
import type { SmsSendingStatus } from '@/types/sms';

export function SmsComposeDialog({
  lng,
  open,
  onOpenChange,
  status,
  initialRecipients,
}: {
  lng: Language;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  status: SmsSendingStatus;
  initialRecipients?: SmsRecipient[];
}) {
  const { t } = useTranslation();
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <MessageSquarePlus className="h-4 w-4 text-primary" aria-hidden="true" />
            {t('sms.send.new_title')}
          </DialogTitle>
          <DialogDescription>{t('sms.send.new_description')}</DialogDescription>
        </DialogHeader>
        <SmsComposer lng={lng} status={status} initialRecipients={initialRecipients} />
      </DialogContent>
    </Dialog>
  );
}
