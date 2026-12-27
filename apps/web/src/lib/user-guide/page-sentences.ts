/**
 * What each page of the header is for, read in the BROWSER, for one language.
 *
 * The guide's own pages are drawn on the server, which holds the six files of
 * its words (`texts.ts`). A client component that needs the sentence of a page
 * (the guided tour's plan, `components/onboarding/steps/plan-pages.ts`) reads it
 * here: the same sentence, from the same file, so that what a page is for is
 * written once.
 *
 * One loader per language, each a LITERAL import: the browser downloads the
 * file of the language being read and never the five others, and a language
 * added to the application without its loader does not compile. (A path built
 * from a variable would hand the six files to the bundler's context module.)
 *
 * The sentences come as the files hold them: a caller resolves their references
 * like any text of the guide (`resolveGuideText`, `references.ts`).
 */
import type { Language } from '@/i18n/settings';

import type { GuidePageName } from './references';

/** The sentence of each page, by the name the texts give it (`guidePageName`). */
export type PageSentences = Readonly<Partial<Record<GuidePageName, string>>>;

interface GuideFile {
  default: { pages: PageSentences };
}

const FILES: Readonly<Record<Language, () => Promise<GuideFile>>> = {
  fr: () => import('@/data/user-guide/text/fr.json'),
  en: () => import('@/data/user-guide/text/en.json'),
  es: () => import('@/data/user-guide/text/es.json'),
  de: () => import('@/data/user-guide/text/de.json'),
  it: () => import('@/data/user-guide/text/it.json'),
  zh: () => import('@/data/user-guide/text/zh.json'),
};

/**
 * @param lng - The language being read.
 * @returns The sentence of each page in that language, references unresolved.
 * @throws When the file of that language cannot be fetched (the caller decides what a page
 *   shows without its sentence).
 */
export async function loadPageSentences(lng: Language): Promise<PageSentences> {
  const file = await FILES[lng]();
  return file.default.pages;
}
