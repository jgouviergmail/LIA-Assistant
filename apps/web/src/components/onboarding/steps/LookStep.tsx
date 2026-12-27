'use client';

/**
 * « Mon visage, tes couleurs » — the person gives LIA a face, and the
 * application its colours, and sees both change as they choose.
 *
 * Three real choices, each through the door the settings use, kept where the
 * settings keep it:
 * - the companion, in its store: it is this DEVICE's (ADR-342), and the step
 *   says so;
 * - the colour, through `useColorThemeChoice`: it is the ACCOUNT's, and a colour
 *   kept by the browser alone would be undone at the next page load;
 * - light or dark, through the theme's own door, which writes the account.
 *
 * The cards are the eight 3D companions that are characters; the six screens
 * and the drawn companions stay in the settings, and the step says they are
 * there. A card shows the model's still picture, never a living one: one
 * companion lives in the tour, its host. The stage is the home page in
 * miniature, drawn with the theme's own tokens: it changes with the choices
 * because the whole application does.
 */
import Image from 'next/image';
import { useState, type CSSProperties, type ReactNode } from 'react';
import { toast } from 'sonner';

import {
  isModelEyeStyle,
  MODEL_EYE_STYLE_IDS,
  type EyeStyleId,
} from '@/components/eyes/eye-styles';
import { modelAssets, MODELS, type ModelCharacter } from '@/components/eyes/model/catalogue';
import { FilterChip } from '@/components/ui/filter-chip';
import { RetryButton } from '@/components/ui/retry-button';
import { SceneBeatView } from '@/components/user-guide/scene-beats';
import { useColorThemeChoice } from '@/hooks/useColorThemeChoice';
import { useLiaGender } from '@/hooks/useLiaGender';
import { useThemeMode } from '@/hooks/useThemeMode';
import { LIA_MARK_SRC } from '@/lib/brand';
import { COLOR_THEME_SWATCHES, COLOR_THEMES, type ColorThemeName } from '@/lib/color-themes';
import { DESTINATION_ICONS } from '@/lib/dashboard-nav-icons';
import {
  CalendarDays,
  Check,
  CloudSun,
  ListChecks,
  Mail,
  Moon,
  Palette,
  Settings,
  Smile,
  Sun,
  type LucideIcon,
} from '@/lib/icons';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import type { SceneBeat } from '@/lib/user-guide/visuals';
import { useEyesWidgetStore } from '@/stores/eyesWidgetStore';

import { ChoiceTile } from '../ChoiceTile';
import { useTourText } from '../tour-text';
import { TourStepLayout } from '../TourStepLayout';

/** The companions the step shows: the 3D ones that are characters, in the catalogue's order. */
const TOUR_COMPANIONS: readonly ModelCharacter[] = MODEL_EYE_STYLE_IDS.filter(
  id => MODELS[id].body !== 'monitor'
);

/** The four panels of a day, as the guide's own scene of the home page draws them. */
const PANELS = ['weather', 'agenda', 'mail', 'tasks'] as const;
const PANEL_TILES: SceneBeat = {
  kind: 'tiles',
  words: 'tiles',
  icons: [CloudSun, CalendarDays, Mail, ListChecks],
};

/** What the header of the home page shows of the application, whatever the instance offers. */
const HEADER_GLYPHS = ['', 'chat', 'notifications', 'settings'] as const;

const MODES = [
  { name: 'light', icon: Sun },
  { name: 'dark', icon: Moon },
] as const;

/** The body the person chose for their companion. */
function useVariant(): 'male' | 'female' {
  const { isMale } = useLiaGender();
  return isMale ? 'male' : 'female';
}

/** A title of the step's choices: its glyph in the theme's colour, and what the choice is. */
function PickerTitle({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: ReactNode;
}) {
  return (
    <p className="tour-picker-title">
      <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
      {title}
      {children}
    </p>
  );
}

/** The home page in miniature: LIA's word, the panels of a day, and the companion chosen. */
function HomePreview({ style }: { style: EyeStyleId }) {
  const { t, say } = useTourText();
  const variant = useVariant();
  return (
    <div className="tour-home">
      <div className="tour-home-bar">
        <Image src={LIA_MARK_SRC} alt="" width={22} height={22} />
        <span className="tour-home-glyphs" aria-hidden="true">
          {HEADER_GLYPHS.map((segment, rank) => {
            const Glyph = DESTINATION_ICONS[segment];
            return <Glyph key={segment} data-state={rank === 0 ? 'here' : undefined} />;
          })}
        </span>
        <span className="tour-tag">{say('onboarding.demo')}</span>
      </div>
      <div className="tour-home-body">
        <p className="tour-home-word">{say('onboarding.look.preview_word')}</p>
        <SceneBeatView
          beat={PANEL_TILES}
          words={PANELS.flatMap(panel => [
            say(`onboarding.look.preview_${panel}_title`),
            say(`onboarding.look.preview_${panel}`),
          ])}
          t={t}
        />
      </div>
      <div className="tour-home-foot">
        {isModelEyeStyle(style) ? (
          // eslint-disable-next-line @next/next/no-img-element -- the model's own still, from public/, no optimizer
          <img
            data-testid="preview-companion"
            src={modelAssets(style, variant).still}
            alt=""
            className="tour-home-companion"
          />
        ) : null}
        <p className="m-0 min-w-0">{say('onboarding.look.stays')}</p>
      </div>
    </div>
  );
}

/** The companions to choose among, as the settings announce the choice (`aria-current`). */
function FacePicker({
  style,
  onChoose,
}: {
  style: EyeStyleId;
  onChoose: (id: ModelCharacter) => void;
}) {
  const { say } = useTourText();
  const variant = useVariant();
  return (
    <div className="tour-picker">
      <PickerTitle icon={Smile} title={say('onboarding.look.face')}>
        <em>{say('onboarding.look.this_device')}</em>
      </PickerTitle>
      <div className="tour-cast">
        {TOUR_COMPANIONS.map(id => {
          const selected = style === id;
          const name = say(`eyes.styles.${id}.name`);
          return (
            <ChoiceTile
              key={id}
              label={name}
              selected={selected}
              announce="current"
              onClick={() => {
                if (!selected) onChoose(id);
              }}
              picture={
                // eslint-disable-next-line @next/next/no-img-element -- the model's own still, from public/, no optimizer
                <img src={modelAssets(id, variant).still} alt="" loading="lazy" />
              }
            />
          );
        })}
      </div>
      <p className="tour-fineprint">
        <Settings aria-hidden="true" />
        {say('onboarding.look.more_faces', {
          section: say(SETTINGS_SEARCH_META['eyes-style'].titleKey),
        })}
      </p>
    </div>
  );
}

/** The accents of the application and the two modes, as they are on screen. */
function ColourPicker() {
  const { say } = useTourText();
  const { colorTheme, choose } = useColorThemeChoice();
  const { resolved, apply, saving, saveError, retrySave } = useThemeMode();

  const pick = async (name: ColorThemeName) => {
    if (name === colorTheme) return;
    try {
      await choose(name);
    } catch {
      // On screen, and not in the account: the next page load would undo it without a word.
      toast.error(say('settings.theme.save_error'));
    }
  };

  return (
    <div className="tour-picker">
      <PickerTitle icon={Palette} title={say('onboarding.look.colours')}>
        <em data-testid="accent-name">{say(`settings.theme.themes.${colorTheme}.label`)}</em>
      </PickerTitle>
      <div className="tour-colours">
        {COLOR_THEMES.map(name => {
          const selected = colorTheme === name;
          return (
            <button
              key={name}
              type="button"
              aria-label={say(`settings.theme.themes.${name}.label`)}
              aria-pressed={selected}
              onClick={() => void pick(name)}
              // The accent itself, in the mode on screen: a swatch cannot borrow it from a
              // nested theme (`COLOR_THEME_SWATCHES`).
              style={{ '--tour-swatch': COLOR_THEME_SWATCHES[name][resolved] } as CSSProperties}
              className="tour-swatch focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
            >
              {selected ? <Check aria-hidden="true" /> : null}
            </button>
          );
        })}
        <div className="tour-modes" role="group" aria-label={say('settings.theme.mode_label')}>
          {MODES.map(({ name, icon }) => (
            <FilterChip
              key={name}
              size="compact"
              icon={icon}
              label={say(`settings.theme.${name}`)}
              active={resolved === name}
              onClick={() => {
                // What is on screen is confirmed by writing nothing: the account's own rule for
                // it (the system's choice, a schedule, absolute black) stays as it is.
                if (resolved !== name) void apply({ mode: name, oled: false });
              }}
            />
          ))}
        </div>
      </div>
      {saveError ? (
        <div className="grid justify-items-start gap-2">
          <p role="alert" className="m-0 text-sm text-destructive">
            {say('settings.theme.save_error')}
          </p>
          {/* The failure stays said until the retry's answer lands: the Retry stays, busy. */}
          <RetryButton type="button" busy={saving} onRetry={() => void retrySave()}>
            {say('common.retry')}
          </RetryButton>
        </div>
      ) : null}
    </div>
  );
}

export function LookStep() {
  const { say } = useTourText();
  const style = useEyesWidgetStore(state => state.style);
  const setStyle = useEyesWidgetStore(state => state.setStyle);
  // The companion chosen HERE: until then LIA asks for a face, afterwards it shows it off.
  const [chosen, setChosen] = useState<ModelCharacter | null>(null);

  return (
    <TourStepLayout
      line={
        chosen
          ? say('onboarding.look.lines.chosen', { name: say(`eyes.styles.${chosen}.name`) })
          : say('onboarding.look.line')
      }
      expression="joy"
      title={say('onboarding.look.title')}
      lede={say('onboarding.look.lede')}
      stageLabel={say('onboarding.look.stage_label')}
      stage={<HomePreview style={style} />}
    >
      <FacePicker
        style={style}
        onChoose={id => {
          setStyle(id);
          setChosen(id);
        }}
      />
      <ColourPicker />
    </TourStepLayout>
  );
}
