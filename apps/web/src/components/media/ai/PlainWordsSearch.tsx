'use client';

/**
 * A search typed in the person's own words, read as the tab's OWN filters.
 *
 * LIA names values of the page's vocabulary — a view, a day, genres, moments, channels, title
 * words; a view, genres and an origin on the cinema — and the panel applies them as its filters, shown
 * and editable in their usual places, then reads as it always does. What the words asked for
 * and the page has no filter for is counted, never echoed; words naming no filter at all change
 * nothing. Its cost is said under it, for the last search alone.
 */

import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { MEDIA_AI_PATHS, useMediaSearch } from '@/hooks/useMediaAi';
import { Sparkles } from '@/lib/icons';
import { MEDIA_AI_SEARCH_MAX_CHARS, type MediaSearchTab, type SearchAnswer } from '@/types/media';
import { MediaAiCost } from './MediaAiCost';
import { MediaAiFailure } from './MediaAiFailure';

interface PlainWordsSearchProps {
  tab: MediaSearchTab;
  /** The filters the words named, for the panel to apply. */
  onAnswer: (answer: SearchAnswer) => void;
}

/** Whether an answer named any filter of its tab at all. */
export function namesAFilter(answer: SearchAnswer): boolean {
  if (answer.tab === 'cinema') {
    const cinema = answer.cinema;
    return Boolean(
      cinema && (cinema.view !== null || cinema.genres.length > 0 || cinema.origin !== null)
    );
  }
  const tv = answer.tv;
  return Boolean(
    tv &&
    (tv.view !== null ||
      tv.day !== null ||
      tv.genres.length > 0 ||
      tv.slices.length > 0 ||
      tv.channels.length > 0 ||
      tv.search !== null)
  );
}

export function PlainWordsSearch({ tab, onAnswer }: PlainWordsSearchProps) {
  const { t } = useTranslation();
  const search = useMediaSearch();
  const [text, setText] = useState('');
  const words = text.trim();
  const ask = async () => {
    if (!words || search.loading) return;
    // What is said below the field is the LAST search's: the previous one's words go first.
    search.reset();
    try {
      const response = await search.mutate(MEDIA_AI_PATHS.search, { text: words, tab });
      // Words that named nothing change nothing: the person's filters stay as they were.
      if (response && namesAFilter(response.answer)) onAnswer(response.answer);
    } catch {
      // Said below the field (`search.error`).
    }
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void ask();
  };
  const said = search.data;
  return (
    <div className="space-y-2">
      <form
        role="search"
        aria-label={t('media.ai.search.label')}
        onSubmit={submit}
        className="flex flex-col gap-2 sm:flex-row sm:items-end"
      >
        <div className="min-w-0 flex-1">
          <Input
            label={t('media.ai.search.label')}
            value={text}
            maxLength={MEDIA_AI_SEARCH_MAX_CHARS}
            placeholder={t(`media.ai.search.placeholder_${tab}`)}
            onChange={event => setText(event.target.value)}
          />
        </div>
        <Button type="submit" isLoading={search.loading} aria-disabled={!words || undefined}>
          <Sparkles className="h-4 w-4" aria-hidden="true" />
          {t('media.ai.search.submit')}
        </Button>
      </form>
      {said ? (
        <div role="status" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <span>
            {namesAFilter(said.answer)
              ? t('media.ai.search.applied')
              : t('media.ai.search.nothing')}
          </span>
          {said.answer.unmatched > 0 ? (
            <span className="text-muted-foreground">
              {t('media.ai.search.unmatched', { count: said.answer.unmatched })}
            </span>
          ) : null}
          <MediaAiCost costed={said} />
        </div>
      ) : null}
      {search.error ? (
        <MediaAiFailure error={search.error} onRetry={() => void ask()} retrying={search.loading} />
      ) : null}
    </div>
  );
}
