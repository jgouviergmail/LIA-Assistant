'use client';
import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { z } from '@/lib/zod';
import { Button } from '@/components/ui/button';
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { useAnswerPart } from '@/hooks/useAnswerPart';
import { SMS_COMMANDS, type useSmsManagement } from '@/hooks/useSmsManagement';
import type { SmsJson } from '@/types/sms';

const preferences = z.object({
  ingestion_enabled: z.boolean(),
  assistant_enabled: z.boolean(),
});
const token = z.object({ label: z.string().nullable(), token_prefix: z.string(), id: z.string() });
const creation = z.object({ label: z.string(), source_id: z.string().nullable() });
const block = z.object({ sender: z.string(), blocked: z.boolean() });
const erasure = z.object({
  count: z.number(),
  from_ts: z.string().nullable(),
  to_ts: z.string().nullable(),
  all_messages: z.boolean(),
  sender_id: z.string().nullable(),
  message_ids: z.array(z.string()),
});
/** The scope a proposal confirms: the one operation its before or after names. */
const scope = z.union([
  z.object({ sms_preferences: preferences }),
  z.object({ ingestion_token_to_create: creation }),
  z.object({ ingestion_token_to_revoke: token }),
  z.object({ sms_sender_block: block }),
  z.object({ sms_messages_to_delete: erasure }),
]);
type ConfirmedScope = z.infer<typeof scope>;
/** The keys a side names its operation by, read from the scope itself. */
const SCOPE_KEYS = scope.options.flatMap(option => Object.keys(option.shape));

type Line = { label: string; value: string | number | boolean };
function rows(value: ConfirmedScope): Line[] {
  if ('sms_preferences' in value)
    return [
      { label: 'ingestion', value: value.sms_preferences.ingestion_enabled },
      { label: 'assistant', value: value.sms_preferences.assistant_enabled },
    ];
  if ('ingestion_token_to_create' in value) {
    const created = value.ingestion_token_to_create;
    return [
      { label: 'token_label', value: created.label },
      ...(created.source_id ? [{ label: 'tokens', value: created.source_id }] : []),
    ];
  }
  if ('ingestion_token_to_revoke' in value) {
    const revoked = value.ingestion_token_to_revoke;
    return [
      {
        label: 'tokens',
        value: `${revoked.label ?? ''} · ${revoked.token_prefix}… · ${revoked.id}`,
      },
    ];
  }
  if ('sms_sender_block' in value)
    return [
      { label: 'block_sender', value: value.sms_sender_block.sender },
      { label: 'blocked', value: value.sms_sender_block.blocked },
    ];
  const erased = value.sms_messages_to_delete;
  return [
    { label: 'management', value: erased.count },
    { label: 'erase_all', value: erased.all_messages },
    { label: 'from', value: erased.from_ts ?? '—' },
    { label: 'to', value: erased.to_ts ?? '—' },
    ...(erased.sender_id ? [{ label: 'by_sender', value: erased.sender_id }] : []),
    ...erased.message_ids.map(id => ({ label: 'title', value: id })),
  ];
}
/**
 * One side of what the person confirms, read through the door: a side that names no
 * operation (the « before » of a creation) is a dash; one that names an operation the page
 * cannot read is said, and reads as a dash too rather than as a guess.
 */
function Scope({ value }: { value: Record<string, SmsJson> }) {
  const { t } = useTranslation();
  const named = SCOPE_KEYS.some(key => value[key] != null) ? value : undefined;
  const read = useAnswerPart(scope, named, {
    method: 'POST',
    endpoint: SMS_COMMANDS,
    part: 'sms_command_scope',
  });
  const values = read ? rows(read) : [];
  return values.length ? (
    <dl className="space-y-2 text-sm">
      {values.map((line, index) => (
        <div key={`${line.label}:${index}`}>
          <dt className="text-muted-foreground">{t(`sms.${line.label}`)}</dt>
          <dd className="whitespace-pre-wrap break-words">
            {typeof line.value === 'boolean' ? t(`sms.${line.value ? 'on' : 'off'}`) : line.value}
          </dd>
        </div>
      ))}
    </dl>
  ) : (
    <p>—</p>
  );
}
/** What the confirmation reads of the management hook: the proposal and its two answers. */
export type SmsConfirmationActions = Pick<
  ReturnType<typeof useSmsManagement>,
  'proposal' | 'busy' | 'confirm' | 'cancel'
>;

export function SmsConfirmation({ actions }: { actions: SmsConfirmationActions }) {
  const { t } = useTranslation();
  const proposal = actions.proposal;
  const returnTargets = useRef<HTMLElement[]>([]);
  return (
    <AlertDialog
      open={proposal !== null}
      onOpenChange={open => {
        if (!open) void actions.cancel();
      }}
    >
      <AlertDialogContent
        onOpenAutoFocus={() => {
          const active = document.activeElement;
          if (!(active instanceof HTMLElement)) return;
          const targets = [active];
          for (let node = active.parentElement; node; node = node.parentElement) {
            if (node instanceof HTMLDetailsElement) {
              const summary = node.querySelector<HTMLElement>(':scope > summary');
              if (summary) targets.push(summary);
            }
          }
          returnTargets.current = targets;
        }}
        onCloseAutoFocus={event => {
          if (returnTargets.current[0]?.isConnected) return;
          const target = returnTargets.current.find(item => item.isConnected);
          if (target) {
            event.preventDefault();
            target.focus();
          }
        }}
      >
        <AlertDialogHeader>
          <AlertDialogTitle>{t('sms.review')}</AlertDialogTitle>
          <AlertDialogDescription>
            {proposal?.operation_id === 'sms_messages.delete'
              ? t('sms.retention')
              : proposal?.operation_id === 'sms_token.create'
                ? t('healthMetrics.tokens.justCreated')
                : t('sms.review')}
          </AlertDialogDescription>
        </AlertDialogHeader>
        {proposal && (
          <div className="grid min-w-0 gap-4 sm:grid-cols-2">
            <section className="min-w-0">
              <h3 className="mb-2 font-medium">{t('sms.before')}</h3>
              <Scope value={proposal.before} />
            </section>
            <section className="min-w-0">
              <h3 className="mb-2 font-medium">{t('sms.after')}</h3>
              <Scope value={proposal.after} />
            </section>
          </div>
        )}
        <AlertDialogFooter>
          <Button
            variant="outline"
            onClick={() => {
              void actions.cancel();
            }}
          >
            {t('common.cancel')}
          </Button>
          <Button
            variant={proposal?.operation_id === 'sms_messages.delete' ? 'destructive' : 'default'}
            aria-disabled={actions.busy}
            onClick={() => {
              void actions.confirm();
            }}
          >
            {t('sms.confirm')}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
