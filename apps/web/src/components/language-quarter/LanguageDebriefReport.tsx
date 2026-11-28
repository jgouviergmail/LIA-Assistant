'use client';

import type { ReactNode } from 'react';
import {
  ArrowRight,
  BookMarked,
  BookOpenText,
  Flag,
  Footprints,
  Gauge,
  Landmark,
  PenLine,
  Repeat,
  Sparkles,
  ThumbsUp,
  Volume2,
  type LucideIcon,
} from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { debriefVerdictTone } from '@/lib/status-tone';
import type { DebriefRecord, ImmersionProfile, SituationCardView } from '@/types/language';

/** The heading level of the report's rubriques: one below the heading the report sits under. */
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
    <section className="min-w-0 space-y-3 border-t pt-4">
      <Heading className="flex items-center gap-2 font-semibold">
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {title}
      </Heading>
      {children}
    </section>
  );
}

function Listen({
  text,
  speak,
  lng,
}: {
  text: string;
  speak: ((text: string) => void) | null;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  if (!speak) return null;
  return (
    <Button
      variant="ghost"
      size="icon"
      className="shrink-0"
      aria-label={t('languageQuarter.card.listen', { text })}
      title={t('languageQuarter.card.listen', { text })}
      onClick={() => speak(text)}
    >
      <Volume2 className="size-4" aria-hidden="true" />
    </Button>
  );
}

/**
 * One debrief, as a teacher writes it: what got through, what to fix (quoted, corrected,
 * explained, categorised), how to say it one step better, the words kept in the notebook, the
 * session's grammar point, a custom, the reviewed words brought back, and what to do next.
 */
export function LanguageDebriefReport({
  record,
  profile,
  card,
  lng,
  speak,
  level,
}: {
  record: DebriefRecord;
  profile: ImmersionProfile;
  card: SituationCardView | null;
  lng: Language;
  speak: ((text: string) => void) | null;
  level: RubriqueLevel;
}) {
  const { t } = useTranslation(lng);
  const { debrief } = record;
  const target = profile.language;
  const explained = profile.explanation;
  const terms = new Map(profile.review_targets.map(item => [item.entry_id, item.term]));
  return (
    <article className="space-y-4">
      <p lang={explained} className="leading-relaxed">
        {debrief.summary}
      </p>
      {record.omitted_turns ? (
        <p className="text-xs text-muted-foreground">
          {t('theatre.window.review', { count: record.omitted_turns })}
        </p>
      ) : null}
      <InfoBox role="note" className="flex items-start gap-2 bg-card text-sm">
        <Gauge className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
        <span>{t(`languageQuarter.debrief.challenge.${debrief.challenge}`)}</span>
      </InfoBox>
      {card && debrief.objectives.length > 0 && (
        <Rubrique level={level} icon={Flag} title={t('languageQuarter.debrief.objectives')}>
          <ol className="space-y-3">
            {debrief.objectives.map(item => (
              <li key={item.index} className="space-y-1 text-sm">
                <p className="flex flex-wrap items-start gap-2">
                  <Badge variant={debriefVerdictTone(item.verdict)}>
                    {t(`languageQuarter.debrief.verdicts.${item.verdict}`)}
                  </Badge>
                  <span lang={explained} className="min-w-0 flex-1">
                    {card.objectives[item.index]}
                  </span>
                </p>
                {item.quote && (
                  <blockquote lang={target} className="border-s-2 ps-3 italic">
                    {item.quote}
                  </blockquote>
                )}
                {item.comment && (
                  <p lang={explained} className="text-muted-foreground">
                    {item.comment}
                  </p>
                )}
              </li>
            ))}
          </ol>
        </Rubrique>
      )}
      {debrief.strengths.length > 0 && (
        <Rubrique level={level} icon={ThumbsUp} title={t('languageQuarter.debrief.strengths')}>
          <ul className="space-y-3">
            {debrief.strengths.map(item => (
              <li key={`${item.evidence_id}-${item.quote}`} className="space-y-1 text-sm">
                <blockquote lang={target} className="border-s-2 border-success/50 ps-3 italic">
                  {item.quote}
                </blockquote>
                <p lang={explained} className="text-muted-foreground">
                  {item.comment}
                </p>
              </li>
            ))}
          </ul>
        </Rubrique>
      )}
      {debrief.corrections.length > 0 && (
        <Rubrique level={level} icon={PenLine} title={t('languageQuarter.debrief.corrections')}>
          <ul className="space-y-3">
            {debrief.corrections.map(item => (
              <li
                key={`${item.evidence_id}-${item.quote}`}
                className="space-y-2 rounded-lg border bg-background p-3 text-sm"
              >
                <p className="flex flex-wrap items-center gap-2">
                  <Badge variant="info">
                    {t(`languageQuarter.debrief.categories.${item.category}`)}
                  </Badge>
                  {item.severity === 'blocking' && (
                    <Badge variant="warning">{t('languageQuarter.debrief.blocking')}</Badge>
                  )}
                </p>
                <p className="flex flex-wrap items-center gap-x-2">
                  <span lang={target} className="line-through decoration-warning/70">
                    {item.quote}
                  </span>
                  <ArrowRight
                    className="size-4 shrink-0 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <span lang={target} className="font-medium">
                    {item.corrected}
                  </span>
                  <Listen text={item.corrected} speak={speak} lng={lng} />
                </p>
                <p lang={explained} className="text-muted-foreground">
                  {item.explanation}
                </p>
              </li>
            ))}
          </ul>
        </Rubrique>
      )}
      {debrief.upgrades.length > 0 && (
        <Rubrique level={level} icon={Sparkles} title={t('languageQuarter.debrief.upgrades')}>
          <ul className="space-y-3">
            {debrief.upgrades.map(item => (
              <li key={`${item.evidence_id}-${item.quote}`} className="space-y-1 text-sm">
                <p className="flex flex-wrap items-center gap-x-2">
                  <span lang={target} className="text-muted-foreground">
                    {item.quote}
                  </span>
                  <ArrowRight
                    className="size-4 shrink-0 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <span lang={target} className="font-medium">
                    {item.better}
                  </span>
                  <Listen text={item.better} speak={speak} lng={lng} />
                </p>
                <p lang={explained} className="text-muted-foreground">
                  {item.why}
                </p>
              </li>
            ))}
          </ul>
        </Rubrique>
      )}
      {debrief.vocabulary.length > 0 && (
        <Rubrique level={level} icon={BookMarked} title={t('languageQuarter.debrief.vocabulary')}>
          <p className="text-sm text-muted-foreground">
            {[
              record.added_entry_ids.length > 0 &&
                t('languageQuarter.debrief.added', { count: record.added_entry_ids.length }),
              record.existing_entry_ids.length > 0 &&
                t('languageQuarter.debrief.existing', { count: record.existing_entry_ids.length }),
              record.skipped_entries > 0 &&
                t('languageQuarter.debrief.skipped', { count: record.skipped_entries }),
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>
          <ul className="divide-y rounded-lg border bg-background">
            {debrief.vocabulary.map(item => (
              <li key={item.term} className="flex items-start gap-2 px-3 py-2 text-sm">
                <span className="min-w-0 flex-1 space-y-0.5">
                  <span className="block">
                    <span lang={target} className="font-medium">
                      {item.term}
                    </span>
                    <span lang={explained} className="text-muted-foreground">
                      {' '}
                      — {item.gloss}
                    </span>
                  </span>
                  {item.example && (
                    <span lang={target} className="block italic text-muted-foreground">
                      {item.example}
                    </span>
                  )}
                </span>
                <Listen text={item.term} speak={speak} lng={lng} />
              </li>
            ))}
          </ul>
        </Rubrique>
      )}
      {debrief.grammar_focus && (
        <Rubrique level={level} icon={BookOpenText} title={t('languageQuarter.debrief.grammar')}>
          <p lang={explained} className="font-medium">
            {debrief.grammar_focus.title}
          </p>
          <p lang={explained} className="whitespace-pre-wrap text-sm leading-relaxed">
            {debrief.grammar_focus.explanation}
          </p>
          <ul className="space-y-1 text-sm">
            {debrief.grammar_focus.examples.map(example => (
              <li key={example} className="flex items-center gap-2">
                <span lang={target} className="min-w-0 flex-1 italic">
                  {example}
                </span>
                <Listen text={example} speak={speak} lng={lng} />
              </li>
            ))}
          </ul>
        </Rubrique>
      )}
      {debrief.culture_note && (
        <Rubrique level={level} icon={Landmark} title={t('languageQuarter.debrief.culture')}>
          <p lang={explained} className="text-sm leading-relaxed">
            {debrief.culture_note}
          </p>
        </Rubrique>
      )}
      {debrief.reuse.length > 0 && (
        <Rubrique level={level} icon={Repeat} title={t('languageQuarter.debrief.reuse')}>
          <ul className="space-y-2 text-sm">
            {debrief.reuse.map(item => (
              <li key={item.entry_id} className="flex flex-wrap items-center gap-2">
                <span lang={target} className="font-medium">
                  {terms.get(item.entry_id)}
                </span>
                <Badge variant={debriefVerdictTone(item.verdict)}>
                  {t(`languageQuarter.debrief.reuseVerdicts.${item.verdict}`)}
                </Badge>
                {item.quote && (
                  <span lang={target} className="italic text-muted-foreground">
                    « {item.quote} »
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Rubrique>
      )}
      <Rubrique level={level} icon={Footprints} title={t('languageQuarter.debrief.next')}>
        <ol lang={explained} className="list-decimal space-y-1 ps-5 text-sm">
          {debrief.next_steps.map(step => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      </Rubrique>
      <p className="border-t pt-3 text-xs text-muted-foreground">
        {t('languageQuarter.debrief.scope')}
      </p>
    </article>
  );
}
