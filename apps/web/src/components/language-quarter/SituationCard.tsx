'use client';

import type { ReactNode } from 'react';
import {
  BookOpenText,
  Flag,
  Landmark,
  MessageCircle,
  UserRound,
  Volume2,
  type LucideIcon,
} from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { ImmersionProfile, SituationCardView } from '@/types/language';

/** The heading level of the card's rubriques: one below the heading the card sits under. */
type RubriqueLevel = 3 | 4;

function Rubrique({
  icon: Icon,
  title,
  level,
  children,
}: {
  icon: LucideIcon;
  title: string;
  level: RubriqueLevel;
  children: ReactNode;
}) {
  const Heading = level === 3 ? 'h3' : 'h4';
  return (
    <section className="min-w-0 space-y-2 border-t pt-4 first:border-t-0 first:pt-0">
      <Heading className="flex items-center gap-2 text-sm font-semibold">
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {title}
      </Heading>
      {children}
    </section>
  );
}

/**
 * The pre-task the learner reads before the conversation: who the partner is, the scene, the
 * objectives in the order the exchange meets them, the words it will need and a few customs.
 * The partner's private brief never reaches this screen.
 */
export function SituationCard({
  card,
  profile,
  lng,
  speak,
  level,
  compact = false,
}: {
  card: SituationCardView;
  profile: ImmersionProfile;
  lng: Language;
  speak: ((text: string) => void) | null;
  level: RubriqueLevel;
  /** Beside the conversation: the objectives and the words alone. */
  compact?: boolean;
}) {
  const { t } = useTranslation(lng);
  const explained = profile.explanation;
  return (
    <div className="space-y-4">
      {!compact && (
        <Rubrique level={level} icon={UserRound} title={t('languageQuarter.card.partner')}>
          <p>
            <span className="font-medium">{card.partner_name}</span>
            <span lang={explained} className="text-muted-foreground">
              {' '}
              — {card.partner_role}
            </span>
          </p>
          <p lang={explained} className="text-sm leading-relaxed">
            {card.setting}
          </p>
        </Rubrique>
      )}
      <Rubrique level={level} icon={Flag} title={t('languageQuarter.card.objectives')}>
        <ol lang={explained} className="list-decimal space-y-1 ps-5 text-sm">
          {card.objectives.map(objective => (
            <li key={objective}>{objective}</li>
          ))}
        </ol>
      </Rubrique>
      <Rubrique level={level} icon={BookOpenText} title={t('languageQuarter.card.vocabulary')}>
        <ul className="divide-y rounded-lg border bg-background">
          {card.vocabulary.map(item => (
            <li key={item.term} className="flex items-center gap-2 px-3 py-2 text-sm">
              <span className="min-w-0 flex-1">
                <span lang={profile.language} className="font-medium">
                  {item.term}
                </span>
                <span lang={explained} className="text-muted-foreground">
                  {' '}
                  — {item.gloss}
                </span>
              </span>
              {speak && (
                <Button
                  variant="ghost"
                  size="icon"
                  className="shrink-0"
                  aria-label={t('languageQuarter.card.listen', { text: item.term })}
                  title={t('languageQuarter.card.listen', { text: item.term })}
                  onClick={() => speak(item.term)}
                >
                  <Volume2 className="size-4" aria-hidden="true" />
                </Button>
              )}
            </li>
          ))}
        </ul>
      </Rubrique>
      {!compact && (
        <Rubrique level={level} icon={Landmark} title={t('languageQuarter.card.culture')}>
          <ul lang={explained} className="list-disc space-y-1 ps-5 text-sm">
            {card.culture.map(note => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </Rubrique>
      )}
      {!compact && card.starter && (
        <Rubrique level={level} icon={MessageCircle} title={t('languageQuarter.card.starter')}>
          <p lang={profile.language} className="text-sm italic">
            {card.starter}
          </p>
        </Rubrique>
      )}
    </div>
  );
}
