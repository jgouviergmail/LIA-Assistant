/** The health page reads measurements only and confirms data erasure. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { HealthMetricsAggregateResponse } from '@/hooks/useHealthMetrics';

const { get, remove } = vi.hoisted(() => ({ get: vi.fn(), remove: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner' } }) }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, delete: remove },
}));
import { HealthMetricsPage } from '../HealthMetricsPage';

const aggregate: HealthMetricsAggregateResponse = {
  period: 'day',
  from_ts: '2026-11-01T00:00:00Z',
  to_ts: '2026-11-02T00:00:00Z',
  averages: { heart_rate_avg: 72, steps_per_day_avg: 1240 },
  points: [
    {
      bucket: '2026-11-01T00:00:00Z',
      heart_rate_avg: 72,
      heart_rate_min: 60,
      heart_rate_max: 110,
      steps_total: 1240,
      has_data: true,
    },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  get.mockResolvedValue(aggregate);
  remove.mockResolvedValue({ scope: 'all', kind: null, affected_rows: 2 });
});

describe('personal health page', () => {
  it('shows statistics and charts without reading ingestion credentials', async () => {
    renderWithProviders(<HealthMetricsPage lng="en" />);
    expect(await screen.findByText('60 bpm')).toBeVisible();
    expect(screen.getByRole('heading', { name: 'healthMetrics.title' })).toBeVisible();
    expect(screen.getByText('healthMetrics.stats.hrAvg')).toBeVisible();
    expect(screen.getByText('healthMetrics.charts.title')).toBeVisible();
    expect(screen.queryByText('healthMetrics.ingestion.title')).not.toBeInTheDocument();
    expect(get.mock.calls.map(([path]) => path)).toEqual(['/health-metrics/aggregate?period=day']);
  });

  it('requires confirmation and refreshes the readings after erasure', async () => {
    const { user } = renderWithProviders(<HealthMetricsPage lng="en" />);
    await screen.findByText('60 bpm');
    await user.click(screen.getByText('healthMetrics.management.title'));
    await user.click(screen.getByRole('button', { name: 'healthMetrics.management.deleteAll' }));
    const confirmation = screen.getByRole('alertdialog');
    expect(remove).not.toHaveBeenCalled();
    get.mockResolvedValue({
      ...aggregate,
      points: [],
      averages: { heart_rate_avg: null, steps_per_day_avg: null },
    });
    await user.click(within(confirmation).getByRole('button', { name: 'common.confirm' }));
    await waitFor(() =>
      expect(remove).toHaveBeenCalledWith('/health-metrics/all', { body: undefined })
    );
    await waitFor(() => expect(screen.queryByText('60 bpm')).not.toBeInTheDocument());
    expect(get.mock.calls.map(([path]) => path)).toEqual([
      '/health-metrics/aggregate?period=day',
      '/health-metrics/aggregate?period=day',
    ]);
  });

  it('keeps the trigger the confirmation hands the focus back to, refusing while it erases', async () => {
    remove.mockReturnValue(new Promise(() => undefined));
    const { user } = renderWithProviders(<HealthMetricsPage lng="en" />);
    await screen.findByText('60 bpm');
    await user.click(screen.getByText('healthMetrics.management.title'));
    const trigger = screen.getByRole('button', { name: 'healthMetrics.management.deleteAll' });
    await user.click(trigger);
    await user.click(
      within(screen.getByRole('alertdialog')).getByRole('button', { name: 'common.confirm' })
    );

    await waitFor(() => expect(trigger).toHaveAttribute('aria-disabled', 'true'));
    expect(trigger).not.toBeDisabled();
    await user.click(trigger);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(remove).toHaveBeenCalledOnce();
  });

  it('reports a failed read and does not invent a zero step count', async () => {
    get.mockRejectedValue(new Error('offline'));
    renderWithProviders(<HealthMetricsPage lng="en" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('common.error');
    const total = screen.getByText('healthMetrics.stats.stepsTotal').parentElement;
    expect(total).toHaveTextContent('—');
    expect(total).not.toHaveTextContent('0');
  });
});
