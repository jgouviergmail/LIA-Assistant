/**
 * LookStep — the person gives LIA a face, and the application its colours.
 *
 * Three real choices, each through the door the settings use and kept where the
 * settings keep it: the companion on this DEVICE (its store), the colour and the
 * display mode in the ACCOUNT. What the step shows as chosen is what is in force.
 */
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { MODEL_EYE_STYLE_IDS } from '@/components/eyes/eye-styles';
import { modelAssets, MODELS } from '@/components/eyes/model/catalogue';
import type { UseThemeMode } from '@/hooks/useThemeMode';
import { COLOR_THEME_SWATCHES, COLOR_THEMES, type ColorThemeName } from '@/lib/color-themes';
import { useEyesWidgetStore } from '@/stores/eyesWidgetStore';

import { LookStep } from '../steps/LookStep';
import { inTour, newcomer, type TourSetting } from './tour-test-kit';

const world = vi.hoisted(() => ({
  said: [] as [string, Record<string, unknown> | undefined][],
  colorTheme: 'default' as string,
  setColorTheme: vi.fn(),
  patch: vi.fn(),
  refreshUser: vi.fn(),
  male: false,
  mode: null as unknown,
  toast: { error: vi.fn(), success: vi.fn(), info: vi.fn() },
}));

const mode = () => world.mode as UseThemeMode;

vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => true }));
vi.mock('sonner', () => ({ toast: world.toast }));
vi.mock('@/hooks/useThemeMode', () => ({ useThemeMode: () => world.mode }));
vi.mock('@/hooks/useLiaGender', () => ({
  useLiaGender: () => ({ isMale: world.male, mounted: true }),
}));
// The colour goes through its real door (`useColorThemeChoice`): what is observed is the request.
vi.mock('@/lib/theme-context', () => ({
  useColorTheme: () => ({ colorTheme: world.colorTheme, setColorTheme: world.setColorTheme }),
}));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: newcomer(), refreshUser: world.refreshUser }),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const actual = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...actual, default: { ...actual.default, patch: world.patch } };
});
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) => {
      world.said.push([key, options]);
      return key;
    },
    i18n: { language: 'fr' },
  }),
}));
vi.mock('../TourHost', () => ({
  TourHost: ({ line, expression }: { line: string; expression: string }) => (
    <p data-testid="host" data-expression={expression}>
      {line}
    </p>
  ),
}));

const CHARACTERS = MODEL_EYE_STYLE_IDS.filter(id => MODELS[id].body !== 'monitor');
const SCREENS = MODEL_EYE_STYLE_IDS.filter(id => MODELS[id].body === 'monitor');

const renderLook = (setting: TourSetting = {}) =>
  render(<LookStep />, { wrapper: inTour(setting) });
const host = () => screen.getByTestId('host');
const stage = () => screen.getByRole('region', { name: 'onboarding.look.stage_label' });
const face = (id: string) => screen.getByRole('button', { name: `eyes.styles.${id}.name` });
const swatch = (name: ColorThemeName) =>
  screen.getByRole('button', { name: `settings.theme.themes.${name}.label` });
const modeChip = (name: 'light' | 'dark') =>
  screen.getByRole('button', { name: `settings.theme.${name}` });
const optionsSaid = (key: string) => world.said.filter(([said]) => said === key).at(-1)?.[1];

beforeEach(() => {
  world.said = [];
  world.colorTheme = 'default';
  world.male = false;
  for (const spy of [world.setColorTheme, world.patch, world.refreshUser]) spy.mockReset();
  for (const spy of Object.values(world.toast)) spy.mockReset();
  world.patch.mockResolvedValue({});
  world.mode = {
    mounted: true,
    mode: 'system',
    resolved: 'light',
    oled: false,
    automaticAvailable: true,
    schedule: { lightStartMinute: 420, darkStartMinute: 1260, timezone: 'UTC' },
    saving: false,
    saveError: false,
    retrySave: vi.fn(async () => {}),
    apply: vi.fn(async () => {}),
    setSchedule: vi.fn(async () => {}),
  } satisfies UseThemeMode;
  useEyesWidgetStore.setState({ style: 'bip3d' });
});

describe('the face', () => {
  it('is chosen among the eight companions that are characters, and no screen', () => {
    renderLook();

    expect(CHARACTERS).toHaveLength(8);
    for (const id of CHARACTERS) expect(face(id)).toBeInTheDocument();
    for (const id of SCREENS)
      expect(screen.queryByRole('button', { name: `eyes.styles.${id}.name` })).toBeNull();
    // The others are not hidden from the person: the step says where they are.
    expect(screen.getByText('onboarding.look.more_faces')).toBeInTheDocument();
  });

  it.each([
    [false, 'female'],
    [true, 'male'],
  ] as const)(
    'is shown as its still picture, in the body the person chose (male: %s)',
    (male, variant) => {
      world.male = male;

      renderLook();

      for (const id of CHARACTERS)
        expect(face(id).querySelector('img')).toHaveAttribute(
          'src',
          modelAssets(id, variant).still
        );
    }
  );

  it('marks the companion of this device as the current one, as the settings announce it', () => {
    useEyesWidgetStore.setState({ style: 'moss3d' });

    renderLook();

    expect(face('moss3d')).toHaveAttribute('aria-current', 'true');
    expect(CHARACTERS.filter(id => face(id).hasAttribute('aria-current'))).toEqual(['moss3d']);
  });

  it('is kept on this device through the companion’s store, and the step says where', async () => {
    renderLook();

    await userEvent.click(face('oscar3d'));

    expect(useEyesWidgetStore.getState().style).toBe('oscar3d');
    expect(face('oscar3d')).toHaveAttribute('aria-current', 'true');
    expect(face('bip3d')).not.toHaveAttribute('aria-current');
    expect(face('oscar3d')).toHaveFocus();
    expect(screen.getByText('onboarding.look.this_device')).toBeInTheDocument();
    expect(world.patch).not.toHaveBeenCalled();
  });

  it('answers the choice by the name of the companion chosen', async () => {
    renderLook();
    expect(host()).toHaveTextContent('onboarding.look.line');

    await userEvent.click(face('oscar3d'));

    expect(host()).toHaveTextContent('onboarding.look.lines.chosen');
    expect(optionsSaid('onboarding.look.lines.chosen')).toEqual({
      name: 'eyes.styles.oscar3d.name',
    });
  });

  it('says nothing new when the companion pressed is already the one of this device', async () => {
    renderLook();

    await userEvent.click(face('bip3d'));

    expect(host()).toHaveTextContent('onboarding.look.line');
  });

  it('marks no card when this device wears a companion the step does not show', () => {
    useEyesWidgetStore.setState({ style: 'cozmo' });

    renderLook();

    expect(CHARACTERS.filter(id => face(id).hasAttribute('aria-current'))).toEqual([]);
  });

  it('stands on the preview of the home page, as the one chosen', async () => {
    renderLook();
    const shown = () => within(stage()).getByTestId('preview-companion');
    expect(shown()).toHaveAttribute('src', modelAssets('bip3d', 'female').still);

    await userEvent.click(face('nimbo3d'));

    expect(shown()).toHaveAttribute('src', modelAssets('nimbo3d', 'female').still);
    expect(within(stage()).getByText('onboarding.look.stays')).toBeInTheDocument();
  });
});

describe('the colour', () => {
  it('is chosen among the accents of the application, under their own names', () => {
    renderLook();

    for (const name of COLOR_THEMES) expect(swatch(name)).toBeInTheDocument();
  });

  it('names the accent in force beside the title, and marks its swatch', () => {
    world.colorTheme = 'ocean';

    renderLook();

    expect(swatch('ocean')).toHaveAttribute('aria-pressed', 'true');
    expect(
      COLOR_THEMES.filter(name => swatch(name).getAttribute('aria-pressed') === 'true')
    ).toEqual(['ocean']);
    expect(screen.getByTestId('accent-name')).toHaveTextContent(
      'settings.theme.themes.ocean.label'
    );
  });

  it.each(['light', 'dark'] as const)(
    'draws each swatch in its accent, as the %s mode shows it',
    resolved => {
      Object.assign(mode(), { resolved });

      renderLook();

      for (const name of COLOR_THEMES)
        expect(swatch(name).style.getPropertyValue('--tour-swatch')).toBe(
          COLOR_THEME_SWATCHES[name][resolved]
        );
    }
  );

  it('is written to the account: a reload would undo a colour kept by the browser alone', async () => {
    renderLook();

    await userEvent.click(swatch('sunset'));

    expect(world.setColorTheme).toHaveBeenCalledExactlyOnceWith('sunset');
    expect(world.patch).toHaveBeenCalledTimes(1);
    expect(world.patch.mock.calls[0].slice(0, 2)).toEqual([
      `/users/${newcomer().id}`,
      { color_theme: 'sunset' },
    ]);
    expect(swatch('sunset')).toHaveFocus();
  });

  it('writes nothing when the accent pressed is the one in force', async () => {
    renderLook();

    await userEvent.click(swatch('default'));

    expect(world.patch).not.toHaveBeenCalled();
    expect(world.setColorTheme).not.toHaveBeenCalled();
  });

  it('says so, in the application’s words, when the account did not take it', async () => {
    world.patch.mockRejectedValue(new Error('unreachable'));
    renderLook();

    await userEvent.click(swatch('slate'));

    await waitFor(() =>
      expect(world.toast.error).toHaveBeenCalledExactlyOnceWith('settings.theme.save_error')
    );
  });
});

describe('light or dark', () => {
  it('shows what is on screen, whatever the account’s rule for it', () => {
    renderLook();

    // The account says « system »: what the person sees is light, and that is what is marked.
    expect(modeChip('light')).toHaveAttribute('aria-pressed', 'true');
    expect(modeChip('dark')).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByRole('group', { name: 'settings.theme.mode_label' })).toBeInTheDocument();
  });

  it('changes through the theme’s own door', async () => {
    renderLook();

    await userEvent.click(modeChip('dark'));

    expect(mode().apply).toHaveBeenCalledExactlyOnceWith({ mode: 'dark', oled: false });
  });

  it('writes nothing when the mode pressed is the one on screen: the account’s rule stays', async () => {
    Object.assign(mode(), { mode: 'dark', resolved: 'dark', oled: true });
    renderLook();

    await userEvent.click(modeChip('dark'));

    // Absolute black, the system's choice, the schedule: none is undone by confirming what is seen.
    expect(mode().apply).not.toHaveBeenCalled();
  });

  it('says a mode the account did not take, and offers to try again', async () => {
    Object.assign(mode(), { saveError: true });
    renderLook();

    expect(screen.getByRole('alert')).toHaveTextContent('settings.theme.save_error');
    await userEvent.click(screen.getByRole('button', { name: 'common.retry' }));

    expect(mode().retrySave).toHaveBeenCalledTimes(1);
  });

  it('says nothing of a failure while there is none', () => {
    renderLook();

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'common.retry' })).not.toBeInTheDocument();
  });
});

describe('the preview of the home page', () => {
  it('holds LIA’s word and the four panels of a day', () => {
    renderLook();

    expect(within(stage()).getByText('onboarding.look.preview_word')).toBeInTheDocument();
    for (const panel of ['weather', 'agenda', 'mail', 'tasks']) {
      expect(
        within(stage()).getByText(`onboarding.look.preview_${panel}_title`)
      ).toBeInTheDocument();
      expect(within(stage()).getByText(`onboarding.look.preview_${panel}`)).toBeInTheDocument();
    }
  });
});
