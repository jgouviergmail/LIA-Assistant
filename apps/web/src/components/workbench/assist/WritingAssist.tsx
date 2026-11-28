'use client';

/**
 * WritingAssist — writing with LIA beside a field (ADR-372).
 *
 * One icon in a line the field already has, so a form on a phone gains no height; the list opens
 * under it. A line that needs the person's words asks for them; every line ends on a proposal,
 * shown apart, that changes nothing until they say so: words already written are replaced or added
 * to by their choice alone. Leaving stops what is on its way. A proposal is plain text: what a model
 * wrote never becomes markup here.
 */
import { Mic, type LucideIcon } from '@/lib/icons';
import { useEffect, useEffectEvent, useState, type FormEvent, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { FilterChip } from '@/components/ui/filter-chip';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { LLMUsageBadge } from '@/components/ui/llm-usage-badge';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { Textarea } from '@/components/ui/textarea';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextAnswer } from '@/lib/workbench/assist';

import { BarAct } from '../DetailBar';
import { useAssistBounds } from '../WorkbenchShell';
import { AssistStars } from '@/components/selection-assist/AssistStars';
import { DictationAct } from '@/components/selection-assist/DictationAct';
import { useAssistCall, type AssistCall, type AssistState } from '@/hooks/useAssistCall';
import { CancelButton, ToolActions, ToolDialogHeader } from '../ToolForm';
import { useRefusalStays } from './AssistPanel';

/** How a proposal joins what the field holds. */
export type WritingUse = 'replace' | 'add';

/** One thing LIA can write here. */
export interface WritingLine {
  key: string;
  label: string;
  icon: LucideIcon;
  /** Where it asks. */
  path: string;
  /** What it sends, given the person's instruction when it takes one. */
  body: (instruction: string | null) => object;
  /** It takes the person's words first: to be said, or if they wish. */
  instruction?: 'optional' | 'required';
  /** What those words are, where they are not an instruction. */
  instructionLabel?: string;
  /** Words a press puts in the instruction. */
  suggestions?: readonly string[];
  /** Its proposal stands alone: nothing to add it to. */
  whole?: boolean;
  /** Why it cannot be asked now (a consent not given), said in place of asking: nothing is sent. */
  blocked?: ReactNode;
}

export interface WritingAssistProps {
  lng: Language;
  lines: readonly WritingLine[];
  /** The field holds nothing of the person's yet. */
  blank: boolean;
  /** The longest instruction the routes take. */
  maxInstruction: number | undefined;
  onApply: (answer: TextAnswer, use: WritingUse, line: WritingLine) => void;
  /** The line it opens on, asked at once: the person already chose it elsewhere. */
  startWith?: string | null;
  /** It stands in a field's label line. */
  compact?: boolean;
  /** Words said join the field; left out where nothing can hear them. */
  onDictated?: (words: string) => void;
}

export function WritingAssist({
  lng,
  lines,
  blank,
  maxInstruction,
  onApply,
  startWith = null,
  compact = false,
  onDictated,
}: WritingAssistProps) {
  const { t } = useTranslation(lng);
  const [open, setOpen] = useState<WritingLine | null>(null);
  const [instruction, setInstruction] = useState('');
  const [dictating, setDictating] = useState(false);
  const call = useAssistCall<TextAnswer>();

  const ask = (line: WritingLine, words: string) => {
    void call.run(line.path, line.body(words.trim() || null));
  };
  const begin = (line: WritingLine) => {
    setOpen(line);
    setInstruction('');
    if (!line.instruction && !line.blocked) ask(line, '');
  };
  const leave = () => {
    call.stop();
    setOpen(null);
  };
  const opening = useEffectEvent((key: string) => {
    const line = lines.find(item => item.key === key);
    if (!line) return;
    setOpen(line);
    // A line that needs the person's words waits for them: nothing would be asked of a model.
    if (line.instruction !== 'required' && !line.blocked) ask(line, '');
  });
  useEffect(() => {
    if (!startWith) return undefined;
    // After Strict Mode's second mount: a first call would be paid for and thrown away.
    const timer = window.setTimeout(() => opening(startWith), 0);
    return () => window.clearTimeout(timer);
  }, [startWith]);

  if (lines.length === 0 && !onDictated) return null;
  if (dictating && onDictated) {
    return (
      <DictationAct
        lng={lng}
        compact={compact}
        onWords={onDictated}
        onEnd={() => setDictating(false)}
      />
    );
  }
  return (
    <>
      <BarAct
        act={{
          label: t('workbench.assist.writing.open'),
          icon: AssistStars,
          busy: call.state.status === 'running',
          compact,
          choices: [
            ...lines.map(line => ({
              label: line.label,
              icon: line.icon,
              onSelect: () => begin(line),
            })),
            ...(onDictated
              ? [
                  {
                    label: t('workbench.assist.voice.dictate'),
                    icon: Mic,
                    ruled: true,
                    onSelect: () => setDictating(true),
                  },
                ]
              : []),
          ],
        }}
      />
      {open && (
        <LineDialog
          lng={lng}
          line={open}
          call={call}
          words={instruction}
          onWords={setInstruction}
          maxInstruction={maxInstruction}
          blank={blank}
          onAsk={() => ask(open, instruction)}
          onUse={(answer, use) => {
            onApply(answer, use, open);
            leave();
          }}
          onLeave={leave}
        />
      )}
    </>
  );
}

/** One line's dialog: why it cannot be asked now, or the person's words and LIA's proposal. */
function LineDialog({
  lng,
  line,
  call,
  words,
  onWords,
  maxInstruction,
  blank,
  onAsk,
  onUse,
  onLeave,
}: {
  lng: Language;
  line: WritingLine;
  call: AssistCall<TextAnswer>;
  words: string;
  onWords: (words: string) => void;
  maxInstruction: number | undefined;
  /** The field holds nothing of the person's yet: one word uses the proposal. */
  blank: boolean;
  onAsk: () => void;
  onUse: (answer: TextAnswer, use: WritingUse) => void;
  onLeave: () => void;
}) {
  const answer = call.state.status === 'done' ? call.state.value : null;
  return (
    <Dialog open onOpenChange={next => !next && onLeave()}>
      <DialogContent aria-describedby={undefined} className="sm:max-w-lg">
        <ToolDialogHeader>
          <DialogTitle>{line.label}</DialogTitle>
        </ToolDialogHeader>
        {line.blocked ? (
          <div className="space-y-2 text-sm">{line.blocked}</div>
        ) : (
          <>
            {line.instruction && (
              <InstructionForm
                lng={lng}
                required={line.instruction === 'required'}
                label={line.instructionLabel}
                suggestions={line.suggestions}
                words={words}
                maxLength={maxInstruction}
                running={call.state.status === 'running'}
                onWords={onWords}
                onAsk={onAsk}
              />
            )}
            <Proposal lng={lng} call={call} withRetry={!line.instruction} />
          </>
        )}
        <ToolActions>
          <CancelButton lng={lng} onClick={onLeave} />
          {answer && !line.blocked && (
            <UseButtons
              lng={lng}
              single={blank || Boolean(line.whole)}
              onUse={use => onUse(answer, use)}
            />
          )}
        </ToolActions>
      </DialogContent>
    </Dialog>
  );
}

/** What the person says the proposal should do, and what a press can say for them. */
export function InstructionForm({
  lng,
  required,
  label: named,
  submitLabel,
  suggestions,
  words,
  maxLength,
  running,
  onWords,
  onAsk,
}: {
  lng: Language;
  /** Nothing is asked without words. */
  required: boolean;
  /** What the words are, where they are not an instruction. */
  label?: string;
  /** What sending them does, where it is not a proposal (a question asked). */
  submitLabel?: string;
  suggestions?: readonly string[];
  words: string;
  maxLength: number | undefined;
  running: boolean;
  onWords: (words: string) => void;
  onAsk: () => void;
}) {
  const { t } = useTranslation(lng);
  const held = required && !words.trim();
  const label = named ?? t('workbench.assist.writing.instruction');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // A portal keeps React's tree: this submit would reach the composer's form, and send the mail.
    event.stopPropagation();
    if (!held && !running) onAsk();
  };
  return (
    <form className="space-y-2" onSubmit={submit}>
      <Textarea
        aria-label={label}
        placeholder={label}
        rows={2}
        value={words}
        maxLength={maxLength}
        onChange={event => onWords(event.target.value)}
      />
      <div className="flex flex-wrap items-center gap-1.5">
        {suggestions?.map(suggestion => (
          <FilterChip
            key={suggestion}
            size="compact"
            label={suggestion}
            onToggle={() => onWords(suggestion)}
          />
        ))}
        <span className="ml-auto flex items-center gap-1.5">
          <SaidInstead lng={lng} words={words} maxLength={maxLength} onWords={onWords} />
          <Button type="submit" size="sm" isLoading={running} aria-disabled={held || undefined}>
            {submitLabel ?? t('workbench.assist.writing.ask')}
          </Button>
        </span>
      </div>
    </form>
  );
}

/** What is typed, then what was said after it, under the field's bound. */
function joinedInstruction(typed: string, said: string, maxLength: number | undefined): string {
  const joined = [typed.trimEnd(), said].filter(Boolean).join(' ');
  return maxLength === undefined ? joined : joined.slice(0, maxLength);
}

/**
 * An instruction said rather than typed (owner, 2026-11-07): the microphone stands beside
 * « Propose » where words can be heard, the recorder in its place while it listens. The words join
 * what is typed; nothing is asked until the person presses « Propose ».
 */
function SaidInstead({
  lng,
  words,
  maxLength,
  onWords,
}: {
  lng: Language;
  words: string;
  maxLength: number | undefined;
  onWords: (words: string) => void;
}) {
  const { t } = useTranslation(lng);
  const bounds = useAssistBounds();
  const [listening, setListening] = useState(false);
  if (!bounds?.dictates) return null;
  if (listening) {
    return (
      <DictationAct
        lng={lng}
        compact
        onWords={said => onWords(joinedInstruction(words, said, maxLength))}
        onEnd={() => setListening(false)}
      />
    );
  }
  const label = t('workbench.assist.voice.dictate');
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      className="h-8 w-8"
      aria-label={label}
      title={label}
      onClick={() => setListening(true)}
    >
      <Mic className="h-4 w-4" aria-hidden="true" />
    </Button>
  );
}

/**
 * What is on its way, or why nothing came: every dialog that asks shows one or the other. The
 * Retry stays, busy, from a failure through the run that follows it, in one place of one tree
 * (`useRefusalStays`): it keeps the keyboard until the proposal lands, then hands it on.
 */
export function WaitOrRefusal<T>({
  lng,
  state,
  onRetry,
}: {
  lng: Language;
  state: AssistState<T>;
  /** Asks again; left out where the dialog has its own way to. */
  onRetry?: () => void;
}) {
  const { t } = useTranslation(lng);
  const retryStays = useRefusalStays(state.status);
  if (state.status !== 'running' && state.status !== 'failed') return null;
  const running = state.status === 'running';
  return (
    <div className="space-y-2 text-sm">
      {running && (
        <div role="status" className="space-y-2" aria-busy="true">
          <span className="sr-only">{t('workbench.assist.writing.writing')}</span>
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-4/5" />
          <Skeleton className="h-4 w-2/3" />
        </div>
      )}
      {state.status === 'failed' && (
        <p role="alert" className="text-destructive">
          {state.refusal
            ? t(state.refusal.key, state.refusal.values ?? {})
            : t('workbench.assist.failed')}
        </p>
      )}
      {onRetry && retryStays && (
        <RetryButton size="sm" busy={running} onRetry={onRetry}>
          {t('workbench.states.retry')}
        </RetryButton>
      )}
    </div>
  );
}

/** What is on its way, what came back, or why nothing did. */
function Proposal({
  lng,
  call,
  withRetry,
}: {
  lng: Language;
  call: AssistCall<TextAnswer>;
  withRetry: boolean;
}) {
  const { state } = call;
  if (state.status !== 'done') {
    return (
      <WaitOrRefusal
        lng={lng}
        state={state}
        onRetry={withRetry ? () => void call.retry() : undefined}
      />
    );
  }
  const { text, subject, usage } = state.value;
  return (
    <div className="space-y-2">
      <div className="max-h-[50dvh] overflow-y-auto whitespace-pre-wrap break-words rounded-lg border bg-muted/30 p-3 text-sm">
        {subject && <p className="mb-2 font-semibold">{subject}</p>}
        {text}
      </div>
      {usage && <LLMUsageBadge usage={usage} />}
    </div>
  );
}

function UseButtons({
  lng,
  single,
  onUse,
}: {
  lng: Language;
  single: boolean;
  onUse: (use: WritingUse) => void;
}) {
  const { t } = useTranslation(lng);
  if (single) {
    return <Button onClick={() => onUse('replace')}>{t('workbench.assist.writing.use')}</Button>;
  }
  return (
    <>
      <Button variant="outline" onClick={() => onUse('add')}>
        {t('workbench.assist.writing.add')}
      </Button>
      <Button onClick={() => onUse('replace')}>{t('workbench.assist.writing.replace')}</Button>
    </>
  );
}
