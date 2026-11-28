'use client';

/**
 * The mail screen's writing acts (ADR-369, Task 4.7): a new message, a reply,
 * a forward, a draft saved or sent.
 *
 * Each carries the key of its submission, minted once per open composer and
 * kept until it closes: the server claims the key before the provider is
 * called, frees it on a CERTAIN failure (the person may fix and press « Send »
 * again) and keeps it when the outcome is unknown, so a second press is told
 * what became of the first and never sends twice (ADR-221). Nothing here
 * retries: a refusal is rethrown for the composer to say. Who a reply would
 * reach is read here too, for the one who writes it, and nowhere else.
 */
import { useCallback } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import apiClient from '@/lib/api-client';
import type { MailDraft, MailReplyRecipients, MailSent } from '@/lib/workbench/types';

const MAIL = '/workbench/mail';

/** A new message (`schemas/mail_compose.NewMessage`): recipients one per entry, as typed. */
export interface NewMailBody {
  to: string[];
  cc: string[];
  bcc: string[];
  subject: string;
  body: string;
  attachment_ids: string[];
  drive_file_ids: string[];
  /** The alias it leaves from; left out, the mailbox's default. */
  send_as?: string;
  /** Its words with their formatting; left out, they are plain text. */
  html?: string;
  idempotency_key: string;
}

/** A reply to a message: its thread and its subject are the message's. */
export interface MailReplyBody {
  message_id: string;
  body: string;
  reply_all: boolean;
  /** Whom the person left in it; left out, the provider computes it. */
  to?: string[];
  cc?: string[];
  attachment_ids: string[];
  drive_file_ids: string[];
  send_as?: string;
  html?: string;
  idempotency_key: string;
}

/** A message forwarded with its files, and the person's own. */
export interface MailForwardBody {
  message_id: string;
  to: string[];
  cc: string[];
  body: string;
  attachment_ids: string[];
  drive_file_ids: string[];
  send_as?: string;
  html?: string;
  idempotency_key: string;
}

/** A draft created (no `draft_id`, a key) or changed against its revision. */
/** The message a new draft answers: it keeps its thread, its quote and its files. */
export interface MailDraftOrigin {
  message_id: string;
  kind: 'reply' | 'reply_all' | 'forward';
}

export interface MailDraftSaveBody {
  training_handoff_id?: string;
  draft_id?: string;
  expected_revision?: string;
  to?: string[];
  cc?: string[];
  bcc?: string[];
  subject?: string;
  body?: string;
  /** Files that join it. */
  attachment_ids?: string[];
  drive_file_ids?: string[];
  /** The names of files that leave it. */
  removed_files?: string[];
  send_as?: string;
  html?: string;
  origin?: MailDraftOrigin;
  idempotency_key?: string;
}

/** A draft sent as the editor last saw it. */
export interface MailDraftSendBody {
  draft_id: string;
  expected_revision: string;
  idempotency_key: string;
}

export interface WorkbenchMailWriting {
  send: (body: NewMailBody) => Promise<MailSent | undefined>;
  reply: (body: MailReplyBody) => Promise<MailSent | undefined>;
  forward: (body: MailForwardBody) => Promise<MailSent | undefined>;
  saveDraft: (body: MailDraftSaveBody) => Promise<MailDraft | undefined>;
  sendDraft: (body: MailDraftSendBody) => Promise<MailSent | undefined>;
  replyRecipients: (messageId: string, all: boolean) => Promise<MailReplyRecipients>;
}

export function useWorkbenchMailWriting(): WorkbenchMailWriting {
  const { mutate: postSent } = useApiMutation<object, MailSent>({
    method: 'POST',
    componentName: 'WorkbenchMailWriting',
    retainResponse: false,
  });
  const { mutate: postDraft } = useApiMutation<MailDraftSaveBody, MailDraft>({
    method: 'POST',
    componentName: 'WorkbenchMailWriting',
    retainResponse: false,
  });

  const send = useCallback((body: NewMailBody) => postSent(`${MAIL}/send`, body), [postSent]);
  const reply = useCallback((body: MailReplyBody) => postSent(`${MAIL}/reply`, body), [postSent]);
  const forward = useCallback(
    (body: MailForwardBody) => postSent(`${MAIL}/forward`, body),
    [postSent]
  );
  const saveDraft = useCallback(
    (body: MailDraftSaveBody) => postDraft(`${MAIL}/drafts`, body),
    [postDraft]
  );
  const sendDraft = useCallback(
    (body: MailDraftSendBody) => postSent(`${MAIL}/drafts/send`, body),
    [postSent]
  );
  const replyRecipients = useCallback(
    (messageId: string, all: boolean) =>
      apiClient.get<MailReplyRecipients>(`${MAIL}/reply-recipients`, {
        params: { message_id: messageId, reply_all: all },
      }),
    []
  );
  return { send, reply, forward, saveDraft, sendDraft, replyRecipients };
}
