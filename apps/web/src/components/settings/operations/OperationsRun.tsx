'use client';

/**
 * One run of the journal, opened (ADR-408).
 *
 * Its words are read only now — what was asked, what came back, every command
 * the CLI tried and why each refused one was refused. They are a host's words:
 * drawn as TEXT, character for character, never as markup.
 *
 * An open run offers the one decision an administrator may take on it: close
 * it when no pass ever will. The decision is confirmed first, and its outcome
 * is said for what it is — a run its host says is still going, or one a worker
 * still follows, is left open, and that is information, not a success.
 */

import { useRef, useState, type ReactNode } from 'react';
import { toast } from 'sonner';

import { FailedChecks } from '@/components/settings/operations/FailedChecks';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useConfirm } from '@/components/ui/use-confirm';
import { useOperationsActs, useOperationsRun } from '@/hooks/useAdminOperations';
import { useArrivalFocus } from '@/hooks/useArrivalFocus';
import type { TextTranslator } from '@/i18n/types';
import { isOpenRun, type RunDenied, type RunDetail } from '@/lib/operations';
import { commandOutcomeTone } from '@/lib/status-tone';

const KEYS = 'settings.admin.operations.journal';

/** The decisions that closed the run: said as a success. */
const CLOSED_IT = new Set(['closed', 'abandoned']);
/** The decisions that left the run open: information, and its button stays. */
const LEFT_OPEN = new Set(['running', 'followed']);

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-1.5">
      <h4 className="text-xs font-medium text-muted-foreground">{title}</h4>
      {children}
    </section>
  );
}

/** A host's words, exactly as written. */
function Verbatim({ children }: { children: string }) {
  return (
    <pre className="whitespace-pre-wrap rounded-lg border border-border bg-card p-3 font-mono text-xs [overflow-wrap:anywhere]">
      {children}
    </pre>
  );
}

function Denied({ entry, t }: { entry: RunDenied; t: TextTranslator }) {
  return (
    <li className="space-y-0.5">
      <p className="font-mono text-xs [overflow-wrap:anywhere]">{entry.command}</p>
      <p className="text-sm text-muted-foreground">
        {entry.approvable
          ? t(`${KEYS}.detail.approvable`)
          : (entry.reason ?? t(`${KEYS}.detail.refused_for_good`))}
      </p>
    </li>
  );
}

function Words({ run, t }: { run: RunDetail; t: TextTranslator }) {
  if (run.content_unreadable) {
    return <p className="text-sm text-warning">{t(`${KEYS}.detail.unreadable`)}</p>;
  }
  return (
    <>
      {!isOpenRun(run) && (
        <Block title={t(`${KEYS}.detail.report`)}>
          {run.report === '' ? (
            <p className="text-sm text-muted-foreground">{t(`${KEYS}.detail.no_report`)}</p>
          ) : (
            <Verbatim>{run.report}</Verbatim>
          )}
        </Block>
      )}
      {/* A self-test's own measurement: the rules that did not hold, if any. */}
      {run.selftest_checks !== null && <FailedChecks checks={run.selftest_checks} t={t} />}
      {run.commands.length > 0 && (
        <Block title={t(`${KEYS}.detail.commands`)}>
          <ul className="space-y-2">
            {run.commands.map((entry, index) => (
              // A command may be typed twice in one run: its place is what tells them apart.
              <li key={`${index}:${entry.command}`} className="space-y-0.5">
                <div className="flex flex-wrap items-start gap-2">
                  <p className="min-w-0 flex-1 font-mono text-xs [overflow-wrap:anywhere]">
                    {entry.command}
                  </p>
                  <Badge variant={commandOutcomeTone(entry.outcome)} size="sm">
                    {t(`${KEYS}.detail.outcome.${entry.outcome}`, { defaultValue: entry.outcome })}
                  </Badge>
                </div>
                {entry.description !== '' && (
                  <p className="text-xs text-muted-foreground">{entry.description}</p>
                )}
              </li>
            ))}
          </ul>
        </Block>
      )}
      {run.denied.length > 0 && (
        <Block title={t(`${KEYS}.detail.denied`)}>
          <ul className="space-y-2">
            {run.denied.map((entry, index) => (
              <Denied key={`${index}:${entry.command}`} entry={entry} t={t} />
            ))}
          </ul>
        </Block>
      )}
      {run.refused_tools.length > 0 && (
        <p className="text-xs text-muted-foreground">
          {t(`${KEYS}.detail.refused_tools`, { tools: run.refused_tools.join(', ') })}
        </p>
      )}
      {run.stderr_tail !== '' && (
        <Disclosure title={t(`${KEYS}.detail.stderr`)}>
          <Verbatim>{run.stderr_tail}</Verbatim>
        </Disclosure>
      )}
    </>
  );
}

/**
 * What an administrator's decision came to, said where the button that took it
 * stood. That button left with the run's open state while it held the keyboard:
 * its outcome takes it, and stays readable after the toast is gone.
 */
function DecisionSaid({ children }: { children: string }) {
  const said = useRef<HTMLParagraphElement>(null);
  useArrivalFocus(said, true);
  return (
    <p ref={said} tabIndex={-1} role="status" className="text-sm text-muted-foreground">
      {children}
    </p>
  );
}

/** What the run ran on, for whoever resumes or reports it. */
function Provenance({ run, t }: { run: RunDetail; t: TextTranslator }) {
  const facts = [
    run.model !== null ? t(`${KEYS}.detail.model`, { model: run.model }) : null,
    run.cli_version !== null ? t(`${KEYS}.detail.cli`, { version: run.cli_version }) : null,
    run.session_id !== null ? t(`${KEYS}.detail.session`, { id: run.session_id }) : null,
  ].filter((fact): fact is string => fact !== null);
  if (facts.length === 0) return null;
  return (
    <p className="text-xs text-muted-foreground [overflow-wrap:anywhere]">{facts.join(' · ')}</p>
  );
}

export function OperationsRun({
  id,
  t,
  onClosed,
}: {
  id: string;
  t: TextTranslator;
  /** A decision was taken on this run: whoever lists the runs reads them again. */
  onClosed: () => void;
}) {
  const query = useOperationsRun(id);
  const { closeRun } = useOperationsActs();
  const { confirm, confirmDialog } = useConfirm();
  const [closing, setClosing] = useState(false);
  // The outcome of a decision that closed this run, once taken from this screen.
  const [decided, setDecided] = useState<string | null>(null);
  const run = query.data;

  const close = async () => {
    if (closing) return;
    const agreed = await confirm({
      title: t(`${KEYS}.close.title`),
      description: t(`${KEYS}.close.description`),
      confirmLabel: t(`${KEYS}.close.action`),
    });
    if (!agreed) return;
    setClosing(true);
    const answer = await closeRun(id);
    setClosing(false);
    if (answer === null) {
      toast.error(t(`${KEYS}.close.failed`));
      return;
    }
    const said = t(`${KEYS}.close.outcome.${answer.outcome}`, { defaultValue: answer.outcome });
    if (CLOSED_IT.has(answer.outcome)) toast.success(said);
    else toast.info(said);
    // The run is closed now — by this decision, or by a pass that came first: its button
    // leaves, and what was said takes its place. A run left open keeps its button.
    if (!LEFT_OPEN.has(answer.outcome)) setDecided(said);
    await query.refetch();
    onClosed();
  };

  if (run === undefined && query.error) {
    return (
      <div className="space-y-2">
        <p className="text-sm text-muted-foreground">{t(`${KEYS}.detail.load_error`)}</p>
        <RetryButton size="sm" busy={query.refreshing} onRetry={() => void query.refetch()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  }
  if (run === undefined) {
    return <Skeleton className="h-20 w-full rounded-lg" label={t(`${KEYS}.detail.loading`)} />;
  }
  return (
    // The fold that holds this run pads its own bottom: none is added here.
    <div className="space-y-3" aria-busy={query.refreshing || undefined}>
      {run.task !== '' && (
        <Block title={t(`${KEYS}.detail.task`)}>
          <p className="whitespace-pre-wrap text-sm [overflow-wrap:anywhere]">{run.task}</p>
        </Block>
      )}
      <Words run={run} t={t} />
      <Provenance run={run} t={t} />
      {isOpenRun(run) ? (
        <div className="space-y-1.5">
          <p className="text-xs text-muted-foreground">{t(`${KEYS}.close.hint`)}</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            isLoading={closing}
            onClick={() => void close()}
          >
            {t(`${KEYS}.close.action`)}
          </Button>
        </div>
      ) : (
        decided !== null && <DecisionSaid>{decided}</DecisionSaid>
      )}
      {confirmDialog}
    </div>
  );
}
