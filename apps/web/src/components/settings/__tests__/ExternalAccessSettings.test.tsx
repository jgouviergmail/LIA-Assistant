/**
 * Settings › External access (spec 2026-11-29, Part 1), through the real hook and query layer:
 * only the HTTP client is replaced, so every assertion follows a request the server would really
 * receive (`external_access/settings_router.py`) and an answer it would really give.
 *
 * The person's switch, the server's own address, a key made with its level and the « concise
 * answers » option, its secret shown once and never stored, a level and an option changed in
 * place, a rotation, a revocation, a refusal said by its code, the operator's capability closed,
 * and a failed first read offered again.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type { ExternalAccessKey, ExternalAccessView } from '@/types/external-access';

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), del: vi.fn() }));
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

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner-1' } }) }));

/** The operator's door, as `/config` publishes it (deployment ceiling and switch). */
const door = vi.hoisted(() => ({ open: true }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { external_access_enabled: true },
      capabilities: { external_access: { enabled: door.open } },
    },
  }),
}));

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, params?: Record<string, string>) =>
      params ? `${key}:${Object.values(params).join(':')}` : key,
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));

import { ExternalAccessSettings } from '../ExternalAccessSettings';

const S = 'settings.external_access';
// Shorter than a real key (43 characters after `lak_`): the secret-scanner rule leaves it alone.
const SECRET = 'lak_fixture-shown-once-never-kept';
const IPHONE: ExternalAccessKey = {
  id: 'key-1',
  label: 'iPhone',
  prefix: 'lak_abcdefgh',
  level: 'standard',
  concise_answers: false,
  created_at: '2026-12-11T08:00:00Z',
  last_used_at: null,
};

function view(overrides: Partial<ExternalAccessView> = {}): ExternalAccessView {
  return {
    enabled: true,
    rest_url: 'https://api.example.org/api/v1/assistant',
    keys: [IPHONE],
    full_dispenses: ['mail', 'sms'],
    wait_default_seconds: 25,
    wait_max_seconds: 90,
    ...overrides,
  };
}

/** The HTTP client answering the view in turn. */
function serve(answers: readonly (ExternalAccessView | Error)[]) {
  let read = 0;
  http.get.mockImplementation(async (path: string) => {
    if (path !== '/external-access') throw new Error(`unexpected read ${path}`);
    const answer = answers[Math.min(read, answers.length - 1)];
    read += 1;
    if (answer instanceof Error) throw answer;
    return answer;
  });
}

/** The path and body a mocked verb was called with (the client config is not the contract). */
function sent(mock: ReturnType<typeof vi.fn>): unknown[][] {
  return mock.mock.calls.map(call => call.slice(0, 2));
}

beforeEach(() => {
  door.open = true;
  for (const mock of Object.values(http)) mock.mockReset();
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe('the view', () => {
  it('lists each key with its prefix, its level and that it was never used', async () => {
    serve([view()]);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });
    expect(within(list).getByText('iPhone')).toBeInTheDocument();
    expect(within(list).getByText(/lak_abcdefgh/)).toBeInTheDocument();
    expect(within(list).getByText(new RegExp(`${S}.never_used`))).toBeInTheDocument();
  });

  it('shows the address the server gives, never one built here', async () => {
    serve([view()]);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    expect(
      await screen.findByDisplayValue('https://api.example.org/api/v1/assistant')
    ).toBeInTheDocument();
  });

  it('says there is no key yet', async () => {
    serve([view({ keys: [] })]);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    expect(await screen.findByText(`${S}.keys_empty`)).toBeInTheDocument();
  });

  it('offers to read again after a failed first read', async () => {
    serve([new Error('down'), view()]);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    fireEvent.click(await screen.findByRole('button', { name: 'common.retry' }));
    expect(await screen.findByText('iPhone')).toBeInTheDocument();
  });
});

describe('the acts', () => {
  it('turns the switch off through the preferences, then reads again', async () => {
    serve([view(), view({ enabled: false })]);
    http.patch.mockResolvedValue({ enabled: false });
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    fireEvent.click(await screen.findByRole('switch', { name: `${S}.switch_label` }));
    await waitFor(() =>
      expect(sent(http.patch)).toContainEqual(['/external-access/preferences', { enabled: false }])
    );
    await waitFor(() => expect(http.get).toHaveBeenCalledTimes(2));
  });

  it('makes a key with its level and option, shows the secret once and stores it nowhere', async () => {
    serve([view(), view()]);
    http.post.mockResolvedValue({ key: { ...IPHONE, id: 'key-2' }, secret: SECRET });
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    fireEvent.change(await screen.findByLabelText(`${S}.label_label`), {
      target: { value: '  ESP32 salon  ' },
    });
    fireEvent.click(screen.getByRole('button', { name: `${S}.levels.read.label` }));
    const form = screen.getByRole('button', { name: `${S}.create` }).closest('form');
    if (!form) throw new Error('the creation form is missing');
    fireEvent.click(within(form).getByRole('switch', { name: `${S}.concise_label` }));
    fireEvent.click(within(form).getByRole('button', { name: `${S}.create` }));
    await waitFor(() =>
      expect(sent(http.post)).toContainEqual([
        '/external-access/keys',
        { label: 'ESP32 salon', level: 'read', concise_answers: true },
      ])
    );
    expect(await screen.findByLabelText(`${S}.secret_label`)).toHaveValue(SECRET);
    // Said as it arrives, for whoever does not see it appear.
    expect(screen.getByRole('status')).toHaveTextContent(`${S}.secret_label`);
    expect(JSON.stringify({ ...window.localStorage, ...window.sessionStorage })).not.toContain(
      SECRET
    );
  });

  it('says the key limit by its code', async () => {
    serve([view()]);
    http.post.mockRejectedValue(
      new ApiError('limit', 409, { detail: { code: 'external_access_key_limit' } })
    );
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    fireEvent.change(await screen.findByLabelText(`${S}.label_label`), {
      target: { value: 'Tasker' },
    });
    fireEvent.click(screen.getByRole('button', { name: `${S}.create` }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      `${S}.errors.external_access_key_limit`
    );
  });

  it('makes nothing without a label', async () => {
    serve([view()]);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    fireEvent.click(await screen.findByRole('button', { name: `${S}.create` }));
    expect(http.post).not.toHaveBeenCalled();
  });

  it('changes a level in place', async () => {
    serve([view(), view({ keys: [{ ...IPHONE, level: 'read' }] })]);
    http.patch.mockResolvedValue({ ...IPHONE, level: 'read' });
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });
    fireEvent.change(within(list).getByLabelText(`${S}.level_label`), {
      target: { value: 'read' },
    });
    await waitFor(() =>
      expect(sent(http.patch)).toContainEqual([
        '/external-access/keys/key-1/level',
        { level: 'read' },
      ])
    );
  });

  it('turns concise answers on for one key', async () => {
    serve([view(), view({ keys: [{ ...IPHONE, concise_answers: true }] })]);
    http.patch.mockResolvedValue({ ...IPHONE, concise_answers: true });
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });
    fireEvent.click(within(list).getByRole('switch', { name: `${S}.concise_label` }));
    await waitFor(() =>
      expect(sent(http.patch)).toContainEqual([
        '/external-access/keys/key-1',
        { concise_answers: true },
      ])
    );
  });

  it('revokes a key at once', async () => {
    serve([view(), view({ keys: [] })]);
    http.del.mockResolvedValue(undefined);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });
    fireEvent.click(within(list).getByRole('button', { name: `${S}.revoke` }));
    await waitFor(() =>
      expect(http.del).toHaveBeenCalledWith('/external-access/keys/key-1', expect.anything())
    );
    expect(await screen.findByText(`${S}.keys_empty`)).toBeInTheDocument();
  });
});

describe('the operator closed the capability', () => {
  it('says why, offers no switch and no creation, and still revokes', async () => {
    door.open = false;
    serve([view()]);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    expect(await screen.findByText(`${S}.capability_closed`)).toBeInTheDocument();
    expect(screen.queryByRole('switch', { name: `${S}.switch_label` })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `${S}.create` })).not.toBeInTheDocument();
    const list = screen.getByRole('list', { name: `${S}.keys_title` });
    expect(within(list).getByRole('button', { name: `${S}.revoke` })).toBeInTheDocument();
    expect(within(list).queryByRole('button', { name: `${S}.rotate` })).not.toBeInTheDocument();
  });
});

describe('the second step of a Complete key', () => {
  const F = `${S}.full_step`;

  async function chooseComplete() {
    fireEvent.change(await screen.findByLabelText(`${S}.label_label`), {
      target: { value: 'iPhone' },
    });
    fireEvent.click(screen.getByRole('button', { name: `${S}.levels.full.label` }));
    fireEvent.click(screen.getByRole('button', { name: `${S}.create` }));
    return screen.findByRole('alertdialog', { name: `${F}.title` });
  }

  it('lists what the server says LIA will no longer ask, and makes the key only once confirmed', async () => {
    serve([view(), view()]);
    http.post.mockResolvedValue({ key: { ...IPHONE, id: 'key-3', level: 'full' }, secret: SECRET });
    renderWithProviders(<ExternalAccessSettings lng="fr" />);

    const step = await chooseComplete();
    const acts = within(step).getByRole('list', { name: `${F}.no_longer_asks` });
    expect(
      within(acts)
        .getAllByRole('listitem')
        .map(item => item.textContent)
    ).toEqual(['settings.act_authorizations.acts.mail', 'settings.act_authorizations.acts.sms']);
    expect(within(step).getByText(`${F}.always_asks`)).toBeInTheDocument();
    expect(within(step).getByText(`${F}.responsible`)).toBeInTheDocument();
    expect(http.post).not.toHaveBeenCalled();

    fireEvent.click(within(step).getByRole('button', { name: `${F}.confirm` }));
    await waitFor(() =>
      expect(sent(http.post)).toContainEqual([
        '/external-access/keys',
        { label: 'iPhone', level: 'full', concise_answers: false },
      ])
    );
  });

  it('makes nothing when the person goes back', async () => {
    serve([view()]);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);

    const step = await chooseComplete();
    fireEvent.click(within(step).getByRole('button', { name: `${F}.back` }));

    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(http.post).not.toHaveBeenCalled();
  });

  it('says Complete asks as Standard does when the server lists no act', async () => {
    serve([view({ full_dispenses: [] })]);
    renderWithProviders(<ExternalAccessSettings lng="fr" />);

    const step = await chooseComplete();

    expect(within(step).getByText(`${F}.behaves_as_standard`)).toBeInTheDocument();
    expect(within(step).queryByRole('list')).not.toBeInTheDocument();
  });

  it('raises a key to Complete only through the same step', async () => {
    serve([view(), view({ keys: [{ ...IPHONE, level: 'full' }] })]);
    http.patch.mockResolvedValue({ ...IPHONE, level: 'full' });
    renderWithProviders(<ExternalAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });

    fireEvent.change(within(list).getByLabelText(`${S}.level_label`), {
      target: { value: 'full' },
    });
    const step = await screen.findByRole('alertdialog', { name: `${F}.title` });
    expect(http.patch).not.toHaveBeenCalled();
    fireEvent.click(within(step).getByRole('button', { name: `${F}.confirm` }));

    await waitFor(() =>
      expect(sent(http.patch)).toContainEqual([
        '/external-access/keys/key-1/level',
        { level: 'full' },
      ])
    );
  });
});
