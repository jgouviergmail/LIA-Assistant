import { fireEvent, render as renderBase, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { I18nextProvider } from 'react-i18next';
import type { ReactElement, ReactNode } from 'react';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import type { ObservationEvent } from '../contract';
import { emptyObservation, acceptEvent } from '../state';
import { ObservationView } from '../ObservationView';
import { formatMeasure, MeasureComparison } from '../ExecutionMeasures';
import { buildJourney } from '../journey';
import { runTimeline } from '../timeline';
import { RecordedFacts } from '../RecordedFacts';
import type { RunHistory } from '../history';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
vi.mock('react-i18next', async original => await original<typeof import('react-i18next')>());
const i18n = createInstance();
beforeAll(async () => {
  await i18n.init({
    lng: 'en',
    resources: { en: { translation: en }, fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
});
beforeEach(async () => {
  await i18n.changeLanguage('en');
});
const render = (element: ReactElement) =>
  renderBase(element, {
    wrapper: ({ children }: { children: ReactNode }) => (
      <I18nextProvider i18n={i18n}>{children}</I18nextProvider>
    ),
  });

const first: ObservationEvent = {
  schema_version: 1,
  event_id: '00000000-0000-4000-8000-000000000001',
  producer_id: '00000000-0000-4000-8000-000000000002',
  sequence: 1,
  conversation_id: '00000000-0000-4000-8000-000000000003',
  conversation_revision: 1,
  run_id: 'run-a',
  stream_id: 'stream-a',
  observed_at: '2026-12-03T10:00:00Z',
  kind: 'tool',
  phase: 'external_alias',
  operation_id: 'attempt-a',
  parent_id: null,
  status: 'error',
  elapsed_ms: 100,
  availability: 'observed',
  data: { error_code: 'TIMEOUT', content: '<img src=x onerror=alert(1)>' },
};
const observation = () => ({
  state: acceptEvent(emptyObservation(first), first),
  status: 'observing' as const,
  retry: vi.fn(),
  storageAvailable: true,
  readRun: vi.fn(),
  legacy: [],
});

it('keeps a sub-nanocent charge distinct from zero and an absent charge', () => {
  expect(formatMeasure('costEur', 0.00000000001, 'en')).not.toBe(formatMeasure('costEur', 0, 'en'));
  expect(formatMeasure('costEur', null, 'en')).toBe('—');
  const model = observation();
  model.state = acceptEvent(emptyObservation(first), {
    ...first,
    kind: 'llm',
    phase: 'response',
    status: 'success',
    data: { settled: false, cost_eur: '0.00000000001' },
  });
  render(<ObservationView observation={model} />);
  // The card's measures stand beside its toggle, outside its accessible name.
  const card = screen.getByRole('button', { name: /Response/ }).closest('li');
  expect(card).toHaveTextContent(formatMeasure('costEur', 0.00000000001, 'en'));
});

it('keeps long comparisons bounded and lets the reader request more steps', async () => {
  const user = userEvent.setup();
  const events = Array.from({ length: 121 }, (_, index) => ({
    ...first,
    operation_id: `work-${index}`,
    event_id: `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`,
    sequence: index + 1,
  }));
  const journey = buildJourney(runTimeline(events, first.run_id));
  render(
    <MeasureComparison
      steps={journey.steps}
      mode="duration"
      kindFilter="all"
      onKindChange={vi.fn()}
    />
  );
  expect(screen.getAllByRole('meter')).toHaveLength(60);
  // The button names what it pages and how many remain, in the count's own form.
  await user.click(screen.getByRole('button', { name: 'Show more steps (61 remaining)' }));
  expect(screen.getAllByRole('meter')).toHaveLength(120);
  expect(screen.getByRole('button', { name: 'Show more steps (1 remaining)' })).toBeVisible();
});

it('explains an operation and compares its real input, output, cache and euro measures', async () => {
  const user = userEvent.setup();
  const model = observation();
  const event: ObservationEvent = {
    ...first,
    kind: 'llm',
    phase: 'response',
    status: 'success',
    data: {
      inputs: { question: 'Find my next appointment' },
      outputs: { answer: 'Tomorrow at 10' },
      settled: false,
      tokens_in: 100,
      tokens_out: 20,
      tokens_cache: 60,
      tokens_cache_write: 10,
      cost_eur: '0.002',
    },
  };
  model.state = acceptEvent(emptyObservation(first), event);
  render(<ObservationView observation={model} />);
  await user.click(screen.getByRole('button', { name: /Response/ }));
  expect(screen.getByText('Find my next appointment')).toBeVisible();
  expect(screen.getByText('Tomorrow at 10')).toBeVisible();
  for (const [label, value] of [
    ['Input tokens (uncached)', 100],
    ['Output tokens', 20],
    ['Cache read', 60],
    ['Cache write', 10],
    ['Cost', 0.002],
  ] as const) {
    expect(screen.getByRole('meter', { name: label })).toHaveAttribute(
      'aria-valuenow',
      String(value)
    );
  }
  await user.click(screen.getByRole('tab', { name: 'Tokens' }));
  expect(screen.getByRole('meter', { name: /Response/ })).toHaveAttribute('aria-valuenow', '100');
  await user.selectOptions(
    screen.getByRole('combobox', { name: 'Token measure' }),
    'cacheReadTokens'
  );
  expect(screen.getByRole('meter', { name: /Response/ })).toHaveAttribute('aria-valuenow', '60');
  await user.click(screen.getByRole('tab', { name: 'Euros' }));
  expect(screen.getByRole('meter', { name: /Response/ })).toHaveAttribute('aria-valuenow', '0.002');
});

it('keeps content lazy, external facts inert, and reads durable records only when asked', async () => {
  const user = userEvent.setup();
  const model = observation();
  render(<ObservationView observation={model} />);
  expect(model.readRun).not.toHaveBeenCalled();
  expect(screen.getByRole('tab', { name: 'Steps' })).toHaveAttribute('aria-selected', 'true');
  await user.click(screen.getByRole('tab', { name: 'Events' }));
  expect(screen.queryByText(/<img/)).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: /external_alias/ }));
  expect(screen.getByText(/<img/)).toBeVisible();
  expect(document.querySelector('img')).toBeNull();
  expect(screen.getByText('attempt-a')).toBeVisible();
  model.readRun.mockRejectedValue(new Error('PRIVATE failure'));
  await user.click(screen.getByRole('button', { name: 'Read recorded facts' }));
  expect(model.readRun).toHaveBeenCalledOnce();
  expect(await screen.findByRole('alert')).not.toHaveTextContent('PRIVATE');
});

it('keeps a selected older run and the reader focus when new runs arrive', async () => {
  const user = userEvent.setup();
  const model = observation();
  model.state = acceptEvent(model.state, {
    ...first,
    event_id: '00000000-0000-4000-8000-000000000004',
    sequence: 2,
    run_id: 'run-b',
    phase: 'other',
  });
  const view = render(<ObservationView observation={model} />);
  await user.click(screen.getByRole('tab', { name: 'Events' }));
  await user.selectOptions(screen.getByRole('combobox', { name: 'Execution' }), 'run-a');
  await user.click(screen.getByText('Filter events', { selector: 'summary span' }));
  const search = screen.getByRole('searchbox', { name: 'Filter events' });
  await user.click(search);
  await user.type(search, 'external');
  view.rerender(
    <ObservationView
      observation={{
        ...model,
        state: acceptEvent(model.state, {
          ...first,
          event_id: '00000000-0000-4000-8000-000000000005',
          sequence: 3,
          run_id: 'run-c',
          phase: 'new',
        }),
      }}
    />
  );
  expect(search).toHaveFocus();
  expect(screen.getByRole('combobox', { name: 'Execution' })).toHaveValue('run-a');
  expect(screen.getByRole('button', { name: /external_alias/ })).toBeVisible();
  fireEvent.change(search, { target: { value: 'no match' } });
  expect(screen.getByText('No events match these filters.')).toBeVisible();
});

it('does not present absent billing as zero and explains an empty observation', () => {
  const model = observation();
  model.state = emptyObservation(first);
  render(<ObservationView observation={model} />);
  expect(screen.getByText('Waiting for execution events')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Read recorded facts' })).not.toBeInTheDocument();
});

it('provides translated control names in French', async () => {
  await i18n.changeLanguage('fr');
  render(<ObservationView observation={observation()} />);
  await userEvent.click(screen.getByRole('tab', { name: 'Événements' }));
  await userEvent.click(screen.getByText('Filtrer les événements', { selector: 'summary span' }));
  expect(screen.getByRole('combobox', { name: 'Exécution' })).toBeVisible();
  expect(screen.getByRole('searchbox', { name: 'Filtrer les événements' })).toBeVisible();
  expect(screen.getByRole('button', { name: 'Lire les faits enregistrés' })).toBeVisible();
});

it.each(['', ' ', 'NaN', 'Infinity', '0x10', '-1', null])(
  'does not invent a billed amount from an invalid value %j',
  async cost => {
    const section = { total: 0, rows: [], truncated: false };
    const result: RunHistory = {
      schema_version: 1,
      run_id: 'run-a',
      read_at: first.observed_at,
      billing: { billed_cost_eur: cost },
      invocations: section,
      calls: section,
      decisions: section,
      actions: section,
      consultations: section,
    };
    render(<RecordedFacts runId="run-a" readRun={async () => result} enabled />);
    await userEvent.click(screen.getByRole('button', { name: 'Read recorded facts' }));
    expect(await screen.findByText(en.chat.debug_panel.observation.unknown)).toBeVisible();
    expect(screen.queryByText(/€|EUR/)).not.toBeInTheDocument();
  }
);

it.each(['0.000000', '0E-6', '0.363456'])('shows a captured decimal amount %s', async cost => {
  const section = { total: 0, rows: [], truncated: false };
  const result: RunHistory = {
    schema_version: 1,
    run_id: 'run-a',
    read_at: first.observed_at,
    billing: { billed_cost_eur: cost },
    invocations: section,
    calls: section,
    decisions: section,
    actions: section,
    consultations: section,
  };
  render(<RecordedFacts runId="run-a" readRun={async () => result} enabled />);
  await userEvent.click(screen.getByRole('button', { name: 'Read recorded facts' }));
  expect(await screen.findByText(`€${Number(cost).toFixed(6)}`)).toBeVisible();
});

it('draws a recorded family only once the reader opens it', async () => {
  const user = userEvent.setup();
  const empty = { total: 0, rows: [], truncated: false };
  const result: RunHistory = {
    schema_version: 1,
    run_id: 'run-a',
    read_at: first.observed_at,
    billing: null,
    invocations: empty,
    calls: {
      total: 1,
      truncated: false,
      rows: [{ id: 'call-1', node_name: 'response', model_name: 'served-revision' }],
    },
    decisions: empty,
    actions: empty,
    consultations: empty,
  };
  render(<RecordedFacts runId="run-a" readRun={async () => result} enabled />);
  await user.click(screen.getByRole('button', { name: 'Read recorded facts' }));
  const family = await screen.findByText(en.chat.debug_panel.observation.calls);
  // Closed means unmounted: the family states its total, its rows wait for the reader.
  expect(screen.queryByText('served-revision')).toBeNull();
  await user.click(family);
  expect(screen.getByText('served-revision')).toBeVisible();
});

it('keeps the keyboard inside the invocation after expanding its last page', async () => {
  const restore = emulateChromeBlur();
  try {
    const model = observation();
    for (let sequence = 2; sequence <= 61; sequence++) {
      model.state = acceptEvent(model.state, {
        ...first,
        sequence,
        phase: `step-${sequence}`,
        event_id: `00000000-0000-4000-8000-${String(sequence + 100).padStart(12, '0')}`,
      });
    }
    render(<ObservationView observation={model} />);
    await userEvent.click(screen.getByRole('tab', { name: 'Events' }));
    expect(screen.queryByRole('button', { name: /step-61/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Show.*more events/ }));
    expect(screen.getByRole('button', { name: /step-61/ })).toBeVisible();
    expect(
      screen.getByRole('region', { name: 'Invocation 1' }).contains(document.activeElement)
    ).toBe(true);
  } finally {
    restore();
  }
});
