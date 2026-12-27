/**
 * The JEV screen's statistics (ADR-374): the share a threshold concludes, read from the
 * buckets as the slider moves; what the window says of each usage, in sight on its row;
 * a window with no decision says so; a gate whose unapplied answers the existing
 * processing decides
 * says how many it confirmed at the threshold being read; a usage that counts its own
 * work shows each sum under its name; every figure carries a name.
 *
 * The i18n stub here renders interpolations (`key {json}`): the figures ARE the
 * interpolated values, and the global stub would echo the key alone.
 */
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';
import { fireEvent } from '@testing-library/react';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import apiClient from '@/lib/api-client';
import type {
  JevGateStatistics,
  JevSettings,
  JevStatisticsResponse,
  JevUsageStatistics,
  JevUsageStatus,
} from '@/types/jev';
import AdminJevSection from '../AdminJevSection';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
    i18n: { language: 'en' },
  }),
}));

const endpoint = '/admin/llm-config/jev';
const statisticsEndpoint = '/admin/llm-config/jev/statistics?days=30';
const PREFIX = 'settings.admin.jev.statistics';
const FOLD = /settings\.admin\.jev\.details\.toggle/;

let chartBounds: MockInstance<HTMLElement['getBoundingClientRect']>;
beforeEach(() => {
  vi.restoreAllMocks();
  const original = HTMLElement.prototype.getBoundingClientRect;
  chartBounds = vi
    .spyOn(HTMLElement.prototype, 'getBoundingClientRect')
    .mockImplementation(function (this: HTMLElement): DOMRect {
      return this.classList.contains('recharts-responsive-container')
        ? new DOMRect(0, 0, 640, 320)
        : original.call(this);
    });
});
afterEach(() => chartBounds.mockRestore());

function emailStatus(): JevUsageStatus {
  return {
    usage: 'email_classification',
    label_key: 'settings.admin.jev.usages.email_classification',
    llm_type: 'jev_email_classification',
    enabled: true,
    effective: true,
    readiness: 'ready',
    observes: false,
    qualified: true,
    gates: [
      {
        key: 'priority',
        kind: 'choice_concentration',
        scope: 'each',
        default: 0.8,
        minimum: 0.5,
        maximum: 1,
        value: 0.8,
      },
    ],
  };
}

function observingStatus(): JevUsageStatus {
  return {
    usage: 'story_repeat',
    label_key: 'settings.admin.jev.usages.story_repeat',
    llm_type: 'jev_story_repeat',
    enabled: true,
    effective: true,
    readiness: 'ready',
    observes: true,
    qualified: true,
    gates: [],
  };
}

function pinStatus(): JevUsageStatus {
  return {
    usage: 'memory_pin',
    label_key: 'settings.admin.jev.usages.memory_pin',
    llm_type: 'jev_memory_pin',
    enabled: true,
    effective: true,
    readiness: 'ready',
    observes: false,
    qualified: true,
    gates: [
      {
        key: 'lasting',
        kind: 'probability',
        scope: 'each',
        default: 0.35,
        minimum: 0,
        maximum: 1,
        value: 0.35,
      },
    ],
  };
}

/** A usage whose gate hands back to an existing processing that then decides. */
function presenceStatus(): JevUsageStatus {
  return {
    usage: 'memory_reference_presence',
    label_key: 'settings.admin.jev.usages.memory_reference_presence',
    llm_type: 'jev_memory_reference_presence',
    enabled: true,
    effective: true,
    readiness: 'ready',
    observes: false,
    qualified: true,
    gates: [
      {
        key: 'absence',
        kind: 'choice_confidence',
        scope: 'each',
        default: 0.99,
        minimum: 0.5,
        maximum: 1,
        value: 0.99,
      },
    ],
  };
}

function buckets(entries: Record<number, number>): number[] {
  const list = new Array<number>(101).fill(0);
  for (const [bucket, count] of Object.entries(entries)) list[Number(bucket)] = count;
  return list;
}

function priority(entries: Record<number, number>): JevGateStatistics {
  return {
    key: 'priority',
    kind: 'choice_concentration',
    threshold: 0.8,
    buckets: buckets(entries),
    // Nothing decides in place of an uncertain label: the server sends no agreement.
    agreement: null,
  };
}

/** The absence gate: what JEV judged, and what the extractor found when it was refused. */
function absence(
  judged: Record<number, number>,
  agreed: Record<number, number>,
  disagreed: Record<number, number>
): JevGateStatistics {
  return {
    key: 'absence',
    kind: 'choice_confidence',
    threshold: 0.99,
    buckets: buckets(judged),
    agreement: { agreed: buckets(agreed), disagreed: buckets(disagreed) },
  };
}

function usageStatistics(over: Partial<JevUsageStatistics>): JevUsageStatistics {
  return {
    usage: 'email_classification',
    calls: 0,
    cost_eur: 0,
    latency_p50_ms: null,
    outcomes: {},
    operations: 0,
    concluded: 0,
    tallies: {},
    gates: [],
    ...over,
  };
}

/** The window's totals are the server's: the fixture states them as the server would. */
function serve(
  usages: JevUsageStatus[],
  stats: JevUsageStatistics[] | Error,
  totals: Partial<Pick<JevStatisticsResponse, 'calls' | 'cost_eur' | 'operations'>> = {}
): MockInstance<typeof apiClient.get> {
  const settings: JevSettings = { enabled: true, usages };
  const response: JevStatisticsResponse | Error =
    stats instanceof Error
      ? stats
      : {
          days: 30,
          since: '2026-10-10',
          calls: 0,
          cost_eur: 0,
          operations: 0,
          ...totals,
          usages: stats,
        };
  return vi.spyOn(apiClient, 'get').mockImplementation(async requested => {
    if (requested === endpoint) return settings;
    if (requested === statisticsEndpoint) {
      if (response instanceof Error) throw response;
      return response;
    }
    throw new Error(`Unexpected request: ${requested}`);
  });
}

describe('JEV statistics', () => {
  it('states the share the stored threshold concludes, read from the buckets', async () => {
    serve([emailStatus()], [usageStatistics({ gates: [priority({ 79: 1, 80: 3 })] })]);
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    expect(await screen.findByText(/"share":"75%"/)).toHaveTextContent('"count":4');
  });

  it('follows the slider before anything is saved', async () => {
    serve([emailStatus()], [usageStatistics({ gates: [priority({ 79: 1, 80: 3 })] })]);
    vi.spyOn(apiClient, 'patch').mockReturnValue(new Promise(() => {}));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    const slider = await screen.findByRole('slider', {
      name: /settings\.admin\.jev\.thresholds\.sliderLabel/,
    });
    slider.focus();
    fireEvent.keyDown(slider, { key: 'ArrowLeft' });
    // At 0.79 the judgement in bucket 79 concludes too: four of four.
    expect(await screen.findByText(/"share":"100%"/)).toBeInTheDocument();
  });

  it('says a gate judged nothing rather than drawing an empty chart', async () => {
    serve([emailStatus()], [usageStatistics({ gates: [priority({})] })]);
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    expect(await screen.findByText(`${PREFIX}.noJudgement`)).toBeInTheDocument();
    expect(screen.queryByText(`${PREFIX}.distribution`)).not.toBeInTheDocument();
  });

  it('names the distribution figure of a gate once unfolded', async () => {
    serve([emailStatus()], [usageStatistics({ gates: [priority({ 80: 3 })] })]);
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    await user.click(await screen.findByText(`${PREFIX}.distribution`));
    expect(screen.getByRole('figure', { name: `${PREFIX}.chartConfidence` })).toBeInTheDocument();
  });

  it('states what the existing processing confirmed among what the threshold would let through', async () => {
    serve(
      [presenceStatus()],
      [
        usageStatistics({
          usage: 'memory_reference_presence',
          gates: [
            absence({ 99: 5, 95: 4, 90: 4, 70: 6 }, { 95: 4, 90: 2, 70: 1 }, { 90: 2, 70: 5 }),
          ],
        }),
      ]
    );
    vi.spyOn(apiClient, 'patch').mockReturnValue(new Promise(() => {}));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    // At 0.99 every answer the gate applies was applied: the extractor decided none of them.
    const line = await screen.findByText(/statistics\.fallback\.noneAtThreshold \{"total":"14"\}/);
    expect(line).toBeVisible();
    // The figure names its reference: which processing decides here, and what confirms.
    expect(line).toHaveTextContent(
      'settings.admin.jev.fallbackBasis.memory_reference_presence.absence'
    );
    const slider = screen.getByRole('slider', {
      name: /settings\.admin\.jev\.thresholds\.sliderLabel/,
    });
    slider.focus();
    fireEvent.keyDown(slider, { key: 'PageDown' });
    // At 0.89 the threshold would let through the eight answers scored 0.90 and 0.95: six confirmed.
    expect(
      await screen.findByText(
        /statistics\.fallback\.confirmed \{"share":"75%","agreed":"6","compared":"8"\}/
      )
    ).toBeVisible();
    await user.click(screen.getByText(`${PREFIX}.distribution`));
    expect(screen.getByRole('figure', { name: `${PREFIX}.fallback.chart` })).toBeInTheDocument();
  });

  it('says a compared gate has no comparison yet, and draws no empty figure', async () => {
    serve(
      [presenceStatus()],
      [
        usageStatistics({
          usage: 'memory_reference_presence',
          gates: [absence({ 99: 5 }, {}, {})],
        }),
      ]
    );
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    // The sentence stands with its reference: what would be compared, once something is.
    const line = await screen.findByText(`${PREFIX}.fallback.none`, { exact: false });
    expect(line).toBeVisible();
    expect(line).toHaveTextContent(
      'settings.admin.jev.fallbackBasis.memory_reference_presence.absence'
    );
    await user.click(screen.getByText(`${PREFIX}.distribution`));
    expect(
      screen.queryByRole('figure', { name: `${PREFIX}.fallback.chart` })
    ).not.toBeInTheDocument();
  });

  it('says nothing of an agreement for a gate nothing decides in place of', async () => {
    serve([emailStatus()], [usageStatistics({ gates: [priority({ 79: 1, 80: 3 })] })]);
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    expect(await screen.findByText(/"share":"75%"/)).toBeVisible();
    expect(screen.queryByText(/statistics\.fallback\./)).not.toBeInTheDocument();
    expect(screen.queryByText(/fallbackBasis/)).not.toBeInTheDocument();
  });

  it('reads a probability gate in its own words: both sides decide, nothing hands back', async () => {
    const lasting: JevGateStatistics = {
      key: 'lasting',
      kind: 'probability',
      threshold: 0.35,
      buckets: buckets({ 6: 1, 34: 1, 35: 1, 95: 1 }),
      agreement: null,
    };
    serve([pinStatus()], [usageStatistics({ usage: 'memory_pin', gates: [lasting] })]);
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    // Buckets 35 and 95 reach the 0.35 threshold: the condition holds for two of four.
    expect(
      await screen.findByText(/statistics\.shareProbability \{.*"share":"50%"/)
    ).toBeInTheDocument();
    expect(screen.getByText('settings.admin.jev.thresholds.probabilityHelp')).toBeInTheDocument();
    expect(screen.queryByText('settings.admin.jev.thresholds.marginHelp')).not.toBeInTheDocument();
    await user.click(await screen.findByText(`${PREFIX}.distribution`));
    expect(screen.getByRole('figure', { name: `${PREFIX}.chartProbability` })).toBeInTheDocument();
  });

  it('puts what the window says of a usage on its row: asked, concluded, cost', async () => {
    serve(
      [emailStatus(), { ...emailStatus(), usage: 'event_classification', gates: [] }],
      [
        usageStatistics({
          calls: 14,
          cost_eur: 0.004,
          outcomes: { classified: 7, uncertain: 4, timeout: 1 },
          operations: 12,
          concluded: 7,
        }),
        usageStatistics({ usage: 'event_classification' }),
      ]
    );
    renderWithProviders(<AdminJevSection lng="en" />);
    const [asked, idle] = await screen.findAllByRole('group', {
      name: /settings\.admin\.jev\.usages\.email_classification/,
    });
    // Nothing is unfolded: the row itself says it.
    expect(
      within(asked).getByText(/summary\.operations \{"count":12,"formatted":"12"\}/)
    ).toBeVisible();
    expect(within(asked).getByText(/summary\.concluded \{"share":"58%"\}/)).toBeVisible();
    expect(within(asked).getByText('€0.0040')).toBeVisible();
    expect(within(idle).getByText('settings.admin.jev.summary.none')).toBeVisible();
    // The switch is described by that line: a screen reader hears it with the usage.
    const control = within(asked).getByRole('switch');
    const described = control.getAttribute('aria-describedby');
    expect(described && document.getElementById(described)).toHaveTextContent(/summary\.concluded/);
  });

  it('shows what a usage counted of its own work, each sum under its name', async () => {
    serve(
      [emailStatus()],
      [
        usageStatistics({
          // The server's order, zeros included: nothing counted is a fact of the period.
          tallies: { added_facts: 1204, passing_facts_recalled: 0, safety_alerts: 3 },
        }),
      ]
    );
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    const sums = await screen.findByRole('group', { name: new RegExp(`${PREFIX}\\.talliesTitle`) });
    expect(within(sums).getByText(`${PREFIX}.talliesHelp`)).toBeVisible();
    const names = within(sums)
      .getAllByRole('term')
      .map(term => term.textContent);
    expect(names).toEqual([
      `${PREFIX}.tallies.added_facts`,
      `${PREFIX}.tallies.passing_facts_recalled`,
      `${PREFIX}.tallies.safety_alerts`,
    ]);
    const figures = within(sums)
      .getAllByRole('definition')
      .map(figure => figure.textContent);
    expect(figures).toEqual(['1,204', '0', '3']);
  });

  it('names a sum it has no words for as the server names it', async () => {
    serve([emailStatus()], [usageStatistics({ tallies: { a_newer_sum: 2 } })]);
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    const sums = await screen.findByRole('group', { name: new RegExp(`${PREFIX}\\.talliesTitle`) });
    expect(within(sums).getByRole('term')).toHaveTextContent('a_newer_sum');
    expect(within(sums).getByRole('definition')).toHaveTextContent('2');
  });

  it('draws no block of sums for a usage that declares none', async () => {
    serve([emailStatus()], [usageStatistics({ calls: 3 })]);
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    await user.click(await screen.findByText(FOLD));
    expect(await screen.findByText(`${PREFIX}.calls`)).toBeVisible();
    expect(screen.queryByText(`${PREFIX}.talliesTitle`)).not.toBeInTheDocument();
  });

  it('counts an observing usage’s kept answers as observed, never as concluded', async () => {
    serve(
      [observingStatus()],
      [
        usageStatistics({
          usage: 'story_repeat',
          calls: 5,
          outcomes: { observed: 4, timeout: 1 },
          operations: 5,
          concluded: 4,
        }),
      ]
    );
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    expect(await screen.findByText(/summary\.observed \{"share":"80%"\}/)).toBeVisible();
    expect(screen.queryByText(/summary\.concluded/)).not.toBeInTheDocument();
    await user.click(screen.getByText(FOLD));
    expect(
      screen.getByText(
        /statistics\.observedLine \{"concluded":"4","operations":"5","share":"80%"\}/
      )
    ).toBeVisible();
  });

  it('reads a usage observing through its own gates as an observation, never as a decision', async () => {
    // Nothing of it is applied: its threshold only says what a position would apply, and
    // its answers stand beside what LIA decided itself.
    const gate = {
      key: 'repeat',
      kind: 'margin',
      scope: 'each',
      default: 0.3,
      minimum: 0.02,
      maximum: 0.5,
      value: 0.3,
    } as const;
    serve(
      [
        {
          ...presenceStatus(),
          usage: 'story_repeat',
          label_key: 'settings.admin.jev.usages.story_repeat',
          observes: true,
          gates: [gate],
        },
      ],
      [
        usageStatistics({
          usage: 'story_repeat',
          calls: 20,
          outcomes: { observed: 20 },
          operations: 20,
          concluded: 20,
          gates: [
            {
              key: 'repeat',
              kind: 'margin',
              threshold: 0.3,
              buckets: buckets({ 3: 18, 7: 2 }),
              agreement: { agreed: buckets({ 3: 18 }), disagreed: buckets({ 7: 2 }) },
            },
          ],
        }),
      ]
    );
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    expect(await screen.findByText(/summary\.observed \{"share":"100%"\}/)).toBeVisible();
    expect(screen.getByRole('region', { name: /families\.observation/ })).toBeInTheDocument();
    await user.click(screen.getByText(FOLD));
    expect(screen.getByText('settings.admin.jev.thresholds.observesHelp')).toBeVisible();
    expect(screen.queryByText('settings.admin.jev.thresholds.help')).not.toBeInTheDocument();
    const line = screen.getByText(
      /statistics\.fallback\.confirmed \{"share":"90%","agreed":"18","compared":"20"\}/
    );
    expect(line).toHaveTextContent('settings.admin.jev.fallbackBasis.story_repeat.repeat');
    expect(screen.getByText(/statistics\.observedLine/)).toBeVisible();
  });

  it('states the screen’s totals from the server’s own figures', async () => {
    serve(
      [emailStatus(), { ...observingStatus(), enabled: false, effective: false }],
      [usageStatistics({ operations: 12, concluded: 7, cost_eur: 0.004 })],
      { calls: 1500, cost_eur: 1.0312, operations: 1234 }
    );
    renderWithProviders(<AdminJevSection lng="en" />);
    expect(await screen.findByText(/overview\.activeValue \{"active":1,"total":2\}/)).toBeVisible();
    // 1,234 and €1.0312 are the response's totals: no row of this fixture adds up to them.
    expect(await screen.findByText('1,234')).toBeVisible();
    expect(screen.getByText('€1.0312')).toBeVisible();
    expect(screen.getByText(/overview\.window \{"count":30\}/)).toBeVisible();
  });

  it('says a window without decision has none, and names the outcome figure when it has', async () => {
    serve(
      [emailStatus(), { ...emailStatus(), usage: 'event_classification', gates: [] }],
      [
        usageStatistics({ calls: 0 }),
        usageStatistics({
          usage: 'event_classification',
          calls: 4,
          cost_eur: 0.0012,
          latency_p50_ms: 180,
          outcomes: { classified: 3, uncertain: 1 },
          operations: 4,
          concluded: 3,
        }),
      ]
    );
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    const folds = await screen.findAllByText(FOLD);
    await user.click(folds[0]);
    expect(await screen.findByText(`${PREFIX}.noDecision`)).toBeInTheDocument();
    await user.click(folds[1]);
    expect(screen.getByRole('figure', { name: `${PREFIX}.outcomesTitle` })).toBeInTheDocument();
    expect(screen.getByText(/"value":"180"/)).toBeInTheDocument();
    expect(
      screen.getByText(
        /statistics\.concludedLine \{"concluded":"3","operations":"4","share":"75%"\}/
      )
    ).toBeVisible();
  });

  it('says once that the statistics could not be read, and keeps every switch and threshold', async () => {
    serve([emailStatus()], new Error('unavailable'));
    const { user } = renderWithProviders(<AdminJevSection lng="en" />);
    expect(await screen.findByRole('switch', { name: emailStatus().label_key })).toBeChecked();
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(`${PREFIX}.error`));
    // No figure is guessed: the totals read as absent, the row says nothing of the window.
    expect(screen.getAllByText(`${PREFIX}.noValue`)).toHaveLength(2);
    expect(screen.queryByText(/summary\./)).not.toBeInTheDocument();
    await user.click(screen.getByText(FOLD));
    expect(
      screen.getByRole('slider', { name: /settings\.admin\.jev\.thresholds\.sliderLabel/ })
    ).toBeInTheDocument();
    expect(screen.getAllByRole('alert')).toHaveLength(1);
  });
});
