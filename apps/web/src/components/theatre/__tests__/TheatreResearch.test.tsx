import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type {
  TrainingPreparation,
  TrainingWorkspace,
  TrainingResearchRecord,
} from '@/types/training';
import { TheatreResearchOptions, TheatreResearchResults } from '../TheatreResearch';

vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
afterEach(cleanup);

const preparation: TrainingPreparation = {
  title: 'Private rehearsal',
  goal: 'Explain the workload',
  context: '',
  scenario: 'boundary',
  resistance: 'balanced',
  situation: '',
  opener: 'person',
  documents: [],
  research_before: true,
  research_during: false,
  exchange_language: null,
};
const offer: TrainingWorkspace['research'] = {
  available: true,
  wait_seconds: 80,
  payer: 'instance',
  reason: null,
  provider: 'searxng',
  during_live_available: false,
};

describe('Theatre research choices', () => {
  it('changes one choice without changing the other or invoking a request', () => {
    const onChange = vi.fn<(next: TrainingPreparation) => void>();
    render(
      <TheatreResearchOptions
        preparation={preparation}
        offer={offer}
        modality="written"
        locked={false}
        busy={false}
        lng="en"
        onChange={onChange}
      />
    );
    fireEvent.click(screen.getByRole('switch', { name: 'theatre.research.research_during' }));
    expect(onChange).toHaveBeenCalledExactlyOnceWith({ ...preparation, research_during: true });
  });

  it('explains the unavailable voice combination while leaving the prior search available', () => {
    render(
      <TheatreResearchOptions
        preparation={preparation}
        offer={offer}
        modality="live"
        locked={false}
        busy={false}
        lng="en"
        onChange={vi.fn()}
      />
    );
    expect(screen.getByRole('switch', { name: 'theatre.research.research_before' })).toBeEnabled();
    const during = screen.getByRole('switch', { name: 'theatre.research.research_during' });
    expect(during).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(during);
    expect(during).not.toBeChecked();
    expect(during).toHaveAccessibleDescription(/theatre.research.live_unavailable/);
  });

  it('allows withdrawing an enabled choice after availability disappears', () => {
    const onChange = vi.fn<(next: TrainingPreparation) => void>();
    render(
      <TheatreResearchOptions
        preparation={preparation}
        offer={{ ...offer, available: false }}
        modality="written"
        locked={false}
        busy={false}
        lng="en"
        onChange={onChange}
      />
    );
    expect(
      screen.getByRole('switch', { name: 'theatre.research.research_during' })
    ).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(screen.getByRole('switch', { name: 'theatre.research.research_before' }));
    expect(onChange).toHaveBeenCalledExactlyOnceWith({ ...preparation, research_before: false });
  });
});

describe('Theatre research results', () => {
  it('keeps the result absent when no search was requested', () => {
    const { container } = render(<TheatreResearchResults records={[]} lng="en" />);
    expect(container).toBeEmptyDOMElement();
  });

  it('distinguishes failures from empty results and only links safe addresses', async () => {
    const record: TrainingResearchRecord = {
      execution_id: 'research-1',
      purpose: 'research_before',
      created_at: '2026-11-17T10:00:00Z',
      input_digest: 'server-owned',
      draft: null,
      evidence_count: 0,
      status: 'used',
      query: 'Workload',
      provider: 'searxng',
      sources: [
        { title: 'Reference', url: 'https://example.org/workload', excerpt: 'An excerpt.' },
        { title: 'Unsafe source', url: 'javascript:alert(1)', excerpt: 'Plain text only.' },
      ],
    };
    const { container } = render(
      <TheatreResearchResults
        records={[
          record,
          { ...record, execution_id: 'research-2', status: 'empty', sources: [] },
          { ...record, execution_id: 'research-3', status: 'unavailable', sources: [] },
        ]}
        lng="en"
      />
    );
    const details = container.querySelector('details')!;
    details.open = true;
    fireEvent(details, new Event('toggle'));
    expect(await screen.findByText('theatre.research.status.empty')).toBeVisible();
    expect(screen.getByText('theatre.research.status.unavailable')).toBeVisible();
    expect(screen.getByRole('link', { name: 'Reference' })).toHaveAttribute(
      'href',
      'https://example.org/workload'
    );
    expect(screen.queryByRole('link', { name: 'Unsafe source' })).not.toBeInTheDocument();
    expect(screen.getByText('Plain text only.')).toBeVisible();
  });
});
