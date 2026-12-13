import { beforeEach, describe, expect, it, vi } from 'vitest';
import userEvent from '@testing-library/user-event';
import { render, screen } from '@testing-library/react';
import { createInstance } from 'i18next';
import en from '../../../../locales/en/translation.json';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en } } });
// Real words, not the global echo stub: the list is read as the person reads it.
vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const mockUseKeptSignIns = vi.hoisted(() => vi.fn());
const mockUseAppConfig = vi.hoisted(() => vi.fn());
vi.mock('@/hooks/useKeptSignIns', () => ({ useKeptSignIns: mockUseKeptSignIns }));
vi.mock('@/hooks/useAppConfig', () => ({ useAppConfig: mockUseAppConfig }));
vi.mock('@/components/settings/SettingsSection', () => ({
  SettingsSection: ({ title, children }: { title: string; children: React.ReactNode }) => (
    <section aria-label={title}>{children}</section>
  ),
}));

import { BrowserSignInsSettings } from '../BrowserSignInsSettings';

const kept = {
  id: 's-1',
  site: 'example.org',
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
  last_used_at: null,
  expires_at: '2026-12-31T10:00:00Z',
};

function hookWith(overrides: Record<string, unknown>) {
  const forget = vi.fn().mockResolvedValue(true);
  mockUseKeptSignIns.mockReturnValue({
    signIns: [kept],
    loading: false,
    refreshing: false,
    loadError: false,
    refetch: vi.fn(),
    forget,
    ...overrides,
  });
  return forget;
}

describe('BrowserSignInsSettings (ADR-403)', () => {
  beforeEach(() => {
    mockUseAppConfig.mockReturnValue({ config: { features: { browser_enabled: true } } });
  });

  it('lists each kept site and forgets one at the person’s word', async () => {
    const forget = hookWith({});
    render(<BrowserSignInsSettings lng="en" />);

    expect(screen.getByText('example.org')).toBeInTheDocument();
    expect(screen.getByText(/Not used yet/)).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole('button', { name: 'Forget example.org' })[0]);

    expect(forget).toHaveBeenCalledWith('s-1');
  });

  it('says when no site is kept', () => {
    hookWith({ signIns: [] });
    render(<BrowserSignInsSettings lng="en" />);

    expect(screen.getByText('No site yet.')).toBeInTheDocument();
  });

  it('shows nothing where the browser is not mounted', () => {
    hookWith({});
    mockUseAppConfig.mockReturnValue({ config: { features: { browser_enabled: false } } });
    const { container } = render(<BrowserSignInsSettings lng="en" />);

    expect(container).toBeEmptyDOMElement();
  });
});
