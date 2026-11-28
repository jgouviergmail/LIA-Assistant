'use client';
import { Languages } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { QuarterLanguageChoice } from './useQuarterSpeech';
import { WorldWidgetButton } from './WorldWidgetButton';

/**
 * Which of the person's languages the quarter speaks (its signs, its people's names and
 * greetings). Actions offers it throughout the World when the person has several practice
 * languages. The language workspace shares the same choice.
 */
export function WorldQuarterLanguage({
  lng,
  choice,
}: {
  lng: Language;
  choice: QuarterLanguageChoice;
}) {
  const { t } = useTranslation(lng);
  const title = t('world.quarter_language.title');
  return (
    <Dialog modal={false}>
      <DialogTrigger asChild>
        <WorldWidgetButton icon={Languages} label={title} />
      </DialogTrigger>
      <DialogContent className="max-w-xs gap-3 p-4" data-world-quarter-language>
        <DialogHeader className="pr-6 text-left">
          <DialogTitle className="flex items-center gap-2 text-base">
            <Languages className="size-4 text-primary" aria-hidden="true" />
            {title}
          </DialogTitle>
          <DialogDescription className="text-xs leading-relaxed">
            {t('world.quarter_language.description')}
          </DialogDescription>
        </DialogHeader>
        <div role="group" aria-label={title} className="grid gap-2">
          {choice.languages.map(language => {
            const current = language === choice.language;
            return (
              <Button
                key={language}
                variant={current ? 'default' : 'outline'}
                className="min-h-11 w-full justify-start"
                aria-pressed={current}
                onClick={() => {
                  // The language it already speaks is no change: nothing is asked again.
                  if (!current) choice.choose(language);
                }}
              >
                {t('languageQuarter.names.' + language)}
              </Button>
            );
          })}
        </div>
      </DialogContent>
    </Dialog>
  );
}
