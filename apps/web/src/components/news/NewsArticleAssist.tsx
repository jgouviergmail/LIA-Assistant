'use client';

/**
 * LIA beside an article: three things a reader asks of a text (owner, 2026-12-01).
 *
 * - « In brief »: the facts and figures the article states, and nothing else;
 * - « Explain »: what it says in plain words, the context a public search of its title
 *   found around it, and what may follow;
 * - « Ask a question »: an answer drawn from this article alone — and said absent when the
 *   article does not hold it.
 *
 * Each is asked by a press, since each is paid once; an answer already written is kept and
 * listed under « Already asked »: reading it again costs nothing. The assistant reads the
 * prepared text only: until the article is shown in the reader's language, the three wait
 * and say why.
 */

import { useId, useRef, useState, type RefObject } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { FilterChip } from '@/components/ui/filter-chip';
import { Textarea } from '@/components/ui/textarea';
import { useAuth } from '@/hooks/useAuth';
import { useNewsAssistAct, useNewsAssistHistory } from '@/hooks/useNewsAssist';
import { usePressedButton } from '@/hooks/usePressedButton';
import type { Language } from '@/i18n/settings';
import { accountTimezone } from '@/lib/account-timezone';
import { formatDate } from '@/lib/format';
import { Lightbulb, ListChecks, MessageCircleQuestion, ShieldCheck, Sparkles } from '@/lib/icons';
import { newsErrorKey } from '@/lib/news/errors';
import type { NewsAssistAction, NewsAssistHistory, NewsContentRef } from '@/types/news';
import { NewsAssistOutcome } from './NewsAssistOutcome';
import type { NewsFactChain } from './NewsFactCheck';

interface NewsArticleAssistProps {
  reference: NewsContentRef;
  lng: Language;
  /** Whether the article's text is prepared in the reader's language. */
  ready: boolean;
  /** Whether a paid act may be asked now. */
  allowed: boolean;
  /** The longest question; unknown while the limits are unread. */
  questionLimit: number | undefined;
}

type Entry = NewsAssistHistory['items'][number];

/** What an earlier act is called in its list: its question, or the name of what it did. */
function entryLabel(entry: Entry, t: (key: string) => string): string {
  return entry.question ?? t(`news.ai.actions.${entry.action}`);
}

export function NewsArticleAssist({
  reference,
  lng,
  ready,
  allowed,
  questionLimit,
}: NewsArticleAssistProps) {
  const { t } = useTranslation();
  const heading = useId();
  const field = useId();
  const refs = [reference];
  const act = useNewsAssistAct(lng);
  const history = useNewsAssistHistory(refs, lng, true);
  const [asking, setAsking] = useState(false);
  const [question, setQuestion] = useState('');
  const input = useRef<HTMLTextAreaElement>(null);
  const enabled = ready && allowed && questionLimit !== undefined;
  const press = usePressedButton<'summarize' | 'explain' | 'claims'>(act.loading);
  // The list of claims asked for a check: its verdicts follow of themselves, once.
  const [checking, setChecking] = useState<string | null>(null);
  const ask = async (action: NewsAssistAction, words: string | null = null, claimsJob?: string) => {
    if (!enabled || act.loading) return;
    const result = await act.ask({
      action,
      refs,
      question: words,
      scope: 'body',
      ...(claimsJob ? { claims_job_id: claimsJob } : {}),
    });
    // A check that could not be asked leaves its claims on screen, with the press to ask it.
    if (action === 'claims') setChecking(result?.job.job_id ?? null);
    if (action === 'fact_check') setChecking(null);
    if (!result) return;
    if (action === 'question') {
      setQuestion('');
      setAsking(false);
    }
    void history.refetch().catch(() => {
      /* The list of earlier acts keeps what it holds; its own read says a failure. */
    });
  };
  const chain: NewsFactChain = {
    verifying: act.loading,
    auto: checking !== null && checking === act.asked?.id,
    allowed: enabled,
    onVerify: claimsJob => void ask('fact_check', null, claimsJob),
  };
  return (
    // A block of the article's own sheet (the page's ground inside the card), in the small
    // text a side panel reads in.
    <section
      aria-labelledby={heading}
      className="space-y-3 rounded-lg border bg-background p-3 text-sm sm:p-4"
    >
      <h2 id={heading} className="flex items-center gap-2 text-base font-semibold">
        <Sparkles className="size-5 shrink-0 text-primary" aria-hidden="true" />
        {t('news.ai.article_title')}
      </h2>
      <div role="group" aria-label={t('news.ai.article_title')} className="flex flex-wrap gap-2">
        {(
          [
            ['summarize', ListChecks, 'summarize'],
            ['explain', Lightbulb, 'explain'],
            // A check starts by listing the article's claims; its verdicts follow.
            ['claims', ShieldCheck, 'fact_check'],
          ] as const
        ).map(([action, icon, name]) => {
          // Only the pressed one spins; the other refuses meanwhile, focusable.
          const pressed = press(action, () => ask(action), !enabled);
          return (
            <FilterChip
              key={action}
              tone="suggestion"
              size="compact"
              icon={icon}
              label={t(`news.ai.actions.${name}`)}
              busy={pressed.isLoading}
              aria-disabled={pressed['aria-disabled']}
              onClick={pressed.onClick}
            />
          );
        })}
        <FilterChip
          tone="suggestion"
          size="compact"
          icon={MessageCircleQuestion}
          label={t('news.ai.actions.question')}
          active={asking}
          aria-expanded={asking}
          aria-controls={field}
          aria-disabled={!enabled || undefined}
          onToggle={() => {
            if (!enabled) return;
            setAsking(open => !open);
            if (!asking) requestAnimationFrame(() => input.current?.focus());
          }}
        />
      </div>
      <ActsNote ready={ready} allowed={allowed} />
      {asking && enabled ? (
        <QuestionForm
          id={field}
          input={input}
          question={question}
          onQuestion={setQuestion}
          limit={questionLimit}
          busy={act.loading}
          onAsk={words => void ask('question', words)}
        />
      ) : null}
      {act.storageFailed ? (
        <p role="alert" className="text-sm text-destructive">
          {t('news.reader.storage_failed')}
        </p>
      ) : null}
      {act.error ? (
        <p role="alert" className="text-sm text-destructive">
          {t(newsErrorKey(act.error))}
        </p>
      ) : null}
      {act.asked ? (
        <div className="border-t pt-3">
          {act.asked.intent.question ? (
            <p className="mb-2 text-sm font-medium">{act.asked.intent.question}</p>
          ) : null}
          <NewsAssistOutcome act={act} lng={lng} active allowed={enabled} chain={chain} />
        </div>
      ) : null}
      {history.data ? (
        <EarlierActs
          history={history.data}
          shownId={act.asked?.id}
          lng={lng}
          onShow={entry =>
            act.show({
              id: entry.job_id,
              intent: {
                action: entry.action,
                refs,
                question: entry.question,
                scope: entry.scope,
              },
            })
          }
        />
      ) : null}
    </section>
  );
}

/**
 * Under the three acts: what the first two do — an explanation searches the web for the
 * article's title, which a reader is told before pressing — or why they wait: the text is
 * not prepared yet, or no paid act may be asked now.
 */
function ActsNote({ ready, allowed }: { ready: boolean; allowed: boolean }) {
  const { t } = useTranslation();
  if (ready && allowed) {
    return (
      <div className="space-y-1 text-xs text-muted-foreground">
        <p>{t('news.ai.article_hint')}</p>
        <p>{t('news.fact.hint')}</p>
      </div>
    );
  }
  return (
    <p className="text-sm text-muted-foreground">
      {t(ready ? 'news.ai.disabled' : 'news.ai.prepare_first')}
    </p>
  );
}

/** The question's field, opened by its chip; an empty question is never sent. */
function QuestionForm({
  id,
  input,
  question,
  onQuestion,
  limit,
  busy,
  onAsk,
}: {
  id: string;
  input: RefObject<HTMLTextAreaElement | null>;
  question: string;
  onQuestion: (question: string) => void;
  limit: number | undefined;
  busy: boolean;
  onAsk: (words: string) => void;
}) {
  const { t } = useTranslation();
  const words = question.trim();
  return (
    <form
      id={id}
      className="space-y-3"
      onSubmit={event => {
        event.preventDefault();
        if (words) onAsk(words);
      }}
    >
      <Textarea
        ref={input}
        label={t('news.ai.question_label')}
        value={question}
        onChange={event => onQuestion(event.target.value)}
        maxLength={limit}
        rows={2}
      />
      <Button type="submit" size="sm" isLoading={busy} aria-disabled={!words || undefined}>
        {t('news.ai.question_send')}
      </Button>
    </form>
  );
}

/** The acts already asked of this article: reading one again costs nothing. */
function EarlierActs({
  history,
  shownId,
  lng,
  onShow,
}: {
  history: NewsAssistHistory;
  /** The act on screen, whose chip is pressed. */
  shownId: string | undefined;
  lng: Language;
  onShow: (entry: Entry) => void;
}) {
  const { t } = useTranslation();
  const { user } = useAuth();
  if (history.items.length === 0) return null;
  return (
    <div className="space-y-1.5 border-t pt-3">
      <p className="text-xs font-medium text-muted-foreground">
        {t('news.ai.history', { count: history.total ?? history.items.length })}
      </p>
      <ul className="flex flex-wrap gap-1.5">
        {history.items.map(entry => (
          <li key={entry.job_id} className="min-w-0">
            <FilterChip
              size="compact"
              active={shownId === entry.job_id}
              label={
                <span className="truncate">
                  {entryLabel(entry, t)}
                  <span className="font-normal text-muted-foreground">
                    {' · '}
                    {formatDate(entry.created_at, lng, {
                      dateStyle: 'short',
                      timeStyle: 'short',
                      timeZone: accountTimezone(user),
                    })}
                  </span>
                </span>
              }
              onToggle={() => onShow(entry)}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}
