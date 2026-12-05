import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { I18nextProvider } from 'react-i18next';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { ObservationEventSchema, type ObservationEvent } from '../contract';
import { runTimeline } from '../timeline';
import { ExecutionOverview } from '../ExecutionOverview';
vi.mock('react-i18next', async original => await original<typeof import('react-i18next')>());
const i18n = createInstance();
const seed = ObservationEventSchema.parse(
  JSON.parse(readFileSync(resolve('../api/tests/fixtures/debug_observation.json'), 'utf8'))[0]
);
beforeAll(async () => {
  await i18n.init({
    lng: 'en',
    resources: { en: { translation: en }, fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
});
function fact(sequence: number, patch: Partial<ObservationEvent>): ObservationEvent {
  return {
    ...seed,
    event_id: `00000000-0000-4000-8000-${String(sequence).padStart(12, '0')}`,
    sequence,
    ...patch,
  };
}

const measureKey = 'chat.debug_panel.observation.measures.';
const viewKey = 'chat.debug_panel.observation.views.';

function measuredExecution(): ObservationEvent[] {
  return [
    fact(1, { kind: 'node', phase: 'slow_node', operation_id: 'node-1', elapsed_ms: 8000 }),
    fact(2, { kind: 'node', phase: 'fast_node', operation_id: 'node-2', elapsed_ms: 500 }),
    fact(3, {
      kind: 'llm',
      phase: 'slow_model',
      operation_id: 'model-1',
      parent_id: 'node-1',
      elapsed_ms: 800,
      data: {
        settled: false,
        provider: 'compatible-vendor',
        requested_model: 'configured-alias',
        model_name: 'served-revision',
        tokens_in: 40,
        tokens_out: 8,
        tokens_cache: 12,
        tokens_cache_write: 2,
        cost_eur: '0.002',
      },
    }),
    fact(4, {
      kind: 'llm',
      phase: 'fast_model',
      operation_id: 'model-2',
      parent_id: 'node-2',
      elapsed_ms: 50,
      data: {
        settled: false,
        provider: 'another-provider',
        requested_model: 'second-model',
        tokens_in: 5,
        tokens_out: 1,
        tokens_cache: 0,
        tokens_cache_write: 0,
        cost_eur: '0.0001',
      },
    }),
    fact(5, { kind: 'tool', phase: 'slow_tool', operation_id: 'tool-1', elapsed_ms: 9000 }),
  ];
}

it.each(['en', 'fr'])(
  'filters every comparison independently without changing the execution (%s)',
  async language => {
    await i18n.changeLanguage(language);
    const user = userEvent.setup();
    const events = measuredExecution();
    const { rerender } = render(
      <I18nextProvider i18n={i18n}>
        <ExecutionOverview timeline={runTimeline(events, seed.run_id)} />
      </I18nextProvider>
    );
    for (const [mode, nodeMaximum, modelMaximum] of [
      ['duration', 8000, 800],
      ['tokens', 40, 40],
      ['euros', 0.002, 0.002],
    ] as const) {
      await user.click(screen.getByRole('tab', { name: i18n.t(viewKey + mode) }));
      const view = within(screen.getByRole('region', { name: i18n.t(viewKey + mode) }));
      expect(view.getByRole('button', { name: i18n.t(measureKey + 'filter.all') })).toHaveAttribute(
        'aria-pressed',
        'true'
      );
      const nodes = view.getByRole('button', { name: i18n.t(measureKey + 'filter.node') });
      nodes.focus();
      await user.keyboard('{Enter}');
      expect(nodes).toHaveFocus();
      expect(nodes).toHaveAttribute('aria-pressed', 'true');
      await user.keyboard(' ');
      expect(nodes).toHaveAttribute('aria-pressed', 'true');
      expect(screen.getByText(/0[,.]0021/)).toBeVisible();
      expect(view.getAllByRole('meter').map(meter => meter.getAttribute('aria-label'))).toEqual([
        'Slow node',
        'Fast node',
      ]);
      expect(view.getAllByRole('meter')[0]).toHaveAttribute('aria-valuemax', String(nodeMaximum));
      const nodeRows = view
        .getAllByRole('listitem')
        .filter(item => within(item).queryByRole('meter'));
      for (const [index, model] of ['configured-alias', 'second-model'].entries()) {
        const row = within(nodeRows[index]);
        expect(row.getByText(model, { exact: true })).toBeVisible();
        expect(row.getByText(index === 0 ? 'compatible-vendor' : 'another-provider')).toBeVisible();
      }
      await user.click(view.getByRole('button', { name: i18n.t(measureKey + 'filter.llm') }));
      expect(view.getAllByRole('meter').map(meter => meter.getAttribute('aria-label'))).toEqual([
        'Slow model',
        'Fast model',
      ]);
      expect(view.getAllByRole('meter')[0]).toHaveAttribute('aria-valuemax', String(modelMaximum));
      const modelRow = within(view.getAllByRole('listitem')[0]);
      expect(modelRow.getByText('compatible-vendor')).toBeVisible();
      expect(modelRow.getByText('configured-alias')).toBeVisible();
      expect(modelRow.getByText('served-revision')).toBeVisible();
      if (mode === 'tokens') {
        await user.selectOptions(
          view.getByRole('combobox', { name: i18n.t(measureKey + 'chooseTokens') }),
          'cacheReadTokens'
        );
        expect(view.getAllByRole('meter')[0]).toHaveAttribute('aria-valuenow', '12');
      }
      if (mode !== 'euros') await user.click(nodes);
    }
    await user.click(screen.getByRole('tab', { name: i18n.t(viewKey + 'duration') }));
    expect(
      screen.getByRole('button', { name: i18n.t(measureKey + 'filter.node') })
    ).toHaveAttribute('aria-pressed', 'true');
    rerender(
      <I18nextProvider i18n={i18n}>
        <ExecutionOverview
          timeline={runTimeline(
            [
              ...events,
              fact(6, {
                kind: 'llm',
                phase: 'new_model',
                operation_id: 'model-3',
                elapsed_ms: 20000,
              }),
            ],
            seed.run_id
          )}
        />
      </I18nextProvider>
    );
    expect(screen.getAllByRole('meter')).toHaveLength(2);
    await user.click(screen.getByRole('button', { name: i18n.t(measureKey + 'filter.all') }));
    expect(screen.getAllByRole('meter')).toHaveLength(6);
    await user.click(screen.getByRole('tab', { name: i18n.t(viewKey + 'euros') }));
    expect(screen.getByRole('button', { name: i18n.t(measureKey + 'filter.llm') })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
  }
);

it('filters before pagination and honestly displays an empty selection', async () => {
  await i18n.changeLanguage('en');
  const user = userEvent.setup();
  const models = Array.from({ length: 61 }, (_, index) =>
    fact(index + 1, {
      kind: 'llm',
      phase: 'model',
      operation_id: `model-${index}`,
      elapsed_ms: 100,
    })
  );
  const node = fact(62, {
    kind: 'node',
    phase: 'last_node',
    operation_id: 'last-node',
    elapsed_ms: 1,
  });
  const { rerender } = render(
    <I18nextProvider i18n={i18n}>
      <ExecutionOverview timeline={runTimeline([...models, node], seed.run_id)} />
    </I18nextProvider>
  );
  await user.click(screen.getByRole('tab', { name: 'Durations' }));
  expect(screen.getAllByRole('meter')).toHaveLength(60);
  await user.click(screen.getByRole('button', { name: i18n.t(measureKey + 'filter.node') }));
  expect(screen.getByRole('meter', { name: 'Last node' })).toHaveAttribute('aria-valuemax', '1');
  rerender(
    <I18nextProvider i18n={i18n}>
      <ExecutionOverview timeline={runTimeline(models, seed.run_id)} />
    </I18nextProvider>
  );
  expect(screen.queryByRole('meter')).not.toBeInTheDocument();
  expect(screen.getByText(i18n.t(measureKey + 'noMeasurement'))).toBeVisible();
});
it.each(['en', 'fr'])(
  'shows measured work and makes inputs and decisions readable safely (%s)',
  async language => {
    await i18n.changeLanguage(language);
    const timeline = runTimeline(
      [
        fact(1, {
          kind: 'llm',
          phase: 'planner',
          status: 'success',
          elapsed_ms: 1250,
          data: {
            settled: false,
            cost_eur: '0.002',
            tokens_in: 100,
            tokens_out: 20,
            model_name: 'fixture-model',
          },
        }),
        fact(2, {
          kind: 'node',
          phase: 'router',
          status: 'completed',
          data: {
            i18n_key: 'router_decision',
            facts: {
              query_intelligence: { route_to: 'react' },
              context: '<img src=x onerror=alert(1)>',
              completed_steps: ['Calendar found'],
            },
          },
        }),
      ],
      seed.run_id
    );
    render(
      <I18nextProvider i18n={i18n}>
        <ExecutionOverview timeline={timeline} />
      </I18nextProvider>
    );
    expect(screen.getByText('fixture-model')).toBeVisible();
    expect(screen.getAllByText(/1[,.]25 s/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/<img/)).not.toBeInTheDocument();
    const label = i18n.t('execution.steps.router_decision');
    await userEvent.click(screen.getByRole('button', { name: new RegExp(label) }));
    expect(screen.getByText(/<img/)).toBeVisible();
    expect(document.querySelector('img')).toBeNull();
    // A small nested decision opens on arrival, on its own labelled fold.
    expect(
      screen.getByText(i18n.t('chat.debug_panel.observation.fields.query_intelligence'), {
        selector: 'summary span',
      })
    ).toBeVisible();
    expect(screen.getByText('react')).toBeVisible();
    expect(screen.getByText('Calendar found')).toBeVisible();
  }
);

it.each([
  ['en', 1, '1 model call has no captured accounting record. Totals are partial.'],
  ['en', 2, '2 model calls have no captured accounting record. Totals are partial.'],
  ['fr', 1, '1 appel modèle sans comptabilisation captée. Les totaux sont partiels.'],
  ['fr', 2, '2 appels modèle sans comptabilisation captée. Les totaux sont partiels.'],
])('says in %s that %i model call(s) left no accounting record', async (language, calls, text) => {
  await i18n.changeLanguage(language);
  // A call whose accounting never arrived carries no settled record of its own.
  const events = Array.from({ length: calls }, (_, index) =>
    fact(index + 1, {
      kind: 'llm',
      phase: `model_${index}`,
      operation_id: `model-${index}`,
      elapsed_ms: 100,
      data: { requested_model: 'configured-alias' },
    })
  );
  render(
    <I18nextProvider i18n={i18n}>
      <ExecutionOverview timeline={runTimeline(events, seed.run_id)} />
    </I18nextProvider>
  );
  expect(screen.getByText(text, { exact: true })).toBeVisible();
});

function renderSteps(events: ObservationEvent[]) {
  return render(
    <I18nextProvider i18n={i18n}>
      <ExecutionOverview timeline={runTimeline(events, seed.run_id)} />
    </I18nextProvider>
  );
}

it('tells, once a step opens, every loss its copy carries, counted from the markers', async () => {
  await i18n.changeLanguage('en');
  const user = userEvent.setup();
  renderSteps([
    fact(1, {
      kind: 'node',
      phase: 'partial_step',
      operation_id: 'node-partial',
      availability: 'partial',
      data: {
        prompt: { __cut__: { head: 'The start', tail: 'the end', omitted: 1200 } },
        rows: [{ title: 'kept' }, { __omitted__: 3 }],
        api_key: { __redacted__: 'credential' },
        attachment: { __opaque__: 'binary' },
      },
    }),
  ]);
  const notice =
    'Partial capture: 1 text cut · 1,200 characters left out · 3 items left out · ' +
    '1 value masked · 1 value unreadable. Each cut is marked where it happened.';
  // Folded, the card says nothing yet: the notice belongs to the step's details.
  expect(screen.queryByText(notice)).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: /partial_step/ }));
  expect(screen.getByText(notice, { exact: true })).toBeVisible();
});

it.each<[ObservationEvent['data'], string]>([
  [{ settled: false }, 'Partial detail: this step was not copied whole.'],
  [
    { archived: true },
    'Detail not kept after the panel closed: only technical markers are archived.',
  ],
])('says why a partial step has no detail to count (%j)', async (data, notice) => {
  await i18n.changeLanguage('en');
  const user = userEvent.setup();
  renderSteps([
    fact(1, {
      kind: 'node',
      phase: 'thin_step',
      operation_id: 'node-thin',
      availability: 'unavailable',
      data,
    }),
  ]);
  await user.click(screen.getByRole('button', { name: /thin_step/ }));
  expect(screen.getByText(notice, { exact: true })).toBeVisible();
});

it('lists sixty steps, then shows the rest on demand and says how many remain', async () => {
  await i18n.changeLanguage('en');
  const user = userEvent.setup();
  renderSteps(
    Array.from({ length: 61 }, (_, index) =>
      fact(index + 1, {
        kind: 'node',
        phase: `step_${index + 1}`,
        operation_id: `node-${index + 1}`,
        elapsed_ms: 10,
      })
    )
  );
  expect(screen.getByText('step_60')).toBeVisible();
  expect(screen.queryByText('step_61')).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Show more steps (1 remaining)' }));
  expect(screen.getByText('step_61')).toBeVisible();
  expect(screen.queryByRole('button', { name: /Show more steps/ })).not.toBeInTheDocument();
});
