'use client';

/**
 * What the guide answers to a search, the best chapter first.
 *
 * Each one shows the sentence that answers and where it stands: the list alone is
 * often enough, and the link leads to that place. What was typed is marked, and so are
 * the words the guide uses instead (`lib/user-guide/search.ts`).
 */

import { EmptyState } from '@/components/ui/empty-state';
import { MarkedRanges } from '@/components/ui/marked-text';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Search } from '@/lib/icons';
import { guideChapterHref } from '@/lib/user-guide/links';
import { soughtRanges, type GuideFinding } from '@/lib/user-guide/search';
import { typeset } from '@/lib/user-guide/typography';

import { GuideChapterLink } from './GuideChapterLink';

export interface GuideSearchResultsProps {
  lng: Language;
  /** What is typed, as it is typed. */
  query: string;
  found: readonly GuideFinding[];
  onClear: () => void;
  /** As the reader leaves for an answer. */
  onOpen: () => void;
}

export function GuideSearchResults({
  lng,
  query,
  found,
  onClear,
  onOpen,
}: GuideSearchResultsProps) {
  const { t } = useTranslation(lng);
  if (found.length === 0) {
    return (
      <EmptyState
        variant="page"
        reason="no-match"
        icon={Search}
        title={t('user_guide.search.none', { query: query.trim() })}
        description={t('user_guide.search.none_hint')}
        action={{ label: t('user_guide.search.clear'), onClick: onClear }}
      />
    );
  }
  return (
    <ol className="space-y-3">
      {found.map(({ chapter, answer, sought }) => {
        const marked = (text: string) => (
          <MarkedRanges text={text} ranges={soughtRanges(text, sought)} />
        );
        const page = guideChapterHref(lng, chapter.id);
        return (
          <li key={chapter.id}>
            <GuideChapterLink
              chapter={chapter.id}
              href={answer ? `${page}#${answer.rubric}` : page}
              title={marked(chapter.title)}
              onClick={onOpen}
            >
              {answer ? (
                <>
                  <span className="block font-medium text-foreground/90">
                    {t(`user_guide.chapter.${answer.rubric}`)}
                    {answer.title !== null && <> › {marked(answer.title)}</>}
                  </span>
                  {marked(
                    answer.said
                      ? t('user_guide.search.said', { sentence: typeset(lng, answer.text) })
                      : answer.text
                  )}
                </>
              ) : (
                marked(chapter.promise)
              )}
            </GuideChapterLink>
          </li>
        );
      })}
    </ol>
  );
}
