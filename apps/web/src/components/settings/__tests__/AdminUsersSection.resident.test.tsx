/**
 * AdminUsersSection — the « autonomous account » column (spec 2026-12-22).
 *
 * An account lived in by a model carries a badge, and its switch asks before it acts: the
 * question says what it means, a dismissed one sends nothing, a confirmed one is shown from
 * the server's own answer. The hook, the schema and the requests are the real ones: only
 * the API client is replaced, by a server that keeps its accounts.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { residentConfig, residentRow } from '@/__tests__/residents';
import {
  answerConfirmDialog,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from '@/__tests__/test-utils';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import type { ResidentAdminRow } from '@/types/residents';

import type { AdminUserRow } from '../AdminUsersSection';
import { ADMIN_USER_SWITCHES, type AdminUserSwitch } from '../admin-users/columns';

const { get, put, post } = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, put, post },
}));
vi.mock('@/lib/actions/settings-actions', () => ({
  toggleUserActive: vi.fn(),
  deleteUserAccount: vi.fn(),
  deleteUserGDPR: vi.fn(),
}));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/lib/logger', () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

import AdminUsersSection from '../AdminUsersSection';

const RESIDENTS = 'settings.admin.residents';
const KEYS = `${RESIDENTS}.switch`;
const LIST = '/residents/admin';

function account(id: string, over: Partial<AdminUserRow> = {}): AdminUserRow {
  const switches = Object.fromEntries(ADMIN_USER_SWITCHES.map(key => [key, false])) as Record<
    AdminUserSwitch,
    boolean
  >;
  return {
    id,
    email: `${id}@example.com`,
    full_name: id,
    is_active: true,
    is_verified: true,
    is_superuser: false,
    created_at: '2026-01-01T00:00:00Z',
    language: 'en',
    personality_id: null,
    ...switches,
    last_login: null,
    last_message_at: null,
    total_messages: 0,
    total_tokens: 0,
    tokens_in: 0,
    tokens_out: 0,
    tokens_cache: 0,
    total_cost_eur: 0,
    total_google_api_requests: 0,
    cycle_messages: 0,
    cycle_tokens: 0,
    cycle_google_api_requests: 0,
    cycle_cost_eur: 0,
    active_connectors_count: 0,
    memories_count: 0,
    interests_count: 0,
    skills_count: 0,
    mcp_servers_count: 0,
    scheduled_actions_count: 0,
    rag_spaces_count: 0,
    is_usage_blocked: false,
    deleted_at: null,
    is_deleted: false,
    ...over,
  };
}

/** What the server holds; `refuse` makes the next act fail, `unread` the list. */
interface Server {
  accounts: AdminUserRow[];
  residents: ResidentAdminRow[];
  unread: boolean;
  refuse: boolean;
}

let server: Server;
/** Resolves the act on its way, when a test holds it. */
let hold: Promise<void> | null;

function render(seed: AppConfig = residentConfig(true)) {
  return renderWithProviders(
    <AppConfigSeedContext.Provider value={seed}>
      <AdminUsersSection lng="en" />
    </AppConfigSeedContext.Provider>
  );
}

async function row(id: string): Promise<HTMLElement> {
  return screen.findByRole('row', { name: new RegExp(`${id}@example\\.com`) });
}

beforeEach(() => {
  vi.clearAllMocks();
  hold = null;
  server = {
    accounts: [account('ada'), account('bob')],
    residents: [residentRow('bob')],
    unread: false,
    refuse: false,
  };
  get.mockImplementation(async (endpoint: string) => {
    if (endpoint === '/users/admin/search') {
      const { accounts } = server;
      return {
        users: accounts,
        total: accounts.length,
        page: 1,
        page_size: 20,
        total_pages: 1,
      };
    }
    if (endpoint === LIST && !server.unread) {
      return { items: server.residents, total: server.residents.length };
    }
    throw new Error(`unread: ${endpoint}`);
  });
  put.mockImplementation(async (endpoint: string, body: { enabled: boolean }) => {
    await hold;
    if (server.refuse) throw new Error('503');
    const id = endpoint.split('/').at(-1) ?? '';
    const answered = residentRow(id, {
      enabled: body.enabled,
      state: body.enabled ? 'asleep' : 'off',
    });
    server.residents = [...server.residents.filter(item => item.user_id !== id), answered];
    return answered;
  });
});

describe('AdminUsersSection — which accounts a model lives in', () => {
  it('puts the badge on the account a model lives in, and on it alone', async () => {
    render();
    expect(await within(await row('bob')).findByText(`${KEYS}.badge`)).toBeInTheDocument();
    expect(within(await row('ada')).queryByText(`${KEYS}.badge`)).not.toBeInTheDocument();
  });

  it('says it for an account that may no longer run, and not for one taken back', async () => {
    server.residents = [
      residentRow('ada', { enabled: false, state: 'off' }),
      residentRow('bob', { state: 'off' }),
    ];
    render();
    expect(await within(await row('bob')).findByText(`${KEYS}.badge`)).toBeInTheDocument();
    expect(within(await row('ada')).queryByText(`${KEYS}.badge`)).not.toBeInTheDocument();
    expect(within(await row('ada')).getByRole('switch')).not.toBeChecked();
  });

  it('asks nothing and draws no column where the instance has no such accounts', async () => {
    render(residentConfig(false));
    await row('ada');
    expect(screen.queryByText(`${KEYS}.column`)).not.toBeInTheDocument();
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    expect(get.mock.calls.map(([endpoint]) => endpoint)).not.toContain(LIST);
  });

  it('claims nothing while the list is unread, says the failure, and reads again', async () => {
    server.unread = true;
    const { user } = render();
    const cell = await row('bob');
    expect(await screen.findByText(`${RESIDENTS}.load_error`)).toBeInTheDocument();
    expect(within(cell).queryByRole('switch')).not.toBeInTheDocument();
    expect(within(cell).getByText(`${KEYS}.unread`)).toBeInTheDocument();

    server.unread = false;
    await user.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(await within(await row('bob')).findByRole('switch')).toBeChecked();
    expect(screen.queryByText(`${RESIDENTS}.load_error`)).not.toBeInTheDocument();
  });
});

describe('AdminUsersSection — the switch', () => {
  it('asks first, saying what it means; confirmed, the answer of the server is shown', async () => {
    const { user } = render();
    const toggle = await within(await row('ada')).findByRole('switch', {
      name: `${KEYS}.label`,
    });
    expect(toggle).not.toBeChecked();

    await user.click(toggle);
    const question = await screen.findByRole('alertdialog');
    expect(within(question).getByText(`${KEYS}.on_title`)).toBeInTheDocument();
    expect(within(question).getByText(new RegExp(`${KEYS}.on_meaning`))).toBeInTheDocument();
    expect(put).not.toHaveBeenCalled();

    await answerConfirmDialog(user);
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put.mock.calls[0].slice(0, 2)).toEqual([`${LIST}/ada`, { enabled: true }]);
    await waitFor(() => expect(toggle).toBeChecked());
    expect(within(await row('ada')).getByText(`${KEYS}.badge`)).toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith(`${KEYS}.on_done`);
  });

  it('says that the model will read what an account already used holds, not of a new one', async () => {
    server.accounts = [account('ada', { total_messages: 12 }), account('cleo')];
    const { user } = render();
    await user.click(await within(await row('ada')).findByRole('switch'));
    const used = await screen.findByRole('alertdialog');
    expect(within(used).getByText(new RegExp(`${KEYS}.on_used`))).toBeInTheDocument();
    await answerConfirmDialog(user, false);

    await user.click(within(await row('cleo')).getByRole('switch'));
    const unused = await screen.findByRole('alertdialog');
    expect(within(unused).getByText(new RegExp(`${KEYS}.on_meaning`))).toBeInTheDocument();
    expect(within(unused).queryByText(new RegExp(`${KEYS}.on_used`))).not.toBeInTheDocument();
  });

  it('says that no session starts while the operator holds the capability closed', async () => {
    const { user } = render(residentConfig(true, false));
    await user.click(await within(await row('ada')).findByRole('switch'));
    const question = await screen.findByRole('alertdialog');
    expect(within(question).getByText(new RegExp(`${KEYS}.on_closed`))).toBeInTheDocument();
    expect(within(question).queryByText(new RegExp(`${KEYS}.on_first`))).not.toBeInTheDocument();
  });

  it('says that no session starts while the account itself is deactivated', async () => {
    server.accounts = [account('ada', { is_active: false })];
    const { user } = render();
    await user.click(await within(await row('ada')).findByRole('switch'));
    const question = await screen.findByRole('alertdialog');
    expect(within(question).getByText(new RegExp(`${KEYS}.on_inactive`))).toBeInTheDocument();
    expect(within(question).queryByText(new RegExp(`${KEYS}.on_first`))).not.toBeInTheDocument();
  });

  it('says that no session starts while the account taken back is still paused', async () => {
    server.residents = [
      residentRow('ada', { enabled: false, state: 'off', paused_at: '2026-12-25T07:00:00Z' }),
    ];
    const { user } = render();
    await user.click(await within(await row('ada')).findByRole('switch'));
    const question = await screen.findByRole('alertdialog');
    expect(within(question).getByText(new RegExp(`${KEYS}.on_paused`))).toBeInTheDocument();
    expect(within(question).queryByText(new RegExp(`${KEYS}.on_first`))).not.toBeInTheDocument();
  });

  it('sends nothing for a dismissed question', async () => {
    const { user } = render();
    const toggle = await within(await row('ada')).findByRole('switch');
    await user.click(toggle);
    await answerConfirmDialog(user, false);
    expect(put).not.toHaveBeenCalled();
    expect(toggle).not.toBeChecked();
  });

  it('asks before taking an account back too, and says what is kept', async () => {
    const { user } = render();
    const toggle = await within(await row('bob')).findByRole('switch');
    await user.click(toggle);
    const question = await screen.findByRole('alertdialog');
    expect(within(question).getByText(`${KEYS}.off_title`)).toBeInTheDocument();
    expect(within(question).getByText(`${KEYS}.off_meaning`)).toBeInTheDocument();

    await answerConfirmDialog(user);
    await waitFor(() => expect(toggle).not.toBeChecked());
    expect(put.mock.calls[0].slice(0, 2)).toEqual([`${LIST}/bob`, { enabled: false }]);
    expect(within(await row('bob')).queryByText(`${KEYS}.badge`)).not.toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith(`${KEYS}.off_done`);
  });

  it('offers nothing on an administrator or on a deleted account, and says so', async () => {
    server.accounts = [
      account('root', { is_superuser: true }),
      account('gone', { is_deleted: true, is_active: false }),
    ];
    server.residents = [];
    render();
    for (const id of ['root', 'gone']) {
      const cell = await row(id);
      expect(await within(cell).findByText(`${KEYS}.not_offered`)).toBeInTheDocument();
      expect(within(cell).queryByRole('switch')).not.toBeInTheDocument();
    }
  });

  it('lets an account that became an administrator be taken back', async () => {
    server.accounts = [account('root', { is_superuser: true })];
    server.residents = [residentRow('root', { state: 'off' })];
    render();
    expect(await within(await row('root')).findByRole('switch')).toBeChecked();
  });

  it('says an act nobody confirmed, reads the list again and keeps the switch as it was', async () => {
    const { user } = render();
    const toggle = await within(await row('ada')).findByRole('switch');
    const reads = () => get.mock.calls.filter(([endpoint]) => endpoint === LIST).length;
    const before = reads();
    server.refuse = true;

    await user.click(toggle);
    await answerConfirmDialog(user);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(`${RESIDENTS}.failed`));
    await waitFor(() => expect(reads()).toBe(before + 1));
    expect(toggle).not.toBeChecked();
    expect(toast.success).not.toHaveBeenCalled();
  });

  it('runs one act at a time: the pressed switch says it, the others refuse, focus stays', async () => {
    let release: () => void = () => {};
    hold = new Promise(resolve => {
      release = resolve;
    });
    const { user } = render();
    const pressed = await within(await row('ada')).findByRole('switch');
    const other = within(await row('bob')).getByRole('switch');

    await user.click(pressed);
    await answerConfirmDialog(user);
    await waitFor(() => expect(pressed).toHaveAttribute('aria-busy', 'true'));
    expect(pressed).toHaveFocus();
    expect(other).toHaveAttribute('aria-disabled', 'true');
    expect(other).not.toHaveAttribute('aria-busy');

    await user.click(other);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(put).toHaveBeenCalledTimes(1);

    release();
    await waitFor(() => expect(pressed).toBeChecked());
    expect(pressed).not.toHaveAttribute('aria-busy');
    expect(other).not.toHaveAttribute('aria-disabled', 'true');
  });
});
