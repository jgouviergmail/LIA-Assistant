'use client';

/**
 * AnalysisUnsubscribeDialog — leaving a list from one of its unneeded mails (ADR-369, lot 3).
 *
 * The way out is read from the mail when the dialog opens, never before: reading it for every
 * unneeded row would spend a provider read per row. Then the plainest way the list names is
 * offered, and the dialog itself is the question: one click (RFC 8058) asks the list to stop, on
 * the address the API reads again from the message; a page is a link the person opens; an
 * address opens the composer on the message the list asks for, sent by the person alone. A
 * one-click request the list refused falls back on its page, as the mailbox's reader does.
 */
import { useId, useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useWorkbenchItem, type WorkbenchItemState } from '@/hooks/useWorkbenchItem';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { ExternalLink } from '@/lib/icons';
import { workbenchRefusal } from '@/lib/workbench/errors';
import { parseMailTo, type ComposerTarget } from '@/lib/workbench/mail-compose';
import type { MailUnsubscribe } from '@/lib/workbench/types';
import type { MailAnalysisRow } from '@/types/mail-analysis';

import { CancelButton, ToolActions, ToolDialogHeader } from '../../ToolForm';

const PREFIX = 'workbench.mail.analysis.leave';
const WAYS_PATH = '/workbench/mail/message/unsubscribe';
const LEAVE_PATH = '/workbench/mail/unsubscribe';

/** Where leaving the list stands: being read, unreadable, or the plainest way it names. */
type Way =
  | { kind: 'reading' }
  | { kind: 'unread'; error: unknown }
  | { kind: 'one_click' }
  | { kind: 'page'; url: string }
  | { kind: 'address'; mailTo: string }
  | { kind: 'none' };

/** The plainest way out the mail names; a one-click request refused leaves its page. */
function wayOf(read: WorkbenchItemState<MailUnsubscribe>, refused: boolean): Way {
  if (read.loading) return { kind: 'reading' };
  if (read.error || !read.item) return { kind: 'unread', error: read.error };
  const { one_click, web_url, mail_to } = read.item;
  if (one_click && !refused) return { kind: 'one_click' };
  if (web_url) return { kind: 'page', url: web_url };
  return mail_to ? { kind: 'address', mailTo: mail_to } : { kind: 'none' };
}

/** What the dialog says of the way out. */
function wayWords(way: Way, t: TextTranslator): string {
  switch (way.kind) {
    case 'reading':
      return t(`${PREFIX}.reading`);
    case 'unread': {
      const refusal = workbenchRefusal(way.error);
      return refusal ? t(refusal.key, refusal.values ?? {}) : t(`${PREFIX}.unread`);
    }
    case 'one_click':
      return t('workbench.mail.unsubscribe_description');
    case 'page':
      return t(`${PREFIX}.page`);
    case 'address':
      return t(`${PREFIX}.address`);
    case 'none':
      return t(`${PREFIX}.none`);
  }
}

/** The act the way out offers, beside « Cancel »; none while it is read or names nothing. */
function WayAct({
  way,
  sending,
  t,
  onLeave,
  onWrite,
  onClose,
}: {
  way: Way;
  sending: boolean;
  t: TextTranslator;
  onLeave: () => void;
  onWrite: (mailTo: string) => void;
  onClose: () => void;
}) {
  if (way.kind === 'one_click') {
    return (
      <Button isLoading={sending} onClick={onLeave}>
        {t('workbench.mail.unsubscribe')}
      </Button>
    );
  }
  if (way.kind === 'page') {
    return (
      <Button asChild>
        <a href={way.url} target="_blank" rel="noopener noreferrer" onClick={onClose}>
          <ExternalLink aria-hidden="true" />
          {t(`${PREFIX}.open_page`)}
        </a>
      </Button>
    );
  }
  if (way.kind === 'address') {
    return <Button onClick={() => onWrite(way.mailTo)}>{t(`${PREFIX}.write`)}</Button>;
  }
  return null;
}

export interface AnalysisUnsubscribeDialogProps {
  lng: Language;
  row: MailAnalysisRow;
  /** Opens the mailbox's composer: the message a list asks for. */
  compose: (target: ComposerTarget) => void;
  onClose: () => void;
}

export function AnalysisUnsubscribeDialog({
  lng,
  row,
  compose,
  onClose,
}: AnalysisUnsubscribeDialogProps) {
  const { t } = useTranslation(lng);
  const descriptionId = useId();
  const read = useWorkbenchItem<MailUnsubscribe>(WAYS_PATH, { id: row.message_id });
  const { mutate: post } = useApiMutation<{ message_id: string }, void>({
    method: 'POST',
    componentName: 'MailAnalysisBar',
    retainResponse: false,
  });
  const [sending, setSending] = useState(false);
  // A one-click request the list refused: its page is what is left.
  const [refused, setRefused] = useState(false);
  const way = wayOf(read, refused);

  const leave = async () => {
    if (sending) return;
    setSending(true);
    try {
      await post(LEAVE_PATH, { message_id: row.message_id });
      toast.success(t('workbench.mail.unsubscribed'));
      onClose();
    } catch {
      setRefused(true);
      toast.error(t('workbench.mail.unsubscribe_failed'));
    } finally {
      setSending(false);
    }
  };

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="sm:max-w-md" aria-describedby={descriptionId}>
        <ToolDialogHeader>
          <DialogTitle>
            {t(`${PREFIX}.title`, { sender: row.sender_name || row.sender_address })}
          </DialogTitle>
          <DialogDescription id={descriptionId}>{wayWords(way, t)}</DialogDescription>
        </ToolDialogHeader>
        <ToolActions>
          <CancelButton lng={lng} onClick={onClose} />
          <WayAct
            way={way}
            sending={sending}
            t={t}
            onLeave={() => void leave()}
            onWrite={mailTo => {
              compose({ kind: 'new', ...parseMailTo(mailTo) });
              onClose();
            }}
            onClose={onClose}
          />
        </ToolActions>
      </DialogContent>
    </Dialog>
  );
}
