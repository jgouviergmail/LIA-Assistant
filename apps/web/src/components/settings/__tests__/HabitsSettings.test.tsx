/**
 * HabitsSettings (ADR-214) — flag/availability gating, honest verdicts,
 * the master toggle, row actions through `RowActions` (pause / block /
 * delete, resume on inactive rows) and the confirmed bulk forget.
 *
 * The i18n mock echoes keys (no interpolation): assertions pin KEYS, and the
 * window badges pin the real formatted hours (locale-independent digits).
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';

import type { Habit, HabitsOverview, HabitsProfileClass } from '@/hooks/useHabits';
import { formatWindow } from '@/hooks/useHabits';

const setStatus = vi.fn(async () => true);
const remove = vi.fn(async () => true);
const removeAll = vi.fn(async () => 'complete' as const);
const setEnabled = vi.fn(async () => true);
const recompute = vi.fn(async () => true);
const refetch = vi.fn();

const state = {
  flagOn: true,
  unavailable: false,
  loadError: false,
  overview: null as HabitsOverview | null,
};

/** What the operator switched off: absent, the deployment flag alone decides. */
const operator = vi.hoisted(() => ({
  capabilities: undefined as Record<string, { enabled: boolean; family: string }> | undefined,
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { habits_enabled: state.flagOn },
      capabilities: operator.capabilities,
    },
  }),
}));
// The global stub echoes keys; this one ALSO records every key asked for, so
// a row's schedule wording can be asserted without interpolating anything.
const { tCalls } = vi.hoisted(() => ({ tCalls: [] as string[] }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string) => {
      tCalls.push(key);
      return key;
    },
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));
// A PARTIAL hook mock is its own defect: the component would call an
// undefined action and the suite would blame the component.
vi.mock('@/hooks/useHabits', async importOriginal => {
  const original = await importOriginal<typeof import('@/hooks/useHabits')>();
  return {
    ...original,
    useHabits: () => ({
      overview: state.overview,
      loading: false,
      refreshing: false,
      unavailable: state.unavailable,
      loadError: state.loadError,
      refetch,
      setStatus,
      remove,
      removeAll,
      setEnabled,
      recompute,
    }),
  };
});

import { HabitsSettings } from '../HabitsSettings';

function habit(over: Partial<Habit> = {}): Habit {
  return {
    id: 'h-1',
    kind: 'active_window',
    key: 'weekday:morning',
    payload: {
      version: 1,
      day_class: 'weekday',
      windows: [{ start_hour: 8, end_hour: 10, presence: 0.9 }],
    },
    status: 'active',
    positive_signals: 2,
    negative_signals: 0,
    last_observed_at: '2026-08-04T04:00:00Z',
    created_at: '2026-07-20T04:00:00Z',
    ...over,
  };
}

function profileClass(over: Partial<HabitsProfileClass> = {}): HabitsProfileClass {
  return {
    verdict: 'none',
    windows: [],
    n_eff: 0,
    required_n_eff: 12,
    effective_presence_min: 0.699,
    bin_presence: Array<number>(24).fill(0),
    ...over,
  };
}

function overview(over: Partial<HabitsOverview> = {}): HabitsOverview {
  return {
    habits_enabled: true,
    profile: {
      computed_at: '2026-08-05T04:10:00Z',
      weekday: profileClass({
        verdict: 'windows',
        windows: [
          { start_hour: 8, end_hour: 10, presence: 0.92 },
          { start_hour: 21, end_hour: 23, presence: 0.88 },
        ],
        n_eff: 22.5,
      }),
      weekend: profileClass({ n_eff: 8.1, required_n_eff: 6 }),
      active_days_fraction: 0.85,
      sparse: false,
    },
    habits: [habit()],
    candidates: [],
    candidates_more: 0,
    chat_suggestions_enabled: true,
    streak: { current: 0, longest: 0, milestone_reached: null, next_milestone: 7 },
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  tCalls.length = 0;
  state.flagOn = true;
  state.unavailable = false;
  state.loadError = false;
  state.overview = overview();
});

function renderSection() {
  return render(<HabitsSettings lng="fr" />);
}

/** The `<details>` whose summary carries this title. */
function block(title: string): HTMLDetailsElement {
  const details = screen.getByText(title).closest('details');
  if (details === null) throw new Error(`no disclosure titled ${title}`);
  return details;
}

/** Open a folded block and wait for React to mount its content. */
async function openBlock(title: string) {
  fireEvent.click(screen.getByText(title));
  await waitFor(() => expect(block(title).querySelector(':scope > div')).not.toBeNull());
}

describe('HabitsSettings', () => {
  it('renders nothing when the instance flag is off (gate-keeper)', () => {
    state.flagOn = false;
    const { container } = renderSection();
    expect(container).toBeEmptyDOMElement();
  });

  it('renders nothing when the surface is unavailable (404-tolerance)', () => {
    state.unavailable = true;
    const { container } = renderSection();
    expect(container).toBeEmptyDOMElement();
  });

  it('shows the claimed windows as formatted hour badges', async () => {
    renderSection();
    await openBlock('settings.habits.rhythm_title');
    expect(screen.getByText('08:00–10:00')).toBeInTheDocument();
    expect(screen.getByText('21:00–23:00')).toBeInTheDocument();
    // The weekend class states its honest verdict instead of fake windows.
    expect(screen.getByText('settings.habits.verdict.none')).toBeInTheDocument();
  });

  /** A recurring need as the nightly sync writes it (payload v2, ADR-375). */
  function need(payload: Record<string, unknown> = {}): Habit {
    return habit({
      kind: 'recurring_request',
      key: 'email',
      payload: {
        version: 2,
        domain: 'email',
        cadence: 'weekdays',
        weekday: null,
        usual_hour: 8.5,
        prefill_hour: 8.25,
        part_of_day: 'morning',
        distinct_days: 14,
        active_days: 22,
        occurrences: 16,
        at_automation_bar: true,
        last_day: '2026-11-07',
        ...payload,
      },
    });
  }

  it('a recurring need says on which days it is asked, never a locked hour', () => {
    // ADR-375: the hour describes a need, it never conditions it — the row
    // names its days and the caption its basis and its part of the day.
    state.overview = overview({ habits: [need()] });
    renderSection();
    expect(screen.getByText('settings.habits.row.recurring_need')).toBeInTheDocument();
    expect(tCalls).toContain('settings.habits.cadence.weekdays');
    expect(
      screen.getByText('settings.habits.need_caption · settings.habits.usually.morning')
    ).toBeInTheDocument();
  });

  it('a weekly need names its weekday', () => {
    state.overview = overview({ habits: [need({ cadence: 'weekly', weekday: 6 })] });
    renderSection();
    expect(tCalls).toContain('settings.habits.cadence.weekly');
    expect(tCalls).not.toContain('settings.habits.cadence.weekdays');
    expect(tCalls).not.toContain('settings.habits.cadence.daily');
  });

  it('a need asked at any time of day claims no part of it', () => {
    state.overview = overview({ habits: [need({ cadence: 'daily', part_of_day: 'any' })] });
    renderSection();
    expect(tCalls).toContain('settings.habits.cadence.daily');
    expect(screen.getByText('settings.habits.need_caption')).toBeInTheDocument();
    expect(tCalls.some(key => key.startsWith('settings.habits.usually.'))).toBe(false);
  });

  it('a recurring need names the usual request when the ledger learned one', () => {
    // Q4 (2026-09-11): the descriptor is DATA on the row payload; the row
    // opens with it through the closed intent vocabulary, and a row that
    // carries none keeps the plain wording rather than an empty slot.
    state.overview = overview({ habits: [need({ usual_intent: 'search' })] });
    renderSection();
    expect(screen.getByText('settings.habits.row.recurring_need_with_intent')).toBeInTheDocument();
    expect(tCalls).toContain('settings.habits.intent.search');
  });

  it('a request outside the intent vocabulary never reaches the row raw', () => {
    state.overview = overview({ habits: [need({ usual_intent: 'frobnicate' })] });
    renderSection();
    expect(screen.getByText('settings.habits.row.recurring_need')).toBeInTheDocument();
    expect(tCalls.some(key => key.startsWith('settings.habits.intent.'))).toBe(false);
  });

  it('states the sparse verdict for occasional users', async () => {
    state.overview = overview({
      profile: {
        computed_at: '2026-08-05T04:10:00Z',
        weekday: profileClass({ verdict: 'sparse' }),
        weekend: profileClass({ verdict: 'sparse', required_n_eff: 6 }),
        active_days_fraction: 0.2,
        sparse: true,
      },
      habits: [],
    });
    renderSection();
    await openBlock('settings.habits.rhythm_title');
    expect(screen.getAllByText('settings.habits.verdict.sparse')).toHaveLength(2);
  });

  it('the master toggle has an accessible name and drives the preference', async () => {
    renderSection();
    const toggle = screen.getByRole('switch', { name: 'settings.habits.enabled_label' });
    fireEvent.click(toggle);
    await waitFor(() => expect(setEnabled).toHaveBeenCalledWith(false));
  });

  it('learning disabled hides the profile but keeps the toggle reachable', () => {
    state.overview = overview({ habits_enabled: false });
    renderSection();
    expect(screen.getByRole('switch')).toBeInTheDocument();
    expect(screen.queryByText('08:00–10:00')).not.toBeInTheDocument();
  });

  it('pauses an active habit through its row actions', async () => {
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: 'settings.habits.pause_label' }));
    await waitFor(() => expect(setStatus).toHaveBeenCalledWith('h-1', 'paused'));
  });

  it('a paused habit offers resume instead of pause', async () => {
    state.overview = overview({ habits: [habit({ status: 'paused' })] });
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: 'settings.habits.resume_label' }));
    await waitFor(() => expect(setStatus).toHaveBeenCalledWith('h-1', 'active'));
    expect(
      screen.queryByRole('button', { name: 'settings.habits.pause_label' })
    ).not.toBeInTheDocument();
  });

  it('blocks a habit (never-relearn tombstone)', async () => {
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: 'settings.habits.block_label' }));
    await waitFor(() => expect(setStatus).toHaveBeenCalledWith('h-1', 'blocked'));
  });

  it('deletes one habit', async () => {
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: 'settings.habits.delete_label' }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith('h-1'));
  });

  it('forget-everything requires an explicit confirmation', async () => {
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: /forget_all_label/ }));
    // The dialog is the consent gate: nothing is deleted before confirming.
    expect(removeAll).not.toHaveBeenCalled();
    const confirmButton = await screen.findByRole('button', {
      name: 'settings.habits.forget_all_confirm',
    });
    fireEvent.click(confirmButton);
    await waitFor(() => expect(removeAll).toHaveBeenCalled());
  });

  it('the insufficient verdict shows a quantified unlock progressbar', async () => {
    state.overview = overview({
      profile: {
        computed_at: '2026-08-05T04:10:00Z',
        weekday: profileClass({ verdict: 'insufficient', n_eff: 5.2 }),
        weekend: profileClass({ verdict: 'insufficient', n_eff: 2.0, required_n_eff: 6 }),
        active_days_fraction: 0.6,
        sparse: false,
      },
      habits: [],
    });
    renderSection();
    await openBlock('settings.habits.rhythm_title');
    const bars = screen.getAllByRole('progressbar');
    expect(bars).toHaveLength(2);
    // The published threshold quantifies the unlock — never a re-declared
    // frontend constant, never an unquantified 'still learning'.
    expect(bars[0]).toHaveAttribute('aria-valuenow', '5');
    expect(bars[0]).toHaveAttribute('aria-valuemax', '12');
    expect(bars[1]).toHaveAttribute('aria-valuenow', '2');
    expect(bars[1]).toHaveAttribute('aria-valuemax', '6');
  });

  it('recompute-now runs the retroactive aggregation on demand', async () => {
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: /recompute_label/ }));
    await waitFor(() => expect(recompute).toHaveBeenCalled());
  });

  it('recompute sits left of forget-all on the same actions row', () => {
    renderSection();
    const recomputeBtn = screen.getByRole('button', { name: /recompute_label/ });
    const forgetBtn = screen.getByRole('button', { name: /forget_all_label/ });
    // Same row container, recompute first (owner arbitration 2026-08-05).
    expect(recomputeBtn.parentElement).toBe(forgetBtn.parentElement);
    expect(
      recomputeBtn.compareDocumentPosition(forgetBtn) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  it('recompute stays reachable before the first compute (retroactive entry point)', () => {
    state.overview = overview({
      profile: {
        computed_at: null,
        weekday: profileClass({ verdict: 'insufficient' }),
        weekend: profileClass({ verdict: 'insufficient', required_n_eff: 6 }),
        active_days_fraction: 0,
        sparse: false,
      },
      habits: [],
    });
    renderSection();
    expect(screen.getByRole('button', { name: /recompute_label/ })).toBeInTheDocument();
    // Temporary candidates/partial cleanup may remain without any persisted row.
    expect(screen.getByRole('button', { name: /forget_all_label/ })).toBeInTheDocument();
  });

  it('says when the chat will not offer automations on this instance', () => {
    // ADR-184: the chat suggestion depends on RECURRENCE_SUGGESTION_ENABLED, the
    // learning does not — the person is told rather than left waiting.
    state.overview = overview({ chat_suggestions_enabled: false });
    renderSection();
    expect(screen.getByText('settings.habits.chat_suggestions_off')).toBeInTheDocument();
  });

  it('stays quiet about the chat when it does offer automations', () => {
    state.overview = overview({ chat_suggestions_enabled: true });
    renderSection();
    expect(screen.queryByText('settings.habits.chat_suggestions_off')).not.toBeInTheDocument();
  });

  it('the section description is rendered once, by the frame', () => {
    // It used to be rendered twice: by SettingsSection's header and again as
    // the first paragraph of the body (measured 2026-09-11, desktop and mobile).
    renderSection();
    expect(screen.getAllByText('settings.habits.description')).toHaveLength(1);
  });

  it('candidates under observation show quantified progress and a stated cap', async () => {
    state.overview = overview({
      habits: [],
      candidates: [
        { key: 'email+contact', observed_days: 3, required_days: 4, origin: 'live' },
        { key: 'calendar', observed_days: 4, required_days: 4, origin: 'seed' },
      ],
      candidates_more: 2,
    });
    renderSection();
    expect(screen.getByText('settings.habits.observing_title')).toBeInTheDocument();
    // Folded, the block still states the exact total: two shown + two capped.
    expect(within(block('settings.habits.observing_title')).getByText('4')).toBeInTheDocument();
    await openBlock('settings.habits.observing_title');
    // Domain keys read through the register's own vocabulary, never raw.
    expect(
      screen.getByText('treatments.domains.email + treatments.domains.contact')
    ).toBeInTheDocument();
    // Provenance is stated, never a different threshold (ADR-214 amendment):
    // exactly one candidate was rebuilt from durable history.
    expect(screen.getAllByText('settings.habits.candidate_origin_seed')).toHaveLength(1);
    // Below the published gate: a real progressbar with backend values.
    const bar = screen.getByRole('progressbar', { name: 'settings.habits.candidate_aria' });
    expect(bar).toHaveAttribute('aria-valuenow', '3');
    expect(bar).toHaveAttribute('aria-valuemax', '4');
    // At the gate: the consistency-forming state, never a fake 100% claim.
    expect(screen.getByText('settings.habits.candidate_forming')).toBeInTheDocument();
    // The cap is stated, never silent (ADR-185 doctrine).
    expect(screen.getByText('settings.habits.candidates_more')).toBeInTheDocument();
  });

  it('no candidates section when nothing is under observation', () => {
    renderSection();
    expect(screen.queryByText('settings.habits.observing_title')).not.toBeInTheDocument();
  });

  it('the none verdict publishes the enforced detection bar (C-02, ADR-184)', async () => {
    state.overview = overview({
      profile: {
        computed_at: '2026-08-05T04:10:00Z',
        weekday: profileClass({ verdict: 'none', n_eff: 25.4, effective_presence_min: 0.5715 }),
        weekend: profileClass({ verdict: 'insufficient' }),
        active_days_fraction: 0.7,
        sparse: false,
      },
      habits: [],
    });
    renderSection();
    await openBlock('settings.habits.rhythm_title');
    // The i18n mock renders the raw key — presence of the key + rounded pct
    // interpolation is asserted through the t() call contract.
    expect(screen.getByText('settings.habits.effective_bar')).toBeInTheDocument();
  });

  it('the heatmap shows where activity concentrates even on a none verdict', async () => {
    const bins = Array<number>(24).fill(0);
    bins[21] = 0.6;
    state.overview = overview({
      profile: {
        computed_at: '2026-08-05T04:10:00Z',
        weekday: profileClass({ verdict: 'none', n_eff: 20, bin_presence: bins }),
        weekend: profileClass(),
        active_days_fraction: 0.7,
        sparse: false,
      },
      habits: [],
    });
    renderSection();
    await openBlock('settings.habits.rhythm_title');
    // One heatmap for the weekday class (weekend bins are all zero → none).
    const maps = screen.getAllByRole('img', { name: 'settings.habits.heatmap_aria' });
    expect(maps).toHaveLength(1);
    expect(maps[0].children).toHaveLength(24);
    // Each slot names its hour on hover; the axis anchors the reading
    // (owner screenshot feedback: bars without hours were unreadable).
    expect(maps[0].children[21]).toHaveAttribute('title', '21:00');
    expect(screen.getAllByText('00')).toHaveLength(1);
    expect(screen.getAllByText('12')).toHaveLength(1);
    expect(screen.getAllByText('24')).toHaveLength(1);
  });

  it('the profile caption quantifies active days beside the compute date', () => {
    renderSection(); // default overview: computed_at set, active_days_fraction 0.85
    expect(screen.getByText(/settings\.habits\.active_days_caption/)).toBeInTheDocument();
  });

  it('no heatmap when there is no presence at all', async () => {
    state.overview = overview({
      profile: {
        computed_at: null,
        weekday: profileClass({ verdict: 'insufficient' }),
        weekend: profileClass({ verdict: 'insufficient', required_n_eff: 6 }),
        active_days_fraction: 0,
        sparse: false,
      },
      habits: [],
    });
    renderSection();
    await openBlock('settings.habits.rhythm_title');
    expect(
      screen.queryByRole('img', { name: 'settings.habits.heatmap_aria' })
    ).not.toBeInTheDocument();
  });

  it('a transient load failure offers a retry instead of vanishing', () => {
    state.loadError = true;
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: /common\.retry/ }));
    expect(refetch).toHaveBeenCalled();
  });
});

describe('HabitsSettings — layout of the blocks', () => {
  it('folds each block under a theme-icon title, the learned habits open', () => {
    state.overview = overview({
      candidates: [{ key: 'email', observed_days: 1, required_days: 4, origin: 'live' }],
    });
    renderSection();
    const titles = [
      'settings.habits.rows_title',
      'settings.habits.rhythm_title',
      'settings.habits.observing_title',
    ];
    // The section's own blocks — a habit row's explanation folds too, inside.
    const summaries = [...document.querySelectorAll('details')]
      .filter(details => details.parentElement?.closest('details') === null)
      .map(details => details.querySelector('summary')!);
    expect(summaries.map(summary => summary.querySelector('span span')?.textContent)).toEqual(
      titles
    );
    // Every title carries its icon in the theme colour, never grey.
    for (const summary of summaries) {
      expect(summary.querySelector('svg')).toHaveClass('text-primary');
    }
    expect(block('settings.habits.rows_title').open).toBe(true);
    expect(block('settings.habits.rhythm_title').open).toBe(false);
    expect(block('settings.habits.observing_title').open).toBe(false);
    // The learned habits block states its count.
    expect(within(block('settings.habits.rows_title')).getByText('1')).toBeInTheDocument();
  });

  it('the folded rhythm block still says when it was computed and how active the days were', () => {
    renderSection();
    const summary = block('settings.habits.rhythm_title').querySelector('summary')!;
    expect(
      within(summary).getByText('settings.habits.computed_at · settings.habits.active_days_caption')
    ).toBeInTheDocument();
  });

  it('says honestly that nothing was computed yet on the folded rhythm block', () => {
    state.overview = overview({
      profile: {
        computed_at: null,
        weekday: profileClass({ verdict: 'insufficient' }),
        weekend: profileClass({ verdict: 'insufficient', required_n_eff: 6 }),
        active_days_fraction: 0,
        sparse: false,
      },
      habits: [],
    });
    renderSection();
    const summary = block('settings.habits.rhythm_title').querySelector('summary')!;
    expect(within(summary).getByText('settings.habits.verdict.insufficient')).toBeInTheDocument();
  });

  it('an empty habits block says so instead of vanishing', () => {
    state.overview = overview({ habits: [] });
    renderSection();
    expect(block('settings.habits.rows_title').open).toBe(true);
    expect(screen.getByText('settings.habits.rows_empty')).toBeInTheDocument();
  });
});

describe('formatWindow', () => {
  it('formats a plain window', () => {
    expect(formatWindow({ start_hour: 8, end_hour: 10, presence: 0.9 })).toBe('08:00–10:00');
  });

  it('keeps a midnight-wrapping window honest', () => {
    expect(formatWindow({ start_hour: 22, end_hour: 1, presence: 0.5 })).toBe('22:00–01:00');
  });
});

describe('streaks (Lot 1-A4)', () => {
  it('shows the current run, its meta line and the milestone badge', () => {
    state.overview = overview({
      streak: { current: 12, longest: 21, milestone_reached: 7, next_milestone: 30 },
    });

    renderSection();

    expect(screen.getByText('settings.habits.streak_current')).toBeVisible();
    expect(screen.getByText('settings.habits.streak_meta')).toBeVisible();
    expect(screen.getByText('settings.habits.streak_badge')).toBeVisible();
  });

  it('renders no streak block while the ledger is empty', () => {
    state.overview = overview();

    renderSection();

    expect(screen.getByText('settings.habits.rhythm_title')).toBeVisible();
    expect(screen.queryByText('settings.habits.streak_current')).not.toBeInTheDocument();
  });
});

describe('HabitsSettings under the operator switch', () => {
  it('keeps what was learned readable and withdraws the act the switch closed', () => {
    // Learned habits are a record: the section stays. Recomputing is an act,
    // and its route refuses once the operator switched the habits off.
    state.flagOn = true;
    operator.capabilities = { habits: { enabled: false, family: 'knowledge' } };
    renderSection();
    operator.capabilities = undefined;

    expect(screen.getByRole('button', { name: /forget_all_label/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /recompute_label/ })).toBeNull();
  });
});
