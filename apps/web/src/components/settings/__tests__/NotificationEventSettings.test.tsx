/**
 * The notification grid (ADR-406): one row per event the instance offers, three switches each,
 * named for a screen reader in the person's language; a switch saves only its own channel, and
 * a refusal is said. Read with the real English and French words.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { createInstance } from 'i18next';
import { I18nextProvider } from 'react-i18next';
import { beforeEach, expect, it, vi } from 'vitest';

import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';

const { get, patch, user, config, toastError } = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
  user: { current: { id: 'owner', is_superuser: false } },
  config: { current: {} as Record<string, unknown> },
  toastError: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: user.current }) }));
vi.mock('@/hooks/useAppConfig', () => ({ useAppConfig: () => ({ config: config.current }) }));
vi.mock('@/i18n/client', async () => {
  const real = await import('react-i18next');
  return { useTranslation: () => real.useTranslation() };
});
vi.mock(
  'react-i18next',
  async importOriginal => await importOriginal<typeof import('react-i18next')>()
);
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, patch },
}));
vi.mock('sonner', () => ({ toast: { error: toastError, success: vi.fn(), info: vi.fn() } }));

import { NotificationEventSettings } from '../NotificationEventSettings';
import type { EventChannels, NotificationPreferences } from '@/types/notifications';

function row(event: EventChannels['event'], group: EventChannels['group']): EventChannels {
  return { event, group, push: true, toast: true, banner: true };
}

function grid(overrides: Partial<NotificationPreferences> = {}): NotificationPreferences {
  return {
    banner_enabled: true,
    events: [
      row('interest', 'initiative'),
      row('reminder', 'scheduled'),
      row('sms', 'messages'),
      row('incident', 'administration'),
    ],
    ...overrides,
  };
}

async function open(language: 'en' | 'fr' = 'en') {
  const i18n = createInstance();
  await i18n.init({
    lng: language,
    resources: { en: { translation: en }, fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
  return render(
    <I18nextProvider i18n={i18n}>
      <NotificationEventSettings lng={language} />
    </I18nextProvider>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  get.mockReset();
  patch.mockReset();
  user.current = { id: 'owner', is_superuser: false };
  // No SMS on this instance: its row is never offered.
  config.current = { features: {}, capabilities: {} };
});

it('offers one row per event the instance offers, each with its three switches named', async () => {
  get.mockResolvedValueOnce(grid());
  await open('en');

  expect(await screen.findByRole('group', { name: 'Reminders' })).toBeInTheDocument();
  for (const channel of ['Push', 'Toast', 'Banner']) {
    expect(screen.getByRole('switch', { name: `${channel} for Reminders` })).toBeChecked();
  }
  expect(screen.getByRole('group', { name: 'Interests' })).toBeInTheDocument();
  expect(screen.queryByRole('group', { name: 'Received SMS' })).not.toBeInTheDocument();
  expect(screen.queryByRole('group', { name: 'Incidents' })).not.toBeInTheDocument();
});

it('sets each section on its own panel, grounds alternating level by level', async () => {
  get.mockResolvedValueOnce(grid());
  await open('en');

  // The panel holding the grid stands on the page's ground: a section stands on the card,
  // and a row's phone cells on the page's ground again (the charter, never a half-tone).
  const section = await screen.findByRole('group', { name: 'Reminders and routines' });
  expect(section).toHaveClass('bg-card');
  const push = screen.getByRole('switch', { name: 'Push for Reminders' });
  expect(push.closest('.grid-cols-3')).toHaveClass('bg-background');
});

it('names its switches in the person’s language', async () => {
  get.mockResolvedValueOnce(grid());
  await open('fr');

  expect(await screen.findByRole('switch', { name: 'Bandeau pour Rappels' })).toBeChecked();
});

it('offers the incidents to an administrator', async () => {
  user.current = { id: 'owner', is_superuser: true };
  get.mockResolvedValueOnce(grid());
  await open('en');

  expect(await screen.findByRole('group', { name: 'Incidents' })).toBeInTheDocument();
});

it('shows no banner column where the instance offers no banner', async () => {
  get.mockResolvedValueOnce(grid({ banner_enabled: false }));
  await open('en');

  await screen.findByRole('switch', { name: 'Push for Reminders' });
  expect(screen.queryByRole('switch', { name: 'Banner for Reminders' })).not.toBeInTheDocument();
});

it('saves only the channel flipped, and says a refusal', async () => {
  get.mockResolvedValueOnce(grid()).mockResolvedValueOnce(grid());
  patch.mockRejectedValueOnce(new Error('refused'));
  await open('en');
  const push = await screen.findByRole('switch', { name: 'Push for Reminders' });

  await act(async () => fireEvent.click(push));

  expect(patch).toHaveBeenCalledWith(
    '/notifications/preferences',
    { event: 'reminder', channel: 'push', enabled: false },
    undefined
  );
  await waitFor(() =>
    expect(toastError).toHaveBeenCalledWith('This setting could not be saved. Try again.')
  );
  await waitFor(() => expect(push).toBeChecked());
});

it('warns when nothing tells the person about an event any more', async () => {
  get.mockResolvedValueOnce(
    grid({
      events: [{ event: 'reminder', group: 'scheduled', push: false, toast: false, banner: false }],
    })
  );
  await open('en');

  expect(
    await screen.findByText('Nothing tells you any more: the message stays only in the discussion.')
  ).toBeInTheDocument();
});

it('says a failed read and reads again on demand', async () => {
  get.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(grid());
  await open('en');

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'The settings by event could not be read.'
  );
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }));

  expect(await screen.findByRole('switch', { name: 'Push for Reminders' })).toBeInTheDocument();
});
