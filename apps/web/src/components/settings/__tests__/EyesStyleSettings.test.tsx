/**
 * EyesStyleSettings — registry-driven style picker.
 *
 * The option list must come from the eye-style registry (adding a style there
 * must surface here untouched), selection must persist through the widget
 * store, and every card must expose its translated accessible name plus the
 * previews carrying the style's data attribute. A 3D companion waits as its
 * still picture, and is the only kind that can be given more or less of a life.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, cleanup, within, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { EyesStyleSettings } from '../EyesStyleSettings';
import {
  DRAWN_EYE_STYLE_IDS,
  EYE_STYLE_IDS,
  HYBRID_EYE_STYLE_IDS,
  MODEL_EYE_STYLE_IDS,
  RIG_EYE_STYLE_IDS,
  DEFAULT_EYE_STYLE,
} from '@/components/eyes/eye-styles';
import { DEFAULT_LIVELINESS, LIVELINESS } from '@/components/eyes/liveliness';
import { MODELS } from '@/components/eyes/model/catalogue';
import { useEyesWidgetStore } from '@/stores/eyesWidgetStore';
import { EYES_WIDGET_PREFS_KEY } from '@/lib/constants';
import { installSpiritBrowser } from '@/components/spirit/__tests__/browser';
import { activeFrameSubscribers } from '@/components/eyes/rig/scheduler';

beforeEach(() => {
  localStorage.removeItem(EYES_WIDGET_PREFS_KEY);
  useEyesWidgetStore.getState().reset();
  document.cookie = 'lia_gender=female; path=/';
  installSpiritBrowser();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('EyesStyleSettings', () => {
  it.each(RIG_EYE_STYLE_IDS)(
    'persists %s and pauses its monitor previews outside hover',
    styleId => {
      render(<EyesStyleSettings lng="en" />);
      const option = screen.getByRole('button', { name: `eyes.styles.${styleId}.name` });
      expect(option.querySelectorAll('.lia-monitor-screen')).toHaveLength(2);
      expect(activeFrameSubscribers()).toBe(0);
      fireEvent.mouseEnter(option);
      expect(activeFrameSubscribers()).toBe(2);
      fireEvent.click(option);
      expect(option).toHaveAttribute('aria-current', 'true');
      expect(useEyesWidgetStore.getState().style).toBe(styleId);
      expect(localStorage.getItem(EYES_WIDGET_PREFS_KEY)).toContain(`"style":"${styleId}"`);
      fireEvent.mouseLeave(option);
      expect(activeFrameSubscribers()).toBe(0);
    }
  );
  it.each([...HYBRID_EYE_STYLE_IDS] as const)(
    'offers %s and restores its persisted selection',
    async id => {
      render(<EyesStyleSettings lng="en" />);
      const spirit = screen.getByRole('button', { name: `eyes.styles.${id}.name` });
      fireEvent.click(spirit);
      expect(useEyesWidgetStore.getState().style).toBe(id);
      expect(localStorage.getItem(EYES_WIDGET_PREFS_KEY)).toContain(`"style":"${id}"`);
      expect(spirit).toHaveAttribute('aria-current', 'true');
      const saved = localStorage.getItem(EYES_WIDGET_PREFS_KEY)!;
      cleanup();
      useEyesWidgetStore.getState().reset();
      localStorage.setItem(EYES_WIDGET_PREFS_KEY, saved);
      await useEyesWidgetStore.persist.rehydrate();
      expect(useEyesWidgetStore.getState().style).toBe(id);
      render(<EyesStyleSettings lng="en" />);
      expect(screen.getByRole('button', { name: `eyes.styles.${id}.name` })).toHaveAttribute(
        'aria-current',
        'true'
      );
    }
  );

  it.each([...HYBRID_EYE_STYLE_IDS])(
    'keeps both %s variants static until their option is hovered or focused',
    id => {
      render(<EyesStyleSettings lng="en" />);
      const spirit = screen.getByRole('button', { name: `eyes.styles.${id}.name` });
      const motion = () =>
        [...spirit.querySelectorAll('.lia-eyes')].map(face => face.getAttribute('data-motion'));
      const baseline = activeFrameSubscribers();
      expect(motion()).toEqual(['off', 'off']);
      fireEvent.mouseEnter(spirit);
      expect(motion()).toEqual([null, null]);
      expect(activeFrameSubscribers()).toBe(baseline + 2);
      fireEvent.mouseLeave(spirit);
      expect(motion()).toEqual(['off', 'off']);
      expect(activeFrameSubscribers()).toBe(baseline);
      fireEvent.focus(spirit);
      expect(motion()).toEqual([null, null]);
      expect(activeFrameSubscribers()).toBe(baseline + 2);
      fireEvent.blur(spirit);
      expect(motion()).toEqual(['off', 'off']);
      expect(activeFrameSubscribers()).toBe(baseline);
    }
  );

  it.each(['male', 'female'])(
    'presents female and male spirit variants independently of the %s preference',
    selectedGender => {
      document.cookie = `lia_gender=${selectedGender}; path=/`;
      render(<EyesStyleSettings lng="fr" />);
      const spirit = screen.getByRole('button', { name: 'eyes.styles.spirit.name' });
      expect(spirit.querySelectorAll('[data-spirit-companion="female"]')).toHaveLength(1);
      expect(spirit.querySelectorAll('[data-spirit-companion="male"]')).toHaveLength(1);
      expect(spirit).toHaveTextContent('eyes.variants.female');
      expect(spirit).toHaveTextContent('eyes.variants.male');
      expect(spirit.querySelectorAll('.lia-eye-shape')).toHaveLength(4);
      expect(spirit.querySelectorAll('img')).toHaveLength(0);
    }
  );

  it('renders one accessible option per registry style', () => {
    render(<EyesStyleSettings lng="en" />);
    for (const id of EYE_STYLE_IDS) {
      expect(screen.getByRole('button', { name: `eyes.styles.${id}.name` })).toBeInTheDocument();
    }
  });

  it('each drawn option carries two live previews with the style data attribute', () => {
    render(<EyesStyleSettings lng="en" />);
    for (const id of DRAWN_EYE_STYLE_IDS) {
      const option = screen.getByRole('button', { name: `eyes.styles.${id}.name` });
      const previews = option.querySelectorAll(`[data-style='${id}']`);
      expect(previews).toHaveLength(2);
    }
  });

  it('shows a 3D companion once when it is the same for everyone, else both with their names', () => {
    render(<EyesStyleSettings lng="en" />);
    for (const id of MODEL_EYE_STYLE_IDS) {
      const option = screen.getByRole('button', { name: `eyes.styles.${id}.name` });
      const variants = [...option.querySelectorAll(`[data-style='${id}']`)].map(face =>
        face.getAttribute('data-avatar-variant')
      );
      const one = MODELS[id].bodies === 'one';
      expect(variants, id).toEqual(one ? ['male'] : ['female', 'male']);
      for (const caption of ['eyes.variants.female', 'eyes.variants.male'])
        expect(option.textContent?.includes(caption), `${id}: ${caption}`).toBe(!one);
    }
  });

  it.each(MODEL_EYE_STYLE_IDS)(
    'waits as the still picture of %s until it is pointed at or reached by the keyboard',
    id => {
      render(<EyesStyleSettings lng="en" />);
      const option = screen.getByRole('button', { name: `eyes.styles.${id}.name` });
      const bodies = option.querySelectorAll('.lia-eyes').length;
      /** Its still picture alone, or the canvas of the living model on every body. */
      const waits = () => {
        expect(option.querySelector('canvas')).toBeNull();
        expect(option.querySelectorAll('[data-motion="off"]')).toHaveLength(bodies);
        expect(activeFrameSubscribers()).toBe(0);
      };
      const lives = () => {
        expect(option.querySelectorAll('[data-model-canvas="live"]')).toHaveLength(bodies);
        expect(option.querySelector('[data-motion="off"]')).toBeNull();
        expect(activeFrameSubscribers()).toBe(bodies);
      };
      waits();
      fireEvent.mouseEnter(option);
      lives();
      fireEvent.mouseLeave(option);
      waits();
      fireEvent.focus(option);
      lives();
      fireEvent.blur(option);
      waits();
    }
  );

  it('sorts the companions by the way they are made, the 3D ones first', () => {
    render(<EyesStyleSettings lng="en" />);
    const groups = {
      'settings.eyes_style.groups.models.title': MODEL_EYE_STYLE_IDS,
      'settings.eyes_style.groups.drawn.title': DRAWN_EYE_STYLE_IDS,
    } as const;
    for (const [title, ids] of Object.entries(groups)) {
      const group = screen.getByRole('region', { name: title });
      expect(within(group).getAllByRole('button')).toHaveLength(ids.length);
      for (const id of ids)
        expect(within(group).getByRole('button', { name: `eyes.styles.${id}.name` })).toBeVisible();
    }
    const first = screen.getByRole('region', { name: 'settings.eyes_style.groups.models.title' });
    const second = screen.getByRole('region', { name: 'settings.eyes_style.groups.drawn.title' });
    expect(first.compareDocumentPosition(second)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it('lets the person say how much of a life a 3D companion has, and only a 3D one', async () => {
    const user = userEvent.setup();
    render(<EyesStyleSettings lng="en" />);
    const life = () => screen.queryByRole('region', { name: 'settings.eyes_style.life.title' });
    expect(life()).not.toBeNull();
    const levels = within(life()!).getAllByRole('button');
    expect(levels).toHaveLength(LIVELINESS.length);
    const chosen = () => levels.filter(one => one.getAttribute('aria-pressed') === 'true');
    expect(chosen()).toHaveLength(1);
    expect(chosen()[0]).toHaveTextContent(`settings.eyes_style.life.${DEFAULT_LIVELINESS}.name`);
    const theatrical = within(life()!).getByRole('button', { name: /life\.theatrical\.name/ });
    act(() => theatrical.focus());
    await user.keyboard('{Enter}');
    expect(chosen()).toEqual([theatrical]);
    expect(theatrical).toHaveFocus();
    expect(localStorage.getItem(EYES_WIDGET_PREFS_KEY)).toContain('"liveliness":"theatrical"');
    // a drawn companion plays what the rig plays: there is nothing to choose
    await user.click(screen.getByRole('button', { name: 'eyes.styles.moss.name' }));
    expect(life()).toBeNull();
    await user.click(screen.getByRole('button', { name: 'eyes.styles.moss3d.name' }));
    expect(within(life()!).getByRole('button', { pressed: true })).toHaveTextContent(
      'settings.eyes_style.life.theatrical.name'
    );
  });

  it('keeps the previews COMPARABLE: no mimic, no sketch on a preview', () => {
    // A preview exists to compare silhouettes; a sneeze mid-comparison is
    // not a comparison. The breath and the hold stay — they are the pose.
    render(<EyesStyleSettings lng="en" />);
    const previews = document.querySelectorAll('.lia-eyes');
    expect(previews.length).toBeGreaterThan(0);
    previews.forEach(preview => expect(preview).toHaveAttribute('data-life', 'off'));
  });

  it('selecting a style persists it through the widget store', () => {
    render(<EyesStyleSettings lng="en" />);
    expect(useEyesWidgetStore.getState().style).toBe(DEFAULT_EYE_STYLE);
    fireEvent.click(screen.getByRole('button', { name: 'eyes.styles.anneaux.name' }));
    expect(useEyesWidgetStore.getState().style).toBe('anneaux');
    expect(localStorage.getItem(EYES_WIDGET_PREFS_KEY)).toContain('"style":"anneaux"');
  });

  it('shows the persisted avatar and updates its summary when the choice changes', () => {
    useEyesWidgetStore.getState().setStyle('moss');
    render(<EyesStyleSettings lng="en" />);
    const current = screen.getByRole('region', { name: 'settings.eyes_style.current' });
    expect(within(current).getByRole('heading', { name: 'eyes.styles.moss.name' })).toBeVisible();
    expect(current).toHaveTextContent('eyes.styles.moss.description');
    fireEvent.click(screen.getByRole('button', { name: 'eyes.styles.billes.name' }));
    expect(within(current).getByRole('heading', { name: 'eyes.styles.billes.name' })).toBeVisible();
    expect(current).not.toHaveTextContent('eyes.styles.moss.description');
    expect(
      screen.getAllByRole('button').filter(button => button.getAttribute('aria-current') === 'true')
    ).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'eyes.styles.billes.name' })).toHaveAttribute(
      'aria-current',
      'true'
    );
  });

  it('keeps keyboard selection focused and does not rewrite the saved current choice', async () => {
    const user = userEvent.setup();
    render(<EyesStyleSettings lng="en" />);
    const option = screen.getByRole('button', { name: 'eyes.styles.anneaux.name' });
    act(() => option.focus());
    await user.keyboard('{Enter}');
    expect(option).toHaveFocus();
    expect(option).toHaveAttribute('aria-current', 'true');
    expect(useEyesWidgetStore.getState().style).toBe('anneaux');
    const writes = vi.spyOn(Storage.prototype, 'setItem');
    await user.keyboard(' ');
    expect(option).toHaveFocus();
    expect(writes).not.toHaveBeenCalled();
  });
});
