/**
 * Settings › Permissions (ADR-418), through the real hook and query layer: only the HTTP
 * client is replaced, so every assertion follows a request the server would really receive
 * and an answer it would really give (`authority/schemas.py`).
 *
 * Every grant that holds is listed and revoked at once; a typed grant is made only after the
 * page listed what LIA will no longer ask about; a refusal is said by its code; with the
 * operator's switch off the grants stay revocable and nothing is added; a failed first read
 * offers to read again.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type { ActAuthorization, ActAuthorizationPage } from '@/types/act-authorizations';

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), del: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return {
    ...original,
    default: { ...original.default, get: http.get, post: http.post, delete: http.del },
  };
});

const account = vi.hoisted(() => ({ id: 'owner-1' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: account.id } }) }));

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, params?: { act?: string; target?: string }) =>
      params?.act ? `${key}:${params.act}:${params.target}` : key,
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));

import { ActAuthorizationsSettings } from '../ActAuthorizationsSettings';

const S = 'settings.act_authorizations';
const ACTS = [
  { act: 'mail', target_kinds: ['address'] },
  { act: 'reminder', target_kinds: ['own'] },
];
const ALICE: ActAuthorization = {
  id: 'grant-1',
  act: 'mail',
  target_kind: 'address',
  target: 'alice@example.com',
  granted_from: 'card',
  created_at: '2026-12-11T08:00:00Z',
};

function page(overrides: Partial<ActAuthorizationPage> = {}): ActAuthorizationPage {
  const grants = overrides.grants ?? [ALICE];
  return { enabled: true, acts: ACTS, grants, total: grants.length, ...overrides };
}

/** The HTTP client answering the grants in turn. */
function serve(answers: readonly (ActAuthorizationPage | Error)[]) {
  let read = 0;
  http.get.mockImplementation(async (path: string) => {
    if (path !== '/act-authorizations') throw new Error(`unexpected read ${path}`);
    const answer = answers[Math.min(read, answers.length - 1)];
    read += 1;
    if (answer instanceof Error) throw answer;
    return answer;
  });
}

beforeEach(() => {
  account.id = 'owner-1';
  for (const mock of Object.values(http)) mock.mockReset();
});

describe('the grants that hold', () => {
  it('lists each grant with where it was made', async () => {
    serve([page()]);
    renderWithProviders(<ActAuthorizationsSettings lng="fr" />);

    const list = within(await screen.findByRole('list', { name: `${S}.list_label` }));
    expect(list.getByText(`${S}.acts.mail`)).toBeVisible();
    expect(list.getByText('alice@example.com')).toBeVisible();
    expect(list.getByText(`${S}.granted_card`)).toBeVisible();
  });

  it('revokes a grant at once and reads the list again in place', async () => {
    serve([page(), page({ grants: [] })]);
    http.del.mockResolvedValue(undefined);
    renderWithProviders(<ActAuthorizationsSettings lng="fr" />);

    // The row's actions draw the icon button (sm+) and the phone menu's entry alike.
    fireEvent.click(
      (
        await screen.findAllByRole('button', {
          name: `${S}.revoke_named:${S}.acts.mail:alice@example.com`,
        })
      )[0]
    );

    await waitFor(() =>
      expect(http.del).toHaveBeenCalledWith('/act-authorizations/grant-1', expect.anything())
    );
    expect(await screen.findByText(`${S}.empty`)).toBeVisible();
  });

  it('says a revocation that failed beside its grant', async () => {
    serve([page()]);
    http.del.mockRejectedValue(new ApiError('down', 503));
    renderWithProviders(<ActAuthorizationsSettings lng="fr" />);

    // The row's actions draw the icon button (sm+) and the phone menu's entry alike.
    fireEvent.click(
      (
        await screen.findAllByRole('button', {
          name: `${S}.revoke_named:${S}.acts.mail:alice@example.com`,
        })
      )[0]
    );

    expect(await screen.findByRole('alert')).toHaveTextContent(`${S}.errors.revoke`);
  });
});

describe('a grant typed here', () => {
  it('is made only after the page listed what LIA will no longer ask about', async () => {
    serve([page({ grants: [] }), page()]);
    http.post.mockResolvedValue(ALICE);
    renderWithProviders(<ActAuthorizationsSettings lng="fr" />);

    fireEvent.change(await screen.findByLabelText(`${S}.target_kinds.address`), {
      target: { value: ' alice@example.com ' },
    });
    fireEvent.click(screen.getByRole('button', { name: `${S}.add` }));

    expect(http.post).not.toHaveBeenCalled();
    expect(screen.getByText('chat.hitl.standing.title')).toBeVisible();
    expect(screen.getByText('alice@example.com')).toBeVisible();
    expect(screen.getByText('chat.hitl.standing.responsible')).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: `${S}.confirm_add` }));

    await waitFor(() => expect(http.post).toHaveBeenCalledOnce());
    expect(http.post.mock.calls[0].slice(0, 2)).toEqual([
      '/act-authorizations',
      { act: 'mail', target_kind: 'address', target: 'alice@example.com' },
    ]);
    expect(await screen.findByRole('list', { name: `${S}.list_label` })).toBeVisible();
  });

  it('takes the own space without a field to type', async () => {
    serve([page({ grants: [] })]);
    http.post.mockResolvedValue({ ...ALICE, act: 'reminder', target_kind: 'own', target: 'own' });
    renderWithProviders(<ActAuthorizationsSettings lng="fr" />);

    fireEvent.change(await screen.findByLabelText(`${S}.act_label`), {
      target: { value: 'reminder' },
    });
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: `${S}.add` }));
    fireEvent.click(screen.getByRole('button', { name: `${S}.confirm_add` }));

    await waitFor(() => expect(http.post).toHaveBeenCalledOnce());
    expect(http.post.mock.calls[0].slice(0, 2)).toEqual([
      '/act-authorizations',
      { act: 'reminder', target_kind: 'own', target: '' },
    ]);
  });

  it('says a refusal by its code', async () => {
    serve([page({ grants: [] })]);
    http.post.mockRejectedValue(
      new ApiError('refused', 422, { detail: { code: 'act_target_unreadable' } })
    );
    renderWithProviders(<ActAuthorizationsSettings lng="fr" />);

    fireEvent.change(await screen.findByLabelText(`${S}.target_kinds.address`), {
      target: { value: 'alice' },
    });
    fireEvent.click(screen.getByRole('button', { name: `${S}.add` }));
    fireEvent.click(screen.getByRole('button', { name: `${S}.confirm_add` }));

    expect(await screen.findByText(`${S}.errors.act_target_unreadable`)).toBeVisible();
  });
});

describe('around the grants', () => {
  it('keeps the grants revocable and adds nothing when the operator switched them off', async () => {
    serve([page({ enabled: false })]);
    renderWithProviders(<ActAuthorizationsSettings lng="fr" />);

    expect(await screen.findByText(`${S}.disabled`)).toBeVisible();
    expect(
      screen.getAllByRole('button', {
        name: `${S}.revoke_named:${S}.acts.mail:alice@example.com`,
      })[0]
    ).toBeVisible();
    expect(screen.queryByRole('button', { name: `${S}.add` })).not.toBeInTheDocument();
  });

  it('offers to read again after a failed first read', async () => {
    serve([new ApiError('down', 503), page()]);
    renderWithProviders(<ActAuthorizationsSettings lng="fr" />);

    fireEvent.click(await screen.findByRole('button', { name: 'common.retry' }));

    expect(await screen.findByText('alice@example.com')).toBeVisible();
  });
});
