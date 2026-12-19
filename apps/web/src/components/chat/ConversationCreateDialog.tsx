'use client';

import { useRef, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { getApiErrorStatus } from '@/lib/api-error';
import {
  discussionTitleError,
  trimDiscussionTitle,
  type DiscussionTitleRules as TitleRules,
} from '@/lib/discussion-title';
import { generateUUID } from '@/lib/utils';
import type { ConversationCreateRequest } from '@/types/conversation';

interface ConversationCreateDialogProps {
  rules: TitleRules;
  onCreate: (request: ConversationCreateRequest) => Promise<void>;
  onClose: () => void;
}

interface ConversationTitleDialogProps {
  rules: TitleRules;
  initialTitle?: string;
  heading: string;
  description: string;
  actionLabel: string;
  /**
   * An empty field is submitted as `''` instead of refused. Creation alone:
   * the discussion then takes its title from its first message, while a
   * rename always names its discussion.
   */
  optional?: boolean;
  onSubmitTitle: (title: string) => Promise<void>;
  onClose: () => void;
  refusalKey: (status: number | undefined) => string;
}

export function ConversationCreateDialog({
  rules,
  onCreate,
  onClose,
}: ConversationCreateDialogProps) {
  const attempt = useRef<ConversationCreateRequest | null>(null);
  return (
    <ConversationTitleDialog
      rules={rules}
      heading="chat.discussions.new"
      description="chat.discussions.create_description"
      actionLabel="chat.discussions.create"
      optional
      onClose={onClose}
      refusalKey={status =>
        status === 403 ? 'chat.discussions.creation_disabled' : 'chat.discussions.create_error'
      }
      onSubmitTitle={title => {
        // One attempt per wording, the empty one included: a retry replays it,
        // other words are another creation. No title is SENT for an empty
        // field — the API reads a blank title as an invalid one.
        if (attempt.current === null || (attempt.current.title ?? '') !== title)
          attempt.current = { ...(title ? { title } : {}), request_id: generateUUID() };
        return onCreate(attempt.current);
      }}
    />
  );
}

export function ConversationTitleDialog({
  rules,
  initialTitle = '',
  heading,
  description,
  actionLabel,
  optional = false,
  onSubmitTitle,
  onClose,
  refusalKey,
}: ConversationTitleDialogProps) {
  const { t } = useTranslation();
  const [value, setValue] = useState(initialTitle);
  const [fieldError, setFieldError] = useState<string>();
  const [requestError, setRequestError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const input = useRef<HTMLInputElement>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    const title = trimDiscussionTitle(value);
    // Nothing typed is an answer where a title is optional. Something typed that
    // nobody can read is not: it is refused, as the API refuses a blank title.
    const invalid = discussionTitleError(title, rules, optional);
    setFieldError(invalid);
    setRequestError(undefined);
    if (invalid) {
      input.current?.focus();
      return;
    }
    inFlight.current = true;
    setBusy(true);
    try {
      await onSubmitTitle(title);
      onClose();
    } catch (error) {
      const status = getApiErrorStatus(error);
      if (status === 422) setFieldError('chat.discussions.title_invalid');
      else setRequestError(refusalKey(status));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onOpenChange={open => {
        if (!open && !inFlight.current) onClose();
      }}
    >
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{t(heading)}</DialogTitle>
          <DialogDescription>{t(description)}</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} noValidate className="grid gap-4" aria-busy={busy}>
          <Input
            ref={input}
            label={t('chat.discussions.title_label')}
            value={value}
            onChange={event => {
              setValue(event.target.value);
              setFieldError(undefined);
            }}
            required={!optional}
            readOnly={busy}
            error={fieldError ? t(fieldError, { max: rules.title_max_length }) : undefined}
          />
          {requestError && (
            <p role="alert" className="text-sm text-destructive">
              {t(requestError)}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" disabled={busy} onClick={onClose}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" isLoading={busy}>
              {t(actionLabel)}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
