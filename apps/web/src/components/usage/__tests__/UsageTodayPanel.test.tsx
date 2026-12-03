/** The day's AI use of a section: figures from the server, switches beside what runs alone. */
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { UsageToday } from '@/types/usage';
import { UsageTodayPanel, type UsageControl } from '../UsageTodayPanel';

vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

const DAY: UsageToday = {
  day_start: '2026-12-02T00:00:00Z',
  resets_at: '2026-12-03T00:00:00Z',
  lines: [
    {
      feature: 'digest',
      trigger: 'automatic',
      calls: 3,
      input_tokens: 24000,
      output_tokens: 1500,
      cost_eur: '0.0042',
    },
    {
      feature: 'explain',
      trigger: 'asked',
      calls: 1,
      input_tokens: 7000,
      output_tokens: 900,
      cost_eur: '0.0031',
    },
  ],
  calls: 4,
  input_tokens: 31000,
  output_tokens: 2400,
  cost_eur: '0.0073',
  allowance_eur: '5',
};

function mount(data: UsageToday | undefined = DAY, controls?: Record<string, UsageControl>) {
  const refetch = vi.fn<() => Promise<void>>().mockResolvedValue(undefined);
  const view = renderWithProviders(
    <UsageTodayPanel
      read={{ data, loading: false, refreshing: false, error: null, refetch }}
      lng="fr"
      featureLabel={feature => `feature.${feature}`}
      controls={controls}
      settingsHref="/fr/dashboard/settings?section=news"
      note={<p>section note</p>}
    />
  );
  return { ...view, refetch };
}

describe('the day’s AI use of a section', () => {
  it('says the day’s total folded, and reads the day again when it is opened', async () => {
    const { user, refetch } = mount();
    // Folded: what was billed and how many calls, nothing else to read.
    const summary = screen.getByText('usage.today.title').closest('summary');
    expect(summary).toHaveTextContent(/0,007/);
    expect(summary).toHaveTextContent('usage.today.calls');
    expect(refetch).not.toHaveBeenCalled();
    await user.click(screen.getByText('usage.today.title'));
    // A figure looked at is the figure of now.
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(screen.getByText('usage.today.of_allowance')).toBeVisible();
    expect(screen.getByText(/usage\.today\.resets/)).toBeVisible();
    expect(screen.getByText('section note')).toBeVisible();
    expect(screen.getByRole('link', { name: 'usage.today.settings' })).toHaveAttribute(
      'href',
      '/fr/dashboard/settings?section=news'
    );
  });

  it('sets what runs alone apart from what was asked, each automatic function beside its switch', async () => {
    const onDigest = vi.fn();
    const onGroup = vi.fn();
    const { user } = mount(DAY, {
      digest: { checked: true, busy: false, onChange: onDigest },
      // Switched off and unused today: still listed, or it could not be switched on again.
      group: { checked: false, busy: false, onChange: onGroup },
    });
    await user.click(screen.getByText('usage.today.title'));
    const alone = within(screen.getByRole('region', { name: 'usage.today.automatic' }));
    const rows = alone.getAllByRole('listitem');
    expect(rows.map(row => within(row).getByText(/^feature\./).textContent)).toEqual([
      'feature.digest',
      'feature.group',
    ]);
    expect(
      within(rows[0]!).getByText(/usage\.today\.calls.*usage\.today\.tokens.*0,004/)
    ).toBeVisible();
    expect(within(rows[1]!).getByText('usage.today.unused')).toBeVisible();
    const digest = within(rows[0]!).getByRole('switch', { name: 'usage.today.switch' });
    expect(digest).toBeChecked();
    await user.click(digest);
    expect(onDigest).toHaveBeenCalledWith(false);
    await user.click(within(rows[1]!).getByRole('switch', { name: 'usage.today.switch' }));
    expect(onGroup).toHaveBeenCalledWith(true);

    // What the reader asked for has no switch: it runs only when asked.
    const asked = within(screen.getByRole('region', { name: 'usage.today.asked' }));
    expect(asked.getByText('feature.explain')).toBeVisible();
    expect(asked.queryByRole('switch')).toBeNull();
  });

  it('says a day with no model call, and shows no allowance where the section has none', async () => {
    const { user } = mount({
      ...DAY,
      lines: [],
      calls: 0,
      input_tokens: 0,
      output_tokens: 0,
      cost_eur: '0',
      allowance_eur: null,
    });
    await user.click(screen.getByText('usage.today.title'));
    expect(screen.getByText('usage.today.empty')).toBeVisible();
    expect(screen.queryByText('usage.today.of_allowance')).toBeNull();
    expect(screen.queryByRole('region', { name: 'usage.today.automatic' })).toBeNull();
  });
});
