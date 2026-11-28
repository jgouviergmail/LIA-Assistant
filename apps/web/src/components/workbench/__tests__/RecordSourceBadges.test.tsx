/**
 * The « Source » badge of a record (owner, 2026-11-25): it names the mail the record came from,
 * finds it where it is NOW and opens it in the mail tool — said when it is in the trash —, and
 * says plainly when it is gone, in a mailbox LIA no longer reads, or could not be read now.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { act, renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import type { RecordSource } from '@/lib/workbench/record-sources';

import enTranslations from '../../../../locales/en/translation.json';

const { api, toast, nav } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn() },
  toast: { info: vi.fn(), warning: vi.fn(), success: vi.fn(), error: vi.fn() },
  nav: { push: vi.fn() },
}));

/** The real English words of a key, interpolated. */
function translate(key: string, values?: Record<string, unknown>): string {
  const found = key
    .split('.')
    .reduce<unknown>(
      (node, part) =>
        typeof node === 'object' && node !== null ? Reflect.get(node, part) : undefined,
      enTranslations
    );
  const text = typeof found === 'string' ? found : key;
  return text.replace(/\{\{(\w+)\}\}/g, (_, name: string) => String(values?.[name] ?? ''));
}

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: translate, i18n: { language: 'en' } }),
}));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: api,
}));
vi.mock('sonner', () => ({ toast }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: nav.push, replace: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
}));

import { RecordSourceBadges } from '../RecordSourceBadges';

const CREATED: RecordSource = {
  id: 'src-1',
  record_id: 'ev-1',
  act: 'created',
  sender: 'Claire Martin',
  subject: 'Dinner at the Martins’',
  received_at: '2026-11-24T18:30:00Z',
  recorded_at: '2026-11-25T09:00:00Z',
};

function badge(name: RegExp = /^Open the e-mail it was created from/) {
  return screen.getByRole('button', { name });
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('the « Source » badge', () => {
  it('names the mail it opens, what it did and who wrote it', () => {
    renderWithProviders(
      <RecordSourceBadges
        lng="en"
        sources={[CREATED, { ...CREATED, id: 'src-2', act: 'modified', sender: '', subject: '' }]}
      />
    );

    expect(screen.getByRole('group', { name: 'Where it came from' })).toBeInTheDocument();
    expect(
      badge(/^Open the e-mail it was created from: “Dinner at the Martins’”, from Claire Martin$/)
    ).toHaveTextContent('Source');
    expect(
      screen.getByRole('button', { name: 'Open the e-mail it was changed from: “(no subject)”' })
    ).toBeInTheDocument();
  });

  it('shows nothing for a record no mail made', () => {
    const { container } = renderWithProviders(<RecordSourceBadges lng="en" sources={[]} />);

    expect(container).toBeEmptyDOMElement();
  });

  it('opens the mail where it is now — said when it is in the trash', async () => {
    api.get.mockResolvedValueOnce({ status: 'here', message_id: 'm-moved' });
    renderWithProviders(<RecordSourceBadges lng="en" sources={[CREATED]} />);

    act(() => badge().click());

    await waitFor(() =>
      expect(nav.push).toHaveBeenCalledWith('/en/dashboard/tools/mail?id=m-moved')
    );
    expect(api.get).toHaveBeenCalledWith('/workbench/record-sources/src-1/mail');
    expect(toast.info).not.toHaveBeenCalled();

    api.get.mockResolvedValueOnce({ status: 'trash', message_id: 'm-1' });
    act(() => badge().click());

    await waitFor(() => expect(nav.push).toHaveBeenCalledTimes(2));
    expect(toast.info).toHaveBeenCalledWith('This e-mail is in the trash.');
  });

  it.each([
    [
      'gone',
      'The original e-mail no longer exists: it was deleted, or it is no longer in a mailbox LIA reads.',
    ],
    [
      'elsewhere',
      'The original e-mail is in a mailbox LIA no longer reads: connect that mailbox again to open it.',
    ],
    ['unread', 'The mailbox could not be read just now. Try again in a moment.'],
  ])('says plainly a mail %s, opens nothing, and keeps the badge', async (status, words) => {
    api.get.mockResolvedValueOnce({ status, message_id: null });
    renderWithProviders(<RecordSourceBadges lng="en" sources={[CREATED]} />);

    act(() => badge().click());

    await waitFor(() => expect(toast.warning).toHaveBeenCalledWith(words));
    expect(nav.push).not.toHaveBeenCalled();
    expect(badge()).toBeInTheDocument();
  });

  it('says the mailbox could not be read when the way back itself fails', async () => {
    api.get.mockRejectedValueOnce(new Error('network'));
    renderWithProviders(<RecordSourceBadges lng="en" sources={[CREATED]} />);

    act(() => badge().click());

    await waitFor(() =>
      expect(toast.warning).toHaveBeenCalledWith(
        'The mailbox could not be read just now. Try again in a moment.'
      )
    );
    expect(nav.push).not.toHaveBeenCalled();
  });
});
