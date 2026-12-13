'use client';

/**
 * The home page's comparison, staged as an arena: LIA faces ONE challenger at
 * a time (OpenClaw, Hermes Agent, Meta Muse, OpenAI dots or Claude Duet; a
 * four-way table was unreadable, owner 2026-11-15, and the two newcomers joined
 * on 2026-12-13). Five challenger tiles pick the duel, the
 * stage sets the two side by side around a « VS », and the six criteria say
 * everything at once — each contender's status in words, its head line, its
 * punchline and its facts. No reading filter and no fold (owner, 2026-11-15:
 * « afficher tout », « toujours afficher les faits »): the tiles are the only
 * controls.
 *
 * The criteria are ONE structure at every width: a list of items headed by
 * their criterion, one named group per contender. From `lg`, CSS lays each
 * item out as a row of three columns under a decorative header; below, the
 * groups stack, each opened by its contender's mark and name. Nothing is
 * rendered twice for two layouts.
 *
 * Lighter to read (owner, 2026-12-05: « moins lourd et complexe à la
 * lecture »), every word still shown: the challengers are pills, the duel's
 * cards flat; the criteria share ONE frame, split by hairlines, instead of a
 * box per criterion and per contender; a status is an icon of its colour,
 * its word said to a screen reader; the punchline is plain text and the facts
 * a smaller line each.
 */

import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  AudioLines,
  Bot,
  Check,
  Flame,
  Gauge,
  Gift,
  Leaf,
  Minus,
  MousePointerClick,
  ShieldCheck,
  Users,
  X,
  type LucideIcon,
} from '@/lib/icons';
import { cn } from '@/lib/utils';

import { ContenderMark } from './ContenderMark';
import {
  COMPARISON_REPORT_URL,
  COMPARISON_SOURCES,
  COMPETITOR_IDS,
  CONTENDER_NAMES,
  CONTENDER_SHORT_NAMES,
  CRITERIA,
  cellKeys,
  type CompetitorId,
  type ComparisonStatus,
  type ContenderId,
  type Criterion,
  type CriterionId,
} from './comparison-data';

/** The appetite badge of each contender card, and its tone. */
const METERS: Readonly<Record<ContenderId, { icon: LucideIcon; tone: string }>> = {
  lia: { icon: Leaf, tone: 'border-success/40 bg-success/10 text-success' },
  openclaw: { icon: Flame, tone: 'border-warning/40 bg-warning/10 text-warning' },
  hermes: { icon: Flame, tone: 'border-warning/40 bg-warning/10 text-warning' },
  muse: { icon: Gift, tone: 'border-destructive/40 bg-destructive/10 text-destructive' },
  dots: { icon: Flame, tone: 'border-warning/40 bg-warning/10 text-warning' },
  duet: { icon: Flame, tone: 'border-warning/40 bg-warning/10 text-warning' },
};

const CRITERION_ICONS: Readonly<Record<CriterionId, LucideIcon>> = {
  agentic: Bot,
  daily: MousePointerClick,
  family: Users,
  voice: AudioLines,
  memory: ShieldCheck,
  admin: Gauge,
};

const STATUSES: Readonly<Record<ComparisonStatus, { icon: LucideIcon; tone: string }>> = {
  yes: { icon: Check, tone: 'border-success/40 bg-success/10 text-success' },
  mid: { icon: Minus, tone: 'border-warning/40 bg-warning/10 text-warning' },
  no: { icon: X, tone: 'border-destructive/40 bg-destructive/10 text-destructive' },
};

/**
 * The three columns of a wide screen: the criterion, then the duel. From `lg`
 * only: at 768 px the criterion column left ~129 px, and « Amministrazione e
 * costi » or « Selbstständig handeln » overflowed into LIA's column (measured
 * 2026-11-15); a tablet reads the stacked cards.
 */
const COLUMNS = 'lg:grid lg:grid-cols-[24%_38%_38%]';

const COMPARISON = 'landing.comparison';
const LINK_CLASSNAME =
  'rounded-sm text-primary underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

/**
 * @param readOn - the sources' reading day, already formatted in the page's
 *   language by the server section (`formatSourcesReadOn`).
 */
export function ComparisonExplorer({ readOn }: { readOn: string }) {
  const { t } = useTranslation();
  const challengersLabelId = useId();
  // The owner's order: the first duel is OpenClaw's.
  const [rival, setRival] = useState<CompetitorId>('openclaw');
  const duel: readonly ContenderId[] = ['lia', rival];

  return (
    <div className="space-y-8">
      <div role="group" aria-labelledby={challengersLabelId} className="text-center">
        <p
          id={challengersLabelId}
          className="mb-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground"
        >
          {t(`${COMPARISON}.view_label`)}
        </p>
        {/* Five tiles: on a phone three then two, each a third of the row, the last two centred
            under the first three (at 320 px five pills ask more than a 288-px row); the pills
            from `sm`, wrapping where the row is too narrow. */}
        <div className="grid grid-cols-6 gap-2 sm:flex sm:flex-wrap sm:justify-center">
          {COMPETITOR_IDS.map((id, index) => (
            <ChallengerTile
              key={id}
              id={id}
              active={rival === id}
              onSelect={() => setRival(id)}
              className={cn('col-span-2', index === 3 && 'col-start-2')}
            />
          ))}
        </div>
      </div>

      <div
        key={rival}
        role="group"
        aria-label={t(`${COMPARISON}.contenders_label`)}
        className="animate-fade-in-up grid items-stretch gap-3 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] md:gap-4"
      >
        <ContenderCard id="lia" />
        <VersusMedallion />
        <ContenderCard id={rival} />
      </div>

      <div>
        {/* A picture of the groups' names for the eye: each group carries its own. */}
        <div aria-hidden="true" className={cn('hidden px-px pb-1 lg:items-end', COLUMNS)}>
          <span className="px-5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t(`${COMPARISON}.criterion_header`)}
          </span>
          {duel.map(id => (
            <span
              key={id}
              className={cn(
                'px-5 text-sm font-semibold',
                id === 'lia' ? 'text-primary' : 'text-foreground'
              )}
            >
              <ContenderName id={id} />
            </span>
          ))}
        </div>
        <ol
          aria-label={t(`${COMPARISON}.caption`, { name: CONTENDER_NAMES[rival] })}
          className="divide-y divide-border/60 overflow-hidden rounded-2xl border border-border/70 bg-background/80 lg:mt-2"
        >
          {CRITERIA.map(criterion => (
            <li key={criterion.id} className={cn('px-4 py-4 lg:p-0', COLUMNS)}>
              <h3 className="text-sm font-semibold text-foreground lg:px-5 lg:py-4">
                <CriterionLabel criterion={criterion} />
              </h3>
              {duel.map(id => (
                <div
                  key={id}
                  role="group"
                  aria-label={CONTENDER_NAMES[id]}
                  className={cn(
                    'mt-3 min-w-0 lg:mt-0 lg:px-5 lg:py-4',
                    // LIA's side is marked by a hairline of its colour, and from `lg` by an
                    // opaque tint: the attention canvas must not draw through its column.
                    id === 'lia'
                      ? 'border-l-2 border-primary/50 pl-3 lg:border-l-0 lg:bg-[color-mix(in_srgb,var(--color-primary)_5%,var(--color-background))]'
                      : 'border-l-2 border-border/60 pl-3 lg:border-l-0'
                  )}
                >
                  <p
                    aria-hidden="true"
                    className={cn(
                      'mb-1.5 text-xs font-semibold lg:hidden',
                      id === 'lia' ? 'text-primary' : 'text-muted-foreground'
                    )}
                  >
                    <ContenderName id={id} />
                  </p>
                  <ComparisonCell criterion={criterion} contender={id} />
                </div>
              ))}
            </li>
          ))}
        </ol>
      </div>

      <div className="space-y-2 text-xs leading-5 text-muted-foreground">
        <h3 className="text-sm font-semibold text-foreground">
          {t(`${COMPARISON}.sources_title`)}
        </h3>
        <p>{t(`${COMPARISON}.sources_body`, { date: readOn })}</p>
        <ul className="flex flex-wrap gap-x-4 gap-y-1">
          {COMPARISON_SOURCES.map(source => (
            <li key={source.key}>
              <a
                href={source.href}
                target="_blank"
                rel="noopener noreferrer"
                className={LINK_CLASSNAME}
              >
                {t(`${COMPARISON}.sources.${source.key}`)}
              </a>
            </li>
          ))}
        </ul>
        <p>
          {t(`${COMPARISON}.sources_note`)}{' '}
          <a
            href={COMPARISON_REPORT_URL}
            target="_blank"
            rel="noopener noreferrer"
            className={LINK_CLASSNAME}
          >
            {t(`${COMPARISON}.sources_report`)}
          </a>
        </p>
      </div>
    </div>
  );
}

/**
 * A challenger's pill: its mark and short name; the chosen one is filled. On a phone a tile of
 * its third of the row, the mark above the name.
 */
function ChallengerTile({
  id,
  active,
  onSelect,
  className,
}: {
  id: CompetitorId;
  active: boolean;
  onSelect: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onSelect}
      className={cn(
        'flex min-h-11 min-w-0 flex-col items-center justify-center gap-1 rounded-2xl border px-1 py-2 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:inline-flex sm:flex-row sm:gap-2 sm:rounded-full sm:px-4 sm:py-0 sm:text-sm',
        className,
        active
          ? 'border-primary/50 bg-primary/10 text-primary'
          : 'border-border/70 bg-background/80 text-foreground hover:border-primary/40 hover:bg-primary/5'
      )}
    >
      <ContenderMark id={id} size="sm" />
      {CONTENDER_SHORT_NAMES[id]}
    </button>
  );
}

/** The duel's centre: a « VS » medallion in the cosmos gradient. Decorative. */
function VersusMedallion() {
  return (
    <div aria-hidden="true" className="flex items-center justify-center">
      <span className="flex size-10 items-center justify-center rounded-full text-xs font-extrabold tracking-wider text-white [background:var(--cosmos-grad)] md:size-12 md:text-sm">
        VS
      </span>
    </div>
  );
}

/** A contender's mark and full name. */
function ContenderName({ id }: { id: ContenderId }) {
  return (
    <span className="inline-flex items-center gap-2">
      <ContenderMark id={id} size="sm" />
      {CONTENDER_NAMES[id]}
    </span>
  );
}

/** A criterion's icon and name. */
function CriterionLabel({ criterion }: { criterion: Criterion }) {
  const { t } = useTranslation();
  const Icon = CRITERION_ICONS[criterion.id];
  return (
    <span className="flex items-center gap-2 font-semibold text-foreground">
      <Icon className="size-5 shrink-0 text-primary" aria-hidden="true" />
      {t(`${COMPARISON}.rows.${criterion.id}.label`)}
    </span>
  );
}

/** One contender on the stage: who it is, its humour, and its appetite. */
function ContenderCard({ id }: { id: ContenderId }) {
  const { t } = useTranslation();
  const meter = METERS[id];
  const MeterIcon = meter.icon;
  return (
    <article
      aria-label={CONTENDER_NAMES[id]}
      className={cn(
        'flex flex-col gap-2 rounded-2xl border p-4',
        id === 'lia' ? 'border-primary/50 bg-primary/10' : 'border-border/70 bg-background/80'
      )}
    >
      <div className="flex items-center gap-3">
        <ContenderMark id={id} size="lg" />
        <div className="min-w-0">
          <p
            className={cn(
              'text-lg font-semibold tracking-tight',
              id === 'lia' ? 'text-primary' : 'text-foreground'
            )}
          >
            {CONTENDER_NAMES[id]}
          </p>
          <p className="text-sm text-muted-foreground">
            {t(`${COMPARISON}.contenders.${id}.role`)}
          </p>
        </div>
      </div>
      <p className="text-sm italic leading-6 text-muted-foreground">
        {t(`${COMPARISON}.contenders.${id}.quote`)}
      </p>
      <p
        className={cn(
          'mt-auto inline-flex w-fit max-w-full items-center gap-1.5 rounded-xl border px-2.5 py-1 text-xs font-medium leading-5',
          meter.tone
        )}
      >
        <MeterIcon className="size-3.5 shrink-0" aria-hidden="true" />
        {t(`${COMPARISON}.contenders.${id}.meter`)}
      </p>
    </article>
  );
}

/** One cell, said whole: its status in words, its head line, its punchline, its facts. */
function ComparisonCell({
  criterion,
  contender,
}: {
  criterion: Criterion;
  contender: ContenderId;
}) {
  const { t } = useTranslation();
  const keys = cellKeys(criterion.id, contender);
  const status = criterion.status[contender];
  const StatusIcon = STATUSES[status].icon;
  return (
    <div className="flex flex-col gap-1.5">
      <p className="flex items-start gap-2 text-sm font-semibold leading-snug text-foreground">
        {/* The status in full words, its colour and its icon beside them (owner, 2026-11-15),
            on the head's line rather than one of its own (2026-12-05: a lighter reading). */}
        <span
          className={cn(
            'inline-flex shrink-0 items-center gap-1 rounded-full border px-1.5 py-px text-xs',
            STATUSES[status].tone
          )}
        >
          <StatusIcon className="size-3 shrink-0" aria-hidden="true" />
          {t(`${COMPARISON}.status.${status}`)}
        </span>
        <span>{t(keys.head)}</span>
      </p>
      <p className="text-sm italic leading-6 text-muted-foreground">{t(keys.punch)}</p>
      <ul className="list-disc space-y-0.5 pl-4 text-xs leading-5 text-muted-foreground">
        {keys.bullets.map(key => (
          <li key={key}>{t(key)}</li>
        ))}
      </ul>
    </div>
  );
}
