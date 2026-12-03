/** A single-use confirmation must survive translation and effect lifecycles. */
import { StrictMode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import { TranslationsProvider } from '@/components/TranslationsProvider';
import type { Language } from '@/i18n/settings';
import fr from '../../../../../../locales/fr/translation.json';
import en from '../../../../../../locales/en/translation.json';

vi.unmock('react-i18next');

const route = vi.hoisted(() => ({ token: 'verification+token/with=encoding' as string | null }));
vi.mock('next/navigation', () => ({
  useSearchParams: () => new URLSearchParams(route.token ? { token: route.token } : {}),
}));

import VerifyEmailPage from '../page';

const fetchMock = vi.fn<typeof fetch>();
const resources = { fr: { translation: fr }, en: { translation: en } };

function page(locale: Language = 'fr', strict = false) {
  const content = (
    <TranslationsProvider locale={locale} namespaces={['translation']} resources={resources}>
      <VerifyEmailPage />
    </TranslationsProvider>
  );
  return strict ? <StrictMode>{content}</StrictMode> : content;
}

beforeEach(() => {
  route.token = 'verification+token/with=encoding';
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockImplementation(async () => Response.json({}, { status: 401 }));
});

afterEach(() => vi.unstubAllGlobals());

describe('email confirmation', () => {
  it.each([true, false])('shows the server activation decision (%s)', async active => {
    fetchMock.mockResolvedValueOnce(Response.json({ is_active: active }));
    render(page());

    expect(await screen.findByText(fr.auth.verify_email.success_title)).toBeInTheDocument();
    expect(
      screen.getByText(
        active ? fr.auth.verify_email.success_hint_active : fr.auth.verify_email.success_hint
      )
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe(
      '/api/v1/auth/verify-email?token=verification%2Btoken%2Fwith%3Dencoding'
    );
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST');
  });

  it('keeps success when the real translation provider renders again', async () => {
    fetchMock.mockResolvedValueOnce(Response.json({ is_active: true }));
    const view = render(page());
    await screen.findByText(fr.auth.verify_email.success_title);

    await act(async () => view.rerender(page()));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(screen.getByText(fr.auth.verify_email.success_title)).toBeInTheDocument();
    expect(screen.queryByText('Unauthorized')).not.toBeInTheDocument();
  });

  it('joins the pending request across StrictMode effect replay', async () => {
    const answer = Promise.withResolvers<Response>();
    fetchMock.mockReturnValueOnce(answer.promise);
    render(page('fr', true));

    const sent = fetchMock.mock.calls.length;
    await act(async () => answer.resolve(Response.json({ is_active: true })));

    expect(sent).toBe(1);
    expect(await screen.findByText(fr.auth.verify_email.success_title)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('translates a pending verification without spending its token again', async () => {
    const answer = Promise.withResolvers<Response>();
    fetchMock.mockReturnValueOnce(answer.promise);
    const view = render(page());

    view.rerender(page('en'));
    const sent = fetchMock.mock.calls.length;
    await act(async () => answer.resolve(Response.json({ is_active: true })));

    expect(sent).toBe(1);
    expect(await screen.findByText(en.auth.verify_email.success_title)).toBeInTheDocument();
  });

  it('ignores a late refusal from a previous link', async () => {
    const previous = Promise.withResolvers<Response>();
    fetchMock.mockReturnValueOnce(previous.promise);
    fetchMock.mockResolvedValueOnce(Response.json({ is_active: true }));
    const view = render(page());

    route.token = 'another-token';
    view.rerender(page());
    await screen.findByText(fr.auth.verify_email.success_title);
    await act(async () => previous.resolve(Response.json({}, { status: 401 })));

    expect(screen.getByText(fr.auth.verify_email.success_title)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('renders a missing-token refusal without contacting the API', () => {
    route.token = null;
    render(page());

    expect(screen.getByText(fr.auth.verify_email.error_missing_token)).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('explains a real refusal in the current language and never reports success', async () => {
    const view = render(page());
    await screen.findByText(fr.auth.verify_email.error_title);
    view.rerender(page('en'));

    await waitFor(() =>
      expect(screen.getByText(en.auth.verify_email.error_invalid_token)).toBeInTheDocument()
    );
    expect(screen.queryByText('Unauthorized')).not.toBeInTheDocument();
    expect(screen.queryByText(en.auth.verify_email.success_title)).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
