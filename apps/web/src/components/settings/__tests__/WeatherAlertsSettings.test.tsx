/**
 * The weather alerts settings (2026-11-20), through the real hooks and query
 * layer: only the HTTP client is replaced, so every assertion follows a request
 * the server would really receive and an answer it would really give.
 *
 * The section exists where the deployment mounts weather alerts; it shows the
 * RECORD whatever the operator's switch says (ADR-280) and closes the acts under
 * it; every act adopts the server's answer in place; a threshold the measure's
 * published bounds refuse is stated and never sent; the paid preview says what
 * would be notified, or why nothing could be read.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  act,
  fireEvent,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import type {
  WeatherAlertFiringPage,
  WeatherAlertPreview,
  WeatherAlertRule,
  WeatherAlertsOverview,
} from '@/types/weather-alerts';

const http = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return {
    ...original,
    default: {
      ...original.default,
      get: http.get,
      post: http.post,
      patch: http.patch,
      delete: http.del,
    },
  };
});

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock('sonner', () => ({ toast }));

const OWNER = 'owner-1';
const account = vi.hoisted(() => ({ id: 'owner-1' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: account.id } }) }));

// The global stub echoes keys without interpolating; a row's actions are told
// apart by the rule they name, so this one keeps the `name` it was given.
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, params?: { name?: string }) => (params?.name ? `${key}:${params.name}` : key),
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));

import { publishApplicationResources } from '@/lib/application-resources';
import { WeatherAlertsSettings } from '../WeatherAlertsSettings';

function rule(overrides: Partial<WeatherAlertRule> = {}): WeatherAlertRule {
  return {
    id: 'r-1',
    name: 'Gel matinal',
    metric: 'temperature',
    operator: 'lte',
    threshold: 0,
    window: 'next_24h',
    place: 'all',
    severity: 'warning',
    enabled: true,
    created_at: '2026-11-20T08:00:00Z',
    updated_at: '2026-11-20T08:00:00Z',
    ...overrides,
  };
}

function overview(overrides: Partial<WeatherAlertsOverview> = {}): WeatherAlertsOverview {
  return {
    preferences: {
      enabled: false,
      official_level: 'severe',
      notify_start_hour: 7,
      notify_end_hour: 22,
    },
    rules: [],
    max_rules: 20,
    name_max_length: 80,
    metrics: [
      { metric: 'temperature', unit: '°C', minimum: -50, maximum: 60, step: 0.5 },
      { metric: 'wind_gust', unit: 'km/h', minimum: 0, maximum: 250, step: 5 },
    ],
    presets: [
      {
        key: 'frost',
        metric: 'temperature',
        operator: 'lte',
        threshold: 0,
        window: 'next_24h',
        severity: 'warning',
      },
    ],
    position: 'known',
    home: 'unknown',
    ...overrides,
  };
}

const HISTORY: WeatherAlertFiringPage = {
  items: [
    {
      id: 'f-1',
      kind: 'rule',
      rule_id: 'r-1',
      title: 'Gel matinal',
      severity: 'warning',
      place: 'home',
      metric: 'temperature',
      operator: 'lte',
      threshold: 0,
      observed: -3,
      event_at: '2026-11-21T06:00:00Z',
      status: 'delivered',
      claimed_at: '2026-11-20T19:00:00Z',
    },
  ],
  total: 1,
};

interface Serve {
  mounted?: boolean;
  operatorOn?: boolean;
  data?: WeatherAlertsOverview;
}

/** The HTTP client answering the app configuration, the overview and the history. */
function serve({ mounted = true, operatorOn = true, data = overview() }: Serve = {}) {
  http.get.mockImplementation(async (path: string) => {
    if (path === '/config')
      return {
        features: { weather_alerts_enabled: mounted },
        capabilities: operatorOn
          ? undefined
          : { weather_alerts: { enabled: false, family: 'work' } },
      };
    if (path === '/weather-alerts') return data;
    if (path === '/weather-alerts/history') return HISTORY;
    throw new Error(`unexpected read ${path}`);
  });
}

const paths = (mock: typeof http.get) => mock.mock.calls.map(call => call[0]);

/** Open a fold: its native `<summary>` is the toggle. */
async function openFold(title: string) {
  const summary = (await screen.findByText(title)).closest('summary');
  if (!summary) throw new Error(`no fold titled ${title}`);
  fireEvent.click(summary);
}

function renderSection() {
  return renderWithProviders(<WeatherAlertsSettings lng="fr" />);
}

beforeEach(() => {
  account.id = OWNER;
  for (const mock of Object.values(http)) mock.mockReset();
  toast.success.mockReset();
  toast.error.mockReset();
});

describe('where the section exists', () => {
  it('is absent, and reads nothing of its own, where the deployment mounts no weather alerts', async () => {
    serve({ mounted: false });
    const { container } = renderSection();

    await waitFor(() => expect(paths(http.get)).toContain('/config'));
    expect(container).toBeEmptyDOMElement();
    expect(paths(http.get)).not.toContain('/weather-alerts');
  });

  it("shows the person's rules, their places and their switch once read", async () => {
    serve({ data: overview({ rules: [rule()] }) });
    renderSection();

    expect(await screen.findByText('Gel matinal')).toBeVisible();
    expect(
      screen.getByRole('switch', { name: 'settings.weather_alerts.enable' })
    ).not.toBeChecked();
    expect(screen.getByText('settings.weather_alerts.places.position_known')).toBeVisible();
    expect(screen.getByText('settings.weather_alerts.places.home_unknown')).toBeVisible();
    // A place is known: no detour through the location settings is offered.
    expect(screen.queryByRole('link', { name: 'settings.weather_alerts.places.set' })).toBeNull();
  });

  it('sends the person to the location settings when no place is known', async () => {
    serve({ data: overview({ position: 'unknown', home: 'unknown' }) });
    renderSection();

    expect(
      await screen.findByRole('link', { name: 'settings.weather_alerts.places.set' })
    ).toHaveAttribute('href', '/fr/dashboard/settings?section=location');
  });

  it('offers to read again after a failed first read, and shows what the second read brings', async () => {
    let attempts = 0;
    http.get.mockImplementation(async (path: string) => {
      if (path === '/config') return { features: { weather_alerts_enabled: true } };
      attempts += 1;
      if (attempts === 1) throw new ApiError('boom', 500);
      return overview({ rules: [rule()] });
    });
    renderSection();

    fireEvent.click(await screen.findByRole('button', { name: 'common.retry' }));
    expect(await screen.findByText('Gel matinal')).toBeVisible();
  });
});

describe('the acts', () => {
  it("turning the alerts on adopts the server's answer in place", async () => {
    serve();
    http.patch.mockResolvedValue({ ...overview().preferences, enabled: true });
    renderSection();

    const toggle = await screen.findByRole('switch', { name: 'settings.weather_alerts.enable' });
    fireEvent.click(toggle);

    await waitFor(() => expect(toggle).toBeChecked());
    expect(http.patch.mock.calls[0].slice(0, 2)).toEqual([
      '/weather-alerts/preferences',
      { enabled: true },
    ]);
    expect(toast.success).toHaveBeenCalledWith('settings.weather_alerts.saved');
  });

  it('a preset fills the form, and the saved rule joins the list as the server returned it', async () => {
    serve();
    http.post.mockResolvedValue(rule({ id: 'r-new', name: 'Gel du matin' }));
    renderSection();

    fireEvent.click(
      await screen.findByRole('button', { name: 'settings.weather_alerts.add_rule' })
    );
    const form = screen.getByRole('form', { name: 'settings.weather_alerts.form.new_title' });
    fireEvent.click(
      within(form).getByRole('button', { name: 'settings.weather_alerts.preset.frost' })
    );
    expect(within(form).getByLabelText('settings.weather_alerts.form.name')).toHaveValue(
      'settings.weather_alerts.preset.frost'
    );
    expect(within(form).getByLabelText('settings.weather_alerts.form.name')).toHaveAttribute(
      'maxLength',
      '80'
    );
    fireEvent.click(
      within(form).getByRole('button', { name: 'settings.weather_alerts.form.save' })
    );

    await waitFor(() => expect(screen.queryByRole('form')).toBeNull());
    expect(http.post.mock.calls[0].slice(0, 2)).toEqual([
      '/weather-alerts/rules',
      {
        name: 'settings.weather_alerts.preset.frost',
        metric: 'temperature',
        operator: 'lte',
        threshold: 0,
        window: 'next_24h',
        place: 'all',
        severity: 'warning',
        enabled: true,
      },
    ]);
    expect(screen.getByText('Gel du matin')).toBeVisible();
  });

  it("states a threshold outside the measure's published bounds and never sends it", async () => {
    serve();
    renderSection();

    fireEvent.click(
      await screen.findByRole('button', { name: 'settings.weather_alerts.add_rule' })
    );
    const form = screen.getByRole('form', { name: 'settings.weather_alerts.form.new_title' });
    fireEvent.change(within(form).getByLabelText('settings.weather_alerts.form.name'), {
      target: { value: 'Chaleur' },
    });
    const threshold = within(form).getByLabelText(
      'settings.weather_alerts.form.threshold_with_unit'
    );
    fireEvent.change(threshold, { target: { value: '99' } });
    fireEvent.click(
      within(form).getByRole('button', { name: 'settings.weather_alerts.form.save' })
    );

    expect(
      await within(form).findByText('settings.weather_alerts.form.threshold_bounds')
    ).toBeVisible();
    expect(threshold).toHaveAttribute('aria-invalid', 'true');
    expect(http.post).not.toHaveBeenCalled();
  });

  it('a nameless rule is stated and never sent', async () => {
    serve();
    renderSection();

    fireEvent.click(
      await screen.findByRole('button', { name: 'settings.weather_alerts.add_rule' })
    );
    const form = screen.getByRole('form', { name: 'settings.weather_alerts.form.new_title' });
    fireEvent.click(
      within(form).getByRole('button', { name: 'settings.weather_alerts.form.save' })
    );

    expect(
      await within(form).findByText('settings.weather_alerts.form.name_required')
    ).toBeVisible();
    expect(http.post).not.toHaveBeenCalled();
  });

  it('a refused save keeps the form open and says so', async () => {
    serve();
    http.post.mockRejectedValue(new ApiError('weather_alert_rules_limit', 422));
    renderSection();

    fireEvent.click(
      await screen.findByRole('button', { name: 'settings.weather_alerts.add_rule' })
    );
    const form = screen.getByRole('form', { name: 'settings.weather_alerts.form.new_title' });
    fireEvent.click(
      within(form).getByRole('button', { name: 'settings.weather_alerts.preset.frost' })
    );
    fireEvent.click(
      within(form).getByRole('button', { name: 'settings.weather_alerts.form.save' })
    );

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.weather_alerts.save_error')
    );
    expect(
      screen.getByRole('form', { name: 'settings.weather_alerts.form.new_title' })
    ).toBeVisible();
  });

  it('pausing a rule shows it paused once the server agrees', async () => {
    serve({ data: overview({ rules: [rule()] }) });
    http.patch.mockResolvedValue(rule({ enabled: false }));
    renderSection();

    fireEvent.click(
      await screen.findByRole('button', {
        name: 'settings.weather_alerts.actions.pause:Gel matinal',
      })
    );

    expect(await screen.findByText('settings.weather_alerts.paused')).toBeVisible();
    expect(http.patch.mock.calls[0].slice(0, 2)).toEqual([
      '/weather-alerts/rules/r-1',
      { enabled: false },
    ]);
  });

  it('a deleted rule leaves the list once the server agrees, and stays when it refuses', async () => {
    serve({ data: overview({ rules: [rule(), rule({ id: 'r-2', name: 'Rafales' })] }) });
    http.del.mockResolvedValueOnce(undefined).mockRejectedValueOnce(new ApiError('boom', 500));
    renderSection();

    fireEvent.click(
      await screen.findByRole('button', {
        name: 'settings.weather_alerts.actions.delete:Gel matinal',
      })
    );
    // The deletion is confirmed first, the rule named.
    const dialog = await screen.findByRole('alertdialog');
    expect(dialog).toHaveTextContent('settings.weather_alerts.delete_confirm:Gel matinal');
    fireEvent.click(within(dialog).getByRole('button', { name: 'common.delete' }));
    await waitFor(() => expect(screen.queryByText('Gel matinal')).toBeNull());
    expect(paths(http.del)).toEqual(['/weather-alerts/rules/r-1']);
    expect(toast.success).toHaveBeenCalledWith('settings.weather_alerts.deleted');

    fireEvent.click(
      screen.getByRole('button', { name: 'settings.weather_alerts.actions.delete:Rafales' })
    );
    fireEvent.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'common.delete' })
    );
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.weather_alerts.save_error')
    );
    expect(screen.getByText('Rafales')).toBeVisible();
  });

  it('a deletion cancelled in its confirmation sends nothing', async () => {
    serve({ data: overview({ rules: [rule()] }) });
    renderSection();

    fireEvent.click(
      await screen.findByRole('button', {
        name: 'settings.weather_alerts.actions.delete:Gel matinal',
      })
    );
    fireEvent.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'common.cancel' })
    );

    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(http.del).not.toHaveBeenCalled();
    expect(screen.getByText('Gel matinal')).toBeVisible();
  });

  it('no rule can be added past the published limit, and the limit is said', async () => {
    serve({ data: overview({ max_rules: 1, rules: [rule()] }) });
    renderSection();

    expect(
      await screen.findByRole('button', { name: 'settings.weather_alerts.add_rule' })
    ).toBeDisabled();
    expect(screen.getByText('settings.weather_alerts.limit_reached')).toBeVisible();
  });
});

describe('what the assistant changed', () => {
  it('keeps one rule when synchronization sees the creation before its HTTP reply', async () => {
    serve();
    const created = rule({ id: 'created', name: 'Frost' });
    const pending = Promise.withResolvers<WeatherAlertRule>();
    http.post.mockReturnValue(pending.promise);
    renderSection();
    fireEvent.click(
      await screen.findByRole('button', { name: 'settings.weather_alerts.add_rule' })
    );
    fireEvent.click(screen.getByRole('button', { name: 'settings.weather_alerts.preset.frost' }));
    try {
      fireEvent.click(screen.getByRole('button', { name: 'settings.weather_alerts.form.save' }));
      serve({ data: overview({ rules: [created] }) });
      act(() => publishApplicationResources(OWNER, new Set(['weather_alerts'])));
      await screen.findByText('Frost', { exact: true });
      await act(async () => pending.resolve(created));
      expect(screen.getAllByText('Frost', { exact: true })).toHaveLength(1);
    } finally {
      await act(async () => pending.resolve(created));
    }
  });

  it('keeps an acknowledged modification when an older overview finishes later', async () => {
    serve({ data: overview({ rules: [rule()] }) });
    http.patch.mockResolvedValue(rule({ enabled: false }));
    renderSection();
    await screen.findByText('Gel matinal');
    const pending = Promise.withResolvers<WeatherAlertsOverview>();
    http.get.mockReturnValueOnce(pending.promise);
    try {
      act(() => publishApplicationResources(OWNER, new Set(['weather_alerts'])));
      await waitFor(() => expect(http.get).toHaveBeenCalledTimes(3));
      fireEvent.click(
        screen.getByRole('button', {
          name: 'settings.weather_alerts.actions.pause:Gel matinal',
        })
      );
      await screen.findByText('settings.weather_alerts.paused');
      await act(async () => pending.resolve(overview({ rules: [rule()] })));
      expect(screen.getByText('settings.weather_alerts.paused')).toBeVisible();
    } finally {
      await act(async () => pending.resolve(overview({ rules: [rule()] })));
    }
  });

  it('admits one row mutation while its response is pending', async () => {
    serve({ data: overview({ rules: [rule()] }) });
    const pending = Promise.withResolvers<WeatherAlertRule>();
    http.patch.mockReturnValue(pending.promise);
    renderSection();
    const pause = await screen.findByRole('button', {
      name: 'settings.weather_alerts.actions.pause:Gel matinal',
    });
    try {
      act(() => {
        fireEvent.click(pause);
        fireEvent.click(pause);
      });
      expect(http.patch).toHaveBeenCalledTimes(1);
      expect(
        screen.getByRole('button', {
          name: 'settings.weather_alerts.actions.delete:Gel matinal',
        })
      ).toBeDisabled();
    } finally {
      await act(async () => pending.resolve(rule({ enabled: false })));
    }
    expect(screen.getByText('settings.weather_alerts.paused')).toBeVisible();
  });

  it("is read again when a conversation changes the person's weather alerts", async () => {
    let reads = 0;
    http.get.mockImplementation(async (path: string) => {
      if (path === '/config') return { features: { weather_alerts_enabled: true } };
      reads += 1;
      return overview({ rules: reads === 1 ? [] : [rule({ name: 'Gel créé par LIA' })] });
    });
    renderSection();
    expect(await screen.findByText('settings.weather_alerts.rules_empty')).toBeVisible();

    // Another account's change, or another resource, reads nothing.
    publishApplicationResources('someone-else', new Set(['weather_alerts']));
    publishApplicationResources(OWNER, new Set(['reminders']));
    expect(reads).toBe(1);

    await act(async () => publishApplicationResources(OWNER, new Set(['weather_alerts'])));
    expect(await screen.findByText('Gel créé par LIA')).toBeVisible();
  });
});

describe("under the operator's switch (ADR-280)", () => {
  it('closes an already open form when the configuration withdraws the capability', async () => {
    serve();
    const config = Promise.withResolvers<AppConfig>();
    const ordinary = http.get.getMockImplementation();
    http.get.mockImplementation((path: string) =>
      path === '/config' ? config.promise : ordinary?.(path)
    );
    renderWithProviders(
      <AppConfigSeedContext.Provider
        value={appConfigFixture({ features: { weather_alerts_enabled: true } })}
      >
        <WeatherAlertsSettings lng="fr" />
      </AppConfigSeedContext.Provider>
    );
    try {
      fireEvent.click(
        await screen.findByRole('button', { name: 'settings.weather_alerts.add_rule' })
      );
      fireEvent.click(screen.getByRole('button', { name: 'settings.weather_alerts.preset.frost' }));
      await act(async () =>
        config.resolve(
          appConfigFixture({
            features: { weather_alerts_enabled: true },
            capabilities: { weather_alerts: { enabled: false, family: 'work' } },
          })
        )
      );
      const save = screen.getByRole('button', { name: 'settings.weather_alerts.form.save' });
      expect(save).toBeDisabled();
      fireEvent.submit(screen.getByRole('form'));
      expect(http.post).not.toHaveBeenCalled();
      expect(
        screen.getByRole('button', { name: 'settings.weather_alerts.form.cancel' })
      ).toBeEnabled();
    } finally {
      await act(async () => config.resolve(appConfigFixture()));
    }
  });

  it('keeps the record readable and deletable, and closes every other act', async () => {
    serve({ operatorOn: false, data: overview({ rules: [rule()] }) });
    renderSection();

    expect(await screen.findByText('settings.weather_alerts.switched_off')).toHaveAttribute(
      'role',
      'status'
    );
    expect(screen.getByText('Gel matinal')).toBeVisible();
    expect(screen.getByRole('switch', { name: 'settings.weather_alerts.enable' })).toBeDisabled();
    expect(screen.getByRole('combobox', { name: 'common.start_hour_label' })).toBeDisabled();
    expect(screen.getByRole('combobox', { name: 'common.end_hour_label' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'settings.weather_alerts.add_rule' })).toBeDisabled();
    expect(
      screen.getByRole('button', { name: 'settings.weather_alerts.actions.edit:Gel matinal' })
    ).toBeDisabled();
    expect(
      screen.getByRole('button', { name: 'settings.weather_alerts.actions.delete:Gel matinal' })
    ).toBeEnabled();
  });
});

describe('what the alerts did and would do', () => {
  const preview: WeatherAlertPreview = {
    triggers: [
      {
        kind: 'rule',
        rule_id: 'r-1',
        title: 'Gel noir',
        severity: 'critical',
        place: 'home',
        metric: 'temperature',
        operator: 'lte',
        threshold: 0,
        observed: -2,
        event_at: '2026-11-21T06:00:00Z',
        quiet_hours_pass: true,
      },
    ],
    position: 'no_place',
    home: 'read',
  };

  async function openPreview() {
    await openFold('settings.weather_alerts.preview.title');
    // The fold opens on its `toggle` event, a task after the click.
    fireEvent.click(
      await screen.findByRole('button', { name: 'settings.weather_alerts.preview.run' })
    );
  }

  it.each(['unavailable', 'not_covered', 'incomplete'] as const)(
    'does not announce no alert when the reading is %s',
    async home => {
      serve();
      http.post.mockResolvedValue({ ...preview, home, triggers: [] } satisfies WeatherAlertPreview);
      renderSection();
      await openPreview();
      expect(await screen.findByText('settings.weather_alerts.preview.incomplete')).toBeVisible();
      expect(screen.queryByText('settings.weather_alerts.preview.none')).not.toBeInTheDocument();
    }
  );

  it('offers a retry when history cannot be read', async () => {
    serve();
    const ordinary = http.get.getMockImplementation();
    let historyCalls = 0;
    http.get.mockImplementation(async (path: string) => {
      if (path !== '/weather-alerts/history') return ordinary?.(path);
      if (++historyCalls === 1) throw new ApiError('unavailable', 503);
      return HISTORY;
    });
    renderSection();
    await openFold('settings.weather_alerts.history.title');
    fireEvent.click(await screen.findByRole('button', { name: 'common.retry' }));
    expect(await screen.findByText('Gel matinal')).toBeVisible();
    expect(historyCalls).toBe(2);
  });

  it('retires records, forms and a pending preview when the account changes', async () => {
    serve({ data: overview({ rules: [rule()] }) });
    const pending = Promise.withResolvers<WeatherAlertPreview>();
    http.post.mockReturnValue(pending.promise);
    const view = renderSection();
    try {
      await openPreview();
      fireEvent.click(screen.getByRole('button', { name: 'settings.weather_alerts.add_rule' }));
      fireEvent.change(screen.getByLabelText('settings.weather_alerts.form.name'), {
        target: { value: 'Private draft A' },
      });
      account.id = 'owner-2';
      serve({ data: overview({ rules: [rule({ id: 'second', name: 'Rule B' })] }) });
      view.rerender(<WeatherAlertsSettings lng="fr" />);
      expect(screen.queryByDisplayValue('Private draft A')).not.toBeInTheDocument();
      expect(await screen.findByText('Rule B')).toBeVisible();
      await act(async () => pending.resolve(preview));
      expect(screen.queryByText('Gel noir')).not.toBeInTheDocument();
      expect(screen.queryByText('Gel matinal')).not.toBeInTheDocument();
    } finally {
      await act(async () => pending.resolve(preview));
    }
  });

  it('the preview shows what would be notified now, any hour included, and sends nothing', async () => {
    serve();
    http.post.mockResolvedValue(preview);
    renderSection();
    await openPreview();

    expect(await screen.findByText('Gel noir')).toBeVisible();
    expect(screen.getByText('settings.weather_alerts.preview.any_hour')).toBeVisible();
    expect(screen.getByText('settings.weather_alerts.preview.place_state.read')).toBeVisible();
    expect(paths(http.post)).toEqual(['/weather-alerts/preview']);
  });

  it.each([
    [new ApiError('no_place', 422), 'settings.weather_alerts.preview.refusal.no_place'],
    [new ApiError('boom', 500), 'settings.weather_alerts.preview.refusal.unavailable'],
    [
      new ApiError('private upstream detail', 422),
      'settings.weather_alerts.preview.refusal.unavailable',
    ],
  ])('a preview that read nothing says why (%s)', async (failure, said) => {
    serve();
    http.post.mockRejectedValue(failure);
    renderSection();
    await openPreview();

    expect(await screen.findByText(said)).toBeVisible();
  });

  it('the history is read only once opened', async () => {
    serve();
    renderSection();
    await screen.findByRole('switch', { name: 'settings.weather_alerts.enable' });
    expect(paths(http.get)).not.toContain('/weather-alerts/history');

    await openFold('settings.weather_alerts.history.title');

    expect(await screen.findByText('Gel matinal')).toBeVisible();
    expect(screen.getByText('settings.weather_alerts.history.status.delivered')).toBeVisible();
  });
});
