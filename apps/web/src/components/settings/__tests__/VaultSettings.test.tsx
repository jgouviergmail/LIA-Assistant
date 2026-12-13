/**
 * Settings › Vault (ADR-419), through the real hook and query layer: only the HTTP client is
 * replaced, so every assertion follows a request the server would really receive and an
 * answer it would really give (`vault/schemas.py`).
 *
 * Every kept login is listed by its site and its identifier — no answer carries a password; a
 * login is kept with what was typed, its password sent exactly as typed and the form cleared;
 * a replacement sends only what changed; a deletion happens at once; a login that no longer
 * opens is said so; a refusal is said by its code; with the operator's switch off the logins
 * stay deletable and nothing is kept; a full vault offers no form; a failed first read offers
 * to read again.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type { VaultLogin, VaultPage } from '@/types/vault';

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

const account = vi.hoisted(() => ({ id: 'owner-1' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: account.id } }) }));

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, params?: { site?: string; max?: number }) => {
      if (params?.site) return `${key}:${params.site}`;
      if (params?.max !== undefined) return `${key}:${params.max}`;
      return key;
    },
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));

import { VaultSettings } from '../VaultSettings';

const S = 'settings.vault';
const LINKEDIN: VaultLogin = {
  id: 'login-1',
  site: 'linkedin.com',
  username: 'person@example.org',
  readable: true,
  authenticator: false,
  created_at: '2026-12-11T08:00:00Z',
  updated_at: '2026-12-11T08:00:00Z',
};

function page(overrides: Partial<VaultPage> = {}): VaultPage {
  const logins = overrides.logins ?? [LINKEDIN];
  return { enabled: true, logins, total: logins.length, max_logins: 100, ...overrides };
}

/** The HTTP client answering the logins in turn. */
function serve(answers: readonly (VaultPage | Error)[]) {
  let read = 0;
  http.get.mockImplementation(async (path: string) => {
    if (path !== '/vault/logins') throw new Error(`unexpected read ${path}`);
    const answer = answers[Math.min(read, answers.length - 1)];
    read += 1;
    if (answer instanceof Error) throw answer;
    return answer;
  });
}

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

async function openReplace() {
  fireEvent.click(
    (await screen.findAllByRole('button', { name: `${S}.replace_named:linkedin.com` }))[0]
  );
  return within(screen.getByRole('form', { name: `${S}.replace_named:linkedin.com` }));
}

beforeEach(() => {
  account.id = 'owner-1';
  for (const mock of Object.values(http)) mock.mockReset();
});

describe('the kept logins', () => {
  it('lists each login by its site and its identifier', async () => {
    serve([page()]);
    renderWithProviders(<VaultSettings lng="fr" />);

    const list = within(await screen.findByRole('list', { name: `${S}.list_label` }));
    expect(list.getByText('linkedin.com')).toBeVisible();
    expect(list.getByText('person@example.org')).toBeVisible();
    expect(list.getByText(`${S}.changed_on`)).toBeVisible();
  });

  it('says a login whose seals no longer open, and takes it again only whole', async () => {
    serve([page({ logins: [{ ...LINKEDIN, username: null, readable: false }] }), page()]);
    http.patch.mockResolvedValue(LINKEDIN);
    renderWithProviders(<VaultSettings lng="fr" />);

    expect(await screen.findByText(`${S}.unreadable`)).toBeVisible();
    const form = await openReplace();
    const save = form.getByRole('button', { name: `${S}.save` });
    fireEvent.change(form.getByLabelText(`${S}.new_password_label`), {
      target: { value: 'a new one' },
    });
    fireEvent.click(save);
    // Its identifier cannot be read back: a password alone would leave it unreadable.
    expect(save).toHaveAttribute('aria-disabled', 'true');
    expect(http.patch).not.toHaveBeenCalled();

    fireEvent.change(form.getByLabelText(`${S}.username_label`), {
      target: { value: 'person@example.org' },
    });
    fireEvent.click(save);

    await waitFor(() => expect(http.patch).toHaveBeenCalledOnce());
    expect(http.patch.mock.calls[0][1]).toEqual({
      username: 'person@example.org',
      password: 'a new one',
    });
  });

  it('deletes a login at once and reads the list again in place', async () => {
    serve([page(), page({ logins: [] })]);
    http.del.mockResolvedValue(undefined);
    renderWithProviders(<VaultSettings lng="fr" />);

    // The row's actions draw the icon button (sm+) and the phone menu's entry alike.
    fireEvent.click(
      (await screen.findAllByRole('button', { name: `${S}.delete_named:linkedin.com` }))[0]
    );

    await waitFor(() =>
      expect(http.del).toHaveBeenCalledWith('/vault/logins/login-1', expect.anything())
    );
    expect(await screen.findByText(`${S}.empty`)).toBeVisible();
  });

  it('says a deletion that failed beside its login', async () => {
    serve([page()]);
    http.del.mockRejectedValue(new ApiError('down', 503));
    renderWithProviders(<VaultSettings lng="fr" />);

    fireEvent.click(
      (await screen.findAllByRole('button', { name: `${S}.delete_named:linkedin.com` }))[0]
    );

    expect(await screen.findByRole('alert')).toHaveTextContent(`${S}.errors.delete`);
  });
});

describe('a login typed here', () => {
  it('is kept with its password exactly as typed, and the form is cleared', async () => {
    serve([page({ logins: [] }), page()]);
    http.post.mockResolvedValue(LINKEDIN);
    renderWithProviders(<VaultSettings lng="fr" />);

    await screen.findByLabelText(`${S}.site_label`);
    type(`${S}.site_label`, ' https://www.linkedin.com/login ');
    type(`${S}.username_label`, ' person@example.org ');
    type(`${S}.password_label`, ' spaced secret ');
    fireEvent.click(screen.getByRole('button', { name: `${S}.add` }));

    await waitFor(() => expect(http.post).toHaveBeenCalledOnce());
    expect(http.post.mock.calls[0].slice(0, 2)).toEqual([
      '/vault/logins',
      {
        site: 'https://www.linkedin.com/login',
        username: 'person@example.org',
        password: ' spaced secret ',
      },
    ]);
    expect(await screen.findByRole('list', { name: `${S}.list_label` })).toBeVisible();
    expect(screen.getByLabelText(`${S}.password_label`)).toHaveValue('');
    expect(screen.getByLabelText(`${S}.site_label`)).toHaveValue('');
  });

  it('sends nothing until the three fields are typed', async () => {
    serve([page({ logins: [] })]);
    renderWithProviders(<VaultSettings lng="fr" />);

    await screen.findByLabelText(`${S}.site_label`);
    type(`${S}.site_label`, 'linkedin.com');
    type(`${S}.username_label`, 'person@example.org');
    const keep = screen.getByRole('button', { name: `${S}.add` });
    fireEvent.click(keep);

    expect(keep).toHaveAttribute('aria-disabled', 'true');
    expect(http.post).not.toHaveBeenCalled();
  });

  it('says a refusal by its code and keeps what was typed', async () => {
    serve([page({ logins: [] })]);
    http.post.mockRejectedValue(
      new ApiError('refused', 422, { detail: { code: 'vault_site_unreadable' } })
    );
    renderWithProviders(<VaultSettings lng="fr" />);

    await screen.findByLabelText(`${S}.site_label`);
    type(`${S}.site_label`, 'http://example.org');
    type(`${S}.username_label`, 'person@example.org');
    type(`${S}.password_label`, 'secret');
    fireEvent.click(screen.getByRole('button', { name: `${S}.add` }));

    expect(await screen.findByRole('alert')).toHaveTextContent(`${S}.errors.vault_site_unreadable`);
    expect(screen.getByLabelText(`${S}.password_label`)).toHaveValue('secret');
  });
});

describe('a login replaced', () => {
  it('sends only a new password when the identifier is unchanged', async () => {
    serve([page(), page()]);
    http.patch.mockResolvedValue(LINKEDIN);
    renderWithProviders(<VaultSettings lng="fr" />);

    const form = await openReplace();
    fireEvent.change(form.getByLabelText(`${S}.new_password_label`), {
      target: { value: 'a new one' },
    });
    fireEvent.click(form.getByRole('button', { name: `${S}.save` }));

    await waitFor(() => expect(http.patch).toHaveBeenCalledOnce());
    expect(http.patch.mock.calls[0].slice(0, 2)).toEqual([
      '/vault/logins/login-1',
      { password: 'a new one' },
    ]);
    await waitFor(() =>
      expect(
        screen.queryByRole('form', { name: `${S}.replace_named:linkedin.com` })
      ).not.toBeInTheDocument()
    );
  });

  it('sends a changed identifier alone, and nothing when nothing changed', async () => {
    serve([page(), page()]);
    http.patch.mockResolvedValue(LINKEDIN);
    renderWithProviders(<VaultSettings lng="fr" />);

    const form = await openReplace();
    const save = form.getByRole('button', { name: `${S}.save` });
    fireEvent.click(save);
    expect(save).toHaveAttribute('aria-disabled', 'true');
    expect(http.patch).not.toHaveBeenCalled();

    fireEvent.change(form.getByLabelText(`${S}.username_label`), {
      target: { value: ' other@example.org ' },
    });
    fireEvent.click(save);

    await waitFor(() => expect(http.patch).toHaveBeenCalledOnce());
    expect(http.patch.mock.calls[0][1]).toEqual({ username: 'other@example.org' });
  });
});

describe('an authenticator key (A3)', () => {
  it('is kept with the login when typed, its hint read with the field', async () => {
    serve([page({ logins: [] }), page()]);
    http.post.mockResolvedValue({ ...LINKEDIN, authenticator: true });
    renderWithProviders(<VaultSettings lng="fr" />);

    const keyField = await screen.findByLabelText(`${S}.authenticator_label`);
    expect(keyField).toHaveAccessibleDescription(`${S}.authenticator_hint`);
    type(`${S}.site_label`, 'linkedin.com');
    type(`${S}.username_label`, 'person@example.org');
    type(`${S}.password_label`, 'secret');
    type(`${S}.authenticator_label`, ' jbsw y3dp ehpk 3pxp ');
    fireEvent.click(screen.getByRole('button', { name: `${S}.add` }));

    await waitFor(() => expect(http.post).toHaveBeenCalledOnce());
    expect(http.post.mock.calls[0][1]).toEqual({
      site: 'linkedin.com',
      username: 'person@example.org',
      password: 'secret',
      authenticator_key: 'jbsw y3dp ehpk 3pxp',
    });
    await waitFor(() => expect(screen.getByLabelText(`${S}.authenticator_label`)).toHaveValue(''));
  });

  it('says a typed key that is none by its code', async () => {
    serve([page({ logins: [] })]);
    http.post.mockRejectedValue(
      new ApiError('refused', 422, { detail: { code: 'vault_authenticator_unreadable' } })
    );
    renderWithProviders(<VaultSettings lng="fr" />);

    await screen.findByLabelText(`${S}.site_label`);
    type(`${S}.site_label`, 'linkedin.com');
    type(`${S}.username_label`, 'person@example.org');
    type(`${S}.password_label`, 'secret');
    type(`${S}.authenticator_label`, 'not a key');
    fireEvent.click(screen.getByRole('button', { name: `${S}.add` }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      `${S}.errors.vault_authenticator_unreadable`
    );
  });

  it('says a kept key on its login, and forgets it when asked', async () => {
    const withKey = { ...LINKEDIN, authenticator: true };
    serve([page({ logins: [withKey] }), page()]);
    http.patch.mockResolvedValue(LINKEDIN);
    renderWithProviders(<VaultSettings lng="fr" />);

    expect(await screen.findByText(`${S}.authenticator_kept`)).toBeVisible();
    const form = await openReplace();
    fireEvent.click(form.getByLabelText(`${S}.forget_authenticator`));
    fireEvent.click(form.getByRole('button', { name: `${S}.save` }));

    await waitFor(() => expect(http.patch).toHaveBeenCalledOnce());
    expect(http.patch.mock.calls[0][1]).toEqual({ forget_authenticator: true });
  });

  it('replaces a key typed anew, never forgetting it in the same act', async () => {
    serve([page({ logins: [{ ...LINKEDIN, authenticator: true }] }), page()]);
    http.patch.mockResolvedValue(LINKEDIN);
    renderWithProviders(<VaultSettings lng="fr" />);

    const typedKey = 'GEZDGNBVGY3TQOJQ'; // gitleaks:allow — the RFC 6238 test seed, truncated
    const form = await openReplace();
    fireEvent.click(form.getByLabelText(`${S}.forget_authenticator`));
    fireEvent.change(form.getByLabelText(`${S}.new_authenticator_label`), {
      target: { value: typedKey },
    });
    expect(form.queryByLabelText(`${S}.forget_authenticator`)).not.toBeInTheDocument();
    fireEvent.click(form.getByRole('button', { name: `${S}.save` }));

    await waitFor(() => expect(http.patch).toHaveBeenCalledOnce());
    expect(http.patch.mock.calls[0][1]).toEqual({ authenticator_key: typedKey });
  });

  it('takes an unreadable login with a key again only with the key settled too', async () => {
    const unreadable = { ...LINKEDIN, username: null, readable: false, authenticator: true };
    serve([page({ logins: [unreadable] }), page()]);
    http.patch.mockResolvedValue(LINKEDIN);
    renderWithProviders(<VaultSettings lng="fr" />);

    const form = await openReplace();
    const save = form.getByRole('button', { name: `${S}.save` });
    fireEvent.change(form.getByLabelText(`${S}.username_label`), {
      target: { value: 'person@example.org' },
    });
    fireEvent.change(form.getByLabelText(`${S}.new_password_label`), {
      target: { value: 'a new one' },
    });
    fireEvent.click(save);
    expect(save).toHaveAttribute('aria-disabled', 'true');
    expect(http.patch).not.toHaveBeenCalled();

    fireEvent.click(form.getByLabelText(`${S}.forget_authenticator`));
    fireEvent.click(save);

    await waitFor(() => expect(http.patch).toHaveBeenCalledOnce());
    expect(http.patch.mock.calls[0][1]).toEqual({
      username: 'person@example.org',
      password: 'a new one',
      forget_authenticator: true,
    });
  });
});

describe('around the logins', () => {
  it('keeps the logins deletable and keeps nothing when the operator switched it off', async () => {
    serve([page({ enabled: false })]);
    renderWithProviders(<VaultSettings lng="fr" />);

    expect(await screen.findByText(`${S}.disabled`)).toBeVisible();
    expect(
      screen.getAllByRole('button', { name: `${S}.delete_named:linkedin.com` })[0]
    ).toBeVisible();
    expect(
      screen.queryByRole('button', { name: `${S}.replace_named:linkedin.com` })
    ).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `${S}.add` })).not.toBeInTheDocument();
  });

  it('offers no form once the vault keeps its maximum', async () => {
    serve([page({ max_logins: 1 })]);
    renderWithProviders(<VaultSettings lng="fr" />);

    expect(await screen.findByText(`${S}.full:1`)).toBeVisible();
    expect(screen.queryByRole('button', { name: `${S}.add` })).not.toBeInTheDocument();
  });

  it('spins only the button pressed: a deletion on its way makes « Keep » refuse, still', async () => {
    serve([page()]);
    http.del.mockReturnValue(new Promise(() => undefined));
    renderWithProviders(<VaultSettings lng="fr" />);

    await screen.findByLabelText(`${S}.site_label`);
    type(`${S}.site_label`, 'example.org');
    type(`${S}.username_label`, 'person@example.org');
    type(`${S}.password_label`, 'secret');
    const keep = screen.getByRole('button', { name: `${S}.add` });
    expect(keep).not.toHaveAttribute('aria-disabled');

    fireEvent.click(screen.getAllByRole('button', { name: `${S}.delete_named:linkedin.com` })[0]);

    await waitFor(() => expect(keep).toHaveAttribute('aria-disabled', 'true'));
    expect(keep).not.toHaveAttribute('aria-busy');
    fireEvent.click(keep);
    expect(http.post).not.toHaveBeenCalled();
  });

  it('offers to read again after a failed first read', async () => {
    serve([new ApiError('down', 503), page()]);
    renderWithProviders(<VaultSettings lng="fr" />);

    fireEvent.click(await screen.findByRole('button', { name: 'common.retry' }));

    expect(await screen.findByText('linkedin.com')).toBeVisible();
  });
});
