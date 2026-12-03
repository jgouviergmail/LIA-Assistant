'use client';

import { useTranslation } from 'react-i18next';
import type { Language } from '@/i18n/settings';
import { sameLanguage } from '@/lib/language-match';
import type { NewsLocaleView } from '@/types/news';

/** Only text children enter React. Publisher/model HTML is never interpreted. */
export function NewsBlocks({ view, lng }: { view: NewsLocaleView; lng: Language }) {
  const { t } = useTranslation();
  if (!view.language || !sameLanguage(view.language, lng)) {
    return <p role="status">{t('news.feed.language_pending')}</p>;
  }
  return (
    <div className="space-y-5 break-words text-base leading-relaxed [overflow-wrap:anywhere]">
      {view.blocks.map(block => {
        switch (block.kind) {
          case 'heading':
            return (
              <h2
                key={block.id}
                id={`news-block-${block.id}`}
                className="pt-4 text-xl font-semibold"
              >
                {block.text}
              </h2>
            );
          case 'quote':
            return (
              <blockquote
                key={block.id}
                id={`news-block-${block.id}`}
                className="border-l-2 border-primary/40 pl-4 text-muted-foreground"
              >
                {block.text}
              </blockquote>
            );
          case 'list_item':
            return (
              <ul key={block.id} className="list-disc pl-6">
                <li id={`news-block-${block.id}`}>{block.text}</li>
              </ul>
            );
          case 'caption':
            return (
              <p
                key={block.id}
                id={`news-block-${block.id}`}
                className="text-sm text-muted-foreground"
              >
                {block.text}
              </p>
            );
          case 'paragraph':
            return (
              <p key={block.id} id={`news-block-${block.id}`} className="whitespace-pre-wrap">
                {block.text}
              </p>
            );
        }
      })}
    </div>
  );
}
