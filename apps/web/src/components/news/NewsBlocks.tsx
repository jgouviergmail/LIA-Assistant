'use client';

import { useTranslation } from 'react-i18next';
import type { Language } from '@/i18n/settings';
import { sameLanguage } from '@/lib/language-match';
import type { NewsBlock, NewsLocaleView } from '@/types/news';
import { leftIn, marksOf, NewsBlockNotes } from './NewsBlockNotes';

/** One block as its kind draws it; `lang` declares words left in another language. */
function Block({ block, lang }: { block: NewsBlock; lang?: string }) {
  const id = `news-block-${block.id}`;
  switch (block.kind) {
    case 'heading':
      return (
        <h2 id={id} lang={lang} className="pt-4 text-xl font-semibold">
          {block.text}
        </h2>
      );
    case 'quote':
      return (
        <blockquote
          id={id}
          lang={lang}
          className="border-l-2 border-primary/40 pl-4 text-muted-foreground"
        >
          {block.text}
        </blockquote>
      );
    case 'list_item':
      return (
        <ul className="list-disc pl-6">
          <li id={id} lang={lang}>
            {block.text}
          </li>
        </ul>
      );
    case 'caption':
      return (
        <p id={id} lang={lang} className="text-sm text-muted-foreground">
          {block.text}
        </p>
      );
    case 'paragraph':
      return (
        <p id={id} lang={lang} className="whitespace-pre-wrap">
          {block.text}
        </p>
      );
  }
}

/**
 * Only text children enter React. Publisher/model HTML is never interpreted.
 *
 * A block the translation's checks could not vouch for is followed by what they found
 * (`NewsBlockNotes`); the translation stays what is shown.
 */
export function NewsBlocks({
  view,
  lng,
  sourceLanguage,
}: {
  view: NewsLocaleView;
  lng: Language;
  /** The publisher's declared language, for the source words a note quotes. */
  sourceLanguage: string | null;
}) {
  const { t } = useTranslation();
  if (!view.language || !sameLanguage(view.language, lng)) {
    return <p role="status">{t('news.feed.language_pending')}</p>;
  }
  return (
    <div className="space-y-5 break-words text-base leading-relaxed [overflow-wrap:anywhere]">
      {view.blocks.map(block => {
        const marks = marksOf(view.marks, block.id);
        if (marks.length === 0) return <Block key={block.id} block={block} />;
        return (
          <div key={block.id} className="space-y-2">
            <Block block={block} lang={leftIn(marks)} />
            <NewsBlockNotes marks={marks} lng={lng} sourceLanguage={sourceLanguage} />
          </div>
        );
      })}
    </div>
  );
}
