'use client';

/**
 * Writing an SMS: a new one to chosen numbers, or the answer to one received (spec 2026-11-18,
 * § 5.4, § 5.7).
 *
 * One submission, one key (`generateUUID`): the key is renewed whenever what is sent changes,
 * so a double click replays nothing new and an edited text is a new submission. The server
 * claims the whole submission, then hands each recipient over by its own e-mail; what each
 * became is shown after the send — « handed to your iPhone », never « sent »: LIA cannot know
 * the SMS left the phone. A refusal keeps everything typed. The text's length describes the
 * field; how many SMS it likely takes is announced when that number changes, never at each
 * keystroke. LIA's writing lines stand at the end of the field's label (`SmsComposerAssist`):
 * an answer suggested by the assistant's writer, words changed or translated — each a proposal
 * the person chooses, never a send.
 */
import { useId, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Send } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { useSmsSend } from '@/hooks/useSmsSend';
import { smsLength, smsSendRefusal, smsStateKey, type SmsSendRefusal } from '@/lib/sms/sending';
import { generateUUID } from '@/lib/utils';
import type { Language } from '@/i18n/settings';
import { SmsComposerAssist } from './SmsComposerAssist';
import { SmsRecipientField, type SmsRecipient } from './SmsRecipientField';
import type { SmsSendResult, SmsSendingStatus } from '@/types/sms';

export interface SmsComposerProps {
  lng: Language;
  status: SmsSendingStatus;
  /** The received SMS this answers (one recipient then). */
  inReplyTo?: string;
  /** A fixed recipient: the line that texted, or the thread's own line. */
  recipient?: SmsRecipient;
  /** One recipient to choose (an answer to a sender that is a name). */
  single?: boolean;
  /** Numbers already chosen (a link's `?to=`, a thread's line). */
  initialRecipients?: SmsRecipient[];
  /** The field's first search (a person's name). */
  initialQuery?: string;
  onSent?: (result: SmsSendResult) => void;
  /** Closing the field without sending, where a surface opened it (an answer under a message). */
  onCancel?: () => void;
}

export function SmsComposer({
  lng,
  status,
  inReplyTo,
  recipient,
  single = false,
  initialRecipients = [],
  initialQuery,
  onSent,
  onCancel,
}: SmsComposerProps) {
  const { t } = useTranslation();
  const { send, sending } = useSmsSend();
  const [recipients, setRecipients] = useState<SmsRecipient[]>(initialRecipients);
  const [body, setBody] = useState('');
  const [key, setKey] = useState(generateUUID);
  const [refusal, setRefusal] = useState<SmsSendRefusal | null>(null);
  const [outcome, setOutcome] = useState<SmsSendResult | null>(null);
  const lines = recipient ? [recipient.line] : recipients.map(chosen => chosen.line);
  // A proposal LIA wrote may run past what the field lets a person type: nothing that long leaves.
  const over = smsLength(body).characters > status.max_body_chars;
  const ready = lines.length > 0 && body.trim().length > 0 && !over;
  // What is sent changed: a new submission, and the last one's outcome no longer stands.
  const write = (text: string) => {
    setBody(text);
    setKey(generateUUID());
    setOutcome(null);
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (sending || !ready) return;
    setRefusal(null);
    try {
      const result = await send({
        recipients: lines,
        body,
        ...(inReplyTo ? { in_reply_to: inReplyTo } : {}),
        idempotency_key: key,
      });
      if (!result) return;
      setOutcome(result);
      setBody('');
      if (!recipient && !inReplyTo) setRecipients([]);
      setKey(generateUUID());
      onSent?.(result);
    } catch (error) {
      setRefusal(smsSendRefusal(error));
    }
  };

  return (
    <form className="min-w-0 space-y-4" onSubmit={event => void submit(event)} noValidate>
      <Recipients
        status={status}
        recipient={recipient}
        answering={Boolean(inReplyTo)}
        single={single}
        chosen={recipients}
        onChosen={next => {
          setRecipients(next);
          setKey(generateUUID());
          setOutcome(null);
        }}
        initialQuery={initialQuery}
      />
      <MessageField
        lng={lng}
        status={status}
        // « Suggest a reply » stands only where the answer has a line to go to (§ 5.9).
        answering={lines.length > 0 ? inReplyTo : undefined}
        body={body}
        onBody={write}
      />
      {refusal && (
        <p role="alert" className="text-sm text-destructive">
          {t(refusal.key, refusal.values)}
        </p>
      )}
      {outcome && <SmsSendOutcomes result={outcome} />}
      <Actions answering={Boolean(inReplyTo)} ready={ready} sending={sending} onCancel={onCancel} />
    </form>
  );
}

/**
 * What ends the form: the send, and « Cancel » where a surface closes the field. In reading
 * order « Cancel » first and the act last, the act on top on a phone (the Tools' `ToolActions`
 * order). An answer already leaving cannot be taken back by closing its field: « Cancel » waits,
 * `aria-disabled` with its guard, so the focus it holds stays.
 */
function Actions({
  answering,
  ready,
  sending,
  onCancel,
}: {
  answering: boolean;
  ready: boolean;
  sending: boolean;
  onCancel?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center">
      {onCancel && (
        <Button
          type="button"
          variant="outline"
          aria-disabled={sending || undefined}
          className="w-full sm:w-auto"
          onClick={() => {
            if (!sending) onCancel();
          }}
        >
          {t('common.cancel')}
        </Button>
      )}
      <Button
        type="submit"
        isLoading={sending}
        aria-disabled={!ready || sending || undefined}
        className="w-full sm:w-auto"
      >
        <Send className="h-4 w-4" aria-hidden="true" />
        {t(answering ? 'sms.send.reply_action' : 'sms.send.send_action')}
      </Button>
    </div>
  );
}

/**
 * The message: LIA's writing lines at the end of its label, its length describing the field (red
 * past the bound), and how many SMS it likely takes announced when that number changes.
 */
function MessageField({
  lng,
  status,
  answering,
  body,
  onBody,
}: {
  lng: Language;
  status: SmsSendingStatus;
  /** The received SMS this answers, once the answer has a line to go to. */
  answering?: string;
  body: string;
  onBody: (text: string) => void;
}) {
  const { t } = useTranslation();
  const lengthId = useId();
  const { characters, segments } = smsLength(body);
  const over = characters > status.max_body_chars;
  return (
    <div className="space-y-1">
      <Textarea
        label={t('sms.send.message_label')}
        labelEnd={
          <SmsComposerAssist
            lng={lng}
            status={status}
            inReplyTo={answering}
            text={body}
            onText={onBody}
          />
        }
        value={body}
        rows={4}
        maxLength={status.max_body_chars}
        aria-describedby={lengthId}
        aria-invalid={over || undefined}
        dir="auto"
        onChange={event => onBody(event.target.value)}
      />
      <p
        id={lengthId}
        className={over ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}
      >
        {t('sms.send.length', { characters, max: status.max_body_chars, segments })}
      </p>
      <p role="status" className="sr-only">
        {characters > 0 ? t('sms.send.segments', { count: segments }) : ''}
      </p>
    </div>
  );
}

/**
 * What became of each recipient: « handed to your iPhone », never « sent ». Also read where an
 * answer closes once handed over (`SmsFocusedMessage`): one list says it everywhere.
 */
export function SmsSendOutcomes({ result }: { result: SmsSendResult }) {
  const { t } = useTranslation();
  return (
    <ul aria-label={t('sms.send.outcomes_label')} className="space-y-1 text-sm">
      {result.outcomes.map(item => (
        <li key={item.message_id} className="flex flex-wrap gap-x-2">
          <span className="font-medium">{item.line}</span>
          <span className="text-muted-foreground">
            {t(smsStateKey({ direction: 'out', state: item.state }) ?? 'sms.state.sending')}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Who it goes to: a fixed line (the number that texted, a thread's line), or lines chosen. */
function Recipients({
  status,
  recipient,
  answering,
  single,
  chosen,
  onChosen,
  initialQuery,
}: {
  status: SmsSendingStatus;
  recipient?: SmsRecipient;
  answering: boolean;
  single: boolean;
  chosen: SmsRecipient[];
  onChosen: (next: SmsRecipient[]) => void;
  initialQuery?: string;
}) {
  const { t } = useTranslation();
  if (recipient)
    return (
      <p className="text-sm">
        {t(answering ? 'sms.send.reply_to' : 'sms.send.to', { name: recipient.name })}
        {recipient.name !== recipient.line && (
          <span className="ml-1 text-xs text-muted-foreground">{recipient.line}</span>
        )}
      </p>
    );
  return (
    <SmsRecipientField
      value={chosen}
      onChange={onChosen}
      max={single ? 1 : status.max_recipients}
      minChars={status.recipient_query_min_chars}
      label={t('sms.send.recipients_label')}
      initialQuery={initialQuery}
    />
  );
}
