'use client';

/**
 * What each page is for, in the guide's own sentences, ready to read.
 *
 * The guide holds one sentence per page of the header (`data/user-guide/text`,
 * part `pages`). The plan of the tour reads them through the guide's own door
 * for the browser (`lib/user-guide/page-sentences.ts`), in the language being
 * read, and resolves them like any text of the guide: a sentence that names a
 * page by reference reads with the label the application gives that page today.
 *
 * Until the sentences are there, and if their file never comes, the answer is
 * null: a page then keeps its name, which the application always has.
 */
import { useEffect, useState } from 'react';

import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { logger } from '@/lib/logger';
import { loadPageSentences, type PageSentences } from '@/lib/user-guide/page-sentences';
import {
  guidePlainText,
  resolveGuideText,
  type GuidePageName,
  type GuideTranslate,
} from '@/lib/user-guide/references';
import { typeset } from '@/lib/user-guide/typography';

import { polish } from '../tour-text';

/**
 * @param sentences - The sentences as the guide's file holds them.
 * @param lng - The language being read.
 * @param t - Resolves an i18n key in that language.
 * @returns The sentences as plain words, set for the page as the guide sets its own (the
 *   typography first, then the references: `lib/user-guide/view.ts`), then as the tour sets
 *   every sentence (`polish`). One whose reference names nothing the application has is left
 *   out, rather than shown with its reference unresolved.
 */
export function readablePages(
  sentences: PageSentences,
  lng: Language,
  t: GuideTranslate
): PageSentences {
  const readable: Partial<Record<GuidePageName, string>> = {};
  for (const [name, sentence] of Object.entries(sentences) as [GuidePageName, string][]) {
    try {
      readable[name] = polish(lng, guidePlainText(resolveGuideText(typeset(lng, sentence), t)));
    } catch {
      // The guide's own guard refuses such a sentence at build time; here the page keeps its name.
      logger.warn('tour_page_sentence_unreadable', { component: 'PlanStep', page: name });
    }
  }
  return readable;
}

/**
 * @param lng - The language being read.
 * @returns The sentence of each page, or null while they are not there.
 */
export function usePlanPages(lng: Language): PageSentences | null {
  const { t } = useTranslation(lng);
  const [pages, setPages] = useState<{ lng: Language; sentences: PageSentences } | null>(null);
  useEffect(() => {
    let current = true;
    loadPageSentences(lng).then(
      sentences => {
        if (current) setPages({ lng, sentences: readablePages(sentences, lng, key => t(key)) });
      },
      () => {
        // The file did not come (the network, a deployment in between): the plan stands
        // without its sentences, and says so to whoever reads the logs.
        logger.warn('tour_page_sentences_unavailable', { component: 'PlanStep', language: lng });
      }
    );
    return () => {
      current = false;
    };
  }, [lng, t]);
  // The sentences of another language are not this one's.
  return pages?.lng === lng ? pages.sentences : null;
}
