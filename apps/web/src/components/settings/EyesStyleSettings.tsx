'use client';

/**
 * Registry-driven, device-local choice of the companion, with interaction-only previews: the 3D
 * ones first, then the drawn ones, and for a 3D one how much of a life it has.
 */
import { useId, useState, useSyncExternalStore, type ReactNode } from 'react';
import { Boxes, Drama, Eye, Palette, type LucideIcon } from '@/lib/icons';

import { EyesFace } from '@/components/eyes/EyesFace';
import {
  DRAWN_EYE_STYLE_IDS,
  isModelEyeStyle,
  isRigEyeStyle,
  MODEL_EYE_STYLE_IDS,
  type EyeStyleId,
} from '@/components/eyes/eye-styles';
import { LIVELINESS } from '@/components/eyes/liveliness';
import { MODELS } from '@/components/eyes/model/catalogue';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { OptionCard } from '@/components/ui/option-card';
import { Skeleton } from '@/components/ui/skeleton';
import { useTranslation } from '@/i18n/client';
import { type Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import { useEyesWidgetStore } from '@/stores/eyesWidgetStore';

interface EyesStyleSettingsProps {
  lng: Language;
}

/** Inert subscription for the hydration gate (no setState-in-effect). */
const hydrationSubscribe = () => () => {};

/** One body for everyone, one for each gender, or a face that has none. */
type Bodies = 'one' | 'two' | 'none';
function bodiesOf(id: EyeStyleId): Bodies {
  if (isModelEyeStyle(id)) return MODELS[id].bodies;
  return isRigEyeStyle(id) ? 'none' : 'two';
}

function StylePreviews({
  id,
  animate,
  femaleLabel,
  maleLabel,
  large = false,
}: {
  id: EyeStyleId;
  animate: boolean;
  femaleLabel: string;
  maleLabel: string;
  large?: boolean;
}) {
  const bodies = bodiesOf(id);
  const captioned = bodies === 'two';
  return (
    <div
      className={cn('flex min-h-20 items-center justify-center gap-3', large && 'min-h-28 gap-4')}
      aria-hidden="true"
    >
      {(bodies === 'one' ? (['male'] as const) : (['female', 'male'] as const)).map(
        (variant, index) => (
          <div
            key={variant}
            className={cn('flex w-14 flex-col items-center gap-1', large && 'w-16 gap-2')}
          >
            <EyesFace
              styleId={id}
              expression={bodies !== 'none' || index === 0 ? 'neutral' : 'joy'}
              gaze={null}
              size={large ? 'md' : 'sm'}
              life={false}
              animate={animate}
              variant={variant}
            />
            {captioned && (
              <span className="text-px-10 leading-tight text-foreground">
                {variant === 'female' ? femaleLabel : maleLabel}
              </span>
            )}
          </div>
        )
      )}
    </div>
  );
}

/** A title of this section, its icon in the theme's colour, with what it is in one line. */
function GroupHeading({
  id,
  icon: Icon,
  title,
  hint,
  count,
}: {
  id: string;
  icon: LucideIcon;
  title: string;
  hint: string;
  count?: string;
}) {
  return (
    <div className="min-w-0 space-y-1">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <h4 id={id} className="flex min-w-0 items-center gap-2 text-base font-semibold">
          <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
          {title}
        </h4>
        {count ? <p className="text-xs tabular-nums text-muted-foreground">{count}</p> : null}
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">{hint}</p>
    </div>
  );
}

/** The companions by the way they are made. */
const GROUPS = [
  { key: 'models', ids: MODEL_EYE_STYLE_IDS, icon: Boxes },
  { key: 'drawn', ids: DRAWN_EYE_STYLE_IDS, icon: Palette },
] as const satisfies readonly { key: string; ids: readonly EyeStyleId[]; icon: LucideIcon }[];

/** How much of a life it has: only a 3D companion plays scenes of its own. */
function LifeChoice({ t }: { t: (key: string) => string }) {
  const liveliness = useEyesWidgetStore(s => s.liveliness);
  const setLiveliness = useEyesWidgetStore(s => s.setLiveliness);
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className="min-w-0 space-y-3">
      <GroupHeading
        id={headingId}
        icon={Drama}
        title={t('settings.eyes_style.life.title')}
        hint={t('settings.eyes_style.life.hint')}
      />
      <div className="grid min-w-0 gap-2">
        {LIVELINESS.map(level => (
          <OptionCard
            key={level}
            selected={liveliness === level}
            onClick={() => setLiveliness(level)}
            title={t(`settings.eyes_style.life.${level}.name`)}
            description={t(`settings.eyes_style.life.${level}.description`)}
          />
        ))}
      </div>
    </section>
  );
}

/** Which card shows itself alive: the one under the pointer, else the one with the focus. */
function usePreviewed() {
  const [hovered, setHovered] = useState<EyeStyleId | null>(null);
  const [focused, setFocused] = useState<EyeStyleId | null>(null);
  return {
    previewed: hovered ?? focused,
    wakes: (id: EyeStyleId) => ({
      onMouseEnter: () => setHovered(id),
      onMouseLeave: () => setHovered(null),
      onFocus: () => setFocused(id),
      onBlur: () => setFocused(null),
    }),
  };
}

export function EyesStyleSettings({ lng }: EyesStyleSettingsProps) {
  const { t } = useTranslation(lng);
  const style = useEyesWidgetStore(s => s.style);
  const setStyle = useEyesWidgetStore(s => s.setStyle);
  const catalogueId = useId();
  const { previewed, wakes } = usePreviewed();
  // Keep the server and initial client render neutral until the device preference hydrates.
  const mounted = useSyncExternalStore(
    hydrationSubscribe,
    () => true,
    () => false
  );
  const previewLabels = {
    femaleLabel: t('eyes.variants.female'),
    maleLabel: t('eyes.variants.male'),
  };

  const card = (id: EyeStyleId): ReactNode => {
    const isSelected = style === id;
    const descriptionId = `${catalogueId}-${id}`;
    return (
      <OptionCard
        key={id}
        onClick={() => {
          if (!isSelected) setStyle(id);
        }}
        {...wakes(id)}
        aria-label={t(`eyes.styles.${id}.name`)}
        aria-describedby={descriptionId}
        selected={isSelected}
        announce="current"
        className="[overflow-wrap:anywhere] motion-reduce:transition-none"
        title={t(`eyes.styles.${id}.name`)}
        description={<span id={descriptionId}>{t(`eyes.styles.${id}.description`)}</span>}
        footer={<StylePreviews id={id} animate={previewed === id} {...previewLabels} />}
      />
    );
  };

  return (
    <SettingsSection
      value="eyes-style"
      title={t('settings.eyes_style.title')}
      description={t('settings.eyes_style.description')}
      icon={Eye}
    >
      {!mounted ? (
        <Skeleton label={t('common.loading')} className="h-64 w-full rounded-xl" />
      ) : (
        <div className="grid min-w-0 items-start gap-x-5 gap-y-6 xl:grid-cols-[minmax(12rem,0.65fr)_minmax(0,1.8fr)]">
          <div className="flex min-w-0 flex-col gap-6">
            <section
              aria-label={t('settings.eyes_style.current')}
              className="flex min-w-0 flex-col gap-4 rounded-lg border border-primary/15 bg-primary/5 p-4 xl:p-5"
            >
              <div className="rounded-2xl bg-primary/10 p-2">
                <StylePreviews id={style} animate={false} large {...previewLabels} />
              </div>
              <div className="min-w-0 space-y-3 [overflow-wrap:anywhere]">
                <p className="text-xs font-medium text-primary">
                  {t('settings.eyes_style.current')}
                </p>
                <h4 className="text-xl font-semibold leading-tight tracking-tight xl:text-2xl">
                  {t(`eyes.styles.${style}.name`)}
                </h4>
                <p className="text-sm leading-relaxed text-muted-foreground">
                  {t(`eyes.styles.${style}.description`)}
                </p>
                <p className="text-xs leading-relaxed text-muted-foreground">
                  {t('settings.eyes_style.selection_hint')}
                </p>
              </div>
            </section>
            {isModelEyeStyle(style) ? <LifeChoice t={t} /> : null}
          </div>
          <div className="min-w-0 space-y-6">
            {GROUPS.map(({ key, ids, icon }) => (
              <section
                key={key}
                aria-labelledby={`${catalogueId}-${key}`}
                className="min-w-0 space-y-3"
              >
                <GroupHeading
                  id={`${catalogueId}-${key}`}
                  icon={icon}
                  title={t(`settings.eyes_style.groups.${key}.title`)}
                  hint={t(`settings.eyes_style.groups.${key}.hint`)}
                  count={t('settings.eyes_style.catalogue_count', { count: ids.length })}
                />
                <div className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-2">{ids.map(card)}</div>
              </section>
            ))}
          </div>
        </div>
      )}
    </SettingsSection>
  );
}
