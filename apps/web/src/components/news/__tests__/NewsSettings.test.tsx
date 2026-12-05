/** Settings journeys cross the real hooks, cookie transport and owned resource bus. */
import { act } from '@testing-library/react';
import { useMemo } from 'react';
import { toast } from 'sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { NewsSettings } from '../settings/NewsSettings';
import {
  useNewsPreferencesWriter,
  type NewsPreferencesWriter,
} from '../settings/use-news-preferences-writer';
import { publishApplicationResources } from '@/lib/application-resources';
import type { NewsPreferences } from '@/types/news';

const state = vi.hoisted(() => ({ owner: 'account-a', enabled: true, ai: false }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: state.owner } }) }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { news_enabled: state.enabled, news_ai_enabled: state.ai },
      capabilities: { news: { enabled: state.enabled }, news_ai: { enabled: state.ai } },
    },
  }),
}));
// A refused save is said as a notice: the notice's own drawing is not this section's.
vi.mock('sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }));

const initialPreferences = {
  enabled: true,
  frequency_minutes: 60 as number | null,
  digest_enabled: false,
  topics_enabled: false,
  grouping_enabled: false,
  categories_enabled: true,
  curation_enabled: false,
  favourite_categories: [] as string[],
  topics_max: 8,
  retention_days: 30,
  tombstone_days: 90,
  sweep_seconds: 60,
  account_daily_eur: '0.25',
  version: 3,
};
type Preferences = typeof initialPreferences;
const limits = {
  sources: 10,
  topics: 8,
  topics_max_bound: 100,
  retention_max_days: 3650,
  sweep_min_seconds: 5,
  sweep_max_seconds: 900,
  account_daily_max_eur: '9999999999.9999999999',
  terms_per_topic: 12,
  topic_whole_word_characters: 3,
  label_characters: 100,
  source_url_characters: 4096,
  frequency_min_minutes: 15,
  frequency_max_minutes: 1440,
  frequency_default_minutes: 60,
  saved_articles: 50,
  saved_bytes: 5000000,
  retention_days: 30,
  search_characters: 300,
  page_size: 50,
  account_daily_eur: '0.25',
  background_share: '0.5',
  optional_share: '0.1',
};
const source = {
  id: 'source-a',
  source_id: 'technical-a',
  version: 2,
  label: 'Science',
  url: 'https://science.example/rss',
  kind: 'rss',
  paused: false,
  frequency_minutes: null as number | null,
  state: 'empty',
  last_attempt_at: null,
  last_success_at: null,
  retry_at: null,
  article_count: 0,
  refresh_requested_at: null,
};

function reply(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}
let preferences = { ...initialPreferences };
/** Whether the instance files articles under categories and judges advertising now. */
let labelling = false;
let sources = [source];
let requests: { path: string; method: string; body: unknown }[];
let intercept: (path: string, method: string, body: unknown) => Promise<Response | undefined>;

/** The writer over choices no render has refreshed yet: version 3, whatever the saves answer. */
function UnrefreshedWriter({ onRender }: { onRender: (writer: NewsPreferencesWriter) => void }) {
  const read = useMemo(() => {
    const data: NewsPreferences = { ...initialPreferences, favourite_categories: [] };
    return { data, acceptData: () => true, refetchVerified: async () => true };
  }, []);
  const writer = useNewsPreferencesWriter(read, 'news.settings.save_failed');
  onRender(writer);
  return null;
}

const isPreferencesWrite = (path: string, method: string) =>
  path.endsWith('/news/preferences') && method === 'PATCH';
const writes = () =>
  requests
    .filter(request => isPreferencesWrite(request.path, request.method))
    .map(request => request.body);
/** A server that takes every choice: it applies the patch and gives the next version. */
const accepting = async (path: string, method: string, body: unknown) => {
  if (!isPreferencesWrite(path, method)) return undefined;
  const { patch } = body as { patch: Partial<Preferences> };
  preferences = { ...preferences, ...patch, version: preferences.version + 1 };
  return reply(preferences);
};

beforeEach(() => {
  state.owner = 'account-a';
  state.enabled = true;
  state.ai = false;
  preferences = { ...initialPreferences };
  labelling = false;
  sources = [source];
  requests = [];
  intercept = async () => undefined;
  vi.mocked(toast.error).mockClear();
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockImplementation(async (input, config) => {
      const path = new URL(String(input), 'http://localhost').pathname;
      const method = config?.method ?? 'GET';
      const body: unknown = typeof config?.body === 'string' ? JSON.parse(config.body) : undefined;
      requests.push({ path, method, body });
      const overridden = await intercept(path, method, body);
      if (overridden) return overridden;
      if (method === 'GET') {
        if (path.endsWith('/news/preferences')) return reply(preferences);
        if (path.endsWith('/news/limits'))
          return reply({ ...limits, labelling, labelling_daily_articles: 1000 });
        if (path.endsWith('/news/sources')) return reply(sources);
        if (path.endsWith('/news/topics')) return reply([]);
      }
      throw new Error(`Unexpected request ${method} ${path}`);
    })
  );
});
afterEach(() => vi.unstubAllGlobals());

describe('News settings', () => {
  it('draws one titled panel per question, in the order a person sets News up', async () => {
    renderWithProviders(<NewsSettings lng="en" />);
    await screen.findByLabelText('news.settings.retention_days');
    // `FormSection` draws a group named by its legend: six announced questions, not one column.
    // The favourite categories are a named group of their own inside their panel.
    const titled = screen
      .getAllByRole('group')
      .map(group => group.querySelector(':scope > legend')?.textContent)
      .filter(Boolean);
    expect(titled).toEqual([
      'news.settings.collection_title',
      'news.sources.title',
      'news.topics.title',
      'news.settings.labels_title',
      'news.settings.favourites',
      'news.settings.ai',
      'news.settings.retention_title',
    ]);
  });

  it('files articles under categories and sets advertising aside where the instance judges them', async () => {
    labelling = true;
    intercept = accepting;
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const categories = await screen.findByRole('switch', { name: 'news.settings.categories' });
    expect(categories).toBeChecked();
    expect(screen.queryByText('news.settings.labels_unavailable')).not.toBeInTheDocument();
    // The favourites are chosen among the server's categories, and kept in its order.
    const favourites = screen.getByRole('group', { name: 'news.settings.favourites' });
    expect(within(favourites).getAllByRole('button')).toHaveLength(14);
    await user.click(within(favourites).getByRole('button', { name: 'news.categories.sport' }));
    await user.click(within(favourites).getByRole('button', { name: 'news.categories.politics' }));
    await waitFor(() =>
      expect(writes().at(-1)).toMatchObject({
        patch: { favourite_categories: ['politics', 'sport'] },
      })
    );
    expect(
      within(favourites).getByRole('button', { name: 'news.categories.sport' })
    ).toHaveAttribute('aria-pressed', 'true');
    const curation = screen.getByRole('switch', { name: 'news.settings.curation' });
    expect(curation).not.toBeChecked();
    await user.click(curation);
    await waitFor(() =>
      expect(writes().at(-1)).toMatchObject({ patch: { curation_enabled: true } })
    );
    await waitFor(() => expect(curation).toBeChecked());
    // The day's bound is the server's, said under the choices.
    expect(screen.getByText('news.settings.labels_bound')).toBeVisible();
  });

  it('says so where the instance judges no article, and lets a choice be withdrawn, never taken', async () => {
    intercept = accepting;
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    expect(await screen.findByText('news.settings.labels_unavailable')).toBeVisible();
    // Not taken: curation is off, and stays off under a press.
    const curation = screen.getByRole('switch', { name: 'news.settings.curation' });
    expect(curation).toHaveAttribute('aria-disabled', 'true');
    await user.click(curation);
    expect(writes()).toHaveLength(0);
    // Already taken: the categories can still be switched off, and their favourites leave.
    const categories = screen.getByRole('switch', { name: 'news.settings.categories' });
    expect(categories).not.toHaveAttribute('aria-disabled');
    await user.click(categories);
    await waitFor(() =>
      expect(writes().at(-1)).toMatchObject({ patch: { categories_enabled: false } })
    );
    await waitFor(() =>
      expect(
        screen.queryByRole('group', { name: 'news.settings.favourites' })
      ).not.toBeInTheDocument()
    );
  });

  it('saves each choice as it is made, under the version the server last gave, with no save button', async () => {
    intercept = accepting;
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const retention = await screen.findByLabelText('news.settings.retention_days');
    const topics = screen.getByLabelText('news.settings.topics_max');
    expect(retention).toHaveValue('30');
    // A list always holds the value in force, even one it does not name.
    expect(topics).toHaveValue('8');
    await user.selectOptions(retention, '90');
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(retention).toHaveValue('90');
    expect(retention).toHaveFocus();
    await user.selectOptions(topics, '20');
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()).toEqual([
      { expected_version: 3, patch: { retention_days: 90 } },
      { expected_version: 4, patch: { topics_max: 20 } },
    ]);
    await waitFor(() =>
      expect(screen.getByText('news.settings.title').closest('[aria-busy="true"]')).toBeNull()
    );
    expect(retention).toHaveValue('90');
    expect(topics).toHaveValue('20');
    expect(screen.queryByRole('button', { name: /save/ })).not.toBeInTheDocument();
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('reads the sources on demand only, or at a pace picked from a list', async () => {
    intercept = accepting;
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const pace = await screen.findByLabelText('news.settings.frequency');
    expect(pace).toHaveValue('60');
    expect(
      within(pace)
        .getAllByRole('option')
        .map(option => option.getAttribute('value'))
    ).toEqual(['manual', '15', '30', '60', '120', '180', '360', '720', '1440']);
    await user.selectOptions(pace, 'manual');
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(pace).toHaveValue('manual');
    await user.selectOptions(pace, '720');
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()).toEqual([
      { expected_version: 3, patch: { frequency_minutes: null } },
      { expected_version: 4, patch: { frequency_minutes: 720 } },
    ]);
  });

  it('sends the day’s allowance as the decimal the server reads, and names « no spending »', async () => {
    preferences = { ...preferences, account_daily_eur: '0.1234567891' };
    intercept = async (path, method, body) => {
      if (!isPreferencesWrite(path, method)) return undefined;
      // The server answers a decimal of its own scale: the list still shows the choice made.
      preferences = { ...preferences, account_daily_eur: '0.5000000000', version: 4 };
      expect(body).toEqual({ expected_version: 3, patch: { account_daily_eur: '0.5' } });
      return reply(preferences);
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const budget = await screen.findByLabelText('news.settings.account_daily_eur');
    // An allowance the list does not name is kept among its choices.
    expect(budget).toHaveValue('0.1234567891');
    expect(within(budget).getByRole('option', { name: 'news.settings.no_spend' })).toHaveValue('0');
    await user.selectOptions(budget, '0.5');
    await waitFor(() => expect(writes()).toHaveLength(1));
    await waitFor(() => expect(budget).toHaveValue('0.5'));
    expect(budget).toHaveAccessibleDescription('news.settings.account_daily_eur_help');
  });

  it('shows at once the changes made while a save is on its way, and sends them together after it', async () => {
    const first = Promise.withResolvers<Response>();
    intercept = async (path, method, body) => {
      if (!isPreferencesWrite(path, method)) return undefined;
      if (writes().length === 1) return first.promise;
      return accepting(path, method, body);
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const retention = await screen.findByLabelText('news.settings.retention_days');
    await user.selectOptions(retention, '90');
    await waitFor(() => expect(writes()).toHaveLength(1));
    await user.selectOptions(screen.getByLabelText('news.settings.topics_max'), '20');
    await user.click(screen.getByText('news.settings.advanced_title'));
    await user.selectOptions(screen.getByLabelText('news.settings.tombstone_days'), '180');
    expect(retention).toHaveValue('90');
    expect(screen.getByLabelText('news.settings.topics_max')).toHaveValue('20');
    expect(screen.getByLabelText('news.settings.tombstone_days')).toHaveValue('180');
    expect(writes()).toHaveLength(1);
    preferences = { ...preferences, retention_days: 90, version: 4 };
    await act(async () => first.resolve(reply(preferences)));
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()[1]).toEqual({
      expected_version: 4,
      patch: { topics_max: 20, tombstone_days: 180 },
    });
    await waitFor(() =>
      expect(screen.getByLabelText('news.settings.tombstone_days')).toHaveValue('180')
    );
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('sends a choice made before the next render under the version the last save answered', async () => {
    intercept = accepting;
    let writer: NewsPreferencesWriter | null = null;
    renderWithProviders(<UnrefreshedWriter onRender={latest => (writer = latest)} />);
    act(() => writer?.change({ retention_days: 90 }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    // The first save has answered once nothing is pending; the choices read still say 3.
    await waitFor(() => expect(writer?.saving).toBe(false));
    act(() => writer?.change({ topics_max: 20 }));
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()).toEqual([
      { expected_version: 3, patch: { retention_days: 90 } },
      { expected_version: 4, patch: { topics_max: 20 } },
    ]);
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('puts the server’s value back and says it when a save is refused, then saves under the version read again', async () => {
    let refused = false;
    intercept = async (path, method, body) => {
      if (!isPreferencesWrite(path, method)) return undefined;
      if (refused) return accepting(path, method, body);
      refused = true;
      // Another tab wrote first.
      preferences = { ...preferences, retention_days: 60, version: 4 };
      return reply({ detail: { code: 'NEWS_CONFLICT' } }, 409);
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const retention = await screen.findByLabelText('news.settings.retention_days');
    await user.selectOptions(retention, '90');
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('news.settings.save_failed'));
    expect(retention).toHaveValue('60');
    expect(retention).toHaveFocus();
    await user.selectOptions(retention, '14');
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()[1]).toEqual({ expected_version: 4, patch: { retention_days: 14 } });
    await waitFor(() => expect(retention).toHaveValue('14'));
    expect(toast.error).toHaveBeenCalledOnce();
  });

  it('does not drop a refused choice when a later one follows: both leave under the version read again', async () => {
    const first = Promise.withResolvers<Response>();
    intercept = async (path, method, body) => {
      if (!isPreferencesWrite(path, method)) return undefined;
      if (writes().length === 1) return first.promise;
      return accepting(path, method, body);
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const collection = await screen.findByRole('switch', { name: 'news.settings.collection' });
    await user.click(collection);
    await waitFor(() => expect(writes()).toHaveLength(1));
    // Only the control whose choice is on its way is busy: another stays free.
    expect(collection).toHaveAttribute('aria-busy', 'true');
    const pace = screen.getByLabelText('news.settings.frequency');
    await user.selectOptions(pace, '120');
    preferences = { ...preferences, version: 4 };
    await act(async () => first.resolve(reply({ detail: { code: 'NEWS_CONFLICT' } }, 409)));
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()[1]).toEqual({
      expected_version: 4,
      patch: { enabled: false, frequency_minutes: 120 },
    });
    await waitFor(() => expect(collection).not.toHaveAttribute('aria-busy'));
    expect(collection).not.toBeChecked();
    expect(pace).toHaveValue('120');
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('follows a choice made elsewhere without a reload button', async () => {
    renderWithProviders(<NewsSettings lng="en" />);
    const retention = await screen.findByLabelText('news.settings.retention_days');
    preferences = { ...preferences, version: 4, retention_days: 90 };
    act(() => publishApplicationResources(state.owner, new Set(['news'])));
    await waitFor(() => expect(retention).toHaveValue('90'));
    expect(
      screen.queryByRole('button', { name: 'news.settings.reload_changes' })
    ).not.toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it('keeps an edited source after a conflict and reloads the newer record only on request', async () => {
    let attempts = 0;
    intercept = async (path, method, body) => {
      if (path.endsWith('/news/sources/source-a') && method === 'PATCH') {
        attempts += 1;
        if (attempts === 1) {
          sources = [{ ...source, label: 'Remote label', version: 3 }];
          return reply({ detail: { code: 'NEWS_CONFLICT' } }, 409);
        }
        expect(body).toEqual({
          expected_version: 3,
          patch: { label: 'My journal', frequency_minutes: null },
        });
        sources = [{ ...source, label: 'My journal', version: 4 }];
        return reply(sources[0]);
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    await user.click(await screen.findByRole('button', { name: 'news.sources.edit' }));
    const dialog = screen.getByRole('dialog');
    const label = within(dialog).getByLabelText('news.sources.label');
    await user.clear(label);
    await user.type(label, 'My journal');
    await user.click(within(dialog).getByRole('button', { name: 'common.save' }));
    await within(dialog).findByRole('alert');
    expect(label).toHaveValue('My journal');
    await user.click(
      await within(dialog).findByRole('button', { name: 'news.settings.reload_changes' })
    );
    expect(label).toHaveValue('Remote label');
    await user.clear(label);
    await user.type(label, 'My journal');
    await user.click(within(dialog).getByRole('button', { name: 'common.save' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(await screen.findByText('My journal')).toBeVisible();
  });

  it('reads a source at its own pace, picked from a list, or as the others', async () => {
    sources = [{ ...source, frequency_minutes: 45 }];
    let written: unknown;
    intercept = async (path, method, body) => {
      if (path.endsWith('/news/sources/source-a') && method === 'PATCH') {
        written = body;
        sources = [{ ...source, frequency_minutes: null, version: 3 }];
        return reply(sources[0]);
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    await user.click(await screen.findByRole('button', { name: 'news.sources.edit' }));
    const dialog = screen.getByRole('dialog');
    const pace = within(dialog).getByLabelText('news.sources.frequency');
    // A pace the list does not name stays offered: it is the one in force.
    expect(pace).toHaveValue('45');
    expect(
      within(pace).getByRole('option', { name: 'news.sources.inherit_frequency' })
    ).toHaveValue('inherit');
    await user.selectOptions(pace, 'inherit');
    // A dialog is saved by its button: picking a pace writes nothing yet.
    expect(written).toBeUndefined();
    await user.click(within(dialog).getByRole('button', { name: 'common.save' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(written).toEqual({
      expected_version: 2,
      patch: { label: 'Science', frequency_minutes: null },
    });
  });

  it('changes one AI choice alone, and says what it does', async () => {
    state.ai = true;
    intercept = accepting;
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const digest = await screen.findByRole('switch', { name: 'news.settings.digest' });
    expect(digest).toHaveAccessibleDescription('news.settings.digest_help');
    await user.click(digest);
    await waitFor(() => expect(digest).toBeChecked());
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]).toEqual({ expected_version: 3, patch: { digest_enabled: true } });
    expect(digest).toHaveFocus();
    expect(screen.getByRole('switch', { name: 'news.settings.topics' })).not.toBeChecked();
    expect(screen.getByRole('switch', { name: 'news.settings.grouping' })).not.toBeChecked();
  });

  it('lets a disabled AI capability be turned off while keeping keyboard focus and refusing reactivation', async () => {
    preferences = { ...preferences, digest_enabled: true };
    intercept = async (path, method, body) => {
      if (path.endsWith('/news/preferences') && method === 'PATCH') {
        expect(body).toEqual({ expected_version: 3, patch: { digest_enabled: false } });
        preferences = { ...preferences, digest_enabled: false, version: 4 };
        return reply(preferences);
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    const control = await screen.findByRole('switch', { name: 'news.settings.digest' });
    expect(screen.getByText('news.settings.ai_unavailable')).toBeVisible();
    await user.click(control);
    await waitFor(() => expect(control).not.toBeChecked());
    await waitFor(() => expect(control).toHaveAttribute('aria-disabled', 'true'));
    expect(control).toHaveFocus();
    await user.keyboard(' ');
    await user.click(control);
    expect(requests.filter(request => request.method === 'PATCH')).toHaveLength(1);
    expect(control).not.toBeChecked();
  });

  it('accepts a source deletion with an empty 204 response and keeps the keyboard in the sources’ panel', async () => {
    intercept = async (path, method) => {
      if (path.endsWith('/news/sources/source-a') && method === 'DELETE') {
        sources = [];
        return new Response(null, { status: 204 });
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    await user.click(await screen.findByRole('button', { name: 'news.sources.remove' }));
    await user.click(
      within(screen.getByRole('alertdialog')).getByRole('button', { name: 'common.confirm' })
    );
    await waitFor(() => expect(screen.queryByText('Science')).not.toBeInTheDocument());
    const panel = screen.getByText('news.sources.title').closest('fieldset');
    expect(document.activeElement).not.toBe(document.body);
    expect(panel).toContainElement(document.activeElement as HTMLElement);
  });

  it('retains the creation identity when a topic response is lost', async () => {
    let attempts = 0;
    const bodies: unknown[] = [];
    intercept = async (path, method, body) => {
      if (path.endsWith('/news/topics') && method === 'POST') {
        bodies.push(body);
        attempts += 1;
        return attempts === 1
          ? reply({}, 503)
          : reply({ id: 'topic-a', version: 1, rules: {} }, 201);
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    await user.click(await screen.findByRole('button', { name: 'news.topics.add' }));
    const dialog = screen.getByRole('dialog');
    await user.type(within(dialog).getByLabelText('news.topics.label'), 'Science');
    await user.click(within(dialog).getByRole('button', { name: 'common.save' }));
    await within(dialog).findByRole('alert');
    expect(within(dialog).getByLabelText('news.topics.label')).toHaveValue('Science');
    await user.click(within(dialog).getByRole('button', { name: 'common.save' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toEqual(bodies[0]);
  });

  it('closes a subject’s dialog on Cancel without writing anything', async () => {
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    await user.click(await screen.findByRole('button', { name: 'news.topics.add' }));
    const dialog = screen.getByRole('dialog');
    await user.type(within(dialog).getByLabelText('news.topics.label'), 'Science');
    await user.click(within(dialog).getByRole('button', { name: 'common.cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(requests.every(request => request.method === 'GET')).toBe(true);
  });

  it('reloads a refused source version before a second pause gesture', async () => {
    let attempts = 0;
    intercept = async (path, method, body) => {
      if (path.endsWith('/news/sources/source-a') && method === 'PATCH') {
        attempts += 1;
        if (attempts === 1) {
          sources = [{ ...source, version: 3 }];
          return reply({ detail: { code: 'NEWS_CONFLICT' } }, 409);
        }
        expect(body).toEqual({ expected_version: 3, patch: { paused: true } });
        sources = [{ ...source, version: 4, paused: true }];
        return reply(sources[0]);
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    await user.click(await screen.findByRole('button', { name: 'news.sources.pause' }));
    await screen.findByRole('alert');
    await waitFor(() =>
      expect(
        requests.filter(
          request => request.method === 'GET' && request.path.endsWith('/news/sources')
        ).length
      ).toBeGreaterThan(1)
    );
    await user.click(screen.getByRole('button', { name: 'news.sources.pause' }));
    expect(await screen.findByRole('button', { name: 'news.sources.resume' })).toBeVisible();
    // A paused source says so in the grey of what is inactive.
    expect(screen.getByText('news.sources.paused')).toBeVisible();
  });

  it('keeps an incompatible source address editable without offering an unverified subscription', async () => {
    intercept = async path =>
      path.endsWith('/discover')
        ? reply({ status: 'unsupported', candidates: [], attempted_candidates: 3, limited: false })
        : undefined;
    const { user } = renderWithProviders(<NewsSettings lng="en" />);
    await user.click(await screen.findByRole('button', { name: 'news.sources.add' }));
    const field = screen.getByLabelText('news.sources.address');
    await user.type(field, 'https://unsupported.example/');
    await user.click(screen.getByRole('button', { name: 'news.sources.verify' }));
    expect(await screen.findByText('news.discovery.unsupported')).toBeVisible();
    expect(field).toHaveValue('https://unsupported.example/');
    expect(field).not.toHaveAttribute('readonly');
    expect(
      screen.queryByRole('button', { name: 'news.sources.subscribe' })
    ).not.toBeInTheDocument();
  });

  it('keeps records readable under the operator switch and offers no source discovery', async () => {
    state.enabled = false;
    renderWithProviders(<NewsSettings lng="fr" />);
    expect(await screen.findByText('Science')).toBeVisible();
    expect(screen.getByText('news.settings.unavailable')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'news.sources.add' })).not.toBeInTheDocument();
    expect(requests.every(request => request.method === 'GET')).toBe(true);
  });

  it('keeps a focused choice and the last confirmed value when a version conflict refuses its save', async () => {
    intercept = async (path, method, body) => {
      if (method === 'PATCH' && path.endsWith('/news/preferences')) {
        expect(body).toEqual({ expected_version: 3, patch: { enabled: false } });
        return reply({ detail: { code: 'NEWS_CONFLICT' } }, 409);
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="fr" />);
    const control = await screen.findByRole('switch', { name: 'news.settings.collection' });
    await user.click(control);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('news.settings.save_failed'));
    await waitFor(() => expect(control).toBeChecked());
    expect(control).toHaveFocus();
    // An AI choice the instance closed is shown, focusable, and refuses to be taken.
    expect(screen.getByRole('switch', { name: 'news.settings.digest' })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
  });

  it('requires a verified choice among multiple feeds and keeps its command identity for a lost response', async () => {
    const candidates = ['rss', 'atom'].map(kind => ({
      kind,
      receipt: `proof-${kind}`,
      url: `https://science.example/${kind}`,
      article_count: 0,
      samples: [],
      expires_at: '2099-01-01T00:00:00Z',
    }));
    let attempts = 0;
    intercept = async (path, method, body) => {
      if (path.endsWith('/news/sources/discover'))
        return reply({ status: 'multiple', candidates, attempted_candidates: 2, limited: false });
      if (method === 'POST' && path.endsWith('/news/sources')) {
        attempts += 1;
        if (attempts === 1) return reply({}, 503);
        expect(body).toEqual(
          requests.find(
            request => request.path.endsWith('/news/sources') && request.method === 'POST'
          )?.body
        );
        sources = [...sources, { ...source, id: 'source-b', label: 'New source' }];
        return reply(sources[1], 201);
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="fr" />);
    await user.click(await screen.findByRole('button', { name: 'news.sources.add' }));
    const dialog = screen.getByRole('dialog');
    await user.type(
      within(dialog).getByLabelText('news.sources.address'),
      'https://science.example'
    );
    await user.click(within(dialog).getByRole('button', { name: 'news.sources.verify' }));
    await within(dialog).findByText('news.sources.choose');
    expect(within(dialog).getByRole('button', { name: 'news.sources.subscribe' })).toBeDisabled();
    await user.click(
      within(dialog).getByRole('button', { name: /https:\/\/science.example\/atom/ })
    );
    await user.click(within(dialog).getByRole('button', { name: 'news.sources.subscribe' }));
    await within(dialog).findByRole('alert');
    await user.click(within(dialog).getByRole('button', { name: 'news.sources.subscribe' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(await screen.findByText('New source')).toBeVisible();
    expect(requests.some(request => request.path.includes('/translations'))).toBe(false);
  });

  it('does not expose an old account source after a delayed read finishes', async () => {
    const held = Promise.withResolvers<Response>();
    intercept = async path => (path.endsWith('/news/sources') ? held.promise : undefined);
    const view = renderWithProviders(<NewsSettings lng="fr" />);
    await waitFor(() =>
      expect(requests.some(request => request.path.endsWith('/news/sources'))).toBe(true)
    );
    state.owner = 'account-b';
    sources = [];
    intercept = async () => undefined;
    view.rerender(<NewsSettings lng="fr" />);
    await act(async () => held.resolve(reply([{ ...source, label: 'Private old account' }])));
    expect(screen.queryByText('Private old account')).not.toBeInTheDocument();
  });

  it('stores explicit topic expressions and selected sources without enabling AI', async () => {
    let written = false;
    intercept = async (path, method, body) => {
      if (path.endsWith('/news/topics') && method === 'POST') {
        expect(body).toEqual({
          command_id: expect.any(String),
          expected_version: 0,
          rules: {
            label: 'Climate',
            enabled: true,
            include: ['énergie solaire', '太阳能'],
            exclude: ['publicité'],
            subscription_ids: ['source-a'],
          },
        });
        written = true;
        return reply({ id: 'topic-a', version: 1, rules: {} }, 201);
      }
    };
    const { user } = renderWithProviders(<NewsSettings lng="fr" />);
    await user.click(await screen.findByRole('button', { name: 'news.topics.add' }));
    const dialog = screen.getByRole('dialog');
    await user.type(within(dialog).getByLabelText('news.topics.label'), 'Climate');
    // How a term is matched is said where terms are typed, on both lists.
    for (const list of ['news.topics.include', 'news.topics.exclude'])
      expect(within(dialog).getByLabelText(list)).toHaveAccessibleDescription(
        'news.topics.match_help'
      );
    await user.type(
      within(dialog).getByLabelText('news.topics.include'),
      'énergie solaire\n太阳能'
    );
    await user.type(within(dialog).getByLabelText('news.topics.exclude'), 'publicité');
    await user.click(within(dialog).getByLabelText('Science'));
    await user.click(within(dialog).getByRole('button', { name: 'common.save' }));
    await waitFor(() => expect(written).toBe(true));
    expect(requests.filter(request => request.method !== 'GET')).toHaveLength(1);
  });
});
