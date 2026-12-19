/**
 * Settings › External access (Audio Direct) (spec 2026-12-15 § 5.1), through the real hook and
 * query layer: only the HTTP client is replaced, so every assertion follows a request the server
 * would really receive (`external_access/audio_settings_router.py`) and an answer it would give.
 *
 * The server's own address, a key made with a device name only, its secret shown once and never
 * stored, a rotation, a revocation, a refusal said by its code, the operator's capability
 * closed, a failed first read offered again, what the section says of who speaks to the device,
 * and the controls' names as the English and French readers hear them.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type {
  ExternalAudioAccessKey,
  ExternalAudioAccessView,
} from '@/types/external-audio-access';
import enDictionary from '../../../../locales/en/translation.json';
import frDictionary from '../../../../locales/fr/translation.json';

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), del: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return {
    ...original,
    default: { ...original.default, get: http.get, post: http.post, delete: http.del },
  };
});

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner-1' } }) }));

/** The operator's external-access switch, as `/config` publishes it. */
const door = vi.hoisted(() => ({ open: true }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { external_access_enabled: true, external_access_audio_direct_enabled: true },
      capabilities: { external_access: { enabled: door.open } },
    },
  }),
}));

/** `keys`: every string is its own key; `en` / `fr`: the locale files, as a reader hears them. */
const locale = vi.hoisted(() => ({ value: 'keys' as 'keys' | 'en' | 'fr' }));
vi.mock('@/i18n/client', async () => {
  const en: unknown = (await import('../../../../locales/en/translation.json')).default;
  const fr: unknown = (await import('../../../../locales/fr/translation.json')).default;
  const read = (dictionary: unknown, key: string): string => {
    let node: unknown = dictionary;
    for (const part of key.split('.')) {
      node = node && typeof node === 'object' ? (node as Record<string, unknown>)[part] : undefined;
    }
    return typeof node === 'string' ? node : key;
  };
  return {
    useTranslation: () => ({
      t: (key: string, params?: Record<string, string>) => {
        if (locale.value === 'keys') {
          return params ? `${key}:${Object.values(params).join(':')}` : key;
        }
        const text = read(locale.value === 'en' ? en : fr, key);
        return text.replace(/{{(\w+)}}/g, (_, name: string) => params?.[name] ?? '');
      },
      i18n: { language: locale.value === 'en' ? 'en' : 'fr', changeLanguage: vi.fn() },
    }),
  };
});

import { ExternalAudioAccessSettings } from '../ExternalAudioAccessSettings';

const S = 'settings.external_audio_access';
// Shorter than a real key (43 characters after `lak_`): the secret-scanner rule leaves it alone.
const SECRET = 'lak_fixture-audio-shown-once';
const COMPANION: ExternalAudioAccessKey = {
  id: 'key-1',
  label: 'Kitchen companion',
  prefix: 'lak_abcdefgh',
  created_at: '2026-12-16T08:00:00Z',
  last_used_at: null,
};
const LIVE_URL = 'https://api.example.org/api/v1/assistant/live';

function view(overrides: Partial<ExternalAudioAccessView> = {}): ExternalAudioAccessView {
  return { live_url: LIVE_URL, keys: [COMPANION], ...overrides };
}

/** The HTTP client answering the view in turn. */
function serve(answers: readonly (ExternalAudioAccessView | Error)[]) {
  let read = 0;
  http.get.mockImplementation(async (path: string) => {
    if (path !== '/external-access/audio') throw new Error(`unexpected read ${path}`);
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

/** A string of a locale file, as the section's own mock resolves it. */
function text(lng: 'en' | 'fr', key: string, params: Record<string, string> = {}): string {
  let node: unknown = lng === 'en' ? enDictionary : frDictionary;
  for (const part of key.split('.')) {
    node = node && typeof node === 'object' ? (node as Record<string, unknown>)[part] : undefined;
  }
  if (typeof node !== 'string') throw new Error(`missing ${lng} string: ${key}`);
  return node.replace(/{{(\w+)}}/g, (_, name: string) => params[name] ?? '');
}

beforeEach(() => {
  door.open = true;
  locale.value = 'keys';
  for (const mock of Object.values(http)) mock.mockReset();
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe('the view', () => {
  it('lists each key with its prefix and that it was never used', async () => {
    serve([view()]);
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });
    expect(within(list).getByText('Kitchen companion')).toBeInTheDocument();
    expect(within(list).getByText(/lak_abcdefgh/)).toBeInTheDocument();
    expect(within(list).getByText(new RegExp(`${S}.never_used`))).toBeInTheDocument();
  });

  it('shows the address the server gives, never one built here', async () => {
    serve([view()]);
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    expect(await screen.findByDisplayValue(LIVE_URL)).toBeInTheDocument();
  });

  it('says that whoever speaks to the device speaks as the person', async () => {
    serve([view()]);
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    expect(await screen.findByText(`${S}.consent_note`)).toBeInTheDocument();
  });

  it('says there is no key yet', async () => {
    serve([view({ keys: [] })]);
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    expect(await screen.findByText(`${S}.keys_empty`)).toBeInTheDocument();
  });

  it('offers to read again after a failed first read', async () => {
    serve([new Error('down'), view()]);
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    fireEvent.click(await screen.findByRole('button', { name: 'common.retry' }));
    expect(await screen.findByText('Kitchen companion')).toBeInTheDocument();
  });
});

describe('the acts', () => {
  it('makes a key with a device name only, shows the secret once and stores it nowhere', async () => {
    serve([view(), view()]);
    http.post.mockResolvedValue({ key: { ...COMPANION, id: 'key-2' }, secret: SECRET });
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    fireEvent.change(await screen.findByLabelText(`${S}.label_label`), {
      target: { value: '  Desk companion  ' },
    });
    fireEvent.click(screen.getByRole('button', { name: `${S}.create` }));
    await waitFor(() =>
      expect(sent(http.post)).toEqual([
        ['/external-access/audio/keys', { label: 'Desk companion' }],
      ])
    );
    expect(await screen.findByLabelText(`${S}.secret_label`)).toHaveValue(SECRET);
    // Said as it arrives, for whoever does not see it appear.
    expect(screen.getByRole('status')).toHaveTextContent(`${S}.secret_label`);
    expect(JSON.stringify({ ...window.localStorage, ...window.sessionStorage })).not.toContain(
      SECRET
    );
    await waitFor(() => expect(http.get).toHaveBeenCalledTimes(2));
    expect(screen.getByLabelText(`${S}.label_label`)).toHaveValue('');
  });

  it('makes nothing without a device name', async () => {
    serve([view()]);
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    fireEvent.change(await screen.findByLabelText(`${S}.label_label`), {
      target: { value: '   ' },
    });
    fireEvent.click(screen.getByRole('button', { name: `${S}.create` }));
    expect(http.post).not.toHaveBeenCalled();
  });

  it('says the key limit by its code', async () => {
    serve([view()]);
    http.post.mockRejectedValue(
      new ApiError('limit', 409, { detail: { code: 'external_access_key_limit' } })
    );
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    fireEvent.change(await screen.findByLabelText(`${S}.label_label`), {
      target: { value: 'Companion' },
    });
    fireEvent.click(screen.getByRole('button', { name: `${S}.create` }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      `${S}.errors.external_access_key_limit`
    );
  });

  it('gives a key a new secret and shows it once', async () => {
    serve([view(), view()]);
    http.post.mockResolvedValue({ key: COMPANION, secret: SECRET });
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });
    fireEvent.click(within(list).getByRole('button', { name: `${S}.rotate` }));
    await waitFor(() =>
      expect(sent(http.post)).toEqual([['/external-access/audio/keys/key-1/rotate', undefined]])
    );
    expect(await screen.findByLabelText(`${S}.secret_label`)).toHaveValue(SECRET);
  });

  it('revokes a key at once', async () => {
    serve([view(), view({ keys: [] })]);
    http.del.mockResolvedValue(undefined);
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });
    fireEvent.click(within(list).getByRole('button', { name: `${S}.revoke` }));
    await waitFor(() =>
      expect(http.del).toHaveBeenCalledWith('/external-access/audio/keys/key-1', expect.anything())
    );
    expect(await screen.findByText(`${S}.keys_empty`)).toBeInTheDocument();
  });

  it('says a refused revocation in its row and keeps the key', async () => {
    serve([view()]);
    http.del.mockRejectedValue(new ApiError('down', 500, { detail: 'boom' }));
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    const list = await screen.findByRole('list', { name: `${S}.keys_title` });
    fireEvent.click(within(list).getByRole('button', { name: `${S}.revoke` }));
    expect(await within(list).findByRole('alert')).toHaveTextContent(`${S}.errors.generic`);
    expect(within(list).getByText('Kitchen companion')).toBeInTheDocument();
  });
});

describe('the operator closed the capability', () => {
  it('says why, offers no creation and no new secret, and still revokes', async () => {
    door.open = false;
    serve([view()]);
    renderWithProviders(<ExternalAudioAccessSettings lng="fr" />);
    expect(await screen.findByText(`${S}.capability_closed`)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `${S}.create` })).not.toBeInTheDocument();
    const list = screen.getByRole('list', { name: `${S}.keys_title` });
    expect(within(list).getByRole('button', { name: `${S}.revoke` })).toBeInTheDocument();
    expect(within(list).queryByRole('button', { name: `${S}.rotate` })).not.toBeInTheDocument();
  });
});

describe.each(['en', 'fr'] as const)('the controls as a %s reader hears them', lng => {
  it('names the section, the list, the field, the creation and each row action', async () => {
    locale.value = lng;
    serve([view()]);
    renderWithProviders(<ExternalAudioAccessSettings lng={lng} />);
    const list = await screen.findByRole('list', { name: text(lng, `${S}.keys_title`) });
    expect(screen.getByText(text(lng, `${S}.title`))).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: text(lng, `${S}.label_label`) })).toBeVisible();
    expect(screen.getByRole('button', { name: text(lng, `${S}.create`) })).toBeVisible();
    expect(within(list).getByRole('button', { name: text(lng, `${S}.rotate`) })).toBeVisible();
    expect(within(list).getByRole('button', { name: text(lng, `${S}.revoke`) })).toBeVisible();
    expect(screen.getByText(text(lng, `${S}.consent_note`))).toBeVisible();
  });
});
