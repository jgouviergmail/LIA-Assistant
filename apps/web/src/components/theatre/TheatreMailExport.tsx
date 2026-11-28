'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { ListPlus, Mail, Plus } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { DescribedField } from '@/components/ui/described-field';
import { FormSection } from '@/components/ui/form-section';
import { Textarea } from '@/components/ui/textarea';
import { RichBody } from '@/components/workbench/mail/RichBody';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useTrainingCommand } from '@/hooks/useTrainingCommand';
import { formatNumber } from '@/lib/format';
import {
  mailSectionText,
  trainingMailPreview,
  type TrainingMailPreview,
  type TrainingMailSource,
} from '@/lib/training-mail';
import { generateUUID } from '@/lib/utils';
import { toolPath } from '@/lib/workbench/tools';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';
import type { TrainingReceipt } from '@/types/training';
import { TrainingCommandStatus } from './TrainingCommandStatus';

interface MailSelectionRequest {
  command_id: string;
  source_kind: TrainingMailSource['kind'];
  source_id: string;
  revision: number;
  body: string;
  html?: string;
}
const PRIVATE = { cache: 'no-store' as const };
const NO_REFRESH = async () => {};
const MAIL_BUTTON = 'h-auto min-h-11 whitespace-normal';
const ADD_BUTTON = `${MAIL_BUTTON} justify-start text-start`;

interface MailExportProps {
  source: TrainingMailSource;
  ownerId: string;
  maxChars: number;
  lng: Language;
}

/** Only words the person explicitly selects and reviews enter the native composition. */
export function TheatreMailExport(props: MailExportProps) {
  const identity = `${props.source.kind}:${props.source.value.id}`;
  return (
    <>
      <MailPreviewTrigger key={`${identity}:selection`} {...props} complete={false} />
      {props.source.kind === 'attempt' && (
        <MailPreviewTrigger key={`${identity}:complete`} {...props} complete />
      )}
    </>
  );
}

/** Each entry keeps its own edited preview when dismissed and reopened. */
function MailPreviewTrigger({
  source,
  ownerId,
  maxChars,
  lng,
  complete,
}: MailExportProps & { complete: boolean }) {
  const { t } = useTranslation(lng);
  const [snapshot, setSnapshot] = useState<TrainingMailPreview | null>(null);
  const [open, setOpen] = useState(false);
  const title = t(complete ? 'theatre.mail.complete' : 'theatre.mail.open');
  return (
    <>
      <Button
        type="button"
        onClick={() => {
          if (!snapshot) setSnapshot(trainingMailPreview(source, lng, t));
          setOpen(true);
        }}
      >
        <Mail className="size-4" aria-hidden="true" />
        {title}
      </Button>
      {snapshot && (
        <MailPreviewDialog
          snapshot={snapshot}
          complete={complete}
          title={title}
          ownerId={ownerId}
          maxChars={maxChars}
          lng={lng}
          open={open}
          onOpenChange={setOpen}
        />
      )}
    </>
  );
}

function MailPreviewDialog({
  snapshot,
  title,
  complete,
  ownerId,
  maxChars,
  lng,
  open,
  onOpenChange,
}: {
  snapshot: TrainingMailPreview;
  title: string;
  complete: boolean;
  ownerId: string;
  maxChars: number;
  lng: Language;
  open: boolean;
  onOpenChange: (value: boolean) => void;
}) {
  const { t } = useTranslation(lng);
  const router = useRouter();
  const [{ body, html }, setWords] = useState(() =>
    complete ? { body: snapshot.report, html: snapshot.reportHtml } : { body: '', html: undefined }
  );
  const commands = useTrainingCommand(ownerId, NO_REFRESH);
  const mutation = useApiMutation<MailSelectionRequest, TrainingReceipt>({
    method: 'POST',
    componentName: 'TrainingMailSelection',
    config: PRIVATE,
    retainResponse: false,
  });
  const submitting = commands.status === 'busy';
  const busy = submitting || commands.status === 'uncertain';
  const changeOpen = (next: boolean) => {
    if (next || !submitting) onOpenChange(next);
  };
  const trimmed = body.trim();
  const tooLong = Math.max(trimmed.length, html?.length ?? 0) > maxChars;
  const error = tooLong
    ? t('theatre.mail.too_long', { max: formatNumber(maxChars, lng) })
    : undefined;
  const label = t('theatre.mail.preview');
  const blocked = busy || !trimmed || tooLong;
  const continueToMail = () => {
    if (blocked) return;
    const request: MailSelectionRequest = {
      command_id: generateUUID(),
      source_kind: snapshot.kind,
      source_id: snapshot.id,
      revision: snapshot.revision,
      body: trimmed,
      html,
    };
    void commands.run(
      signal => mutation.mutate('/training/mail-handoffs', request, { signal }),
      receipt => {
        router.push(
          `${buildLocalizedPath(toolPath('mail'), lng)}?training_handoff=${encodeURIComponent(receipt.resource_id)}`
        );
      }
    );
  };
  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {t(complete ? 'theatre.mail.complete_description' : 'theatre.mail.description')}
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={event => {
            event.preventDefault();
            continueToMail();
          }}
        >
          {!complete && snapshot.sections.length > 0 && (
            <MailSectionPicker
              snapshot={snapshot}
              busy={busy}
              lng={lng}
              onAdd={text =>
                setWords(current => ({
                  body: [current.body, text].filter(Boolean).join('\n\n'),
                  html: undefined,
                }))
              }
            />
          )}
          <DescribedField
            label={label}
            description={t(
              complete ? 'theatre.mail.complete_preview_hint' : 'theatre.mail.preview_hint'
            )}
          >
            {hint =>
              html === undefined ? (
                <Textarea
                  id={`${hint}-control`}
                  aria-describedby={hint}
                  rows={8}
                  value={body}
                  readOnly={busy}
                  error={error}
                  required
                  onChange={event => setWords({ body: event.target.value, html: undefined })}
                />
              ) : (
                <RichBody
                  id={`${hint}-control`}
                  lng={lng}
                  label={label}
                  describedBy={hint}
                  error={error}
                  readOnly={busy}
                  html={html}
                  onChange={(html, body) => setWords({ body, html })}
                />
              )
            }
          </DescribedField>
          <TrainingCommandStatus commands={commands} lng={lng} />
          <DialogFooter className="gap-2 sm:space-x-0">
            <Button
              className={MAIL_BUTTON}
              type="button"
              variant="outline"
              aria-disabled={submitting}
              onClick={() => changeOpen(false)}
            >
              {t('common.cancel')}
            </Button>
            <Button
              type="submit"
              className={MAIL_BUTTON}
              isLoading={submitting}
              aria-disabled={blocked}
            >
              {t('theatre.mail.continue')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function MailSectionPicker({
  snapshot,
  busy,
  lng,
  onAdd,
}: {
  snapshot: TrainingMailPreview;
  busy: boolean;
  lng: Language;
  onAdd: (text: string) => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <FormSection
      icon={ListPlus}
      title={t('theatre.mail.available_sections')}
      className="min-w-0 space-y-3"
    >
      <div className="grid gap-2 sm:grid-cols-2">
        {snapshot.sections.map(section => (
          <Button
            key={section.id}
            type="button"
            variant="outline"
            className={ADD_BUTTON}
            aria-disabled={busy}
            onClick={() => {
              if (!busy) onAdd(mailSectionText(section));
            }}
          >
            <Plus className="size-4" aria-hidden="true" />
            {t(`theatre.mail.add_${section.id}`)}
          </Button>
        ))}
      </div>
      {snapshot.kind === 'saved' && snapshot.sections.length > 1 && (
        <Button
          type="button"
          variant="outline"
          className={ADD_BUTTON}
          aria-disabled={busy}
          onClick={() => {
            if (!busy) onAdd(snapshot.report);
          }}
        >
          <ListPlus className="size-4" aria-hidden="true" />
          {t('theatre.mail.add_saved')}
        </Button>
      )}
    </FormSection>
  );
}
