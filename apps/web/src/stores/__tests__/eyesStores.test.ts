/**
 * Eyes widget stores — ephemeral live signals + persisted display preferences.
 *
 * `eyesSignalsStore` carries the per-turn signals (execution activity,
 * notification ping, typing activity, post-response reaction) that non-React
 * code (SSE handlers, page callbacks) records for the widget to read.
 * `eyesWidgetStore` persists visibility/size/position across reloads
 * (localStorage, non-sensitive display preferences).
 */

import { describe, it, expect, beforeEach } from 'vitest';

import {
  useEyesSignalsStore,
  NOTIFICATION_SIGNAL_TTL_MS,
  REACTION_RELEASE_MS,
} from '@/stores/eyesSignalsStore';
import { useEyesWidgetStore, EYES_SIZES } from '@/stores/eyesWidgetStore';
import { EYES_WIDGET_PREFS_KEY } from '@/lib/constants';
import { REACTION_HOLD_MS, TYPING_ACTIVE_MS } from '@/components/eyes/expression-engine';
import { DEFAULT_EYE_STYLE } from '@/components/eyes/eye-styles';
import { DEFAULT_LIVELINESS, NEW_BOND } from '@/components/eyes/liveliness';

// ---------------------------------------------------------------------------
// eyesSignalsStore
// ---------------------------------------------------------------------------

describe('eyesSignalsStore', () => {
  beforeEach(() => {
    useEyesSignalsStore.getState().reset();
  });

  it('a new turn clears any held reaction', () => {
    useEyesSignalsStore.getState().setReaction('joy', 1000);
    useEyesSignalsStore.getState().beginTurn();
    expect(useEyesSignalsStore.getState().reaction).toBeNull();
  });

  it('notification ping is live within its TTL and expires after', () => {
    const s = useEyesSignalsStore.getState();
    expect(s.isNotificationLive(5000)).toBe(false);
    s.recordNotification(5000);
    expect(useEyesSignalsStore.getState().isNotificationLive(5000)).toBe(true);
    expect(
      useEyesSignalsStore.getState().isNotificationLive(5000 + NOTIFICATION_SIGNAL_TTL_MS - 1)
    ).toBe(true);
    expect(
      useEyesSignalsStore.getState().isNotificationLive(5000 + NOTIFICATION_SIGNAL_TTL_MS)
    ).toBe(false);
  });

  it('typing activity is live within its window and expires after', () => {
    useEyesSignalsStore.getState().recordTyping(2000);
    expect(useEyesSignalsStore.getState().isTypingLive(2000 + TYPING_ACTIVE_MS - 1)).toBe(true);
    expect(useEyesSignalsStore.getState().isTypingLive(2000 + TYPING_ACTIVE_MS)).toBe(false);
  });

  it('says the face follows text while a turn is open or the person types, and not otherwise', () => {
    const store = useEyesSignalsStore.getState;
    expect(store().isAttending(1000)).toBe(false);
    store().recordTyping(1000);
    expect(store().isAttending(1000 + TYPING_ACTIVE_MS - 1)).toBe(true);
    expect(store().isAttending(1000 + TYPING_ACTIVE_MS)).toBe(false);
    // An open turn has no clock: it lasts until the answer is delivered…
    store().beginTurn('answer');
    expect(store().isAttending(10 * 60_000)).toBe(true);
    store().completeTurn('answer');
    expect(store().isAttending(10 * 60_000)).toBe(false);
    // …or until the turn is abandoned.
    store().reset();
    store().beginTurn();
    expect(store().isAttending(0)).toBe(true);
    store().endTurn();
    expect(store().isAttending(0)).toBe(false);
  });

  it('holds a reaction, progressively releases it, then expires', () => {
    useEyesSignalsStore.getState().setReaction('excited', 1, 'none', 1000);
    expect(useEyesSignalsStore.getState().liveReaction(1000 + REACTION_HOLD_MS - 1)).toBe(
      'excited'
    );
    const store = useEyesSignalsStore.getState();
    expect(store.liveReaction(1000 + REACTION_HOLD_MS)).toBe('excited');
    expect(store.liveReactionWeight(1000 + REACTION_HOLD_MS)).toBe(1);
    expect(store.liveReactionWeight(1000 + REACTION_HOLD_MS + REACTION_RELEASE_MS / 2)).toBeCloseTo(
      0.5
    );
    expect(store.liveReaction(1000 + REACTION_HOLD_MS + REACTION_RELEASE_MS)).toBeNull();
    expect(store.liveReactionWeight(1000 + REACTION_HOLD_MS + REACTION_RELEASE_MS)).toBe(0);
  });

  it('setReaction(null) clears the held reaction', () => {
    useEyesSignalsStore.getState().setReaction('joy', 1, 'none', 1000);
    useEyesSignalsStore.getState().setReaction(null, 1, 'none', 2000);
    expect(useEyesSignalsStore.getState().liveReaction(2000)).toBeNull();
  });

  it('says the answer HOLDS the face for its hold only, while its release still fades', () => {
    useEyesSignalsStore.getState().setReaction('neutral', 1, 'none', 1000);
    const store = useEyesSignalsStore.getState();
    expect(store.isReactionHeld(1000)).toBe(true);
    expect(store.isReactionHeld(1000 + REACTION_HOLD_MS - 1)).toBe(true);
    expect(store.isReactionHeld(1000 + REACTION_HOLD_MS)).toBe(false);
    // The face keeps the answer's tone while it fades, but nothing holds it.
    expect(store.liveReaction(1000 + REACTION_HOLD_MS)).toBe('neutral');
    useEyesSignalsStore.getState().setReaction(null);
    expect(useEyesSignalsStore.getState().isReactionHeld(1000)).toBe(false);
  });

  it('carries how forcefully the answer was written, for the same window', () => {
    useEyesSignalsStore.getState().setReaction('joy', 1.3, 'none', 1000);
    expect(useEyesSignalsStore.getState().liveEmphasis(1000 + REACTION_HOLD_MS - 1)).toBe(1.3);
    // Once the reaction is over the face goes back to its authored amplitude —
    // an emphasis that outlived its answer would colour unrelated expressions.
    expect(
      useEyesSignalsStore.getState().liveEmphasis(1000 + REACTION_HOLD_MS + REACTION_RELEASE_MS)
    ).toBe(1);
  });

  it('reads as unemphatic when there is no reaction at all', () => {
    expect(useEyesSignalsStore.getState().liveEmphasis(5000)).toBe(1);
  });

  it('defaults the emphasis when a caller omits it', () => {
    useEyesSignalsStore.getState().setReaction('sad', undefined, 'none', 1000);
    expect(useEyesSignalsStore.getState().liveEmphasis(1000)).toBe(1);
  });

  it('reset returns every signal to its initial value', () => {
    const s = useEyesSignalsStore.getState();
    s.recordNotification(1);
    s.recordTyping(1);
    s.setReaction('joy', 1);
    s.reset();
    const after = useEyesSignalsStore.getState();
    expect(after.isNotificationLive(2)).toBe(false);
    expect(after.isTypingLive(2)).toBe(false);
    expect(after.liveReaction(2)).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// eyesWidgetStore (persisted preferences)
// ---------------------------------------------------------------------------

describe('eyesWidgetStore', () => {
  beforeEach(() => {
    localStorage.removeItem(EYES_WIDGET_PREFS_KEY);
    useEyesWidgetStore.getState().reset();
  });

  it('defaults to the visible extra-large default companion without custom positions', () => {
    const s = useEyesWidgetStore.getState();
    expect(s.visible).toBe(true);
    expect(s.size).toBe('xl');
    expect(s.style).toBe(DEFAULT_EYE_STYLE);
    expect(s.position).toBeNull();
    expect(s.landingPosition).toBeNull();
  });

  it('setVisible toggles and persists', () => {
    useEyesWidgetStore.getState().setVisible(false);
    expect(useEyesWidgetStore.getState().visible).toBe(false);
    const raw = localStorage.getItem(EYES_WIDGET_PREFS_KEY);
    expect(raw).toContain('"visible":false');
  });

  it('cycleSize leaves auto onto md, then walks md → lg → xl → sm → md', () => {
    useEyesWidgetStore.getState().setSize('auto');
    useEyesWidgetStore.getState().cycleSize();
    expect(useEyesWidgetStore.getState().size).toBe('md');
    useEyesWidgetStore.getState().cycleSize();
    expect(useEyesWidgetStore.getState().size).toBe('lg');
    useEyesWidgetStore.getState().cycleSize();
    expect(useEyesWidgetStore.getState().size).toBe('xl');
    useEyesWidgetStore.getState().cycleSize();
    expect(useEyesWidgetStore.getState().size).toBe('sm');
    useEyesWidgetStore.getState().cycleSize();
    expect(useEyesWidgetStore.getState().size).toBe('md');
  });

  it('cycles the new extra-large default to small without changing the selected avatar', () => {
    useEyesWidgetStore.getState().cycleSize();
    expect(useEyesWidgetStore.getState().size).toBe('sm');
    expect(useEyesWidgetStore.getState().style).toBe(DEFAULT_EYE_STYLE);
  });

  it('EYES_SIZES exposes the four ordered presets', () => {
    expect(EYES_SIZES).toEqual(['sm', 'md', 'lg', 'xl']);
  });

  it('persists the extra-large choice and restores it on rehydration', async () => {
    useEyesWidgetStore.getState().setSize('xl');
    const persisted = localStorage.getItem(EYES_WIDGET_PREFS_KEY);
    expect(persisted).toContain('"size":"xl"');
    useEyesWidgetStore.getState().reset();
    localStorage.setItem(EYES_WIDGET_PREFS_KEY, persisted!);
    await useEyesWidgetStore.persist.rehydrate();
    expect(useEyesWidgetStore.getState().size).toBe('xl');
  });

  it('setPosition stores viewport percentages clamped to [0, 100]', () => {
    useEyesWidgetStore.getState().setPosition({ xPct: 120, yPct: -4 });
    expect(useEyesWidgetStore.getState().position).toEqual({ xPct: 100, yPct: 0 });
    useEyesWidgetStore.getState().setPosition({ xPct: 33.3, yPct: 66.6 });
    expect(useEyesWidgetStore.getState().position).toEqual({ xPct: 33.3, yPct: 66.6 });
  });

  it('keeps a position PER SURFACE — the landing spot never becomes the chat spot', () => {
    // The chat clamps its widget off the Delete button through its dock; the
    // landing has no dock, and its visitor may have no account. A spot
    // dragged on one must not move the other.
    useEyesWidgetStore.getState().setLandingPosition({ xPct: 80, yPct: 90 });
    expect(useEyesWidgetStore.getState().landingPosition).toEqual({ xPct: 80, yPct: 90 });
    expect(useEyesWidgetStore.getState().position).toBeNull();
    useEyesWidgetStore.getState().setPosition({ xPct: 10, yPct: 20 });
    expect(useEyesWidgetStore.getState().landingPosition).toEqual({ xPct: 80, yPct: 90 });
    expect(useEyesWidgetStore.getState().position).toEqual({ xPct: 10, yPct: 20 });
  });

  it('clamps the landing position to the viewport and persists it', () => {
    useEyesWidgetStore.getState().setLandingPosition({ xPct: 140, yPct: -5 });
    expect(useEyesWidgetStore.getState().landingPosition).toEqual({ xPct: 100, yPct: 0 });
    const persisted = JSON.parse(localStorage.getItem(EYES_WIDGET_PREFS_KEY) ?? '{}');
    expect(persisted.state.landingPosition).toEqual({ xPct: 100, yPct: 0 });
  });

  it('reset restores defaults (including position)', () => {
    const s = useEyesWidgetStore.getState();
    s.setVisible(false);
    s.setSize('lg');
    s.setStyle('cozmo');
    s.setPosition({ xPct: 10, yPct: 10 });
    s.setLandingPosition({ xPct: 90, yPct: 90 });
    useEyesWidgetStore.getState().reset();
    const after = useEyesWidgetStore.getState();
    expect(after.visible).toBe(true);
    expect(after.size).toBe('xl');
    expect(after.style).toBe(DEFAULT_EYE_STYLE);
    expect(after.position).toBeNull();
    expect(after.landingPosition).toBeNull();
  });

  it('setStyle applies a registry style and ignores an unknown one', () => {
    useEyesWidgetStore.getState().setStyle('billes');
    expect(useEyesWidgetStore.getState().style).toBe('billes');
    // A stale/foreign id (e.g. from a downgraded build) must be a no-op.
    useEyesWidgetStore.getState().setStyle('vintage' as never);
    expect(useEyesWidgetStore.getState().style).toBe('billes');
  });

  it('rehydrating a persisted style keeps it when the registry still has it', async () => {
    localStorage.setItem(
      EYES_WIDGET_PREFS_KEY,
      JSON.stringify({ state: { visible: true, size: 'md', style: 'anneaux', position: null } })
    );
    await useEyesWidgetStore.persist.rehydrate();
    expect(useEyesWidgetStore.getState().style).toBe('anneaux');
    expect(useEyesWidgetStore.getState().size).toBe('md');
  });

  it('retires a saved Smiley to the default, keeping the other device preferences', async () => {
    localStorage.setItem(
      EYES_WIDGET_PREFS_KEY,
      JSON.stringify({
        state: {
          style: 'smiley',
          visible: false,
          size: 'auto',
          position: { xPct: 15, yPct: 25 },
          landingPosition: { xPct: 65, yPct: 75 },
          appliedAvatarStyleRolloutId: 'retained-campaign',
        },
      })
    );
    await useEyesWidgetStore.persist.rehydrate();
    expect(useEyesWidgetStore.getState()).toMatchObject({
      style: DEFAULT_EYE_STYLE,
      visible: false,
      size: 'auto',
      position: { xPct: 15, yPct: 25 },
      landingPosition: { xPct: 65, yPct: 75 },
      appliedAvatarStyleRolloutId: 'retained-campaign',
    });
    useEyesWidgetStore.getState().setVisible(true);
    expect(JSON.parse(localStorage.getItem(EYES_WIDGET_PREFS_KEY)!).state.style).toBe(
      DEFAULT_EYE_STYLE
    );
  });

  it('preserves a previously selected Cozmo style when preferences are rehydrated', async () => {
    localStorage.setItem(
      EYES_WIDGET_PREFS_KEY,
      JSON.stringify({ state: { visible: true, size: 'md', style: 'cozmo', position: null } })
    );
    await useEyesWidgetStore.persist.rehydrate();
    expect(useEyesWidgetStore.getState().style).toBe('cozmo');
    expect(useEyesWidgetStore.getState().size).toBe('md');
  });

  it.each(['bip', 'oscar'] as const)(
    'preserves saved %s, automatic size, visibility and both positions',
    async style => {
      localStorage.setItem(
        EYES_WIDGET_PREFS_KEY,
        JSON.stringify({
          state: {
            visible: false,
            size: 'auto',
            style,
            position: { xPct: 15, yPct: 25 },
            landingPosition: { xPct: 65, yPct: 75 },
          },
        })
      );
      await useEyesWidgetStore.persist.rehydrate();
      const state = useEyesWidgetStore.getState();
      expect(state.visible).toBe(false);
      expect(state.style).toBe(style);
      expect(state.size).toBe('auto');
      expect(state.position).toEqual({ xPct: 15, yPct: 25 });
      expect(state.landingPosition).toEqual({ xPct: 65, yPct: 75 });
    }
  );

  it('keeps the life the person chose, and what the companion remembers of them', async () => {
    const store = useEyesWidgetStore.getState;
    expect(store().liveliness).toBe(DEFAULT_LIVELINESS);
    store().setLiveliness('discreet');
    store().growKinder(1);
    store().growKinder(3);
    const saved = localStorage.getItem(EYES_WIDGET_PREFS_KEY)!;
    expect(JSON.parse(saved).state).toMatchObject({
      liveliness: 'discreet',
      bond: { kindness: 4 },
    });
    useEyesWidgetStore.setState({ liveliness: 'lively', bond: NEW_BOND });
    localStorage.setItem(EYES_WIDGET_PREFS_KEY, saved);
    await useEyesWidgetStore.persist.rehydrate();
    expect(store().liveliness).toBe('discreet');
    expect(store().bond).toEqual({ kindness: 4 });
    // the display goes back to its defaults, and nobody is forgotten
    store().reset();
    expect(store().liveliness).toBe(DEFAULT_LIVELINESS);
    expect(store().bond).toEqual({ kindness: 4 });
  });

  it.each([
    ['nothing of it, as before it existed', {}],
    ['a life nobody knows', { liveliness: 'hysterical' }],
    ['a bond nobody can read', { bond: 'close' }],
    ['a kindness that is no number', { bond: { kindness: null } }],
    ['an unkindness', { bond: { kindness: -12 } }],
  ])('reads back %s as a first meeting', async (_what, saved) => {
    localStorage.setItem(
      EYES_WIDGET_PREFS_KEY,
      JSON.stringify({ state: { visible: true, size: 'md', style: 'moss', ...saved }, version: 0 })
    );
    await useEyesWidgetStore.persist.rehydrate();
    expect(useEyesWidgetStore.getState()).toMatchObject({
      style: 'moss',
      size: 'md',
      liveliness: DEFAULT_LIVELINESS,
      bond: NEW_BOND,
    });
  });

  it('rehydrating a stale persisted style falls back to the default', async () => {
    localStorage.setItem(
      EYES_WIDGET_PREFS_KEY,
      JSON.stringify({
        state: { visible: true, size: 'md', style: 'retired-style', position: null },
      })
    );
    await useEyesWidgetStore.persist.rehydrate();
    expect(useEyesWidgetStore.getState().style).toBe(DEFAULT_EYE_STYLE);
    expect(useEyesWidgetStore.getState().size).toBe('md');
  });

  it('rehydrating with nothing persisted keeps the defaults (merge undefined branch)', async () => {
    localStorage.removeItem(EYES_WIDGET_PREFS_KEY);
    await useEyesWidgetStore.persist.rehydrate();
    expect(useEyesWidgetStore.getState().style).toBe(DEFAULT_EYE_STYLE);
    expect(useEyesWidgetStore.getState().size).toBe('xl');
  });
});

describe('eyesSignalsStore — the answer register (ADR-253)', () => {
  beforeEach(() => {
    useEyesSignalsStore.getState().reset();
  });

  it('carries the one-shot accent for the same window as its reaction', () => {
    useEyesSignalsStore.getState().setReaction('excited', 1.5, 'sparkle', 1000);
    expect(useEyesSignalsStore.getState().liveAccent(1000 + REACTION_HOLD_MS - 1)).toBe('sparkle');
    // Once the reaction is over the accent is over with it: a beat that
    // outlived its answer would punctuate an unrelated expression.
    expect(useEyesSignalsStore.getState().liveAccent(1000 + REACTION_HOLD_MS)).toBe('none');
  });

  it('reads as unaccented when there is no reaction at all', () => {
    expect(useEyesSignalsStore.getState().liveAccent(5000)).toBe('none');
  });

  it('defaults the accent when a caller omits it', () => {
    useEyesSignalsStore.getState().setReaction('joy', 1, undefined, 1000);
    expect(useEyesSignalsStore.getState().liveAccent(1000)).toBe('none');
  });

  it('holds the declared tone until the turn that consumes it', () => {
    const tone = { register: 'warm', intensity: 0.6, accent: 'nod' } as const;
    useEyesSignalsStore.getState().setTone(tone);
    expect(useEyesSignalsStore.getState().pendingTone).toEqual(tone);
    // A new turn must not inherit the previous answer's register.
    useEyesSignalsStore.getState().beginTurn();
    expect(useEyesSignalsStore.getState().pendingTone).toBeNull();
  });

  it('clears the tone when a done event carries none', () => {
    useEyesSignalsStore.getState().setTone({ register: 'weary', intensity: 0.4, accent: 'sigh' });
    useEyesSignalsStore.getState().setTone(null);
    expect(useEyesSignalsStore.getState().pendingTone).toBeNull();
  });
});
