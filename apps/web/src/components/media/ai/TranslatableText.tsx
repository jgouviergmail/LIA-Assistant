'use client';

/**
 * A synopsis or a description, and — when its source wrote it in another language than the
 * reader's — the offer to read it in theirs.
 *
 * The text is read on the server from the section's own doors, never sent from here, so a
 * click can only translate what the section holds — into the ACCOUNT's language, which is what
 * the offer compares and names (a page opened at another language's address is still read for
 * its account). Once translated, ONE button switches between the translation and the original:
 * the control the keyboard was on stays where it was, under another name. Without the
 * section's AI, the text is shown as it always was.
 */

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/hooks/useAuth';
import { MEDIA_AI_PATHS, useTranslateWork } from '@/hooks/useMediaAi';
import { Languages } from '@/lib/icons';
import { languageOf, type Language } from '@/i18n/settings';
import { languageName } from '@/lib/media/format';
import type { MediaWorkRef, TranslationResponse } from '@/types/media';
import { MediaAiCost } from './MediaAiCost';
import { MediaAiFailure } from './MediaAiFailure';

type Translate = ReturnType<typeof useTranslation>['t'];

interface TranslatableTextProps {
  text: string;
  /** ISO 639-1 code of the language the text is written in, when its source says it. */
  language: string | null;
  work: MediaWorkRef;
  /** Whether the section's AI is offered: without it, the text alone. */
  ai: boolean;
  /** What is said above the ORIGINAL (« the synopsis is in English »); the translation says its own. */
  originalNote?: string | null;
}

/** What the text shows now: the translation, or the original asked back. */
interface Shown {
  answer: TranslationResponse | null;
  original: boolean;
}

function translated({ answer, original }: Shown): boolean {
  return answer !== null && !original;
}

/** Text and language always describe the same version of the synopsis. */
function Synopsis({
  shown,
  target,
  language,
  text,
}: {
  shown: Shown;
  target: string;
  language: string | null;
  text: string;
}) {
  const translation = !shown.original ? shown.answer : null;
  return (
    <p
      className="whitespace-pre-line text-sm leading-relaxed"
      lang={translation ? target : (language ?? undefined)}
    >
      {translation ? translation.answer.text : text}
    </p>
  );
}

/** The one button's name: ask for the translation, then switch between the two. */
function buttonLabel(t: Translate, lang: Language, target: Language, shown: Shown): string {
  if (!shown.answer) return t('media.ai.translate.ask', { language: languageName(target, lang) });
  return shown.original
    ? t('media.ai.translate.show_translation')
    : t('media.ai.translate.show_original');
}

/** The line above the text: the translation says it is one, the original keeps its own note. */
function noteFor(
  t: Translate,
  lang: Language,
  shown: Shown,
  language: string | null,
  originalNote: string | null
): string | null {
  if (!translated(shown)) return originalNote;
  return language ? t('media.ai.translate.from', { language: languageName(language, lang) }) : null;
}

export function TranslatableText({
  text,
  language,
  work,
  ai,
  originalNote = null,
}: TranslatableTextProps) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const lang = languageOf(i18n.language);
  // What the server translates into: the account's language, two letters (`zh-CN` reads `zh`).
  const target = languageOf(user?.language ?? i18n.language);
  const translation = useTranslateWork(work);
  const [original, setOriginal] = useState(false);
  // Both are two-letter codes: TMDB's and the guide's ISO 639-1, the app's own (`zh` included).
  const foreign = ai && language !== null && language !== target;
  const shown: Shown = { answer: translation.data, original };
  const press = () => {
    if (shown.answer) {
      setOriginal(current => !current);
      return;
    }
    // A failure is said below the button; the mutation's own catch keeps it out of the console.
    void translation.mutate(MEDIA_AI_PATHS.translate, work).catch(() => undefined);
  };
  const note = noteFor(t, lang, shown, language, originalNote);
  return (
    <div className="space-y-2">
      {note ? <p className="text-xs text-muted-foreground">{note}</p> : null}
      <Synopsis shown={shown} target={target} language={language} text={text} />
      {foreign ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Button variant="outline" size="sm" isLoading={translation.loading} onClick={press}>
              <Languages className="h-4 w-4" aria-hidden="true" />
              {buttonLabel(t, lang, target, shown)}
            </Button>
            {shown.answer ? <MediaAiCost costed={shown.answer} /> : null}
          </div>
          {translation.error && !shown.answer ? (
            <MediaAiFailure
              error={translation.error}
              onRetry={press}
              retrying={translation.loading}
            />
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
