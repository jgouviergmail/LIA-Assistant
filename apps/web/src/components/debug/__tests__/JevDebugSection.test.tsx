import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from '@testing-library/react';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import apiClient, { ApiError } from '@/lib/api-client';
import type { JevCallTrace } from '@/types/jev';
import { JevFeed as Feed } from '../components/sections/JevDebugSection';
import { useJevDebug } from '@/hooks/useJevDebug';
import type { Language } from '@/i18n/settings';
import type { ObservationEvent } from '../contract';
import { archived, readArchive, writeArchive } from '../archive';
import { acceptEvent, emptyObservation, OBSERVATION_MAX_BYTES } from '../state';
import { billingTotals } from '../measurements';
import { acceptLiveJev, emptyLiveJev, JevLiveCall, type LiveJevCalls } from '../jev-live';

/** The discussion the panel shows: its JEV view is the only one read. */
const SCOPE = {
  conversation_id: '00000000-0000-4000-8000-000000000002',
  conversation_revision: 1,
};

function JevFeed({
  lng,
  events,
  live,
}: {
  lng: Language;
  events?: ObservationEvent[];
  live?: LiveJevCalls;
}) {
  const query = useJevDebug(SCOPE);
  return <Feed lng={lng} query={query} events={events} live={live} />;
}

const trace = {
  id: 'call-1',
  run_id: 'meeting-run',
  caller: 'meeting_template_selection',
  usage: 'meeting_template',
  started_at: '2026-09-28T15:00:00Z',
  requested_model: 'jev-1.13.0',
  reported_model: 'jev-1.13.0',
  duration_ms: 251,
  context: {
    text: '<script>alert(1)</script> synthetic context',
    original_characters: 10000,
    omitted_characters: 4000,
  },
  response: {
    choice: 'c1',
    choice_label: 'Medical consultation',
    confidence: 0.99,
    probabilities: [{ key: 'c1', label: 'Medical consultation', probability: 0.999 }],
    omitted_candidates: 11,
  },
  outcome: 'success',
  action: 'selected',
  action_target: 'builtin:medical',
  input_tokens: 300,
  output_tokens: 2,
  cost_eur: 0.000011,
  status_code: null,
} satisfies JevCallTrace;
const page = { calls: [trace], limit: 30, retention_seconds: 3600 };
const key = (name: string) => `chat.debug_panel.jev.${name}`;

function cachedEvent(index: number, overrides: Partial<ObservationEvent> = {}): ObservationEvent {
  return {
    schema_version: 1,
    event_id: `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`,
    producer_id: '00000000-0000-4000-8000-0000000000ab',
    sequence: index + 1,
    conversation_id: '00000000-0000-4000-8000-0000000000cd',
    conversation_revision: 0,
    // Read during the turn whose call ``trace`` records: both show under that turn.
    run_id: trace.run_id,
    stream_id: 'stream',
    observed_at: '2026-12-04T10:15:00Z',
    kind: 'snapshot',
    phase: 'jev_classification_cache',
    operation_id: null,
    parent_id: null,
    status: 'completed',
    elapsed_ms: null,
    availability: 'observed',
    data: {
      source: 'cache',
      name: `Cached appointment ${index}`,
      usage: 'event_classification',
      input: { summary: `Cached appointment ${index}` },
      result: { category: 'personal', evaluated_at: '2026-12-04T10:13:00Z' },
      tokens_in: 0,
      tokens_out: 0,
      cost_eur: '0',
    },
    ...overrides,
  };
}

beforeEach(() => vi.restoreAllMocks());
afterEach(() => vi.useRealTimers());

describe('JEV debug feed independent of chat turns', () => {
  it('distinguishes missed live calls from calls removed by local retention', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({ ...page, calls: [] });
    const first = acceptLiveJev(emptyLiveJev, trace, OBSERVATION_MAX_BYTES);
    const second = acceptLiveJev(first, { ...trace, id: 'new-call' }, 1);
    renderWithProviders(<JevFeed lng="en" live={{ ...second, dropped: 2 }} />);
    expect(await screen.findAllByRole('article')).toHaveLength(1);
    expect(screen.getByText('chat.debug_panel.observation.losses')).toBeVisible();
    expect(screen.getByText('chat.debug_panel.observation.evicted')).toBeVisible();
  });
  it('groups the calls by chat turn, the newest first, as the execution view does', async () => {
    const older: JevCallTrace = {
      ...trace,
      id: 'older-call',
      run_id: 'older-turn',
      started_at: '2026-09-28T14:00:00Z',
      response: null,
      responses: { selection: trace.response },
      decision_labels: { selection: 'Older turn decision' },
    };
    const newer: JevCallTrace = {
      ...trace,
      id: 'newer-call',
      run_id: 'newer-turn',
      started_at: '2026-09-28T16:00:00Z',
      response: null,
      responses: { selection: trace.response },
      decision_labels: { selection: 'Newer turn decision' },
    };
    const read = cachedEvent(1, { run_id: 'older-turn', observed_at: '2026-09-28T14:00:01Z' });
    vi.spyOn(apiClient, 'get').mockResolvedValue({ ...page, calls: [older, newer] });
    const { user } = renderWithProviders(<JevFeed lng="en" events={[read]} />);
    const turns = await screen.findByRole('combobox', { name: key('turn') });
    // One option per turn, the newest first and shown.
    expect(
      within(turns)
        .getAllByRole('option')
        .map(option => option.getAttribute('value'))
    ).toEqual(['newer-turn', 'older-turn']);
    expect(screen.getAllByRole('article')).toHaveLength(1);
    expect(screen.getByText('Newer turn decision')).toBeVisible();
    expect(screen.queryByText('Older turn decision')).not.toBeInTheDocument();
    expect(screen.queryByText('Cached appointment 1')).not.toBeInTheDocument();
    // Another turn chosen: its calls and the cache reads it made, nothing of the other.
    await user.selectOptions(turns, 'older-turn');
    expect(screen.getByText('Older turn decision')).toBeVisible();
    expect(screen.queryByText('Newer turn decision')).not.toBeInTheDocument();
    expect(screen.getByText('Cached appointment 1')).toBeVisible();
    expect(screen.getAllByRole('article')).toHaveLength(1);
  });

  it('keeps five separate calls with the same usage instead of merging their titles', async () => {
    const calls: JevCallTrace[] = Array.from({ length: 5 }, (_, index) => ({
      ...trace,
      id: `native-${index}`,
      usage: 'event_classification',
      response: null,
      question_count: 1,
      responses: { i0_category: trace.response },
      decision_labels: { i0_category: `Appointment ${index}` },
    }));
    vi.spyOn(apiClient, 'get').mockResolvedValue({ ...page, calls });
    renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findAllByRole('article')).toHaveLength(5);
    for (let index = 0; index < 5; index++)
      expect(screen.getByText(`Appointment ${index}`)).toBeVisible();
    expect(screen.getAllByText(key('cost'))).toHaveLength(5);
    expect(screen.getByText(key('nativeCalls'))).toBeVisible();
  });

  it('shows five named answers in one batch with one shared charge and explicit counts', async () => {
    const call: JevCallTrace = {
      ...trace,
      response: null,
      question_count: 5,
      responses: Object.fromEntries(
        Array.from({ length: 5 }, (_, i) => [`i${i}_category`, trace.response])
      ),
      decision_labels: Object.fromEntries(
        Array.from({ length: 5 }, (_, i) => [`i${i}_category`, `Appointment ${i}`])
      ),
    };
    vi.spyOn(apiClient, 'get').mockResolvedValue({ ...page, calls: [call] });
    renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findAllByRole('article')).toHaveLength(1);
    for (let index = 0; index < 5; index++)
      expect(screen.getByText(`Appointment ${index}`)).toBeVisible();
    expect(screen.getByText(key('questions'))).toBeVisible();
    expect(screen.getByText(key('answers'))).toBeVisible();
    expect(screen.getAllByText(key('cost'))).toHaveLength(1);
  });

  it('shows four cache reads alongside one native call, without billing them again or archiving their content', async () => {
    const events = Array.from({ length: 4 }, (_, index) => cachedEvent(index));
    vi.spyOn(apiClient, 'get').mockResolvedValue(page);
    const { user, rerender } = renderWithProviders(<JevFeed lng="en" events={events} />);
    expect(await screen.findByText(key('cachedResults'))).toBeVisible();
    for (let index = 0; index < 4; index++)
      expect(screen.getByText(`Cached appointment ${index}`)).toBeVisible();
    expect(screen.getAllByText(key('noNewCharge'))).toHaveLength(4);
    expect(screen.getAllByText(key('cost'))).toHaveLength(1);
    expect(billingTotals(events.map(event => [event])).calls).toBe(0);
    await user.click(screen.getAllByText(key('cacheDetails'))[0]);
    expect(screen.getAllByText('personal').length).toBeGreaterThan(0);
    for (const event of events) {
      expect(JSON.stringify(archived(event))).not.toContain('Cached appointment');
    }
    rerender(<JevFeed lng="en" events={[]} />);
    expect(screen.queryByText('Cached appointment 0')).not.toBeInTheDocument();
  });

  it('reopens four cache reads including a legacy receipt, without private details or a new charge', async () => {
    const legacy = cachedEvent(0, { availability: 'partial', data: { archived: true } });
    const receipts = [
      legacy,
      ...[1, 2, 3].map(index => cachedEvent(index)),
      cachedEvent(4, { data: { source: 'PRIVATE_INVALID_SOURCE' } }),
      cachedEvent(5, { kind: 'tool' }),
    ];
    const state = receipts.reduce(acceptEvent, emptyObservation(legacy));
    expect(writeArchive('cache-reopen', state)).toBe(true);
    const reopened = readArchive('cache-reopen', legacy).events;
    expect(JSON.stringify(reopened)).not.toMatch(/Cached appointment|personal|PRIVATE_INVALID/);
    vi.spyOn(apiClient, 'get').mockResolvedValue(page);
    renderWithProviders(<JevFeed lng="en" events={[...reopened]} />);
    await screen.findByRole('article');
    expect(screen.queryAllByText(key('noNewCharge'))).toHaveLength(4);
    expect(screen.queryByText(key('cachedCategory'))).not.toBeInTheDocument();
    expect(screen.queryByText(key('cacheDetails'))).not.toBeInTheDocument();
    expect(screen.getAllByText(key('cost'))).toHaveLength(1);
  });

  it.each([null, ''])(
    'keeps partial cache facts readable with an absent title (%s)',
    async name => {
      const events = [
        cachedEvent(0, { availability: 'partial', data: { source: 'cache', name, result: [] } }),
        cachedEvent(1, {
          data: {
            source: 'cache',
            name: '<img src=x onerror=alert(1)>',
            result: { category: null },
          },
        }),
        cachedEvent(2, { data: { source: 'native', name: 'Not a cache read' } }),
      ];
      const get = vi.spyOn(apiClient, 'get').mockResolvedValue(page);
      const { user, container } = renderWithProviders(<JevFeed lng="en" events={events} />);
      expect(await screen.findByText(key('unnamedItem'))).toBeVisible();
      expect(screen.getByText('chat.debug_panel.observation.partialEvent')).toBeVisible();
      expect(screen.getAllByText(key('noNewCharge'))).toHaveLength(2);
      expect(screen.queryByText('Not a cache read')).not.toBeInTheDocument();
      expect(screen.getByText('<img src=x onerror=alert(1)>')).toBeVisible();
      expect(container.querySelector('img')).toBeNull();
      await user.click(screen.getAllByText(key('cacheDetails'))[0]);
      get.mockRejectedValue(new ApiError('access revoked', 403));
      await user.click(screen.getByRole('button', { name: key('refresh') }));
      await screen.findByRole('alert');
      expect(screen.queryByText(key('unnamedItem'))).not.toBeInTheDocument();
      expect(screen.queryByText('<img src=x onerror=alert(1)>')).not.toBeInTheDocument();
    }
  );

  it.each([
    ['new_consumer', 'classification', 'classificationResult'],
    ['new_consumer', 'extraction_proposal', 'observedResult'],
    ['event_classification', null, 'classificationResult'],
    ['email_classification', null, 'classificationResult'],
    ['new_consumer', null, 'applicationResult'],
  ] as const)(
    'attributes %s / %s and displays the reported output',
    async (usage, origin, label) => {
      const call = JevLiveCall.parse({
        ...trace,
        id: '00000000-0000-4000-8000-00000000000a',
        usage,
        observed_result_origin: origin,
        observed_result: { text: '{}', original_characters: 2, omitted_characters: 0 },
      });
      vi.spyOn(apiClient, 'get').mockResolvedValue({ ...page, calls: [call] });
      const { user } = renderWithProviders(<JevFeed lng="en" />);
      await screen.findByRole('article');
      await user.click(screen.getByText(key(label)));
      expect(screen.getByRole('region', { name: key(label) })).toBeVisible();
      if (label !== 'observedResult')
        expect(screen.queryByText(key('observedResultHelp'))).not.toBeInTheDocument();
    }
  );

  it('keeps native Choice separate from an empty proposal for new memory writes', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      ...page,
      calls: [
        {
          ...trace,
          action: 'observed',
          usage: 'observe_memory',
          action_target: 'existing_extraction_unchanged',
          observed_result: { text: ' [] ', original_characters: 4, omitted_characters: 0 },
        },
      ],
    });
    const { user } = renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText(key('memoryEmptyProposal'))).toBeVisible();
    expect(screen.getByText(key('memoryObservationHelp'))).toBeVisible();
    expect(screen.getByText(key('observedResultHelp'))).toBeVisible();
    expect(screen.getByText('Medical consultation')).toBeVisible();
    const native = screen.getByRole('heading', { name: key('response') });
    expect(native.compareDocumentPosition(screen.getByText(key('observedResult')))).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING
    );
    await user.click(screen.getByText(key('observedResult')));
    expect(screen.getByRole('region', { name: key('observedResult') })).toHaveTextContent('[]');
    expect(screen.queryByText(key('noResponse'))).not.toBeInTheDocument();
  });

  it.each([
    { text: '[]', omitted: 1, usage: 'observe_memory' },
    { text: '"[]"', omitted: 0, usage: 'observe_memory' },
    { text: '[', omitted: 0, usage: 'observe_memory' },
    { text: '[{"fact":"Synthetic fact"}]', omitted: 0, usage: 'observe_memory' },
    { text: '[]', omitted: 0, usage: 'observe_interests' },
  ])('does not infer an empty memory proposal from $usage / $text / $omitted', async item => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      ...page,
      calls: [
        {
          ...trace,
          action: 'observed',
          usage: item.usage,
          action_target: 'existing_extraction_unchanged',
          observed_result: {
            text: item.text,
            original_characters: item.text.length + item.omitted,
            omitted_characters: item.omitted,
          },
        },
      ],
    });
    const { user } = renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText(key('observedResultHelp'))).toBeVisible();
    expect(screen.queryByText(key('memoryEmptyProposal'))).not.toBeInTheDocument();
    await user.click(screen.getByText(key('observedResult')));
    expect(screen.getByRole('region', { name: key('observedResult') })).toHaveTextContent(
      item.text
    );
  });

  it('distinguishes observation from action and exposes the bounded baseline proposal safely', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      ...page,
      calls: [
        {
          ...trace,
          action: 'observed',
          usage: 'observe_memory',
          action_target: 'existing_extraction_unchanged',
          observed_result: {
            text: '<img src=x onerror=alert(1)> original proposal',
            original_characters: 10000,
            omitted_characters: 4000,
          },
        },
      ],
    });
    const { user, container } = renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText(key('actions.observed'))).toBeVisible();
    await user.click(screen.getByText(key('technical')));
    expect(screen.getByText(key('actionHelp.observed'))).toBeVisible();
    await user.click(screen.getByText(key('observedResult')));
    expect(screen.getByText(/original proposal/)).toBeVisible();
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getAllByText(key('truncated')).length).toBeGreaterThan(0);
    expect(screen.getAllByText(key('contextDisplayHelp'))).toHaveLength(1);
    expect(screen.queryByText(key('actions.selected'))).not.toBeInTheDocument();
  });
  it('names the source object of each batch answer', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      ...page,
      calls: [
        {
          ...trace,
          action: 'preview',
          response: null,
          responses: {
            q0: { ...trace.response, choice: 'non_match', choice_label: 'Proposed exclusion' },
          },
          decision_labels: { q0: 'Project meeting' },
        },
      ],
    });
    renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText('Project meeting')).toBeVisible();
    expect(screen.getByText('Proposed exclusion')).toBeVisible();
    expect(screen.getByText(key('actions.preview'))).toBeVisible();
  });
  it.each([true, false])(
    'states the cut when batch results are partly or wholly absent (%s)',
    async present => {
      const call: JevCallTrace = {
        ...trace,
        response: null,
        reported_model: 'resolved-model',
        action_target: null,
        output_tokens: null,
        decision_labels: {},
        omitted_responses: 2,
        responses: present
          ? {
              q0: {
                choice: 'a',
                choice_label: 'Kept candidate',
                confidence: 1,
                probabilities: [{ key: 'a', label: 'Kept candidate', probability: 1 }],
                omitted_candidates: 0,
              },
            }
          : undefined,
      };
      vi.spyOn(apiClient, 'get').mockResolvedValue({ ...page, calls: [call] });
      const { user } = renderWithProviders(<JevFeed lng="en" />);
      expect(await screen.findByText('chat.debug_panel.observation.cut')).toBeVisible();
      expect(screen.getByText('300 / —')).toBeVisible();
      await user.click(screen.getByText(key('technical')));
      expect(screen.getByText(/resolved-model/)).toBeVisible();
      expect(present ? screen.getByText('q0') : screen.getByText(key('noResponse'))).toBeVisible();
    }
  );
  it('leads with the translated purpose and action, keeping technical identifiers in details', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue(page);
    const { user } = renderWithProviders(<JevFeed lng="en" />);
    expect(
      await screen.findByRole('heading', { name: 'settings.admin.jev.usages.meeting_template' })
    ).toBeVisible();
    expect(screen.getByText(key('actionHelp.selected'))).not.toBeVisible();
    expect(screen.getByText(key('nativeDuration'))).toBeVisible();
    expect(screen.getByText('300 / 2')).toBeVisible();
    expect(screen.getByText('meeting-run')).not.toBeVisible();
    await user.click(screen.getByText(key('technical')));
    expect(screen.getByText(key('actionHelp.selected'))).toBeVisible();
    expect(screen.getByText('meeting-run')).toBeVisible();
  });

  it('lists the candidate probabilities only once the person opens them', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue(page);
    const { user } = renderWithProviders(<JevFeed lng="en" />);
    const summary = await screen.findByText(key('probabilities'));
    const details = summary.closest('details');
    if (!details) throw new Error('the probabilities fold is a <details>');
    // Folded, the list is not even built: a long candidate list costs nothing until asked for.
    expect(within(details).queryAllByRole('listitem')).toHaveLength(0);
    await user.click(summary);
    const items = await within(details).findAllByRole('listitem');
    expect(items).toHaveLength(1);
    expect(within(items[0]).getByText('99.9%')).toBeVisible();
    expect(within(items[0]).getByText('c1')).toBeVisible();
  });

  it('renders complete JSON context as readable fields without interpreting external HTML', async () => {
    const content = '<img src=x onerror=alert(1)>\nSecond line';
    const context = JSON.stringify({
      state: { query: content },
      question: { query: 'Choose?', criteria: { yes: 'Yes' } },
    });
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      ...page,
      calls: [
        {
          ...trace,
          context: { text: context, original_characters: context.length, omitted_characters: 0 },
        },
      ],
    });
    const { user, container } = renderWithProviders(<JevFeed lng="en" />);
    await user.click(await screen.findByText(key('context')));
    // Each nested field reads under its own label: the long one above its text, the short one beside its value.
    expect(screen.getAllByText('chat.debug_panel.observation.fields.query')).toHaveLength(2);
    expect(screen.getByText(/Second line/)).toHaveTextContent('<img src=x onerror=alert(1)>');
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText(key('question'))).toBeVisible();
  });
  it('formats every batch decision while displaying its shared cost once', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      ...page,
      calls: [
        {
          ...trace,
          response: null,
          responses: {
            q0: { ...trace.response, choice: 'match', choice_label: 'Relevant' },
            q1: { ...trace.response, choice: 'unknown', choice_label: 'Insufficient evidence' },
          },
        },
      ],
    });
    renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText('Relevant')).toBeInTheDocument();
    expect(screen.getByText('Insufficient evidence')).toBeInTheDocument();
    expect(screen.getByText('q0')).toBeInTheDocument();
    expect(screen.getByText('q1')).toBeInTheDocument();
    expect(screen.getAllByText(key('cost'))).toHaveLength(1);
  });
  it('shows a provider failure without inventing a response or spend', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      ...page,
      calls: [
        {
          ...trace,
          response: null,
          reported_model: null,
          input_tokens: null,
          output_tokens: null,
          cost_eur: null,
          status_code: 503,
          action: 'fallback',
          outcome: 'provider_error',
          action_target: 'meeting_synthesis',
          context: { text: 'short context', original_characters: 13, omitted_characters: 0 },
        },
      ],
    });
    renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText(key('noResponse'))).toBeInTheDocument();
    expect(screen.getByText('provider_error · HTTP 503')).toBeInTheDocument();
    expect(screen.getByText(key('unknownCost'))).toBeVisible();
    expect(screen.queryByText(key('truncated'))).not.toBeInTheDocument();
  });

  it('shows a bounded validation reason in technical details and preserves the paid fallback', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      ...page,
      calls: [
        {
          ...trace,
          response: null,
          action: 'fallback',
          outcome: 'invalid_response',
          invalid_response_reason: 'probability_sum',
          action_target: 'meeting_synthesis',
        },
      ],
    });
    const { user } = renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText(key('actions.fallback'))).toBeVisible();
    expect(screen.getByText(key('noResponse'))).toBeVisible();
    await user.click(screen.getByText(key('technical')));
    expect(screen.getByText('invalid_response · probability_sum')).toBeVisible();
    expect(screen.getByText('300 / 2')).toBeVisible();
    expect(screen.queryByText(key('unknownCost'))).not.toBeInTheDocument();
  });

  it('retains opened details while a refresh updates the same call action', async () => {
    const get = vi
      .spyOn(apiClient, 'get')
      .mockResolvedValueOnce({
        ...page,
        calls: [
          {
            ...trace,
            action: 'pending',
            action_target: null,
            reported_model: 'unexpected-model',
            output_tokens: null,
          },
        ],
      })
      .mockResolvedValue(page);
    const { user } = renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText(key('actions.pending'))).toBeInTheDocument();
    expect(screen.getByText('jev-1.13.0')).toBeInTheDocument();
    expect(screen.getByText('unexpected-model')).toBeInTheDocument();
    const context = screen.getByText(key('context'));
    await user.click(context);
    expect(context.closest('details')).toHaveAttribute('open');
    await user.click(screen.getByRole('button', { name: key('refresh') }));
    expect(await screen.findByText(key('actions.selected'))).toBeInTheDocument();
    expect(screen.getAllByRole('article')).toHaveLength(1);
    expect(context.closest('details')).toHaveAttribute('open');
    expect(get).toHaveBeenCalledTimes(2);
  });
  it('reads while mounted, renders escaped context and the chosen branch, and cancels on unmount', async () => {
    const get = vi.spyOn(apiClient, 'get').mockResolvedValue(page);
    expect(get).not.toHaveBeenCalled();
    const { user, container, unmount } = renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText('meeting_template_selection')).toBeInTheDocument();
    expect(screen.queryByText(trace.context.text)).not.toBeInTheDocument();
    await user.click(screen.getByText(key('context')));
    expect(screen.getByText(trace.context.text)).toBeInTheDocument();
    expect(container.querySelector('script')).toBeNull();
    expect(screen.getByText(key('truncated'))).toBeInTheDocument();
    expect(screen.getByText(key('actions.selected'))).toBeInTheDocument();
    expect(screen.getByText('builtin:medical')).toBeInTheDocument();
    expect(screen.getByText(key('omittedCandidates'))).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith(
      '/debug/jev',
      expect.objectContaining({ signal: expect.any(AbortSignal) })
    );
    const signal = get.mock.calls[0][1]?.signal;
    unmount();
    expect(signal?.aborted).toBe(true);
    expect(screen.queryByText(trace.context.text)).not.toBeInTheDocument();
    get.mockResolvedValue({ ...page, calls: [] });
    renderWithProviders(<JevFeed lng="en" />);
    expect(await screen.findByText(key('empty'))).toBeInTheDocument();
    expect(screen.queryByText(trace.context.text)).not.toBeInTheDocument();
  });

  it('clears private data on a refused refresh, recovers and preserves keyboard focus', async () => {
    const get = vi
      .spyOn(apiClient, 'get')
      .mockResolvedValueOnce(page)
      .mockRejectedValueOnce(new ApiError('denied', 401))
      .mockResolvedValue({ ...page, calls: [] });
    const { user } = renderWithProviders(<JevFeed lng="en" />);
    await user.click(await screen.findByText(key('context')));
    await screen.findByText(trace.context.text);
    const refresh = screen.getByRole('button', { name: key('refresh') });
    act(() => refresh.focus());
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('alert')).toHaveTextContent(key('error'));
    expect(screen.queryByText(trace.context.text)).not.toBeInTheDocument();
    expect(refresh).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(await screen.findByText(key('empty'))).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(3);
  });

  it('does not duplicate a pending read on refresh and aborts it when the section closes', async () => {
    const get = vi.spyOn(apiClient, 'get').mockReturnValue(new Promise(() => {}));
    const { user, unmount } = renderWithProviders(<JevFeed lng="en" />);
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    const signal = get.mock.calls[0][1]?.signal;
    await user.click(screen.getByRole('button', { name: key('refresh') }));
    expect(get).toHaveBeenCalledTimes(1);
    unmount();
    expect(signal?.aborted).toBe(true);
  });
});
