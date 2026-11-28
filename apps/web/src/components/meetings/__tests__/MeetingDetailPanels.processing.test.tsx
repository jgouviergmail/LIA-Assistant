/**
 * The processing panel says where the job stands (ADR-258, amended 2026-09-05):
 * which attempt of the budget is running, why the previous one failed, and —
 * when the worker stopped responding — that the meeting can be deleted.
 */

import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import type { MeetingActions } from '@/components/meetings/useMeetingActions';
import type { MeetingDetail } from '@/types/meetings';

import { MeetingFacts, ProcessingPanel } from '../MeetingDetailPanels';

vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const { default: translation } = await import('../../../../locales/en/translation.json');
  const instance = createInstance();
  await instance.init({ lng: 'en', resources: { en: { translation } } });
  return {
    useTranslation: () => ({
      t: (key: string, options?: Record<string, unknown>) =>
        key.startsWith('meetings.detail.cost') ? instance.t(key, options ?? {}) : key,
    }),
  };
});

function actions(): MeetingActions {
  return {
    save: vi.fn(),
    resetReport: vi.fn(),
    regenerate: vi.fn(),
    reformat: vi.fn(),
    retry: vi.fn(),
    email: vi.fn(),
    deleteTranscript: vi.fn(),
    remove: vi.fn(),
  };
}

function processing(over: Partial<MeetingDetail> = {}): MeetingDetail {
  return {
    id: 'm1',
    status: 'processing',
    stage: 'transcribing',
    started_at: '2026-09-05T09:25:00Z',
    stopped_at: '2026-09-05T09:26:00Z',
    last_segment_at: null,
    client_timezone: 'Europe/Paris',
    audio_format: 'pcm_s16le_16',
    segment_count: 2,
    audio_duration_seconds: 33,
    audio_gaps: 0,
    audio_kept_until: null,
    audio_purged_at: null,
    location_lat: null,
    location_lon: null,
    location_label: null,
    calendar_event_id: null,
    stt_provider: null,
    stt_model: null,
    stt_detected_language: null,
    stt_diarized: false,
    stt_cost_eur: null,
    synthesis_model: null,
    synthesis_tokens_in: 0,
    synthesis_tokens_out: 0,
    synthesis_tokens_cache: 0,
    synthesis_cost_eur: null,
    template_selection_usage: [],
    total_cost_eur: null,
    has_transcript: false,
    report: null,
    report_is_edited: false,
    report_edited_at: null,
    template_snapshot: null,
    index_state: null,
    indexed_at: null,
    email_sent_at: null,
    last_error_code: null,
    last_error_message: null,
    attempts: 1,
    max_attempts: 3,
    worker_stale: false,
    template_ref: null,
    template_name: null,
    template_selection: null,
    template_selection_reason: null,
    source_meeting_id: null,
    derived_count: 0,
    transcript: null,
    ...over,
  };
}

describe('ProcessingPanel', () => {
  it('a first attempt shows the progress and the plain hint only', () => {
    renderWithProviders(<ProcessingPanel lng="en" meeting={processing()} actions={actions()} />);
    expect(screen.getByText('meetings.detail.processing_hint')).toBeInTheDocument();
    expect(screen.queryByText(/meetings\.detail\.attempt_of/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('a retry names its attempt of the budget and why the previous one failed', () => {
    renderWithProviders(
      <ProcessingPanel
        lng="en"
        meeting={processing({ attempts: 2, last_error_code: 'synthesis_failed' })}
        actions={actions()}
      />
    );
    expect(screen.getByText(/meetings\.detail\.attempt_of/)).toBeInTheDocument();
    expect(screen.getByText(/meetings\.errors\.synthesis_failed/)).toBeInTheDocument();
  });

  it('a queued row after a first failure names that failure with the attempt spent', () => {
    renderWithProviders(
      <ProcessingPanel
        lng="en"
        meeting={processing({
          status: 'stopped',
          stage: null,
          attempts: 1,
          last_error_code: 'provider_timeout',
        })}
        actions={actions()}
      />
    );
    expect(screen.getByText(/meetings\.detail\.attempt_of/)).toBeInTheDocument();
    expect(screen.getByText(/meetings\.errors\.provider_timeout/)).toBeInTheDocument();
  });

  it('a row released without spending an attempt shows the reason and no counter', () => {
    renderWithProviders(
      <ProcessingPanel
        lng="en"
        meeting={processing({
          status: 'stopped',
          stage: null,
          attempts: 0,
          last_error_code: 'usage_limit',
        })}
        actions={actions()}
      />
    );
    expect(screen.queryByText(/meetings\.detail\.attempt_of/)).not.toBeInTheDocument();
    expect(screen.getByText(/meetings\.errors\.usage_limit/)).toBeInTheDocument();
  });

  it('a stale worker is announced and the meeting can be deleted from there', async () => {
    const acts = actions();
    const { user } = renderWithProviders(
      <ProcessingPanel lng="en" meeting={processing({ worker_stale: true })} actions={acts} />
    );
    expect(screen.getByRole('alert')).toHaveTextContent('meetings.detail.worker_stale_hint');
    expect(screen.queryByText('meetings.detail.processing_hint')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'meetings.detail.delete' }));
    expect(acts.remove).toHaveBeenCalledTimes(1);
  });
});

it('says what the meeting cost as its total alone, each fact one line of the list', () => {
  renderWithProviders(
    <MeetingFacts
      lng="en"
      meeting={processing({
        stt_cost_eur: 0.1,
        synthesis_cost_eur: null,
        total_cost_eur: 0.100038,
        template_selection_usage: [
          {
            model: 'jev-1.13.0',
            input_tokens: 1000,
            output_tokens: 20,
            cost_usd: 0.000042,
            cost_eur: 0.0000378,
          },
        ],
      })}
    />
  );
  const cost = screen.getByText('Cost').closest('div');
  expect(cost?.querySelector('dd')).toHaveTextContent(/^€0\.1000$/);
  expect(screen.queryByText(/not priced|transcription/)).toBeNull();
  // One line on a phone: the word, the language's separator, then its value at its right;
  // from `sm` the separator is gone and the value stands under its word.
  expect(cost).toHaveClass('flex', 'items-baseline', 'sm:block');
  const term = cost?.querySelector('dt');
  expect(term).toHaveTextContent(/^Costcommon\.label_separator$/);
  expect(term?.querySelector('span span')).toHaveClass('sm:hidden');
  expect(term?.querySelector('span span')).toHaveTextContent('common.label_separator');
  // The word carries the row's baseline, never the icon standing before it.
  expect(term).toHaveClass('items-baseline');
  expect(term?.querySelector('svg')).toHaveClass('self-center');
});
