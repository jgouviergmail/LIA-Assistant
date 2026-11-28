/**
 * HealthMetricsSettings — ingestion secrets, account isolation and setup sections.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { act, renderWithProviders, screen } from '@/__tests__/test-utils';

const { useHealthMetrics } = vi.hoisted(() => ({ useHealthMetrics: vi.fn() }));
vi.mock('@/hooks/useHealthMetrics', () => ({ useHealthMetrics }));
const { useAuth } = vi.hoisted(() => ({ useAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { HealthMetricsSettings } from '../HealthMetricsSettings';
import type { useHealthMetrics as useHealthMetricsFn } from '@/hooks/useHealthMetrics';

type HealthHook = ReturnType<typeof useHealthMetricsFn>;

function hook(over: Partial<HealthHook> = {}) {
  return {
    aggregate: null,
    tokens: [],
    isLoading: false,
    isCreatingToken: false,
    isDeleting: false,
    isUpdatingAgentsPreference: false,
    createToken: vi.fn(),
    revokeToken: vi.fn(),
    deleteKind: vi.fn(),
    deleteAll: vi.fn(),
    updateAgentsEnabled: vi.fn(),
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuth.mockReturnValue({
    user: { id: 'u1', health_metrics_enabled: true },
    refreshUser: vi.fn(),
  });
});

describe('HealthMetricsSettings', () => {
  it('discards a displayed ingestion secret across account lifetimes, including return', async () => {
    const secret = 'hm_private-owner-one';
    useHealthMetrics.mockReturnValue(
      hook({ createToken: vi.fn().mockResolvedValue({ token: secret }) })
    );
    const { user, rerender } = renderWithProviders(<HealthMetricsSettings lng="en" />);
    await user.click(screen.getByRole('button', { name: 'healthMetrics.ingestion.title' }));
    await user.click(screen.getByRole('button', { name: 'healthMetrics.tokens.generate' }));
    expect(screen.getByDisplayValue(secret)).toBeInTheDocument();
    useAuth.mockReturnValue({
      user: { id: 'u2', health_metrics_enabled: true },
      refreshUser: vi.fn(),
    });
    rerender(<HealthMetricsSettings lng="en" />);
    expect(screen.queryByDisplayValue(secret)).not.toBeInTheDocument();
    useAuth.mockReturnValue({
      user: { id: 'u1', health_metrics_enabled: true },
      refreshUser: vi.fn(),
    });
    rerender(<HealthMetricsSettings lng="en" />);
    expect(screen.queryByDisplayValue(secret)).not.toBeInTheDocument();
  });

  it('discards a late secret from a former account lifetime', async () => {
    let resolve!: (result: { token: string }) => void;
    const pending = new Promise<{ token: string }>(done => {
      resolve = done;
    });
    useHealthMetrics.mockReturnValue(hook({ createToken: vi.fn().mockReturnValue(pending) }));
    const { user, rerender } = renderWithProviders(<HealthMetricsSettings lng="en" />);
    await user.click(screen.getByRole('button', { name: 'healthMetrics.ingestion.title' }));
    await user.click(screen.getByRole('button', { name: 'healthMetrics.tokens.generate' }));
    useAuth.mockReturnValue({
      user: { id: 'u2', health_metrics_enabled: true },
      refreshUser: vi.fn(),
    });
    rerender(<HealthMetricsSettings lng="en" />);
    useAuth.mockReturnValue({
      user: { id: 'u1', health_metrics_enabled: true },
      refreshUser: vi.fn(),
    });
    rerender(<HealthMetricsSettings lng="en" />);
    await act(async () => {
      resolve({ token: 'hm_late-private' });
    });
    expect(screen.queryByDisplayValue('hm_late-private')).not.toBeInTheDocument();
  });

  it('shows a loading indicator while metrics load', () => {
    useHealthMetrics.mockReturnValue(hook({ isLoading: true }));
    renderWithProviders(<HealthMetricsSettings lng="en" />);
    expect(screen.getAllByRole('status', { name: 'common.loading' }).length).toBeGreaterThan(0);
  });
});

describe('HealthMetricsSettings — setup only', () => {
  it('keeps ingestion and assistant settings, with no data management controls', () => {
    useHealthMetrics.mockReturnValue(hook());
    renderWithProviders(<HealthMetricsSettings lng="en" />);
    expect(useHealthMetrics).toHaveBeenCalledWith('day', 'settings');
    for (const name of ['healthMetrics.ingestion.title', 'healthMetrics.agents.title']) {
      expect(screen.getByRole('button', { name })).toHaveAttribute('aria-expanded', 'false');
    }
    for (const name of [
      'healthMetrics.stats.title',
      'healthMetrics.charts.title',
      'healthMetrics.management.title',
    ]) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
  });
});
