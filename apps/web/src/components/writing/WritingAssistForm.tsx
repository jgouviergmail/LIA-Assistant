'use client';

import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApiMutation } from '@/hooks/useApiMutation';
import { WRITING_API, WRITING_PRIVATE } from '@/hooks/useWriting';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { getApiCommandErrorCode } from '@/lib/api-error';
import { generateUUID } from '@/lib/utils';
import { Sparkles } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { NativeSelect } from '@/components/ui/native-select';
import { useAppConfig } from '@/hooks/useAppConfig';
import { WritingTextarea } from './WritingTextarea';
import { WritingAssistUsage } from './WritingAssistUsage';
import {
  WRITING_OPERATIONS,
  type WritingAssistCommand,
  type WritingAssistReceipt,
  type WritingOperation,
  type WritingScope,
  type WritingSelection,
  type WritingSnapshot,
} from '@/types/writing';

const POLL_DELAY_MS = 2000;
const REFUSAL_LABELS: Readonly<Record<string, string | undefined>> = {
  writing_assist_busy: 'writing.usage.busy',
  writing_assist_quota: 'writing.usage.writingLimit',
  writing_assist_account_quota: 'writing.usage.accountLimit',
  writing_assist_instance_quota: 'writing.usage.instanceLimit',
  writing_review_quota: 'writing.usage.reviewLimit',
  writing_protected_phrase: 'writing.protectedScope',
  writing_word_locked: 'writing.lockedScope',
  writing_selection_too_long: 'writing.scopeTooLong',
  writing_summary_too_long: 'writing.summaryTooLong',
  writing_word_edit_invalid: 'writing.editInvalid',
  writing_word_too_many_blocks: 'writing.editTooLarge',
};
type Target = 'document' | 'selection' | 'cursor' | 'section';

function scopeOf(target: Target, selection: WritingSelection | null): WritingScope | null {
  if (target === 'document') return {};
  if (selection === null) return null;
  const block_id = selection.blockId;
  switch (target) {
    case 'selection':
      return selection.endBlockId !== undefined || selection.start < selection.end
        ? {
            block_id,
            end_block_id: selection.endBlockId,
            start: selection.start,
            end: selection.end,
          }
        : null;
    case 'cursor':
      return { block_id, start: selection.start, end: selection.start };
    case 'section':
      return { block_id, start: selection.sectionStart, end: selection.sectionEnd };
  }
}

function defaultTarget(head: WritingSnapshot, selection: WritingSelection | null): Target {
  if (!selection) return 'document';
  if (selection.endBlockId !== undefined || selection.start !== selection.end) return 'selection';
  return head.text ? 'section' : 'cursor';
}

function selectionKey(selection: WritingSelection | null): string {
  if (!selection) return '';
  const { blockId, start, end, sectionStart, sectionEnd } = selection;
  return `${blockId ?? ''}:${selection.endBlockId ?? ''}:${start}:${end}:${sectionStart}:${sectionEnd}`;
}

function useWritingTarget(head: WritingSnapshot, selection: WritingSelection | null) {
  const [chosen, setChosen] = useState<{ selection: string; target: Target } | null>(null);
  const key = selectionKey(selection);
  // « Whole document » is kept through later carets and selections: a click in the editor must
  // not narrow a request for the whole text. Every other choice lasts as long as its selection.
  const target =
    chosen?.target === 'document' || chosen?.selection === key
      ? chosen.target
      : defaultTarget(head, selection);
  return {
    target,
    scope: scopeOf(target, selection),
    choose: (next: Target) => setChosen({ selection: key, target: next }),
  };
}

function useWritingResearch() {
  const { config } = useAppConfig();
  const [useWeb, setUseWeb] = useState(false);
  const [webQuery, setWebQuery] = useState('');
  const webAllowed = config?.capabilities?.web_search?.enabled !== false;
  const web = useWeb && webAllowed;
  return {
    use_web: web,
    research_query: web ? webQuery.trim() : '',
    panel: {
      webAllowed,
      useWeb,
      webQuery,
      setUseWeb,
      setWebQuery,
    },
  };
}

/** The document's latest request: what runs, and what this page may report as news. */
function useAssistReceipts(
  endpoint: string,
  refresh: () => Promise<void>,
  reveal: (proposal: string) => void
) {
  const notified = useRef<string | null>(null);
  const { data, error, refetch, acceptData } = useApiQuery<WritingAssistReceipt[]>(endpoint, {
    componentName: 'WritingAssistReceipts',
    config: WRITING_PRIVATE,
  });
  const job = data?.[0];
  const running = job?.state === 'running';
  // The receipt read at opening is history. Only a request this page sent, or saw running,
  // is news: yesterday's refusal is no alert today.
  const [witnessed, setWitnessed] = useState<string | null>(null);
  if (running && job && witnessed !== job.id) setWitnessed(job.id);

  useEffect(() => {
    if (!running) return;
    const interval = window.setInterval(() => void refetch(), POLL_DELAY_MS);
    return () => window.clearInterval(interval);
  }, [running, refetch]);

  useEffect(() => {
    if (job?.state !== 'ready' || notified.current === job.id) return;
    notified.current = job.id;
    // A proposal this page asked for (or saw running) opens in the reader once listed.
    const asked = witnessed === job.id && job.proposal_id;
    void refresh().then(() => {
      if (asked) reveal(asked);
    });
  }, [job, witnessed, refresh, reveal]);

  return {
    job,
    running,
    current: job && job.id === witnessed ? job : undefined,
    error,
    /** Show a receipt the server just returned; `sent` marks a request this page made. */
    accept: (receipt: WritingAssistReceipt, sent = false) => {
      if (sent) setWitnessed(receipt.id);
      acceptData([receipt]);
    },
  };
}

export function WritingAssistForm({
  lng,
  head,
  selection,
  selectionRefused = false,
  ready,
  waiting = false,
  refresh,
  reveal,
}: {
  lng: Language;
  head: WritingSnapshot;
  selection: WritingSelection | null;
  /** The editor shows a selection LIA cannot be given (whole cells, unsaved or foreign text). */
  selectionRefused?: boolean;
  ready: boolean;
  /** The document can be written to, but its latest words are not saved yet. */
  waiting?: boolean;
  refresh: () => Promise<void>;
  /** Open a proposal this page asked for once it is ready. */
  reveal: (proposal: string) => void;
}) {
  const { t } = useTranslation(lng);
  const [operation, setOperation] = useState<WritingOperation>('custom');
  const [instructions, setInstructions] = useState('');
  const { target, scope, choose } = useWritingTarget(head, selection);
  const { panel, ...research } = useWritingResearch();
  const last = useRef<{ content: string; body: WritingAssistCommand } | null>(null);
  const posting = useRef(false);
  const endpoint = `${WRITING_API}/${head.document.id}/assists`;
  const { job, running, current, error, accept } = useAssistReceipts(endpoint, refresh, reveal);
  const submit = useApiMutation<WritingAssistCommand, WritingAssistReceipt>({
    method: 'POST',
    componentName: 'WritingAssist',
    config: WRITING_PRIVATE,
  });
  const cancel = useApiMutation<never, WritingAssistReceipt>({
    method: 'POST',
    componentName: 'WritingAssistCancel',
    config: WRITING_PRIVATE,
  });
  const canSubmit = ready && !running && (operation !== 'custom' || !!instructions.trim());

  const send = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!canSubmit || !scope || posting.current) return;
    const authoring = {
      expected_revision: head.document.revision,
      operation,
      scope,
      instructions: instructions.trim(),
      ...research,
    };
    const content = JSON.stringify(authoring);
    const payload =
      last.current?.content === content
        ? last.current.body
        : { ...authoring, command_id: generateUUID() };
    last.current = { content, body: payload };
    posting.current = true;
    try {
      const receipt = await submit.mutate(endpoint, payload);
      if (!receipt) return;
      last.current = null;
      accept(receipt, true);
    } catch {
      // Replay the same command if the response was lost.
    } finally {
      posting.current = false;
    }
  };

  const stop = async () => {
    if (!job || !running || cancel.loading) return;
    try {
      const receipt = await cancel.mutate(`${endpoint}/${job.id}/cancel`);
      if (receipt) accept(receipt);
    } catch {
      // The receipt stays visible so the user can retry withdrawal.
    }
  };

  return (
    <div className="space-y-4">
      <form className="space-y-3" onSubmit={event => void send(event)}>
        <WritingTargets
          lng={lng}
          operation={operation}
          target={target}
          isWord={head.document.format === 'docx'}
          selection={selection}
          onOperation={setOperation}
          onTarget={choose}
        />
        <WritingTextarea
          label={t('writing.instructions')}
          rows={5}
          value={instructions}
          onChange={event => setInstructions(event.target.value)}
        />
        <WritingScopeHints lng={lng} unscoped={!scope} refused={selectionRefused} />
        <WritingResearch lng={lng} {...panel} />
        <WritingRequestStatus
          lng={lng}
          enabled={canSubmit && scope !== null}
          loading={submit.loading}
          cancelling={cancel.loading}
          running={running}
          waiting={waiting && !running}
          job={current}
          refusal={getApiCommandErrorCode(submit.error) ?? current?.error_code}
          failed={[submit.error, cancel.error, error].some(Boolean)}
          onStop={() => void stop()}
        />
      </form>
      <WritingAssistUsage lng={lng} endpoint={endpoint} job={job} documentId={head.document.id} />
    </div>
  );
}

/** Why « Passage » offers what it offers, when that is not what the editor shows. */
function WritingScopeHints({
  lng,
  unscoped,
  refused,
}: {
  lng: Language;
  unscoped: boolean;
  refused: boolean;
}) {
  const { t } = useTranslation(lng);
  return (
    <>
      {unscoped && <p className="text-sm text-muted-foreground">{t('writing.selectText')}</p>}
      {refused && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('writing.selectionRefused')}
        </p>
      )}
    </>
  );
}

const TARGETS: readonly Target[] = ['document', 'selection', 'cursor', 'section'];

function WritingTargets({
  lng,
  operation,
  target,
  isWord,
  selection,
  onOperation,
  onTarget,
}: {
  lng: Language;
  operation: WritingOperation;
  target: Target;
  isWord: boolean;
  selection: WritingSelection | null;
  onOperation: (operation: WritingOperation) => void;
  onTarget: (target: Target) => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
      <NativeSelect
        label={t('writing.task')}
        value={operation}
        onChange={event => {
          const next = WRITING_OPERATIONS.find(value => value === event.target.value);
          if (next) onOperation(next);
        }}
      >
        {WRITING_OPERATIONS.map(value => (
          <option value={value} key={value}>
            {t(`writing.operations.${value}`)}
          </option>
        ))}
      </NativeSelect>
      <NativeSelect
        label={t('writing.scope')}
        value={target}
        onChange={event => {
          const next = event.target.value;
          const valid = TARGETS.find(value => value === next);
          if (valid) onTarget(valid);
        }}
      >
        <option value="document">{t('writing.scopeDocument')}</option>
        <option
          value="selection"
          disabled={
            !selection || (selection.endBlockId === undefined && selection.start === selection.end)
          }
        >
          {t('writing.scopeSelection')}
        </option>
        <option value="section" disabled={!selection}>
          {t(isWord ? 'writing.scopeParagraph' : 'writing.scopeSection')}
        </option>
        <option value="cursor" disabled={!selection}>
          {t('writing.scopeCursor')}
        </option>
      </NativeSelect>
    </div>
  );
}

function WritingResearch({
  lng,
  webAllowed,
  useWeb,
  webQuery,
  setUseWeb,
  setWebQuery,
}: {
  lng: Language;
  webAllowed: boolean;
  useWeb: boolean;
  webQuery: string;
  setUseWeb: (allow: boolean) => void;
  setWebQuery: (query: string) => void;
}) {
  const { t } = useTranslation(lng);
  const webLabel = useId();
  const webText = t('writing.useWeb');
  if (!webAllowed) return null;
  return (
    <div className="space-y-2">
      <label className="flex min-h-9 items-center gap-2 text-sm" htmlFor={webLabel}>
        <Checkbox
          id={webLabel}
          aria-label={webText}
          checked={useWeb}
          onChange={event => setUseWeb(event.target.checked)}
        />
        {webText}
      </label>
      {useWeb && (
        <Input
          label={t('writing.webQuery')}
          value={webQuery}
          maxLength={256}
          required
          onChange={event => setWebQuery(event.target.value)}
        />
      )}
    </div>
  );
}

function WritingRequestStatus({
  lng,
  enabled,
  loading,
  cancelling,
  running,
  waiting,
  job,
  refusal,
  failed,
  onStop,
}: {
  lng: Language;
  enabled: boolean;
  loading: boolean;
  cancelling: boolean;
  running: boolean;
  /** The document can be written to, but its latest words are not saved yet. */
  waiting: boolean;
  job: WritingAssistReceipt | undefined;
  refusal: string | null | undefined;
  failed: boolean;
  onStop: () => void;
}) {
  const { t } = useTranslation(lng);
  const issue = refusal && Object.hasOwn(REFUSAL_LABELS, refusal) ? REFUSAL_LABELS[refusal] : null;
  return (
    <>
      {waiting && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('writing.assistAwaitsSave')}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {/* Never `disabled`: the request it just sent would take the focus away from it. */}
        <Button type="submit" aria-disabled={!enabled || undefined} isLoading={loading}>
          <Sparkles aria-hidden="true" />
          {t('writing.askLia')}
        </Button>
        {running && (
          <Button type="button" variant="outline" isLoading={cancelling} onClick={onStop}>
            {t('writing.stopAssist')}
          </Button>
        )}
        {job && job.state !== 'ready' && (
          <p role="status" className="text-sm text-muted-foreground">
            {t(`writing.assistState.${job.state}`)}
          </p>
        )}
      </div>
      {(issue || failed) && <p role="alert">{t(issue || 'writing.assistError')}</p>}
    </>
  );
}
