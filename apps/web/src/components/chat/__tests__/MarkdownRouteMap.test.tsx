import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { createInstance } from 'i18next';
import { I18nextProvider, initReactI18next } from 'react-i18next';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { installScreenObserver, type ScreenObserverHandle } from '@/__tests__/screen-observer';
import { renderWithProviders } from '@/__tests__/test-utils';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import { PAID_MAP_DWELL_MS } from '@/hooks/usePaidMap';
import { apiClient } from '@/lib/api-client';
import { loadRouteMaps, mountRouteMap } from '@/lib/google-route-map';
import { reportRouteMapLoad } from '@/lib/route-map-metering';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { MarkdownContent } from '../MarkdownContent';

vi.mock('react-i18next', async original => original<typeof import('react-i18next')>());
vi.mock('@/lib/google-route-map', () => ({ loadRouteMaps: vi.fn(), mountRouteMap: vi.fn() }));
vi.mock('@/lib/route-map-metering', async original => ({
  ...(await original<typeof import('@/lib/route-map-metering')>()),
  reportRouteMapLoad: vi.fn(),
}));
const wire = JSON.stringify({
  version: 1,
  primary_id: 'route-1',
  omitted_count: 0,
  routes: [
    { id: 'route-0', polyline: '??_ibE_ibE', distance_meters: 0, duration_seconds: 0 },
    { id: 'route-1', polyline: '??_seK_seK', distance_meters: 1200, duration_seconds: 180 },
  ],
});
const html = `<div class="lia-route-map" data-route-map="${wire.replaceAll('"', '&quot;')}"><a href="https://www.google.com/maps">SOURCE_MAP</a></div>`;
const seed: AppConfig = {
  sse: { heartbeat_interval_seconds: 30 },
  rate_limits: { enabled: true, per_minute: 30, burst: 10 },
  i18n: { supported_languages: ['en', 'fr'], default_language: 'en' },
  features: {
    interactive_route_maps_enabled: true,
    tool_approval_enabled: true,
    attachments_enabled: true,
    rag_spaces_enabled: false,
    rag_spaces_embedding_model: 'none',
    journals_enabled: false,
  },
  route_maps: { enabled: true, estimated_cost_eur: '0.006' },
  api_version: '1',
};
const grant = { api_key: 'public-browser-key', load_token: 'account-bound-grant' };
const controller = { select: vi.fn(), fit: vi.fn(), destroy: vi.fn() };
async function view(language = 'en', config: AppConfig | null = seed, content = html) {
  const i18n = createInstance();
  await i18n.use(initReactI18next).init({
    lng: language,
    fallbackLng: false,
    resources: { en: { translation: en }, fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
  return {
    i18n,
    ...renderWithProviders(
      <I18nextProvider i18n={i18n}>
        <AppConfigSeedContext.Provider value={config}>
          <MarkdownContent content={content} />
        </AppConfigSeedContext.Provider>
      </I18nextProvider>
    ),
  };
}
let onScreen: ScreenObserverHandle;
/** The card comes on screen and stays: its map is asked for with nobody clicking. */
const seen = () => onScreen.reveal(PAID_MAP_DWELL_MS);
beforeEach(() => {
  onScreen = installScreenObserver();
  vi.mocked(loadRouteMaps).mockResolvedValue({
    MapTypeControlStyle: { DROPDOWN_MENU: 1 },
    Map: vi.fn(),
    Polyline: vi.fn(),
    LatLngBounds: vi.fn(),
    event: { clearInstanceListeners: vi.fn() },
  });
  vi.mocked(mountRouteMap).mockImplementation(
    (_maps, _element, _data, _select, _failure, onConstruct) => {
      onConstruct?.();
      return controller;
    }
  );
  vi.mocked(reportRouteMapLoad).mockResolvedValue();
  vi.spyOn(apiClient, 'post').mockResolvedValue(grant);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});
describe('exact route map from sanitized archived HTML', () => {
  it.each([
    {
      language: 'en',
      activate: 'Explore map',
      primary: 'Primary',
      alternative: 'Alternative 1',
      region: 'Interactive route map',
    },
    {
      language: 'fr',
      activate: 'Explorer la carte',
      primary: 'Principal',
      alternative: 'Alternative 1',
      region: 'Carte interactive des itinéraires',
    },
  ])(
    'comes by itself in $language once on screen, with no offer to click, and changes facts without another paid load',
    async sample => {
      const result = await view(sample.language);
      // Mounted is not looked at: nothing is admitted, loaded or billed, and nothing is offered.
      expect(screen.queryByRole('button', { name: sample.activate })).toBeNull();
      expect(screen.getByText(/0[.,]006/)).toBeVisible();
      expect(screen.getByRole('link', { name: 'SOURCE_MAP' })).toBeVisible();
      await onScreen.conceal();
      expect(apiClient.post).not.toHaveBeenCalled();
      expect(loadRouteMaps).not.toHaveBeenCalled();

      await seen();
      await screen.findByRole('region', { name: sample.region });
      expect(screen.queryByRole('button', { name: sample.activate })).toBeNull();
      expect(screen.getByText(/0[.,]006/)).toBeVisible();
      expect(screen.getByRole('button', { name: new RegExp(sample.primary) })).toHaveAttribute(
        'aria-pressed',
        'true'
      );
      const alternative = screen.getByRole('button', { name: new RegExp(sample.alternative) });
      fireEvent.click(alternative);
      expect(alternative).toHaveAttribute('aria-pressed', 'true');
      expect(screen.getByRole('status')).toHaveTextContent('0 km · 0 min');
      expect(apiClient.post).toHaveBeenCalledExactlyOnceWith(
        '/connectors/google-maps/load-admissions',
        undefined,
        expect.objectContaining({ signal: expect.any(AbortSignal) })
      );
      expect(reportRouteMapLoad).toHaveBeenCalledExactlyOnceWith('account-bound-grant');
      expect(controller.select).toHaveBeenLastCalledWith('route-0');
      result.unmount();
      expect(controller.destroy).toHaveBeenCalledOnce();
    }
  );
  it.each([
    { language: 'en', activate: 'Explore map', region: 'Interactive route map' },
    {
      language: 'fr',
      activate: 'Explorer la carte',
      region: 'Carte interactive des itinéraires',
    },
  ])(
    'asks in $language, saying nothing, when its own load is refused, and keeps the focus of whoever asks',
    async sample => {
      vi.mocked(apiClient.post).mockRejectedValueOnce(new Error('too many maps this minute'));
      await view(sample.language);
      await seen();

      const activate = await screen.findByRole('button', { name: sample.activate });
      expect(screen.queryByRole('alert')).toBeNull();
      expect(screen.getByRole('link', { name: 'SOURCE_MAP' })).toBeVisible();
      expect(loadRouteMaps).not.toHaveBeenCalled();
      expect(reportRouteMapLoad).not.toHaveBeenCalled();
      // Refused once, it never tries again by itself.
      expect(onScreen.watched()).toBe(0);

      activate.focus();
      fireEvent.click(activate);
      await screen.findByRole('region', { name: sample.region });
      expect(activate).toHaveFocus();
      expect(activate).toHaveAttribute('aria-disabled', 'true');
      expect(apiClient.post).toHaveBeenCalledTimes(2);
      expect(mountRouteMap).toHaveBeenCalledOnce();
      expect(reportRouteMapLoad).toHaveBeenCalledExactlyOnceWith('account-bound-grant');
    }
  );
  it('refuses a malformed admission before loading any external SDK', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ api_key: { unsafe: 'shape' }, load_token: null });
    await view();
    await seen();
    const activate = await screen.findByRole('button', { name: 'Explore map' });
    expect(screen.queryByRole('alert')).toBeNull();
    fireEvent.click(activate);
    await screen.findByRole('alert');
    expect(loadRouteMaps).not.toHaveBeenCalled();
    expect(reportRouteMapLoad).not.toHaveBeenCalled();
  });
  it('receives the authenticated layout config when it arrives after the card', async () => {
    const result = await view('en', null);
    expect(screen.queryByText(/0[.,]006/)).toBeNull();
    expect(onScreen.watched()).toBe(0);
    await seen();
    expect(apiClient.post).not.toHaveBeenCalled();
    result.rerender(
      <I18nextProvider i18n={result.i18n}>
        <AppConfigSeedContext.Provider value={seed}>
          <MarkdownContent content={html} />
        </AppConfigSeedContext.Provider>
      </I18nextProvider>
    );
    expect(screen.getByText(/0[.,]006/)).toBeVisible();
    await seen();
    expect(await screen.findByRole('region', { name: 'Interactive route map' })).toBeVisible();
  });
  it('retains the source on configuration/geometry refusal without SDK requests', async () => {
    await view(
      'en',
      { ...seed, route_maps: { enabled: false } },
      html.replace('route-1', 'unknown')
    );
    expect(screen.getByRole('link', { name: 'SOURCE_MAP' })).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Explore map' })).toBeNull();
    expect(onScreen.watched()).toBe(0);
    await seen();
    expect(apiClient.post).not.toHaveBeenCalled();
  });
  it('watches nothing under a fold nobody opened, and loads once the fold shows the card', async () => {
    const result = await view(
      'en',
      seed,
      `<details class="lia-card-collection" data-card-version="2"><summary>See more (1)</summary><div class="lia-card-collection__content">${html}</div></details>`
    );
    expect(onScreen.watched()).toBe(0);
    await seen();
    expect(apiClient.post).not.toHaveBeenCalled();

    const details = result.container.querySelector('details');
    if (!details) throw new Error('Missing native disclosure');
    await act(async () => {
      details.open = true;
      fireEvent(details, new Event('toggle'));
    });
    expect(onScreen.watched()).toBe(1);
    await seen();
    expect(await screen.findByRole('region', { name: 'Interactive route map' })).toBeVisible();
    expect(apiClient.post).toHaveBeenCalledOnce();
  });
  it('keeps the source and says nothing on SDK failure, then tells the failure of an asked load', async () => {
    vi.mocked(loadRouteMaps).mockRejectedValue(new Error('SDK unavailable'));
    await view();
    await seen();
    const button = await screen.findByRole('button', { name: 'Explore map' });
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByRole('link', { name: 'SOURCE_MAP' })).toBeVisible();
    button.focus();
    fireEvent.click(button);
    await screen.findByRole('alert');
    expect(button).toHaveFocus();
    expect(screen.getByRole('link', { name: 'SOURCE_MAP' })).toBeVisible();
    expect(reportRouteMapLoad).not.toHaveBeenCalled();
  });
  it('admits one load however long the card stays on screen and never constructs a map after unmount', async () => {
    let resolve: ((value: { api_key: string; load_token: string }) => void) | undefined;
    vi.mocked(apiClient.post).mockReturnValue(
      new Promise(done => {
        resolve = done;
      })
    );
    const result = await view();
    await seen();
    await seen();
    expect(apiClient.post).toHaveBeenCalledOnce();
    result.unmount();
    await act(async () => resolve?.({ api_key: 'public-key', load_token: 'grant' }));
    expect(mountRouteMap).not.toHaveBeenCalled();
    expect(reportRouteMapLoad).not.toHaveBeenCalled();
  });
  it('refuses repeated pending requests of the person', async () => {
    let resolve: ((value: { api_key: string; load_token: string }) => void) | undefined;
    vi.mocked(apiClient.post)
      .mockRejectedValueOnce(new Error('too many maps this minute'))
      .mockReturnValue(
        new Promise(done => {
          resolve = done;
        })
      );
    await view();
    await seen();
    const button = await screen.findByRole('button', { name: 'Explore map' });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(apiClient.post).toHaveBeenCalledTimes(2);
    await act(async () => resolve?.(grant));
    expect(await screen.findByRole('region', { name: 'Interactive route map' })).toBeVisible();
    fireEvent.click(button);
    expect(apiClient.post).toHaveBeenCalledTimes(2);
    expect(mountRouteMap).toHaveBeenCalledOnce();
  });
  it('retries a lost report with the same grant and never constructs another map', async () => {
    vi.mocked(reportRouteMapLoad)
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce();
    await view();
    await seen();
    await screen.findByRole('alert');
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
    expect(vi.mocked(reportRouteMapLoad).mock.calls).toEqual([
      ['account-bound-grant'],
      ['account-bound-grant'],
    ]);
    expect(mountRouteMap).toHaveBeenCalledOnce();
  });
  it('reports once while the report Retry is on its way, then hands the keyboard on', async () => {
    const report = Promise.withResolvers<void>();
    vi.mocked(reportRouteMapLoad)
      .mockRejectedValueOnce(new Error('offline'))
      .mockReturnValueOnce(report.promise);
    await view();
    await seen();
    await screen.findByRole('alert');
    const retry = screen.getByRole('button', { name: 'Retry' });
    retry.focus();
    fireEvent.click(retry);
    fireEvent.click(retry);
    expect(reportRouteMapLoad).toHaveBeenCalledTimes(2);

    await act(async () => report.resolve());
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
    expect(document.body).not.toHaveFocus();
  });
});
