'use client';

/**
 * What the checks of a translation could not vouch for, said right after the block concerned.
 *
 * A figure in doubt shows the publisher's own words under the translation, never in its
 * place: the reader compares. Words left in another language (a quotation the article kept,
 * or a part nobody translated) are named by their language. A note concerns the one block it
 * follows, never the whole article.
 */

import { useTranslation } from 'react-i18next';
import { InfoBox } from '@/components/ui/info-box';
import { getIntlLocale, type Language } from '@/i18n/settings';
import { Languages, TriangleAlert } from '@/lib/icons';
import { languageName } from '@/lib/language-name';
import type { NewsBlockMark } from '@/types/news';

/** The marks of one shown block, in the order the server gave them. */
export function marksOf(marks: NewsBlockMark[] | undefined, blockId: string): NewsBlockMark[] {
  return (marks ?? []).filter(mark => mark.block_id === blockId);
}

/** The language a block was left in, to declare on the block itself; none when translated. */
export function leftIn(marks: NewsBlockMark[]): string | undefined {
  return marks.find(mark => mark.kind === 'language')?.language;
}

export function NewsBlockNotes({
  marks,
  lng,
  sourceLanguage,
}: {
  marks: NewsBlockMark[];
  lng: Language;
  /** The publisher's declared language, for the words quoted from the source. */
  sourceLanguage: string | null;
}) {
  const { t } = useTranslation();
  return marks.map(mark =>
    mark.kind === 'figures' ? (
      <InfoBox key={mark.kind} variant="warning" role="note" className="space-y-1.5 text-sm">
        <p className="flex items-start gap-2">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
          {/* Beside its icon a sentence keeps the width of its longest word unless told not to. */}
          <span className="min-w-0 break-words">{t('news.reader.marks.figures')}</span>
        </p>
        <p
          lang={sourceLanguage ?? undefined}
          className="whitespace-pre-wrap break-words text-muted-foreground [overflow-wrap:anywhere]"
        >
          {mark.original}
        </p>
      </InfoBox>
    ) : (
      <p
        key={mark.kind}
        role="note"
        className="flex items-start gap-2 text-sm text-muted-foreground"
      >
        <Languages className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span className="min-w-0 break-words">
          {t('news.reader.marks.language', {
            language: languageName(mark.language, getIntlLocale(lng)),
          })}
        </span>
      </p>
    )
  );
}
